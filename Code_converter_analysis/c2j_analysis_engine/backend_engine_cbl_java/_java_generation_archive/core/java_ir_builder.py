"""
Java IR Builder

Parses Java source code into Java IR (parallel to COBOL IR).
Deterministic parsing - no LLM or external API calls.
"""

from __future__ import annotations

import re
import json
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path
from dataclasses import asdict

from core.java_ir_models import (
    JavaIRProgram, JavaIRClass, JavaIRField, JavaIRMethod, JavaIRParameter,
    JavaIRStatement, JavaIRControlFlow, JavaIRFieldType, JavaDependencyGraph
)


class JavaParseError(Exception):
    """Structured parse error with file, line, and snippet"""
    
    def __init__(self, file_path: str, line_number: int, message: str, snippet: str):
        self.file_path = file_path
        self.line_number = line_number
        self.message = message
        self.snippet = snippet
        super().__init__(f"{file_path}:{line_number}: {message}")
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to structured dictionary"""
        return {
            "error_type": "JAVA_PARSE_ERROR",
            "file_path": self.file_path,
            "line_number": self.line_number,
            "message": self.message,
            "snippet": self.snippet
        }


class JavaIrBuilder:
    """Builder that converts Java source code into JavaIRProgram"""
    
    def __init__(self):
        self.errors: List[JavaParseError] = []
        self.current_file: Optional[str] = None
    
    def build_from_files(
        self, 
        java_files: Dict[str, str],
        conversion_id: Optional[str] = None
    ) -> Tuple[JavaIRProgram, JavaDependencyGraph]:
        """
        Build Java IR from multiple Java source files.
        
        Args:
            java_files: Dictionary mapping file paths to Java source code
            conversion_id: Optional conversion ID for metadata
            
        Returns:
            Tuple of (JavaIRProgram, JavaDependencyGraph)
            
        Raises:
            JavaParseError: If parsing fails critically
        """
        self.errors = []
        classes: List[JavaIRClass] = []
        all_imports: List[str] = []
        entry_point: Optional[str] = None
        
        # Parse each file
        for file_path, source_code in java_files.items():
            self.current_file = file_path
            try:
                java_class = self._parse_java_file(source_code, file_path)
                if java_class:
                    classes.append(java_class)
                    all_imports.extend(java_class.metadata.get("imports", []))
                    
                    # Check if this is the main class (has main method)
                    if self._has_main_method(java_class):
                        entry_point = java_class.name
            except JavaParseError as e:
                self.errors.append(e)
                # Continue parsing other files
            except Exception as e:
                # Create structured error
                error = JavaParseError(
                    file_path=file_path,
                    line_number=0,
                    message=f"Unexpected error: {str(e)}",
                    snippet=source_code[:200] if source_code else ""
                )
                self.errors.append(error)
        
        # If critical errors (no classes parsed), raise
        if len(classes) == 0:
            if self.errors:
                # Use first error as primary error
                primary_error = self.errors[0]
                error_msg = f"Failed to parse any Java files. First error: {primary_error.message}"
                raise JavaParseError(
                    file_path=primary_error.file_path,
                    line_number=primary_error.line_number,
                    message=error_msg,
                    snippet=primary_error.snippet
                )
            else:
                # No errors but no classes - unexpected
                error_msg = "No Java classes found in files"
                raise JavaParseError(
                    file_path="unknown",
                    line_number=0,
                    message=error_msg,
                    snippet=""
                )
        
        # Build IR program
        program_name = classes[0].name if classes else "Unknown"
        package = classes[0].package if classes else ""
        
        # Build control flow
        all_methods: List[JavaIRMethod] = []
        for cls in classes:
            all_methods.extend(cls.methods)
        
        control_flow = JavaIRControlFlow(
            entry_point=entry_point,
            methods=all_methods
        )
        
        ir_program = JavaIRProgram(
            program_name=program_name,
            package=package,
            data_model={"classes": classes},
            control_flow=control_flow,
            imports=list(set(all_imports)),  # Deduplicate
            metadata={
                "conversion_id": conversion_id,
                "file_count": len(java_files),
                "class_count": len(classes),
                "parse_errors": [e.to_dict() for e in self.errors]
            }
        )
        
        # Build dependency graph
        dep_graph = self._build_dependency_graph(classes, all_imports)
        if conversion_id:
            dep_graph.metadata["conversion_id"] = conversion_id
        
        return ir_program, dep_graph
    
    def _parse_java_file(self, source_code: str, file_path: str) -> Optional[JavaIRClass]:
        """Parse a single Java file into JavaIRClass"""
        lines = source_code.split('\n')
        
        # Extract package
        package = self._extract_package(source_code)
        
        # Extract imports
        imports = self._extract_imports(source_code)
        
        # Extract class name
        class_name = self._extract_class_name(source_code)
        if not class_name:
            raise JavaParseError(
                file_path=file_path,
                line_number=0,
                message="No class declaration found",
                snippet=source_code[:200]
            )
        
        # Extract class modifiers and annotations
        modifiers = self._extract_class_modifiers(source_code, class_name)
        annotations = self._extract_class_annotations(source_code, class_name)
        
        # Extract superclass and interfaces
        superclass, interfaces = self._extract_inheritance(source_code, class_name)
        
        # Extract fields
        fields = self._extract_fields(source_code, class_name)
        
        # Extract methods
        methods = self._extract_methods(source_code, class_name)
        
        return JavaIRClass(
            name=class_name,
            package=package,
            fields=fields,
            methods=methods,
            modifiers=modifiers,
            annotations=annotations,
            superclass=superclass,
            interfaces=interfaces,
            metadata={
                "file_path": file_path,
                "imports": imports
            }
        )
    
    def _extract_package(self, source_code: str) -> str:
        """Extract package declaration"""
        match = re.search(r'^\s*package\s+([\w.]+)\s*;', source_code, re.MULTILINE)
        return match.group(1) if match else ""
    
    def _extract_imports(self, source_code: str) -> List[str]:
        """Extract import statements"""
        imports = []
        pattern = r'^\s*import\s+(?:static\s+)?([\w.*]+)\s*;'
        for match in re.finditer(pattern, source_code, re.MULTILINE):
            imports.append(match.group(1))
        return imports
    
    def _extract_class_name(self, source_code: str) -> Optional[str]:
        """Extract class, enum, or interface name from declaration"""
        # Match: public class/enum/interface ClassName or class/enum/interface ClassName
        pattern = r'(?:public\s+|private\s+|protected\s+)?(?:abstract\s+|final\s+)?(class|enum|interface)\s+(\w+)'
        match = re.search(pattern, source_code)
        return match.group(2) if match else None
    
    def _extract_class_modifiers(self, source_code: str, class_name: str) -> List[str]:
        """Extract class/enum/interface modifiers (public, abstract, final, etc.)"""
        modifiers = []
        # Find class/enum/interface declaration line
        pattern = rf'(?:public\s+|private\s+|protected\s+)?(?:abstract\s+|final\s+)?(class|enum|interface)\s+{re.escape(class_name)}'
        match = re.search(pattern, source_code)
        if match:
            decl = match.group(0)
            if 'public' in decl:
                modifiers.append('public')
            if 'private' in decl:
                modifiers.append('private')
            if 'protected' in decl:
                modifiers.append('protected')
            if 'abstract' in decl:
                modifiers.append('abstract')
            if 'final' in decl:
                modifiers.append('final')
        return modifiers
    
    def _extract_class_annotations(self, source_code: str, class_name: str) -> List[str]:
        """Extract class-level annotations"""
        annotations = []
        # Find annotations before class declaration
        pattern = rf'(@\w+(?:\([^)]*\))?\s+)*(?:public\s+|private\s+|protected\s+)?(?:abstract\s+|final\s+)?class\s+{re.escape(class_name)}'
        match = re.search(pattern, source_code)
        if match:
            # Extract all @ annotations
            ann_matches = re.findall(r'@\w+(?:\([^)]*\))?', match.group(0))
            annotations.extend(ann_matches)
        return annotations
    
    def _extract_inheritance(self, source_code: str, class_name: str) -> Tuple[Optional[str], List[str]]:
        """Extract superclass and interfaces"""
        superclass = None
        interfaces = []
        
        # Find extends/implements clause
        pattern = rf'class\s+{re.escape(class_name)}\s+(?:extends\s+(\w+))?(?:\s+implements\s+([\w\s,]+))?'
        match = re.search(pattern, source_code)
        if match:
            if match.group(1):
                superclass = match.group(1)
            if match.group(2):
                # Split interfaces by comma
                interface_list = [i.strip() for i in match.group(2).split(',')]
                interfaces.extend(interface_list)
        
        return superclass, interfaces
    
    def _extract_fields(self, source_code: str, class_name: str) -> List[JavaIRField]:
        """Extract class fields"""
        fields = []
        
        # Find field declarations (simplified - looks for type name; pattern)
        # Pattern: [modifiers] type fieldName [= value];
        field_pattern = r'(?:@\w+(?:\([^)]*\))?\s+)*(?:public|private|protected|static|final|\s)*\s*(\w+(?:<[^>]+>)?(?:\[\])*)\s+(\w+)\s*(?:=\s*[^;]+)?;'
        
        # More robust: find field declarations between class { and }
        class_body = self._extract_class_body(source_code, class_name)
        if not class_body:
            return fields
        
        for match in re.finditer(field_pattern, class_body):
            field_type = match.group(1)
            field_name = match.group(2)
            
            # Extract modifiers and annotations from full match
            full_match = match.group(0)
            modifiers = []
            if 'public' in full_match:
                modifiers.append('public')
            if 'private' in full_match:
                modifiers.append('private')
            if 'protected' in full_match:
                modifiers.append('protected')
            if 'static' in full_match:
                modifiers.append('static')
            if 'final' in full_match:
                modifiers.append('final')
            
            annotations = re.findall(r'@\w+(?:\([^)]*\))?', full_match)
            
            # Determine IR type
            ir_type = self._infer_java_type(field_type)
            
            # Check if array
            is_array = '[]' in field_type
            array_dimensions = field_type.count('[]')
            
            # Extract generic types
            generic_types = []
            if '<' in field_type:
                generic_match = re.search(r'<([^>]+)>', field_type)
                if generic_match:
                    generic_types = [t.strip() for t in generic_match.group(1).split(',')]
            
            field = JavaIRField(
                name=field_name,
                type=field_type,
                ir_type=ir_type,
                modifiers=modifiers,
                annotations=annotations,
                is_array=is_array,
                array_dimensions=array_dimensions,
                generic_types=generic_types
            )
            fields.append(field)
        
        return fields
    
    def _extract_methods(self, source_code: str, class_name: str) -> List[JavaIRMethod]:
        """Extract class methods"""
        methods = []
        
        class_body = self._extract_class_body(source_code, class_name)
        if not class_body:
            return methods
        
        # Pattern: [modifiers] returnType methodName(params) { ... }
        # More complex pattern to handle method signatures
        method_pattern = r'(?:@\w+(?:\([^)]*\))?\s+)*(?:public|private|protected|static|final|abstract|\s)*\s*(\w+(?:<[^>]+>)?(?:\[\])*)\s+(\w+)\s*\(([^)]*)\)\s*(?:throws\s+[\w\s,]+)?\s*\{'
        
        for match in re.finditer(method_pattern, class_body):
            return_type = match.group(1)
            method_name = match.group(2)
            params_str = match.group(3)
            
            # Extract modifiers
            full_match = match.group(0)
            modifiers = []
            if 'public' in full_match:
                modifiers.append('public')
            if 'private' in full_match:
                modifiers.append('private')
            if 'protected' in full_match:
                modifiers.append('protected')
            if 'static' in full_match:
                modifiers.append('static')
            if 'final' in full_match:
                modifiers.append('final')
            if 'abstract' in full_match:
                modifiers.append('abstract')
            
            # Extract annotations
            annotations = re.findall(r'@\w+(?:\([^)]*\))?', full_match)
            
            # Extract parameters
            parameters = self._parse_parameters(params_str)
            
            # Extract exceptions
            exceptions = []
            throws_match = re.search(r'throws\s+([\w\s,]+)', full_match)
            if throws_match:
                exceptions = [e.strip() for e in throws_match.group(1).split(',')]
            
            # Extract method body statements (simplified)
            statements = self._extract_method_statements(class_body, method_name)
            
            method = JavaIRMethod(
                name=method_name,
                return_type=return_type,
                return_ir_type=self._infer_java_type(return_type),
                parameters=parameters,
                modifiers=modifiers,
                annotations=annotations,
                statements=statements,
                exceptions=exceptions
            )
            methods.append(method)
        
        return methods
    
    def _extract_class_body(self, source_code: str, class_name: str) -> Optional[str]:
        """Extract class body content between { and }"""
        # Find class declaration and extract body
        pattern = rf'class\s+{re.escape(class_name)}[^{{]*\{{'
        match = re.search(pattern, source_code)
        if not match:
            return None
        
        start_pos = match.end() - 1  # Position of opening {
        
        # Find matching closing brace
        brace_count = 0
        pos = start_pos
        while pos < len(source_code):
            if source_code[pos] == '{':
                brace_count += 1
            elif source_code[pos] == '}':
                brace_count -= 1
                if brace_count == 0:
                    return source_code[start_pos + 1:pos]
            pos += 1
        
        return None
    
    def _parse_parameters(self, params_str: str) -> List[JavaIRParameter]:
        """Parse method parameters"""
        parameters = []
        if not params_str.strip():
            return parameters
        
        # Split by comma, but handle generics
        param_parts = []
        current = ""
        depth = 0
        for char in params_str:
            if char == '<':
                depth += 1
            elif char == '>':
                depth -= 1
            elif char == ',' and depth == 0:
                param_parts.append(current.strip())
                current = ""
                continue
            current += char
        if current.strip():
            param_parts.append(current.strip())
        
        for param_str in param_parts:
            param_str = param_str.strip()
            if not param_str:
                continue
            
            # Pattern: [@Annotation] [final] type name
            param_match = re.match(r'(?:@\w+(?:\([^)]*\))?\s+)*(?:final\s+)?(\w+(?:<[^>]+>)?(?:\[\])*)\s+(\w+)', param_str)
            if param_match:
                param_type = param_match.group(1)
                param_name = param_match.group(2)
                
                annotations = re.findall(r'@\w+(?:\([^)]*\))?', param_str)
                is_final = 'final' in param_str
                
                param = JavaIRParameter(
                    name=param_name,
                    type=param_type,
                    ir_type=self._infer_java_type(param_type),
                    annotations=annotations,
                    is_final=is_final
                )
                parameters.append(param)
        
        return parameters
    
    def _extract_method_statements(self, class_body: str, method_name: str) -> List[JavaIRStatement]:
        """Extract statements from method body (simplified)"""
        statements = []
        
        # Find method body
        pattern = rf'(?:public|private|protected|static|final|abstract|\s)*\s*\w+\s+{re.escape(method_name)}\s*\([^)]*\)\s*(?:throws\s+[\w\s,]+)?\s*\{{'
        match = re.search(pattern, class_body)
        if not match:
            return statements
        
        # Extract method body
        start_pos = match.end() - 1
        brace_count = 0
        pos = start_pos
        method_body = ""
        while pos < len(class_body):
            if class_body[pos] == '{':
                brace_count += 1
            elif class_body[pos] == '}':
                brace_count -= 1
                if brace_count == 0:
                    method_body = class_body[start_pos + 1:pos]
                    break
            pos += 1
        
        if not method_body:
            return statements
        
        # Extract basic statements (simplified)
        lines = method_body.split('\n')
        line_num = 0
        for line in lines:
            line_num += 1
            line = line.strip()
            if not line or line.startswith('//'):
                continue
            
            # Detect statement types
            if re.match(r'if\s*\(', line):
                statements.append(JavaIRStatement(
                    stype="IF",
                    data={"condition": line},
                    line_number=line_num
                ))
            elif re.match(r'for\s*\(', line) or re.match(r'while\s*\(', line):
                statements.append(JavaIRStatement(
                    stype="LOOP",
                    data={"loop_type": "for" if "for" in line else "while", "condition": line},
                    line_number=line_num
                ))
            elif re.match(r'return\s+', line):
                statements.append(JavaIRStatement(
                    stype="RETURN",
                    data={"value": line},
                    line_number=line_num
                ))
            elif '=' in line and not line.startswith('//'):
                statements.append(JavaIRStatement(
                    stype="ASSIGNMENT",
                    data={"assignment": line},
                    line_number=line_num
                ))
            elif re.search(r'\w+\s*\([^)]*\)', line) and not line.startswith('//'):
                statements.append(JavaIRStatement(
                    stype="METHOD_CALL",
                    data={"call": line},
                    line_number=line_num
                ))
        
        return statements
    
    def _infer_java_type(self, java_type: str) -> JavaIRFieldType:
        """Infer JavaIRFieldType from Java type name"""
        java_type = java_type.strip()
        
        # Remove array brackets and generics for type checking
        base_type = re.sub(r'\[\]', '', java_type)
        base_type = re.sub(r'<.*>', '', base_type)
        base_type = base_type.strip()
        
        # String types
        if base_type in ['String', 'CharSequence']:
            return JavaIRFieldType.STRING
        
        # Integer types
        if base_type in ['int', 'Integer', 'long', 'Long', 'short', 'Short', 'byte', 'Byte']:
            return JavaIRFieldType.INTEGER
        
        # Decimal types
        if base_type in ['BigDecimal', 'double', 'Double', 'float', 'Float']:
            return JavaIRFieldType.DECIMAL
        
        # Boolean
        if base_type in ['boolean', 'Boolean']:
            return JavaIRFieldType.BOOLEAN
        
        # Date/Time types
        if 'Date' in base_type or 'LocalDate' in base_type:
            return JavaIRFieldType.DATE
        if 'Time' in base_type or 'LocalTime' in base_type:
            return JavaIRFieldType.TIME
        if 'DateTime' in base_type or 'ZonedDateTime' in base_type:
            return JavaIRFieldType.DATETIME
        
        # Binary types
        if 'byte[]' in java_type or 'ByteBuffer' in base_type:
            return JavaIRFieldType.BINARY
        
        # Collection types
        if base_type in ['List', 'Set', 'Map', 'Collection']:
            return JavaIRFieldType.COLLECTION
        
        # Object types (custom classes)
        if base_type and base_type[0].isupper():
            return JavaIRFieldType.OBJECT
        
        return JavaIRFieldType.UNKNOWN
    
    def _has_main_method(self, java_class: JavaIRClass) -> bool:
        """Check if class has main method"""
        for method in java_class.methods:
            if (method.name == 'main' and 
                'static' in method.modifiers and 
                'public' in method.modifiers and
                method.return_type == 'void' and
                len(method.parameters) == 1 and
                method.parameters[0].type == 'String[]'):
                return True
        return False
    
    def _build_dependency_graph(
        self, 
        classes: List[JavaIRClass],
        imports: List[str]
    ) -> JavaDependencyGraph:
        """Build dependency graph from classes"""
        dep_graph = JavaDependencyGraph()
        
        # Add all classes
        for cls in classes:
            class_name = f"{cls.package}.{cls.name}" if cls.package else cls.name
            dep_graph.classes.append(class_name)
            dep_graph.packages.append(cls.package) if cls.package else None
        
        # Deduplicate packages
        dep_graph.packages = list(set(dep_graph.packages))
        
        # Build calls graph (method calls within classes)
        for cls in classes:
            class_name = f"{cls.package}.{cls.name}" if cls.package else cls.name
            called_methods = []
            
            for method in cls.methods:
                for stmt in method.statements:
                    if stmt.stype == "METHOD_CALL":
                        # Extract method name from call
                        call_data = stmt.data.get("call", "")
                        method_match = re.search(r'(\w+)\s*\(', call_data)
                        if method_match:
                            called_methods.append(method_match.group(1))
            
            if called_methods:
                dep_graph.calls[class_name] = list(set(called_methods))
        
        # Build dependencies from imports
        for cls in classes:
            class_name = f"{cls.package}.{cls.name}" if cls.package else cls.name
            class_imports = cls.metadata.get("imports", [])
            dep_graph.dependencies[class_name] = class_imports
        
        # Build inheritance graph
        for cls in classes:
            class_name = f"{cls.package}.{cls.name}" if cls.package else cls.name
            inheritance = []
            if cls.superclass:
                inheritance.append(cls.superclass)
            inheritance.extend(cls.interfaces)
            if inheritance:
                dep_graph.inheritance[class_name] = inheritance
        
        return dep_graph


def build_java_ir_from_files(
    java_files: Dict[str, str],
    conversion_id: Optional[str] = None
) -> Tuple[JavaIRProgram, JavaDependencyGraph, List[Dict[str, Any]]]:
    """
    Build Java IR and dependency graph from Java source files.
    
    Args:
        java_files: Dictionary mapping file paths to Java source code
        conversion_id: Optional conversion ID for metadata
        
    Returns:
        Tuple of (JavaIRProgram, JavaDependencyGraph, parse_errors)
        
    Raises:
        JavaParseError: If parsing fails critically
    """
    builder = JavaIrBuilder()
    
    try:
        ir_program, dep_graph = builder.build_from_files(java_files, conversion_id)
        errors = [e.to_dict() for e in builder.errors]
        return ir_program, dep_graph, errors
    except JavaParseError as e:
        # Re-raise with full error context
        errors = [e.to_dict()] + [err.to_dict() for err in builder.errors]
        raise


def save_java_ir_and_dependency_graph(
    ir_program: JavaIRProgram,
    dep_graph: JavaDependencyGraph,
    output_dir: Path,
    conversion_id: Optional[str] = None
) -> Dict[str, str]:
    """
    Save Java IR and dependency graph to JSON files.
    
    Args:
        ir_program: JavaIRProgram instance
        dep_graph: JavaDependencyGraph instance
        output_dir: Directory to save files (should be conversion_id subdirectory)
        conversion_id: Optional conversion ID for metadata
        
    Returns:
        Dictionary mapping file type to file path
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Convert to dict
    ir_dict = asdict(ir_program)
    dep_dict = asdict(dep_graph)
    
    # Add conversion_id to metadata if provided
    if conversion_id:
        if 'metadata' not in ir_dict:
            ir_dict['metadata'] = {}
        ir_dict['metadata']['conversion_id'] = conversion_id
        
        if 'metadata' not in dep_dict:
            dep_dict['metadata'] = {}
        dep_dict['metadata']['conversion_id'] = conversion_id
    
    # Save IR (use simple filename since output_dir already includes conversion_id)
    ir_path = output_dir / "java_ir.json"
    with open(ir_path, 'w', encoding='utf-8') as f:
        json.dump(ir_dict, f, indent=2, ensure_ascii=False)
    
    # Save dependency graph
    dep_path = output_dir / "java_dependency_graph.json"
    with open(dep_path, 'w', encoding='utf-8') as f:
        json.dump(dep_dict, f, indent=2, ensure_ascii=False)
    
    return {
        "java_ir": str(ir_path),
        "java_dependency_graph": str(dep_path)
    }

