"""
Class Definition Checker - Validation Safeguard 5
Week 3 Day 16-18: Prevents false API assumptions (11% of production errors)

This safeguard validates API assumptions against actual class definitions:
- Detects defensive code based on false assumptions
- Validates that assumed missing APIs actually exist
- Rewrites code to use actual APIs instead of throwing errors
- Checks class definitions for getters/setters
- Validates method availability

Production Error Prevented:
9. False API assumption: "No available context accessor methods" when getters/setters exist
"""

import re
import logging
from typing import List, Dict, Set, Optional, Tuple
from dataclasses import dataclass
from .project_structure_analyzer import ProjectStructureAnalyzer, ProjectContext, ClassInfo
from utils.system_logging import SystemLogger

logger = SystemLogger("core.validators.class_definition_checker")


@dataclass
class FalseAssumption:
    """Represents a false assumption in code"""
    line_number: int
    assumption_text: str
    class_name: str
    actual_methods: List[str]
    can_rewrite: bool = True
    suggested_code: Optional[str] = None


@dataclass
class ClassDefinitionResult:
    """Result of class definition checking"""
    has_false_assumptions: bool
    assumptions: List[FalseAssumption]
    fixes_applied: List[str]
    original_code: str
    fixed_code: str
    
    # Standardized interface properties
    @property
    def errors_found(self) -> List[str]:
        """Errors found (false assumptions)"""
        return [f"Line {a.line_number}: False assumption about {a.class_name}" 
                for a in self.assumptions]


class ClassDefinitionChecker:
    """
    Validation Safeguard 5: Class Definition Checker
    
    Prevents false API assumptions by:
    1. Detecting defensive error messages about missing APIs
    2. Checking actual class definitions
    3. Validating that APIs actually exist
    4. Rewriting code to use actual APIs
    5. Removing unnecessary error handling
    """
    
    def __init__(self, analyzer: ProjectStructureAnalyzer):
        """
        Initialize with ProjectStructureAnalyzer
        
        Args:
            analyzer: ProjectStructureAnalyzer with project context
        """
        self.analyzer = analyzer
        self.context = analyzer.get_context()
        
        # Patterns for false assumptions
        self.false_assumption_patterns = [
            # "No available context accessor methods"
            re.compile(
                r'throw\s+new\s+\w+Exception\s*\(\s*"No available context accessor methods',
                re.IGNORECASE
            ),
            # "No getters/setters available"
            re.compile(
                r'throw\s+new\s+\w+Exception\s*\(\s*"No (?:getters?|setters?)',
                re.IGNORECASE
            ),
            # "Class has no accessor methods"
            re.compile(
                r'throw\s+new\s+\w+Exception\s*\(\s*".*?has no accessor methods',
                re.IGNORECASE
            ),
            # "Cannot access fields"
            re.compile(
                r'throw\s+new\s+\w+Exception\s*\(\s*"Cannot access fields',
                re.IGNORECASE
            ),
        ]
        
        # Pattern to extract class name from context
        self.context_param_pattern = re.compile(
            r'\(([A-Z]\w+)\s+context\)',
            re.MULTILINE
        )
        
        # Pattern to find method signature
        self.method_signature_pattern = re.compile(
            r'(?:public|private|protected)\s+(?:static\s+)?[\w<>,\[\]]+\s+(\w+)\s*\([^)]*\)\s*\{',
            re.MULTILINE
        )
    
    def validate_and_fix(self, code: str, auto_fix: bool = True) -> ClassDefinitionResult:
        """
        Validate and optionally fix false API assumptions
        
        Args:
            code: Java source code
            auto_fix: Whether to automatically rewrite code
            
        Returns:
            ClassDefinitionResult with assumptions and fixed code
        """
        logger.info("🔍 Checking for false API assumptions...")
        
        assumptions = []
        fixes_applied = []
        fixed_code = code
        
        # Detect false assumptions
        for pattern in self.false_assumption_patterns:
            for match in pattern.finditer(code):
                # Found potential false assumption
                line_num = code[:match.start()].count('\n') + 1
                assumption_text = match.group(0)
                
                # Extract class name from context
                class_name = self._extract_context_class(code, match.start())
                
                if class_name:
                    # Check if class actually has methods
                    class_info = self.context.get_class(class_name)
                    
                    if class_info and class_info.methods:
                        # Class has methods - this is a false assumption!
                        actual_methods = list(class_info.methods.keys())
                        
                        assumptions.append(FalseAssumption(
                            line_number=line_num,
                            assumption_text=assumption_text,
                            class_name=class_name,
                            actual_methods=actual_methods,
                            can_rewrite=True
                        ))
                        
                        logger.debug(f"      ❌ Line {line_num}: False assumption about {class_name}")
                        logger.debug(f"         Actual methods: {', '.join(actual_methods[:5])}")
        
        logger.info(f"   Found {len(assumptions)} false assumptions")
        
        # Auto-fix if requested
        if auto_fix and assumptions:
            logger.info("   🔧 Rewriting code with actual APIs...")
            fixed_code, fixes = self._rewrite_with_actual_apis(code, assumptions)
            fixes_applied = fixes
            logger.info(f"   ✅ Rewrote {len(fixes)} methods")
        
        has_false_assumptions = len(assumptions) > 0
        
        return ClassDefinitionResult(
            has_false_assumptions=has_false_assumptions,
            assumptions=assumptions,
            fixes_applied=fixes_applied,
            original_code=code,
            fixed_code=fixed_code
        )
    
    def _extract_context_class(self, code: str, position: int) -> Optional[str]:
        """
        Extract class name from method parameter
        
        Args:
            code: Java source code
            position: Position of false assumption in code
            
        Returns:
            Class name if found
        """
        # Search backwards from position to find method signature
        code_before = code[:position]
        
        # Find last method signature before this position
        matches = list(self.method_signature_pattern.finditer(code_before))
        if not matches:
            return None
        
        last_method_match = matches[-1]
        method_start = last_method_match.start()
        
        # Look for parameter with name "context" or similar
        # Search in method signature area
        method_signature = code[method_start:position]
        
        # Try to find (ClassName context) or (ClassName request) etc.
        param_match = self.context_param_pattern.search(method_signature)
        if param_match:
            return param_match.group(1)
        
        # Try alternative patterns
        alt_patterns = [
            re.compile(r'\(([A-Z]\w+)\s+request\)'),
            re.compile(r'\(([A-Z]\w+)\s+input\)'),
            re.compile(r'\(([A-Z]\w+)\s+data\)'),
        ]
        
        for pattern in alt_patterns:
            match = pattern.search(method_signature)
            if match:
                return match.group(1)
        
        return None
    
    def _rewrite_with_actual_apis(self, code: str, assumptions: List[FalseAssumption]) -> Tuple[str, List[str]]:
        """
        Rewrite code to use actual APIs instead of throwing errors
        
        Args:
            code: Original code
            assumptions: List of false assumptions
            
        Returns:
            Tuple of (fixed_code, list_of_fixes_applied)
        """
        fixed_code = code
        fixes_applied = []
        
        for assumption in assumptions:
            if not assumption.can_rewrite:
                continue
            
            # Get class info
            class_info = self.context.get_class(assumption.class_name)
            if not class_info:
                continue
            
            # Find the method containing this assumption
            method_code = self._extract_method_containing_line(code, assumption.line_number)
            if not method_code:
                continue
            
            # Generate new method body using actual APIs
            new_method_body = self._generate_method_body_with_apis(
                class_info,
                method_code
            )
            
            if new_method_body:
                # Replace old method with new one
                fixed_code = fixed_code.replace(method_code, new_method_body)
                
                fix_msg = (f"Rewrote method to use actual APIs of {assumption.class_name} "
                         f"(has {len(assumption.actual_methods)} methods)")
                fixes_applied.append(fix_msg)
                logger.info(f"      ✅ {fix_msg}")
        
        return fixed_code, fixes_applied
    
    def _extract_method_containing_line(self, code: str, line_number: int) -> Optional[str]:
        """Extract the complete method containing the specified line"""
        lines = code.split('\n')
        
        if line_number < 1 or line_number > len(lines):
            return None
        
        # Find method start (search backwards)
        method_start_line = -1
        for i in range(line_number - 1, -1, -1):
            if self.method_signature_pattern.search(lines[i]):
                method_start_line = i
                break
        
        if method_start_line == -1:
            return None
        
        # Find method end (search forwards for matching closing brace)
        brace_count = 0
        method_end_line = -1
        started = False
        
        for i in range(method_start_line, len(lines)):
            line = lines[i]
            
            # Count braces
            for char in line:
                if char == '{':
                    brace_count += 1
                    started = True
                elif char == '}':
                    brace_count -= 1
                    
                    if started and brace_count == 0:
                        method_end_line = i
                        break
            
            if method_end_line != -1:
                break
        
        if method_end_line == -1:
            return None
        
        # Extract method
        method_lines = lines[method_start_line:method_end_line + 1]
        return '\n'.join(method_lines)
    
    def _generate_method_body_with_apis(self, class_info: ClassInfo, old_method: str) -> Optional[str]:
        """
        Generate new method body using actual APIs
        
        Args:
            class_info: Class information with actual methods
            old_method: Old method code with false assumption
            
        Returns:
            New method code using actual APIs
        """
        # Extract method signature
        sig_match = self.method_signature_pattern.search(old_method)
        if not sig_match:
            return None
        
        method_name = sig_match.group(1)
        signature_line = old_method.split('\n')[0]
        
        # Extract parameter name (usually "context", "request", etc.)
        param_match = self.context_param_pattern.search(old_method)
        if not param_match:
            # Try alternative patterns
            alt_match = re.search(r'\([\w<>,\[\]]+\s+(\w+)\)', old_method)
            param_name = alt_match.group(1) if alt_match else "context"
        else:
            param_name = "context"
        
        # Get indentation
        indent = "    "
        if signature_line.startswith('    '):
            indent = "        "
        
        # Generate method body using actual getters
        body_lines = [signature_line + " {"]
        
        # Add comment
        body_lines.append(f"{indent}// Using actual accessor methods from {class_info.name}")
        body_lines.append("")
        
        # Add calls to actual methods (getters)
        getter_methods = [m for m in class_info.methods.keys() if m.startswith('get')]
        
        if getter_methods:
            for getter in getter_methods[:3]:  # Use first 3 getters as example
                method_info = class_info.methods[getter]
                return_type = method_info.return_type
                
                # Generate variable name from getter
                var_name = getter[3:]  # Remove 'get' prefix
                var_name = var_name[0].lower() + var_name[1:]  # Lowercase first char
                
                body_lines.append(f"{indent}{return_type} {var_name} = {param_name}.{getter}();")
            
            body_lines.append("")
            body_lines.append(f"{indent}// Process the data...")
            body_lines.append(f"{indent}// TODO: Implement actual business logic")
            body_lines.append("")
        
        # Add return statement if method returns something
        if 'void' not in signature_line.lower():
            body_lines.append(f"{indent}return {param_name};")
        
        body_lines.append("    }")
        
        return '\n'.join(body_lines)
    
    def has_false_assumptions(self, code: str) -> bool:
        """Quick check if code has false assumptions"""
        result = self.validate_and_fix(code, auto_fix=False)
        return result.has_false_assumptions
    
    def get_class_methods(self, class_name: str) -> List[str]:
        """Get list of methods for a class"""
        class_info = self.context.get_class(class_name)
        if class_info:
            return list(class_info.methods.keys())
        return []
    
    def has_getters_setters(self, class_name: str) -> bool:
        """Check if class has getter/setter methods"""
        methods = self.get_class_methods(class_name)
        has_getters = any(m.startswith('get') for m in methods)
        has_setters = any(m.startswith('set') for m in methods)
        return has_getters or has_setters


# Example usage
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    from project_structure_analyzer import ProjectStructureAnalyzer
    
    # Create analyzer and register classes
    analyzer = ProjectStructureAnalyzer()
    
    # Register sample class with actual methods
    analyzer.analyze_generated_code("""
package com.company.shared.model;

import java.math.BigDecimal;

public class SampleRequest {
    private BigDecimal value1;
    private BigDecimal value2;
    private String operation;
    
    public BigDecimal getValue1() {
        return value1;
    }
    
    public void setValue1(BigDecimal value1) {
        this.value1 = value1;
    }
    
    public BigDecimal getValue2() {
        return value2;
    }
    
    public void setValue2(BigDecimal value2) {
        this.value2 = value2;
    }
    
    public String getOperation() {
        return operation;
    }
    
    public void setOperation(String operation) {
        this.operation = operation;
    }
}
""", "com.company.shared.model", "SampleRequest")
    
    # Create checker
    checker = ClassDefinitionChecker(analyzer)
    
    # Test with false assumption (production error scenario)
    code_with_false_assumption = """
package com.company.maindriver.service;

import com.company.shared.model.SampleRequest;
from utils.system_logging import SystemLogger

public class MainDriverService {
    
    public SampleRequest processRequest(SampleRequest context) {
        // ❌ False assumption - SampleRequest HAS getters/setters!
        throw new RuntimeException("No available context accessor methods for class: " + 
                                 context.getClass().getName());
        return context;
    }
}
"""
    
    print("\n" + "=" * 80)
    print("Testing Class Definition Checker")
    print("=" * 80)
    
    # Validate and fix
    result = checker.validate_and_fix(code_with_false_assumption, auto_fix=True)
    
    print(f"\nValidation Result:")
    print(f"  Has False Assumptions: {result.has_false_assumptions}")
    print(f"  Assumptions Found: {len(result.assumptions)}")
    print(f"  Fixes Applied: {len(result.fixes_applied)}")
    
    if result.assumptions:
        print(f"\nFalse Assumptions:")
        for assumption in result.assumptions:
            print(f"  - Line {assumption.line_number}: {assumption.class_name}")
            print(f"    Actual methods: {', '.join(assumption.actual_methods[:5])}")
    
    if result.fixes_applied:
        print(f"\nFixes Applied:")
        for fix in result.fixes_applied:
            print(f"  - {fix}")
    
    print(f"\nFixed Code:")
    print(result.fixed_code)
