"""
IR Comparison Module

Deterministic comparison of COBOL IR vs Java IR to validate functional equivalence.
Pure algorithmic comparison - no LLM calls.

Adapted for the new codebase: works with dict-based IR (typed IR model integration
will be added in Phase 4).
"""

from __future__ import annotations

import json
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path
from dataclasses import dataclass, field, asdict
from enum import Enum
from datetime import datetime
import logging
from utils.path_utils import safe_mkdir, safe_open

logger = logging.getLogger(__name__)


class DifferenceSeverity(str, Enum):
    """Severity levels for differences"""
    CRITICAL = "CRITICAL"
    MAJOR = "MAJOR"
    MINOR = "MINOR"
    INFO = "INFO"


class RootCauseModule(str, Enum):
    """Suspected root cause modules"""
    IR_BUILDER = "ir_builder"
    JAVA_IR_BUILDER = "java_ir_builder"
    CODE_GENERATOR = "code_generator"
    TEMPLATE_GENERATOR = "template_generator"
    TYPE_MAPPING = "type_mapping"
    CONTROL_FLOW = "control_flow"
    BUSINESS_LOGIC = "business_logic"
    UNKNOWN = "unknown"


@dataclass
class IRDifference:
    """Individual difference found between COBOL IR and Java IR"""
    difference_type: str
    severity: DifferenceSeverity
    message: str
    cobol_element: Optional[str] = None
    java_element: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    suspected_root_cause: List[RootCauseModule] = field(default_factory=list)


@dataclass
class IRComparisonReport:
    """Complete IR comparison report"""
    conversion_id: str
    timestamp: str
    is_ok: bool
    total_differences: int
    critical_count: int
    major_count: int
    minor_count: int
    info_count: int
    differences: List[IRDifference] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)


class IRComparator:
    """
    Compares COBOL IR and Java IR for functional equivalence.
    Works with dict-based IR. Will be enhanced with typed IR in Phase 4.
    """

    def __init__(self):
        self.differences: List[IRDifference] = []

    def compare(
        self,
        cobol_ir: Dict[str, Any],
        java_ir: Dict[str, Any],
        conversion_id: str
    ) -> IRComparisonReport:
        """Compare COBOL IR and Java IR."""
        self.differences = []

        # Compare data structures (fields/records)
        self._compare_data_structures(cobol_ir, java_ir)

        # Compare control flow (paragraphs/methods)
        self._compare_control_flow(cobol_ir, java_ir)

        # Compare file operations
        self._compare_file_operations(cobol_ir, java_ir)

        # Build report
        critical = sum(1 for d in self.differences if d.severity == DifferenceSeverity.CRITICAL)
        major = sum(1 for d in self.differences if d.severity == DifferenceSeverity.MAJOR)
        minor = sum(1 for d in self.differences if d.severity == DifferenceSeverity.MINOR)
        info = sum(1 for d in self.differences if d.severity == DifferenceSeverity.INFO)

        return IRComparisonReport(
            conversion_id=conversion_id,
            timestamp=datetime.now().isoformat(),
            is_ok=critical == 0 and major == 0,
            total_differences=len(self.differences),
            critical_count=critical,
            major_count=major,
            minor_count=minor,
            info_count=info,
            differences=self.differences,
            summary={
                "cobol_program": cobol_ir.get("program_name", "unknown"),
                "total_cobol_fields": len(cobol_ir.get("data_division", {}).get("working_storage", [])),
                "total_cobol_paragraphs": len(cobol_ir.get("control_flow", {}).get("paragraphs", [])),
            }
        )

    def _compare_data_structures(self, cobol_ir: Dict, java_ir: Dict):
        """Compare data structures between COBOL and Java IR."""
        cobol_fields = {}
        for record in cobol_ir.get("data_division", {}).get("working_storage", []):
            if isinstance(record, dict):
                name = record.get("name", "")
                cobol_fields[name.upper()] = record

        java_fields = {}
        for cls in java_ir.get("classes", []):
            if isinstance(cls, dict):
                for f in cls.get("fields", []):
                    if isinstance(f, dict):
                        name = f.get("name", "")
                        java_fields[name.upper()] = f

        # Check for missing fields
        for name, cobol_field in cobol_fields.items():
            if name not in java_fields:
                self.differences.append(IRDifference(
                    difference_type="MISSING_FIELD",
                    severity=DifferenceSeverity.MAJOR,
                    message=f"COBOL field '{name}' not found in Java IR.",
                    cobol_element=name,
                    suspected_root_cause=[RootCauseModule.CODE_GENERATOR]
                ))

    def _compare_control_flow(self, cobol_ir: Dict, java_ir: Dict):
        """Compare control flow between COBOL and Java IR."""
        cobol_paragraphs = set()
        for para in cobol_ir.get("control_flow", {}).get("paragraphs", []):
            if isinstance(para, dict):
                cobol_paragraphs.add(para.get("name", "").upper())

        java_methods = set()
        for cls in java_ir.get("classes", []):
            if isinstance(cls, dict):
                for method in cls.get("methods", []):
                    if isinstance(method, dict):
                        java_methods.add(method.get("name", "").upper())

        # Check for unmapped paragraphs
        for para_name in cobol_paragraphs:
            # Simple heuristic: check if any Java method name contains the paragraph name
            mapped = any(
                para_name.replace("-", "").replace("_", "") in m.replace("-", "").replace("_", "")
                for m in java_methods
            )
            if not mapped:
                self.differences.append(IRDifference(
                    difference_type="UNMAPPED_PARAGRAPH",
                    severity=DifferenceSeverity.MAJOR,
                    message=f"COBOL paragraph '{para_name}' has no corresponding Java method.",
                    cobol_element=para_name,
                    suspected_root_cause=[RootCauseModule.CODE_GENERATOR]
                ))

    def _compare_file_operations(self, cobol_ir: Dict, java_ir: Dict):
        """Compare file operations between COBOL and Java IR."""
        cobol_files = set()
        for f in cobol_ir.get("data_division", {}).get("file_section", []):
            if isinstance(f, dict):
                cobol_files.add(f.get("name", "").upper())

        if cobol_files:
            # Check if Java IR has corresponding repository/entity references
            java_entities = set()
            for cls in java_ir.get("classes", []):
                if isinstance(cls, dict):
                    for ann in cls.get("annotations", []):
                        if "@Entity" in str(ann):
                            java_entities.add(cls.get("name", "").upper())

            for file_name in cobol_files:
                if not java_entities:
                    self.differences.append(IRDifference(
                        difference_type="MISSING_FILE_MAPPING",
                        severity=DifferenceSeverity.MAJOR,
                        message=f"COBOL file '{file_name}' has no corresponding JPA entity.",
                        cobol_element=file_name,
                        suspected_root_cause=[RootCauseModule.TEMPLATE_GENERATOR]
                    ))


def compare_ir(
    cobol_ir_path: Path,
    java_ir_path: Path,
    conversion_id: str
) -> IRComparisonReport:
    """
    Compare COBOL IR and Java IR files.

    Args:
        cobol_ir_path: Path to COBOL IR JSON file
        java_ir_path: Path to Java IR JSON file
        conversion_id: Conversion ID for traceability

    Returns:
        IRComparisonReport
    """
    with open(cobol_ir_path, 'r', encoding='utf-8') as f:
        cobol_ir = json.load(f)

    with open(java_ir_path, 'r', encoding='utf-8') as f:
        java_ir = json.load(f)

    comparator = IRComparator()
    return comparator.compare(cobol_ir, java_ir, conversion_id)


def save_comparison_report(report: IRComparisonReport, output_dir: Path) -> Path:
    """Save IR comparison report to JSON."""
    output_dir = Path(output_dir)
    safe_mkdir(output_dir)
    report_path = output_dir / "ir_comparison_diff.json"

    report_dict = asdict(report)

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
