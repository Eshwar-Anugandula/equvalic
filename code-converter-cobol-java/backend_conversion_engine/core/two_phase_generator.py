"""
Two-Phase LLM Generation - Generate -> Verify -> Fix

This module implements a two-phase approach to LLM code generation:

Phase 1: Generate initial code from COBOL paragraph
Phase 2: Verify against Ground Truth Registry and self-correct

Benefits:
- LLM catches its own hallucinations
- Reduces reliance on brittle regex post-processing
- Self-correction is more context-aware than pattern matching

Architecture Improvement #2 from IMPROVEMENT_RECOMMENDATIONS.md

Logging: All LLM calls are logged to logs/llm_calls_*.log with full prompt/response.
"""

import re
from pathlib import Path
from typing import Dict, FrozenSet, List, Any, Optional, Tuple
from dataclasses import dataclass

from core.ground_truth_registry import GroundTruthRegistry
from core.type_contract import TypeContract
from utils.logging_config import get_logger, log_llm_call

logger = get_logger(__name__)


@dataclass
class GenerationResult:
    """Result of two-phase generation"""
    code: str
    phase1_code: str
    phase2_corrections: List[Dict[str, str]]
    validation_issues: List[Dict[str, Any]]
    confidence_score: float
    iterations: int
    success: bool
    error_message: Optional[str] = None


class TwoPhaseGenerator:
    """
    Two-Phase LLM Code Generator
    
    Phase 1: Generate code using standard prompt
    Phase 2: Validate against Ground Truth and request corrections
    
    This approach allows the LLM to self-correct common mistakes
    like abbreviated method names and type mismatches.
    """
    
    def __init__(
        self,
        llm_client,
        registry: GroundTruthRegistry,
        type_contract: TypeContract,
        max_iterations: int = 3,
        available_repo_variables: Optional[set] = None,
        resolution_context: Optional[Any] = None,
    ):
        """
        Initialize two-phase generator
        
        Args:
            llm_client: LLM client for code generation
            registry: Ground Truth Registry with valid methods
            type_contract: Type Contract with field types
            max_iterations: Maximum correction iterations
            available_repo_variables: Set of repository field names declared
                on the service class (e.g. ``{'customerRepository'}``).
                When provided, Phase 2 flags references to undeclared repos.
            resolution_context: Optional ResolutionContext for AST-based symbol
                resolution checking (R7.1). When provided, _validate_code()
                runs SymbolResolutionChecker as the final check.
        """
        self.llm = llm_client
        self.registry = registry
        self.type_contract = type_contract
        self.max_iterations = max_iterations
        self._available_repo_variables = available_repo_variables or set()
        self._resolution_context = resolution_context
        # Symbol resolution state — populated by _validate_code() for metrics (Task 8.1a)
        self._last_symbol_checker = None
        self._oscillation_state: Optional[Dict] = None
    
    def _to_camel_case(self, name: str) -> str:
        """Convert COBOL paragraph name to camelCase method name.
        Uses NamingUtils to avoid Object method overrides (e.g. finalize -> doFinalize).
        """
        if not name:
            return "unknown"
        from utils.naming_utils import NamingUtils
        return NamingUtils.paragraph_to_method_name(name)
    
    def generate_method(
        self,
        paragraph: Dict[str, Any],
        phase1_prompt: str,
        context: Dict[str, Any],
        program_name: str = None
    ) -> GenerationResult:
        """
        Generate method using two-phase approach
        
        Args:
            paragraph: COBOL paragraph definition from IR
            phase1_prompt: Initial generation prompt
            context: Additional context (variable mapping, entities, etc.)
            program_name: COBOL program name (for logging)
            
        Returns:
            GenerationResult with final code and metadata
        """
        paragraph_name = paragraph.get('name', 'UNKNOWN')
        method_name = self._to_camel_case(paragraph_name)

        # Enrich context with paragraph data so correction prompts have full spec
        if 'paragraph' not in context:
            context['paragraph'] = paragraph
        if 'method_name' not in context:
            context['method_name'] = method_name
        if 'paragraph_name' not in context:
            context['paragraph_name'] = paragraph_name

        logger.info(f"Two-phase generation for {paragraph_name} (program: {program_name})")
        
        # =====================================================================
        # PHASE 1: Initial Generation
        # =====================================================================
        
        try:
            phase1_response = self.llm.generate(
                prompt=phase1_prompt,
                method_name=method_name,
                paragraph_name=paragraph_name,
                program_name=program_name,
                tier="TWO_PHASE_1"
            )
            phase1_code = self._extract_code_from_response(phase1_response)
        except Exception as e:
            logger.error(f"Phase 1 generation failed: {e}")
            return GenerationResult(
                code="",
                phase1_code="",
                phase2_corrections=[],
                validation_issues=[],
                confidence_score=0.0,
                iterations=0,
                success=False,
                error_message=str(e)
            )
        
        if not phase1_code:
            logger.warning(f"Phase 1 returned empty code for {paragraph_name}")
            return GenerationResult(
                code="",
                phase1_code="",
                phase2_corrections=[],
                validation_issues=[],
                confidence_score=0.0,
                iterations=1,
                success=False,
                error_message="Phase 1 returned empty code"
            )
        
        # =====================================================================
        # PHASE 2: Validation and Self-Correction
        # =====================================================================
        
        current_code = phase1_code
        all_corrections = []
        iteration = 0
        issues: List[Dict[str, Any]] = []
        
        # R9: Set-based oscillation detection for symbol resolution
        prev_symbols: Optional[FrozenSet[str]] = None
        consecutive_growth = 0
        oscillation_record: Dict[str, Any] = {'exit_reason': None, 'history': []}
        
        while iteration < self.max_iterations:
            iteration += 1
            
            # Validate against Ground Truth
            issues = self._validate_code(current_code)
            
            # R9.1: Track unresolved symbol sets for oscillation detection
            current_symbols = frozenset(
                i['symbol'] for i in issues
                if i.get('type') == 'unresolved_symbol'
            )
            oscillation_record['history'].append({
                'iteration': iteration,
                'count': len(current_symbols),
                'symbols': sorted(current_symbols),
            })
            
            if not issues:
                logger.info(f"Phase 2: No issues found (iteration {iteration})")
                break
            
            logger.info(f"Phase 2: Found {len(issues)} issues (iteration {iteration})")
            
            # R9.2: Set-equality oscillation check
            if prev_symbols is not None and current_symbols == prev_symbols:
                logger.warning(
                    "[SymRes] Oscillation: same %d-symbol set across two iterations. Exiting.",
                    len(current_symbols),
                )
                oscillation_record['exit_reason'] = 'set_equality'
                break
            
            # R9.3: Runaway-growth backstop
            if prev_symbols is not None and len(current_symbols) > len(prev_symbols):
                consecutive_growth += 1
                if consecutive_growth >= 2:
                    logger.warning(
                        "[SymRes] Runaway growth: count increased %d consecutive times. Exiting.",
                        consecutive_growth,
                    )
                    oscillation_record['exit_reason'] = 'runaway_growth'
                    break
            else:
                consecutive_growth = 0
            
            prev_symbols = current_symbols
            
            # Build correction prompt
            correction_prompt = self._build_correction_prompt(
                current_code,
                issues,
                context
            )
            
            try:
                correction_response = self.llm.generate(
                    prompt=correction_prompt,
                    method_name=method_name,
                    paragraph_name=paragraph_name,
                    program_name=program_name,
                    tier=f"TWO_PHASE_2_ITER{iteration}"
                )
                corrected_code = self._extract_code_from_response(correction_response)
                
                if corrected_code:
                    # Stub-regeneration backstop: if the correction was for a
                    # parse failure AND the result is suspiciously short, the
                    # LLM gave up rather than regenerated. Revert to phase1
                    # code — a buggy real implementation is more recoverable
                    # than a 57-char stub.
                    had_parse_failure = any(
                        i.get('kind') == 'parse_failure' for i in issues
                    )
                    if had_parse_failure and self._is_stub_output(
                        corrected_code, paragraph
                    ):
                        logger.warning(
                            "[Phase2] Correction for %s returned a stub "
                            "(%d chars) after parse failure — reverting to "
                            "phase1 output to preserve logic",
                            method_name, len(corrected_code),
                        )
                        current_code = phase1_code
                        oscillation_record['exit_reason'] = 'stub_regeneration'
                        break

                    all_corrections.append({
                        'iteration': iteration,
                        'issues': issues,
                        'corrections_applied': len(issues)
                    })
                    current_code = corrected_code
                else:
                    logger.warning(f"Correction returned empty code (iteration {iteration})")
                    break
                    
            except Exception as e:
                logger.error(f"Phase 2 correction failed: {e}")
                break
        
        # Store oscillation state for metrics harvesting (Task 8.1a)
        self._oscillation_state = oscillation_record
        
        # Calculate confidence score.
        # If the loop exited cleanly (no issues on last iteration), skip the
        # redundant _validate_code call — it's expensive with SymRes enabled.
        if not issues:
            remaining_issues = []
        else:
            remaining_issues = self._validate_code(current_code)
        confidence = self._calculate_confidence(
            paragraph,
            current_code,
            remaining_issues
        )
        
        return GenerationResult(
            code=current_code,
            phase1_code=phase1_code,
            phase2_corrections=all_corrections,
            validation_issues=remaining_issues,
            confidence_score=confidence,
            iterations=iteration,
            success=len(remaining_issues) == 0
        )
    
    def _validate_code(self, code: str) -> List[Dict[str, Any]]:
        """
        Validate code against Ground Truth Registry
        
        Checks for:
        - Invalid getter/setter method calls
        - Type mismatches
        - Substring on non-String types
        - Setter assignment compatibility (Type Contract)
        - Getter called with arguments (should be no-arg)
        - Empty setter calls (missing required argument)
        """
        issues = []
        
        # 1. Check for invalid method calls
        method_issues = self.registry.validate_code_snippet(code)
        for issue in method_issues:
            issues.append({
                'type': 'invalid_method',
                'method': issue['method'],
                'correct': issue['correct'],
                'message': issue['message']
            })
        
        # 2. Check for substring on Integer/Long
        substring_issues = self._check_substring_issues(code)
        issues.extend(substring_issues)
        
        # 3. Check for type mismatches in local variable declarations
        type_issues = self._check_type_declarations(code)
        issues.extend(type_issues)

        # 4. Check setter assignment types using Type Contract
        assignment_issues = self._check_assignment_types(code)
        issues.extend(assignment_issues)
        
        # 5. Check for getters called with arguments (should be no-arg)
        getter_arg_issues = self._check_getter_with_args(code)
        issues.extend(getter_arg_issues)
        
        # 6. Check for setters called with no arguments (missing required arg)
        setter_empty_issues = self._check_empty_setters(code)
        issues.extend(setter_empty_issues)
        
        # 7. Check for SQLCODE confusion (using wrong field for SQL status)
        sqlcode_issues = self._check_sqlcode_confusion(code)
        issues.extend(sqlcode_issues)
        
        # 8. Check for repository return type mismatches (common LLM error)
        repo_type_issues = self._check_repository_type_mismatch(code)
        issues.extend(repo_type_issues)

        # 9. Symbol resolution: flag references to undeclared repository fields
        undeclared_repo_issues = self._check_undeclared_repo_references(code)
        issues.extend(undeclared_repo_issues)
        
        # 10. AST-based symbol resolution — FINAL check (R7.2, R7.4)
        if self._resolution_context:
            # Task 5.1.a: Kill-switch — read config to check if enabled
            if self._is_symbol_resolution_enabled():
                from core.symbol_resolution_checker import SymbolResolutionChecker
                severity = self._get_symbol_resolution_severity()
                checker = SymbolResolutionChecker(self._resolution_context, severity=severity)
                symbol_issues = checker.check(code)
                filtered = checker.filter_by_severity(symbol_issues)
                # Convert to LLM-actionable messages
                for sr_dict in filtered:
                    sr_dict["message"] = self._format_symres_message(sr_dict)
                issues.extend(filtered)
                # Store reference for metrics harvesting (Task 8.1a)
                self._last_symbol_checker = checker
            else:
                logger.debug("[SymRes] disabled by config")
        else:
            logger.debug("[SymRes] skipped: no ResolutionContext (R7.3)")

        # 11. Delimiter balance check — catches truncated LLM output
        delim_issue = self._check_delimiter_balance(code)
        if delim_issue:
            issues.append(delim_issue)

        return issues
    
    def _check_repository_type_mismatch(self, code: str) -> List[Dict[str, Any]]:
        """
        Check for repository return type mismatches.
        
        Common LLM error: Using wrong type for repository.findAll() result.
        E.g., List<CustomerResult> rows = customerMasterRepository.findAll();
        should be List<CustomerMaster> rows = ...
        """
        issues = []
        
        # Pattern: List<WrongType> var = xxxRepository.findAll()
        # The entity type should match the repository prefix
        repo_pattern = r'List<(\w+)>\s+\w+\s*=\s*(\w+)Repository\.findAll\(\)'
        
        for match in re.finditer(repo_pattern, code):
            list_type = match.group(1)  # e.g., "CustomerResult"
            repo_name = match.group(2)  # e.g., "customerMaster"
            
            # Convert repo name to expected entity name (camelCase -> PascalCase)
            expected_entity = repo_name[0].upper() + repo_name[1:]
            
            if list_type != expected_entity:
                issues.append({
                    'type': 'repository_type_mismatch',
                    'found_type': list_type,
                    'expected_type': expected_entity,
                    'repository': f'{repo_name}Repository',
                    'message': f'{repo_name}Repository.findAll() returns List<{expected_entity}>, '
                              f'not List<{list_type}>. Change the variable type.'
                })
        
        return issues

    def _check_undeclared_repo_references(self, code: str) -> List[Dict[str, Any]]:
        """Check for references to repository variables not declared on the service.

        When ``_available_repo_variables`` is populated (from the service
        class field declarations), any ``xxxRepository.method()`` call where
        ``xxxRepository`` is not in the available set is flagged.  This
        catches the common LLM hallucination of inventing repository fields
        that don't exist.
        """
        if not self._available_repo_variables:
            return []

        issues: List[Dict[str, Any]] = []
        # Match: someRepository.someMethod(
        for match in re.finditer(r'\b(\w+Repository)\.\w+\(', code):
            repo_ref = match.group(1)
            field_name = repo_ref[0].lower() + repo_ref[1:]
            if field_name not in self._available_repo_variables and repo_ref not in self._available_repo_variables:
                # Skip if it's a local variable declaration (not a field reference)
                if re.search(rf'\b(?:final\s+)?{re.escape(repo_ref)}\s+\w+\s*=', code):
                    continue
                issues.append({
                    'type': 'undeclared_repository',
                    'repository': field_name,
                    'message': (
                        f"'{field_name}' is not a declared service field. "
                        f"Available repositories: {sorted(self._available_repo_variables)}. "
                        f"Remove the reference or use an available repository."
                    ),
                })
        return issues

    @staticmethod
    def _format_symres_message(sr_dict: Dict[str, Any]) -> str:
        """Build a compact, LLM-actionable message from a SymRes issue dict."""
        kind = sr_dict.get("kind", "")
        symbol = sr_dict.get("symbol", "")
        original_msg = sr_dict.get("message", "")

        if kind == "parse_failure":
            return (
                "The previous output could not be parsed as valid Java. "
                "Emit one complete, syntactically valid method. "
                "Ensure all parentheses, braces, and semicolons balance. "
                "Do not include markdown fences or commentary outside the method."
            )
        if kind == "ctx_method":
            return (
                f"Method '{symbol}' does not exist on the ProgramContext. "
                f"Use only methods declared in the context class. "
                f"{original_msg}"
            )
        if kind == "field_or_variable":
            return (
                f"Identifier '{symbol}' is not declared. "
                f"Use only fields listed in the service's @Autowired section, "
                f"method parameters, or locally declared variables. "
                f"{original_msg}"
            )
        # Fallback: use the original hint message
        return original_msg or f"Unresolved symbol '{symbol}' ({kind})."

    @staticmethod
    def _check_delimiter_balance(code: str) -> Optional[Dict[str, Any]]:
        """Check Java delimiter balance (after stripping strings and comments).

        Returns an issue dict if unbalanced, triggering regeneration.
        """
        if not code or not code.strip():
            return None
        # Strip comments and string/char literals to avoid counting
        # delimiters inside strings
        stripped = re.sub(r'/\*[\s\S]*?\*/', '', code)
        stripped = re.sub(r'//[^\n]*', '', stripped)
        stripped = re.sub(r'"(?:[^"\\]|\\.)*"', '""', stripped)
        stripped = re.sub(r"'(?:[^'\\]|\\.)*'", "''", stripped)

        op, cp = stripped.count('('), stripped.count(')')
        ob, cb = stripped.count('{'), stripped.count('}')
        osq, csq = stripped.count('['), stripped.count(']')

        if op == cp and ob == cb and osq == csq:
            return None

        return {
            'type': 'unresolved_symbol',
            'kind': 'unbalanced_delimiters',
            'symbol': '<delimiter_imbalance>',
            'message': (
                f"Method has unbalanced delimiters: "
                f"parens {op}/{cp}, braces {ob}/{cb}, brackets {osq}/{csq}. "
                f"Emit a complete, syntactically valid method body."
            ),
        }

    @staticmethod
    def _load_generation_config() -> Dict[str, Any]:
        """Load generation_config.yaml and return the parsed dict.

        Caches nothing — called infrequently (once per _validate_code invocation
        that has a ResolutionContext). Uses the same discovery path as
        ``ConversionEngine.__init__``.
        """
        import os
        try:
            import yaml
        except ImportError:
            return {}
        config_path = os.environ.get(
            'GENERATION_CONFIG_PATH',
            str(Path(__file__).parent.parent / 'config' / 'generation_config.yaml'),
        )
        try:
            with open(config_path, 'r') as f:
                return yaml.safe_load(f) or {}
        except Exception:
            return {}

    def _is_symbol_resolution_enabled(self) -> bool:
        """Task 5.1.a: Check kill-switch ``generation.symbol_resolution.enabled``.

        Default ``True`` — symbol resolution runs unless explicitly disabled.
        """
        cfg = self._load_generation_config()
        sr = cfg.get('generation', {}).get('symbol_resolution', {})
        return sr.get('enabled', True)

    def _get_symbol_resolution_severity(self) -> str:
        """Read ``generation.symbol_resolution.severity`` from config.

        Default ``'warn'``.  The SymbolResolutionChecker._resolve_severity
        method handles env-var override and invalid-value fallback.
        """
        cfg = self._load_generation_config()
        sr = cfg.get('generation', {}).get('symbol_resolution', {})
        return sr.get('severity', 'warn')

    def _check_sqlcode_confusion(self, code: str) -> List[Dict[str, Any]]:
        """
        Check for SQLCODE confusion patterns.
        
        Common LLM mistakes:
        - Using ctx.getHcustid() or ctx.getPasswd() to check SQL status
        - Comparing String fields to 0 for SQL status
        """
        issues = []
        
        # Pattern: String field compared to 0 or BigDecimal.ZERO (likely SQLCODE confusion)
        # e.g., ctx.getHcustid() == 0 or ctx.getHcustid().compareTo(BigDecimal.ZERO)
        sqlcode_confusion_patterns = [
            # String getter compared to numeric 0
            (r'ctx\.get(Hcustid|Passwd|Username|Dbname|Hname)\s*\(\)\s*==\s*0', 
             'Using {field} to check SQL status. Use ctx.getSqlCode() instead.'),
            # String getter with .compareTo(BigDecimal.ZERO)
            (r'ctx\.get(Hcustid|Passwd|Username|Dbname|Hname)\s*\(\)\s*\.compareTo\s*\(\s*(?:java\.math\.)?BigDecimal\.ZERO\s*\)',
             'Using {field} with BigDecimal comparison. For SQL status, use ctx.getSqlCode() == 0'),
            # String getter with .equals(0) or Integer.valueOf(0).equals
            (r'(?:Integer\.valueOf\(0\)|0)\s*\.equals\s*\(\s*ctx\.get(Hcustid|Passwd|Username|Dbname|Hname)\s*\(\)\s*\)',
             'Using {field} for SQL status check. Use ctx.getSqlCode() == 0 instead.'),
        ]
        
        for pattern, message_template in sqlcode_confusion_patterns:
            for match in re.finditer(pattern, code):
                field = match.group(1) if match.lastindex else 'unknown field'
                issues.append({
                    'type': 'sqlcode_confusion',
                    'field': field,
                    'message': message_template.format(field=field)
                })
        
        return issues

    def _check_assignment_types(self, code: str) -> List[Dict[str, Any]]:
        """Check setter assignments against Type Contract."""
        issues = []

        if not self.type_contract:
            return issues

        # Build a map of local variable types
        var_types = {}
        # Examples:
        # String name = ...
        # Integer count = ...
        # BigDecimal total = ...
        # List<CustomerResult> results = ...
        decl_pattern = r'\b([A-Za-z0-9_<>]+)\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*='
        for match in re.finditer(decl_pattern, code):
            declared_type = match.group(1)
            var_name = match.group(2)
            var_types[var_name] = declared_type

        # Find setter calls: ctx.setXxx(expr)
        setter_pattern = r'ctx\.(set[A-Z][a-zA-Z0-9]*)\s*\(\s*([^)]+?)\s*\)\s*;'
        for match in re.finditer(setter_pattern, code):
            setter = match.group(1)
            expr = match.group(2).strip()

            if setter not in self.registry.valid_setters:
                continue

            field_info = self.registry.valid_setters[setter]
            target_field = field_info.java_name

            source_type = self._infer_expr_type(expr, var_types)
            if not source_type:
                continue

            is_valid, conversion = self.type_contract.validate_assignment(target_field, source_type)
            if not is_valid:
                issues.append({
                    'type': 'assignment_type_mismatch',
                    'setter': setter,
                    'target': target_field,
                    'source_type': source_type,
                    'target_type': self.type_contract.get_type(target_field),
                    'message': f"{setter}() expects {self.type_contract.get_type(target_field)} "
                               f"but expression type is {source_type}"
                })

        return issues

    def _infer_expr_type(self, expr: str, var_types: Dict[str, str]) -> Optional[str]:
        """Infer Java type from an expression string."""
        # String literal
        if re.match(r'^\".*\"$', expr):
            return 'String'

        # Integer literal (including 00, 02)
        if re.match(r'^\d+$', expr):
            return 'int'

        # BigDecimal literal
        if 'BigDecimal.ZERO' in expr or 'new BigDecimal' in expr or 'java.math.BigDecimal' in expr:
            return 'BigDecimal'

        # ctx.getXxx() call
        getter_match = re.match(r'ctx\.(get[A-Z][a-zA-Z0-9]*)\s*\(\s*\)', expr)
        if getter_match:
            getter = getter_match.group(1)
            if getter in self.registry.valid_getters:
                return self.registry.valid_getters[getter].java_type.replace('java.math.', '')

        # Local variable
        if expr in var_types:
            declared = var_types[expr]
            # Normalize common types
            if declared.startswith('List<') or declared == 'List':
                return 'List'
            return declared.replace('java.math.', '')

        return None
    
    def _check_substring_issues(self, code: str) -> List[Dict[str, Any]]:
        """Check for substring called on non-String types"""
        issues = []
        
        # Pattern: ctx.getXxx().substring(...)
        pattern = r'ctx\.(get[A-Z][a-zA-Z0-9]*)\(\)\s*\.substring\s*\('
        
        for match in re.finditer(pattern, code):
            getter = match.group(1)
            
            # Get field type from registry
            if getter in self.registry.valid_getters:
                field_info = self.registry.valid_getters[getter]
                if field_info.java_type in ('Integer', 'Long', 'int', 'long'):
                    issues.append({
                        'type': 'substring_on_integer',
                        'method': getter,
                        'current_type': field_info.java_type,
                        'message': f"{getter}() returns {field_info.java_type}, not String. "
                                  f"Use String.valueOf(ctx.{getter}()).substring(...)"
                    })
        
        return issues
    
    def _check_type_declarations(self, code: str) -> List[Dict[str, Any]]:
        """Check for type mismatches in variable declarations"""
        issues = []
        
        # Pattern: Type varName = ctx.getXxx();
        pattern = r'(Integer|Long|String|BigDecimal)\s+(\w+)\s*=\s*ctx\.(get[A-Z][a-zA-Z0-9]*)\(\)'
        
        for match in re.finditer(pattern, code):
            declared_type = match.group(1)
            var_name = match.group(2)
            getter = match.group(3)
            
            # Get actual type from registry
            if getter in self.registry.valid_getters:
                field_info = self.registry.valid_getters[getter]
                actual_type = field_info.java_type
                
                # Normalize types for comparison
                actual_normalized = actual_type.replace('java.math.', '')
                declared_normalized = declared_type.replace('java.math.', '')
                
                if actual_normalized != declared_normalized:
                    # Check if it's a significant mismatch
                    if (actual_normalized == 'Long' and declared_normalized == 'Integer') or \
                       (actual_normalized == 'Integer' and declared_normalized == 'Long'):
                        issues.append({
                            'type': 'type_mismatch',
                            'variable': var_name,
                            'declared': declared_type,
                            'actual': actual_type,
                            'message': f"Variable '{var_name}' declared as {declared_type} but "
                                      f"{getter}() returns {actual_type}"
                        })
        
        return issues
    
    def _check_getter_with_args(self, code: str) -> List[Dict[str, Any]]:
        """Check for getters called with arguments (should be no-arg)"""
        issues = []
        
        # Pattern: ctx.getXxx(something) where something is not empty
        pattern = r'ctx\.(get[A-Z][a-zA-Z0-9]*)\s*\(\s*([^)]+)\s*\)'
        
        for match in re.finditer(pattern, code):
            getter = match.group(1)
            args = match.group(2).strip()
            
            # Skip if no actual arguments (empty or whitespace)
            if not args:
                continue
            
            # Check if this getter is in registry (and thus should be no-arg)
            if getter in self.registry.valid_getters:
                issues.append({
                    'type': 'getter_with_args',
                    'method': getter,
                    'args': args,
                    'message': f"ctx.{getter}() should not have arguments. "
                              f"Found: ctx.{getter}({args}). Remove the argument."
                })
        
        return issues
    
    def _check_empty_setters(self, code: str) -> List[Dict[str, Any]]:
        """Check for setters called with no arguments (missing required arg)"""
        issues = []
        
        # Pattern: ctx.setXxx() with no arguments
        pattern = r'ctx\.(set[A-Z][a-zA-Z0-9]*)\s*\(\s*\)'
        
        for match in re.finditer(pattern, code):
            setter = match.group(1)
            
            # Check if this setter is in registry (and thus requires an arg)
            if setter in self.registry.valid_setters:
                field_info = self.registry.valid_setters[setter]
                expected_type = field_info.java_type.replace('java.math.', '')
                
                # Suggest default value based on type
                if 'BigDecimal' in expected_type:
                    default = 'BigDecimal.ZERO'
                elif expected_type in ('Integer', 'Long', 'int', 'long'):
                    default = '0'
                elif expected_type == 'String':
                    default = '""'
                else:
                    default = 'null'
                
                issues.append({
                    'type': 'empty_setter',
                    'method': setter,
                    'expected_type': expected_type,
                    'message': f"ctx.{setter}() requires a {expected_type} argument. "
                              f"Use ctx.{setter}({default}) or provide the correct value."
                })
        
        return issues
    
    def _build_correction_prompt(
        self,
        code: str,
        issues: List[Dict[str, Any]],
        context: Dict[str, Any]
    ) -> str:
        """Build a prompt for Phase 2 self-correction.

        When a parse_failure is present, the previous ``code`` is likely
        meaningless — we lead with the COBOL paragraph spec instead so the
        LLM regenerates substantive logic rather than returning a stub.
        """
        issue_descriptions = []
        parse_failed = False
        delim_failed = False
        for i, issue in enumerate(issues, 1):
            issue_descriptions.append(f"{i}. {issue['message']}")
            kind = issue.get('kind', '')
            if kind == 'parse_failure':
                parse_failed = True
            elif kind == 'unbalanced_delimiters':
                delim_failed = True

        valid_methods = context.get('valid_methods', [])[:20]

        # Pull paragraph context — enriched by generate_method()
        paragraph = context.get('paragraph') or {}
        method_name = context.get('method_name', '')
        paragraph_name = paragraph.get('name', '')

        # Extract COBOL source/description from the paragraph IR
        paragraph_spec = self._extract_paragraph_spec(paragraph)

        # R8.1, R8.2: UNRESOLVED SYMBOLS section
        unresolved = [
            i for i in issues
            if i.get('type') == 'unresolved_symbol'
            and i.get('kind') not in ('parse_failure', 'unbalanced_delimiters')
        ]
        unresolved_section = ""
        if unresolved:
            unresolved_lines = [f"- {i['message']}" for i in unresolved]
            unresolved_section = f"""
## UNRESOLVED SYMBOLS (HIGHEST PRIORITY)
The following identifiers do not resolve to any field, parameter, local variable, or imported class:

{chr(10).join(unresolved_lines)}

For each unresolved symbol, you MUST either:
(a) Remove the line entirely if not essential, OR
(b) Use an available alternative, OR
(c) Implement using ctx getters/setters only.
DO NOT invent new fields, repositories, or services.
"""

        # ── PARSE FAILURE OR DELIMITER IMBALANCE ──
        # Previous code is broken beyond readability. Lead with spec.
        if parse_failed or delim_failed:
            return f"""Your previous Java output was not syntactically valid and could not be parsed.

Regenerate the method FROM SCRATCH based on the COBOL specification below.

## METHOD TO IMPLEMENT
**Java method name**: {method_name}
**COBOL paragraph**: {paragraph_name}

## COBOL PARAGRAPH SPECIFICATION (authoritative)
```cobol
{paragraph_spec}
```

## PREVIOUS BROKEN OUTPUT (for reference only — do NOT copy verbatim)
```java
{code[:1500]}{'...[truncated]' if len(code) > 1500 else ''}
```

## WHY THE PREVIOUS OUTPUT FAILED
{chr(10).join(issue_descriptions)}

## VALID METHODS ON ctx (use ONLY these)
{chr(10).join(f'- {m}' for m in valid_methods)}

## REQUIREMENTS
1. Emit a COMPLETE method body implementing the COBOL logic above.
2. DO NOT emit a stub, placeholder, or `throw new UnsupportedOperationException(...)`.
3. Balance every `(`, `{{`, `[` with its matching close.
4. Only call methods from the VALID METHODS list for ctx.
5. Use proper Java syntax — semicolons, braces, type declarations.

Return ONLY the Java method code, no explanations or markdown fences.
"""

        # ── SEMANTIC CORRECTION (non-parse failure) ──
        # Original code is at least parseable; incremental fix is appropriate.
        return f"""You generated the following Java code, but it contains errors.

## YOUR GENERATED CODE:
```java
{code}
```

## ERRORS FOUND ({len(issues)} total):
{chr(10).join(issue_descriptions)}
{unresolved_section}
## VALID METHODS (from ProgramContext):
{chr(10).join(f'- {m}' for m in valid_methods)}

## YOUR TASK:
Fix ALL the errors above and return the corrected Java code.

CRITICAL RULES:
1. ONLY use methods that exist in the VALID METHODS list
2. If a method doesn't exist, find the correct one from the list
3. For substring operations on Integer/Long fields, convert to String first:
   - WRONG: ctx.getWorkTransDate().substring(0, 4)
   - RIGHT: String.valueOf(ctx.getWorkTransDate()).substring(0, 4)
4. Match variable types to the actual getter return types
5. GETTERS take NO arguments - if you wrote ctx.getXxx(arg), remove the arg:
   - WRONG: ctx.getPasswd(0) or ctx.getUsername("name")
   - RIGHT: ctx.getPasswd() or ctx.getUsername()
6. SETTERS require exactly ONE argument - never leave empty:
   - WRONG: ctx.setWsTotalSales()
   - RIGHT: ctx.setWsTotalSales(BigDecimal.ZERO)
7. When comparing String fields to numbers, use .equals():
   - WRONG: ctx.getWsReturnCode() != 0
   - RIGHT: !"0".equals(ctx.getWsReturnCode())
8. BigDecimal cannot be directly used as String - use .toPlainString():
   - WRONG: setMessage(ctx.getWsAmount())
   - RIGHT: setMessage(ctx.getWsAmount().toPlainString())

Return ONLY the corrected Java method code, no explanations.
"""

    @staticmethod
    def _extract_paragraph_spec(paragraph: Dict[str, Any]) -> str:
        """Extract a usable COBOL spec from an IR paragraph dict.

        Tries several IR shapes in order:
        1. 'source_text' or 'raw_text' — verbatim COBOL
        2. 'statements' list — structured IR, flattened
        3. 'description' — human summary
        4. Empty fallback
        """
        for key in ('source_text', 'raw_text', 'source', 'cobol_source'):
            text = paragraph.get(key)
            if text and isinstance(text, str) and text.strip():
                return text.strip()

        statements = paragraph.get('statements') or []
        if statements:
            lines = []
            for stmt in statements:
                if isinstance(stmt, str):
                    lines.append(stmt)
                elif isinstance(stmt, dict):
                    text = (
                        stmt.get('text') or stmt.get('source')
                        or stmt.get('description') or ''
                    )
                    stmt_type = stmt.get('type', '')
                    if text:
                        lines.append(text)
                    elif stmt_type:
                        lines.append(f"[{stmt_type}]")
            if lines:
                return "\n".join(lines)

        desc = paragraph.get('description') or paragraph.get('summary') or ''
        if desc:
            return desc

        return "(No paragraph specification available — implement based on method name.)"

    @staticmethod
    def _is_stub_output(code: str, paragraph: Dict[str, Any]) -> bool:
        """Detect whether an LLM output looks like a stub / placeholder.

        Triggers:
        - Very short body for a non-trivial paragraph
        - Contains UnsupportedOperationException / TODO as the only logic
        - Empty method body

        Paragraphs with complexity ≤1 and ≤2 statements are exempted — a
        short method is legitimate there.
        """
        if not code or not code.strip():
            return True

        code_stripped = code.strip()

        # Whitelist: trivial paragraphs legitimately produce short code
        statements = paragraph.get('statements') or []
        complexity = paragraph.get('complexity', 0)
        if complexity <= 1 and len(statements) <= 2:
            return False

        # Hard-stub markers
        lower = code_stripped.lower()
        if 'unsupportedoperationexception' in lower:
            return True

        if re.match(r'^\s*//\s*todo\b', code_stripped, re.IGNORECASE | re.MULTILINE):
            body_without_comments = re.sub(r'//[^\n]*', '', code_stripped)
            body_without_comments = re.sub(r'/\*[\s\S]*?\*/', '', body_without_comments)
            if len(body_without_comments.strip()) < 50:
                return True

        # Length-based heuristic: for non-trivial paragraphs, anything under
        # 120 chars of actual code (excluding comments) is suspicious
        body_without_comments = re.sub(r'//[^\n]*', '', code_stripped)
        body_without_comments = re.sub(r'/\*[\s\S]*?\*/', '', body_without_comments)
        body_without_comments = body_without_comments.strip()
        if len(body_without_comments) < 120:
            has_logic = bool(re.search(
                r'\b(ctx\.|Repository\.|\.save\(|\.find\w+\()',
                body_without_comments,
            ))
            if not has_logic:
                return True

        return False
    
    def _extract_code_from_response(self, response: str) -> str:
        """Extract Java code from LLM response"""
        if not response:
            return ""
        
        # Try to find code between ```java and ```
        match = re.search(r'```java\s*(.*?)\s*```', response, re.DOTALL)
        if match:
            return match.group(1).strip()
        
        # Try to find code between ``` and ```
        match = re.search(r'```\s*(.*?)\s*```', response, re.DOTALL)
        if match:
            return match.group(1).strip()
        
        # Return as-is if no code blocks found
        return response.strip()
    
    def _calculate_confidence(
        self,
        paragraph: Dict[str, Any],
        code: str,
        remaining_issues: List[Dict[str, Any]]
    ) -> float:
        """
        Calculate confidence score for generated code
        
        Score based on:
        - Number of remaining validation issues (major factor)
        - Paragraph complexity
        - Code coverage of paragraph statements
        """
        base_score = 1.0
        
        # Deduct for remaining issues
        issue_penalty = len(remaining_issues) * 0.15
        base_score -= min(issue_penalty, 0.6)
        
        # Deduct for complex paragraphs (SQL, file I/O)
        statements = paragraph.get('statements', [])
        for stmt in statements:
            stmt_type = stmt.get('type', '')
            if stmt_type in ('EXEC_SQL', 'SQL'):
                base_score -= 0.1
            elif stmt_type in ('OPEN', 'READ', 'WRITE', 'CLOSE'):
                base_score -= 0.05
        
        return max(0.0, min(1.0, base_score))

    # --- Task 8.1.a: get_symbol_resolution_metrics ---

    def get_symbol_resolution_metrics(self) -> Dict[str, Any]:
        """Return a read-only snapshot of symbol resolution metrics (R10.1).

        Returns:
            Dict with keys:
              - pre_correction_count: total unresolved symbols before correction
              - post_correction_count: total unresolved symbols after all iterations
              - oscillation_state: the oscillation record dict (or None)
              - per_iteration_history: list of per-iteration issue counts
              - checker_metrics: dict from SymbolResolutionChecker.get_metrics() (or None)
        """
        osc = self._oscillation_state
        history = osc.get("history", []) if osc else []

        pre_count = history[0]["count"] if history else 0
        post_count = history[-1]["count"] if history else 0

        checker_metrics = None
        if self._last_symbol_checker is not None:
            checker_metrics = self._last_symbol_checker.get_metrics()

        return {
            "pre_correction_count": pre_count,
            "post_correction_count": post_count,
            "oscillation_state": dict(osc) if osc else None,
            "per_iteration_history": list(history),
            "checker_metrics": checker_metrics,
        }


class TwoPhaseGeneratorFactory:
    """Factory for creating TwoPhaseGenerator instances"""
    
    @staticmethod
    def create(
        llm_client,
        ir_data: Dict[str, Any],
        manifest: Dict[str, Any],
        program_name: str
    ) -> TwoPhaseGenerator:
        """
        Create a TwoPhaseGenerator with registry and contract
        
        Args:
            llm_client: LLM client
            ir_data: IR.json data
            manifest: Enriched manifest
            program_name: Program name
            
        Returns:
            Configured TwoPhaseGenerator
        """
        from core.ground_truth_registry import build_registry
        from core.type_contract import build_type_contract
        
        registry = build_registry(ir_data, manifest, program_name)
        contract = build_type_contract(ir_data, program_name)
        
        return TwoPhaseGenerator(
            llm_client=llm_client,
            registry=registry,
            type_contract=contract
        )
