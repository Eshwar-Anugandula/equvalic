"""
Gate B Deep Agent — Compiler-feedback loop at Phase 5 B.2.

Replaces the static Reviewer Agent with a real javac compilation loop:
compile -> classify errors -> generate targeted correction -> recompile.

Tier-aware behaviour:
  SIMPLE:   single compile check, no correction loop, stub failures immediately
  STANDARD: up to config-driven correction iterations (default 3)
  COMPLEX:  up to config-driven correction iterations (default 3), longer timeout

Error classification follows strict ordered evaluation — specific patterns
first, SYNTAX_ERROR as the exhaustive catch-all last.

Requirements traced: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from loguru import logger as _loguru_logger
except Exception:  # pragma: no cover - optional
    _loguru_logger = None

from core.java_method_utils import (
    extract_java_method_from_response,
    find_method_span,
    replace_method_body,
    scan_balanced_brace,
)
from core.gate_b_error_normalization import (
    normalize_compiler_message,
    syntax_error_observability_fingerprint,
    syntax_error_observability_tags,
)
from core.deep_agent_models import (
    CompileError,
    CompileResult,
    ComplexityTier,
    GateBErrorType,
    GateBResult,
    MethodCompileCache,
    RepairAttempt,
)

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    logger = logging.getLogger(__name__)

from utils.naming_utils import NamingUtils
from utils.path_utils import safe_mkdir, safe_write_text


class GateBDeepAgent:
    """Compiler-feedback loop agent for Phase 5 B.2.

    Main loop (``run``): compile -> classify errors -> correct -> recompile.

    SIMPLE tier gets a single compile check with no correction loop —
    any failing methods are stubbed immediately.

    STANDARD and COMPLEX tiers get up to ``max_iterations`` correction
    iterations.  Each iteration classifies every remaining error, generates
    a targeted correction prompt per failing method, applies the correction,
    and recompiles.

    Same error twice on the same method -> stub immediately.
    Stubbed methods >= ``stub_budget`` -> ``stop_ship = True``.
    """

    def __init__(
        self,
        config: dict,
        llm_client: Any,
        enhanced_registry: Any,
        blueprint: dict,
        ir_data: dict,
        classpath: str,
        compile_fn: Any,
        tier: ComplexityTier,
        seed_cache: Optional[dict] = None,
        phase1_corrections: Optional[Dict[str, List[str]]] = None,
        project_root: Optional[Any] = None,
        service_rel_path: Optional[str] = None,
        gate_d_feedback: Optional[str] = None,
    ) -> None:
        self.config = config
        self.llm_client = llm_client
        self.enhanced_registry = enhanced_registry
        self.blueprint = blueprint
        self.ir_data = ir_data
        self.classpath = classpath
        self.compile_fn = compile_fn  # javac or docker_maven fallback
        self.tier = tier
        self._project_root: Optional[Path] = (
            Path(project_root) if project_root is not None else None
        )
        self._service_rel_path: Optional[str] = (
            service_rel_path.replace("\\", "/") if service_rel_path else None
        )
        self._compile_feedback_mode: str = "unknown"

        # [Deterministic Seed] Cache of reference snippets keyed by Java method name
        self._seed_cache: dict = seed_cache or {}
        self._seed_enabled: bool = (
            config.get('deterministic_seed', {}).get('enabled', False)
            or config.get('generation', {}).get('deterministic_seed', {}).get('enabled', False)
        )

        # Gate B.1 (generation) correction log — iteration 1 prompts only
        self._phase1_corrections: Dict[str, List[str]] = phase1_corrections or {}
        # Aggregated Gate D error patterns from prior compilation run (cross-cutting feedback)
        self._gate_d_feedback: str = (gate_d_feedback or "").strip()

        # Entity class names from blueprint — used to classify
        # WRONG_ENTITY_GETTER errors on "cannot find symbol".
        # Stored as lowercase so comparisons are case-insensitive — javac
        # error messages sometimes drop capitalisation or emit fully-qualified
        # names depending on compiler version.
        self._entity_class_names: Set[str] = set()
        for entity in self.blueprint.get("entities", []):
            if isinstance(entity, dict):
                name = entity.get("class_name") or entity.get("name", "")
            else:
                name = str(entity)
            if name:
                self._entity_class_names.add(name.lower())

        # ProgramContext DTO class hierarchy — stored lowercase for the same reason.
        self._ctx_class_names: Set[str] = set()
        ctx_class = self.blueprint.get("context_class")
        if isinstance(ctx_class, str) and ctx_class:
            self._ctx_class_names.add(ctx_class.lower())
        elif isinstance(ctx_class, list):
            for c in ctx_class:
                if isinstance(c, str) and c:
                    self._ctx_class_names.add(c.lower())
        # Always include the well-known ProgramContext base hierarchy
        self._ctx_class_names.update({
            "programcontext",
            "baseprogramcontext",
        })

        self.method_cache = MethodCompileCache()
        # Repeat-stub: fingerprints of errors seen in prior committed iterations
        self._committed_error_fps: Dict[str, Set[str]] = {}
        self._current_iteration_error_fps: Dict[str, Set[str]] = {}
        self._classpath_import_cache: Dict[str, Optional[str]] = {}
        self._entry_point_method_names: Set[str] = {"execute", "main", "run"}
        proc = (self.ir_data.get("procedure_division") or {}) or {}
        paragraphs = proc.get("paragraphs") or []
        if paragraphs and isinstance(paragraphs[0], dict):
            pname = paragraphs[0].get("name")
            if pname:
                self._entry_point_method_names.add(
                    NamingUtils.paragraph_to_method_name(str(pname)),
                )
        mm = self.blueprint.get("main_method_name")
        if isinstance(mm, str) and mm.strip():
            self._entry_point_method_names.add(mm.strip())
        # Repair history: per-method list of RepairAttempt records.
        # Injected into every correction prompt so the LLM knows what was
        # already tried and what outcome it produced.
        self._repair_history: Dict[str, List[RepairAttempt]] = {}
        self._stub_budget: int = self.config.get("stub_budget", 3)
        self._prev_error_fingerprint: str = ""
        self._stagnation_count: int = 0

        spring_boot_ver = self.config.get("spring_boot_version", "3")
        java_ver = self.config.get("java_version", "17")
        try:
            major = int(str(spring_boot_ver).split(".")[0])
            jakarta_ns = "jakarta" if major >= 3 else "javax"
        except (ValueError, IndexError):
            jakarta_ns = "jakarta"
        self._platform_header: str = (
            f"Target platform: Spring Boot {spring_boot_ver}, "
            f"Java {java_ver}, Jakarta EE 10 — "
            f"use {jakarta_ns}.* (NOT javax.*) for persistence/validation annotations.\n"
        )
        self._llm_max_tokens: int = int(config.get("llm_max_tokens", 4096))
        self._autowired_beans: str = self._extract_autowired_beans()

    def get_repair_history(self) -> Dict[str, List[RepairAttempt]]:
        """Return a shallow copy of repair attempts keyed by method name."""
        return {k: list(v) for k, v in self._repair_history.items()}

    def _build_gate_b_result(
        self,
        *,
        service_code: str,
        compile_clean: bool,
        iterations_used: int,
        stubbed_methods: List[str],
        errors_fixed: int,
        stop_ship: bool,
        remaining_errors: int = 0,
        remaining_error_families: Optional[Dict[str, int]] = None,
        stagnation_exit: bool = False,
        exit_reason: str = "",
    ) -> GateBResult:
        attempted: Dict[str, int] = {}
        resolved: Dict[str, int] = {}
        for attempts in self._repair_history.values():
            for a in attempts:
                attempted[a.error_type] = attempted.get(a.error_type, 0) + 1
                if a.outcome == "resolved":
                    resolved[a.error_type] = resolved.get(a.error_type, 0) + 1
        return GateBResult(
            service_code=service_code,
            compile_clean=compile_clean,
            iterations_used=iterations_used,
            stubbed_methods=stubbed_methods,
            errors_fixed=errors_fixed,
            stop_ship=stop_ship,
            repair_history=self.get_repair_history(),
            compile_feedback_mode=self._compile_feedback_mode,
            remaining_errors=remaining_errors,
            remaining_error_families=remaining_error_families or {},
            stagnation_exit=stagnation_exit,
            exit_reason=exit_reason,
            errors_by_type_attempted=attempted,
            errors_by_type_resolved=resolved,
        )

    @staticmethod
    def _is_cross_file_only_failure(errors: List[CompileError]) -> bool:
        """True when Maven errors are only in other modules (synthetic Gate B message)."""
        if not errors:
            return False
        marker = "outside this service file"
        return all(marker in (getattr(e, "message", "") or "") for e in errors)

    def _collapse_classified(self, classified: List[dict]) -> List[dict]:
        """Keep primary errors per ErrorCollapser root symbol; skip derivatives."""
        if not classified or not self.config.get("use_error_collapser", True):
            return classified
        from core.error_collapser import ErrorCollapser

        wrapped: List[Dict[str, Any]] = []
        for i, c in enumerate(classified):
            msg = (c.get("error") or {}).get("message", "") or ""
            wrapped.append({"message": msg, "_gb_idx": i})
        groups = ErrorCollapser().collapse(wrapped)
        primaries = [classified[g.primary_error["_gb_idx"]] for g in groups]
        skipped = len(classified) - len(primaries)
        if skipped > 0:
            logger.info(
                "Gate B ErrorCollapser: skipped %d derivative error(s) (%d -> %d)",
                skipped, len(classified), len(primaries),
            )
        return primaries

    @staticmethod
    def _annotate_body_with_errors(
        body: str, errors: List[dict], body_start_line: int,
    ) -> str:
        """Like ``_annotate_body_with_error`` but highlights every error line."""
        if body_start_line <= 0 or not body:
            return body
        by_line: Dict[int, List[str]] = {}
        for err in errors:
            ln = err.get("line_number", 0)
            if ln <= 0:
                continue
            by_line.setdefault(ln, []).append(err.get("message", "") or "")
        lines = body.splitlines()
        annotated: List[str] = []
        for idx, line in enumerate(lines):
            file_line = body_start_line + idx
            if file_line in by_line:
                msgs = " | ".join(by_line[file_line])
                annotated.append(
                    f"{file_line:>6} | >>> {line}  // ERROR: {msgs}"
                )
            else:
                annotated.append(f"{file_line:>6} |     {line}")
        return "\n".join(annotated)

    def _prompt_class_header_errors_multi(
        self,
        service_code: str,
        errors: List[dict],
        history_text: str = "",
    ) -> str:
        """Single LLM prompt listing multiple class-header compilation errors."""
        header_block = self._extract_class_header(service_code)
        parts = [
            "The following Java file has multiple compilation issues in its class header "
            "(package, imports, fields, or annotations). Fix ALL of them in one response:\n",
        ]
        for i, err in enumerate(errors, 1):
            parts.append(
                f"  {i}. Line {err.get('line_number', '?')}: {err.get('message', '')}\n"
                f"     Context: {err.get('context_line', '')}\n",
            )
        parts.append(
            f"CURRENT CLASS HEADER:\n```java\n{header_block}\n```\n",
        )
        if history_text:
            parts.append(f"PREVIOUS ATTEMPTS (do not repeat):\n{history_text}\n")
        parts.append(
            "Return the corrected class header only (through field declarations, before "
            "the first method). Do NOT include method bodies or a closing `}` for the class."
        )
        return "\n".join(parts)

    # Rough LLM context control (~4 chars per token); cap multi-error prompts.
    _MULTI_ERR_PROMPT_CHAR_BUDGET = 28_000
    _MULTI_ERR_IR_PARA_MAX = 6_000
    _MULTI_ERR_GATE_D_FEEDBACK_MAX = 2_000

    def _estimate_prompt_tokens(self, text: str) -> int:
        return max(1, len(text) // 4)

    def _truncate_ir_paragraph_for_errors(
        self, ir_paragraph: str, _err_dicts: List[dict],
    ) -> str:
        """Cap IR paragraph size (Java line numbers do not map to IR text lines)."""
        if not ir_paragraph:
            return ""
        if len(ir_paragraph) > self._MULTI_ERR_IR_PARA_MAX:
            return ir_paragraph[: self._MULTI_ERR_IR_PARA_MAX] + "\n... [truncated]"
        return ir_paragraph

    def _generate_multi_error_correction_prompt(
        self,
        method: str,
        items: List[Tuple[GateBErrorType, dict]],
        service_code: str,
        iteration: int,
    ) -> str:
        """Build one prompt fixing every ``(GateBErrorType, error_dict)`` for *method*."""
        raw_body, body_start = self._extract_method_body(service_code, method)
        err_dicts = [t[1] for t in items]
        broken_body = (
            self._annotate_body_with_errors(raw_body, err_dicts, body_start)
            if raw_body
            else ""
        )
        history_text = self._format_repair_history(method, max_attempts=2)
        called_sigs = self._get_called_method_signatures(raw_body, service_code)
        phase1_text = self._format_phase1_corrections(method) if iteration == 1 else ""

        lines_err = []
        for i, (et, err) in enumerate(items, 1):
            lines_err.append(
                f"  {i}. [{et.value}] Line {err.get('line_number', '?')}: "
                f"{err.get('message', '')}\n"
                f"     Context: {err.get('context_line', '')}",
            )
        ir_paragraph_full = self._get_ir_paragraph(method)
        ir_summary = self._get_ir_summary(method)
        include_full_ir = iteration >= 2 or bool(history_text)
        ir_paragraph = (
            self._truncate_ir_paragraph_for_errors(ir_paragraph_full, err_dicts)
            if include_full_ir
            else ""
        )

        parts = [
            f"The method '{method}' has {len(items)} compilation error(s) — "
            f"fix ALL of them in a single corrected method:\n\n"
            + "\n".join(lines_err)
            + "\n",
        ]
        if broken_body:
            parts.append(f"CURRENT BROKEN METHOD (annotated, >>> = error lines):\n```java\n{broken_body}\n```\n")
        if ir_summary:
            parts.append(f"COBOL PARAGRAPH SUMMARY:\n  {ir_summary}\n")
        if history_text:
            parts.append(
                "PREVIOUS ATTEMPTS (last attempts — try a different approach):\n"
                f"{history_text}\n",
            )
        if include_full_ir and ir_paragraph:
            parts.append(
                f"COBOL IR GROUND TRUTH (excerpt):\n{ir_paragraph}\n",
            )
        parts.append(
            "Return only the corrected method (full method with signature preferred, "
            "or method body only if the signature is already correct).",
        )
        base = "\n".join(parts)
        suffix_parts = []
        if self._autowired_beans:
            suffix_parts.append(self._autowired_beans)
        if called_sigs:
            suffix_parts.append(called_sigs)
        if phase1_text:
            suffix_parts.append(phase1_text)
        if self._gate_d_feedback:
            gf = self._gate_d_feedback
            if len(gf) > self._MULTI_ERR_GATE_D_FEEDBACK_MAX:
                gf = gf[: self._MULTI_ERR_GATE_D_FEEDBACK_MAX] + "\n... [truncated]"
            suffix_parts.append(
                "## Prior Gate D compilation patterns (avoid repeating)\n" + gf
            )
        if self.config.get("preserve_sibling_signatures_hint", True):
            suffix_parts.append(self._sibling_signature_preservation_hint())
        suffix = ("\n\n" + "\n\n".join(suffix_parts)) if suffix_parts else ""
        base_prompt = self._platform_header + "\n" + base + suffix
        if self._seed_enabled:
            seed_ref = self._get_seed_reference(method)
            if seed_ref:
                base_prompt = base_prompt + seed_ref
        # Drop suffix pieces from the end until under budget (keep base first).
        while (
            len(base_prompt) > self._MULTI_ERR_PROMPT_CHAR_BUDGET
            and suffix_parts
        ):
            suffix_parts.pop()
            suffix = ("\n\n" + "\n\n".join(suffix_parts)) if suffix_parts else ""
            base_prompt = self._platform_header + "\n" + base + suffix
            if self._seed_enabled:
                seed_ref = self._get_seed_reference(method)
                if seed_ref:
                    base_prompt = base_prompt + seed_ref
        if len(base_prompt) > self._MULTI_ERR_PROMPT_CHAR_BUDGET:
            est_drop = self._estimate_prompt_tokens(
                "x" * (len(base_prompt) - self._MULTI_ERR_PROMPT_CHAR_BUDGET)
            )
            base_prompt = (
                base_prompt[: self._MULTI_ERR_PROMPT_CHAR_BUDGET]
                + f"\n... [prompt truncated ~{est_drop} est. tokens]\n"
            )
        return base_prompt

    def _run_iteration_corrections(
        self,
        classified: List[dict],
        current_code: str,
        iteration: int,
        stubbed_methods: List[str],
        errors_fixed: int,
    ) -> tuple:
        """Apply ErrorCollapser, header batching, and per-method grouped fixes.

        Returns ``(new_code, methods_corrected_this_iter, new_errors_fixed, stop_ship)``.
        """
        methods_corrected: Set[str] = set()
        code = current_code
        fx = errors_fixed
        stop_ship = False

        work = self._collapse_classified(classified)

        header_items = [c for c in work if c.get("method_name") == "__class_header__"]
        if header_items:
            code, nfix, _ = self._process_class_header_batch(code, header_items, iteration)
            if nfix:
                fx += nfix
                methods_corrected.add("__class_header__")

        method_groups: Dict[str, List[dict]] = {}
        for c in work:
            mn = c.get("method_name") or ""
            if not mn or mn == self.CLASS_HEADER_SENTINEL:
                continue
            method_groups.setdefault(mn, []).append(c)

        def _sort_key(m: str) -> tuple:
            g = method_groups[m]
            has_imp = any(x["error_type"] == GateBErrorType.MISSING_IMPORT for x in g)
            return (0 if has_imp else 1, m)

        for method_name in sorted(method_groups.keys(), key=_sort_key):
            items = method_groups[method_name]
            if self._should_use_cache(code) and self.method_cache.is_clean(method_name):
                continue

            repeat_trigger: Optional[GateBErrorType] = None
            for c in items:
                et = c["error_type"]
                if self._should_stub_for_repeat(
                    method_name, et, c.get("error") or {},
                ):
                    repeat_trigger = et
                    break
            if repeat_trigger is not None:
                if self._is_entry_point_method(method_name):
                    logger.info(
                        "Gate B: escalating entry-point '%s' (repeat) — multi-error LLM",
                        method_name,
                    )
                    for c in items:
                        self._record_error(
                            method_name, c["error_type"], c.get("error") or {},
                        )
                    prompt = self._generate_multi_error_correction_prompt(
                        method_name,
                        [(c["error_type"], c["error"]) for c in items],
                        code,
                        iteration,
                    )
                    corrected = self._apply_correction(code, method_name, prompt)
                    if corrected is not None:
                        code = corrected
                        fx += 1
                        methods_corrected.add(method_name)
                        self._record_repair_attempt(
                            method_name, repeat_trigger,
                            "; ".join(
                                (c["error"].get("message") or "")[:80] for c in items
                            ),
                            "entry-point multi-error escalation",
                            iteration,
                        )
                    else:
                        self._record_repair_attempt(
                            method_name, repeat_trigger,
                            "multi-error escalation",
                            "entry-point multi-error escalation",
                            iteration,
                            outcome="no_change",
                        )
                    continue

                code = self._stub_method(code, method_name)
                if method_name not in stubbed_methods:
                    stubbed_methods.append(method_name)
                if len(stubbed_methods) >= self._stub_budget:
                    stop_ship = True
                    return code, methods_corrected, fx, stop_ship
                continue

            for c in items:
                self._record_error(
                    method_name, c["error_type"], c.get("error") or {},
                )

            for c in items:
                if c["error_type"] == GateBErrorType.MISSING_IMPORT:
                    code, resolved = self._handle_missing_import(code, c["error"])
                    if resolved:
                        fx += 1
                        methods_corrected.add(method_name)

            llm_items = [
                c for c in items
                if c["error_type"] != GateBErrorType.MISSING_IMPORT
            ]
            if not llm_items:
                continue

            if len(llm_items) == 1:
                c0 = llm_items[0]
                prompt = self._generate_correction_prompt(
                    method_name, c0["error_type"], c0["error"],
                    service_code=code, iteration=iteration,
                )
            else:
                prompt = self._generate_multi_error_correction_prompt(
                    method_name,
                    [(c["error_type"], c["error"]) for c in llm_items],
                    code,
                    iteration,
                )
            corrected = self._apply_correction(code, method_name, prompt)
            if corrected is not None:
                code = corrected
                fx += 1
                methods_corrected.add(method_name)
                lead = llm_items[0]
                self._record_repair_attempt(
                    method_name, lead["error_type"],
                    lead["error"].get("message", ""),
                    "multi-error correction"
                    if len(llm_items) > 1
                    else self._describe_approach(lead["error_type"]),
                    iteration,
                )
            else:
                lead = llm_items[0]
                self._record_repair_attempt(
                    method_name, lead["error_type"],
                    lead["error"].get("message", ""),
                    "multi-error correction"
                    if len(llm_items) > 1
                    else self._describe_approach(lead["error_type"]),
                    iteration,
                    outcome="no_change",
                )

        return code, methods_corrected, fx, stop_ship

    def _process_class_header_batch(
        self,
        service_code: str,
        header_items: List[dict],
        iteration: int,
    ) -> tuple:
        """Deterministic header fixes for every item; one optional batch LLM."""
        code = service_code
        fixes = 0
        code, n_javax = self._fix_javax_imports(code)
        if n_javax:
            fixes += 1
        any_import_failed = False
        for c in header_items:
            err = c["error"]
            et = c["error_type"]
            fixed_name = self._fix_class_name_mismatch(code, err)
            if fixed_name is not None:
                code = fixed_name
                fixes += 1
            if et == GateBErrorType.MISSING_IMPORT:
                code, ok = self._handle_missing_import(code, err)
                if ok:
                    fixes += 1
                else:
                    any_import_failed = True

        needs_llm = any(
            c["error_type"] != GateBErrorType.MISSING_IMPORT for c in header_items
        )
        if not needs_llm and any_import_failed:
            needs_llm = True

        if needs_llm:
            history_text = self._format_repair_history(self.CLASS_HEADER_SENTINEL)
            prompt = self._prompt_class_header_errors_multi(
                code, [c["error"] for c in header_items], history_text,
            )
            try:
                corrected_header = self.llm_client.generate(
                    prompt, max_tokens=self._llm_max_tokens,
                )
                if corrected_header and corrected_header.strip():
                    rep = self._apply_class_header_replacement(code, corrected_header)
                    if rep is not None:
                        code = rep
                        fixes += 1
                        self._record_repair_attempt(
                            self.CLASS_HEADER_SENTINEL,
                            GateBErrorType.SYNTAX_ERROR,
                            "; ".join(
                                (c["error"].get("message") or "")[:100]
                                for c in header_items
                            ),
                            "batch class-header LLM",
                            iteration,
                        )
                else:
                    self._record_repair_attempt(
                        self.CLASS_HEADER_SENTINEL,
                        GateBErrorType.SYNTAX_ERROR,
                        "batch header",
                        "batch class-header LLM",
                        iteration,
                        outcome="no_change",
                    )
            except Exception as exc:
                logger.error("Gate B batch class-header LLM failed: %s", exc)

        return code, fixes, True

    def _extract_autowired_beans(self) -> str:
        """Build a formatted list of Spring beans from blueprint (prompt injection)."""
        lines = []
        for repo in self.blueprint.get("repositories", []):
            if isinstance(repo, dict):
                rname = repo.get("field_name") or repo.get("name", "")
                rtype = repo.get("class_name") or repo.get("type", "")
                if rname and rtype:
                    lines.append(f"  @Autowired {rtype} {rname}")
        for svc in self.blueprint.get("injected_services", []):
            if isinstance(svc, dict):
                sname = svc.get("field_name") or svc.get("name", "")
                stype = svc.get("class_name") or svc.get("type", "")
                if sname and stype:
                    lines.append(f"  @Autowired {stype} {sname}")
        ctx = self.blueprint.get("context_class")
        if ctx:
            ctx_name = ctx if isinstance(ctx, str) else (ctx[0] if ctx else "")
            if ctx_name:
                param = ctx_name[0].lower() + ctx_name[1:]
                lines.append(f"  (method param) {ctx_name} {param}")
        if not lines:
            return ""
        return "Available Spring beans / injected fields in this service:\n" + "\n".join(lines)

    _JAVA_CALLEE_SKIP = frozenset({
        "if", "while", "for", "switch", "catch", "try", "return", "throw",
        "super", "new", "synchronized", "assert", "void",
    })

    @staticmethod
    def _sibling_signature_preservation_hint() -> str:
        return (
            "## Contract preservation (sibling methods)\n"
            "Do not change the parameter list or return type of any method other than the "
            "one under repair unless javac explicitly requires it. Prefer adjusting call sites "
            "and bodies so they match the peer signatures listed above.\n"
        )

    def _peer_method_signatures_from_source(
        self, service_code: str, broken_body: str,
    ) -> str:
        """Extract signatures for ``foo(ctx)`` callees from the current Java service."""
        if not self.config.get("peer_signatures_in_correction", True):
            return ""
        if not service_code or not broken_body:
            return ""
        names = set(
            re.findall(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\(\s*ctx\s*\)", broken_body),
        )
        names -= self._JAVA_CALLEE_SKIP
        lines: List[str] = []
        for method_name in sorted(names):
            span = self._find_method_span(service_code, method_name)
            if not span:
                continue
            sig_start, body_open = span
            sig_txt = service_code[sig_start: body_open + 1].strip()
            sig_one = " ".join(sig_txt.split())
            lines.append(f"  {sig_one}")
        if not lines:
            return ""
        return (
            "Peer methods in this Java service (match calls to these exact signatures):\n"
            + "\n".join(lines)
        )

    def _get_called_method_signatures(
        self, broken_body: str, service_code: str = "",
    ) -> str:
        """Blueprint ``this.foo`` hints + actual sibling signatures from ``service_code``."""
        blocks: List[str] = []
        if broken_body:
            called = set(re.findall(r"(?:this\.)(\w+)\s*\(", broken_body))
            bp_lines: List[str] = []
            for method_name in sorted(called):
                sig = self._get_blueprint_signature(method_name)
                if "not found" not in sig:
                    bp_lines.append(f"  {sig}")
            if bp_lines:
                blocks.append(
                    "Blueprint signatures for this.foo(...) calls:\n" + "\n".join(bp_lines),
                )
        peer = self._peer_method_signatures_from_source(service_code, broken_body)
        if peer:
            blocks.append(peer)
        if not blocks:
            return ""
        return "\n\n".join(blocks)

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def run(self, service_code: str) -> GateBResult:
        """Main entry: compile -> classify -> correct -> recompile loop.

        SIMPLE tier: single compile check, no correction loop.
        STANDARD/COMPLEX: up to ``_get_max_iterations()`` correction iterations.

        Returns a ``GateBResult`` with service code, compile status, iterations,
        stubbed methods, ``stop_ship``, ``repair_history``, and ``compile_feedback_mode``.
        """
        max_iters = self._get_max_iterations()
        timeout = self._get_compile_timeout()
        current_code = service_code
        iterations_used = 0
        stubbed_methods: List[str] = []
        errors_fixed = 0

        # Pre-flight: ensure ProgramContext DTOs referenced by this service
        # exist on disk in shared-module.  Gate B.2 compiles via Maven which
        # needs the .java source files present.  If Phase A / Phase 3 missed
        # generating a ProgramContext, every ctx.getX()/setX() call fails and
        # Gate B.2 stubs the methods (STOP_SHIP).  Generating the DTO here
        # prevents that cascade.
        self._ensure_program_context_files_exist(current_code)

        # Pre-flight: reject services that reference a sibling program's
        # ProgramContext type.  The LLM sometimes hallucinates the wrong
        # context type when the prompt mentions a callee program.  Catching
        # it here (before the compile loop) avoids a 35-error stub cascade.
        _foreign_ctx_violations = self._validate_foreign_context_types(current_code)
        if _foreign_ctx_violations:
            logger.warning(
                "[Gate B.2 Pre-flight] Foreign ProgramContext type(s) detected: %s",
                _foreign_ctx_violations[0],
            )
            current_code = self._regenerate_with_type_constraint(
                current_code, _foreign_ctx_violations[0]
            )
        else:
            logger.debug(
                "[Gate B.2 Pre-flight] Foreign ProgramContext validation: clean "
                "(service references only its own context type)"
            )

        # Strict Maven: fail fast when CI requires real javac feedback (no validator fallback)
        if self.config.get("require_maven_compile"):
            if not self.config.get("use_maven_compile", True):
                logger.warning(
                    "Gate B: require_maven_compile=true but use_maven_compile=false — "
                    "require_maven_compile has no effect",
                )
            elif not (self._project_root and self._service_rel_path):
                logger.error(
                    "Gate B: require_maven_compile=true but project_root or "
                    "service_rel_path is missing — aborting Gate B.2",
                )
                self._compile_feedback_mode = "maven_required_missing_paths"
                return self._build_gate_b_result(
                    service_code=current_code,
                    compile_clean=False,
                    iterations_used=0,
                    stubbed_methods=[],
                    errors_fixed=0,
                    stop_ship=False,
                    exit_reason="maven_required_missing_paths",
                )
            else:
                from core.docker_maven import check_maven_available
                mode, ok = check_maven_available()
                if not ok:
                    logger.error(
                        "Gate B: require_maven_compile=true but Maven is unavailable "
                        "(mode=%s) — aborting Gate B.2 (no validator fallback)",
                        mode,
                    )
                    self._compile_feedback_mode = "maven_required_unavailable"
                    return self._build_gate_b_result(
                        service_code=current_code,
                        compile_clean=False,
                        iterations_used=0,
                        stubbed_methods=[],
                        errors_fixed=0,
                        stop_ship=False,
                        exit_reason="maven_required_unavailable",
                    )

        # Guard: if the caller passed SIMPLE tier but the service has more than
        # one method, promote to STANDARD.  A multi-method service running as
        # SIMPLE stubs every failing method immediately with no correction
        # attempt — this is always wrong for non-trivial programs.
        effective_tier = self.tier
        if (
            self.tier == ComplexityTier.SIMPLE
            and self._count_methods(service_code) > 1
        ):
            effective_tier = ComplexityTier.STANDARD
            _n_methods = self._count_methods(service_code)
            logger.info(
                f"Gate B: SIMPLE tier promoted to STANDARD — service has {_n_methods} methods "
                "(SIMPLE would stub all failures without attempting corrections)"
            )
            max_iters = self.config.get("standard_max_iterations", 3)
            timeout = self.config.get("standard_compile_timeout_ms", 10000)

        # --- Initial compile ---
        compile_result = self._compile(current_code, timeout, incremental=False)

        if compile_result.success:
            self._mark_all_methods_clean(current_code)
            return self._build_gate_b_result(
                service_code=current_code,
                compile_clean=True,
                iterations_used=0,
                stubbed_methods=stubbed_methods,
                errors_fixed=errors_fixed,
                stop_ship=False,
                remaining_errors=0,
                remaining_error_families={},
                stagnation_exit=False,
                exit_reason="success",
            )

        if self._is_cross_file_only_failure(compile_result.errors):
            rem_fam = self._compute_remaining_families(
                compile_result.errors, current_code,
            )
            n_err = len(compile_result.errors)
            logger.warning(
                "Gate B: all compile errors are outside the service file — "
                "short-circuiting B.2 (defer to Gate D). count=%d",
                n_err,
            )
            return self._build_gate_b_result(
                service_code=current_code,
                compile_clean=False,
                iterations_used=0,
                stubbed_methods=stubbed_methods,
                errors_fixed=errors_fixed,
                stop_ship=False,
                remaining_errors=n_err,
                remaining_error_families=rem_fam,
                exit_reason="cross_file_errors",
            )

        # SIMPLE tier: no correction loop — stub all failures immediately
        if effective_tier == ComplexityTier.SIMPLE:
            current_code, newly_stubbed = self._stub_all_failing_methods(
                current_code, compile_result.errors
            )
            stubbed_methods.extend(newly_stubbed)
            stop_ship = len(stubbed_methods) >= self._stub_budget
            rem_fam = self._compute_remaining_families(
                compile_result.errors, current_code,
            )
            n_err = len(compile_result.errors)
            return self._build_gate_b_result(
                service_code=current_code,
                compile_clean=False,
                iterations_used=0,
                stubbed_methods=stubbed_methods,
                errors_fixed=errors_fixed,
                stop_ship=stop_ship,
                remaining_errors=n_err,
                remaining_error_families=rem_fam,
                exit_reason="simple_stub",
            )

        # STANDARD / COMPLEX: correction loop
        stagnation_exit = False
        for iteration in range(1, max_iters + 1):
            iterations_used = iteration
            # Incremental only if previous compile produced some output
            # (success or partial compile with errors — not a total failure)
            prev_had_output = compile_result.success or bool(compile_result.errors) or bool(compile_result.output)
            use_incremental = self._should_use_incremental(iteration, prev_had_output)

            # Classify each error — pass current_code so body-level errors
            # are mapped to their enclosing method via line-number lookup.
            classified = self._classify_errors(compile_result.errors, current_code)
            current_code, methods_corrected_this_iter, errors_fixed, stop_ship = (
                self._run_iteration_corrections(
                    classified, current_code, iteration, stubbed_methods, errors_fixed,
                )
            )
            if stop_ship:
                rem_fam = self._compute_remaining_families(
                    compile_result.errors, current_code,
                )
                return self._build_gate_b_result(
                    service_code=current_code,
                    compile_clean=False,
                    iterations_used=iterations_used,
                    stubbed_methods=stubbed_methods,
                    errors_fixed=errors_fixed,
                    stop_ship=True,
                    remaining_errors=len(compile_result.errors),
                    remaining_error_families=rem_fam,
                    exit_reason="stop_ship",
                )

            # Clear error history for successfully corrected methods so
            # a fresh occurrence of the same error type in a later iteration
            # is not immediately stubbed (Req 2.4: "same error twice without
            # successful correction", not "same error twice ever").
            for corrected_method in methods_corrected_this_iter:
                self._committed_error_fps.pop(corrected_method, None)
                self._current_iteration_error_fps.pop(corrected_method, None)

            self._finalize_iteration_error_tracking()

            if not methods_corrected_this_iter:
                logger.info(
                    "Gate B: iteration %d made no code changes — skipping recompile",
                    iteration,
                )
                fp = self._error_fingerprint(compile_result.errors)
                if fp == self._prev_error_fingerprint:
                    self._stagnation_count += 1
                else:
                    self._stagnation_count = 0
                    self._prev_error_fingerprint = fp
                if self._stagnation_count >= 1:
                    logger.warning(
                        "Gate B: stagnation detected at iteration %d "
                        "(same error set for %d cycle(s)) — exiting loop",
                        iteration, self._stagnation_count + 1,
                    )
                    stagnation_exit = True
                    break
                continue

            # Recompile after corrections
            prev_errors_by_method = self._errors_by_method(compile_result.errors, current_code)
            compile_result = self._compile(
                current_code, timeout, incremental=use_incremental
            )
            # Update repair attempt outcomes based on what the recompile found.
            self._update_repair_outcomes(
                prev_errors_by_method,
                self._errors_by_method(compile_result.errors, current_code),
                methods_corrected_this_iter,
            )

            # Stagnation detection: same error fingerprint after a real fix attempt
            fp = self._error_fingerprint(compile_result.errors)
            if fp == self._prev_error_fingerprint:
                self._stagnation_count += 1
            else:
                self._stagnation_count = 0
            self._prev_error_fingerprint = fp

            if self._stagnation_count >= 2:
                logger.warning(
                    "Gate B: stagnation detected at iteration %d "
                    "(same error set for %d cycle(s)) — exiting loop",
                    iteration, self._stagnation_count + 1,
                )
                stagnation_exit = True
                break

            if compile_result.success:
                self._mark_all_methods_clean(current_code)
                return self._build_gate_b_result(
                    service_code=current_code,
                    compile_clean=True,
                    iterations_used=iterations_used,
                    stubbed_methods=stubbed_methods,
                    errors_fixed=errors_fixed,
                    stop_ship=len(stubbed_methods) >= self._stub_budget,
                    remaining_errors=0,
                    remaining_error_families={},
                    stagnation_exit=False,
                    exit_reason="success",
                )

        # Exhausted iterations — stub remaining failures.
        # Entry-point methods (execute, run, process, etc.) are excluded from
        # stubbing even here: they represent the service's public interface and
        # stubbing them makes the entire conversion throw at runtime regardless
        # of how well every other method compiled.
        remaining_classified = self._classify_errors(compile_result.errors, current_code)
        for classification in remaining_classified:
            method_name = classification["method_name"]
            if not method_name or method_name == self.CLASS_HEADER_SENTINEL:
                continue
            if method_name not in stubbed_methods:
                if self._is_entry_point_method(method_name):
                    logger.info(
                        f"Gate B: suppressing stub for entry-point '{method_name}' "
                        f"at exhausted-iterations stage — deferring to Gate D"
                    )
                    continue
                current_code = self._stub_method(current_code, method_name)
                stubbed_methods.append(method_name)

        remaining_count = len(compile_result.errors)
        remaining_families = self._compute_remaining_families(
            compile_result.errors, current_code,
        )
        if remaining_count > 0:
            logger.info(
                "Gate B: exiting with %d remaining error(s) for Gate D — "
                "families=%s stagnation=%s",
                remaining_count, remaining_families, stagnation_exit,
            )

        stop_ship = len(stubbed_methods) >= self._stub_budget
        exit_reason = "stagnation" if stagnation_exit else "exhausted_iterations"
        return self._build_gate_b_result(
            service_code=current_code,
            compile_clean=False,
            iterations_used=iterations_used,
            stubbed_methods=stubbed_methods,
            errors_fixed=errors_fixed,
            stop_ship=stop_ship,
            remaining_errors=remaining_count,
            remaining_error_families=remaining_families,
            stagnation_exit=stagnation_exit,
            exit_reason=exit_reason,
        )

    # ------------------------------------------------------------------
    # Pre-flight: ensure ProgramContext DTOs exist on disk
    # ------------------------------------------------------------------

    def _ensure_program_context_files_exist(self, service_code: str) -> None:
        """Scan the service code for ProgramContext imports and ensure the
        corresponding ``.java`` files exist in ``shared-module``.

        When Phase A / Phase 3 missed generating a ProgramContext DTO (e.g.
        the program was added after Phase A, or the shared module was frozen
        before this program was in scope), every ``ctx.getX()`` / ``ctx.setX()``
        call in the service fails with "cannot find symbol".  Gate B.2 cannot
        fix this because the class lives in a different Maven module.  The
        result is stagnation → method stubbing → STOP_SHIP.

        This pre-flight check generates any missing ProgramContext files using
        the same ``ContextGenerator`` + Jinja2 template that Phase 3 uses,
        so the Maven compile in Gate B.2 can resolve them.
        """
        if self._project_root is None:
            return

        # Extract ProgramContext class names from import statements
        import_pattern = re.compile(
            r"^import\s+([\w.]+)\.((\w+)ProgramContext)\s*;", re.MULTILINE
        )
        for match in import_pattern.finditer(service_code):
            package = match.group(1)
            class_name = match.group(2)
            package_path = package.replace(".", "/")
            target_file = (
                self._project_root
                / "shared-module"
                / "src"
                / "main"
                / "java"
                / package_path
                / f"{class_name}.java"
            )
            if target_file.exists():
                continue

            # ProgramContext file is missing — generate it
            program_pascal = class_name[: -len("ProgramContext")]
            logger.warning(
                "[Gate B.2 Pre-flight] ProgramContext %s not found at %s; "
                "generating on-the-fly",
                class_name,
                target_file,
            )
            try:
                from generators.context_generator import ContextGenerator
                from core.template_renderer import TemplateRenderer

                templates_dir = Path(__file__).parent.parent / "templates"
                renderer = TemplateRenderer(str(templates_dir))
                gen_config = {"generation": {"use_lombok": True}}
                ctx_gen = ContextGenerator(renderer, gen_config)

                # Use the current program's IR if the class matches, otherwise
                # try to locate the IR on disk.
                ir_data = None
                bp_program = self.blueprint.get("program_name", "")
                if bp_program and program_pascal.upper() == bp_program.upper():
                    ir_data = self.ir_data

                if ir_data is None:
                    # Try to find IR for the referenced program (callee)
                    ir_data = self._locate_ir_for_context(program_pascal)

                if ir_data is not None:
                    context_code = ctx_gen.generate_program_context(
                        ir_data, program_pascal, package
                    )
                else:
                    # Minimal Lombok @Data stub — fields will be added by
                    # Gate D's _heal_program_context_missing_field later.
                    context_code = (
                        f"package {package};\n\n"
                        f"import lombok.Data;\n\n"
                        f"/**\n"
                        f" * Program context DTO for {program_pascal}.\n"
                        f" * Auto-generated by Gate B.2 pre-flight.\n"
                        f" */\n"
                        f"@Data\n"
                        f"public class {class_name} {{\n"
                        f"}}\n"
                    )

                safe_mkdir(target_file.parent)
                safe_write_text(target_file, context_code)
                logger.info(
                    "[Gate B.2 Pre-flight] Generated %s in shared-module",
                    class_name,
                )
            except Exception as exc:
                logger.warning(
                    "[Gate B.2 Pre-flight] Failed to generate %s: %s",
                    class_name,
                    exc,
                )

    def _locate_ir_for_context(self, program_pascal: str) -> Optional[dict]:
        """Try to find IR.json for a callee program near the project root."""
        if self._project_root is None:
            return None
        import json as _json

        program_upper = program_pascal.upper()
        candidates = [program_upper, program_pascal, program_pascal.lower()]
        parent = self._project_root.parent

        for base_dir in [parent, parent.parent]:
            for sub in ["", "artifacts", "analysis", "unified"]:
                search_root = base_dir / sub if sub else base_dir
                if not search_root.exists():
                    continue
                for name in candidates:
                    for ir_name in ["IR.json", "ir.json"]:
                        ir_path = search_root / name / ir_name
                        if ir_path.exists():
                            try:
                                return _json.loads(
                                    ir_path.read_text(encoding="utf-8")
                                )
                            except Exception:
                                continue
        return None

    # ------------------------------------------------------------------
    # Foreign ProgramContext validation
    # ------------------------------------------------------------------

    def _validate_foreign_context_types(self, service_code: str) -> List[str]:
        """Reject services that reference any ProgramContext other than their own.

        Returns a list of violation messages.  Empty list = clean.

        Catches the LLM hallucination pattern where a service for program X
        generates method signatures using program Y's context type.
        """
        # Prefer the blueprint's program_name — it's authoritative. The path
        # (service_rel_path) can contain a misleading module name like
        # "main-module" when _find_service_definition() falls back, leading to
        # a false-positive where the validator thinks the program is "main" and
        # rejects the correct OrdinvProgramContext reference.
        current_program = (
            (self.blueprint or {}).get("program_name")
            if hasattr(self, "blueprint") else None
        )

        if not current_program and self._service_rel_path:
            # Fallback: path inference (original behaviour, kept for safety)
            parts = str(self._service_rel_path).replace("\\", "/").split("/")
            module_part = next((p for p in parts if p.endswith("-module")), None)
            if module_part and module_part != "main-module":
                current_program = module_part[: -len("-module")]

        if not current_program:
            logger.debug(
                "[Gate B.2 Pre-flight] Cannot determine current program "
                "(blueprint.program_name missing and path gives no reliable "
                "module name), skipping foreign-context check"
            )
            return []

        expected_ctx = f"{NamingUtils.to_pascal_case(current_program)}ProgramContext"

        # Find every *ProgramContext type referenced in the service
        referenced = set(re.findall(r"\b(\w+ProgramContext)\b", service_code))
        foreign = sorted(referenced - {expected_ctx})
        if not foreign:
            return []

        return [
            f"Service for program {current_program} references foreign "
            f"ProgramContext type(s): {foreign}. "
            f"Only {expected_ctx} is permitted in this service's signatures, "
            f"fields, and imports. Sibling services should be injected via "
            f"@Autowired and invoked via their own methods — the caller must "
            f"not reference the callee's context type directly."
        ]

    def _regenerate_with_type_constraint(
        self, broken_code: str, violation_msg: str
    ) -> str:
        """One-shot LLM regeneration with an explicit foreign-context constraint.

        If the LLM still produces foreign types after this, the code falls
        through to the normal Gate B.2 correction loop.
        """
        prompt = (
            f"{self._platform_header}\n\n"
            f"The previously generated service has a TYPE VIOLATION:\n"
            f"{violation_msg}\n\n"
            f"Regenerate the service file below, replacing every foreign "
            f"ProgramContext reference with the correct one. Keep all method "
            f"bodies, logic, and business rules IDENTICAL. Only the type names "
            f"(imports, parameter types, return types, field types) should change.\n\n"
            f"Return ONLY the complete corrected Java file, no markdown fences.\n\n"
            f"```java\n{broken_code}\n```"
        )
        try:
            corrected = self.llm_client.generate(
                prompt, max_tokens=self._llm_max_tokens
            )
            if corrected and corrected.strip():
                # Verify the fix actually worked
                remaining = self._validate_foreign_context_types(corrected)
                if not remaining:
                    logger.info(
                        "[Gate B.2 Pre-flight] Foreign context types fixed by LLM regeneration"
                    )
                    # Fix SQLCODE method casing — LLM often emits getSqlcode/setSqlcode
                    # but ProgramContext has sqlCode (capital C) → Lombok generates
                    # getSqlCode/setSqlCode. Java is case-sensitive.
                    corrected = re.sub(r'\bctx\.getSqlcode\b', 'ctx.getSqlCode', corrected)
                    corrected = re.sub(r'\bctx\.setSqlcode\b', 'ctx.setSqlCode', corrected)
                    return corrected
                logger.warning(
                    "[Gate B.2 Pre-flight] LLM regeneration still has foreign types: %s — "
                    "falling through to correction loop",
                    remaining[0],
                )
            return broken_code
        except Exception as exc:
            logger.warning(
                "[Gate B.2 Pre-flight] Foreign-context regeneration failed: %s", exc
            )
            return broken_code

    # ------------------------------------------------------------------
    # Error classification — strict ordered evaluation
    # ------------------------------------------------------------------

    @staticmethod
    def _matches_uninit_pattern(normalized_message: str) -> bool:
        """javac/ECJ variants for definite assignment / uninitialised."""
        m = normalized_message
        return (
            "might not have been initialized" in m
            or "might not have been assigned" in m
            or "may not have been initialized" in m
            or "may not have been assigned" in m
        )

    @staticmethod
    def _matches_duplicate_pattern(normalized_message: str) -> bool:
        """Duplicate locals / redeclaration (wording varies by compiler)."""
        m = normalized_message
        if re.search(r"variable\s+\w+\s+is already defined", m):
            return True
        return (
            "is already defined in method" in m
            or "duplicate local variable" in m
            or "already defined in this block" in m
        )

    def _refine_syntax_with_context(
        self,
        normalized_message: str,
        error: dict,
        context_lower: str,
    ) -> Optional[GateBErrorType]:
        """Second-stage hints when primary rules yield SYNTAX_ERROR only."""
        m = normalized_message
        if self._matches_duplicate_pattern(m):
            if (
                "method" in m
                and "is already defined" in m
                and "variable" not in m
            ):
                return None
            return GateBErrorType.DUPLICATE_VARIABLE
        if self._matches_uninit_pattern(m):
            return GateBErrorType.UNINIT_VARIABLE
        if "@override" in context_lower and (
            "does not override" in m
            or "cannot be applied to given types" in m
        ):
            return GateBErrorType.WRONG_SIGNATURE
        return None

    def _log_syntax_error_observability(self, normalized_message: str, error: dict) -> None:
        """Debug telemetry for catch-all SYNTAX_ERROR (hash + tags + preview)."""
        fp = syntax_error_observability_fingerprint(normalized_message)
        tags = syntax_error_observability_tags(normalized_message)
        preview = normalized_message[:200]
        if len(normalized_message) > 200:
            preview = preview + "..."
        logger.debug(
            "Gate B SYNTAX_ERROR observability: fp=%s tags=%s file=%s line=%s preview=%r",
            fp,
            ",".join(tags),
            error.get("file_path", ""),
            error.get("line_number", 0),
            preview,
        )

    def _classify_error(self, error: dict) -> GateBErrorType:
        """Classify a javac CompileError into a GateBErrorType.

        Matching uses :func:`normalize_compiler_message` so Maven/javac
        prefixes and line breaks do not break substring rules. Original
        ``message`` is kept on ``error`` for prompts and symbol extraction.
        """
        raw_msg = error.get("message", "") or ""
        norm_msg = normalize_compiler_message(raw_msg)
        context_line = error.get("context_line", "") or ""
        context_lower = context_line.lower()

        if self._matches_uninit_pattern(norm_msg):
            return GateBErrorType.UNINIT_VARIABLE

        if "unreported exception" in norm_msg:
            return GateBErrorType.UNCHECKED_EXCEPTION

        if self._matches_duplicate_pattern(norm_msg):
            return GateBErrorType.DUPLICATE_VARIABLE

        if "cannot find symbol" in norm_msg:
            receiver = self._resolve_receiver_type(error)
            if receiver is not None and receiver.lower() in self._entity_class_names:
                return GateBErrorType.WRONG_ENTITY_GETTER
            if receiver is not None and receiver.lower() in self._ctx_class_names:
                return GateBErrorType.WRONG_CTX_GETTER
            if receiver is None:
                return GateBErrorType.MISSING_IMPORT
            refined = self._refine_syntax_with_context(norm_msg, error, context_lower)
            if refined is not None:
                return refined
            self._log_syntax_error_observability(norm_msg, error)
            return GateBErrorType.SYNTAX_ERROR

        if "incompatible types" in norm_msg:
            return GateBErrorType.TYPE_MISMATCH
        if "cannot be converted to" in norm_msg:
            return GateBErrorType.TYPE_MISMATCH
        if "bad operand types" in norm_msg:
            return GateBErrorType.TYPE_MISMATCH
        if "cannot be applied to given types" in norm_msg:
            if "@override" in context_lower:
                return GateBErrorType.WRONG_SIGNATURE
            decl = self._declaring_type_from_method_cannot_be_applied(norm_msg)
            if decl is not None:
                dlower = decl.lower()
                if dlower in self._entity_class_names:
                    return GateBErrorType.WRONG_ENTITY_GETTER
                if dlower in self._ctx_class_names:
                    return GateBErrorType.WRONG_CTX_GETTER
            return GateBErrorType.TYPE_MISMATCH

        if "does not override" in norm_msg:
            return GateBErrorType.WRONG_SIGNATURE

        if (
            "non-static variable" in norm_msg
            or "non-static method" in norm_msg
            or "cannot be referenced from a static context" in norm_msg
            or "local variable" in norm_msg and "accessed from within inner class" in norm_msg
        ):
            return GateBErrorType.SCOPE_ERROR

        refined = self._refine_syntax_with_context(norm_msg, error, context_lower)
        if refined is not None:
            return refined

        self._log_syntax_error_observability(norm_msg, error)
        return GateBErrorType.SYNTAX_ERROR

    def _classify_errors(
        self, errors: List[CompileError], service_code: str = ""
    ) -> List[dict]:
        """Classify a list of compile errors, returning classification dicts.

        ``service_code`` is forwarded to ``_resolve_method_name`` so that
        body-level errors (whose context_line is not a method signature) can
        be mapped to their enclosing method via line-number lookup.
        """
        classified: List[dict] = []
        for err in errors:
            error_dict = self._compile_error_to_dict(err)
            error_type = self._classify_error(error_dict)
            method_name = self._resolve_method_name(err, service_code)
            classified.append({
                "error": error_dict,
                "error_type": error_type,
                "method_name": method_name,
            })
        return classified

    # ------------------------------------------------------------------
    # Receiver type resolution
    # ------------------------------------------------------------------

    def _declaring_type_from_method_cannot_be_applied(self, norm_msg: str) -> Optional[str]:
        """Parse ``method foo in class Bar cannot be applied to given types`` → simple ``Bar``.

        javac emits the declaring type (sometimes FQN). Blueprint entity/context
        names are simple names, so we use the last ``.`` segment when present.
        """
        m = re.search(
            r"method\s+\w+\s+in\s+(?:class|interface)\s+([\w$.]+)\s+cannot\s+be\s+applied\s+to\s+given\s+types",
            norm_msg,
            re.IGNORECASE,
        )
        if not m:
            return None
        fq = m.group(1).strip()
        if "." in fq:
            return fq.rsplit(".", 1)[-1]
        return fq

    def _resolve_receiver_type(self, error: dict) -> Optional[str]:
        """Return the declared class name of the receiver at the error call site.

        Uses the error's context_line and message to determine whether the
        unresolved symbol is a method call on a typed receiver, or a bare
        class name reference (MISSING_IMPORT case).

        Returns:
          - A class name string if the receiver can be determined
          - None if the symbol is a bare class name (no receiver / no dot)
        """
        msg = error.get("message", "")
        context_line = error.get("context_line", "") or ""

        # Try to extract receiver from the context line.
        # Pattern: <receiver>.<method>( or <receiver>.<field>
        # We look for the symbol mentioned in the error and find its receiver.
        symbol = self._extract_symbol_from_message(msg)
        if not symbol:
            return None

        # If the context line contains a dot-qualified access like Foo.bar
        # where bar is the missing symbol, extract Foo as the receiver.
        # Pattern: <word>.<symbol>(
        pattern = rf"(\w+)\s*\.\s*{re.escape(symbol)}\s*\("
        match = re.search(pattern, context_line)
        if match:
            return match.group(1)

        # Also check for field access without parens: <word>.<symbol>
        pattern_field = rf"(\w+)\s*\.\s*{re.escape(symbol)}(?:\s|;|,|\))"
        match_field = re.search(pattern_field, context_line)
        if match_field:
            return match_field.group(1)

        # No dot-qualified access found — bare class name reference
        return None

    def _extract_symbol_from_message(self, msg: str) -> Optional[str]:
        """Extract the unresolved symbol name from a javac error message.

        Handles messages like:
          "cannot find symbol\n  symbol:   method getFoo()"
          "cannot find symbol\n  symbol:   variable bar"
          "cannot find symbol\n  symbol:   class Baz"
        """
        # Look for "symbol:" line in the message
        symbol_match = re.search(
            r"symbol:\s*(?:method|variable|class)\s+(\w+)", msg
        )
        if symbol_match:
            return symbol_match.group(1)

        # Fallback: look for quoted symbol
        quoted = re.search(r"symbol\s+(\w+)", msg)
        if quoted:
            return quoted.group(1)

        return None

    # ------------------------------------------------------------------
    # Correction prompt generation — per-type strategies
    # ------------------------------------------------------------------

    def _generate_correction_prompt(
        self, method: str, error_type: GateBErrorType, error: dict,
        service_code: str = "", iteration: int = 1,
    ) -> str:
        """Build a targeted correction prompt (platform header, beans, B.1 log, seeds)."""
        if service_code:
            raw_body, body_start = self._extract_method_body(service_code, method)
            broken_body = self._annotate_body_with_error(
                raw_body, error, body_start,
            ) if raw_body else ""
        else:
            raw_body = ""
            broken_body = ""
        history_text = self._format_repair_history(method)
        called_sigs = self._get_called_method_signatures(raw_body, service_code)
        phase1_text = self._format_phase1_corrections(method) if iteration == 1 else ""

        if error_type == GateBErrorType.WRONG_ENTITY_GETTER:
            base_prompt = self._prompt_wrong_entity_getter(method, error, broken_body, history_text)
        elif error_type == GateBErrorType.WRONG_CTX_GETTER:
            base_prompt = self._prompt_wrong_ctx_getter(method, error, broken_body, history_text)
        elif error_type == GateBErrorType.TYPE_MISMATCH:
            base_prompt = self._prompt_type_mismatch(method, error, broken_body, history_text)
        elif error_type == GateBErrorType.WRONG_SIGNATURE:
            base_prompt = self._prompt_wrong_signature(method, error, broken_body, history_text)
        elif error_type in (
            GateBErrorType.UNINIT_VARIABLE,
            GateBErrorType.SCOPE_ERROR,
        ):
            base_prompt = self._prompt_uninit_scope_combined(
                method, error, broken_body, history_text,
            )
        elif error_type == GateBErrorType.UNCHECKED_EXCEPTION:
            base_prompt = self._prompt_unchecked_exception(method, error, broken_body, history_text)
        elif error_type == GateBErrorType.DUPLICATE_VARIABLE:
            base_prompt = self._prompt_duplicate_variable(method, error, broken_body, history_text)
        else:
            base_prompt = self._prompt_syntax_error(
                method, error, broken_body, history_text, iteration=iteration,
            )

        suffix_parts = []
        if self._autowired_beans:
            suffix_parts.append(self._autowired_beans)
        if called_sigs:
            suffix_parts.append(called_sigs)
        if phase1_text:
            suffix_parts.append(phase1_text)
        if self._gate_d_feedback:
            suffix_parts.append(
                "## Prior Gate D compilation patterns (avoid repeating)\n"
                + self._gate_d_feedback
            )
        if self.config.get("preserve_sibling_signatures_hint", True):
            suffix_parts.append(self._sibling_signature_preservation_hint())
        suffix = ("\n\n" + "\n\n".join(suffix_parts)) if suffix_parts else ""
        base_prompt = self._platform_header + "\n" + base_prompt + suffix

        if self._seed_enabled:
            seed_ref = self._get_seed_reference(method)
            if seed_ref:
                logger.info(
                    f"Seed reference included in correction prompt for method '{method}' "
                    f"(error_type={error_type})"
                )
                return base_prompt + seed_ref

        return base_prompt


    def _prompt_wrong_entity_getter(
        self, method: str, error: dict,
        broken_body: str = "", history_text: str = "",
    ) -> str:
        """Inject the actual entity field list so the LLM uses the correct getter."""
        receiver = self._resolve_receiver_type(error)
        entity_fields = self._get_entity_fields(receiver)
        parts = [
            f"The method '{method}' has a compilation error:\n"
            f"  {error.get('message', '')}\n"
            f"  Line {error.get('line_number', '?')}: {error.get('context_line', '')}\n",
        ]
        if broken_body:
            parts.append(
                f"CURRENT BROKEN METHOD (what you need to fix — do NOT regenerate from scratch):\n"
                f"```java\n{broken_body}\n```\n"
            )
        if history_text:
            parts.append(f"PREVIOUS ATTEMPTS ON THIS METHOD (do not repeat these):\n{history_text}\n")
        parts.append(
            f"The entity class '{receiver}' has the following fields and getters:\n"
            f"{entity_fields}\n"
            f"Fix the method to use the correct getter name from the entity. "
            f"Return only the corrected method."
        )
        return "\n".join(parts)

    def _prompt_wrong_ctx_getter(
        self, method: str, error: dict,
        broken_body: str = "", history_text: str = "",
    ) -> str:
        """Inject the actual ProgramContext field list so the LLM uses the correct getter."""
        receiver = self._resolve_receiver_type(error)
        ctx_fields = self._get_ctx_fields(receiver)
        parts = [
            f"The method '{method}' has a compilation error:\n"
            f"  {error.get('message', '')}\n"
            f"  Line {error.get('line_number', '?')}: {error.get('context_line', '')}\n",
        ]
        if broken_body:
            parts.append(
                f"CURRENT BROKEN METHOD (fix this — do NOT regenerate from scratch):\n"
                f"```java\n{broken_body}\n```\n"
            )
        if history_text:
            parts.append(f"PREVIOUS ATTEMPTS ON THIS METHOD (do not repeat these):\n{history_text}\n")
        parts.append(
            f"The ProgramContext class '{receiver}' has the following fields "
            f"(JavaBean getXxx()/setXxx() convention):\n"
            f"{ctx_fields}\n"
            f"Fix the method to use the correct getter/setter name. "
            f"Return only the corrected method."
        )
        return "\n".join(parts)

    def _prompt_type_mismatch(
        self, method: str, error: dict,
        broken_body: str = "", history_text: str = "",
    ) -> str:
        """Inject FIELD_TYPES authority from the EnhancedVariableRegistry."""
        msg = error.get("message", "")
        field_info = self._get_field_type_authority(method, error)
        raw_error = error.get("raw_message", "") or error.get("full_message", "") or ""
        extra_lines = ""
        if raw_error and raw_error != msg:
            extra_lines = f"\nFull javac output:\n{raw_error}\n"
        parts = [
            f"The method '{method}' has a type mismatch error:\n"
            f"  {msg}\n"
            f"  Line {error.get('line_number', '?')}: {error.get('context_line', '')}\n"
            f"{extra_lines}",
        ]
        if broken_body:
            parts.append(
                f"CURRENT BROKEN METHOD (fix the type error — do NOT regenerate from scratch):\n"
                f"```java\n{broken_body}\n```\n"
            )
        if history_text:
            parts.append(f"PREVIOUS ATTEMPTS ON THIS METHOD (do not repeat these):\n{history_text}\n")
        parts.append(
            f"Authoritative field type information:\n{field_info}\n"
            f"Fix the method to use the correct types as specified. "
            f"Return only the corrected method."
        )
        return "\n".join(parts)

    def _prompt_wrong_signature(
        self, method: str, error: dict,
        broken_body: str = "", history_text: str = "",
    ) -> str:
        """Inject the correct method signature from the blueprint."""
        blueprint_sig = self._get_blueprint_signature(method)
        parts = [
            f"The method '{method}' has a signature error:\n"
            f"  {error.get('message', '')}\n"
            f"  Line {error.get('line_number', '?')}: {error.get('context_line', '')}\n",
        ]
        if broken_body:
            parts.append(
                f"CURRENT BROKEN METHOD (fix the signature — do NOT regenerate from scratch):\n"
                f"```java\n{broken_body}\n```\n"
            )
        if history_text:
            parts.append(f"PREVIOUS ATTEMPTS ON THIS METHOD (do not repeat these):\n{history_text}\n")
        parts.append(
            f"The correct method signature from the blueprint is:\n"
            f"  {blueprint_sig}\n"
            f"Fix the method to match this signature exactly. "
            f"Return only the corrected method."
        )
        return "\n".join(parts)

    def _prompt_uninit_scope_combined(
        self, method: str, error: dict,
        broken_body: str = "", history_text: str = "",
    ) -> str:
        """Uninitialised / scope — registry init + optional try-block scope (shared strategy)."""
        msg = error.get("message", "")
        var_match = re.search(
            r"variable\s+(\w+)\s+(?:might|may)\s+not", msg, re.IGNORECASE,
        )
        if not var_match:
            var_match = re.search(r"variable\s+(\w+)\s", msg)
        var_name = var_match.group(1) if var_match else ""
        java_type = self._get_var_type_from_registry(var_name) if var_name else "Object"
        zero_val = self._get_zero_value(java_type)

        parts = [
            f"The method '{method}' has a compilation error:\n"
            f"  {msg}\n"
            f"  Line {error.get('line_number', '?')}: {error.get('context_line', '')}\n",
        ]
        if broken_body:
            parts.append(
                f"CURRENT BROKEN METHOD:\n"
                f"```java\n{broken_body}\n```\n"
            )
        if history_text:
            parts.append(f"PREVIOUS ATTEMPTS (do not repeat):\n{history_text}\n")
        if var_name:
            parts.append(
                f"Variable requiring initialisation: '{var_name}'\n"
                f"  Authoritative Java type: {java_type}\n"
                f"  Correct zero/default value: {zero_val}\n"
            )
        parts.append(
            f"Ensure '{var_name or 'the variable'}' is declared and initialised "
            f"to {zero_val} before all code paths that use it. "
            f"If the error is due to scope (e.g. declaration inside a try block "
            f"but used outside), move the declaration so it is visible and "
            f"initialised on every path. "
            f"Return only the corrected method."
        )
        return "\n".join(parts)

    def _prompt_unchecked_exception(
        self, method: str, error: dict,
        broken_body: str = "", history_text: str = "",
    ) -> str:
        """Unchecked exception — blueprint signature for throws vs try-catch."""
        msg = error.get("message", "")
        exc_match = re.search(r"unreported exception\s+([\w.]+)", msg)
        exc_class = exc_match.group(1).split(".")[-1] if exc_match else "Exception"
        blueprint_sig = self._get_blueprint_signature(method)

        parts = [
            f"The method '{method}' has an unchecked exception error:\n"
            f"  {msg}\n"
            f"  Line {error.get('line_number', '?')}: {error.get('context_line', '')}\n",
        ]
        if broken_body:
            parts.append(
                f"CURRENT BROKEN METHOD:\n"
                f"```java\n{broken_body}\n```\n"
            )
        if history_text:
            parts.append(f"PREVIOUS ATTEMPTS (do not repeat):\n{history_text}\n")
        parts.append(
            f"Exception that must be handled: {exc_class}\n"
            f"Blueprint method signature: {blueprint_sig}\n\n"
            f"Choose ONE: (A) add 'throws {exc_class}' if appropriate, or "
            f"(B) try-catch locally. Return only the corrected method."
        )
        return "\n".join(parts)

    def _prompt_duplicate_variable(
        self, method: str, error: dict,
        broken_body: str = "", history_text: str = "",
    ) -> str:
        """Duplicate variable — remove the second declaration."""
        msg = error.get("message", "")
        var_match = re.search(r"variable\s+(\w+)\s+is already defined", msg)
        var_name = var_match.group(1) if var_match else ""

        parts = [
            f"The method '{method}' has a duplicate variable error:\n"
            f"  {msg}\n"
            f"  Line {error.get('line_number', '?')}: {error.get('context_line', '')}\n",
        ]
        if broken_body:
            parts.append(
                f"CURRENT BROKEN METHOD:\n"
                f"```java\n{broken_body}\n```\n"
            )
        if history_text:
            parts.append(f"PREVIOUS ATTEMPTS (do not repeat):\n{history_text}\n")
        parts.append(
            f"Remove the duplicate declaration of '{var_name or 'the variable'}' "
            f"in the same scope. Return only the corrected method."
        )
        return "\n".join(parts)

    def _prompt_syntax_error(
        self, method: str, error: dict,
        broken_body: str = "", history_text: str = "",
        iteration: int = 1,
    ) -> str:
        """Fix a syntax or unclassified error.

        Iteration 1: compact IR summary only (smaller prompt, faster).
        Iteration 2+: includes full IR paragraph as ground truth so the
        LLM can cross-reference the original COBOL logic.
        """
        ir_paragraph = self._get_ir_paragraph(method)
        ir_summary = self._get_ir_summary(method)
        has_history = bool(history_text)
        include_full_ir = iteration >= 2 or has_history

        parts = [
            f"The method '{method}' has a compilation error:\n"
            f"  {error.get('message', '')}\n"
            f"  Line {error.get('line_number', '?')}: {error.get('context_line', '')}\n",
        ]

        if broken_body:
            parts.append(
                f"CURRENT BROKEN METHOD:\n"
                f"```java\n{broken_body}\n```\n"
            )
            if ir_summary:
                parts.append(f"COBOL PARAGRAPH SUMMARY:\n  {ir_summary}\n")

            if has_history:
                parts.append(
                    f"PREVIOUS ATTEMPTS (all failed — try a different approach):\n"
                    f"{history_text}\n"
                )
            if include_full_ir and ir_paragraph:
                parts.append(
                    f"COBOL IR GROUND TRUTH (full — use this to verify your fix):\n"
                    f"{ir_paragraph}\n"
                )
            parts.append(
                "Fix the compilation error shown above. Do not change logic that is "
                "already correct. Return only the corrected method."
            )
        else:
            if ir_summary:
                parts.append(f"COBOL PARAGRAPH SUMMARY:\n  {ir_summary}\n")
            if has_history:
                parts.append(
                    f"PREVIOUS ATTEMPTS (all failed — try a different approach):\n"
                    f"{history_text}\n"
                )
            parts.append(
                f"Re-generate this method from the following COBOL IR ground truth:\n"
                f"{ir_paragraph}\n"
                f"Produce valid Java that compiles cleanly. Return only the method."
            )

        return "\n".join(parts)

    # ------------------------------------------------------------------
    # Class-header correction
    # ------------------------------------------------------------------

    # Sentinel returned by _resolve_method_name when the error is in the
    # class header zone (before any method declaration).
    CLASS_HEADER_SENTINEL = "__class_header__"

    _JAVAX_TO_JAKARTA: Dict[str, str] = {
        "javax.persistence": "jakarta.persistence",
        "javax.transaction": "jakarta.transaction",
        "javax.validation": "jakarta.validation",
        "javax.annotation": "jakarta.annotation",
        "javax.inject": "jakarta.inject",
        "javax.servlet": "jakarta.servlet",
        "javax.ws.rs": "jakarta.ws.rs",
        "javax.enterprise": "jakarta.enterprise",
    }

    def _fix_javax_imports(self, service_code: str) -> tuple:
        """Deterministically replace javax.* imports with jakarta.* equivalents.

        Returns (updated_code, count_of_replacements).
        """
        count = 0
        for javax_pkg, jakarta_pkg in self._JAVAX_TO_JAKARTA.items():
            if javax_pkg in service_code:
                service_code = service_code.replace(javax_pkg, jakarta_pkg)
                count += 1
                logger.info(
                    "Deterministic javax→jakarta fix: %s → %s",
                    javax_pkg,
                    jakarta_pkg,
                )
        return service_code, count

    _CLASS_NAME_MISMATCH_RE = re.compile(
        r"Class name '(\w+)' does not match file name '(\w+)'"
    )

    def _fix_class_name_mismatch(
        self, service_code: str, error: dict,
    ) -> Optional[str]:
        """Deterministically rename the class when it doesn't match the file name.

        Detects the validator message "Class name 'X' does not match file
        name 'Y'" and replaces all whole-word occurrences of X with Y
        (class declaration, constructors, logger references, etc.).
        Returns ``None`` if the error is not a class-name mismatch.
        """
        msg = error.get("message", "")
        m = self._CLASS_NAME_MISMATCH_RE.search(msg)
        if not m:
            return None
        wrong_name = m.group(1)
        expected_name = m.group(2)
        fixed = re.sub(r'\b' + re.escape(wrong_name) + r'\b', expected_name, service_code)
        if fixed != service_code:
            logger.info(
                "Deterministic class-name fix: renamed '%s' -> '%s' (all occurrences)",
                wrong_name, expected_name,
            )
            return fixed
        return None

    def _extract_class_header(self, service_code: str) -> str:
        """Extract the class header block: everything up to and including
        the opening brace of the class declaration.

        Returns the header text, or the first 60 lines as a fallback.
        """
        # Find the opening brace of the class body
        class_body_match = re.search(
            r'(?:public|protected|private)?\s*(?:abstract\s+)?(?:final\s+)?'
            r'class\s+\w[\w<>]*(?:\s+extends\s+[\w<>]+)?'
            r'(?:\s+implements\s+[\w<>,\s]+)?\s*\{',
            service_code,
        )
        if class_body_match:
            # Include all field declarations up to the first method signature
            method_match = re.search(
                r'(?:public|protected|private)\s+(?:static\s+)?(?:final\s+)?'
                r'\w[\w<>\[\],\s]*\s+\w+\s*\(',
                service_code[class_body_match.end():],
            )
            if method_match:
                end = class_body_match.end() + method_match.start()
                return service_code[:end].strip()
            return service_code[:class_body_match.end()].strip()

        # Fallback: first 60 lines
        lines = service_code.splitlines()
        return "\n".join(lines[:60])

    def _apply_class_header_replacement(
        self, service_code: str, new_header: str
    ) -> Optional[str]:
        """Replace the class header block in service_code with new_header.

        Strips Markdown fences from new_header before splicing.
        RCA FIX: Strips trailing `}` from header-only LLM response to avoid
        premature class closure (methods ending up outside class body).
        Locates the first method declaration as the splice boundary —
        everything before it is replaced, everything from it onward is kept.
        Returns None if the boundary cannot be found.
        """
        # Strip markdown fences
        clean = re.sub(r"^```(?:java|Java)?\s*\n", "", new_header.strip(), flags=re.MULTILINE)
        clean = re.sub(r"\n```\s*$", "", clean, flags=re.MULTILINE).strip()

        # Find first method declaration (splice boundary)
        method_match = re.search(
            r'(?:public|protected|private)\s+(?:static\s+)?(?:final\s+)?'
            r'\w[\w<>\[\],\s]*\s+\w+\s*\(',
            service_code,
        )
        if not method_match:
            if re.search(
                r"(?:public|protected|private)?\s*(?:abstract\s+)?(?:final\s+)?"
                r"class\s+\w[\w<>]*(?:\s+extends\s+[\w<>]+)?"
                r"(?:\s+implements\s+[\w<>,\s]+)?\s*\{",
                clean,
            ):
                logger.info(
                    "_apply_class_header_replacement: no method declaration found; "
                    "using cleaned class-level replacement as full file"
                )
                return clean
            logger.warning("_apply_class_header_replacement: no method declaration found")
            return None

        # Check whether the LLM returned just the header or the full file
        if re.search(
            r'(?:public|protected|private)\s+(?:static\s+)?(?:final\s+)?'
            r'\w[\w<>\[\],\s]*\s+\w+\s*\(',
            clean,
        ):
            # LLM returned full file — use as-is after fence strip
            return clean

        # LLM returned header only — splice through the class block's real close.
        class_open = re.search(
            r"(?:public|protected|private)?\s*(?:abstract\s+)?(?:final\s+)?"
            r"class\s+\w[\w<>]*(?:\s+extends\s+[\w<>]+)?"
            r"(?:\s+implements\s+[\w<>,\s]+)?\s*\{",
            clean,
        )
        if not class_open:
            logger.warning(
                "_apply_class_header_replacement: no class opening brace in LLM header",
            )
            return None
        open_idx = class_open.end() - 1
        close_after = scan_balanced_brace(clean, open_idx)
        if close_after < 0:
            logger.warning(
                "_apply_class_header_replacement: unbalanced braces in LLM header",
            )
            return None
        header_without_close = clean[: close_after - 1].rstrip()
        return header_without_close + "\n\n" + service_code[method_match.start():]

    def _get_entity_fields(self, entity_name: Optional[str]) -> str:
        """Return a formatted list of fields for the given entity class."""
        if not entity_name:
            return "(entity not found)"
        for entity in self.blueprint.get("entities", []):
            name = entity.get("class_name") or entity.get("name", "") if isinstance(entity, dict) else str(entity)
            if name == entity_name and isinstance(entity, dict):
                fields = entity.get("fields", [])
                lines = []
                for f in fields:
                    if isinstance(f, dict):
                        fname = f.get("name", "unknown")
                        ftype = f.get("type", "Object")
                        lines.append(f"  - {ftype} get{fname[0].upper()}{fname[1:]}()")
                    else:
                        lines.append(f"  - {f}")
                return "\n".join(lines) if lines else "(no fields found)"
        return f"(entity '{entity_name}' not found in blueprint)"

    def _get_ctx_fields(self, ctx_class_name: Optional[str]) -> str:
        """Return a formatted list of fields for the given ProgramContext class.

        Looks up the context class definition in the blueprint, then falls
        back to WORKING-STORAGE variables from the IR data_model.
        """
        if not ctx_class_name:
            return "(context class not found)"

        # 1. Try blueprint context_fields
        ctx_fields = self.blueprint.get("context_fields") or []
        if ctx_fields:
            lines = []
            for f in ctx_fields:
                if isinstance(f, dict):
                    fname = f.get("name", "unknown")
                    ftype = f.get("type", "Object")
                    lines.append(f"  - {ftype} get{fname[0].upper()}{fname[1:]}()")
                else:
                    lines.append(f"  - {f}")
            if lines:
                return "\n".join(lines)

        # 2. Fall back to IR data_model records (WORKING-STORAGE variables)
        data_model = self.ir_data.get("data_model") or self.ir_data.get("data_division") or {}
        records = data_model.get("records") or data_model.get("working_storage") or []
        if records:
            lines = []
            for rec in records[:30]:  # limit to 30 fields
                if isinstance(rec, dict):
                    fname = rec.get("java_name") or rec.get("name", "unknown")
                    ftype = rec.get("java_type") or rec.get("type", "Object")
                    lines.append(f"  - {ftype} get{fname[0].upper()}{fname[1:]}()")
            if lines:
                return "\n".join(lines)

        return f"(fields for context class '{ctx_class_name}' not found)"

    def _get_field_type_authority(self, method: str, error: dict) -> str:
        """Query the EnhancedVariableRegistry for authoritative type info."""
        if self.enhanced_registry is None:
            return "(no registry available)"
        # Try to extract field name from the error context
        context_line = error.get("context_line", "") or ""
        # Look for variable names in the context
        try:
            if hasattr(self.enhanced_registry, "get_field_type"):
                # Try to find relevant field names from the IR
                ir_para = self._find_ir_paragraph(method)
                if ir_para:
                    fields = ir_para.get("referenced_fields", [])
                    info_lines = []
                    for field_name in fields[:10]:  # limit to 10 fields
                        ftype = self.enhanced_registry.get_field_type(field_name)
                        tags = []
                        if hasattr(self.enhanced_registry, "get_semantic_tags"):
                            tags = self.enhanced_registry.get_semantic_tags(field_name) or []
                        if ftype:
                            line = f"  {field_name}: {ftype}"
                            if tags:
                                try:
                                    from shared.semantic_tags import (
                                        format_tags_for_prompt,
                                        java_hint_for_tags,
                                    )

                                    tag_str = format_tags_for_prompt(tags)
                                    hint = java_hint_for_tags(tags)
                                    if tag_str:
                                        line += f"  (semantic: {tag_str}"
                                        if hint:
                                            line += f" — {hint}"
                                        line += ")"
                                except Exception:
                                    line += f"  (semantic tags: {', '.join(tags)})"
                            info_lines.append(line)
                    if info_lines:
                        return "\n".join(info_lines)
        except Exception:
            logger.debug(f"Failed to query registry for method {method}")
        return f"(type info unavailable for method '{method}')"

    def _get_blueprint_signature(self, method: str) -> str:
        """Look up the correct method signature from the blueprint."""
        for svc in self.blueprint.get("services", []):
            if not isinstance(svc, dict):
                continue
            for m in svc.get("methods", []):
                if isinstance(m, dict):
                    m_name = m.get("method_name") or m.get("name", "")
                    if m_name == method:
                        sig = m.get("signature", "")
                        if sig:
                            return sig
        return f"(signature for '{method}' not found in blueprint)"

    # ------------------------------------------------------------------
    # Repair history — context injection for thoughtful LLM correction
    # ------------------------------------------------------------------

    _scan_balanced_brace = staticmethod(scan_balanced_brace)
    _find_method_span = staticmethod(find_method_span)
    _extract_java_method_from_response = staticmethod(extract_java_method_from_response)

    def _extract_method_body(
        self, service_code: str, method_name: str,
    ) -> tuple:
        """Extract the current (possibly broken) method body from service_code.

        Returns ``(method_text, start_line)`` where *start_line* is the
        1-indexed file line number of the first line of the extracted text.
        Returns ``("", 0)`` if the method cannot be located.
        """
        span = find_method_span(service_code, method_name)
        if span is None:
            return "", 0
        sig_start, body_open_idx = span
        pos = scan_balanced_brace(service_code, body_open_idx)
        if pos < 0:
            return "", 0
        start_line = service_code[:sig_start].count("\n") + 1
        return service_code[sig_start:pos].strip(), start_line

    @staticmethod
    def _annotate_body_with_error(
        body: str, error: dict, body_start_line: int,
    ) -> str:
        """Add line numbers and an inline ``>>>`` marker on the error line.

        Mirrors Gate D's ``annotate_body_with_errors`` but tailored for
        Gate B's single-error-per-prompt pattern.  When the error line
        falls within the body, it is highlighted with ``>>>`` and the
        error message is appended inline so the LLM sees exactly where
        the bug is without cross-referencing a separate error list.
        """
        if body_start_line <= 0 or not body:
            return body
        error_line = error.get("line_number", 0)
        error_msg = error.get("message", "")
        lines = body.splitlines()
        annotated: list = []
        for idx, line in enumerate(lines):
            file_line = body_start_line + idx
            if file_line == error_line and error_line > 0:
                annotated.append(
                    f"{file_line:>6} | >>> {line}  // ERROR: {error_msg}"
                )
            else:
                annotated.append(f"{file_line:>6} |     {line}")
        return "\n".join(annotated)

    def _format_repair_history(
        self, method_name: str, max_attempts: int = 0,
    ) -> str:
        """Return a human-readable summary of repair attempts for a method.

        When ``max_attempts`` > 0, only the last *max_attempts* entries are kept.
        """
        attempts = self._repair_history.get(method_name, [])
        if not attempts:
            return ""
        if max_attempts > 0:
            attempts = attempts[-max_attempts:]
        lines = []
        for a in attempts:
            lines.append(
                f"  Iteration {a.iteration}: tried '{a.approach}' "
                f"for error '{a.error_message[:80]}' -> outcome: {a.outcome}"
            )
        return "\n".join(lines)

    def _record_repair_attempt(
        self,
        method_name: str,
        error_type: GateBErrorType,
        error_message: str,
        approach: str,
        iteration: int,
        outcome: str = "unknown",
    ) -> None:
        """Append a RepairAttempt to the method's repair history."""
        if method_name not in self._repair_history:
            self._repair_history[method_name] = []
        self._repair_history[method_name].append(
            RepairAttempt(
                iteration=iteration,
                error_type=error_type.value,
                error_message=error_message,
                approach=approach,
                outcome=outcome,
            )
        )

    def _update_repair_outcomes(
        self,
        prev_errors: Dict[str, List[str]],
        new_errors: Dict[str, List[str]],
        corrected_methods: Set[str],
    ) -> None:
        """Backfill outcomes for the most recent repair attempts.

        Called after each recompile.  Compares error sets before and after
        correction to determine whether each attempt resolved, changed, or
        had no effect on the method's errors.

        ``prev_errors`` and ``new_errors`` are dicts mapping method_name to
        a list of error message strings (from ``_errors_by_method``).
        """
        for method_name in corrected_methods:
            attempts = self._repair_history.get(method_name, [])
            if not attempts:
                continue
            # Find the most recent attempt with outcome "unknown"
            for attempt in reversed(attempts):
                if attempt.outcome == "unknown":
                    prev = set(prev_errors.get(method_name, []))
                    curr = set(new_errors.get(method_name, []))
                    if not curr:
                        attempt.outcome = "resolved"
                    elif curr == prev:
                        attempt.outcome = "same_error"
                    else:
                        attempt.outcome = "different_error"
                    break

    def _errors_by_method(
        self, errors: List[CompileError], service_code: str = ""
    ) -> Dict[str, List[str]]:
        """Group compile errors by resolved method name.

        Returns a dict mapping method_name -> list of error message strings.
        Used by ``_update_repair_outcomes`` to compare before/after states.
        ``service_code`` is forwarded to ``_resolve_method_name`` for accurate
        line-number-based method resolution.
        """
        result: Dict[str, List[str]] = {}
        for err in errors:
            method_name = self._resolve_method_name(err, service_code)
            if not method_name:
                continue
            msg = err.message if isinstance(err, CompileError) else err.get("message", "")
            result.setdefault(method_name, []).append(msg)
        return result

    @staticmethod
    def _describe_approach(error_type: GateBErrorType) -> str:
        """Return a short human-readable description of the correction strategy.

        Used to populate ``RepairAttempt.approach`` so repair history is
        readable in subsequent prompts.
        """
        descriptions = {
            GateBErrorType.WRONG_ENTITY_GETTER:  "inject entity field list and fix getter name",
            GateBErrorType.WRONG_CTX_GETTER:     "inject context field list and fix getter/setter name",
            GateBErrorType.TYPE_MISMATCH:        "inject authoritative field types and fix type usage",
            GateBErrorType.WRONG_SIGNATURE:      "inject blueprint signature and align method signature",
            GateBErrorType.UNINIT_VARIABLE:      "inject registry type and add correct initialisation",
            GateBErrorType.UNCHECKED_EXCEPTION:  "inject blueprint sig and add throws clause or try-catch",
            GateBErrorType.DUPLICATE_VARIABLE:   "identify and remove duplicate variable declaration",
            GateBErrorType.SCOPE_ERROR:          "move variable declaration before enclosing try block",
            GateBErrorType.MISSING_IMPORT:       "deterministic import resolution (no LLM)",
            GateBErrorType.SYNTAX_ERROR:         "fix syntax error using broken body + IR summary",
        }
        return descriptions.get(error_type, "unknown approach")

    def _get_ir_paragraph(self, method: str) -> str:
        """Retrieve the COBOL IR paragraph for a method as a formatted string."""
        para = self._find_ir_paragraph(method)
        if para:
            return str(para)
        return f"(IR paragraph for '{method}' not found)"

    def _get_ir_summary(self, method: str) -> str:
        """Compact one-line summary of what the COBOL paragraph does (SYNTAX_ERROR prompts)."""
        para = self._find_ir_paragraph(method)
        if not para:
            return ""
        stmts = para.get("statements", [])
        stmt_types = [
            s.get("stype") or s.get("type", "?")
            for s in stmts[:8]
        ]
        name = para.get("name", method)
        summary = (
            f"COBOL paragraph '{name}' — {len(stmts)} statement(s): "
            f"{', '.join(stmt_types[:5])}"
        )
        if len(stmts) > 5:
            summary += " ..."
        return summary

    def _get_var_type_from_registry(self, var_name: str) -> str:
        """Query EnhancedVariableRegistry (or IR data_model) for a variable's Java type."""
        if self.enhanced_registry is not None:
            try:
                if hasattr(self.enhanced_registry, "get_field_type"):
                    ftype = self.enhanced_registry.get_field_type(var_name)
                    if ftype:
                        return str(ftype)
            except Exception:
                pass

        data_model = self.ir_data.get("data_model") or self.ir_data.get("data_division") or {}
        for store in ("records", "working_storage", "local_storage"):
            for rec in data_model.get(store, []):
                if not isinstance(rec, dict):
                    continue
                rname = rec.get("java_name") or rec.get("name", "")
                if rname and (rname == var_name or rname.lower() == var_name.lower()):
                    return rec.get("java_type") or rec.get("type", "Object")

        return "Object"

    @staticmethod
    def _get_zero_value(java_type: str) -> str:
        """Return the correct Java zero/default value for a given type."""
        t = java_type.strip()
        if t in ("int", "short", "byte", "long"):
            return "0"
        if t == "double":
            return "0.0"
        if t == "float":
            return "0.0f"
        if t == "boolean":
            return "false"
        if t == "char":
            return "'\\0'"
        if "BigDecimal" in t:
            return "BigDecimal.ZERO"
        if "BigInteger" in t:
            return "BigInteger.ZERO"
        if t == "String":
            return '""'
        if t.startswith("List") or t.startswith("ArrayList"):
            return "new ArrayList<>()"
        if t.startswith("Map") or t.startswith("HashMap"):
            return "new HashMap<>()"
        return "null"

    def _format_phase1_corrections(self, method: str) -> str:
        """Format Gate B.1 correction log for iteration-1 prompt injection."""
        corrections = self._phase1_corrections.get(method, [])
        if not corrections:
            return ""
        lines = [f"  - {c}" for c in corrections[:5]]
        return (
            "Gate B.1 (generation phase) already applied these corrections "
            "to this method — do NOT redo them:\n"
            + "\n".join(lines)
            + "\nFocus only on the new compilation error shown above.\n"
        )

    def _find_ir_paragraph(self, method: str) -> Optional[dict]:
        """Find the IR paragraph dict matching a method name."""
        paragraphs = (
            self.ir_data
            .get("procedure_division", {})
            .get("paragraphs", [])
        )
        for para in paragraphs:
            para_name = para.get("name", "")
            # Match by paragraph name or derived method name
            if para_name == method or self._paragraph_to_method(para_name) == method:
                return para
        return None

    def _get_seed_reference(self, method: str) -> Optional[str]:
        """Get cached seed reference for a CICS-related method.

        The Seed_Cache is keyed by Java method name. Since GateBDeepAgent
        already knows the Java method name it is fixing, the lookup is direct.

        CICS-relatedness is verified via _find_ir_paragraph() to avoid
        injecting seed references for non-CICS methods.
        """
        snippet = self._seed_cache.get(method)
        if not snippet:
            return None

        # Verify method is CICS-related before injecting reference.
        paragraph = self._find_ir_paragraph(method)
        if paragraph is None:
            # Name collision or stale cache — do NOT trust the cache.
            msg = (
                f"Seed cache hit for method '{method}' but CICS verification failed: "
                "_find_ir_paragraph() returned None. Skipping seed injection."
            )
            logger.warning(msg)
            if _loguru_logger is not None:
                _loguru_logger.warning(msg)
            return None

        statements = paragraph.get("statements", [])
        has_cics = any(
            s.get("stmt_type") == "EXEC_CICS"
            or "cics_context" in s.get("metadata", {})
            for s in statements
        )
        if not has_cics:
            return None

        return (
            "\n\n## KNOWN-GOOD REFERENCE — use this as the correct implementation"
            "\n\n```java\n" + snippet + "\n```"
        )

    @staticmethod
    def _paragraph_to_method(paragraph_name: str) -> str:
        """Convert a COBOL paragraph name to a Java method name (best effort).
        Uses NamingUtils to avoid Object method overrides (e.g. finalize -> doFinalize).
        """
        from utils.naming_utils import NamingUtils
        return NamingUtils.paragraph_to_method_name(paragraph_name)

    # ------------------------------------------------------------------
    # Stubbing
    # ------------------------------------------------------------------

    def _stub_method(self, service_code: str, method_name: str) -> str:
        """Replace a method body with UnsupportedOperationException.

        Finds the method in the source and replaces its body with a single
        throw statement.
        """
        span = self._find_method_span(service_code, method_name)
        if span is None:
            logger.warning(f"Could not find method '{method_name}' to stub")
            return service_code

        sig_start, body_open_idx = span
        pos = self._scan_balanced_brace(service_code, body_open_idx)
        if pos < 0:
            logger.warning(f"Unbalanced braces for method '{method_name}'")
            return service_code

        # Replace the body
        stub_body = (
            '{\n        throw new UnsupportedOperationException('
            f'"Method {method_name} stubbed by Gate B Deep Agent"'
            ');\n    }'
        )
        new_code = service_code[:body_open_idx] + stub_body + service_code[pos:]
        logger.info(f"Stubbed method '{method_name}' with UnsupportedOperationException")
        return new_code

    def _stub_all_failing_methods(
        self, service_code: str, errors: List[CompileError]
    ) -> tuple:
        """Stub all methods that have compilation errors (SIMPLE tier path).

        Entry-point methods are excluded from stubbing (same policy as the
        STANDARD/COMPLEX loop) to preserve the service's public interface.

        Returns (updated_code, list_of_stubbed_method_names).
        """
        methods_to_stub: Set[str] = set()
        for err in errors:
            method_name = self._resolve_method_name(err, service_code)
            if method_name and method_name != self.CLASS_HEADER_SENTINEL:
                methods_to_stub.add(method_name)

        stubbed: List[str] = []
        current_code = service_code
        for method_name in sorted(methods_to_stub):
            if self._is_entry_point_method(method_name):
                logger.info(
                    "Gate B SIMPLE: suppressing stub for entry-point '%s' "
                    "— deferring to Gate D",
                    method_name,
                )
                continue
            current_code = self._stub_method(current_code, method_name)
            stubbed.append(method_name)

        return current_code, stubbed

    # ------------------------------------------------------------------
    # MISSING_IMPORT handling — B.8 deterministic delegation
    # ------------------------------------------------------------------

    def _handle_missing_import(self, service_code: str, error: dict) -> tuple:
        """Handle MISSING_IMPORT by delegating to B.8 deterministically.

        No LLM call is made — the import is resolved and injected
        using the existing GuaranteedPostLLMValidation / healing module.

        Returns (updated_code, resolved: bool).
        """
        msg = error.get("message", "")
        symbol = self._extract_symbol_from_message(msg)
        if not symbol:
            return service_code, False

        # Try to find the correct import from the classpath / known imports
        import_stmt = self._resolve_import_for_class(symbol)
        if import_stmt:
            service_code = self._inject_import(service_code, import_stmt)
            logger.info(
                f"Resolved MISSING_IMPORT for '{symbol}' -> '{import_stmt}' (B.8 deterministic)"
            )
            return service_code, True
        else:
            logger.warning(
                f"Could not resolve import for '{symbol}' — B.8 delegation failed"
            )
            return service_code, False

    def _resolve_import_for_class(self, class_name: str) -> Optional[str]:
        """Resolve the fully qualified import statement for a class name.

        Checks the blueprint, known framework imports, and entity names.
        """
        dto_pkg = (self.blueprint.get("dto_package") or "").strip()
        if dto_pkg and class_name.endswith("ProgramContext"):
            return f"import {dto_pkg}.{class_name};"

        if class_name == "DataAccessResourceFailureException":
            return "import org.springframework.dao.DataAccessResourceFailureException;"

        exc_pkg = (self.blueprint.get("exception_package") or "").strip()
        if exc_pkg and class_name in (
            "BusinessException",
            "ValidationException",
            "RecordNotFoundException",
        ):
            return f"import {exc_pkg}.{class_name};"

        # Check entities
        for entity in self.blueprint.get("entities", []):
            name = entity.get("class_name") or entity.get("name", "") if isinstance(entity, dict) else str(entity)
            if name == class_name and isinstance(entity, dict):
                package = entity.get("package", "")
                if package:
                    return f"import {package}.{class_name};"

        common_imports = {
            "BigDecimal": "import java.math.BigDecimal;",
            "BigInteger": "import java.math.BigInteger;",
            "RoundingMode": "import java.math.RoundingMode;",
            "MathContext": "import java.math.MathContext;",
            "List": "import java.util.List;",
            "ArrayList": "import java.util.ArrayList;",
            "LinkedList": "import java.util.LinkedList;",
            "Map": "import java.util.Map;",
            "HashMap": "import java.util.HashMap;",
            "TreeMap": "import java.util.TreeMap;",
            "LinkedHashMap": "import java.util.LinkedHashMap;",
            "Set": "import java.util.Set;",
            "HashSet": "import java.util.HashSet;",
            "TreeSet": "import java.util.TreeSet;",
            "Collections": "import java.util.Collections;",
            "Arrays": "import java.util.Arrays;",
            "Objects": "import java.util.Objects;",
            "Comparator": "import java.util.Comparator;",
            "Optional": "import java.util.Optional;",
            "Stream": "import java.util.stream.Stream;",
            "Collectors": "import java.util.stream.Collectors;",
            "IntStream": "import java.util.stream.IntStream;",
            "LocalDate": "import java.time.LocalDate;",
            "LocalDateTime": "import java.time.LocalDateTime;",
            "LocalTime": "import java.time.LocalTime;",
            "ZonedDateTime": "import java.time.ZonedDateTime;",
            "ZoneId": "import java.time.ZoneId;",
            "Instant": "import java.time.Instant;",
            "DateTimeFormatter": "import java.time.format.DateTimeFormatter;",
            "Pattern": "import java.util.regex.Pattern;",
            "Matcher": "import java.util.regex.Matcher;",
            "UUID": "import java.util.UUID;",
            "Logger": "import org.slf4j.Logger;",
            "LoggerFactory": "import org.slf4j.LoggerFactory;",
            "StringUtils": "import org.apache.commons.lang3.StringUtils;",
            "Transactional": "import org.springframework.transaction.annotation.Transactional;",
            "Service": "import org.springframework.stereotype.Service;",
            "Autowired": "import org.springframework.beans.factory.annotation.Autowired;",
            "Entity": "import jakarta.persistence.Entity;",
            "Repository": "import org.springframework.stereotype.Repository;",
        }
        hit = common_imports.get(class_name)
        if hit:
            return hit
        fqn = self._scan_classpath_for_simple_name(class_name)
        if fqn:
            return f"import {fqn};"
        return None

    def _fqn_pref_rank(self, fqn: str) -> int:
        if fqn.startswith("java."):
            return 0
        if fqn.startswith("javax.") or fqn.startswith("jakarta."):
            return 1
        if fqn.startswith("org.springframework."):
            return 2
        if fqn.startswith("org.apache.commons."):
            return 3
        return 10

    def _scan_classpath_for_simple_name(self, simple: str) -> Optional[str]:
        """Resolve a simple class name to FQN using ``self.classpath`` (jars + dirs)."""
        if simple in self._classpath_import_cache:
            cached = self._classpath_import_cache[simple]
            return cached
        if (
            not (self.classpath or "").strip()
            or not simple
            or not simple[0].isupper()
        ):
            self._classpath_import_cache[simple] = None
            return None
        tail = f"{simple}.class"
        hits: List[str] = []
        for raw in self.classpath.split(os.pathsep):
            ent = raw.strip()
            if not ent:
                continue
            p = Path(os.path.normpath(ent))
            try:
                if p.is_file() and p.suffix.lower() == ".jar":
                    with zipfile.ZipFile(p, "r") as zf:
                        for n in zf.namelist():
                            if n.endswith("/" + tail) or n == tail:
                                base = n[:-6].replace("/", ".")
                                hits.append(base)
                elif p.is_dir():
                    for f in p.rglob(tail):
                        try:
                            rel = f.relative_to(p)
                        except ValueError:
                            continue
                        fq = rel.with_suffix("").as_posix().replace("/", ".")
                        hits.append(fq)
            except (OSError, zipfile.BadZipFile) as exc:
                logger.debug("Gate B classpath scan skip %s: %s", p, exc)
        if not hits:
            self._classpath_import_cache[simple] = None
            return None
        if len(hits) > 1:
            hits.sort(key=lambda s: (self._fqn_pref_rank(s), s))
        chosen = hits[0]
        self._classpath_import_cache[simple] = chosen
        return chosen

    def _inject_import(self, service_code: str, import_stmt: str) -> str:
        """Inject an import statement into the service code if not already present."""
        if import_stmt in service_code:
            return service_code

        # Find the last import line and insert after it
        lines = service_code.split("\n")
        last_import_idx = -1
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("import "):
                last_import_idx = i

        if last_import_idx >= 0:
            lines.insert(last_import_idx + 1, import_stmt)
        else:
            # No imports found — insert after package declaration
            for i, line in enumerate(lines):
                if line.strip().startswith("package "):
                    lines.insert(i + 1, "")
                    lines.insert(i + 2, import_stmt)
                    break
            else:
                # No package either — insert at top
                lines.insert(0, import_stmt)

        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Tier-based limits
    # ------------------------------------------------------------------

    def _get_max_iterations(self) -> int:
        """Return the maximum correction iterations for the current tier.

        SIMPLE:   0 (single compile check, no correction loop)
        STANDARD: config-driven, default 3
        COMPLEX:  config-driven, default 3
        """
        tier_map = {
            ComplexityTier.SIMPLE: 0,
            ComplexityTier.STANDARD: self.config.get("standard_max_iterations", 3),
            ComplexityTier.COMPLEX: self.config.get("complex_max_iterations", 3),
        }
        return tier_map[self.tier]

    def _compute_remaining_families(
        self, errors: List[CompileError], service_code: str,
    ) -> Dict[str, int]:
        """Classify remaining errors and return a family -> count summary."""
        classified = self._classify_errors(errors, service_code)
        families: Dict[str, int] = {}
        for c in classified:
            family = c["error_type"].value
            families[family] = families.get(family, 0) + 1
        return families

    def _get_compile_timeout(self) -> int:
        """Return the compile timeout in ms for the current tier.

        SIMPLE:   5000ms
        STANDARD: 10000ms
        COMPLEX:  20000ms
        """
        tier_map = {
            ComplexityTier.SIMPLE: self.config.get("simple_compile_timeout_ms", 5000),
            ComplexityTier.STANDARD: self.config.get("standard_compile_timeout_ms", 10000),
            ComplexityTier.COMPLEX: self.config.get("complex_compile_timeout_ms", 20000),
        }
        return tier_map[self.tier]

    # ------------------------------------------------------------------
    # Incremental compilation
    # ------------------------------------------------------------------

    def _should_use_incremental(self, iteration: int, prev_had_output: bool = True) -> bool:
        """Incremental compilation from iteration 2 onward, only if the
        previous compile produced artifacts.  If the previous compile failed
        completely (no .class output), incremental mode would miss errors.

        ``prev_had_output`` should be True when the previous CompileResult
        had ``success=True`` or had a non-empty ``errors`` list (partial
        compilation).  It should be False only when the compile function
        raised an exception or returned no output at all.
        """
        return iteration >= 2 and prev_had_output

    def _should_use_cache(self, service_code: str) -> bool:
        """Use MethodCompileCache for files with >200 methods."""
        return self._count_methods(service_code) > 200

    # ------------------------------------------------------------------
    # Error history and repeat detection
    # ------------------------------------------------------------------

    @staticmethod
    def _error_fingerprint(errors: List[CompileError]) -> str:
        """Compute a stable hash over the error set for stagnation detection."""
        parts = sorted(
            f"{getattr(e, 'file_path', '')}:{getattr(e, 'line_number', 0)}:"
            f"{getattr(e, 'message', '')}"
            for e in errors
        )
        return hashlib.md5("|".join(parts).encode()).hexdigest()[:12]

    @staticmethod
    def _error_occurrence_fingerprint(
        error_type: GateBErrorType, error: dict,
    ) -> str:
        """Stable key for repeat detection: type + line + message digest."""
        line = int(error.get("line_number") or 0)
        msg = (error.get("message") or "")[:240]
        h = hashlib.md5(msg.encode("utf-8", errors="replace")).hexdigest()[:10]
        return f"{error_type.value}:{line}:{h}"

    def _finalize_iteration_error_tracking(self) -> None:
        """Merge this iteration's error fingerprints into committed state."""
        for mn, fps in self._current_iteration_error_fps.items():
            self._committed_error_fps.setdefault(mn, set()).update(fps)
        self._current_iteration_error_fps.clear()

    def _record_error(
        self,
        method_name: str,
        error_type: GateBErrorType,
        error: dict,
    ) -> None:
        """Record an error fingerprint for this iteration (merged at iteration end)."""
        fp = self._error_occurrence_fingerprint(error_type, error)
        self._current_iteration_error_fps.setdefault(method_name, set()).add(fp)

    def _should_stub_for_repeat(
        self,
        method_name: str,
        error_type: GateBErrorType,
        error: dict,
    ) -> bool:
        """True when the same error (type + line + message) already occurred last iteration.

        Fingerprints are committed at iteration boundary via
        ``_finalize_iteration_error_tracking``.
        """
        fp = self._error_occurrence_fingerprint(error_type, error)
        committed = self._committed_error_fps.get(method_name, set())
        if fp not in committed:
            return False
        current = self._current_iteration_error_fps.get(method_name, set())
        return fp not in current

    def _is_entry_point_method(self, method_name: str) -> bool:
        """True for blueprint/IR entry points and a small set of framework hooks."""
        return method_name in self._entry_point_method_names

    # ------------------------------------------------------------------
    # Compilation helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _maven_report_matches_service(service_rel: str, reported_file: str) -> bool:
        """True if a Maven log ``file`` field refers to the Gate B service source."""
        r = service_rel.replace("\\", "/").lower()
        f = (reported_file or "").replace("\\", "/").lower()
        if not f:
            return False
        if f == r or f.endswith("/" + r):
            return True
        return r.split("/")[-1] == f.split("/")[-1] and f.endswith(".java")

    def _filter_maven_errors_to_service(
        self, service_rel: str, parsed: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        return [
            e for e in parsed
            if self._maven_report_matches_service(service_rel, e.get("file", ""))
        ]

    def _compile_via_maven(self, service_code: str, timeout: int) -> CompileResult:
        """Write service to the project tree and run ``mvn clean compile`` by default (local or Docker)."""
        from core.compile_log_parser import parse_compile_errors_from_log
        from core.docker_maven import compile_project

        root = self._project_root
        rel = self._service_rel_path
        if root is None or not rel:
            return CompileResult(success=False, errors=[], output="internal: missing project paths")

        abs_path = root / rel
        try:
            safe_mkdir(abs_path.parent)
            safe_write_text(abs_path, service_code)
        except OSError as exc:
            logger.error("Gate B Maven: could not write service file %s: %s", abs_path, exc)
            self._compile_feedback_mode = "maven"
            return CompileResult(success=False, errors=[], output=str(exc))

        self._compile_feedback_mode = "maven"

        maven_timeout_ms = int(self.config.get(
            "maven_compile_timeout_ms",
            max(timeout, 120_000),
        ))
        timeout_sec = max(1, maven_timeout_ms // 1000)
        clean_first = bool(self.config.get("maven_clean_first", True))

        result = compile_project(
            root,
            timeout_seconds=timeout_sec,
            clean_first=clean_first,
        )
        raw_log = result.get("raw_log") or ""
        if result.get("success"):
            # Module-scoped compile succeeded — note that this may have used
            # -pl <module> -am which skips sibling modules.  The full reactor
            # compile is verified separately by _run_reactor_compile_probe().
            return CompileResult(success=True, errors=[], output=raw_log)

        parsed = parse_compile_errors_from_log(raw_log)
        source_errors: List[Dict[str, Any]] = parsed
        if self.config.get("write_compilation_errors_json", True):
            try:
                from core.compile_log_parser import (
                    read_compilation_errors_json,
                    write_compilation_errors_json,
                )

                write_compilation_errors_json(root, parsed)
                # Single consumer path: use the same records as on disk (families, normalised paths)
                source_errors = read_compilation_errors_json(root) or parsed
            except Exception as exc:
                logger.debug("Gate B: could not write compilation_errors.json: %s", exc)

        service_errors = self._filter_maven_errors_to_service(rel, source_errors)

        if not service_errors and parsed:
            synthetic = CompileError(
                file_path=rel,
                line_number=0,
                error_type="COMPILATION_ERROR",
                message=(
                    f"Maven reported {len(parsed)} error(s) outside this service file; "
                    f"first: {parsed[0].get('message', '')}"
                ),
                context_line=None,
            )
            return CompileResult(
                success=False, errors=[synthetic], output=raw_log,
            )

        if not service_errors and not parsed:
            synthetic = CompileError(
                file_path=rel,
                line_number=0,
                error_type="COMPILATION_ERROR",
                message=(
                    "Maven build failed; parse_compile_errors_from_log found no errors — "
                    "see compilation.log"
                ),
                context_line=None,
            )
            return CompileResult(
                success=False, errors=[synthetic], output=raw_log,
            )

        lines = service_code.split("\n")
        errors: List[CompileError] = []
        for e in service_errors:
            ln = int(e.get("line") or 0)
            ctx = None
            if 0 < ln <= len(lines):
                ctx = lines[ln - 1].rstrip()
            errors.append(CompileError(
                file_path=rel,
                line_number=ln,
                error_type="COMPILATION_ERROR",
                message=(e.get("message") or "").strip(),
                context_line=ctx,
            ))
        return CompileResult(success=False, errors=errors, output=raw_log)

    def _compile(
        self, service_code: str, timeout: int, incremental: bool = False
    ) -> CompileResult:
        """Compile the service code using the configured compile function.

        The ``compile_fn`` may follow one of two calling conventions:

        1. **validate_project_compilation** (from JavaCompilationValidator):
           ``(java_files: Dict[str, str], project_name: str) -> Tuple[bool, List[str], List[str]]``
           Gate B wraps the single service code string into a dict keyed by
           a synthetic file path so the validator can process it.

        2. **Custom / test compile function**:
           ``(service_code: str, classpath=..., timeout_ms=..., incremental=...)``
           returning ``CompileResult``, ``dict``, or ``bool``.

        Returns a CompileResult with success status and error list.
        """
        try:
            use_maven = self.config.get("use_maven_compile", True)
            if use_maven and self._project_root and self._service_rel_path:
                from core.docker_maven import check_maven_available
                maven_mode, maven_ok = check_maven_available()
                if maven_ok:
                    return self._compile_via_maven(service_code, timeout)
                self._compile_feedback_mode = (
                    f"validator_fallback_maven_unavailable_{maven_mode}"
                )
                logger.warning(
                    "Gate B compile: Maven unavailable (mode=%s); using "
                    "validate_project_compilation — feedback may differ from mvn",
                    maven_mode,
                )
            elif use_maven:
                self._compile_feedback_mode = "validator_fallback_missing_project_paths"
                logger.info(
                    "Gate B compile: use_maven_compile=true but project_root or "
                    "service_rel_path missing — using validator",
                )
            else:
                self._compile_feedback_mode = "validator_maven_disabled_in_config"

            # Detect validate_project_compilation signature: first positional
            # param is named 'java_files' or the function is a bound method
            # on JavaCompilationValidator.  We wrap the service code into a
            # dict so the validator receives the expected Dict[str, str].
            import inspect
            sig = inspect.signature(self.compile_fn)
            params = list(sig.parameters.keys())
            first_param = params[0] if params else ""
            # Skip 'self' for bound methods
            if first_param == "self" and len(params) > 1:
                first_param = params[1]

            if first_param == "java_files":
                # Convention 1: validate_project_compilation
                # Synthetic path must match Phase 5 file stem (PascalCase + Service)
                program_name = self.blueprint.get("program_name", "Service")
                pascal = NamingUtils.to_pascal_case(str(program_name))
                file_key = f"{pascal}Service.java"
                java_files = {file_key: service_code}
                result = self.compile_fn(java_files)
                # Returns Tuple[bool, List[str], List[str]]
                if isinstance(result, tuple) and len(result) >= 2:
                    is_valid, error_strings = result[0], result[1]
                    errors = []
                    for err_str in error_strings:
                        line_num, context, msg = self._parse_error_string(
                            err_str, file_key, service_code,
                        )
                        errors.append(CompileError(
                            file_path=file_key,
                            line_number=line_num,
                            error_type="COMPILATION_ERROR",
                            message=msg,
                            context_line=context,
                        ))
                    return CompileResult(
                        success=bool(is_valid),
                        errors=errors,
                        output="\n".join(error_strings),
                    )
                # Unexpected return type — treat as boolean
                return CompileResult(success=bool(result), errors=[], output="")

            # Convention 2: custom compile function
            result = self.compile_fn(
                service_code,
                classpath=self.classpath,
                timeout_ms=timeout,
                incremental=incremental,
            )
            if isinstance(result, CompileResult):
                return result
            # Handle dict-style results from legacy compile functions
            if isinstance(result, dict):
                errors = []
                for err in result.get("errors", []):
                    if isinstance(err, CompileError):
                        errors.append(err)
                    elif isinstance(err, dict):
                        errors.append(CompileError(
                            file_path=err.get("file_path", ""),
                            line_number=err.get("line_number", 0),
                            error_type=err.get("error_type", ""),
                            message=err.get("message", ""),
                            context_line=err.get("context_line"),
                        ))
                return CompileResult(
                    success=result.get("success", False),
                    errors=errors,
                    output=result.get("output", ""),
                )
            # Tuple result from validate_project_compilation
            if isinstance(result, tuple) and len(result) >= 2:
                is_valid, error_strings = result[0], result[1]
                errors = []
                for err_str in (error_strings if isinstance(error_strings, list) else []):
                    errors.append(CompileError(
                        file_path="",
                        line_number=0,
                        error_type="COMPILATION_ERROR",
                        message=err_str if isinstance(err_str, str) else str(err_str),
                        context_line=None,
                    ))
                return CompileResult(
                    success=bool(is_valid),
                    errors=errors,
                    output="\n".join(str(e) for e in error_strings) if isinstance(error_strings, list) else "",
                )
            # Boolean result — no errors available
            return CompileResult(success=bool(result), errors=[], output="")
        except Exception as exc:
            logger.error(f"Compilation failed with exception: {exc}")
            return CompileResult(success=False, errors=[], output=str(exc))

    # ------------------------------------------------------------------
    # Error string parsing for validate_project_compilation output
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_error_string(
        err_str: str, file_key: str, service_code: str,
    ) -> tuple:
        """Parse a plain-text error string into (line_number, context_line, message).

        ``validate_project_compilation`` returns error strings in several formats:

        1. javac:  ``"path/File.java:42: error: ';' expected"``
        2. syntax: ``"File.java: Unbalanced braces in method body"``
        3. deps:   ``"File.java: References undefined class 'Foo'"``
        4. wrapped javac: ``"Compilation failed: path/File.java:42: error: ..."``

        This method extracts a line number when present, looks up the
        corresponding source line as ``context_line``, and returns the
        cleaned message.  When no line number can be extracted, it
        attempts a keyword search against ``service_code`` to find the
        first occurrence of a referenced symbol and derive a line number
        from that.

        Returns ``(line_number, context_line, message)`` where
        ``line_number`` may be 0 if resolution fails entirely.
        """
        lines = service_code.split("\n") if service_code else []

        # --- Pattern 1 & 4: javac-style "file:line:" or "file:line:col:" ---
        # Handles both direct javac output and "Compilation failed: ..." wrapper.
        javac_match = re.search(
            r"\.java:(\d+)(?::(\d+))?:\s*(.*)", err_str,
        )
        if javac_match:
            line_num = int(javac_match.group(1))
            msg = javac_match.group(3).strip()
            ctx = lines[line_num - 1] if 0 < line_num <= len(lines) else None
            return line_num, ctx, msg

        # --- Pattern 2 & 3: "File.java: <description>" ---
        # Strip the file prefix to get the clean message.
        msg = err_str
        prefix_match = re.match(r"[\w./\\]+\.java:\s*(.*)", err_str, re.DOTALL)
        if prefix_match:
            msg = prefix_match.group(1).strip()

        # --- Keyword search: try to find a referenced symbol in the source ---
        # Look for quoted symbols like 'Foo' or `bar` in the error message.
        # Restrict to meaningful identifiers (length > 4, not common Java keywords)
        # to avoid false matches on tokens like 'ctx', 'int', 'void', etc.
        _JAVA_KEYWORDS = {
            "void", "int", "long", "char", "byte", "short", "float", "double",
            "boolean", "null", "true", "false", "this", "super", "new", "return",
            "class", "interface", "extends", "implements", "import", "package",
            "static", "final", "public", "private", "protected", "abstract",
            "throw", "throws", "try", "catch", "finally", "if", "else", "for",
            "while", "do", "switch", "case", "break", "continue", "instanceof",
        }
        symbol_match = re.search(r"['\"`](\w+)['\"`]", msg)
        if symbol_match and lines:
            symbol = symbol_match.group(1)
            if len(symbol) > 4 and symbol.lower() not in _JAVA_KEYWORDS:
                for i, line in enumerate(lines):
                    if symbol in line:
                        return i + 1, line.rstrip(), msg

        # --- Fallback: "Unbalanced braces" -> scan for brace imbalance ---
        if "unbalanced" in msg.lower() and "brace" in msg.lower() and lines:
            depth = 0
            for i, line in enumerate(lines):
                depth += line.count("{") - line.count("}")
                if depth < 0:
                    return i + 1, line.rstrip(), msg

        return 0, None, msg

    def _apply_correction(
        self, service_code: str, method_name: str, correction_prompt: str
    ) -> Optional[str]:
        """Apply an LLM-generated correction to a method in the service code.

        Returns the corrected code, or None if the correction failed.
        """
        try:
            corrected_method = self.llm_client.generate(
                correction_prompt, max_tokens=self._llm_max_tokens,
            )
            if not corrected_method or not corrected_method.strip():
                logger.warning(f"LLM returned empty correction for '{method_name}'")
                return None
            return self._replace_method_body(
                service_code, method_name, corrected_method
            )
        except Exception as exc:
            logger.error(
                f"LLM correction failed for method '{method_name}': {exc}"
            )
            return None

    def _replace_method_body(
        self, service_code: str, method_name: str, new_body: str
    ) -> Optional[str]:
        """Replace a method's body (or full method) using shared java_method_utils."""
        return replace_method_body(service_code, method_name, new_body)

    # ------------------------------------------------------------------
    # Utility helpers
    # ------------------------------------------------------------------

    def _resolve_method_name(self, error: CompileError, service_code: str = "") -> str:
        """Resolve the method name by mapping the error's line number to method spans.

        Resolution chain:
          1. Explicit ``method_name`` field (legacy dict path)
          2. Line-number -> enclosing method (primary path)
          3. ``context_line`` method-signature match (secondary)
          4. First method in service code (last resort — ensures the
             correction loop has *something* to work with when the
             validator returns errors without line numbers)

        Falls back to empty string only when the service code contains
        no parseable method declarations at all.
        """
        # Legacy dict path — honour explicit method_name if present
        if isinstance(error, dict):
            if error.get("method_name"):
                return error["method_name"]
            line_number = error.get("line_number", 0)
        else:
            line_number = getattr(error, "line_number", 0)

        # Build method index once (used by paths 2 and 4)
        method_pattern = re.compile(
            r"(?:public|protected|private)\s+(?:static\s+)?(?:final\s+)?"
            r"\w[\w<>\[\],\s]*\s+(\w+)\s*\(",
            re.MULTILINE,
        )
        method_spans = []  # [(start_offset, name), ...]
        if service_code:
            for match in method_pattern.finditer(service_code):
                method_spans.append((match.start(), match.group(1)))

        # Primary path: map line_number to enclosing method via service_code
        if line_number and service_code:
            lines = service_code.split("\n")
            # Character offset of the start of the error line (1-based line_number)
            error_char_index = sum(len(line) + 1 for line in lines[: line_number - 1])

            last_method = ""
            for start_offset, name in method_spans:
                if start_offset > error_char_index:
                    break
                last_method = name

            if last_method:
                return last_method

        # Secondary fallback: context_line may occasionally be a method signature
        context_line = (
            error.context_line if isinstance(error, CompileError)
            else error.get("context_line", "") or ""
        )
        if context_line:
            sig_match = re.search(
                r"(?:public|protected|private|static|\s)+\s+\w[\w<>\[\],\s]*\s+(\w+)\s*\(",
                context_line,
            )
            if sig_match:
                return sig_match.group(1)

        # Last resort: check whether the error line is before all method
        # declarations (class header zone — package, imports, field
        # declarations, annotations, constructor region).
        if method_spans and line_number > 0:
            first_method_offset = method_spans[0][0]
            first_method_name = method_spans[0][1]
            first_method_line = service_code[:first_method_offset].count("\n") + 1
            if line_number >= first_method_line:
                # Error is at or after the first method declaration — safe to
                # assign to first method as last resort.
                logger.info(
                    f"Could not map line {line_number} to a specific method — "
                    f"assigning error to first method '{first_method_name}'"
                )
                return first_method_name
            else:
                # Error is before any method starts — class header zone.
                # Return the sentinel so the correction loop routes it to the
                # class-level correction path instead of silently skipping it.
                logger.info(
                    f"Line {line_number} is in the class header zone "
                    f"(first method starts at line {first_method_line}) — "
                    f"routing to class-level correction"
                )
                return "__class_header__"

        if not method_spans and line_number > 0:
            logger.info(
                f"No method declarations found while mapping line {line_number} — "
                f"routing error to class-level correction"
            )
            return "__class_header__"

        if line_number == 0:
            logger.debug(
                "Error has line_number=0 (file-level or validator error) — skipping method assignment"
            )
            return "__class_header__"  # treat as class-level, not skip

        logger.warning(
            f"Could not map line {line_number} to a method name — error will be skipped"
        )
        return ""

    @staticmethod
    def _compile_error_to_dict(error: CompileError) -> dict:
        """Convert a CompileError dataclass to a dict for classification."""
        if isinstance(error, dict):
            return error
        return {
            "file_path": error.file_path,
            "line_number": error.line_number,
            "error_type": error.error_type,
            "message": error.message,
            "context_line": error.context_line,
        }

    @staticmethod
    def _extract_outer_class_name(service_code: str) -> Optional[str]:
        m = re.search(r"\bclass\s+(\w+)", service_code)
        return m.group(1) if m else None

    @staticmethod
    def _count_methods(service_code: str) -> int:
        """Count instance/static methods; excludes constructors (name == class name)."""
        outer = GateBDeepAgent._extract_outer_class_name(service_code)
        pattern = re.compile(
            r"(?:public|protected|private)\s+(?:static\s+)?(?:final\s+)?"
            r"\w[\w<>\[\],\s]*\s+(\w+)\s*\(",
            re.MULTILINE,
        )
        n = 0
        for m in pattern.finditer(service_code):
            if outer and m.group(1) == outer:
                continue
            n += 1
        return n

    def _mark_all_methods_clean(self, service_code: str) -> None:
        """Mark all methods in the service code as clean in the cache."""
        outer = self._extract_outer_class_name(service_code)
        pattern = re.compile(
            r"(?:public|protected|private)\s+(?:static\s+)?(?:final\s+)?"
            r"\w[\w<>\[\],\s]*\s+(\w+)\s*\(",
            re.MULTILINE,
        )
        for match in pattern.finditer(service_code):
            name = match.group(1)
            if outer and name == outer:
                continue
            self.method_cache.mark_clean(name)
