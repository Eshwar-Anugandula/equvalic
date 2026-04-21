"""
COBOL IR Validation Module

Validates that IR.json is well-formed and safe to feed into LLM stages.
This is a deterministic validation stage - no LLM or network API calls.

Rules:
- Implement checks only based on IR, never on raw COBOL strings
- On failure: produce ir_quality_report.json with issues, severity, and affected elements
- Return clear failure result used by orchestrator to stop pipeline
- Do NOT attempt automatic fixes - only detection and reporting
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List, Optional
from pathlib import Path
import json
from datetime import datetime


class IssueSeverity(str, Enum):
    """Severity levels for IR quality issues"""
    ERROR = "ERROR"      # Blocks pipeline execution
    WARNING = "WARNING"  # May cause issues but doesn't block
    INFO = "INFO"       # Informational only


@dataclass
class QualityIssue:
    """Represents a single quality issue found in IR"""
    issue_type: str
    severity: IssueSeverity
    message: str
    affected_element: Optional[str] = None  # Field name, record name, etc.
    element_path: Optional[str] = None     # Path to element (e.g., "records[0].fields[1]")
    diagnostic: Dict[str, Any] = field(default_factory=dict)


@dataclass
class IRQualityReport:
    """Complete quality report for IR validation"""
    conversion_id: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    is_valid: bool = True
    total_issues: int = 0
    error_count: int = 0
    warning_count: int = 0
    info_count: int = 0
    issues: List[QualityIssue] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)


class IRValidator:
    """
    Validates COBOL IR for quality and completeness.
    
    Checks:
    - Required records present (WORKING-STORAGE, LINKAGE, PROCEDURE division)
    - No UNKNOWN or null PIC/USAGE values
    - Numeric scaling and implied decimals derivable
    - At least one valid entry point
    """
    
    def __init__(self):
        self.issues: List[QualityIssue] = []
    
    def validate(self, ir_data: Dict[str, Any], conversion_id: Optional[str] = None) -> IRQualityReport:
        """
        Validate IR data structure.
        
        Args:
            ir_data: IR.json content (dict)
            conversion_id: Optional conversion ID for traceability
            
        Returns:
            IRQualityReport with validation results
        """
        self.issues = []
        
        # Validate IR structure
        if not isinstance(ir_data, dict):
            self._add_issue(
                issue_type="INVALID_IR_STRUCTURE",
                severity=IssueSeverity.ERROR,
                message="IR data must be a dictionary",
                diagnostic={"ir_type": type(ir_data).__name__}
            )
            return self._build_report(conversion_id)
        
        # Check required top-level fields
        self._validate_top_level_structure(ir_data)
        
        # Validate data model
        if "data_model" in ir_data:
            self._validate_data_model(ir_data["data_model"])
        
        # Validate control flow (PROCEDURE division)
        if "control_flow" in ir_data:
            self._validate_control_flow(ir_data["control_flow"])
        
        # Validate I/O
        if "io" in ir_data:
            self._validate_io(ir_data["io"])
        
        # Build and return report
        return self._build_report(conversion_id)
    
    def _validate_top_level_structure(self, ir_data: Dict[str, Any]) -> None:
        """Validate top-level IR structure"""
        required_fields = ["program_name", "data_model", "control_flow"]
        
        for field_name in required_fields:
            if field_name not in ir_data:
                self._add_issue(
                    issue_type="MISSING_REQUIRED_FIELD",
                    severity=IssueSeverity.ERROR,
                    message=f"Missing required top-level field: {field_name}",
                    affected_element=field_name,
                    diagnostic={"required_fields": required_fields}
                )
    
    def _validate_data_model(self, data_model: Dict[str, Any]) -> None:
        """Validate data model (records, fields)"""
        if not isinstance(data_model, dict):
            self._add_issue(
                issue_type="INVALID_DATA_MODEL",
                severity=IssueSeverity.ERROR,
                message="data_model must be a dictionary",
                diagnostic={"data_model_type": type(data_model).__name__}
            )
            return
        
        records = data_model.get("records", [])
        if not isinstance(records, list):
            self._add_issue(
                issue_type="INVALID_RECORDS_FIELD",
                severity=IssueSeverity.ERROR,
                message="data_model.records must be a list",
                diagnostic={"records_type": type(records).__name__}
            )
            return
        
        # Check for required sections
        record_names = [r.get("name", "") if isinstance(r, dict) else "" for r in records]
        has_working_storage = any("WORKING-STORAGE" in name.upper() for name in record_names)
        has_linkage = any("LINKAGE" in name.upper() for name in record_names)
        
        # Note: WORKING-STORAGE and LINKAGE are not always required, but warn if missing
        if not has_working_storage and not has_linkage:
            self._add_issue(
                issue_type="NO_DATA_SECTIONS",
                severity=IssueSeverity.WARNING,
                message="No WORKING-STORAGE or LINKAGE sections found",
                diagnostic={"record_names": record_names}
            )
        
        # Validate each record
        for idx, record in enumerate(records):
            if not isinstance(record, dict):
                self._add_issue(
                    issue_type="INVALID_RECORD",
                    severity=IssueSeverity.ERROR,
                    message=f"Record at index {idx} is not a dictionary",
                    element_path=f"data_model.records[{idx}]",
                    diagnostic={"record_type": type(record).__name__}
                )
                continue
            
            self._validate_record(record, idx)
    
    def _validate_record(self, record: Dict[str, Any], record_idx: int) -> None:
        """Validate a single record and its fields"""
        record_name = record.get("name", f"RECORD_{record_idx}")
        fields = record.get("fields", [])
        
        if not isinstance(fields, list):
            self._add_issue(
                issue_type="INVALID_FIELDS_FIELD",
                severity=IssueSeverity.ERROR,
                message=f"Record '{record_name}' has invalid fields field",
                affected_element=record_name,
                element_path=f"data_model.records[{record_idx}].fields",
                diagnostic={"fields_type": type(fields).__name__}
            )
            return
        
        # Validate each field
        for field_idx, field in enumerate(fields):
            if not isinstance(field, dict):
                self._add_issue(
                    issue_type="INVALID_FIELD",
                    severity=IssueSeverity.ERROR,
                    message=f"Field at index {field_idx} in record '{record_name}' is not a dictionary",
                    affected_element=record_name,
                    element_path=f"data_model.records[{record_idx}].fields[{field_idx}]",
                    diagnostic={"field_type": type(field).__name__}
                )
                continue
            
            self._validate_field(field, record_name, record_idx, field_idx)
    
    def _validate_field(self, field: Dict[str, Any], record_name: str, record_idx: int, field_idx: int) -> None:
        """Validate a single field"""
        field_name = field.get("name", f"FIELD_{field_idx}")
        element_path = f"data_model.records[{record_idx}].fields[{field_idx}]"
        
        # Check required field properties
        if "name" not in field or not field["name"]:
            self._add_issue(
                issue_type="MISSING_FIELD_NAME",
                severity=IssueSeverity.ERROR,
                message=f"Field in record '{record_name}' is missing name",
                affected_element=record_name,
                element_path=element_path
            )
        
        if "type" not in field:
            self._add_issue(
                issue_type="MISSING_FIELD_TYPE",
                severity=IssueSeverity.ERROR,
                message=f"Field '{field_name}' is missing type",
                affected_element=field_name,
                element_path=element_path
            )
        else:
            field_type = field["type"]
            if field_type == "UNKNOWN":
                self._add_issue(
                    issue_type="UNKNOWN_FIELD_TYPE",
                    severity=IssueSeverity.ERROR,
                    message=f"Field '{field_name}' has UNKNOWN type",
                    affected_element=field_name,
                    element_path=element_path,
                    diagnostic={"field_type": field_type}
                )
        
        # Validate PIC clause
        pic = field.get("pic")
        if pic is None:
            # PIC is optional for group items, but required for elementary items
            # Check if this is an elementary item (has no children or is a leaf)
            usage = field.get("usage")
            if usage is None or usage.upper() == "DISPLAY":
                # For DISPLAY items without PIC, this might be a group item (OK)
                # But if it has a type other than UNKNOWN, it should have PIC
                field_type = field.get("type", "UNKNOWN")
                if field_type != "UNKNOWN" and field_type not in ["STRING", "UNKNOWN"]:
                    self._add_issue(
                        issue_type="MISSING_PIC_CLAUSE",
                        severity=IssueSeverity.WARNING,
                        message=f"Field '{field_name}' has type '{field_type}' but no PIC clause",
                        affected_element=field_name,
                        element_path=element_path,
                        diagnostic={"field_type": field_type, "usage": usage}
                    )
        elif pic == "":
            self._add_issue(
                issue_type="EMPTY_PIC_CLAUSE",
                severity=IssueSeverity.ERROR,
                message=f"Field '{field_name}' has empty PIC clause",
                affected_element=field_name,
                element_path=element_path
            )
        
        # Validate USAGE clause (if present)
        usage = field.get("usage")
        if usage is not None and usage == "":
            self._add_issue(
                issue_type="EMPTY_USAGE_CLAUSE",
                severity=IssueSeverity.WARNING,
                message=f"Field '{field_name}' has empty USAGE clause",
                affected_element=field_name,
                element_path=element_path
            )
        
        # Validate numeric scaling and decimals
        self._validate_numeric_scaling(field, field_name, element_path)
        
        # Validate level number
        level = field.get("level")
        if level is None:
            self._add_issue(
                issue_type="MISSING_LEVEL_NUMBER",
                severity=IssueSeverity.ERROR,
                message=f"Field '{field_name}' is missing level number",
                affected_element=field_name,
                element_path=element_path
            )
        elif not isinstance(level, int) or level < 1 or level > 49:
            self._add_issue(
                issue_type="INVALID_LEVEL_NUMBER",
                severity=IssueSeverity.ERROR,
                message=f"Field '{field_name}' has invalid level number: {level}",
                affected_element=field_name,
                element_path=element_path,
                diagnostic={"level": level}
            )
    
    def _validate_numeric_scaling(self, field: Dict[str, Any], field_name: str, element_path: str) -> None:
        """Validate numeric scaling and implied decimals"""
        field_type = field.get("type", "")
        pic = field.get("pic", "")
        
        # Only validate numeric types
        if field_type not in ["INTEGER", "DECIMAL"]:
            return
        
        # Check if PIC contains decimal point indicator (V)
        has_decimal = "V" in pic.upper() if pic else False
        
        # For DECIMAL type, must have V in PIC or scale > 0
        if field_type == "DECIMAL":
            scale = field.get("scale")
            precision = field.get("precision")
            
            if not has_decimal and (scale is None or scale == 0):
                self._add_issue(
                    issue_type="INVALID_DECIMAL_SCALING",
                    severity=IssueSeverity.ERROR,
                    message=f"DECIMAL field '{field_name}' has no decimal point (V) in PIC and scale is 0 or missing",
                    affected_element=field_name,
                    element_path=element_path,
                    diagnostic={
                        "pic": pic,
                        "scale": scale,
                        "precision": precision,
                        "has_decimal_in_pic": has_decimal
                    }
                )
            
            # Check if scale and precision are derivable
            if precision is None or precision == 0:
                self._add_issue(
                    issue_type="MISSING_PRECISION",
                    severity=IssueSeverity.ERROR,
                    message=f"DECIMAL field '{field_name}' is missing precision",
                    affected_element=field_name,
                    element_path=element_path,
                    diagnostic={"pic": pic, "precision": precision}
                )
            
            if scale is None:
                # Scale might be 0 for integers stored as DECIMAL, but warn
                if has_decimal:
                    self._add_issue(
                        issue_type="MISSING_SCALE",
                        severity=IssueSeverity.WARNING,
                        message=f"DECIMAL field '{field_name}' has V in PIC but scale is missing",
                        affected_element=field_name,
                        element_path=element_path,
                        diagnostic={"pic": pic, "has_decimal_in_pic": has_decimal}
                    )
        
        # For INTEGER type, should not have V in PIC
        elif field_type == "INTEGER":
            if has_decimal:
                self._add_issue(
                    issue_type="INVALID_INTEGER_SCALING",
                    severity=IssueSeverity.WARNING,
                    message=f"INTEGER field '{field_name}' has decimal point (V) in PIC - should be DECIMAL type",
                    affected_element=field_name,
                    element_path=element_path,
                    diagnostic={"pic": pic, "field_type": field_type}
                )
            
            # Check precision is derivable
            precision = field.get("precision")
            if precision is None or precision == 0:
                self._add_issue(
                    issue_type="MISSING_PRECISION",
                    severity=IssueSeverity.ERROR,
                    message=f"INTEGER field '{field_name}' is missing precision",
                    affected_element=field_name,
                    element_path=element_path,
                    diagnostic={"pic": pic, "precision": precision}
                )
    
    def _validate_control_flow(self, control_flow: Dict[str, Any]) -> None:
        """Validate control flow (PROCEDURE division)"""
        if not isinstance(control_flow, dict):
            self._add_issue(
                issue_type="INVALID_CONTROL_FLOW",
                severity=IssueSeverity.ERROR,
                message="control_flow must be a dictionary",
                diagnostic={"control_flow_type": type(control_flow).__name__}
            )
            return
        
        paragraphs = control_flow.get("paragraphs", [])
        if not isinstance(paragraphs, list):
            self._add_issue(
                issue_type="INVALID_PARAGRAPHS_FIELD",
                severity=IssueSeverity.ERROR,
                message="control_flow.paragraphs must be a list",
                diagnostic={"paragraphs_type": type(paragraphs).__name__}
            )
            return
        
        # Check for at least one entry point
        entry_point = control_flow.get("entry_point")
        if not entry_point:
            # Check if there are any paragraphs
            if len(paragraphs) == 0:
                self._add_issue(
                    issue_type="NO_ENTRY_POINT",
                    severity=IssueSeverity.ERROR,
                    message="No entry point and no paragraphs found in PROCEDURE division",
                    diagnostic={"paragraph_count": 0}
                )
            else:
                # Try to infer entry point from first paragraph
                first_para = paragraphs[0] if paragraphs else None
                if isinstance(first_para, dict):
                    first_para_name = first_para.get("name", "")
                    if first_para_name:
                        self._add_issue(
                            issue_type="MISSING_EXPLICIT_ENTRY_POINT",
                            severity=IssueSeverity.WARNING,
                            message=f"No explicit entry point, but first paragraph '{first_para_name}' may be entry point",
                            diagnostic={
                                "first_paragraph": first_para_name,
                                "paragraph_count": len(paragraphs)
                            }
                        )
                    else:
                        self._add_issue(
                            issue_type="NO_ENTRY_POINT",
                            severity=IssueSeverity.ERROR,
                            message="No entry point found and first paragraph has no name",
                            diagnostic={"paragraph_count": len(paragraphs)}
                        )
        else:
            # Validate entry point exists in paragraphs
            para_names = []
            for para in paragraphs:
                if isinstance(para, dict):
                    para_name = para.get("name", "")
                    if para_name:
                        para_names.append(para_name)
            
            if entry_point not in para_names:
                self._add_issue(
                    issue_type="INVALID_ENTRY_POINT",
                    severity=IssueSeverity.ERROR,
                    message=f"Entry point '{entry_point}' not found in paragraphs",
                    affected_element=entry_point,
                    diagnostic={
                        "entry_point": entry_point,
                        "available_paragraphs": para_names
                    }
                )
        
        # Validate paragraphs
        for idx, para in enumerate(paragraphs):
            if not isinstance(para, dict):
                self._add_issue(
                    issue_type="INVALID_PARAGRAPH",
                    severity=IssueSeverity.ERROR,
                    message=f"Paragraph at index {idx} is not a dictionary",
                    element_path=f"control_flow.paragraphs[{idx}]",
                    diagnostic={"paragraph_type": type(para).__name__}
                )
                continue
            
            para_name = para.get("name", f"PARAGRAPH_{idx}")
            if not para_name:
                self._add_issue(
                    issue_type="MISSING_PARAGRAPH_NAME",
                    severity=IssueSeverity.ERROR,
                    message=f"Paragraph at index {idx} is missing name",
                    element_path=f"control_flow.paragraphs[{idx}]"
                )
    
    def _validate_io(self, io: Dict[str, Any]) -> None:
        """Validate I/O section"""
        if not isinstance(io, dict):
            self._add_issue(
                issue_type="INVALID_IO_STRUCTURE",
                severity=IssueSeverity.ERROR,
                message="io must be a dictionary",
                diagnostic={"io_type": type(io).__name__}
            )
            return
        
        files = io.get("files", [])
        if not isinstance(files, list):
            self._add_issue(
                issue_type="INVALID_FILES_FIELD",
                severity=IssueSeverity.WARNING,
                message="io.files must be a list",
                diagnostic={"files_type": type(files).__name__}
            )
            return
        
        # Validate each file
        for idx, file_obj in enumerate(files):
            if not isinstance(file_obj, dict):
                self._add_issue(
                    issue_type="INVALID_FILE",
                    severity=IssueSeverity.WARNING,
                    message=f"File at index {idx} is not a dictionary",
                    element_path=f"io.files[{idx}]",
                    diagnostic={"file_type": type(file_obj).__name__}
                )
                continue
            
            file_name = file_obj.get("name", f"FILE_{idx}")
            if not file_name:
                self._add_issue(
                    issue_type="MISSING_FILE_NAME",
                    severity=IssueSeverity.WARNING,
                    message=f"File at index {idx} is missing name",
                    element_path=f"io.files[{idx}]"
                )
    
    def _add_issue(
        self,
        issue_type: str,
        severity: IssueSeverity,
        message: str,
        affected_element: Optional[str] = None,
        element_path: Optional[str] = None,
        diagnostic: Optional[Dict[str, Any]] = None
    ) -> None:
        """Add a quality issue to the list"""
        issue = QualityIssue(
            issue_type=issue_type,
            severity=severity,
            message=message,
            affected_element=affected_element,
            element_path=element_path,
            diagnostic=diagnostic or {}
        )
        self.issues.append(issue)
    
    def _build_report(self, conversion_id: Optional[str] = None) -> IRQualityReport:
        """Build final quality report"""
        error_count = sum(1 for issue in self.issues if issue.severity == IssueSeverity.ERROR)
        warning_count = sum(1 for issue in self.issues if issue.severity == IssueSeverity.WARNING)
        info_count = sum(1 for issue in self.issues if issue.severity == IssueSeverity.INFO)
        
        is_valid = error_count == 0
        
        summary = {
            "total_issues": len(self.issues),
            "error_count": error_count,
            "warning_count": warning_count,
            "info_count": info_count,
            "is_valid": is_valid,
            "can_proceed": is_valid  # Pipeline can proceed only if no errors
        }
        
        return IRQualityReport(
            conversion_id=conversion_id,
            is_valid=is_valid,
            total_issues=len(self.issues),
            error_count=error_count,
            warning_count=warning_count,
            info_count=info_count,
            issues=self.issues,
            summary=summary
        )


def validate_ir_file(ir_file_path: Path, conversion_id: Optional[str] = None) -> IRQualityReport:
    """
    Validate IR.json file.
    
    Args:
        ir_file_path: Path to IR.json file
        conversion_id: Optional conversion ID for traceability
        
    Returns:
        IRQualityReport with validation results
    """
    if not ir_file_path.exists():
        validator = IRValidator()
        validator._add_issue(
            issue_type="IR_FILE_NOT_FOUND",
            severity=IssueSeverity.ERROR,
            message=f"IR file not found: {ir_file_path}",
            diagnostic={"file_path": str(ir_file_path)}
        )
        return validator._build_report(conversion_id)
    
    try:
        with open(ir_file_path, 'r', encoding='utf-8') as f:
            ir_data = json.load(f)
    except json.JSONDecodeError as e:
        validator = IRValidator()
        validator._add_issue(
            issue_type="INVALID_JSON",
            severity=IssueSeverity.ERROR,
            message=f"IR file is not valid JSON: {str(e)}",
            diagnostic={"file_path": str(ir_file_path), "json_error": str(e)}
        )
        return validator._build_report(conversion_id)
    except Exception as e:
        validator = IRValidator()
        validator._add_issue(
            issue_type="FILE_READ_ERROR",
            severity=IssueSeverity.ERROR,
            message=f"Error reading IR file: {str(e)}",
            diagnostic={"file_path": str(ir_file_path), "error": str(e)}
        )
        return validator._build_report(conversion_id)
    
    # Validate IR data
    validator = IRValidator()
    report = validator.validate(ir_data, conversion_id)
    
    return report


def save_quality_report(report: IRQualityReport, output_dir: Path) -> Path:
    """
    Save quality report to ir_quality_report.json.
    
    Args:
        report: IRQualityReport to save
        output_dir: Directory to save report
        
    Returns:
        Path to saved report file
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "ir_quality_report.json"
    
    # Convert report to dict
    report_dict = asdict(report)
    
    # Convert issues to dicts
    report_dict["issues"] = [asdict(issue) for issue in report.issues]
    
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report_dict, f, indent=2, ensure_ascii=False)
    
    return report_path

