"""
IR Comparison Loader

Helper functions to load and deserialize IR JSON files for comparison.
"""

from __future__ import annotations

import json
from typing import Dict, Any
from pathlib import Path

from core.ir_conversion import (
    IRProgram, IRRecord, IRField, IRFieldType, IRStatement, IRParagraph, IRControlFlow, IRFile
)
from core.java_ir_models import (
    JavaIRProgram, JavaIRClass, JavaIRField, JavaIRFieldType,
    JavaIRMethod, JavaIRStatement, JavaIRParameter, JavaIRControlFlow
)


def load_cobol_ir_from_json(json_path: Path) -> IRProgram:
    """Load COBOL IR from JSON file"""
    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Deserialize IRProgram
    program_name = data.get("program_name", "")
    
    # Deserialize records
    records = []
    for record_data in data.get("data_model", {}).get("records", []):
        fields = []
        for field_data in record_data.get("fields", []):
            field = IRField(
                name=field_data.get("name", ""),
                type=IRFieldType(field_data.get("type", "UNKNOWN")),
                level=field_data.get("level", 1),
                length=field_data.get("length"),
                precision=field_data.get("precision"),
                scale=field_data.get("scale"),
                pic=field_data.get("pic"),
                usage=field_data.get("usage"),
                occurs=field_data.get("occurs"),
                redefines=field_data.get("redefines"),
                is_signed=field_data.get("is_signed", False),
                metadata=field_data.get("metadata", {})
            )
            fields.append(field)
        
        record = IRRecord(
            name=record_data.get("name", ""),
            fields=fields,
            level=record_data.get("level", 1),
            metadata=record_data.get("metadata", {})
        )
        records.append(record)
    
    # Deserialize control flow
    control_flow_data = data.get("control_flow", {})
    paragraphs = []
    for para_data in control_flow_data.get("paragraphs", []):
        statements = []
        for stmt_data in para_data.get("statements", []):
            stmt = IRStatement(
                stype=stmt_data.get("stype", ""),
                data=stmt_data.get("data", {})
            )
            statements.append(stmt)
        
        para = IRParagraph(
            name=para_data.get("name", ""),
            statements=statements,
            metadata=para_data.get("metadata", {})
        )
        paragraphs.append(para)
    
    control_flow = IRControlFlow(
        entry_point=control_flow_data.get("entry_point"),
        paragraphs=paragraphs,
        metadata=control_flow_data.get("metadata", {})
    )
    
    # Deserialize files
    files = []
    for file_data in data.get("io", {}).get("files", []):
        from core.ir_conversion import IRFileRole
        file_obj = IRFile(
            name=file_data.get("name", ""),
            role=IRFileRole(file_data.get("role", "UNKNOWN")),
            record_name=file_data.get("record_name"),
            organization=file_data.get("organization"),
            metadata=file_data.get("metadata", {})
        )
        files.append(file_obj)
    
    ir_program = IRProgram(
        program_name=program_name,
        data_model={"records": records},
        io={"files": files},
        control_flow=control_flow,
        metadata=data.get("metadata", {})
    )
    
    return ir_program


def load_java_ir_from_json(json_path: Path) -> JavaIRProgram:
    """Load Java IR from JSON file"""
    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Deserialize JavaIRProgram
    program_name = data.get("program_name", "")
    package = data.get("package", "")
    
    # Deserialize classes
    classes = []
    for class_data in data.get("data_model", {}).get("classes", []):
        fields = []
        for field_data in class_data.get("fields", []):
            field = JavaIRField(
                name=field_data.get("name", ""),
                type=field_data.get("type", ""),
                ir_type=JavaIRFieldType(field_data.get("ir_type", "UNKNOWN")),
                modifiers=field_data.get("modifiers", []),
                annotations=field_data.get("annotations", []),
                is_array=field_data.get("is_array", False),
                array_dimensions=field_data.get("array_dimensions", 0),
                generic_types=field_data.get("generic_types", []),
                initial_value=field_data.get("initial_value"),
                metadata=field_data.get("metadata", {})
            )
            fields.append(field)
        
        methods = []
        for method_data in class_data.get("methods", []):
            parameters = []
            for param_data in method_data.get("parameters", []):
                param = JavaIRParameter(
                    name=param_data.get("name", ""),
                    type=param_data.get("type", ""),
                    ir_type=JavaIRFieldType(param_data.get("ir_type", "UNKNOWN")),
                    annotations=param_data.get("annotations", []),
                    is_final=param_data.get("is_final", False),
                    metadata=param_data.get("metadata", {})
                )
                parameters.append(param)
            
            statements = []
            for stmt_data in method_data.get("statements", []):
                stmt = JavaIRStatement(
                    stype=stmt_data.get("stype", ""),
                    data=stmt_data.get("data", {}),
                    line_number=stmt_data.get("line_number"),
                    metadata=stmt_data.get("metadata", {})
                )
                statements.append(stmt)
            
            method = JavaIRMethod(
                name=method_data.get("name", ""),
                return_type=method_data.get("return_type", ""),
                return_ir_type=JavaIRFieldType(method_data.get("return_ir_type", "UNKNOWN")),
                parameters=parameters,
                modifiers=method_data.get("modifiers", []),
                annotations=method_data.get("annotations", []),
                statements=statements,
                exceptions=method_data.get("exceptions", []),
                metadata=method_data.get("metadata", {})
            )
            methods.append(method)
        
        class_obj = JavaIRClass(
            name=class_data.get("name", ""),
            package=class_data.get("package", ""),
            fields=fields,
            methods=methods,
            modifiers=class_data.get("modifiers", []),
            annotations=class_data.get("annotations", []),
            superclass=class_data.get("superclass"),
            interfaces=class_data.get("interfaces", []),
            inner_classes=[],  # Simplified - would need recursive deserialization
            metadata=class_data.get("metadata", {})
        )
        classes.append(class_obj)
    
    # Deserialize control flow
    control_flow_data = data.get("control_flow", {})
    methods = []
    for method_data in control_flow_data.get("methods", []):
        parameters = []
        for param_data in method_data.get("parameters", []):
            param = JavaIRParameter(
                name=param_data.get("name", ""),
                type=param_data.get("type", ""),
                ir_type=JavaIRFieldType(param_data.get("ir_type", "UNKNOWN")),
                annotations=param_data.get("annotations", []),
                is_final=param_data.get("is_final", False),
                metadata=param_data.get("metadata", {})
            )
            parameters.append(param)
        
        statements = []
        for stmt_data in method_data.get("statements", []):
            stmt = JavaIRStatement(
                stype=stmt_data.get("stype", ""),
                data=stmt_data.get("data", {}),
                line_number=stmt_data.get("line_number"),
                metadata=stmt_data.get("metadata", {})
            )
            statements.append(stmt)
        
        method = JavaIRMethod(
            name=method_data.get("name", ""),
            return_type=method_data.get("return_type", ""),
            return_ir_type=JavaIRFieldType(method_data.get("return_ir_type", "UNKNOWN")),
            parameters=parameters,
            modifiers=method_data.get("modifiers", []),
            annotations=method_data.get("annotations", []),
            statements=statements,
            exceptions=method_data.get("exceptions", []),
            metadata=method_data.get("metadata", {})
        )
        methods.append(method)
    
    control_flow = JavaIRControlFlow(
        entry_point=control_flow_data.get("entry_point"),
        methods=methods,
        metadata=control_flow_data.get("metadata", {})
    )
    
    java_ir_program = JavaIRProgram(
        program_name=program_name,
        package=package,
        data_model={"classes": classes},
        control_flow=control_flow,
        imports=data.get("imports", []),
        metadata=data.get("metadata", {})
    )
    
    return java_ir_program

