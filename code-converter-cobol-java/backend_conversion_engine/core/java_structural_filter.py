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
from utils.path_utils import safe_mkdir, safe_open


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
    Checks package naming, forbidden patterns, and structural rules.
    """
    PACKAGE_PATTERN = re.compile(r'^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$')

    FORBIDDEN_PATTERNS = [
        (re.compile(r'System\.exit\s*\('), "System.exit() call detected — use exceptions instead"),
        (re.compile(r'Runtime\.getRuntime\(\)\.exec'), "Runtime.exec() detected — security risk"),
        (re.compile(r'Thread\.sleep\s*\('), "Thread.sleep() detected — use scheduling instead"),
    ]

    def __init__(self, blueprint: Optional[Dict[str, Any]] = None):
        self.blueprint = blueprint
        self.issues: List[StructuralIssue] = []
        self.java_files: Dict[str, str] = {}

    def filter(self, java_files: Dict[str, str], conversion_id: str) -> StructuralFilterReport:
        self.issues = []
        self.java_files = java_files
        self._check_package_naming()
        self._check_forbidden_patterns()
        self._check_class_structure()
        return self._build_report(conversion_id)

    def _check_package_naming(self):
        for file_path, code in self.java_files.items():
            match = re.search(r'package\s+([\w.]+)\s*;', code)
            if match:
                package = match.group(1)
                if not self.PACKAGE_PATTERN.match(package):
                    self.issues.append(StructuralIssue(
                        issue_type="INVALID_PACKAGE_NAME",
                        severity=FilterSeverity.WARNING,
                        message=f"Package '{package}' does not follow Java naming conventions.",
                        file_path=file_path,
                        rule_name="package_naming"
                    ))

    def _check_forbidden_patterns(self):
        for file_path, code in self.java_files.items():
            for pattern, message in self.FORBIDDEN_PATTERNS:
                if pattern.search(code):
                    self.issues.append(StructuralIssue(
                        issue_type="FORBIDDEN_API",
                        severity=FilterSeverity.ERROR,
                        message=message,
                        file_path=file_path,
                        rule_name="forbidden_api"
                    ))

    def _check_class_structure(self):
        for file_path, code in self.java_files.items():
            # Check for missing class declaration
            if not re.search(r'(public|protected|private)?\s*(abstract\s+)?class\s+\w+', code):
                if file_path.endswith('.java'):
                    self.issues.append(StructuralIssue(
                        issue_type="MISSING_CLASS",
                        severity=FilterSeverity.ERROR,
                        message="Java file does not contain a class declaration.",
                        file_path=file_path,
                        rule_name="class_structure"
                    ))

    def _build_report(self, conversion_id: str) -> StructuralFilterReport:
        error_count = sum(1 for i in self.issues if i.severity == FilterSeverity.ERROR)
        warning_count = sum(1 for i in self.issues if i.severity == FilterSeverity.WARNING)
        info_count = sum(1 for i in self.issues if i.severity == FilterSeverity.INFO)
        passed = error_count == 0
        return StructuralFilterReport(
            conversion_id=conversion_id,
            timestamp=datetime.now().isoformat(),
            passed=passed,
            total_issues=len(self.issues),
            error_count=error_count,
            warning_count=warning_count,
            info_count=info_count,
            issues=self.issues
        )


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
            method_matches = re.finditer(r'public\s+[\w<>]+\s+(\w+)\s*\(', code)
            for match in method_matches:
                method_name = match.group(1)
                if method_name in ["main", "toString", "hashCode", "equals"]:
                    continue
                start_index = match.start()
                preceding_code = code[max(0, start_index - 200):start_index]
                if "Logic mapped from:" not in preceding_code:
                    self.issues.append(StructuralIssue(
                        issue_type="MISSING_TRACEABILITY",
                        severity=FilterSeverity.WARNING,
                        message=f"Method '{method_name}' lacks 'Logic mapped from' documentation.",
                        file_path=file_path,
                        line_number=self._get_line_number(code, start_index)
                    ))

    def _check_variable_updates(self, file_path: str, code: str):
        """If a method claims to map a paragraph, did it update the variables?"""
        mapping_match = re.search(r'Logic mapped from:\s*([A-Za-z0-9_-]+)', code)
        if not mapping_match:
            return
        paragraph_name = mapping_match.group(1)
        required_vars = self._get_modified_vars_from_ir(paragraph_name)
        for var in required_vars:
            camel_var = self._to_camel_case(var)
            assignment_pattern = re.compile(
                rf'{re.escape(camel_var)}\s*=|{re.escape(camel_var)}\.set'
            )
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
        para = next(
            (p for p in self.ir_program.get('control_flow', {}).get('paragraphs', [])
             if p['name'] == paragraph_name),
            None
        )
        if not para:
            return []
        modified = set()
        for stmt in para.get("statements", []):
            if "targets" in stmt:
                for t in stmt["targets"]:
                    if isinstance(t, dict):
                        modified.add(t.get("name"))
                    elif isinstance(t, str):
                        modified.add(t)
        return list(modified)

    def _to_camel_case(self, name: str) -> str:
        if not name:
            return ""
        parts = re.split(r'[-_\s]+', name)
        return parts[0].lower() + ''.join(word.capitalize() for word in parts[1:])

    def _get_line_number(self, source: str, pos: int) -> int:
        return source[:pos].count('\n') + 1


def filter_java_structure(
    java_files: Dict[str, str],
    conversion_id: str,
    blueprint: Optional[Dict[str, Any]] = None,
    ir_program: Optional[Dict[str, Any]] = None
) -> StructuralFilterReport:
    """Runs BOTH Structural and Semantic validation."""
    struct_filter = JavaStructuralFilter(blueprint)
    report = struct_filter.filter(java_files, conversion_id)

    if ir_program:
        sem_validator = JavaSemanticsValidator(ir_program)
        semantic_issues = sem_validator.validate(java_files)
        report.issues.extend(semantic_issues)
        report.total_issues = len(report.issues)
        report.error_count = sum(1 for i in report.issues if i.severity == FilterSeverity.ERROR)
        report.warning_count = sum(1 for i in report.issues if i.severity == FilterSeverity.WARNING)
        report.passed = report.error_count == 0

    return report


def save_filter_report(report: StructuralFilterReport, output_dir: Path) -> Path:
    """Save structural filter report to JSON."""
    safe_mkdir(output_dir)
    report_path = output_dir / "structural_filter_report.json"

    report_dict = asdict(report)
    report_dict["issues"] = [asdict(issue) for issue in report.issues]

    def convert_enums(obj):
        if isinstance(obj, dict):
            return {k: convert_enums(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [convert_enums(item) for item in obj]
        elif isinstance(obj, Enum):
            return obj.value
        return obj

    report_dict = convert_enums(report_dict)

    with safe_open(report_path, 'w') as f:
        json.dump(report_dict, f, indent=2, ensure_ascii=False)

    return report_path
