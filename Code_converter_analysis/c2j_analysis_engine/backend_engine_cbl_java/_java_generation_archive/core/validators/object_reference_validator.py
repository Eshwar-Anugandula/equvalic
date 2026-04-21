"""
Object Reference Validator - Validation Safeguard 6
Prevents calling methods on wrong objects (e.g., calling response methods on request objects)

This safeguard detects and fixes:
- Calling methods that don't exist on the object's type
- Suggesting the correct object to call the method on
- Creating missing objects when needed

Production Errors Prevented:
- Calling setResult() on SampleRequest instead of SampleResponse
- Calling setCode() on SampleRequest instead of SampleResponse
- Type confusion between request and response objects
"""

import re
import logging
from typing import List, Dict, Set, Optional, Tuple
from dataclasses import dataclass
from .project_structure_analyzer import ProjectStructureAnalyzer, ProjectContext
from utils.system_logging import SystemLogger

logger = SystemLogger("core.validators.object_reference_validator")


@dataclass
class ObjectReferenceIssue:
    """Represents an object reference issue"""
    line_number: int
    object_name: str
    object_type: str
    method_name: str
    correct_object_name: Optional[str]
    correct_object_type: Optional[str]
    needs_object_creation: bool = False


@dataclass
class ObjectReferenceResult:
    """Result of object reference validation"""
    has_issues: bool
    issues: List[ObjectReferenceIssue]
    fixes_applied: List[str]
    original_code: str
    fixed_code: str
    
    @property
    def errors_found(self) -> List[str]:
        """Errors found"""
        return [f"Line {issue.line_number}: {issue.object_name}.{issue.method_name}() called on wrong object type {issue.object_type}" 
                for issue in self.issues]


class ObjectReferenceValidator:
    """
    Validation Safeguard 6: Object Reference Validator
    
    Detects and fixes cases where methods are called on the wrong object type.
    Common pattern: Calling response methods on request objects.
    """
    
    def __init__(self, analyzer: ProjectStructureAnalyzer):
        """
        Initialize with ProjectStructureAnalyzer
        
        Args:
            analyzer: ProjectStructureAnalyzer with project context
        """
        self.analyzer = analyzer
        self.context = analyzer.get_context()
        
        # Common request/response patterns
        self.request_response_pairs = {
            'Request': 'Response',
            'Input': 'Output',
            'Req': 'Resp',
            'In': 'Out'
        }
    
    def validate_and_fix(self, code: str, auto_fix: bool = True) -> ObjectReferenceResult:
        """
        Validate and optionally fix object reference issues
        
        Args:
            code: Java source code
            auto_fix: Whether to automatically fix issues
            
        Returns:
            ObjectReferenceResult with issues and fixed code
        """
        logger.info("🔍 Validating object references...")
        
        issues = []
        fixes_applied = []
        fixed_code = code
        
        # Build type context
        type_context = self._build_type_context(code)
        
        # Extract method calls
        method_calls = self._extract_method_calls(code, type_context)
        
        # Validate each method call
        for call in method_calls:
            issue = self._validate_method_call(call, type_context)
            if issue:
                issues.append(issue)
        
        logger.info(f"   Found {len(issues)} object reference issues")
        
        # Auto-fix if requested
        if auto_fix and issues:
            logger.info("   🔧 Fixing object references...")
            fixed_code, fixes = self._fix_object_references(code, issues, type_context)
            fixes_applied = fixes
            logger.info(f"   ✅ Fixed {len(fixes)} object references")
        
        has_issues = len(issues) > 0
        
        return ObjectReferenceResult(
            has_issues=has_issues,
            issues=issues,
            fixes_applied=fixes_applied,
            original_code=code,
            fixed_code=fixed_code
        )
    
    def _build_type_context(self, code: str) -> Dict[str, str]:
        """Build mapping of variable names to their types"""
        type_context = {}
        
        # Extract from variable declarations
        var_pattern = re.compile(r'^\s*([\w<>,\[\]]+)\s+(\w+)\s*[=;]', re.MULTILINE)
        for match in var_pattern.finditer(code):
            var_type = match.group(1).strip()
            var_name = match.group(2).strip()
            if var_name not in ['if', 'for', 'while', 'return', 'throw', 'new']:
                type_context[var_name] = var_type
        
        # Extract from method parameters
        param_pattern = re.compile(r'\(([\w<>,\[\]]+)\s+(\w+)(?:,|\))', re.MULTILINE)
        for match in param_pattern.finditer(code):
            param_type = match.group(1).strip()
            param_name = match.group(2).strip()
            type_context[param_name] = param_type
        
        # Extract from new assignments
        new_pattern = re.compile(r'(\w+)\s*=\s*new\s+([\w<>,\[\]]+)\s*\(', re.MULTILINE)
        for match in new_pattern.finditer(code):
            var_name = match.group(1).strip()
            var_type = match.group(2).strip()
            if var_name not in type_context:
                type_context[var_name] = var_type
        
        return type_context
    
    def _extract_method_calls(self, code: str, type_context: Dict[str, str]) -> List[Dict]:
        """Extract all method calls with context"""
        method_calls = []
        lines = code.split('\n')
        
        method_call_pattern = re.compile(r'(\w+)\.(\w+)\s*\(')
        
        for line_num, line in enumerate(lines, 1):
            for match in method_call_pattern.finditer(line):
                object_name = match.group(1)
                method_name = match.group(2)
                object_type = type_context.get(object_name)
                
                method_calls.append({
                    'line_number': line_num,
                    'object_name': object_name,
                    'object_type': object_type,
                    'method_name': method_name,
                    'line': line
                })
        
        return method_calls
    
    def _validate_method_call(self, call: Dict, type_context: Dict[str, str]) -> Optional[ObjectReferenceIssue]:
        """Validate a method call and detect if it's on the wrong object"""
        object_name = call['object_name']
        object_type = call['object_type']
        method_name = call['method_name']
        line_number = call['line_number']
        
        if not object_type:
            return None
        
        # Get class info
        class_info = self.context.get_class(object_type)
        if not class_info:
            return None
        
        # Check if method exists on this class
        if class_info.has_method(method_name):
            return None  # Method exists, no issue
        
        # Method doesn't exist - try to find which object should have it
        correct_object = self._find_correct_object(method_name, object_type, type_context)
        
        if correct_object:
            return ObjectReferenceIssue(
                line_number=line_number,
                object_name=object_name,
                object_type=object_type,
                method_name=method_name,
                correct_object_name=correct_object['name'],
                correct_object_type=correct_object['type'],
                needs_object_creation=correct_object.get('needs_creation', False)
            )
        
        return None
    
    def _find_correct_object(self, method_name: str, wrong_type: str, type_context: Dict[str, str]) -> Optional[Dict]:
        """Find which object should have this method"""
        
        # Check all variables in context
        for var_name, var_type in type_context.items():
            class_info = self.context.get_class(var_type)
            if class_info and class_info.has_method(method_name):
                return {
                    'name': var_name,
                    'type': var_type,
                    'needs_creation': False
                }
        
        # Check if there's a corresponding response type
        response_type = self._get_response_type(wrong_type)
        if response_type:
            response_class = self.context.get_class(response_type)
            if response_class and response_class.has_method(method_name):
                # Check if response object exists in context
                response_var = self._find_response_variable(type_context, response_type)
                if response_var:
                    return {
                        'name': response_var,
                        'type': response_type,
                        'needs_creation': False
                    }
                else:
                    # Need to create response object
                    return {
                        'name': 'response',
                        'type': response_type,
                        'needs_creation': True
                    }
        
        return None
    
    def _get_response_type(self, request_type: str) -> Optional[str]:
        """Get corresponding response type for a request type"""
        for req_suffix, resp_suffix in self.request_response_pairs.items():
            if request_type.endswith(req_suffix):
                return request_type[:-len(req_suffix)] + resp_suffix
        
        # Try common patterns
        if 'Request' in request_type:
            return request_type.replace('Request', 'Response')
        if 'Input' in request_type:
            return request_type.replace('Input', 'Output')
        
        return None
    
    def _find_response_variable(self, type_context: Dict[str, str], response_type: str) -> Optional[str]:
        """Find if a response variable already exists"""
        for var_name, var_type in type_context.items():
            if var_type == response_type:
                return var_name
        return None
    
    def _fix_object_references(self, code: str, issues: List[ObjectReferenceIssue], type_context: Dict[str, str]) -> Tuple[str, List[str]]:
        """Fix object reference issues"""
        fixed_code = code
        fixes_applied = []
        lines = fixed_code.split('\n')
        
        # Group issues by whether they need object creation
        needs_creation = [issue for issue in issues if issue.needs_object_creation]
        simple_fixes = [issue for issue in issues if not issue.needs_object_creation]
        
        # First, add object creation if needed
        if needs_creation:
            # Find where to insert object creation (after parameter validation)
            insert_line = self._find_insertion_point(lines)
            if insert_line >= 0:
                response_type = needs_creation[0].correct_object_type
                response_var = needs_creation[0].correct_object_name
                
                creation_line = f"        {response_type} {response_var} = new {response_type}();"
                lines.insert(insert_line, creation_line)
                lines.insert(insert_line + 1, "")
                
                fixes_applied.append(f"Created {response_type} object: {response_var}")
                logger.info(f"      ✅ Created {response_type} object")
                
                # Update type context
                type_context[response_var] = response_type
        
        # Now fix all method calls
        fixed_code = '\n'.join(lines)
        for issue in issues:
            old_call = f"{issue.object_name}.{issue.method_name}("
            new_call = f"{issue.correct_object_name}.{issue.method_name}("
            
            fixed_code = fixed_code.replace(old_call, new_call)
            
            fix_msg = f"Fixed: {old_call} → {new_call}"
            fixes_applied.append(fix_msg)
            logger.info(f"      ✅ {fix_msg}")
        
        # Add return statement for response if needed
        if needs_creation:
            response_var = needs_creation[0].correct_object_name
            if f"return {response_var}" not in fixed_code:
                # Replace return statement
                fixed_code = re.sub(
                    r'return\s+\w+\s*;',
                    f'return {response_var};',
                    fixed_code
                )
                fixes_applied.append(f"Updated return statement to return {response_var}")
        
        return fixed_code, fixes_applied
    
    def _find_insertion_point(self, lines: List[str]) -> int:
        """Find where to insert object creation (after null checks)"""
        for i, line in enumerate(lines):
            # Look for end of null checks or start of business logic
            if 'throw new RuntimeException' in line:
                # Insert after the closing brace of the if statement
                for j in range(i + 1, len(lines)):
                    if lines[j].strip() == '}':
                        return j + 1
            elif re.search(r'^\s*(Integer|BigDecimal|String)\s+\w+\s*=', line):
                # Insert before variable declarations
                return i
        
        # Default: insert after method opening brace
        for i, line in enumerate(lines):
            if line.strip() == '{':
                return i + 1
        
        return -1


# Example usage
if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    
    logging.basicConfig(level=logging.INFO)
    
    from core.validators.project_structure_analyzer import ProjectStructureAnalyzer
    
    # Create analyzer and register classes
    analyzer = ProjectStructureAnalyzer()
    
    # Register SampleRequest
    analyzer.analyze_generated_code("""
package com.company.shared.model;

public class SampleRequest {
    private Integer value1;
    private Integer value2;
    
    public Integer getValue1() { return value1; }
    public void setValue1(Integer value1) { this.value1 = value1; }
    public Integer getValue2() { return value2; }
    public void setValue2(Integer value2) { this.value2 = value2; }
}
""", "com.company.shared.model", "SampleRequest")
    
    # Register SampleResponse
    analyzer.analyze_generated_code("""
package com.company.shared.model;

import java.math.BigDecimal;

public class SampleResponse {
    private BigDecimal result;
    private String statusCode;
    private String statusMsg;
    
    public BigDecimal getResult() { return result; }
    public void setResult(BigDecimal result) { this.result = result; }
    public String getStatusCode() { return statusCode; }
    public void setStatusCode(String statusCode) { this.statusCode = statusCode; }
    public String getStatusMsg() { return statusMsg; }
    public void setStatusMsg(String statusMsg) { this.statusMsg = statusMsg; }
}
""", "com.company.shared.model", "SampleResponse")
    
    # Create validator
    validator = ObjectReferenceValidator(analyzer)
    
    # Test code with wrong object references
    test_code = """
package com.company.service;

import com.company.shared.model.SampleRequest;
import java.math.BigDecimal;
from utils.system_logging import SystemLogger

public class SumService {
    
    public SampleRequest main(SampleRequest context) {
        if (context == null) {
            throw new RuntimeException("Context must not be null");
        }
        
        Integer num1 = context.getNum1();
        Integer num2 = context.getNum2();
        
        BigDecimal result = num1.add(num2);
        context.setResult(result);  // ❌ Wrong! SampleRequest doesn't have setResult()
        context.setStatusCode("00");  // ❌ Wrong! SampleRequest doesn't have setStatusCode()
        
        return context;
    }
}
"""
    
    print("\n" + "=" * 80)
    print("Testing Object Reference Validator")
    print("=" * 80)
    
    result = validator.validate_and_fix(test_code, auto_fix=True)
    
    print(f"\nValidation Result:")
    print(f"  Has Issues: {result.has_issues}")
    print(f"  Issues Found: {len(result.issues)}")
    print(f"  Fixes Applied: {len(result.fixes_applied)}")
    
    if result.fixes_applied:
        print(f"\nFixes Applied:")
        for fix in result.fixes_applied:
            print(f"  - {fix}")
    
    print(f"\nFixed Code:")
    print(result.fixed_code)
