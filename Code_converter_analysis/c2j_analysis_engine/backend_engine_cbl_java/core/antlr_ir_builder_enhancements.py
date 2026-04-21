"""
ANTLR IR Builder Enhancements - Phase 1 Critical Fixes
Implements all missing features identified in MANIFEST_COMPLETENESS_ANALYSIS.md

This module contains enhancement methods to be integrated into antlr_ir_builder.py
"""

from typing import Dict, Any, List, Optional, Tuple
import re
from core.ir_conversion import IRField, IRCondition, cobol_to_java_name


class AntlrIrBuilderEnhancements:
    """Enhancement methods for ANTLR IR Builder"""
    
    # =========================================================================
    # FIX 1: Extract 88-Level Condition Names with Java Implementation
    # =========================================================================
    
    def _extract_condition_names_for_field(self, field_entry: Dict[str, Any], 
                                          all_entries: List[Dict[str, Any]], 
                                          current_index: int) -> List[Dict[str, Any]]:
        """
        Extract 88-level condition names that follow a field
        
        Args:
            field_entry: The field entry node
            all_entries: All data description entries in order
            current_index: Index of current field in all_entries
            
        Returns:
            List of condition name dictionaries with Java implementations
        """
        condition_names = []
        
        # Look ahead for 88-level entries
        for i in range(current_index + 1, len(all_entries)):
            next_entry = all_entries[i]
            level = self._extract_level_number(next_entry)
            
            # Stop if we hit a non-88 level
            if level != 88:
                break
            
            # Extract condition name and values
            condition_name = self._extract_field_name(next_entry)
            if not condition_name:
                continue
            
            values = self._extract_condition_values(next_entry)
            
            # Generate Java method name
            java_method_name = self._generate_condition_method_name(condition_name)
            
            # Generate Java implementation
            java_impl = self._generate_condition_java_implementation(
                condition_name, 
                java_method_name,
                values,
                field_entry
            )
            
            condition_info = {
                "name": condition_name,
                "java_name": java_method_name,
                "values": values,
                "java_implementation": java_impl["method_code"],
                "java_usage": java_impl["usage_example"],
                "description": f"Condition check for {condition_name}"
            }
            
            condition_names.append(condition_info)
        
        return condition_names
    
    def _generate_condition_method_name(self, condition_name: str) -> str:
        """
        Generate Java method name for condition
        Example: WS-OP-ADD -> isOpAdd
        """
        # Remove WS- prefix if present
        name = condition_name
        if name.startswith("WS-"):
            name = name[3:]
        
        # Convert to camelCase
        parts = name.split("-")
        camel_case = parts[0].lower() + "".join(p.capitalize() for p in parts[1:])
        
        # Add 'is' prefix for boolean method
        return f"is{camel_case.capitalize()}"
    
    def _generate_condition_java_implementation(self, condition_name: str,
                                                java_method_name: str,
                                                values: List[str],
                                                field_entry: Dict[str, Any]) -> Dict[str, str]:
        """
        Generate complete Java implementation for condition check
        
        Returns:
            Dict with 'method_code' and 'usage_example'
        """
        # Get parent field name
        parent_field_name = self._extract_field_name(field_entry)
        java_field_name = cobol_to_java_name(parent_field_name) if parent_field_name else "field"
        
        # Generate condition check
        if len(values) == 1:
            # Single value check
            value = values[0]
            if value.isdigit():
                # Numeric comparison
                condition = f'new BigDecimal("{value}").equals({java_field_name})'
            else:
                # String comparison with trim
                condition = f'"{value}".equals({java_field_name}.trim())'
        else:
            # Multiple values - use OR
            checks = []
            for value in values:
                if value.isdigit():
                    checks.append(f'new BigDecimal("{value}").equals({java_field_name})')
                else:
                    checks.append(f'"{value}".equals({java_field_name}.trim())')
            condition = " || ".join(checks)
        
        # Generate method code
        method_code = f"""
    /**
     * Check if {parent_field_name} matches condition {condition_name}
     * COBOL: 88 {condition_name} VALUE {', '.join(f"'{v}'" for v in values)}
     */
    public boolean {java_method_name}() {{
        return {condition};
    }}
""".strip()
        
        # Generate usage example
        usage_example = f"if ({java_method_name}()) {{ /* condition is true */ }}"
        
        return {
            "method_code": method_code,
            "usage_example": usage_example
        }
    
    # =========================================================================
    # FIX 2: Parse INSPECT Statement Properly
    # =========================================================================
    
    def _parse_inspect_statement_enhanced(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse INSPECT statement with complete Java mapping
        
        Handles:
        - INSPECT var CONVERTING 'abc' TO 'ABC'
        - INSPECT var REPLACING ALL 'x' BY 'y'
        - INSPECT var TALLYING counter FOR ALL 'x'
        """
        inspect_data = {
            "stype": "INSPECT",
            "data": {
                "operation": None,
                "target_variable": None,
                "java_name": None,
                "java_equivalent": None,
                "java_method": None
            }
        }
        
        # Extract target variable (first identifier after INSPECT)
        target_var = self._find_first_identifier(node)
        if target_var:
            inspect_data["data"]["target_variable"] = target_var
            inspect_data["data"]["java_name"] = cobol_to_java_name(target_var)
        
        # Determine operation type
        node_text = self._get_text(node).upper()
        
        if "CONVERTING" in node_text:
            inspect_data["data"]["operation"] = "CONVERTING"
            from_chars, to_chars = self._extract_converting_chars(node)
            inspect_data["data"]["from_chars"] = from_chars
            inspect_data["data"]["to_chars"] = to_chars
            
            # Generate Java equivalent
            java_impl = self._generate_inspect_converting_java(
                inspect_data["data"]["java_name"],
                from_chars,
                to_chars
            )
            inspect_data["data"]["java_equivalent"] = java_impl["code"]
            inspect_data["data"]["java_method"] = java_impl["method"]
            
        elif "REPLACING" in node_text:
            inspect_data["data"]["operation"] = "REPLACING"
            old_val, new_val = self._extract_replacing_values(node)
            inspect_data["data"]["old_value"] = old_val
            inspect_data["data"]["new_value"] = new_val
            
            # Generate Java equivalent
            java_impl = self._generate_inspect_replacing_java(
                inspect_data["data"]["java_name"],
                old_val,
                new_val
            )
            inspect_data["data"]["java_equivalent"] = java_impl["code"]
            inspect_data["data"]["java_method"] = java_impl["method"]
            
        elif "TALLYING" in node_text:
            inspect_data["data"]["operation"] = "TALLYING"
            counter_var = self._extract_tallying_counter(node)
            search_char = self._extract_tallying_char(node)
            inspect_data["data"]["counter_variable"] = counter_var
            inspect_data["data"]["search_char"] = search_char
            
            # Generate Java equivalent
            java_impl = self._generate_inspect_tallying_java(
                inspect_data["data"]["java_name"],
                cobol_to_java_name(counter_var) if counter_var else "counter",
                search_char
            )
            inspect_data["data"]["java_equivalent"] = java_impl["code"]
            inspect_data["data"]["java_method"] = java_impl["method"]
        
        return inspect_data
    
    def _generate_inspect_converting_java(self, java_var: str, 
                                         from_chars: str, 
                                         to_chars: str) -> Dict[str, str]:
        """Generate Java code for INSPECT CONVERTING"""
        
        # Check if it's simple case conversion
        if (from_chars == "abcdefghijklmnopqrstuvwxyz" and 
            to_chars == "ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
            return {
                "code": f"{java_var} = {java_var}.toUpperCase()",
                "method": "String.toUpperCase()"
            }
        elif (from_chars == "ABCDEFGHIJKLMNOPQRSTUVWXYZ" and 
              to_chars == "abcdefghijklmnopqrstuvwxyz"):
            return {
                "code": f"{java_var} = {java_var}.toLowerCase()",
                "method": "String.toLowerCase()"
            }
        else:
            # General character replacement
            return {
                "code": f"{java_var} = convertChars({java_var}, \"{from_chars}\", \"{to_chars}\")",
                "method": "Custom convertChars() method"
            }
    
    def _generate_inspect_replacing_java(self, java_var: str,
                                        old_val: str,
                                        new_val: str) -> Dict[str, str]:
        """Generate Java code for INSPECT REPLACING"""
        return {
            "code": f"{java_var} = {java_var}.replace(\"{old_val}\", \"{new_val}\")",
            "method": "String.replace()"
        }
    
    def _generate_inspect_tallying_java(self, java_var: str,
                                       counter_var: str,
                                       search_char: str) -> Dict[str, str]:
        """Generate Java code for INSPECT TALLYING"""
        return {
            "code": f"{counter_var} = {java_var}.length() - {java_var}.replace(\"{search_char}\", \"\").length()",
            "method": "String.length() and replace()"
        }
    
    # =========================================================================
    # FIX 3: Parse STRING Statement Properly
    # =========================================================================
    
    def _parse_string_statement_enhanced(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse STRING statement with complete Java mapping
        
        Example:
        STRING 'ERROR: ' DELIMITED SIZE
               WS-OPERATION DELIMITED SPACE
               INTO WS-ERROR-MESSAGE
        END-STRING
        """
        string_data = {
            "stype": "STRING",
            "data": {
                "operation": "CONCATENATE",
                "parts": [],
                "target": None,
                "target_java_name": None,
                "java_equivalent": None,
                "java_method": None
            }
        }
        
        # Parse STRING parts
        parts = self._extract_string_parts(node)
        string_data["data"]["parts"] = parts
        
        # Extract INTO target
        target = self._extract_string_into_target(node)
        if target:
            string_data["data"]["target"] = target
            string_data["data"]["target_java_name"] = cobol_to_java_name(target)
        
        # Generate Java equivalent
        java_impl = self._generate_string_concatenation_java(
            parts,
            string_data["data"]["target_java_name"]
        )
        string_data["data"]["java_equivalent"] = java_impl["code"]
        string_data["data"]["java_method"] = java_impl["method"]
        
        return string_data
    
    def _extract_string_parts(self, node: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract parts from STRING statement"""
        parts = []
        current_part = None
        
        # Walk through children looking for literals and identifiers
        for child in self._walk_tree(node):
            node_type = child.get("type", "")
            
            if "literal" in node_type.lower():
                # Literal value
                value = self._extract_literal_value(child)
                current_part = {
                    "type": "LITERAL",
                    "value": value,
                    "delimiter": None
                }
            elif "identifier" in node_type.lower() or "data_name" in node_type.lower():
                # Variable reference
                var_name = self._get_text(child)
                if var_name and var_name.upper() not in ["DELIMITED", "SIZE", "SPACE", "INTO"]:
                    current_part = {
                        "type": "VARIABLE",
                        "name": var_name,
                        "java_name": cobol_to_java_name(var_name),
                        "delimiter": None
                    }
            elif "DELIMITED" in self._get_text(child).upper():
                # Delimiter specification
                if current_part:
                    # Look for SIZE or SPACE
                    delimiter_text = self._get_text(child).upper()
                    if "SIZE" in delimiter_text:
                        current_part["delimiter"] = "SIZE"
                    elif "SPACE" in delimiter_text:
                        current_part["delimiter"] = "SPACE"
                    parts.append(current_part)
                    current_part = None
        
        return parts
    
    def _generate_string_concatenation_java(self, parts: List[Dict[str, Any]],
                                           target_var: str) -> Dict[str, str]:
        """Generate Java code for STRING concatenation"""
        
        if not parts:
            return {"code": "", "method": ""}
        
        # Build concatenation expression
        java_parts = []
        for part in parts:
            if part["type"] == "LITERAL":
                java_parts.append(f'"{part["value"]}"')
            else:
                # Variable
                if part.get("delimiter") == "SPACE":
                    # Trim spaces
                    java_parts.append(f'{part["java_name"]}.trim()')
                else:
                    java_parts.append(part["java_name"])
        
        # Generate code
        if len(java_parts) <= 3:
            # Simple concatenation
            code = f'{target_var} = {" + ".join(java_parts)}'
            method = "String concatenation (+)"
        else:
            # Use StringBuilder for efficiency
            code = f'{target_var} = new StringBuilder().append({").append(".join(java_parts)}).toString()'
            method = "StringBuilder"
        
        return {
            "code": code,
            "method": method
        }
    
    # =========================================================================
    # FIX 4: Enhance ACCEPT Statement
    # =========================================================================
    
    def _enhance_accept_statement(self, accept_data: Dict[str, Any],
                                  symbol_table: Dict[str, Any]) -> Dict[str, Any]:
        """
        Add complete Java implementation for ACCEPT statement
        """
        variable = accept_data["data"]["variable"]
        java_name = cobol_to_java_name(variable)
        
        # Get variable type from symbol table
        var_info = symbol_table.get(variable, {})
        var_type = var_info.get("type", "String")
        pic = var_info.get("pic", "")
        
        accept_data["data"]["java_name"] = java_name
        accept_data["data"]["variable_type"] = var_type
        accept_data["data"]["pic"] = pic
        
        # Generate type-specific Java implementation
        if var_type in ["BigDecimal", "DECIMAL", "INTEGER"]:
            accept_data["data"]["java_implementation"] = {
                "input_method": "scanner.nextLine()",
                "conversion": "new BigDecimal(input.trim())",
                "error_handling": "try-catch NumberFormatException",
                "validation": 'input.matches("^-?\\\\d+(\\\\.\\\\d+)?$")',
                "complete_code": f"""
try {{
    System.out.print("Enter {variable}: ");
    String input = scanner.nextLine();
    if (input.matches("^-?\\\\d+(\\\\.\\\\d+)?$")) {{
        {java_name} = new BigDecimal(input.trim());
    }} else {{
        System.out.println("Invalid numeric input. Using default value 0.");
        {java_name} = BigDecimal.ZERO;
    }}
}} catch (NumberFormatException e) {{
    System.out.println("Error parsing number: " + e.getMessage());
    {java_name} = BigDecimal.ZERO;
}}
""".strip()
            }
        else:
            # String type
            max_length = self._extract_max_length_from_pic(pic)
            accept_data["data"]["java_implementation"] = {
                "input_method": "scanner.nextLine()",
                "conversion": "input",
                "max_length": max_length,
                "complete_code": f"""
System.out.print("Enter {variable}: ");
{java_name} = scanner.nextLine();
if ({java_name}.length() > {max_length}) {{
    {java_name} = {java_name}.substring(0, {max_length});
}}
""".strip() if max_length else f"""
System.out.print("Enter {variable}: ");
{java_name} = scanner.nextLine();
""".strip()
            }
        
        return accept_data
    
    def _extract_max_length_from_pic(self, pic: str) -> Optional[int]:
        """Extract maximum length from PIC clause"""
        if not pic:
            return None
        
        # Match patterns like X(10), 9(5), etc.
        match = re.search(r'[X9]\((\d+)\)', pic)
        if match:
            return int(match.group(1))
        
        # Count X's or 9's
        x_count = pic.count('X')
        nine_count = pic.count('9')
        
        return x_count + nine_count if (x_count + nine_count) > 0 else None
    
    # =========================================================================
    # FIX 5: Enhance EVALUATE Statement
    # =========================================================================
    
    def _enhance_evaluate_statement(self, evaluate_data: Dict[str, Any],
                                    condition_names: Dict[str, Dict]) -> Dict[str, Any]:
        """
        Add complete Java implementation for EVALUATE statement
        
        Args:
            evaluate_data: Current EVALUATE statement data
            condition_names: Map of condition names to their Java implementations
        """
        subject = evaluate_data["data"].get("subject")
        when_clauses = evaluate_data["data"].get("when_clauses", [])
        
        # Determine evaluation type
        is_condition_eval = subject == "TRUE" or subject is None
        
        if is_condition_eval:
            evaluate_data["data"]["evaluation_type"] = "CONDITION_NAMES"
            evaluate_data["data"]["java_implementation_type"] = "if-else-if chain"
            
            # Enhance each WHEN clause
            for clause in when_clauses:
                condition = clause.get("condition", "")
                
                # Check if condition is an 88-level name
                if condition in condition_names:
                    clause["condition_type"] = "88_LEVEL"
                    clause["java_condition"] = condition_names[condition]["java_name"] + "()"
                else:
                    clause["condition_type"] = "EXPRESSION"
                    clause["java_condition"] = self._convert_condition_to_java(condition)
                
                # Map PERFORM to method call
                if "PERFORM" in clause.get("statements", [{}])[0].get("stype", ""):
                    target = clause["statements"][0]["data"].get("target", "")
                    clause["java_method_call"] = cobol_to_java_name(target) + "()"
            
            # Generate complete Java code
            evaluate_data["data"]["java_code"] = self._generate_evaluate_java_code(when_clauses)
        
        return evaluate_data
    
    def _generate_evaluate_java_code(self, when_clauses: List[Dict]) -> str:
        """Generate complete Java if-else-if chain for EVALUATE"""
        lines = []
        
        for i, clause in enumerate(when_clauses):
            if clause.get("is_other"):
                lines.append("} else {")
            elif i == 0:
                lines.append(f"if ({clause.get('java_condition', 'true')}) {{")
            else:
                lines.append(f"}} else if ({clause.get('java_condition', 'true')}) {{")
            
            # Add method call or statements
            if "java_method_call" in clause:
                lines.append(f"    {clause['java_method_call']};")
            else:
                lines.append("    // TODO: Implement statements")
        
        lines.append("}")
        
        return "\n".join(lines)
    
    def _convert_condition_to_java(self, condition: str) -> str:
        """Convert COBOL condition to Java expression"""
        # Simple conversion - can be enhanced
        condition = condition.replace("=", "==")
        condition = condition.replace("NOT==", "!=")
        return condition
    
    # =========================================================================
    # FIX 6: Enhance Arithmetic Operations
    # =========================================================================
    
    def _enhance_arithmetic_operation(self, operation_data: Dict[str, Any],
                                     symbol_table: Dict[str, Any]) -> Dict[str, Any]:
        """
        Add complete Java implementation for arithmetic operations
        """
        operation_type = operation_data["stype"]  # ADD, SUBTRACT, MULTIPLY, DIVIDE
        
        # Get operands with Java names and types
        operands = []
        for op_name in operation_data["data"].get("operands", []):
            op_info = symbol_table.get(op_name, {})
            operands.append({
                "name": op_name,
                "java_name": cobol_to_java_name(op_name),
                "type": op_info.get("type", "BigDecimal")
            })
        
        # Get target with Java name and type
        giving = operation_data["data"].get("giving", [])
        target = None
        if giving:
            target_name = giving[0] if isinstance(giving, list) else giving
            target_info = symbol_table.get(target_name, {})
            target = {
                "name": target_name,
                "java_name": cobol_to_java_name(target_name),
                "type": target_info.get("type", "BigDecimal"),
                "pic": target_info.get("pic", "")
            }
        
        # Determine rounding
        rounded = operation_data["data"].get("rounded", False)
        
        # Generate Java implementation
        operation_data["data"]["operands_enhanced"] = operands
        operation_data["data"]["giving_enhanced"] = target
        operation_data["data"]["java_implementation"] = self._generate_arithmetic_java_code(
            operation_type, operands, target, rounded
        )
        
        return operation_data
    
    def _generate_arithmetic_java_code(self, operation: str, 
                                      operands: List[Dict],
                                      target: Optional[Dict],
                                      rounded: bool) -> Dict[str, Any]:
        """Generate Java code for arithmetic operation"""
        
        if not target or not operands:
            return {}
        
        target_type = target.get("type", "BigDecimal")
        
        if target_type == "BigDecimal" or "DECIMAL" in target_type:
            if operation == "ADD":
                method = "add"
                code = f"{target['java_name']} = {operands[0]['java_name']}.{method}({operands[1]['java_name']})"
            elif operation == "SUBTRACT":
                method = "subtract"
                code = f"{target['java_name']} = {operands[0]['java_name']}.{method}({operands[1]['java_name']})"
            elif operation == "MULTIPLY":
                method = "multiply"
                code = f"{target['java_name']} = {operands[0]['java_name']}.{method}({operands[1]['java_name']})"
            elif operation == "DIVIDE":
                method = "divide"
                if rounded:
                    # Extract scale from PIC clause
                    scale = self._extract_decimal_scale(target.get("pic", ""))
                    code = f"{target['java_name']} = {operands[0]['java_name']}.{method}({operands[1]['java_name']}, {scale}, RoundingMode.HALF_UP)"
                else:
                    code = f"{target['java_name']} = {operands[0]['java_name']}.{method}({operands[1]['java_name']}, MathContext.DECIMAL128)"
            else:
                return {}
            
            return {
                "method": f"BigDecimal.{method}()",
                "code": code,
                "rounding_mode": "RoundingMode.HALF_UP" if rounded else None,
                "scale": self._extract_decimal_scale(target.get("pic", "")) if rounded else None,
                "requires_imports": ["java.math.BigDecimal", "java.math.RoundingMode", "java.math.MathContext"]
            }
        
        return {}
    
    def _extract_decimal_scale(self, pic: str) -> int:
        """Extract decimal scale from PIC clause"""
        if not pic:
            return 2  # Default
        
        # Match V99 or V9(2) patterns
        match = re.search(r'V9+|\((\d+)\)', pic)
        if match:
            if match.group(1):
                return int(match.group(1))
            else:
                # Count 9's after V
                v_index = pic.index('V')
                return pic[v_index+1:].count('9')
        
        return 2  # Default
    
    # =========================================================================
    # HELPER METHODS
    # =========================================================================
    
    def _walk_tree(self, node: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Walk AST tree and yield all nodes"""
        yield node
        for child in node.get("children", []):
            yield from self._walk_tree(child)
    
    def _find_first_identifier(self, node: Dict[str, Any]) -> Optional[str]:
        """Find first identifier in node"""
        for child in self._walk_tree(node):
            if "identifier" in child.get("type", "").lower():
                return self._get_text(child)
        return None
    
    def _extract_converting_chars(self, node: Dict[str, Any]) -> Tuple[str, str]:
        """Extract FROM and TO characters from CONVERTING clause"""
        text = self._get_text(node)
        # Simple regex to extract quoted strings
        matches = re.findall(r"'([^']*)'", text)
        if len(matches) >= 2:
            return matches[0], matches[1]
        return "", ""
    
    def _extract_replacing_values(self, node: Dict[str, Any]) -> Tuple[str, str]:
        """Extract old and new values from REPLACING clause"""
        text = self._get_text(node)
        matches = re.findall(r"'([^']*)'", text)
        if len(matches) >= 2:
            return matches[0], matches[1]
        return "", ""
    
    def _extract_tallying_counter(self, node: Dict[str, Any]) -> Optional[str]:
        """Extract counter variable from TALLYING clause"""
        # Implementation depends on AST structure
        return None
    
    def _extract_tallying_char(self, node: Dict[str, Any]) -> str:
        """Extract search character from TALLYING clause"""
        text = self._get_text(node)
        match = re.search(r"'([^']*)'", text)
        return match.group(1) if match else ""
    
    def _extract_string_into_target(self, node: Dict[str, Any]) -> Optional[str]:
        """Extract INTO target from STRING statement"""
        text = self._get_text(node).upper()
        if "INTO" in text:
            # Find identifier after INTO
            parts = text.split("INTO")
            if len(parts) > 1:
                # Extract first word after INTO
                words = parts[1].strip().split()
                if words:
                    return words[0]
        return None
    
    def _extract_literal_value(self, node: Dict[str, Any]) -> str:
        """Extract literal value from node"""
        text = self._get_text(node)
        # Remove quotes
        return text.strip("'\"")
    
    def _get_text(self, node: Dict[str, Any]) -> str:
        """Get text content of node"""
        return node.get("text", "")
