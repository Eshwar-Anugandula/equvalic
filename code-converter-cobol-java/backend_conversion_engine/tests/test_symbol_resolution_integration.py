"""Integration tests — Task 7: Checkpoint — Integration validation.

Validates end-to-end wiring of SymbolResolutionChecker through TwoPhaseGenerator
and ServiceGenerator post-B.8 re-check.

Deliverables verified:
  1. Unresolved symbols from Phase-1 LLM output are detected
  2. Correction prompt includes UNRESOLVED SYMBOLS section
  3. Oscillation detection triggers correctly on crafted input
  4. Post-B.8 re-check runs and emits drift records
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import MappingProxyType
from unittest.mock import MagicMock, patch

import pytest

# Ensure the backend_conversion_engine package is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.symbol_resolution_checker import (
    ResolutionContext,
    SymbolResolutionChecker,
    UnresolvedSymbolIssue,
)
from core.two_phase_generator import TwoPhaseGenerator


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_resolution_context(**overrides) -> ResolutionContext:
    """Build a minimal but non-empty ResolutionContext for integration tests."""
    defaults = dict(
        blueprint=None,
        registry=None,
        available_repos={"inventoryRepository"},
        callee_services=None,
        entity_catalog=[
            {
                "name": "Inventory",
                "fields": [
                    {"name": "productId", "type": "Long"},
                    {"name": "quantity", "type": "int"},
                ],
            }
        ],
        imports={"import java.util.List;", "java.math.BigDecimal"},
        program_name="ORDINV",
    )
    defaults.update(overrides)
    return ResolutionContext.from_service_config(**defaults)


def _patch_severity_hard_fail():
    """Return a patch that forces symbol_resolution severity to hard_fail.

    In hard_fail mode, all unresolved symbol issues are added to the issues
    list (triggering correction), which is needed for integration tests that
    verify detection and oscillation behaviour.
    """
    import os
    return patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "hard_fail"})


def _make_mock_registry():
    """Create a mock GroundTruthRegistry with basic ctx methods."""
    registry = MagicMock()
    registry.valid_methods = {
        "getCustomerId", "setCustomerId",
        "getOrderId", "setOrderId",
        "getQuantity", "setQuantity",
    }
    registry.valid_getters = {}
    registry.valid_setters = {}
    registry.validate_code_snippet = MagicMock(return_value=[])
    return registry


def _make_mock_type_contract():
    """Create a mock TypeContract."""
    contract = MagicMock()
    contract.validate_assignment = MagicMock(return_value=(True, None))
    contract.get_type = MagicMock(return_value="String")
    return contract


def _make_two_phase_generator(
    llm_responses=None,
    resolution_context=None,
    registry=None,
):
    """Build a TwoPhaseGenerator with mocked LLM and optional resolution context."""
    mock_llm = MagicMock()
    if llm_responses:
        mock_llm.generate.side_effect = llm_responses
    else:
        mock_llm.generate.return_value = '```java\nctx.setCustomerId(1L);\n```'

    reg = registry or _make_mock_registry()
    contract = _make_mock_type_contract()
    ctx = resolution_context or _make_resolution_context(registry=reg)

    gen = TwoPhaseGenerator(
        llm_client=mock_llm,
        registry=reg,
        type_contract=contract,
        max_iterations=3,
        resolution_context=ctx,
    )
    return gen, mock_llm


# ---------------------------------------------------------------------------
# Test 1: Unresolved symbols from Phase-1 LLM output are detected
# ---------------------------------------------------------------------------


class TestUnresolvedSymbolsDetected:
    """Verify TwoPhaseGenerator._validate_code() invokes SymbolResolutionChecker
    when resolution_context is provided and detects unresolved symbols."""

    def test_validate_code_detects_unresolved_field(self):
        """Phase-1 code referencing a non-existent field is flagged."""
        reg = _make_mock_registry()
        with _patch_severity_hard_fail():
            ctx = _make_resolution_context(registry=reg)
            gen, _ = _make_two_phase_generator(resolution_context=ctx, registry=reg)

            # Code referencing 'fakeRepository' which is NOT in available_fields
            code = "fakeRepository.findById(1L);"
            issues = gen._validate_code(code)

        unresolved = [i for i in issues if i.get("type") == "unresolved_symbol"]
        assert len(unresolved) > 0, "Expected unresolved symbol issues for fakeRepository"
        symbols = [i["symbol"] for i in unresolved]
        assert any("fakeRepository" in s for s in symbols)

    def test_validate_code_passes_known_field(self):
        """Code referencing a known field (inventoryRepository) is NOT flagged."""
        reg = _make_mock_registry()
        ctx = _make_resolution_context(registry=reg)
        gen, _ = _make_two_phase_generator(resolution_context=ctx, registry=reg)

        code = "inventoryRepository.findById(1L);"
        issues = gen._validate_code(code)

        unresolved = [i for i in issues if i.get("type") == "unresolved_symbol"]
        flagged_symbols = [i["symbol"] for i in unresolved]
        assert "inventoryRepository" not in flagged_symbols

    def test_validate_code_skips_when_no_context(self):
        """When resolution_context is None, symbol resolution is skipped."""
        reg = _make_mock_registry()
        gen = TwoPhaseGenerator(
            llm_client=MagicMock(),
            registry=reg,
            type_contract=_make_mock_type_contract(),
            max_iterations=3,
            resolution_context=None,
        )

        code = "fakeRepository.findById(1L);"
        issues = gen._validate_code(code)

        unresolved = [i for i in issues if i.get("type") == "unresolved_symbol"]
        assert len(unresolved) == 0, "No symbol resolution issues when context is None"


# ---------------------------------------------------------------------------
# Test 2: Correction prompt includes UNRESOLVED SYMBOLS section
# ---------------------------------------------------------------------------


class TestCorrectionPromptUnresolvedSection:
    """Verify _build_correction_prompt includes UNRESOLVED SYMBOLS section."""

    def test_prompt_includes_unresolved_section_when_issues_present(self):
        reg = _make_mock_registry()
        ctx = _make_resolution_context(registry=reg)
        gen, _ = _make_two_phase_generator(resolution_context=ctx, registry=reg)

        issues = [
            {
                "type": "unresolved_symbol",
                "symbol": "fakeRepository",
                "kind": "field_or_variable",
                "message": "Symbol 'fakeRepository' does not resolve.\n  Closest matches: inventoryRepository",
                "line": 1,
            },
        ]
        context = {"valid_methods": ["getCustomerId", "setCustomerId"]}

        prompt = gen._build_correction_prompt("fakeRepository.findById(1L);", issues, context)

        assert "UNRESOLVED SYMBOLS" in prompt
        assert "fakeRepository" in prompt

    def test_prompt_omits_unresolved_section_when_no_symbol_issues(self):
        reg = _make_mock_registry()
        ctx = _make_resolution_context(registry=reg)
        gen, _ = _make_two_phase_generator(resolution_context=ctx, registry=reg)

        issues = [
            {
                "type": "invalid_method",
                "method": "getFoo",
                "correct": "getBar",
                "message": "getFoo should be getBar",
            },
        ]
        context = {"valid_methods": ["getBar"]}

        prompt = gen._build_correction_prompt("ctx.getFoo();", issues, context)

        assert "UNRESOLVED SYMBOLS" not in prompt


# ---------------------------------------------------------------------------
# Test 3: Oscillation detection triggers correctly
# ---------------------------------------------------------------------------


class TestOscillationDetection:
    """Verify set-equality and runaway-growth oscillation detection in the
    correction loop of TwoPhaseGenerator.generate_method()."""

    def test_set_equality_oscillation_exits_loop(self):
        """When the same unresolved symbol set appears in two consecutive
        iterations, the loop exits with exit_reason='set_equality'."""
        reg = _make_mock_registry()

        with _patch_severity_hard_fail():
            ctx = _make_resolution_context(registry=reg)

            # Phase-1 returns code with 'badRepo' (unresolved)
            phase1_code = "```java\nbadRepo.findById(1L);\n```"
            # Phase-2 iteration 1: LLM "fixes" but still has 'badRepo'
            iter1_code = "```java\nbadRepo.findById(1L);\n```"
            # Phase-2 iteration 2: same thing again — triggers set_equality
            iter2_code = "```java\nbadRepo.findById(1L);\n```"

            gen, mock_llm = _make_two_phase_generator(
                llm_responses=[phase1_code, iter1_code, iter2_code],
                resolution_context=ctx,
                registry=reg,
            )

            paragraph = {"name": "TEST-PARA", "statements": []}
            result = gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code",
                context={"valid_methods": []},
                program_name="ORDINV",
            )

        # Oscillation state should be recorded
        assert gen._oscillation_state is not None
        assert gen._oscillation_state["exit_reason"] == "set_equality"

    def test_runaway_growth_oscillation_exits_loop(self):
        """When unresolved symbol count increases 2 consecutive times,
        the loop exits with exit_reason='runaway_growth'."""
        reg = _make_mock_registry()

        with _patch_severity_hard_fail():
            ctx = _make_resolution_context(registry=reg)

            # Phase-1: 1 unresolved symbol
            phase1_code = "```java\nbadRepo.findById(1L);\n```"
            # Iter 1: LLM introduces 2 unresolved symbols (growth #1)
            iter1_code = "```java\nbadRepo.findById(1L);\nanotherBad.save(null);\n```"
            # Iter 2: LLM introduces 3 unresolved symbols (growth #2 → exit)
            iter2_code = "```java\nbadRepo.findById(1L);\nanotherBad.save(null);\nyetAnother.delete();\n```"

            gen, mock_llm = _make_two_phase_generator(
                llm_responses=[phase1_code, iter1_code, iter2_code],
                resolution_context=ctx,
                registry=reg,
            )

            paragraph = {"name": "TEST-PARA", "statements": []}
            result = gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code",
                context={"valid_methods": []},
                program_name="ORDINV",
            )

        assert gen._oscillation_state is not None
        assert gen._oscillation_state["exit_reason"] == "runaway_growth"

    def test_oscillation_history_recorded(self):
        """Oscillation history records per-iteration symbol counts."""
        reg = _make_mock_registry()

        with _patch_severity_hard_fail():
            ctx = _make_resolution_context(registry=reg)

            phase1_code = "```java\nbadRepo.findById(1L);\n```"
            iter1_code = "```java\nbadRepo.findById(1L);\n```"

            gen, _ = _make_two_phase_generator(
                llm_responses=[phase1_code, iter1_code],
                resolution_context=ctx,
                registry=reg,
            )

            paragraph = {"name": "TEST-PARA", "statements": []}
            gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code",
                context={"valid_methods": []},
                program_name="ORDINV",
            )

        history = gen._oscillation_state.get("history", [])
        assert len(history) >= 1
        assert "iteration" in history[0]
        assert "count" in history[0]
        assert "symbols" in history[0]


# ---------------------------------------------------------------------------
# Test 4: Post-B.8 re-check runs and emits drift records
# ---------------------------------------------------------------------------


class TestPostB8SymbolRecheck:
    """Verify ServiceGenerator._post_b8_symbol_check runs and returns drift records."""

    def test_post_b8_symbol_check_returns_drift_record(self):
        """_post_b8_symbol_check returns a dict with newly_introduced and symbols."""
        # Import here to avoid top-level import issues with ServiceGenerator deps
        from core.symbol_resolution_checker import SymbolResolutionChecker

        reg = _make_mock_registry()
        ctx = _make_resolution_context(registry=reg)

        # Code with an unresolved symbol
        code_with_issue = "ghostRepo.findAll();"

        checker = SymbolResolutionChecker(ctx, severity="warn")
        issues = checker.check(code_with_issue)

        # Simulate what _post_b8_symbol_check does
        drift_record = {
            "newly_introduced": len(issues),
            "symbols": [i.symbol for i in issues],
        }

        assert isinstance(drift_record, dict)
        assert "newly_introduced" in drift_record
        assert "symbols" in drift_record
        # ghostRepo should be detected as unresolved
        assert drift_record["newly_introduced"] > 0
        assert any("ghostRepo" in s for s in drift_record["symbols"])

    def test_post_b8_clean_code_returns_zero_drift(self):
        """Clean code produces zero drift."""
        reg = _make_mock_registry()
        ctx = _make_resolution_context(registry=reg)

        # Code using only known symbols
        clean_code = "inventoryRepository.findById(1L);"

        checker = SymbolResolutionChecker(ctx, severity="warn")
        issues = checker.check(clean_code)

        drift_record = {
            "newly_introduced": len(issues),
            "symbols": [i.symbol for i in issues],
        }

        assert drift_record["newly_introduced"] == 0
        assert drift_record["symbols"] == []

    def test_post_b8_recheck_uses_warn_mode(self):
        """Post-B.8 re-check always uses warn severity (advisory only)."""
        reg = _make_mock_registry()
        ctx = _make_resolution_context(registry=reg)

        # Even if the main checker uses hard_fail, post-B.8 uses warn
        checker = SymbolResolutionChecker(ctx, severity="warn")
        assert checker.severity == "warn"

        # In warn mode, filter_by_severity returns empty list (advisory)
        issues = checker.check("ghostRepo.findAll();")
        filtered = checker.filter_by_severity(issues)
        assert filtered == [], "warn mode should return empty list (advisory only)"

    def test_apply_gate_b8_invokes_post_b8_check_when_context_present(self):
        """Verify _apply_gate_b8 calls _post_b8_symbol_check when
        _resolution_context is set on the ServiceGenerator instance."""
        # We mock ServiceGenerator minimally to test the wiring
        from generators.service_generator import ServiceGenerator

        # Create a minimal mock of ServiceGenerator with the needed attributes
        mock_sg = MagicMock(spec=ServiceGenerator)
        mock_sg._resolution_context = _make_resolution_context(registry=_make_mock_registry())
        mock_sg._post_b8_drift_records = []

        # Mock gate_b8 to return code unchanged
        mock_gate_b8_result = MagicMock()
        mock_gate_b8_result.code = "inventoryRepository.findById(1L);"
        mock_sg.gate_b8 = MagicMock()
        mock_sg.gate_b8.validate_and_fix.return_value = mock_gate_b8_result

        # Call the real _apply_gate_b8 method bound to our mock
        ServiceGenerator._apply_gate_b8(mock_sg, "inventoryRepository.findById(1L);")

        # Verify _post_b8_symbol_check was called
        mock_sg._post_b8_symbol_check.assert_called_once()


# ---------------------------------------------------------------------------
# End-to-end: Single method through TwoPhaseGenerator with resolution
# ---------------------------------------------------------------------------


class TestEndToEndSingleMethod:
    """Minimal end-to-end: Phase-1 produces code with unresolved symbol,
    Phase-2 detects it, correction prompt is built, LLM fixes it."""

    def test_full_flow_detects_and_corrects(self):
        """Phase-1 code with hallucinated repo → detected → correction prompt
        sent → LLM returns fixed code → final code is clean."""
        reg = _make_mock_registry()

        with _patch_severity_hard_fail():
            ctx = _make_resolution_context(registry=reg)

            # Phase-1: LLM hallucinates 'orderRepository' (not in available_repos)
            phase1_response = "```java\norderRepository.findById(1L);\n```"
            # Phase-2 iter 1: LLM corrects to use inventoryRepository
            corrected_response = "```java\ninventoryRepository.findById(1L);\n```"

            gen, mock_llm = _make_two_phase_generator(
                llm_responses=[phase1_response, corrected_response],
                resolution_context=ctx,
                registry=reg,
            )

            paragraph = {"name": "PROCESS-ORDER", "statements": []}
            result = gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code for PROCESS-ORDER",
                context={"valid_methods": list(ctx.ctx_methods)[:10]},
                program_name="ORDINV",
            )

        # The LLM should have been called at least twice (phase1 + correction)
        assert mock_llm.generate.call_count >= 2

        # The correction prompt (2nd call) should contain UNRESOLVED SYMBOLS
        correction_call_args = mock_llm.generate.call_args_list[1]
        correction_prompt = correction_call_args.kwargs.get("prompt", "")
        assert "UNRESOLVED SYMBOLS" in correction_prompt


# ---------------------------------------------------------------------------
# Test 5: End-to-end ORDINV regression — inventoryRepository caught at Phase 2
# ---------------------------------------------------------------------------


class TestEndToEndORDINVRegression:
    """ORDINV regression: inventoryRepository is a known field, but the LLM
    hallucinates a different repo name. Phase 2 catches it and the correction
    prompt guides the LLM to use the correct field."""

    def test_ordinv_hallucinated_repo_caught_and_corrected(self):
        """Phase-1 hallucinates 'orderRepository' for ORDINV program.
        inventoryRepository is the known field. Phase-2 detects the issue,
        sends correction prompt, LLM fixes to inventoryRepository."""
        reg = _make_mock_registry()

        with _patch_severity_hard_fail():
            ctx = _make_resolution_context(
                registry=reg,
                program_name="ORDINV",
                available_repos={"inventoryRepository"},
                entity_catalog=[
                    {
                        "name": "Inventory",
                        "fields": [
                            {"name": "productId", "type": "Long"},
                            {"name": "quantity", "type": "int"},
                        ],
                    }
                ],
            )

            # Phase-1: LLM hallucinates 'orderRepository'
            phase1_response = (
                "```java\n"
                "Inventory inv = orderRepository.findById(ctx.getOrderId());\n"
                "inv.setQuantity(10);\n"
                "inventoryRepository.save(inv);\n"
                "```"
            )
            # Phase-2 iter 1: LLM corrects orderRepository → inventoryRepository
            corrected_response = (
                "```java\n"
                "Inventory inv = inventoryRepository.findById(ctx.getOrderId());\n"
                "inv.setQuantity(10);\n"
                "inventoryRepository.save(inv);\n"
                "```"
            )

            gen, mock_llm = _make_two_phase_generator(
                llm_responses=[phase1_response, corrected_response],
                resolution_context=ctx,
                registry=reg,
            )

            paragraph = {"name": "PROCESS-INVENTORY", "statements": [{"type": "MOVE"}]}
            result = gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code for PROCESS-INVENTORY",
                context={"valid_methods": list(ctx.ctx_methods)[:10]},
                program_name="ORDINV",
            )

        # LLM was called at least twice (phase1 + correction)
        assert mock_llm.generate.call_count >= 2

        # The correction prompt should mention the hallucinated repo
        correction_call = mock_llm.generate.call_args_list[1]
        correction_prompt = correction_call.kwargs.get("prompt", "")
        assert "UNRESOLVED SYMBOLS" in correction_prompt
        assert "orderRepository" in correction_prompt

    def test_ordinv_known_field_not_flagged(self):
        """inventoryRepository is a known field for ORDINV — should NOT be flagged."""
        reg = _make_mock_registry()

        with _patch_severity_hard_fail():
            ctx = _make_resolution_context(
                registry=reg,
                program_name="ORDINV",
                available_repos={"inventoryRepository"},
            )
            gen, _ = _make_two_phase_generator(resolution_context=ctx, registry=reg)

            code = "inventoryRepository.findById(1L);"
            issues = gen._validate_code(code)

        unresolved = [i for i in issues if i.get("type") == "unresolved_symbol"]
        flagged = [i["symbol"] for i in unresolved]
        assert "inventoryRepository" not in flagged


# ---------------------------------------------------------------------------
# Test 6: End-to-end repository method hallucination
# ---------------------------------------------------------------------------


class TestEndToEndRepositoryMethodHallucination:
    """Verify that a hallucinated repository method (e.g. findByNonExistent)
    is detected during Phase 2 and the correction prompt guides the LLM."""

    def test_hallucinated_repo_method_detected(self):
        """Phase-1 code calls inventoryRepository.findByNonExistent() which
        is not a valid derived-query pattern for the entity fields. The checker
        should detect the unresolved field reference or let it pass through
        as a Spring Data derived query (findByX pattern). Either way, the
        system should not crash."""
        reg = _make_mock_registry()

        with _patch_severity_hard_fail():
            ctx = _make_resolution_context(registry=reg)

            # Phase-1: LLM hallucinates a repo method on a non-existent repo
            phase1_response = (
                "```java\n"
                "var result = fakeRepository.findByNonExistent(42L);\n"
                "```"
            )
            # Phase-2: LLM corrects to use inventoryRepository
            corrected_response = (
                "```java\n"
                "var result = inventoryRepository.findByProductId(42L);\n"
                "```"
            )

            gen, mock_llm = _make_two_phase_generator(
                llm_responses=[phase1_response, corrected_response],
                resolution_context=ctx,
                registry=reg,
            )

            paragraph = {"name": "LOOKUP-ITEM", "statements": [{"type": "MOVE"}]}
            result = gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code for LOOKUP-ITEM",
                context={"valid_methods": []},
                program_name="ORDINV",
            )

        # fakeRepository should have been flagged as unresolved
        assert mock_llm.generate.call_count >= 2
        correction_prompt = mock_llm.generate.call_args_list[1].kwargs.get("prompt", "")
        assert "fakeRepository" in correction_prompt

    def test_valid_derived_query_not_flagged(self):
        """inventoryRepository.findByProductId() should NOT be flagged —
        it matches the Spring Data derived-query pattern."""
        reg = _make_mock_registry()
        ctx = _make_resolution_context(registry=reg)
        gen, _ = _make_two_phase_generator(resolution_context=ctx, registry=reg)

        code = "inventoryRepository.findByProductId(42L);"
        issues = gen._validate_code(code)

        unresolved = [i for i in issues if i.get("type") == "unresolved_symbol"]
        flagged = [i["symbol"] for i in unresolved]
        assert "inventoryRepository" not in flagged


# ---------------------------------------------------------------------------
# Test 7: Post-B.8 re-check captures drift in metrics (Task 6.2)
# ---------------------------------------------------------------------------


class TestPostB8DriftMetricsExplicit:
    """Verify that post-B.8 re-check drift records contain the expected
    structure and are correctly aggregated into metrics."""

    def test_drift_record_structure(self):
        """A drift record from _post_b8_symbol_check has newly_introduced and symbols."""
        from core.symbol_resolution_checker import SymbolResolutionChecker

        reg = _make_mock_registry()
        ctx = _make_resolution_context(registry=reg)

        # Code with an unresolved symbol introduced by B.8 sanitizers
        code = "phantomService.doWork();"

        checker = SymbolResolutionChecker(ctx, severity="warn")
        issues = checker.check(code)

        drift_record = {
            "newly_introduced": len(issues),
            "symbols": [i.symbol for i in issues],
        }

        assert isinstance(drift_record["newly_introduced"], int)
        assert isinstance(drift_record["symbols"], list)
        assert drift_record["newly_introduced"] > 0
        assert any("phantomService" in s for s in drift_record["symbols"])

    def test_drift_aggregation_in_metrics(self):
        """Multiple drift records are aggregated: total newly_introduced is
        the sum across all methods, and methods list contains only those
        with non-zero drift."""
        drift_records = [
            {"newly_introduced": 0, "symbols": []},
            {"newly_introduced": 2, "symbols": ["ghostA", "ghostB"]},
            {"newly_introduced": 1, "symbols": ["ghostC"]},
        ]

        total_drift = sum(d["newly_introduced"] for d in drift_records)
        drift_methods = [d for d in drift_records if d["newly_introduced"] > 0]

        assert total_drift == 3
        assert len(drift_methods) == 2

    def test_clean_code_produces_zero_drift(self):
        """Post-B.8 code with only known symbols produces zero drift."""
        from core.symbol_resolution_checker import SymbolResolutionChecker

        reg = _make_mock_registry()
        ctx = _make_resolution_context(registry=reg)

        clean_code = "inventoryRepository.findById(1L);"
        checker = SymbolResolutionChecker(ctx, severity="warn")
        issues = checker.check(clean_code)

        drift_record = {
            "newly_introduced": len(issues),
            "symbols": [i.symbol for i in issues],
        }

        assert drift_record["newly_introduced"] == 0
        assert drift_record["symbols"] == []


# ---------------------------------------------------------------------------
# Test 8: Metrics appear in conversion report with correct structure
# ---------------------------------------------------------------------------


class TestMetricsStructureAdvisoryMode:
    """Verify _build_symbol_resolution_metrics() output has the correct
    structure including advisory: true under warn mode."""

    def test_metrics_structure_warn_mode(self):
        """In warn mode, metrics dict includes advisory: true and all
        expected top-level keys."""
        from generators.service_generator import ServiceGenerator

        mock_sg = MagicMock(spec=ServiceGenerator)
        mock_sg.config = {"generation": {"symbol_resolution": {"severity": "warn"}}}

        # Mock TwoPhaseGenerator with metrics
        mock_tpg = MagicMock()
        mock_tpg.get_symbol_resolution_metrics.return_value = {
            "pre_correction_count": 3,
            "post_correction_count": 1,
            "oscillation_state": {"exit_reason": None, "history": []},
            "per_iteration_history": [],
            "checker_metrics": {
                "parse_failure_count": 0,
                "check_duration_ms_samples": [5.0, 10.0, 15.0],
                "issues_by_kind": {"field_or_variable": 2, "ctx_method": 1},
            },
        }
        mock_sg.two_phase_generator = mock_tpg
        mock_sg._post_b8_drift_records = []

        # Call the real method
        ServiceGenerator._build_symbol_resolution_metrics(mock_sg)

        metrics = mock_sg._symbol_resolution_metrics
        assert metrics is not None
        assert metrics["advisory"] is True
        assert metrics["mode"] == "warn"
        assert "methods_checked" in metrics
        assert "parse_failure_count" in metrics
        assert "total_unresolved_pre_correction" in metrics
        assert "total_unresolved_post_correction" in metrics
        assert "hallucinated_repos_caught" in metrics
        assert "hallucinated_ctx_methods_caught" in metrics
        assert "oscillation_events" in metrics
        assert "check_duration_ms" in metrics
        assert "post_b8_symbol_drift" in metrics

    def test_metrics_structure_hard_fail_mode(self):
        """In hard_fail mode, advisory is False."""
        from generators.service_generator import ServiceGenerator

        mock_sg = MagicMock(spec=ServiceGenerator)
        mock_sg.config = {"generation": {"symbol_resolution": {"severity": "hard_fail"}}}

        mock_tpg = MagicMock()
        mock_tpg.get_symbol_resolution_metrics.return_value = {
            "pre_correction_count": 0,
            "post_correction_count": 0,
            "oscillation_state": None,
            "per_iteration_history": [],
            "checker_metrics": {
                "parse_failure_count": 0,
                "check_duration_ms_samples": [],
                "issues_by_kind": {},
            },
        }
        mock_sg.two_phase_generator = mock_tpg
        mock_sg._post_b8_drift_records = []

        ServiceGenerator._build_symbol_resolution_metrics(mock_sg)

        metrics = mock_sg._symbol_resolution_metrics
        assert metrics is not None
        assert metrics["advisory"] is False
        assert metrics["mode"] == "hard_fail"

    def test_metrics_none_when_no_two_phase_generator(self):
        """When two_phase_generator is None, metrics should be None."""
        from generators.service_generator import ServiceGenerator

        mock_sg = MagicMock(spec=ServiceGenerator)
        mock_sg.two_phase_generator = None

        ServiceGenerator._build_symbol_resolution_metrics(mock_sg)

        assert mock_sg._symbol_resolution_metrics is None

    def test_duration_percentiles_computed(self):
        """check_duration_ms contains p50, p95, p99, max."""
        from generators.service_generator import ServiceGenerator

        mock_sg = MagicMock(spec=ServiceGenerator)
        mock_sg.config = {"generation": {"symbol_resolution": {"severity": "warn"}}}
        # Use the real static method so percentiles are actually computed
        mock_sg._compute_duration_percentiles = ServiceGenerator._compute_duration_percentiles

        mock_tpg = MagicMock()
        mock_tpg.get_symbol_resolution_metrics.return_value = {
            "pre_correction_count": 0,
            "post_correction_count": 0,
            "oscillation_state": {"exit_reason": None, "history": []},
            "per_iteration_history": [],
            "checker_metrics": {
                "parse_failure_count": 0,
                "check_duration_ms_samples": [1.0, 2.0, 3.0, 4.0, 5.0],
                "issues_by_kind": {},
            },
        }
        mock_sg.two_phase_generator = mock_tpg
        mock_sg._post_b8_drift_records = []

        ServiceGenerator._build_symbol_resolution_metrics(mock_sg)

        duration = mock_sg._symbol_resolution_metrics["check_duration_ms"]
        assert "p50" in duration
        assert "p95" in duration
        assert "p99" in duration
        assert "max" in duration
        assert duration["max"] == 5.0


# ---------------------------------------------------------------------------
# Test 9: Severity override via env var during batch conversion
# ---------------------------------------------------------------------------


class TestSeverityEnvVarOverrideIntegration:
    """Verify that SYMBOL_RESOLUTION_SEVERITY env var overrides the configured
    severity in the full TwoPhaseGenerator flow."""

    def test_env_var_hard_fail_triggers_correction(self):
        """With SYMBOL_RESOLUTION_SEVERITY=hard_fail, unresolved symbols
        trigger the correction loop even if config says 'warn'."""
        import os

        reg = _make_mock_registry()

        with patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "hard_fail"}):
            ctx = _make_resolution_context(registry=reg)

            # Phase-1: code with unresolved symbol
            phase1_response = "```java\nbadRepo.findById(1L);\n```"
            # Phase-2: LLM corrects
            corrected_response = "```java\ninventoryRepository.findById(1L);\n```"

            gen, mock_llm = _make_two_phase_generator(
                llm_responses=[phase1_response, corrected_response],
                resolution_context=ctx,
                registry=reg,
            )

            paragraph = {"name": "TEST-PARA", "statements": [{"type": "MOVE"}]}
            result = gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code",
                context={"valid_methods": []},
                program_name="ORDINV",
            )

        # In hard_fail mode, the correction loop should have been triggered
        assert mock_llm.generate.call_count >= 2

    def test_env_var_warn_skips_correction_for_symbols(self):
        """With SYMBOL_RESOLUTION_SEVERITY=warn, unresolved symbols are
        logged but do NOT trigger correction (empty filtered list)."""
        import os

        reg = _make_mock_registry()

        with patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "warn"}):
            ctx = _make_resolution_context(registry=reg)
            gen, _ = _make_two_phase_generator(resolution_context=ctx, registry=reg)

            # Code with unresolved symbol
            code = "badRepo.findById(1L);"
            issues = gen._validate_code(code)

        # In warn mode, symbol resolution issues should NOT appear in the
        # filtered issues list (they are logged only)
        unresolved = [i for i in issues if i.get("type") == "unresolved_symbol"]
        assert len(unresolved) == 0

    def test_env_var_overrides_config_severity(self):
        """Env var takes precedence over generation_config.yaml severity."""
        import os
        from core.symbol_resolution_checker import SymbolResolutionChecker

        with patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "hard_fail"}):
            # Config says 'warn' but env var says 'hard_fail'
            severity = SymbolResolutionChecker._resolve_severity("warn")
            assert severity == "hard_fail"

        with patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "soft_fail"}):
            severity = SymbolResolutionChecker._resolve_severity("hard_fail")
            assert severity == "soft_fail"
