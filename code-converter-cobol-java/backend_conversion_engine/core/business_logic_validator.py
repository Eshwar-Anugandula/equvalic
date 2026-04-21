"""
Business Logic Validator
Validates that generated Java code contains all business logic from COBOL IR.

This module validates:
- EVALUATE statements converted to if-else or switch
- COMPUTE statements converted to arithmetic operations
- Nested IF statements preserved
- Business calculations present
"""

import re
import logging
from utils.naming_utils import NamingUtils
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)


class BusinessLogicValidator:
    """Validates business logic preservation in generated Java code"""
    
    def __init__(self):
        self.naming = NamingUtils()
    
    def validate(self, ir_patterns: dict, generated_code: str, method_name: str = "unknown") -> dict:
        """
        Validate that generated code contains all business logic
        
        Args:
            ir_patterns: Business logic patterns detected from IR
            generated_code: Generated Java code
            method_name: Name of the method being validated
        
        Returns:
            {
                'valid': bool,
                'score': float (0-100),
                'missing_patterns': [],
                'warnings': [],
                'errors': [],
                'details': {}
            }
        """
        result = {
            'valid': True,
            'score': 100.0,
            'missing_patterns': [],
            'warnings': [],
            'errors': [],
            'details': {},
            'method_name': method_name
        }
        
        logger.info(f"Validating business logic for method: {method_name}")
        
        # Validate EVALUATE statements (CRITICAL!)
        evaluate_result = self._validate_evaluate_statements(
            ir_patterns.get('evaluate_statements', []),
            generated_code
        )
        result['details']['evaluate'] = evaluate_result
        
        if not evaluate_result['valid']:
            result['valid'] = False
            result['score'] -= evaluate_result['penalty']
            result['missing_patterns'].extend(evaluate_result['missing'])
            result['errors'].extend(evaluate_result['errors'])
        
        result['warnings'].extend(evaluate_result['warnings'])
        
        # Validate COMPUTE statements
        compute_result = self._validate_compute_statements(
            ir_patterns.get('compute_statements', []),
            generated_code
        )
        result['details']['compute'] = compute_result
        
        if not compute_result['valid']:
            result['score'] -= compute_result['penalty']
            result['warnings'].extend(compute_result['warnings'])
        
        # Validate nested IFs
        nested_if_result = self._validate_nested_ifs(
            ir_patterns.get('nested_ifs', []),
            generated_code
        )
        result['details']['nested_if'] = nested_if_result
        
        if not nested_if_result['valid']:
            result['score'] -= nested_if_result['penalty']
            result['warnings'].extend(nested_if_result['warnings'])

        # Validate ADD targets
        add_result = self._validate_add_statements(
            ir_patterns.get('add_statements', []),
            generated_code
        )
        result['details']['add'] = add_result

        if not add_result['valid']:
            result['valid'] = False
            result['score'] -= add_result['penalty']
            result['missing_patterns'].extend(add_result['missing'])
            result['errors'].extend(add_result['errors'])

        # Validate PERFORM targets are invoked
        perform_result = self._validate_perform_calls(
            ir_patterns.get('perform_statements', []),
            generated_code
        )
        result['details']['perform'] = perform_result

        if not perform_result['valid']:
            result['valid'] = False
            result['score'] -= perform_result['penalty']
            result['missing_patterns'].extend(perform_result['missing'])
            result['errors'].extend(perform_result['errors'])
        
        # Check for suspicious patterns
        suspicious_result = self._check_suspicious_patterns(generated_code)
        result['details']['suspicious'] = suspicious_result
        
        if suspicious_result['found']:
            result['score'] -= suspicious_result['penalty']
            result['warnings'].extend(suspicious_result['warnings'])
        
        # Ensure score doesn't go below 0
        result['score'] = max(0.0, result['score'])
        
        # Final validation status
        if result['score'] < 50.0:
            result['valid'] = False
        
        logger.info(f"Validation complete for {method_name}: "
                   f"valid={result['valid']}, score={result['score']:.1f}")
        
        return result

    def _validate_add_statements(self, add_stmts: List[dict], code: str) -> dict:
        """Validate ADD targets are present and unexpected counters are not added."""
        result = {
            'valid': True,
            'penalty': 0.0,
            'missing': [],
            'errors': [],
            'warnings': [],
            'expected': len(add_stmts),
            'found': 0
        }

        if not add_stmts:
            return result

        expected_targets = set()
        for stmt in add_stmts:
            for target in stmt.get('targets', []):
                expected_targets.add(target)

        expected_setters = set()
        for target in expected_targets:
            java_name = self.naming.to_camel_case(target)
            expected_setters.add(f"set{java_name[0].upper()}{java_name[1:]}")

        missing = []
        for setter in expected_setters:
            found = False
            try:
                found = re.search(rf'\\b{re.escape(setter)}\\s*\\(', code) is not None
            except re.error:
                found = f"{setter}(" in code

            if not found:
                missing.append(setter)
            else:
                result['found'] += 1

        if missing:
            result['valid'] = False
            result['penalty'] += 10.0 * len(missing)
            result['errors'].append(
                f"Missing ADD targets in code: {', '.join(missing)}"
            )
            result['missing'].append({
                'type': 'ADD',
                'count': len(missing),
                'severity': 'HIGH'
            })

        # NOTE: Hardcoded counter patterns removed - validation now relies on
        # the IR ADD targets list (expected_setters) which is dynamically built
        # from the actual COBOL program being converted.

        return result

    def _validate_perform_calls(self, perform_stmts: List[dict], code: str) -> dict:
        """Validate PERFORM targets are converted to method calls"""
        result = {
            'valid': True,
            'penalty': 0.0,
            'missing': [],
            'errors': [],
            'warnings': [],
            'expected': len(perform_stmts),
            'found': 0
        }

        if not perform_stmts:
            return result

        missing_targets = []
        for stmt in perform_stmts:
            target = stmt.get('target')
            if not target:
                continue
            method_name = self.naming.to_camel_case(target)
            if not method_name:
                missing_targets.append(target)
                continue

            found = False
            try:
                found = re.search(rf'\\b{re.escape(method_name)}\\s*\\(', code) is not None
            except re.error:
                # Fallback to simple contains check if regex fails
                found = f"{method_name}(" in code

            if not found:
                missing_targets.append(target)
            else:
                result['found'] += 1

        if missing_targets:
            result['valid'] = False
            result['penalty'] = 30.0 + (5.0 * len(missing_targets))
            result['errors'].append(
                f"Missing PERFORM target calls: {', '.join(missing_targets)}"
            )
            result['missing'].append({
                'type': 'PERFORM',
                'count': len(missing_targets),
                'severity': 'CRITICAL'
            })

        return result
    
    def _validate_evaluate_statements(self, evaluate_stmts: List[dict], code: str) -> dict:
        """Validate EVALUATE statement conversion (CRITICAL!)"""
        result = {
            'valid': True,
            'penalty': 0.0,
            'missing': [],
            'errors': [],
            'warnings': [],
            'expected': len(evaluate_stmts),
            'found': 0
        }
        
        if not evaluate_stmts:
            return result
        
        # Count if-else chains and switch statements
        if_else_count = len(re.findall(r'\bif\s*\(', code))
        switch_count = len(re.findall(r'\bswitch\s*\(', code))
        
        result['found'] = if_else_count + switch_count
        
        # Check if we have enough control flow structures
        if if_else_count == 0 and switch_count == 0:
            result['valid'] = False
            result['penalty'] = 50.0
            result['errors'].append(
                f"CRITICAL: {len(evaluate_stmts)} EVALUATE statement(s) not converted to if-else or switch"
            )
            result['missing'].append({
                'type': 'EVALUATE',
                'count': len(evaluate_stmts),
                'severity': 'CRITICAL'
            })
            logger.error(f"CRITICAL: No if-else or switch found for {len(evaluate_stmts)} EVALUATE statements")
        
        elif result['found'] < result['expected']:
            result['warnings'].append(
                f"Expected {result['expected']} EVALUATE conversions, found {result['found']} control structures"
            )
            result['penalty'] = 20.0
            logger.warning(f"Possible missing EVALUATE conversion: expected={result['expected']}, found={result['found']}")
        
        # Validate each EVALUATE statement
        for i, eval_stmt in enumerate(evaluate_stmts, 1):
            branches = eval_stmt.get('branches', 0)
            has_other = eval_stmt.get('has_other', False)
            
            # Check if we have enough else-if branches
            else_if_count = len(re.findall(r'\}\s*else\s+if\s*\(', code))
            
            if branches > 2 and else_if_count < (branches - 2):
                result['warnings'].append(
                    f"EVALUATE #{i} has {branches} branches but only {else_if_count + 1} if-else branches found"
                )
                result['penalty'] += 10.0
            
            # Check for WHEN OTHER (else clause)
            if has_other:
                else_count = len(re.findall(r'\}\s*else\s*\{', code))
                default_count = len(re.findall(r'\bdefault\s*:', code))
                
                if else_count == 0 and default_count == 0:
                    result['warnings'].append(
                        f"EVALUATE #{i} has WHEN OTHER but no else/default clause found"
                    )
                    result['penalty'] += 5.0
        
        return result
    
    def _validate_compute_statements(self, compute_stmts: List[dict], code: str) -> dict:
        """Validate COMPUTE statement conversion"""
        result = {
            'valid': True,
            'penalty': 0.0,
            'warnings': [],
            'expected': len(compute_stmts),
            'found': 0
        }
        
        if not compute_stmts:
            return result
        
        # Look for arithmetic operations
        arithmetic_patterns = [
            r'\.multiply\(',
            r'\.divide\(',
            r'\.add\(',
            r'\.subtract\(',
            r'\+',
            r'-',
            r'\*',
            r'/'
        ]
        
        arithmetic_count = 0
        for pattern in arithmetic_patterns:
            arithmetic_count += len(re.findall(pattern, code))
        
        result['found'] = arithmetic_count
        
        if arithmetic_count == 0 and len(compute_stmts) > 0:
            result['warnings'].append(
                f"{len(compute_stmts)} COMPUTE statement(s) may not be converted (no arithmetic operations found)"
            )
            result['penalty'] = 10.0
            logger.warning(f"No arithmetic operations found for {len(compute_stmts)} COMPUTE statements")
        
        elif arithmetic_count < len(compute_stmts):
            result['warnings'].append(
                f"Expected {len(compute_stmts)} calculations, found {arithmetic_count} arithmetic operations"
            )
            result['penalty'] = 5.0
        
        return result
    
    def _validate_nested_ifs(self, nested_ifs: List[dict], code: str) -> dict:
        """Validate nested IF statement preservation"""
        result = {
            'valid': True,
            'penalty': 0.0,
            'warnings': [],
            'expected': len(nested_ifs),
            'found': 0
        }
        
        if not nested_ifs:
            return result
        
        # Count nested if statements (rough estimate)
        # Look for if statements inside if blocks
        if_count = len(re.findall(r'\bif\s*\(', code))
        
        result['found'] = if_count
        
        if if_count < len(nested_ifs):
            result['warnings'].append(
                f"Expected {len(nested_ifs)} nested IFs, found {if_count} if statements"
            )
            result['penalty'] = 5.0
        
        return result
    
    def _check_suspicious_patterns(self, code: str) -> dict:
        """Check for suspicious patterns that indicate missing logic"""
        result = {
            'found': False,
            'penalty': 0.0,
            'warnings': []
        }
        
        suspicious_patterns = [
            # Reading from context instead of calculating
            (r'=\s*ctx\.get\w+\(\)\s*;', 
             "Variable assigned from context without calculation (possible missing business logic)",
             15.0),
            
            # Empty if blocks
            (r'if\s*\([^)]+\)\s*\{\s*\}',
             "Empty if block found",
             10.0),
            
            # TODO comments
            (r'//\s*TODO',
             "TODO comment found (incomplete implementation)",
             5.0),
            
            # Hardcoded zero/null
            (r'=\s*(null|0|BigDecimal\.ZERO)\s*;',
             "Hardcoded zero/null value (possible missing calculation)",
             5.0)
        ]
        
        for pattern, message, penalty in suspicious_patterns:
            matches = re.findall(pattern, code)
            if matches:
                result['found'] = True
                result['penalty'] += penalty
                result['warnings'].append(f"{message} ({len(matches)} occurrence(s))")
                logger.debug(f"Suspicious pattern found: {message}")
        
        return result
    
    def generate_report(self, validation: dict) -> str:
        """Generate validation report"""
        report = []
        report.append("=" * 70)
        report.append("BUSINESS LOGIC VALIDATION REPORT")
        report.append("=" * 70)
        report.append("")
        
        # Summary
        method_name = validation.get('method_name', 'unknown')
        report.append(f"Method: {method_name}")
        report.append(f"Status: {'✅ PASSED' if validation['valid'] else '❌ FAILED'}")
        report.append(f"Score: {validation['score']:.1f}/100")
        report.append("")
        
        # Missing patterns (CRITICAL!)
        if validation['missing_patterns']:
            report.append("❌ MISSING PATTERNS (CRITICAL):")
            report.append("-" * 70)
            for pattern in validation['missing_patterns']:
                report.append(f"  • {pattern['type']}: {pattern['count']} occurrence(s) "
                            f"(Severity: {pattern['severity']})")
            report.append("")
        
        # Errors
        if validation['errors']:
            report.append("❌ ERRORS:")
            report.append("-" * 70)
            for error in validation['errors']:
                report.append(f"  • {error}")
            report.append("")
        
        # Warnings
        if validation['warnings']:
            report.append("⚠️  WARNINGS:")
            report.append("-" * 70)
            for warning in validation['warnings']:
                report.append(f"  • {warning}")
            report.append("")
        
        # Details
        details = validation.get('details', {})
        
        if 'evaluate' in details:
            eval_details = details['evaluate']
            report.append("EVALUATE Validation:")
            report.append(f"  Expected: {eval_details['expected']}")
            report.append(f"  Found: {eval_details['found']}")
            report.append(f"  Status: {'✅' if eval_details['valid'] else '❌'}")
            report.append("")
        
        if 'compute' in details:
            comp_details = details['compute']
            report.append("COMPUTE Validation:")
            report.append(f"  Expected: {comp_details['expected']}")
            report.append(f"  Found: {comp_details['found']} arithmetic operations")
            report.append(f"  Status: {'✅' if comp_details['valid'] else '⚠️'}")
            report.append("")
        
        report.append("=" * 70)
        
        return '\n'.join(report)
    
    def should_retry(self, validation: dict) -> bool:
        """
        Determine if generation should be retried based on validation
        
        Returns:
            True if validation failed critically and retry is recommended
        """
        # Retry if validation failed
        if not validation['valid']:
            return True
        
        # Retry if score is too low
        if validation['score'] < 70.0:
            return True
        
        # Retry if critical patterns are missing
        if validation['missing_patterns']:
            for pattern in validation['missing_patterns']:
                if pattern.get('severity') == 'CRITICAL':
                    return True
        
        return False
