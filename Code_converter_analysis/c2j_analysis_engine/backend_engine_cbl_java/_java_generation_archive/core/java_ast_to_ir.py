"""
Convert Java AST JSON (from Docker parser) to Java IR format
"""

from __future__ import annotations

import json
from typing import Dict, Any, List, Optional
from pathlib import Path

from core.java_ir_models import (
    JavaIRProgram, JavaIRClass, JavaIRField, JavaIRMethod, JavaIRParameter,
    JavaIRStatement, JavaIRControlFlow, JavaIRFieldType, JavaDependencyGraph
)


def parse_ast_json_to_ir(ast_json: Dict[str, Any], file_path: str) -> JavaIRClass:
    """
    Convert Docker Java parser AST JSON to JavaIRClass
    
    Args:
        ast_json: AST JSON from Docker Java parser
        file_path: Source file path
        
    Returns:
        JavaIRClass object
    """
    classes: List[JavaIRClass] = []
    
    # Extract package
    package = ast_json.get("package", "")
    
    # Extract imports
    imports = ast_json.get("imports", [])
    
    # Extract types (classes, interfaces, enums)
    types = ast_json.get("types", [])
    
    for type_data in types:
        class_name = type_data.get("name", "Unknown")
        type_kind = type_data.get("type", "ClassOrInterfaceDeclaration")
        
        # Extract fields
        fields: List[JavaIRField] = []
        for field_data in type_data.get("fields", []):
            field_name = field_data.get("name", "")
            field_type_str = field_data.get("type", "String")
            
            # Map Java types to JavaIRFieldType
            field_type = _map_java_type(field_type_str)
            
            fields.append(JavaIRField(
                name=field_name,
                type=field_type_str,
                ir_type=field_type,
                modifiers=["private"],
                is_array=False,
                array_dimensions=0
            ))
        
        # Extract methods
        methods: List[JavaIRMethod] = []
        for method_data in type_data.get("methods", []):
            method_name = method_data.get("name", "")
            return_type_str = method_data.get("returnType", "void")
            
            # Extract parameters
            parameters: List[JavaIRParameter] = []
            param_list = method_data.get("parameters", [])
            for param_str in param_list:
                # Parse "name: Type" format
                if ":" in param_str:
                    param_name, param_type = param_str.split(":", 1)
                    param_name = param_name.strip()
                    param_type = param_type.strip()
                else:
                    param_name = param_str.strip()
                    param_type = "String"
                
                parameters.append(JavaIRParameter(
                    name=param_name,
                    type=param_type,
                    ir_type=_map_java_type(param_type)
                ))
            
            # Map return type
            return_ir_type = _map_java_type(return_type_str)
            
            methods.append(JavaIRMethod(
                name=method_name,
                return_type=return_type_str,
                return_ir_type=return_ir_type,
                parameters=parameters,
                modifiers=["public"],
                statements=[]  # Docker parser doesn't extract statements yet
            ))
        
        # Create JavaIRClass
        java_class = JavaIRClass(
            name=class_name,
            package=package,
            fields=fields,
            methods=methods,
            modifiers=["public"],
            superclass=None,
            interfaces=[],
            metadata={"imports": imports}
        )
        
        classes.append(java_class)
    
    # Return first class (or create a default if none)
    if classes:
        return classes[0]
    else:
        # Create a default class if parsing failed
        return JavaIRClass(
            name="Unknown",
            package="",
            fields=[],
            methods=[],
            modifiers=[],
            superclass=None,
            interfaces=[],
            metadata={}
        )


def _map_java_type(type_str: str) -> JavaIRFieldType:
    """Map Java type string to JavaIRFieldType"""
    type_str = type_str.strip()
    
    # Primitive types
    if type_str == "int":
        return JavaIRFieldType.INTEGER
    elif type_str == "long":
        return JavaIRFieldType.LONG
    elif type_str == "double":
        return JavaIRFieldType.DOUBLE
    elif type_str == "float":
        return JavaIRFieldType.FLOAT
    elif type_str == "boolean":
        return JavaIRFieldType.BOOLEAN
    elif type_str == "char":
        return JavaIRFieldType.CHAR
    elif type_str == "byte":
        return JavaIRFieldType.BYTE
    elif type_str == "short":
        return JavaIRFieldType.SHORT
    elif type_str == "void":
        return JavaIRFieldType.VOID
    # String
    elif type_str == "String":
        return JavaIRFieldType.STRING
    # Collections
    elif "List" in type_str or "ArrayList" in type_str:
        return JavaIRFieldType.LIST
    elif "Map" in type_str or "HashMap" in type_str:
        return JavaIRFieldType.MAP
    elif "Set" in type_str or "HashSet" in type_str:
        return JavaIRFieldType.SET
    # BigDecimal
    elif "BigDecimal" in type_str:
        return JavaIRFieldType.DECIMAL
    # Arrays
    elif type_str.endswith("[]"):
        return JavaIRFieldType.ARRAY
    # Default to string for unknown types
    else:
        return JavaIRFieldType.STRING


def convert_ast_files_to_ir(
    ast_files: List[Path],
    conversion_id: str
) -> tuple[JavaIRProgram, JavaDependencyGraph, List[Dict[str, Any]]]:
    """
    Convert multiple AST JSON files to Java IR
    
    Args:
        ast_files: List of AST JSON file paths
        conversion_id: Conversion ID for metadata
        
    Returns:
        Tuple of (JavaIRProgram, JavaDependencyGraph, parse_errors)
    """
    classes: List[JavaIRClass] = []
    parse_errors: List[Dict[str, Any]] = []
    
    for ast_file in ast_files:
        try:
            with open(ast_file, 'r', encoding='utf-8') as f:
                ast_json = json.load(f)
            
            java_class = parse_ast_json_to_ir(ast_json, str(ast_file))
            classes.append(java_class)
            
        except Exception as e:
            parse_errors.append({
                "file": str(ast_file),
                "error": str(e),
                "error_type": "AST_PARSE_ERROR"
            })
    
    # Build data model - convert classes to dict format
    from dataclasses import asdict
    # JavaIRProgram expects Dict[str, List[JavaIRClass]], so we need to convert to dicts
    data_model = {
        "classes": [asdict(cls) for cls in classes]
    }
    
    # Find main class (first class or class with main method)
    main_class = classes[0] if classes else None
    if main_class:
        for cls in classes:
            if any(m.name == "main" for m in cls.methods):
                main_class = cls
                break
    
    # Build control flow
    all_methods: List[JavaIRMethod] = []
    entry_point = None
    for cls in classes:
        all_methods.extend(cls.methods)
        # Find main method
        for method in cls.methods:
            if method.name == "main":
                entry_point = f"{cls.package}.{cls.name}.main" if cls.package else f"{cls.name}.main"
                break
    
    control_flow = JavaIRControlFlow(
        entry_point=entry_point,
        methods=all_methods,
        metadata={}
    )
    
    # Create Java IR Program
    ir_program = JavaIRProgram(
        program_name=main_class.name if main_class else "Unknown",
        package=main_class.package if main_class else "",
        data_model=data_model,
        control_flow=control_flow,
        imports=list(set(imp for cls in classes for imp in cls.metadata.get("imports", []))),
        metadata={
            "conversion_id": conversion_id,
            "source": "docker_java_parser",
            "parser_version": "1.0.0"
        }
    )
    
    # Build dependency graph
    dependency_graph = JavaDependencyGraph(
        classes=[cls.name for cls in classes],
        packages=list(set(cls.package for cls in classes if cls.package)),
        calls={},  # Would need more detailed AST parsing
        dependencies={cls.name: cls.metadata.get("imports", []) for cls in classes},
        inheritance={},  # Would need more detailed AST parsing
        metadata={
            "conversion_id": conversion_id,
            "source": "docker_java_parser"
        }
    )
    
    return ir_program, dependency_graph, parse_errors

