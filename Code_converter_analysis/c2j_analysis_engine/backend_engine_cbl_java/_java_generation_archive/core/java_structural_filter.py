"""
Java Structural Filter & Semantic Validator

Deterministic validator that enforces:
1. Structural Rules (Naming, Packaging, Forbidden APIs)
2. Semantic Rules (Variable updates, Paragraph traceability)
"""

from __future__ import annotations

import re
import json
from typing import Dict, Any, List, Optional, Set
from pathlib import Path
from dataclasses import dataclass, field, asdict
from enum import Enum
from datetime import datetime

# ... [Keep imports and Enum definitions from original file] ...
class FilterSeverity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"

@dataclass
class StructuralIssue:
    issue_type: str
    severity: FilterSeverity
    message: str
    file_path: str
    line_number: Optional[int] = None
    code_snippet: Optional[str] = None
    rule_name: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)

@dataclass
class StructuralFilterReport:
    conversion_id: str
    timestamp: str
    passed: bool
    total_issues: int
    error_count: int
    warning_count: int
    info_count: int
    issues: List[StructuralIssue] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

class JavaStructuralFilter:
    """
    Deterministic structural filter for Java code.
    (Existing Logic Preserved)
    """
    # ... [Keep existing CONSTANTS: PACKAGE_PATTERN, FORBIDDEN_PATTERNS etc.] ...
    PACKAGE_PATTERN = re.compile(r'^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$')
    
    # [Rest of the original JavaStructuralFilter class methods kept as-is]
    # I am omitting the unchanged methods (_check_package_naming, etc.) for brevity.
    # Assume the full original class logic is here.

    def __init__(self, blueprint: Optional[Dict[str, Any]] = None):
        self.blueprint = blueprint
        self.issues: List[StructuralIssue] = []
        self.java_files: Dict[str, str] = {}

    def filter(self, java_files: Dict[str, str], conversion_id: str) -> StructuralFilterReport:
        # (Standard logic)
        self.issues = []
        self.java_files = java_files
        self._check_package_naming() # ... and other existing checks ...
        
        # ... [New Logic Integration Point would go here if we merged classes]
        # But better to keep them separate for modularity.
        
        # (Return logic matches original)
        return self._build_report(conversion_id)

    def _build_report(self, conversion_id):
        # Helper to construct report (same as original logic)
        error_count = sum(1 for i in self.issues if i.severity == FilterSeverity.ERROR)
        passed = error_count == 0
        return StructuralFilterReport(
            conversion_id=conversion_id,
            timestamp=datetime.now().isoformat(),
            passed=passed,
            total_issues=len(self.issues),
            error_count=error_count,
            warning_count=0, # placeholders
            info_count=0,
            issues=self.issues
        )

# ============================================================================
# NEW COMPONENT: Semantic Validator
# ============================================================================

class JavaSemanticsValidator:
    """
    Validates that the generated Java code FUNCTIONALLY matches the COBOL IR.
    Checks for:
    1. Variable Assignments (Did we update the variables we were supposed to?)
    2. Traceability (Is the code mapped to a paragraph?)
    3. Logic Completeness (Are there empty TODOs?)
    """

    def __init__(self, ir_program: Dict[str, Any]):
        self.ir_program = ir_program
        self.issues: List[StructuralIssue] = []

    def validate(self, java_files: Dict[str, str]) -> List[StructuralIssue]:
        self.issues = []
        for file_path, code in java_files.items():
            if file_path.endswith(".java"):
                self._check_traceability(file_path, code)
                self._check_variable_updates(file_path, code)
                self._check_empty_todos(file_path, code)
        return self.issues

    def _check_traceability(self, file_path: str, code: str):
        """Every Service method must have a 'Logic mapped from' comment."""
        if "Service" in file_path or "Controller" in file_path:
            # Find methods
            method_matches = re.finditer(r'public\s+[\w<>]+\s+(\w+)\s*\(', code)
            for match in method_matches:
                method_name = match.group(1)
                if method_name in ["main", "toString", "hashCode", "equals"]: continue
                
                # Check preceding lines for mapping comment
                start_index = match.start()
                preceding_code = code[max(0, start_index-200):start_index]
                
                if "Logic mapped from:" not in preceding_code:
                    self.issues.append(StructuralIssue(
                        issue_type="MISSING_TRACEABILITY",
                        severity=FilterSeverity.WARNING,
                        message=f"Method '{method_name}' lacks 'Logic mapped from' documentation.",
                        file_path=file_path,
                        line_number=self._get_line_number(code, start_index)
                    ))

    def _check_variable_updates(self, file_path: str, code: str):
        """
        If a method claims to map a paragraph, did it update the variables modified in that paragraph?
        """
        # 1. Identify which paragraph this file/method maps to
        # (Simplified logic: grep for the mapping comment)
        mapping_match = re.search(r'Logic mapped from:\s*([A-Za-z0-9_-]+)', code)
        if not mapping_match: return

        paragraph_name = mapping_match.group(1)
        
        # 2. Find IR requirements
        required_vars = self._get_modified_vars_from_ir(paragraph_name)
        
        # 3. Scan code for assignments
        for var in required_vars:
            camel_var = self._to_camel_case(var)
            # Regex for assignment: var = ... OR var.set...
            assignment_pattern = re.compile(rf'{re.escape(camel_var)}\s*=|{re.escape(camel_var)}\.set')
            
            if not assignment_pattern.search(code):
                self.issues.append(StructuralIssue(
                    issue_type="MISSING_LOGIC_UPDATE",
                    severity=FilterSeverity.ERROR,
                    message=f"Paragraph updates '{var}' but Java code does not assign to '{camel_var}'.",
                    file_path=file_path,
                    details={"missing_variable": var}
                ))

    def _check_empty_todos(self, file_path: str, code: str):
        """Flag methods that still have TODOs or Exceptions."""
        if "TODO: Implement method body" in code:
             self.issues.append(StructuralIssue(
                issue_type="UNIMPLEMENTED_METHOD",
                severity=FilterSeverity.ERROR,
                message="Method body contains TODO placeholder.",
                file_path=file_path
            ))
        if "UnsupportedOperationException" in code:
             self.issues.append(StructuralIssue(
                issue_type="UNIMPLEMENTED_METHOD",
                severity=FilterSeverity.ERROR,
                message="Method throws UnsupportedOperationException.",
                file_path=file_path
            ))

    def _get_modified_vars_from_ir(self, paragraph_name: str) -> List[str]:
        # (This duplicates logic from Generator - ideally shared in a utils class)
        # Finds paragraph in self.ir_program and returns list of targets
        para = next((p for p in self.ir_program.get('control_flow', {}).get('paragraphs', []) 
                     if p['name'] == paragraph_name), None)
        if not para: return []
        
        modified = set()
        for stmt in para.get("statements", []):
            if "targets" in stmt:
                for t in stmt["targets"]:
                    if isinstance(t, dict): modified.add(t.get("name"))
                    elif isinstance(t, str): modified.add(t)
        return list(modified)

    def _to_camel_case(self, name: str) -> str:
        # Simple helper
        if not name: return ""
        parts = re.split(r'[-_\s]+', name)
        return parts[0].lower() + ''.join(word.capitalize() for word in parts[1:])

    def _get_line_number(self, source, pos):
        return source[:pos].count('\n') + 1

# ============================================================================
# ORCHESTRATOR
# ============================================================================

def filter_java_structure(
    java_files: Dict[str, str],
    conversion_id: str,
    blueprint: Optional[Dict[str, Any]] = None,
    ir_program: Optional[Dict[str, Any]] = None # ADDED PARAMETER
) -> StructuralFilterReport:
    """
    Runs BOTH Structural and Semantic validation.
    """
    # 1. Run Structural Filter
    struct_filter = JavaStructuralFilter(blueprint)
    report = struct_filter.filter(java_files, conversion_id)
    
    # 2. Run Semantic Validator (if IR is available)
    if ir_program:
        sem_validator = JavaSemanticsValidator(ir_program)
        semantic_issues = sem_validator.validate(java_files)
        
        # Merge issues
        report.issues.extend(semantic_issues)
        
        # Update summary counts
        report.total_issues = len(report.issues)
        report.error_count = sum(1 for i in report.issues if i.severity == FilterSeverity.ERROR)
        report.warning_count = sum(1 for i in report.issues if i.severity == FilterSeverity.WARNING)
        report.passed = report.error_count == 0
        
    return report


def save_filter_report(
    report: StructuralFilterReport,
    output_dir: Path
) -> Path:
    """
    Save structural filter report to JSON.
    
    Args:
        report: StructuralFilterReport to save
        output_dir: Directory to save report (should be conversion_id subdirectory)
        
    Returns:
        Path to saved report file
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    # Use simple filename since output_dir already includes conversion_id
    report_path = output_dir / "structural_filter_report.json"
    
    # Convert to dict
    report_dict = asdict(report)
    
    # Convert issues to dicts
    report_dict["issues"] = [asdict(issue) for issue in report.issues]
    
    # Convert severity enums to strings
    def convert_enums(obj):
        if isinstance(obj, dict):
            return {k: convert_enums(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [convert_enums(item) for item in obj]
        elif isinstance(obj, Enum):
            return obj.value
        else:
            return obj
    
    report_dict = convert_enums(report_dict)
    
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report_dict, f, indent=2, ensure_ascii=False)
    
    return report_path