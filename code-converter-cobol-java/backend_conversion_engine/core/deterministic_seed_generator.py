"""Deterministic Seed Generator — template-based Java code generation from IR and Blueprint.

This module produces structurally correct Java reference implementations for CICS
commands and COMPUTE statements, deterministically derived from IR_Data and Blueprint
without LLM involvement. The generated snippets serve as "ground truth seeds" that
the LLM refines rather than generating from scratch.

IR Path Mapping Audit (main engine paths — see design doc IR Path Mapping Table):
    ┌─────────────────────────────────────────────────────────────────────────────┐
    │ CICS Commands                                                               │
    │   Paragraph list:   ir_data['control_flow']['paragraphs']                   │
    │   Statement filter:  stmt['stmt_type'] == 'EXEC_CICS'                       │
    │   Command name:      stmt['metadata']['cics_context']['command']             │
    │   FILE parameter:    stmt['metadata']['cics_context']['file_name']           │
    │   RIDFLD parameter:  stmt['metadata']['cics_context']['ridfld']              │
    │   INTO parameter:    stmt['metadata']['cics_context']['into']                │
    │   FROM parameter:    stmt['metadata']['cics_context']['from_field']          │
    ├─────────────────────────────────────────────────────────────────────────────┤
    │ COMPUTE Statements                                                          │
    │   Statement filter:  stmt['stmt_type'] == 'COMPUTE'                         │
    │   Target variable:   stmt['target_var']                                     │
    │   AST expression:    stmt['_ast_node'] (serialized ANTLR dict)              │
    │     Node types:      'binary_op', 'identifier', 'literal', 'unary_minus'    │
    │     binary_op keys:  'type', 'op', 'left', 'right'                          │
    │     identifier keys: 'type', 'name'                                         │
    │     literal keys:    'type', 'value'                                        │
    │     unary_minus key: 'type', 'operand'                                      │
    ├─────────────────────────────────────────────────────────────────────────────┤
    │ Variable Definitions                                                        │
    │   Working storage:   ir_data['data_division']['working_storage']             │
    │   Variable name:     var_def['name']  (COBOL name, e.g. 'WS-CUST-ID')      │
    │   Java name:         var_def['java_name']  (camelCase, e.g. 'wsCustId')     │
    │   Scale (IR v2.2+):  var_def['java_scale']  (int, default 0)               │
    │   Rounding (v2.2+):  var_def['rounding_mode']  (str, default 'DOWN')        │
    ├─────────────────────────────────────────────────────────────────────────────┤
    │ Blueprint — Entities                                                        │
    │   Entity list:       blueprint['entities']                                  │
    │   Entity name:       entity['name']  (e.g. 'CustomerRecord')               │
    │   Alternate keys:    entity['alternate_keys']  (list of str or dict)        │
    │     Java key name:   alt_key (str) or alt_key['java_name']                  │
    ├─────────────────────────────────────────────────────────────────────────────┤
    │ Blueprint — Repositories                                                    │
    │   Repository list:   blueprint['repositories']                              │
    │   File name:         repo['file_name']  (CICS FILE reference)              │
    │   Field name:        repo['field_name']  (e.g. 'customerRepository')       │
    │   Entity name:       repo['entity_name']  (links to entities[].name)       │
    ├─────────────────────────────────────────────────────────────────────────────┤
    │ Blueprint — CICS Metadata                                                   │
    │   Metadata:          blueprint['cics_metadata']  (optional, informational)  │
    └─────────────────────────────────────────────────────────────────────────────┘

Key invariants:
    - stmt_type field (NOT 'type') holds the IRStatementType enum value.
    - java_scale, java_precision, rounding_mode come from IR v2.2+
      (Authoritative Type Resolution). This module MUST NOT parse PIC clauses.
    - finder_method uses normalized camelCase Java field names from Blueprint
      for findByXxx (NOT raw COBOL names).
    - Seed_Cache is keyed by Java method name (from Blueprint), NOT raw COBOL
      paragraph name.

Requirements: 1.1, 1.2, 1.10, 1.11, 7.2
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclass
class CicsContext:
    """Resolved CICS context for one command."""

    repo_field: Optional[str]       # e.g., "customerRepository"
    entity_type: Optional[str]      # e.g., "CustomerRecord"
    finder_method: str              # e.g., "findByCustId" (default: "findById")
    ridfld_getter: Optional[str]    # e.g., "ctx.getWsCustId()"
    into_var: Optional[str]         # e.g., "customerRecord"
    from_var: Optional[str]         # e.g., "customerRecord"
    file_name: str                  # e.g., "CUSTFILE"
    command_type: str               # e.g., "READ"
    is_complete: bool               # True if all required fields resolved


@dataclass
class SeedResult:
    """Result of seed generation for one paragraph."""

    paragraph_name: str
    snippet: Optional[str]          # Combined Java code snippet
    cics_snippet: Optional[str]     # CICS-only portion
    compute_snippet: Optional[str]  # COMPUTE-only portion
    status: str                     # "complete", "partial", "none"
    unresolved_fields: List[str] = field(default_factory=list)
    cics_command_types: List[str] = field(default_factory=list)
    compute_count: int = 0
    skipped_compute_count: int = 0


@dataclass
class SeedTelemetry:
    """Per-program telemetry counters."""

    total_paragraphs: int = 0
    paragraphs_with_complete_seed: int = 0
    paragraphs_with_partial_seed: int = 0
    paragraphs_with_no_seed: int = 0
    failed_paragraphs: List[Tuple[str, list]] = field(default_factory=list)

    @property
    def coverage_ratio(self) -> float:
        """Ratio of paragraphs that received any seed (complete + partial) to total."""
        if self.total_paragraphs == 0:
            return 0.0
        return (
            self.paragraphs_with_complete_seed + self.paragraphs_with_partial_seed
        ) / self.total_paragraphs


# ---------------------------------------------------------------------------
# DeterministicSeedGenerator
# ---------------------------------------------------------------------------

class DeterministicSeedGenerator:
    """Deterministic template-based Java code generator from IR and Blueprint.

    Produces structurally correct Java reference implementations for paragraphs
    containing CICS commands and/or COMPUTE statements.  The output is fully
    deterministic — identical inputs always produce identical outputs.

    Args:
        ir_data:   Raw IR dict from ManifestLoader (control_flow, data_division, …).
        blueprint: Raw blueprint dict (entities, repositories, cics_metadata).
    """

    def __init__(self, ir_data: dict, blueprint: dict) -> None:
        self._ir_data = ir_data
        self._blueprint = blueprint
        self._entity_map: Dict[str, dict] = self._build_entity_map()
        self._repo_map: Dict[str, str] = self._build_repo_map()

    # ------------------------------------------------------------------
    # Lookup builders
    # ------------------------------------------------------------------

    def _build_entity_map(self) -> Dict[str, dict]:
        """Pre-build a lookup from entity names to entity dicts from blueprint.

        Iterates ``blueprint['entities']`` and keys each entity dict by its
        ``name`` field (case-sensitive).  If the blueprint has no ``entities``
        key the map is empty.
        """
        entity_map: Dict[str, dict] = {}
        entities = self._blueprint.get('entities', []) if self._blueprint else []
        for entity in entities:
            name = entity.get('name')
            if name:
                entity_map[name] = entity
        return entity_map

    def _build_repo_map(self) -> Dict[str, str]:
        """Pre-build a lookup from file names to repository field names.

        Iterates ``blueprint['repositories']`` and keys each repository's
        ``field_name`` by its associated ``file_name``.  If the blueprint has
        no ``repositories`` key the map is empty.
        """
        repo_map: Dict[str, str] = {}
        repositories = self._blueprint.get('repositories', []) if self._blueprint else []
        for repo in repositories:
            file_name = repo.get('file_name')
            field_name = repo.get('field_name')
            if file_name and field_name:
                repo_map[file_name] = field_name
        return repo_map

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def generate_seed(self, paragraph: dict) -> SeedResult:
        """Generate a reference implementation for a paragraph.

        Inspects paragraph statements for CICS commands and COMPUTE statements.
        Returns a ``SeedResult`` containing the snippet, status, and telemetry
        data.

        Snippet assembly rule:
            - When both ``cics_snippet`` and ``compute_snippet`` are present:
                  ``snippet = cics_snippet + '\\n\\n' + compute_snippet``
              (CICS always precedes COMPUTE in combined output)
            - When only one is present:
                  ``snippet = whichever is non-None``
            - When neither is present:
                  ``snippet = None``, ``status = "none"``

        Status derivation rule:
            - ``"complete"``: snippet is non-None AND all CicsContext fields
              resolved (``is_complete=True`` on every CicsContext) AND no
              COMPUTE statements were skipped (``skipped_compute_count == 0``)
            - ``"partial"``:  snippet is non-None but at least one CicsContext
              has ``is_complete=False`` OR ``skipped_compute_count > 0``
            - ``"none"``:     snippet is None
        """
        para_name = paragraph.get('name', 'UNKNOWN')

        try:
            return self._generate_seed_impl(paragraph, para_name)
        except Exception:
            logger.error(
                f"Exception during seed generation for paragraph '{para_name}' — "
                "returning SeedResult(status='none').",
                exc_info=True,
            )
            return SeedResult(
                paragraph_name=para_name,
                snippet=None,
                cics_snippet=None,
                compute_snippet=None,
                status="none",
                unresolved_fields=[],
                cics_command_types=[],
                compute_count=0,
                skipped_compute_count=0,
            )

    def _generate_seed_impl(self, paragraph: dict, para_name: str) -> SeedResult:
        """Internal implementation of generate_seed (no exception swallowing)."""
        # Generate individual portions
        cics_snippet, cics_contexts, cics_command_types = self._generate_cics_snippet(paragraph)
        compute_snippet, compute_count, skipped_compute_count = self._generate_compute_snippet(paragraph)

        # Generate seeds for common COBOL patterns (MOVE, EVALUATE, PERFORM VARYING, file I/O)
        common_snippet = self._generate_common_pattern_seeds(paragraph)

        # --- Snippet assembly ---
        parts = [s for s in (cics_snippet, compute_snippet, common_snippet) if s]
        snippet = '\n\n'.join(parts) if parts else None

        # --- Collect unresolved fields ---
        unresolved_fields: List[str] = []
        for ctx in cics_contexts:
            if not ctx.is_complete:
                if ctx.repo_field is None:
                    unresolved_fields.append(f"{ctx.file_name}:repo_field")
                if ctx.entity_type is None:
                    unresolved_fields.append(f"{ctx.file_name}:entity_type")
                if ctx.ridfld_getter is None:
                    unresolved_fields.append(f"{ctx.file_name}:ridfld_getter")

        # --- Status derivation ---
        if snippet is None:
            status = "none"
        else:
            all_cics_complete = all(ctx.is_complete for ctx in cics_contexts) if cics_contexts else True
            if all_cics_complete and skipped_compute_count == 0:
                status = "complete"
            else:
                status = "partial"

        return SeedResult(
            paragraph_name=para_name,
            snippet=snippet,
            cics_snippet=cics_snippet,
            compute_snippet=compute_snippet,
            status=status,
            unresolved_fields=unresolved_fields,
            cics_command_types=cics_command_types,
            compute_count=compute_count,
            skipped_compute_count=skipped_compute_count,
        )

    # ------------------------------------------------------------------
    # CICS context resolution (task 2.1)
    # ------------------------------------------------------------------

    def _find_repository_for_file(self, file_name: str) -> Optional[str]:
        """Search blueprint repositories for a CICS FILE reference.

        Returns the repository field_name (e.g. ``"customerRepository"``)
        or ``None`` if no match.
        """
        return self._repo_map.get(file_name)

    def _find_entity_for_file(self, file_name: str) -> Optional[dict]:
        """Search blueprint entities for a CICS FILE reference.

        Searches repositories for a matching ``file_name``, extracts the
        ``entity_name``, then looks up the entity in ``_entity_map``.

        Returns the entity dict or ``None`` if not found.
        """
        repositories = self._blueprint.get('repositories', []) if self._blueprint else []
        for repo in repositories:
            if repo.get('file_name') == file_name:
                entity_name = repo.get('entity_name')
                if entity_name:
                    return self._entity_map.get(entity_name)
        return None

    def _resolve_cics_context(self, cics_cmd: dict) -> CicsContext:
        """Resolve CICS context for a single CICS command statement.

        Extracts repository, entity, finder method, RIDFLD getter, and
        INTO/FROM variable mappings from IR + blueprint data.  Returns a
        partial ``CicsContext`` with ``None`` for any unresolved fields —
        never raises an exception.

        Requirements: 1.6, 1.7, 5.1, 5.2
        """
        cics_ctx = cics_cmd.get('metadata', {}).get('cics_context', {})
        command_type = cics_ctx.get('command', 'UNKNOWN')
        file_name = cics_ctx.get('file_name', '')

        # Commands that don't need repo/entity resolution
        no_repo_commands = {
            'SYNCPOINT', 'ROLLBACK', 'RETURN', 'SEND', 'RECEIVE',
            'LINK', 'XCTL',
        }

        repo_field: Optional[str] = None
        entity_type: Optional[str] = None
        finder_method: str = 'findById'
        ridfld_getter: Optional[str] = None
        into_var: Optional[str] = None
        from_var: Optional[str] = None

        if file_name:
            # Step 2: Look up repo_field
            repo_field = self._find_repository_for_file(file_name)

            # Step 3: Look up entity
            entity = self._find_entity_for_file(file_name)
            if entity:
                entity_type = entity.get('name')

                # Step 4: Derive finder_method from alternate_keys
                alt_keys = entity.get('alternate_keys', [])
                if alt_keys and len(alt_keys) > 0:
                    first_key = alt_keys[0]
                    # Use the camelCase Java field name from Blueprint
                    java_key_name = first_key if isinstance(first_key, str) else first_key.get('java_name', first_key.get('name', ''))
                    if java_key_name:
                        # Capitalize first letter for findByXxx
                        finder_method = f"findBy{java_key_name[0].upper()}{java_key_name[1:]}"

        # Step 5: Resolve RIDFLD getter
        ridfld_cobol = cics_ctx.get('ridfld')
        if ridfld_cobol:
            ridfld_getter = self._resolve_variable_getter(ridfld_cobol)

        # Step 6: Resolve INTO/FROM variables
        into_cobol = cics_ctx.get('into')
        if into_cobol:
            into_var = self._resolve_variable_getter(into_cobol)

        from_cobol = cics_ctx.get('from_field')
        if from_cobol:
            from_var = self._resolve_variable_getter(from_cobol)

        # Step 7: Determine is_complete
        if command_type in no_repo_commands:
            is_complete = True
        else:
            is_complete = (
                repo_field is not None
                and entity_type is not None
                and ridfld_getter is not None
            )

        return CicsContext(
            repo_field=repo_field,
            entity_type=entity_type,
            finder_method=finder_method,
            ridfld_getter=ridfld_getter,
            into_var=into_var,
            from_var=from_var,
            file_name=file_name or 'UNKNOWN',
            command_type=command_type,
            is_complete=is_complete,
        )

    # ------------------------------------------------------------------
    # Variable getter resolution (task 2.3)
    # ------------------------------------------------------------------

    def _resolve_variable_getter(self, cobol_name: str) -> str:
        """Map a COBOL variable name to its Java getter expression.

        Resolution logic:
            1. Search ``ir_data['data_division']['working_storage']`` for a
               variable whose ``name`` matches ``cobol_name``.
            2. If found and has ``java_name``, return ``ctx.get{JavaName}()``
               (capitalize first letter of java_name).
            3. If not found, convert COBOL name to camelCase: replace hyphens,
               lowercase, capitalize appropriately, return ``ctx.get{CamelCase}()``.

        Example: ``WS-CUST-ID`` -> ``ctx.getWsCustId()``

        Requirements: 5.2, 6.3
        """
        # Search working_storage for a matching variable
        working_storage = (
            self._ir_data.get('data_division', {}).get('working_storage', [])
        )
        for var_def in working_storage:
            if var_def.get('name') == cobol_name:
                java_name = var_def.get('java_name')
                if java_name:
                    capitalized = java_name[0].upper() + java_name[1:] if java_name else ''
                    return f"ctx.get{capitalized}()"

        # Fallback: convert COBOL name to camelCase
        camel = self._cobol_to_camel_case(cobol_name)
        return f"ctx.get{camel}()"

    @staticmethod
    def _cobol_to_camel_case(cobol_name: str) -> str:
        """Convert a COBOL variable name to PascalCase (for getter suffix).

        ``WS-CUST-ID`` -> ``WsCustId``
        ``ACCOUNT-NUMBER`` -> ``AccountNumber``
        """
        parts = cobol_name.split('-')
        return ''.join(part.capitalize() for part in parts)

    # ------------------------------------------------------------------
    # CICS snippet generation (task 2.2)
    # ------------------------------------------------------------------

    def _generate_cics_snippet(
        self, paragraph: dict
    ) -> Tuple[Optional[str], List[CicsContext], List[str]]:
        """Generate JPA code for all CICS commands in a paragraph.

        Iterates paragraph statements, filters for ``stmt_type == 'EXEC_CICS'``,
        resolves context per-command, and generates the appropriate Java code
        line(s) based on the CICS command support matrix.

        Returns:
            A 3-tuple of (cics_snippet_or_None, list_of_CicsContexts,
            list_of_command_type_strings).

        Requirements: 1.3, 1.4, 5.1, 5.2, 5.3, 5.4
        """
        statements = paragraph.get('statements', [])
        cics_stmts = [s for s in statements if s.get('stmt_type') == 'EXEC_CICS']

        if not cics_stmts:
            return None, [], []

        lines: List[str] = []
        contexts: List[CicsContext] = []
        command_types: List[str] = []

        for stmt in cics_stmts:
            ctx = self._resolve_cics_context(stmt)
            contexts.append(ctx)
            command_types.append(ctx.command_type)

            code_lines = self._generate_cics_command_code(ctx)
            lines.extend(code_lines)

        snippet = '\n'.join(lines) if lines else None
        return snippet, contexts, command_types

    def _generate_cics_command_code(self, ctx: CicsContext) -> List[str]:
        """Generate Java code line(s) for a single CICS command.

        Uses the CICS command support matrix from the design document.
        Generates TODO comments for unresolved fields.
        """
        cmd = ctx.command_type
        repo = ctx.repo_field
        entity = ctx.entity_type
        finder = ctx.finder_method
        key = ctx.ridfld_getter

        if cmd == 'READ':
            if repo and entity and key:
                entity_var = entity[0].lower() + entity[1:] if entity else 'entity'
                return [
                    f"Optional<{entity}> {entity_var} = {repo}.{finder}({key});",
                    f"{entity_var}.orElseThrow();",
                ]
            else:
                return self._todo_lines(ctx, 'READ')

        elif cmd == 'WRITE':
            if repo and ctx.from_var:
                return [f"{repo}.save({ctx.from_var});"]
            elif repo:
                entity_var = entity[0].lower() + entity[1:] if entity else 'entity'
                return [f"{repo}.save({entity_var});"]
            else:
                return self._todo_lines(ctx, 'WRITE')

        elif cmd == 'REWRITE':
            if repo and entity and key:
                entity_var = entity[0].lower() + entity[1:] if entity else 'entity'
                return [
                    f"Optional<{entity}> {entity_var} = {repo}.{finder}({key});",
                    f"// Update entity fields as needed",
                    f"{repo}.save({entity_var}.orElseThrow());",
                ]
            else:
                return self._todo_lines(ctx, 'REWRITE')

        elif cmd == 'DELETE':
            if repo and entity and key:
                return [
                    f"{repo}.{finder}({key}).ifPresent(e -> {repo}.delete(e));",
                ]
            else:
                return self._todo_lines(ctx, 'DELETE')

        elif cmd == 'SEND':
            return ['// CICS SEND MAP - Terminal I/O (handled by framework)']

        elif cmd == 'RECEIVE':
            return ['// CICS RECEIVE MAP - Terminal I/O (handled by framework)']

        elif cmd == 'LINK':
            return ['this.linkedService.execute(commarea);']

        elif cmd == 'XCTL':
            return [
                'this.linkedService.execute(commarea);',
                'return;',
            ]

        elif cmd == 'SYNCPOINT':
            return ['// CICS SYNCPOINT - handled by Spring @Transactional']

        elif cmd == 'ROLLBACK':
            return [
                'throw new CobolCicsGenericException(0, 0, "CICS ROLLBACK requested");',
            ]

        elif cmd == 'RETURN':
            return ['return;']

        elif cmd == 'STARTBR':
            return ['// CICS STARTBR - Browse cursor open (JPA: query initialization)']

        elif cmd == 'READNEXT':
            return ['// CICS READNEXT - Browse iteration (JPA: iterate query results)']

        elif cmd == 'ENDBR':
            return ['// CICS ENDBR - Browse cursor close (no-op in JPA)']

        else:
            return [f'// TODO: Unsupported CICS command: {cmd}']

    def _todo_lines(self, ctx: CicsContext, cmd: str) -> List[str]:
        """Generate TODO comment lines for unresolved CICS context fields."""
        lines: List[str] = []
        if ctx.repo_field is None:
            lines.append(f"// TODO: resolve repository for file {ctx.file_name}")
        if ctx.entity_type is None:
            lines.append(f"// TODO: resolve entity for file {ctx.file_name}")
        if ctx.ridfld_getter is None and cmd in ('READ', 'REWRITE', 'DELETE'):
            lines.append(f"// TODO: resolve RIDFLD key for file {ctx.file_name}")
        return lines if lines else [f"// TODO: resolve CICS {cmd} for file {ctx.file_name}"]

    # ------------------------------------------------------------------
    # COMPUTE generation (tasks 4.1 / 4.2)
    # ------------------------------------------------------------------

    def _traverse_ast_node(self, node: dict) -> str:
        """Recursively traverse an ANTLR expression tree dict to produce a
        CobolMath call chain with correct operator precedence.

        Node structure:
            {"type": "binary_op", "op": "+", "left": {...}, "right": {...}}
            {"type": "identifier", "name": "WS-AMOUNT"}
            {"type": "literal", "value": "100"}
            {"type": "unary_minus", "operand": {...}}

        Operator mapping:
            + -> CobolMath.add(left, right)
            - -> CobolMath.subtract(left, right)
            * -> CobolMath.multiply(left, right)
            / -> CobolMath.divide(left, right, scale, roundingMode)

        For divide, scale and roundingMode are included as arguments to
        prevent non-terminating decimal expansions.

        Requirements: 6.1, 6.4, 8.2
        """
        node_type = node.get('type')

        if node_type == 'literal':
            value = node.get('value', '0')
            return f'new BigDecimal("{value}")'

        if node_type == 'identifier':
            cobol_name = node.get('name', '')
            return self._resolve_variable_getter(cobol_name)

        if node_type == 'unary_minus':
            operand = self._traverse_ast_node(node['operand'])
            return f'{operand}.negate()'

        if node_type == 'binary_op':
            op = node.get('op', '+')
            left = self._traverse_ast_node(node['left'])
            right = self._traverse_ast_node(node['right'])

            op_map = {
                '+': 'CobolMath.add',
                '-': 'CobolMath.subtract',
                '*': 'CobolMath.multiply',
                '/': 'CobolMath.divide',
            }
            func = op_map.get(op, 'CobolMath.add')

            if op == '/':
                return f'{func}({left}, {right}, 10, RoundingMode.HALF_UP)'
            return f'{func}({left}, {right})'

        # Unknown node type — return a placeholder
        return 'new BigDecimal("0")'

    def _get_scale_and_rounding(self, target_var: str) -> Tuple[int, str]:
        """Read java_scale and rounding_mode from IR for a COMPUTE target variable.

        Searches working_storage for a variable matching ``target_var`` and
        reads the authoritatively resolved ``java_scale`` and ``rounding_mode``
        fields.  Defaults to ``(0, "DOWN")`` if absent.

        Requirements: 1.5, 1.8, 1.9, 6.2
        """
        working_storage = (
            self._ir_data.get('data_division', {}).get('working_storage', [])
        )
        for var_def in working_storage:
            if var_def.get('name') == target_var:
                scale = var_def.get('java_scale')
                rounding = var_def.get('rounding_mode')
                if scale is None:
                    scale = 0
                if rounding is None:
                    rounding = 'DOWN'
                return int(scale), str(rounding)
        return 0, 'DOWN'

    def _generate_compute_snippet(
        self, paragraph: dict
    ) -> Tuple[Optional[str], int, int]:
        """Generate CobolMath wrapper code for COMPUTE statements in a paragraph.

        Iterates paragraph statements, filters for ``stmt_type == 'COMPUTE'``,
        traverses each statement's ``_ast_node`` to produce CobolMath call chains,
        and applies ``setScale()`` to the ROOT expression only.

        Skips COMPUTE statements with absent/null ``_ast_node`` and logs a WARNING.
        Does NOT fall back to regex or string parsing of ``_raw_cobol``.

        Returns:
            A 3-tuple of (compute_snippet_or_None, compute_count,
            skipped_compute_count).

        Requirements: 1.5, 1.8, 1.9, 6.2, 8.2, 8.3, 8.4
        """
        statements = paragraph.get('statements', [])
        compute_stmts = [
            (i, s) for i, s in enumerate(statements)
            if s.get('stmt_type') == 'COMPUTE'
        ]

        if not compute_stmts:
            return None, 0, 0

        lines: List[str] = []
        compute_count = 0
        skipped_compute_count = 0

        for stmt_idx, stmt in compute_stmts:
            ast_node = stmt.get('_ast_node')
            if ast_node is None:
                skipped_compute_count += 1
                logger.warning(
                    "COMPUTE statement at index %d in paragraph '%s' has no "
                    "_ast_node — skipping (no regex fallback).",
                    stmt_idx,
                    paragraph.get('name', 'UNKNOWN'),
                )
                continue

            target_var = stmt.get('target_var', '')
            if not target_var:
                skipped_compute_count += 1
                logger.warning(
                    "COMPUTE statement at index %d in paragraph '%s' has no "
                    "target_var — skipping.",
                    stmt_idx,
                    paragraph.get('name', 'UNKNOWN'),
                )
                continue

            try:
                expr = self._traverse_ast_node(ast_node)
            except Exception:
                skipped_compute_count += 1
                logger.warning(
                    "COMPUTE statement at index %d in paragraph '%s' has "
                    "malformed _ast_node — skipping.",
                    stmt_idx,
                    paragraph.get('name', 'UNKNOWN'),
                )
                continue

            # Resolve target variable getter and scale/rounding
            target_getter = self._resolve_variable_getter(target_var)
            # Derive setter from getter: ctx.getXxx() -> ctx.setXxx(...)
            setter = target_getter.replace('.get', '.set', 1).rstrip(')')
            scale, rounding_mode = self._get_scale_and_rounding(target_var)

            # Apply setScale to ROOT of AST expression only
            if scale > 0:
                assignment = f"{setter}{expr}.setScale({scale}, RoundingMode.{rounding_mode}));"
            else:
                assignment = f"{setter}{expr});"

            lines.append(assignment)
            compute_count += 1

        snippet = '\n'.join(lines) if lines else None
        return snippet, compute_count, skipped_compute_count


    # ------------------------------------------------------------------
    # Common COBOL pattern seeds (MOVE, EVALUATE, PERFORM VARYING, file I/O)
    # ------------------------------------------------------------------

    def _generate_common_pattern_seeds(self, paragraph: dict) -> Optional[str]:
        """Generate deterministic Java seeds for common COBOL patterns.

        Handles MOVE chains, EVALUATE/WHEN (switch), PERFORM VARYING (for-loop),
        and basic file I/O (READ/WRITE).  Returns None if no patterns matched.
        """
        lines: List[str] = []
        statements = paragraph.get("statements") or []

        for stmt in statements:
            stype = (stmt.get("type") or stmt.get("stmt_type") or "").upper()

            if stype == "MOVE":
                seed = self._seed_move(stmt)
                if seed:
                    lines.append(seed)

            elif stype == "EVALUATE":
                seed = self._seed_evaluate(stmt)
                if seed:
                    lines.extend(seed)

            elif stype in ("PERFORM", "PERFORM_VARYING"):
                seed = self._seed_perform_varying(stmt)
                if seed:
                    lines.extend(seed)

            elif stype in ("READ", "WRITE", "REWRITE"):
                seed = self._seed_file_io(stmt, stype)
                if seed:
                    lines.append(seed)

        return "\n".join(lines) if lines else None

    def _seed_move(self, stmt: dict) -> Optional[str]:
        """MOVE source TO target → ctx.setTarget(ctx.getSource())."""
        source = stmt.get("source") or stmt.get("from") or ""
        targets = stmt.get("targets") or stmt.get("to") or []
        if isinstance(targets, str):
            targets = [targets]
        if not source or not targets:
            return None

        source_getter = self._resolve_variable_getter(source)
        parts = []
        for target in targets:
            if not target:
                continue
            target_getter = self._resolve_variable_getter(target)
            setter = target_getter.replace(".get", ".set", 1).rstrip(")")
            parts.append(f"{setter}{source_getter});")
        return "\n".join(parts) if parts else None

    def _seed_evaluate(self, stmt: dict) -> Optional[List[str]]:
        """EVALUATE subject WHEN value → switch/case."""
        subject = stmt.get("subject") or stmt.get("identifier") or ""
        whens = stmt.get("when_clauses") or stmt.get("whens") or []
        if not subject or not whens:
            return None

        subject_getter = self._resolve_variable_getter(subject)
        lines = [f"switch ({subject_getter}) {{"]
        for clause in whens:
            value = clause.get("value") or clause.get("condition") or ""
            if not value:
                continue
            if value.upper() == "OTHER":
                lines.append("    default:")
            else:
                # Wrap string values in quotes, leave numeric as-is
                if value.isdigit() or (value.startswith("-") and value[1:].isdigit()):
                    lines.append(f"    case {value}:")
                else:
                    lines.append(f'    case "{value}":')
            # Add a placeholder for the WHEN body
            body_stmts = clause.get("statements") or []
            if body_stmts:
                lines.append("        // WHEN body — see IR statements")
            lines.append("        break;")
        lines.append("}")
        return lines

    def _seed_perform_varying(self, stmt: dict) -> Optional[List[str]]:
        """PERFORM VARYING counter FROM start BY step UNTIL condition → for-loop."""
        varying = stmt.get("varying") or {}
        if not varying:
            # Regular PERFORM (method call) — not a loop
            target = stmt.get("target") or stmt.get("paragraph") or ""
            if target:
                method = self._cobol_to_camel_case(target)
                return [f"{method}(ctx);"]
            return None

        counter = varying.get("identifier") or varying.get("counter") or ""
        from_val = varying.get("from") or "1"
        by_val = varying.get("by") or "1"
        until_cond = varying.get("until") or ""

        if not counter:
            return None

        counter_getter = self._resolve_variable_getter(counter)
        counter_setter = counter_getter.replace(".get", ".set", 1).rstrip(")")

        # Build a for-loop
        lines = [
            f"// PERFORM VARYING {counter} FROM {from_val} BY {by_val} UNTIL {until_cond}",
            f"for ({counter_setter}new BigDecimal(\"{from_val}\")); "
            f"/* until {until_cond} */; "
            f"{counter_setter}{counter_getter}.add(new BigDecimal(\"{by_val}\")))) {{",
            "    // Loop body — see IR statements",
            "}",
        ]
        return lines

    def _seed_file_io(self, stmt: dict, stype: str) -> Optional[str]:
        """READ/WRITE/REWRITE → repository.findXxx / repository.save."""
        file_name = stmt.get("file") or stmt.get("file_name") or ""
        if not file_name:
            return None

        repo_field = self._find_repository_for_file(file_name)
        if not repo_field:
            return f"// {stype} {file_name} — no repository mapped"

        if stype == "READ":
            return f"var record = {repo_field}.findById(/* key */).orElse(null);"
        elif stype in ("WRITE", "REWRITE"):
            entity = self._find_entity_for_file(file_name)
            entity_var = self._cobol_to_camel_case(file_name) if not entity else self._cobol_to_camel_case(entity.get("name", file_name))
            return f"{repo_field}.save({entity_var});"
        return None
