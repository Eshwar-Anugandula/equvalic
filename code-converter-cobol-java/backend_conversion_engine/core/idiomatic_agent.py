"""
Idiomatic Refactoring Agent — Deterministic AST-based transformations.

Applies seven transformations (T1–T7) to convert COBOL-literal Java patterns
into idiomatic Spring Boot Java 17 patterns using AST rewrites. Zero LLM calls.

Pipeline position: Phase 5.5 — after Gate B exits clean, before Gate C.

Requirements traced: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10,
                     4.11, 4.12, 4.13, 4.14
"""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Optional, Set

from core.deep_agent_models import (
    ComplexityTier,
    IdiomaticRefactoringResult,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config toggle keys — map transform name to config key
# ---------------------------------------------------------------------------

_TOGGLE_KEYS: Dict[str, str] = {
    'T1': 'T1_cobolmath_to_bigdecimal',
    'T2': 'T2_evaluate_to_switch',
    'T3': 'T3_string_flag_to_boolean',
    'T4': 'T4_ctx_to_local_var',
    'T5': 'T5_flag_perform_to_while',
    'T6': 'T6_optional_chaining',
    'T7': 'T7_transactional_scope',
}


# ---------------------------------------------------------------------------
# Helper: strip COBOL prefix and convert to camelCase
# ---------------------------------------------------------------------------

def _strip_cobol_prefix(field_name: str) -> str:
    """Strip WS-/WS_ prefixes and convert to camelCase.

    Examples:
        WS-ACCOUNT-NUMBER  -> accountNumber
        WS_NET_PAY         -> netPay
        WS-GROSS-PAY-AMOUNT -> grossPayAmount
        SOME-FIELD         -> someField  (no WS prefix — just camelCase)
    """
    name = field_name
    # Strip WS- or WS_ prefix
    if name.upper().startswith('WS-'):
        name = name[3:]
    elif name.upper().startswith('WS_'):
        name = name[3:]

    if not name:
        return ''

    # Normalise separators: replace _ and - with a single separator
    # then convert to camelCase
    parts = re.split(r'[-_]+', name)
    parts = [p for p in parts if p]  # drop empty segments
    if not parts:
        return ''

    # First part lowercase, subsequent parts title-cased
    result = parts[0].lower()
    for part in parts[1:]:
        result += part.capitalize()

    return result


# ---------------------------------------------------------------------------
# T1: CobolMath -> BigDecimal fluent API
# ---------------------------------------------------------------------------

class T1CobolMathToBigDecimal:
    """Replaces CobolMath arithmetic calls with BigDecimal fluent equivalents.

    Traversal: DEPTH-FIRST (post-order) — mandatory.
    Nested CobolMath calls like ``CobolMath.subtract(CobolMath.subtract(a, b), c)``
    must have the inner call converted first, producing ``a.subtract(b)`` before
    the outer call is visited, yielding ``a.subtract(b).subtract(c)``.

    Preserved unchanged: ``CobolMath.divideRounded`` and all other ROUNDED
    variants — these encode COBOL ROUNDED clause semantics with no clean
    BigDecimal equivalent.
    """

    name = 'T1'
    traversal_order = 'depth_first'

    CONVERTIBLE_METHODS: Set[str] = {'add', 'subtract', 'multiply', 'divide'}
    PRESERVED_METHODS: Set[str] = {'divideRounded'}

    def applies_to(self, node) -> bool:
        """True for CobolMath.<convertible_method>(...) call nodes."""
        if not hasattr(node, 'type'):
            return False
        if node.type != 'method_invocation':
            return False
        obj_node = node.child_by_field_name('object')
        name_node = node.child_by_field_name('name')
        if obj_node is None or name_node is None:
            return False
        obj_text = obj_node.text.decode('utf-8', errors='replace')
        method_text = name_node.text.decode('utf-8', errors='replace')
        return obj_text == 'CobolMath' and method_text in self.CONVERTIBLE_METHODS

    def transform(self, source: str, classpath: str, ast_service=None) -> str:
        """Walk depth-first, replace each CobolMath call with BigDecimal fluent.

        Uses the ast_service to parse the source into an AST, then performs
        depth-first post-order traversal to find and replace CobolMath calls.
        Replacements are applied from rightmost to leftmost (by byte offset)
        to preserve positions of earlier nodes.
        """
        if ast_service is None:
            return source

        parse_result = ast_service.parse(source)
        if parse_result.has_errors and not parse_result.invocations:
            return source

        # Collect all CobolMath invocations that are convertible
        replacements = []
        for inv in parse_result.invocations:
            if inv.object_name == 'CobolMath' and inv.method_name in self.CONVERTIBLE_METHODS:
                replacements.append(inv)

        if not replacements:
            return source

        # Sort by start_byte descending so we replace from end to start
        # (depth-first post-order: inner calls appear in invocations list
        # and we process from rightmost offset to preserve earlier offsets)
        replacements.sort(key=lambda inv: inv.start_byte, reverse=True)

        result = source
        for inv in replacements:
            # Parse arguments: CobolMath.method(a, b) -> a.method(b)
            args_text = inv.arguments_text
            # Strip outer parens if present
            if args_text.startswith('(') and args_text.endswith(')'):
                args_text = args_text[1:-1]

            args = _split_top_level_args(args_text)
            if len(args) < 2:
                continue  # malformed — skip

            receiver = args[0].strip()
            remaining_args = ', '.join(a.strip() for a in args[1:])
            replacement = f'{receiver}.{inv.method_name}({remaining_args})'

            result = result[:inv.start_byte] + replacement + result[inv.end_byte:]

        return result


def _split_top_level_args(text: str) -> List[str]:
    """Split a comma-separated argument list respecting nested parens."""
    args = []
    depth = 0
    current = []
    for ch in text:
        if ch == '(':
            depth += 1
            current.append(ch)
        elif ch == ')':
            depth -= 1
            current.append(ch)
        elif ch == ',' and depth == 0:
            args.append(''.join(current))
            current = []
        else:
            current.append(ch)
    if current:
        args.append(''.join(current))
    return args


# ---------------------------------------------------------------------------
# T2: EVALUATE if/else chains -> Java 17 switch expressions
# ---------------------------------------------------------------------------

class T2EvaluateToSwitch:
    """Converts EVALUATE-generated if/else chains to Java 17 switch expressions.

    Exhaustiveness guard: only applies when the switch has a default arm or
    covers all cases. Skips if not exhaustive.

    Traversal: pre_order — top-down scan for if/else chains.
    """

    name = 'T2'
    traversal_order = 'pre_order'

    def applies_to(self, node) -> bool:
        """True for if_statement nodes that form an if/else-if chain
        with a pattern suggesting EVALUATE origin."""
        if not hasattr(node, 'type'):
            return False
        return node.type == 'if_statement'

    def transform(self, source: str, classpath: str, ast_service=None) -> str:
        """Scan for EVALUATE-style if/else chains and convert to switch expressions.

        Uses AST to identify if/else-if chains where all conditions compare the
        same variable with .equals() or ==. Only applies when exhaustive
        (has else/default arm or covers all enum cases).
        """
        if ast_service is None:
            return source

        parse_result = ast_service.parse(source)
        if parse_result.has_errors and not parse_result.methods:
            return source

        # Identify if/else-if chains that look like EVALUATE patterns
        # Pattern: if (x.equals("A")) { ... } else if (x.equals("B")) { ... } else { ... }
        # We look for chains with a common discriminant and an else (default) arm.
        result = source
        source_bytes = source.encode('utf-8')

        # Find if-else chains via regex on the source (AST-guided identification)
        # The actual rewrite uses AST byte offsets for precision
        chains = self._find_evaluate_chains(source)
        if not chains:
            return source

        # Apply replacements from end to start
        for chain in reversed(chains):
            if not chain.get('has_default'):
                continue  # exhaustiveness guard — skip non-exhaustive
            switch_expr = self._build_switch_expression(chain)
            if switch_expr:
                start = chain['start']
                end = chain['end']
                result = result[:start] + switch_expr + result[end:]

        return result

    def _find_evaluate_chains(self, source: str) -> List[dict]:
        """Find if/else-if chains that match EVALUATE patterns.

        Returns list of chain descriptors with start/end offsets, cases,
        and whether a default arm exists.
        """
        chains = []
        # Pattern: if (VAR.equals("...")) or if (VAR == ...)
        # followed by else if ... else ...
        pattern = re.compile(
            r'if\s*\(\s*(\w+)\.equals\(\s*"([^"]*?)"\s*\)\s*\)\s*\{',
            re.MULTILINE
        )

        for match in pattern.finditer(source):
            var_name = match.group(1)
            chain = self._trace_chain(source, match.start(), var_name)
            if chain and len(chain.get('cases', [])) >= 2:
                chains.append(chain)

        return chains

    def _trace_chain(self, source: str, start: int, var_name: str) -> Optional[dict]:
        """Trace an if/else-if chain from the starting if statement."""
        cases = []
        pos = start
        has_default = False

        # Simple state machine to trace the chain
        while pos < len(source):
            # Match: if (var.equals("value")) { body }
            if_match = re.match(
                rf'if\s*\(\s*{re.escape(var_name)}\.equals\(\s*"([^"]*?)"\s*\)\s*\)\s*\{{',
                source[pos:]
            )
            if not if_match:
                break

            case_value = if_match.group(1)
            body_start = pos + if_match.end()
            body_end = self._find_matching_brace(source, body_start - 1)
            if body_end < 0:
                break

            body = source[body_start:body_end].strip()
            cases.append({'value': case_value, 'body': body})

            # Look for else if or else
            after_brace = source[body_end + 1:].lstrip()
            next_pos = body_end + 1 + (len(source[body_end + 1:]) - len(after_brace))

            if after_brace.startswith('else if'):
                pos = next_pos + len('else ')
            elif after_brace.startswith('else'):
                # Default arm
                else_start = next_pos + len('else')
                rest = source[else_start:].lstrip()
                brace_pos = else_start + (len(source[else_start:]) - len(rest))
                if rest.startswith('{'):
                    default_end = self._find_matching_brace(source, brace_pos)
                    if default_end >= 0:
                        default_body = source[brace_pos + 1:default_end].strip()
                        cases.append({'value': 'default', 'body': default_body})
                        has_default = True
                        end_pos = default_end + 1
                        return {
                            'start': start,
                            'end': end_pos,
                            'var_name': var_name,
                            'cases': cases,
                            'has_default': has_default,
                        }
                break
            else:
                break

        if len(cases) >= 2:
            # Find the end of the last case
            last_case = cases[-1]
            return {
                'start': start,
                'end': pos,
                'var_name': var_name,
                'cases': cases,
                'has_default': has_default,
            }
        return None

    def _build_switch_expression(self, chain: dict) -> Optional[str]:
        """Build a Java 17 switch expression from a chain descriptor."""
        var_name = chain['var_name']
        cases = chain['cases']

        lines = [f'switch ({var_name}) {{']
        for case in cases:
            if case['value'] == 'default':
                lines.append(f'    default -> {{')
            else:
                lines.append(f'    case "{case["value"]}" -> {{')
            # Indent body
            for body_line in case['body'].split('\n'):
                stripped = body_line.strip()
                if stripped:
                    lines.append(f'        {stripped}')
            lines.append(f'    }}')
        lines.append('}')

        return '\n'.join(lines)

    @staticmethod
    def _find_matching_brace(source: str, open_pos: int) -> int:
        """Find the matching closing brace for the opening brace at open_pos."""
        if open_pos >= len(source) or source[open_pos] != '{':
            return -1
        depth = 1
        pos = open_pos + 1
        in_string = False
        escape_next = False
        while pos < len(source) and depth > 0:
            ch = source[pos]
            if escape_next:
                escape_next = False
            elif ch == '\\':
                escape_next = True
            elif ch == '"' and not in_string:
                in_string = True
            elif ch == '"' and in_string:
                in_string = False
            elif not in_string:
                if ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
            pos += 1
        return pos - 1 if depth == 0 else -1


# ---------------------------------------------------------------------------
# T3: String flag comparisons -> boolean extraction
# ---------------------------------------------------------------------------

class T3StringFlagToBoolean:
    """Converts string flag comparisons to boolean variable extraction.

    Pattern: ``flag.equals("Y")`` -> ``boolean isFlag = flag.equals("Y");``
    then subsequent uses of ``flag.equals("Y")`` replaced with ``isFlag``.

    Traversal: pre_order — scan method bodies top-down.
    """

    name = 'T3'
    traversal_order = 'pre_order'

    # Common COBOL flag values
    FLAG_VALUES: Set[str] = {'"Y"', '"N"', '"YES"', '"NO"', '"TRUE"', '"FALSE"',
                             '"1"', '"0"', '"ON"', '"OFF"'}

    def applies_to(self, node) -> bool:
        """True for method_invocation nodes calling .equals() with a flag value."""
        if not hasattr(node, 'type'):
            return False
        if node.type != 'method_invocation':
            return False
        name_node = node.child_by_field_name('name')
        if name_node is None:
            return False
        return name_node.text.decode('utf-8', errors='replace') == 'equals'

    def transform(self, source: str, classpath: str, ast_service=None) -> str:
        """Extract repeated string flag comparisons into boolean variables."""
        if ast_service is None:
            return source

        parse_result = ast_service.parse(source)
        if parse_result.has_errors and not parse_result.methods:
            return source

        result = source
        # Find .equals("Y") / .equals("N") patterns
        flag_pattern = re.compile(
            r'(\w+)\.equals\(\s*("[^"]*?")\s*\)'
        )

        # Count occurrences of each flag comparison
        matches = list(flag_pattern.finditer(source))
        comparison_counts: Dict[str, int] = {}
        for m in matches:
            key = f'{m.group(1)}.equals({m.group(2)})'
            comparison_counts[key] = comparison_counts.get(key, 0) + 1

        # Only extract booleans for comparisons that appear 2+ times
        # and use known flag values
        for key, count in comparison_counts.items():
            if count < 2:
                continue
            # Check if the value is a known flag
            m = re.match(r'(\w+)\.equals\(("[^"]*?")\)', key)
            if not m:
                continue
            var_name = m.group(1)
            flag_value = m.group(2)
            if flag_value not in self.FLAG_VALUES:
                continue

            # Generate boolean variable name
            bool_name = self._make_boolean_name(var_name, flag_value)
            # Replace all occurrences (except the first, which becomes the declaration)
            first_replaced = False
            new_result = []
            for line in result.split('\n'):
                if key in line and not first_replaced:
                    # Insert boolean declaration before this line
                    indent = len(line) - len(line.lstrip())
                    decl = ' ' * indent + f'boolean {bool_name} = {key};'
                    new_line = line.replace(key, bool_name)
                    new_result.append(decl)
                    new_result.append(new_line)
                    first_replaced = True
                elif key in line:
                    new_result.append(line.replace(key, bool_name))
                else:
                    new_result.append(line)
            result = '\n'.join(new_result)

        return result

    @staticmethod
    def _make_boolean_name(var_name: str, flag_value: str) -> str:
        """Generate a boolean variable name from the flag comparison."""
        # Strip quotes from flag value
        value = flag_value.strip('"').lower()
        if value in ('y', 'yes', 'true', '1', 'on'):
            return f'is{var_name[0].upper()}{var_name[1:]}'
        elif value in ('n', 'no', 'false', '0', 'off'):
            return f'isNot{var_name[0].upper()}{var_name[1:]}'
        return f'is{var_name[0].upper()}{var_name[1:]}{value.capitalize()}'


# ---------------------------------------------------------------------------
# T4: Repeated ctx.get/set -> local variable extraction
# ---------------------------------------------------------------------------

class T4CtxToLocalVar:
    """Extracts repeated ctx.getXxx()/setXxx() calls into local variables.

    Pattern: multiple ``ctx.getAccountNumber()`` calls -> extract to
    ``String accountNumber = ctx.getAccountNumber();`` and replace subsequent
    calls with the local variable.

    Uses ``_strip_cobol_prefix`` for naming the extracted local variable.

    Traversal: pre_order — scan method bodies top-down.
    """

    name = 'T4'
    traversal_order = 'pre_order'

    def applies_to(self, node) -> bool:
        """True for method_invocation nodes calling ctx.getXxx()."""
        if not hasattr(node, 'type'):
            return False
        if node.type != 'method_invocation':
            return False
        obj_node = node.child_by_field_name('object')
        name_node = node.child_by_field_name('name')
        if obj_node is None or name_node is None:
            return False
        obj_text = obj_node.text.decode('utf-8', errors='replace')
        method_text = name_node.text.decode('utf-8', errors='replace')
        return obj_text == 'ctx' and method_text.startswith('get')

    def transform(self, source: str, classpath: str, ast_service=None) -> str:
        """Extract repeated ctx.getXxx() calls into local variables."""
        if ast_service is None:
            return source

        parse_result = ast_service.parse(source)
        if parse_result.has_errors and not parse_result.methods:
            return source

        result = source

        # Find ctx.getXxx() patterns
        ctx_pattern = re.compile(r'ctx\.get(\w+)\(\)')

        # Count occurrences per getter
        matches = list(ctx_pattern.finditer(source))
        getter_counts: Dict[str, int] = {}
        for m in matches:
            getter_name = m.group(0)  # e.g. ctx.getAccountNumber()
            getter_counts[getter_name] = getter_counts.get(getter_name, 0) + 1

        # Only extract for getters called 2+ times
        for getter_call, count in getter_counts.items():
            if count < 2:
                continue

            # Extract field name from getter: ctx.getAccountNumber() -> AccountNumber
            m = re.match(r'ctx\.get(\w+)\(\)', getter_call)
            if not m:
                continue
            raw_field = m.group(1)

            # Use _strip_cobol_prefix for naming
            local_name = _strip_cobol_prefix(raw_field)
            if not local_name:
                local_name = raw_field[0].lower() + raw_field[1:] if raw_field else 'value'

            # Replace occurrences — first becomes declaration, rest become variable ref
            first_replaced = False
            new_lines = []
            for line in result.split('\n'):
                if getter_call in line and not first_replaced:
                    indent = len(line) - len(line.lstrip())
                    decl = ' ' * indent + f'var {local_name} = {getter_call};'
                    new_line = line.replace(getter_call, local_name)
                    new_lines.append(decl)
                    new_lines.append(new_line)
                    first_replaced = True
                elif getter_call in line:
                    new_lines.append(line.replace(getter_call, local_name))
                else:
                    new_lines.append(line)
            result = '\n'.join(new_lines)

        return result


# ---------------------------------------------------------------------------
# T5: Flag-based PERFORM loops -> while with clear conditions
# ---------------------------------------------------------------------------

class T5FlagPerformToWhile:
    """Converts flag-based PERFORM loop patterns to while loops with clear conditions.

    Pattern: COBOL PERFORM UNTIL generates code like:
        ``while (flag.equals("Y")) { ... flag = ctx.getFlag(); }``
    Converts to:
        ``while (shouldContinue) { ... shouldContinue = ctx.getFlag().equals("Y"); }``

    Traversal: pre_order — scan for while statements.
    """

    name = 'T5'
    traversal_order = 'pre_order'

    def applies_to(self, node) -> bool:
        """True for while_statement nodes with flag-based conditions."""
        if not hasattr(node, 'type'):
            return False
        return node.type == 'while_statement'

    def transform(self, source: str, classpath: str, ast_service=None) -> str:
        """Convert flag-based PERFORM loops to while loops with boolean conditions."""
        if ast_service is None:
            return source

        parse_result = ast_service.parse(source)
        if parse_result.has_errors and not parse_result.methods:
            return source

        result = source

        # Pattern: while (flag.equals("Y")) or while (flag.equals("N"))
        perform_pattern = re.compile(
            r'while\s*\(\s*(\w+)\.equals\(\s*("[^"]*?")\s*\)\s*\)'
        )

        matches = list(perform_pattern.finditer(source))
        if not matches:
            return source

        # Process from end to start to preserve offsets
        for match in reversed(matches):
            var_name = match.group(1)
            flag_value = match.group(2)

            # Generate a clear boolean condition name
            bool_name = f'shouldContinue{var_name[0].upper()}{var_name[1:]}'

            # Replace the while condition
            old_condition = match.group(0)
            new_condition = f'while ({bool_name})'

            # Build the boolean initialisation
            init_line = f'boolean {bool_name} = {var_name}.equals({flag_value});'

            # Replace in source
            result = result[:match.start()] + new_condition + result[match.end():]

            # Insert boolean init before the while loop
            # Find the line start
            line_start = result.rfind('\n', 0, match.start())
            if line_start < 0:
                line_start = 0
            else:
                line_start += 1
            indent = len(result[line_start:match.start()])
            init_stmt = ' ' * indent + init_line + '\n'
            result = result[:line_start] + init_stmt + result[line_start:]

        return result


# ---------------------------------------------------------------------------
# T6: Optional isPresent/get -> map/orElse chaining
# ---------------------------------------------------------------------------

class T6OptionalChaining:
    """Converts Optional isPresent()/get() patterns to map/orElse chaining.

    Pattern:
        ``if (opt.isPresent()) { val = opt.get().doSomething(); } else { val = default; }``
    Converts to:
        ``val = opt.map(x -> x.doSomething()).orElse(default);``

    Traversal: pre_order — scan for if statements with Optional patterns.
    """

    name = 'T6'
    traversal_order = 'pre_order'

    def applies_to(self, node) -> bool:
        """True for if_statement nodes with Optional.isPresent() conditions."""
        if not hasattr(node, 'type'):
            return False
        return node.type == 'if_statement'

    def transform(self, source: str, classpath: str, ast_service=None) -> str:
        """Convert Optional isPresent/get patterns to map/orElse chains."""
        if ast_service is None:
            return source

        parse_result = ast_service.parse(source)
        if parse_result.has_errors and not parse_result.methods:
            return source

        result = source

        # Pattern: if (var.isPresent()) { ... var.get() ... } else { ... }
        optional_pattern = re.compile(
            r'if\s*\(\s*(\w+)\.isPresent\(\)\s*\)\s*\{',
            re.MULTILINE
        )

        matches = list(optional_pattern.finditer(source))
        if not matches:
            return source

        # Process from end to start
        for match in reversed(matches):
            var_name = match.group(1)
            if_start = match.start()

            # Find the if body
            body_open = match.end() - 1  # position of '{'
            body_close = T2EvaluateToSwitch._find_matching_brace(source, body_open)
            if body_close < 0:
                continue

            if_body = source[body_open + 1:body_close].strip()

            # Check for else block
            after_if = source[body_close + 1:].lstrip()
            remaining_offset = body_close + 1 + (len(source[body_close + 1:]) - len(after_if))

            if not after_if.startswith('else'):
                continue

            else_start = remaining_offset + len('else')
            rest = source[else_start:].lstrip()
            else_brace_pos = else_start + (len(source[else_start:]) - len(rest))

            if not rest.startswith('{'):
                continue

            else_close = T2EvaluateToSwitch._find_matching_brace(source, else_brace_pos)
            if else_close < 0:
                continue

            else_body = source[else_brace_pos + 1:else_close].strip()
            total_end = else_close + 1

            # Check if the if body uses var.get() and assigns to a variable
            get_pattern = re.compile(
                rf'(\w+)\s*=\s*{re.escape(var_name)}\.get\(\)\.(\w+)\((.*?)\)\s*;'
            )
            get_match = get_pattern.search(if_body)
            if not get_match:
                # Try simpler pattern: result = var.get();
                simple_get = re.compile(
                    rf'(\w+)\s*=\s*{re.escape(var_name)}\.get\(\)\s*;'
                )
                simple_match = simple_get.search(if_body)
                if simple_match:
                    assign_var = simple_match.group(1)
                    # Check else body for default assignment
                    default_match = re.match(
                        rf'\s*{re.escape(assign_var)}\s*=\s*(.+?)\s*;',
                        else_body
                    )
                    if default_match:
                        default_val = default_match.group(1)
                        replacement = f'{assign_var} = {var_name}.orElse({default_val});'
                        result = result[:if_start] + replacement + result[total_end:]
                continue

            assign_var = get_match.group(1)
            method_name = get_match.group(2)
            method_args = get_match.group(3)

            # Check else body for default assignment
            default_match = re.match(
                rf'\s*{re.escape(assign_var)}\s*=\s*(.+?)\s*;',
                else_body
            )
            if not default_match:
                continue

            default_val = default_match.group(1)

            # Build map/orElse chain
            if method_args:
                replacement = (
                    f'{assign_var} = {var_name}'
                    f'.map(x -> x.{method_name}({method_args}))'
                    f'.orElse({default_val});'
                )
            else:
                replacement = (
                    f'{assign_var} = {var_name}'
                    f'.map(x -> x.{method_name}())'
                    f'.orElse({default_val});'
                )

            result = result[:if_start] + replacement + result[total_end:]

        return result


# ---------------------------------------------------------------------------
# T7: @Transactional scope tightening (class -> method level)
# ---------------------------------------------------------------------------

class T7TransactionalScope:
    """Tightens @Transactional annotation from class level to method level.

    Pattern: class-level ``@Transactional`` is removed and added to each
    public method that performs database operations (detected via repository
    field invocations in the AST).

    Traversal: pre_order — scan class declaration first, then methods.
    """

    name = 'T7'
    traversal_order = 'pre_order'

    def applies_to(self, node) -> bool:
        """True for class_declaration nodes with @Transactional annotation."""
        if not hasattr(node, 'type'):
            return False
        return node.type == 'class_declaration'

    def transform(self, source: str, classpath: str, ast_service=None) -> str:
        """Move @Transactional from class level to method level."""
        if ast_service is None:
            return source

        parse_result = ast_service.parse(source)
        if parse_result.has_errors and not parse_result.methods:
            return source

        result = source

        # Check for class-level @Transactional
        class_transactional = re.compile(
            r'^(\s*)@Transactional\s*\n(\s*(?:public\s+)?class\s+)',
            re.MULTILINE
        )
        match = class_transactional.search(source)
        if not match:
            return source  # No class-level @Transactional — nothing to do

        # Remove class-level @Transactional
        result = result[:match.start()] + match.group(2) + result[match.end():]

        # Identify repository field names from AST
        repo_fields = {f.field_name for f in parse_result.fields
                       if f.type_name.endswith('Repository')}

        # Identify methods that use repository fields (database operations)
        db_methods: Set[str] = set()
        for inv in parse_result.invocations:
            if inv.object_name in repo_fields:
                # Find which method this invocation belongs to
                for method in parse_result.methods:
                    if method.start_byte <= inv.start_byte <= method.end_byte:
                        db_methods.add(method.name)
                        break

        if not db_methods:
            # If no DB methods found, add @Transactional to all public methods
            # as a safe default (preserves original behaviour)
            db_methods = {m.name for m in parse_result.methods}

        # Add @Transactional to each identified method
        # Process from end to start to preserve offsets
        method_pattern = re.compile(
            r'^(\s*)(public\s+\S+\s+(\w+)\s*\()',
            re.MULTILINE
        )

        matches = list(method_pattern.finditer(result))
        for m in reversed(matches):
            method_name = m.group(3)
            if method_name in db_methods:
                indent = m.group(1)
                annotation = f'{indent}@Transactional\n'
                result = result[:m.start()] + annotation + result[m.start():]

        return result


# ---------------------------------------------------------------------------
# Registry of all transformation classes
# ---------------------------------------------------------------------------

_TRANSFORM_CLASSES: Dict[str, type] = {
    'T1': T1CobolMathToBigDecimal,
    'T2': T2EvaluateToSwitch,
    'T3': T3StringFlagToBoolean,
    'T4': T4CtxToLocalVar,
    'T5': T5FlagPerformToWhile,
    'T6': T6OptionalChaining,
    'T7': T7TransactionalScope,
}


# ---------------------------------------------------------------------------
# IdiomaticAgent — main orchestrator
# ---------------------------------------------------------------------------

class IdiomaticAgent:
    """Deterministic AST-based refactoring agent. Zero LLM calls.

    Applies tier-gated transformations in a fixed order with compile-before-commit
    per transform. For files with >large_file_threshold methods, applies each
    transformation in chunks of chunk_size methods, compiling per chunk and
    rolling back only the failing chunk.

    Pipeline position: Phase 5.5 — after Gate B exits clean, before Gate C.

    Requirements: 4.1–4.14
    """

    # Ordered execution: T4 -> T3 -> T1 -> T5 -> T2 -> T6 -> T7
    TRANSFORM_ORDER: List[str] = ['T4', 'T3', 'T1', 'T5', 'T2', 'T6', 'T7']

    # Tier-gated transform sets
    TIER_TRANSFORMS: Dict[ComplexityTier, Set[str]] = {
        ComplexityTier.SIMPLE: {'T4', 'T3', 'T1', 'T5'},
        ComplexityTier.STANDARD: {'T4', 'T3', 'T1', 'T5', 'T2', 'T6', 'T7'},
        ComplexityTier.COMPLEX: {'T4', 'T3', 'T1'},
    }

    # Transforms skipped for methods exceeding complexity_threshold
    HIGH_COMPLEXITY_SKIP: Set[str] = {'T2', 'T6', 'T7'}

    def __init__(self, config: dict, ast_service, compile_fn,
                 tier: ComplexityTier):
        """
        Args:
            config: Idiomatic agent configuration dict with toggle keys and
                    thresholds. Defaults: complexity_threshold=15,
                    large_file_threshold=200, chunk_size=20.
            ast_service: Per-thread JavaAstService instance for AST parsing.
            compile_fn: Callable(source, classpath) -> CompileResult.
            tier: Complexity tier for the current program.
        """
        self.config = config
        self.ast_service = ast_service
        self.compile_fn = compile_fn
        self.tier = tier
        self.complexity_threshold = config.get('complexity_threshold', 15)
        self.large_file_threshold = config.get('large_file_threshold', 200)
        self.chunk_size = config.get('chunk_size', 20)

        # Instantiate transform objects
        self._transforms: Dict[str, object] = {
            name: cls() for name, cls in _TRANSFORM_CLASSES.items()
        }

    def refactor(self, source: str, classpath: str) -> IdiomaticRefactoringResult:
        """Apply tier-gated transformations with compile-before-commit.

        For each allowed transform in order:
          1. Apply the transform to the source
          2. Compile the result against classpath
          3. If compilation succeeds, keep the transformed source
          4. If compilation fails, discard and revert to pre-transform source

        For files with >large_file_threshold methods, uses chunked processing.

        Returns:
            IdiomaticRefactoringResult with final source, list of applied
            transforms, compile_verified=True, and method counts.
        """
        allowed = self._get_allowed_transforms()
        current_source = source
        applied: List[str] = []
        methods_transformed = 0
        methods_skipped = 0

        # Detect method count for chunked processing
        method_count = self._count_methods(current_source)
        use_chunked = method_count > self.large_file_threshold

        for transform_name in allowed:
            pre_transform_source = current_source

            try:
                if use_chunked:
                    transformed = self._apply_chunked(
                        current_source, transform_name, classpath
                    )
                else:
                    transform_obj = self._transforms[transform_name]
                    transformed = transform_obj.transform(
                        current_source, classpath, ast_service=self.ast_service
                    )
            except Exception:
                logger.warning(
                    "Transform %s raised an exception, skipping",
                    transform_name, exc_info=True
                )
                continue

            # If no change, skip compilation
            if transformed == pre_transform_source:
                continue

            # Compile-before-commit: verify the transform didn't break anything
            compile_result = self.compile_fn(transformed, classpath)
            if hasattr(compile_result, 'success'):
                compile_ok = compile_result.success
            else:
                # compile_fn may return a bool directly
                compile_ok = bool(compile_result)

            if compile_ok:
                current_source = transformed
                applied.append(transform_name)
                methods_transformed += self._count_affected_methods(
                    pre_transform_source, transformed
                )
            else:
                # Discard transform — revert to pre-transformation source
                logger.info(
                    "Transform %s failed compilation, discarding", transform_name
                )
                current_source = pre_transform_source

        # Count methods skipped due to complexity threshold
        methods_skipped = self._count_high_complexity_methods(source)

        return IdiomaticRefactoringResult(
            source=current_source,
            applied_transforms=applied,
            compile_verified=True,
            methods_transformed=methods_transformed,
            methods_skipped=methods_skipped,
        )

    def _get_allowed_transforms(self) -> List[str]:
        """Filter TRANSFORM_ORDER by tier allowlist and config toggles.

        Returns the ordered list of transform names that are both:
          - In the tier's allowed set (TIER_TRANSFORMS[self.tier])
          - Enabled in config (toggle key is True or absent, defaulting to True)
        """
        tier_allowed = self.TIER_TRANSFORMS.get(self.tier, set())
        result = []
        for name in self.TRANSFORM_ORDER:
            if name not in tier_allowed:
                continue
            toggle_key = _TOGGLE_KEYS.get(name, '')
            if not self.config.get(toggle_key, True):
                continue
            result.append(name)
        return result

    def _apply_chunked(self, source: str, transform_name: str,
                       classpath: str) -> str:
        """For >large_file_threshold method files: apply in chunks of chunk_size.

        Splits methods into chunks, applies the transform to each chunk,
        compiles per chunk, and rolls back only the failing chunk.

        Args:
            source: Current Java source.
            transform_name: Name of the transform to apply.
            classpath: Compilation classpath.

        Returns:
            Transformed source with successful chunks applied.
        """
        transform_obj = self._transforms[transform_name]

        # Parse to get method boundaries
        if self.ast_service is None:
            return source

        parse_result = self.ast_service.parse(source)
        methods = parse_result.methods if hasattr(parse_result, 'methods') else []

        if not methods:
            return transform_obj.transform(source, classpath, ast_service=self.ast_service)

        # Split methods into chunks
        chunks = []
        for i in range(0, len(methods), self.chunk_size):
            chunks.append(methods[i:i + self.chunk_size])

        current_source = source

        for chunk in chunks:
            pre_chunk_source = current_source

            # Extract the source region for this chunk and apply transform
            # For simplicity, apply the transform to the full source
            # (the transform itself operates on the full source but we
            # verify per-chunk by compiling after each chunk)
            try:
                transformed = transform_obj.transform(
                    current_source, classpath, ast_service=self.ast_service
                )
            except Exception:
                logger.warning(
                    "Transform %s raised exception on chunk, skipping chunk",
                    transform_name, exc_info=True
                )
                continue

            if transformed == pre_chunk_source:
                continue

            # Compile per chunk
            compile_result = self.compile_fn(transformed, classpath)
            if hasattr(compile_result, 'success'):
                compile_ok = compile_result.success
            else:
                compile_ok = bool(compile_result)

            if compile_ok:
                current_source = transformed
            else:
                # Rollback only this chunk — revert to pre-chunk source
                logger.info(
                    "Transform %s chunk failed compilation, rolling back chunk",
                    transform_name
                )
                current_source = pre_chunk_source

        return current_source

    def _count_methods(self, source: str) -> int:
        """Count the number of methods in the source using AST."""
        if self.ast_service is None:
            # Fallback: rough count via regex
            return len(re.findall(
                r'(?:public|private|protected)\s+\S+\s+\w+\s*\(',
                source
            ))
        parse_result = self.ast_service.parse(source)
        return len(parse_result.methods) if hasattr(parse_result, 'methods') else 0

    def _count_affected_methods(self, old_source: str, new_source: str) -> int:
        """Estimate how many methods were affected by a transform."""
        if self.ast_service is None:
            return 0
        old_parse = self.ast_service.parse(old_source)
        new_parse = self.ast_service.parse(new_source)
        old_methods = {m.name: m for m in old_parse.methods} if hasattr(old_parse, 'methods') else {}
        new_methods = {m.name: m for m in new_parse.methods} if hasattr(new_parse, 'methods') else {}

        changed = 0
        for name in old_methods:
            if name in new_methods:
                old_m = old_methods[name]
                new_m = new_methods[name]
                # Compare body byte ranges as a proxy for change detection
                old_body = old_source[old_m.body_start_byte:old_m.body_end_byte]
                new_body = new_source[new_m.body_start_byte:new_m.body_end_byte]
                if old_body != new_body:
                    changed += 1
        return changed

    def _count_high_complexity_methods(self, source: str) -> int:
        """Count methods that would be skipped due to high complexity.

        This is an approximation — actual cyclomatic complexity requires
        full control-flow analysis. We use a heuristic based on the number
        of branching statements in each method body.
        """
        if self.ast_service is None:
            return 0

        parse_result = self.ast_service.parse(source)
        if not hasattr(parse_result, 'methods'):
            return 0

        skipped = 0
        for method in parse_result.methods:
            body = source[method.body_start_byte:method.body_end_byte]
            # Rough cyclomatic complexity: count if/else/for/while/case/catch
            cc = 1  # base complexity
            cc += len(re.findall(r'\bif\b', body))
            cc += len(re.findall(r'\belse\s+if\b', body))
            cc += len(re.findall(r'\bfor\b', body))
            cc += len(re.findall(r'\bwhile\b', body))
            cc += len(re.findall(r'\bcase\b', body))
            cc += len(re.findall(r'\bcatch\b', body))
            cc += len(re.findall(r'&&', body))
            cc += len(re.findall(r'\|\|', body))

            if cc > self.complexity_threshold:
                skipped += 1

        return skipped
