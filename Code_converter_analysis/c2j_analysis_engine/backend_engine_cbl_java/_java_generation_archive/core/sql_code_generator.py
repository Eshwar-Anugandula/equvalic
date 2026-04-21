"""
SQL Code Generation Templates

Generates Java code patterns for embedded SQL statements, integrating with JPA,
Spring Data, and JDBC patterns for database operations.
"""

from __future__ import annotations
from typing import Dict, Any, List, Optional, Set
from dataclasses import dataclass
import re

from .advanced_ir_models import (
    SqlStatement, SqlStatementType, HostVariable, HostVariableUsage,
    CursorDefinition, TransactionBlock, SqlIR
)


@dataclass
class SqlJavaPattern:
    """Represents a Java code pattern for a SQL statement"""
    sql_type: SqlStatementType
    jpa_template: str
    jdbc_template: str
    required_imports: Set[str]
    spring_annotations: List[str]
    documentation_template: str


class SqlCodeGenerator:
    """Generates Java code patterns for embedded SQL statements"""
    
    def __init__(self, base_package: str = "com.company.cobol"):
        self.base_package = base_package
        self.sql_patterns = self._initialize_sql_patterns()
        self.required_imports = set()
        self.generated_methods = []
        self.use_jpa = True  # Default to JPA, can be configured
    
    def _initialize_sql_patterns(self) -> Dict[SqlStatementType, SqlJavaPattern]:
        """Initialize SQL statement to Java pattern mappings"""
        patterns = {}
        
        # SQL SELECT pattern
        patterns[SqlStatementType.SELECT] = SqlJavaPattern(
            sql_type=SqlStatementType.SELECT,
            jpa_template="""
    /**
     * SQL SELECT converted to JPA query
     * Original SQL: {original_sql}
     * Host variables: {host_variables}
     */
    @Transactional(readOnly = true)
    public {return_type} {method_name}({method_params}) {{
        try {{
            {jpa_query_code}
            return {return_statement};
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            jdbc_template="""
    /**
     * SQL SELECT converted to JDBC PreparedStatement
     * Original SQL: {original_sql}
     * Host variables: {host_variables}
     */
    @Transactional(readOnly = true)
    public {return_type} {method_name}({method_params}) {{
        String sql = "{prepared_sql}";
        try (PreparedStatement stmt = connection.prepareStatement(sql)) {{
            {parameter_binding}
            
            try (ResultSet rs = stmt.executeQuery()) {{
                {result_processing}
                return {return_statement};
            }}
        }} catch (SQLException e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "jakarta.persistence.EntityManager",
                "jakarta.persistence.Query"
            },
            spring_annotations=["@Transactional(readOnly = true)"],
            documentation_template="""
     * Converted from embedded SQL SELECT
     * Original SQL: {original_sql}
     * Host variables: {host_variable_list}
     * Returns: {return_description}"""
        )
        
        return patterns
        
        # SQL INSERT pattern
        patterns[SqlStatementType.INSERT] = SqlJavaPattern(
            sql_type=SqlStatementType.INSERT,
            jpa_template="""
    /**
     * SQL INSERT converted to JPA entity save
     * Original SQL: {original_sql}
     * Host variables: {host_variables}
     */
    @Transactional
    public void {method_name}({method_params}) {{
        try {{
            {entity_class} entity = new {entity_class}();
            {entity_mapping}
            
            entityManager.persist(entity);
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            jdbc_template="""
    /**
     * SQL INSERT converted to JDBC PreparedStatement
     * Original SQL: {original_sql}
     * Host variables: {host_variables}
     */
    @Transactional
    public void {method_name}({method_params}) {{
        String sql = "{prepared_sql}";
        try (PreparedStatement stmt = connection.prepareStatement(sql)) {{
            {parameter_binding}
            
            int rowsAffected = stmt.executeUpdate();
            if (rowsAffected == 0) {{
                throw new SQLException("INSERT failed, no rows affected");
            }}
        }} catch (SQLException e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "jakarta.persistence.EntityManager"
            },
            spring_annotations=["@Transactional"],
            documentation_template="""
     * Converted from embedded SQL INSERT
     * Original SQL: {original_sql}
     * Host variables: {host_variable_list}"""
        )
        
        # SQL UPDATE pattern
        patterns[SqlStatementType.UPDATE] = SqlJavaPattern(
            sql_type=SqlStatementType.UPDATE,
            jpa_template="""
    /**
     * SQL UPDATE converted to JPA entity update
     * Original SQL: {original_sql}
     * Host variables: {host_variables}
     */
    @Transactional
    public int {method_name}({method_params}) {{
        try {{
            Query query = entityManager.createQuery("{jpql_query}");
            {parameter_binding}
            
            return query.executeUpdate();
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            jdbc_template="""
    /**
     * SQL UPDATE converted to JDBC PreparedStatement
     * Original SQL: {original_sql}
     * Host variables: {host_variables}
     */
    @Transactional
    public int {method_name}({method_params}) {{
        String sql = "{prepared_sql}";
        try (PreparedStatement stmt = connection.prepareStatement(sql)) {{
            {parameter_binding}
            
            return stmt.executeUpdate();
        }} catch (SQLException e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "jakarta.persistence.EntityManager",
                "jakarta.persistence.Query"
            },
            spring_annotations=["@Transactional"],
            documentation_template="""
     * Converted from embedded SQL UPDATE
     * Original SQL: {original_sql}
     * Host variables: {host_variable_list}
     * Returns: Number of rows updated"""
        )
        
        return patterns
    
    def generate_sql_service_class(self, sql_ir: SqlIR, class_name: str) -> str:
        """Generate a complete SQL service class from SQL IR"""
        self.required_imports.clear()
        self.generated_methods.clear()
        
        # Add base imports
        self.required_imports.update([
            "org.springframework.stereotype.Service",
            "org.springframework.transaction.annotation.Transactional",
            "org.springframework.beans.factory.annotation.Autowired",
            "jakarta.persistence.EntityManager",
            f"{self.base_package}.exceptions.SqlOperationException"
        ])
        
        # Generate methods for each SQL statement
        for statement in sql_ir.statements:
            method_code = self._generate_sql_method(statement)
            if method_code:
                self.generated_methods.append(method_code)
        
        # Generate cursor methods
        for cursor in sql_ir.cursors:
            cursor_methods = self._generate_cursor_methods(cursor)
            self.generated_methods.extend(cursor_methods)
        
        # Generate class template
        imports_section = self._format_imports()
        methods_section = "\n\n".join(self.generated_methods)
        
        class_template = f"""package {self.base_package}.services;

{imports_section}

/**
 * SQL Service Class
 * Generated from COBOL embedded SQL statements
 * 
 * This service provides Java equivalents for SQL operations using:
 * - JPA/Hibernate for object-relational mapping
 * - Spring Data repositories for common operations
 * - JDBC PreparedStatements for complex queries
 * - Spring Transaction management for SQL transaction boundaries
 */
@Service
@Transactional
public class {class_name} {{

    @Autowired
    private EntityManager entityManager;

    // Repository dependencies
{self._generate_repository_dependencies(sql_ir)}

{methods_section}

    // SQL error handling utilities
{self._generate_sql_error_utilities()}
}}"""
        
        return class_template
    
    def _generate_sql_method(self, statement: SqlStatement) -> Optional[str]:
        """Generate Java method for a single SQL statement"""
        pattern = self.sql_patterns.get(statement.sql_type)
        if not pattern:
            return self._generate_unsupported_sql_method(statement)
        
        # Add pattern imports
        self.required_imports.update(pattern.required_imports)
        
        # Extract parameters for template substitution
        template_params = self._extract_sql_template_parameters(statement)
        
        # Choose JPA or JDBC template based on configuration
        template = pattern.jpa_template if self.use_jpa else pattern.jdbc_template
        
        # Generate method code
        try:
            method_code = template.format(**template_params)
            return method_code
        except KeyError as e:
            return self._generate_fallback_sql_method(statement, f"Missing template parameter: {e}")
    
    def _extract_sql_template_parameters(self, statement: SqlStatement) -> Dict[str, str]:
        """Extract parameters from SQL statement for template substitution"""
        params = {
            "original_sql": statement.sql_text,
            "sql_type": statement.sql_type.value,
            "line_number": str(statement.line_number or 0),
            "method_name": self._generate_method_name(statement),
            "method_params": self._generate_method_parameters(statement),
            "return_type": self._determine_return_type(statement),
            "host_variables": self._format_host_variables(statement.host_variables),
            "host_variable_list": ", ".join(hv.cobol_name for hv in statement.host_variables),
            "error_handling": self._generate_sql_error_handling(statement),
        }
        
        # Add SQL-specific parameters
        if statement.sql_type == SqlStatementType.SELECT:
            params.update({
                "jpa_query_code": self._generate_jpa_query_code(statement),
                "return_statement": self._generate_return_statement(statement),
                "prepared_sql": self._convert_to_prepared_sql(statement.sql_text),
                "parameter_binding": self._generate_parameter_binding(statement),
                "result_processing": self._generate_result_processing(statement),
                "return_description": "Query results mapped to Java objects"
            })
        
        elif statement.sql_type == SqlStatementType.INSERT:
            params.update({
                "entity_class": self._extract_entity_class_name(statement),
                "entity_mapping": self._generate_entity_mapping(statement),
                "prepared_sql": self._convert_to_prepared_sql(statement.sql_text),
                "parameter_binding": self._generate_parameter_binding(statement)
            })
        
        elif statement.sql_type == SqlStatementType.UPDATE:
            params.update({
                "jpql_query": self._convert_to_jpql(statement.sql_text),
                "prepared_sql": self._convert_to_prepared_sql(statement.sql_text),
                "parameter_binding": self._generate_parameter_binding(statement)
            })
        
        return params
    
    def _generate_method_name(self, statement: SqlStatement) -> str:
        """Generate method name for SQL statement"""
        base_name = statement.sql_type.value.lower()
        
        # Try to extract table name from SQL
        table_name = self._extract_table_name(statement.sql_text)
        if table_name:
            return f"{base_name}{self._to_pascal_case(table_name)}"
        else:
            return f"{base_name}Data"
    
    def _extract_table_name(self, sql_text: str) -> Optional[str]:
        """Extract table name from SQL statement"""
        sql_upper = sql_text.upper()
        
        # Simple regex patterns for different SQL types
        patterns = [
            r"FROM\s+([A-Za-z_][A-Za-z0-9_]*)",  # SELECT FROM table
            r"INTO\s+([A-Za-z_][A-Za-z0-9_]*)",  # INSERT INTO table
            r"UPDATE\s+([A-Za-z_][A-Za-z0-9_]*)",  # UPDATE table
            r"DELETE\s+FROM\s+([A-Za-z_][A-Za-z0-9_]*)"  # DELETE FROM table
        ]
        
        for pattern in patterns:
            match = re.search(pattern, sql_upper)
            if match:
                return match.group(1).lower()
        
        return None
    
    def _generate_method_parameters(self, statement: SqlStatement) -> str:
        """Generate method parameters based on host variables"""
        params = []
        
        for hv in statement.host_variables:
            if hv.usage in [HostVariableUsage.INPUT, HostVariableUsage.INPUT_OUTPUT]:
                java_type = self._map_host_variable_type(hv)
                param_name = self._to_camel_case(hv.cobol_name)
                params.append(f"{java_type} {param_name}")
        
        # Add output parameters for OUTPUT host variables
        for hv in statement.host_variables:
            if hv.usage in [HostVariableUsage.OUTPUT, HostVariableUsage.INPUT_OUTPUT]:
                if hv.usage == HostVariableUsage.OUTPUT:  # Only pure output
                    java_type = self._map_host_variable_type(hv)
                    param_name = f"{self._to_camel_case(hv.cobol_name)}Holder"
                    params.append(f"Holder<{java_type}> {param_name}")
        
        return ", ".join(params) if params else ""
    
    def _map_host_variable_type(self, host_variable: HostVariable) -> str:
        """Map COBOL host variable type to Java type"""
        type_mapping = {
            "STRING": "String",
            "DECIMAL": "BigDecimal", 
            "INTEGER": "Integer",
            "BOOLEAN": "Boolean",
            "DATE": "LocalDate",
            "TIME": "LocalTime",
            "DATETIME": "LocalDateTime"
        }
        
        java_type = type_mapping.get(host_variable.cobol_type.value, "Object")
        
        # Handle nullable types
        if host_variable.nullable and java_type in ["Integer", "Boolean"]:
            # Use wrapper types for nullable primitives
            pass  # Already using wrapper types
        
        return java_type
    
    def _determine_return_type(self, statement: SqlStatement) -> str:
        """Determine return type for SQL method"""
        if statement.sql_type == SqlStatementType.SELECT:
            # Check if single row or multiple rows expected
            if "LIMIT 1" in statement.sql_text.upper() or any(
                hv.usage == HostVariableUsage.OUTPUT for hv in statement.host_variables
            ):
                return "Object"  # Single result
            else:
                return "List<Object>"  # Multiple results
        
        elif statement.sql_type in [SqlStatementType.UPDATE, SqlStatementType.DELETE]:
            return "int"  # Number of affected rows
        
        else:
            return "void"
    
    def _generate_jpa_query_code(self, statement: SqlStatement) -> str:
        """Generate JPA query code for SELECT statement"""
        # Convert SQL to JPQL if possible, otherwise use native query
        if self._can_convert_to_jpql(statement.sql_text):
            jpql = self._convert_to_jpql(statement.sql_text)
            return f"""Query query = entityManager.createQuery("{jpql}");
            {self._generate_parameter_binding(statement)}"""
        else:
            return f"""Query query = entityManager.createNativeQuery("{statement.sql_text}");
            {self._generate_parameter_binding(statement)}"""
    
    def _can_convert_to_jpql(self, sql_text: str) -> bool:
        """Check if SQL can be converted to JPQL"""
        # Simple heuristic - if it's a basic SELECT, it might be convertible
        sql_upper = sql_text.upper().strip()
        return (sql_upper.startswith("SELECT") and 
                "JOIN" not in sql_upper and 
                "UNION" not in sql_upper and
                len(sql_text.split()) < 20)  # Keep it simple
    
    def _convert_to_jpql(self, sql_text: str) -> str:
        """Convert SQL to JPQL (simplified conversion)"""
        # This is a simplified conversion - in practice, this would be more complex
        jpql = sql_text
        
        # Replace table names with entity names (simplified)
        table_name = self._extract_table_name(sql_text)
        if table_name:
            entity_name = self._to_pascal_case(table_name)
            jpql = re.sub(rf"\b{table_name}\b", entity_name, jpql, flags=re.IGNORECASE)
        
        return jpql
    
    def _convert_to_prepared_sql(self, sql_text: str) -> str:
        """Convert SQL with host variables to PreparedStatement format"""
        # Replace :host_variable with ?
        prepared_sql = re.sub(r':([A-Za-z][A-Za-z0-9\-_]*)', '?', sql_text)
        return prepared_sql
    
    def _generate_parameter_binding(self, statement: SqlStatement) -> str:
        """Generate parameter binding code"""
        bindings = []
        param_index = 1
        
        for hv in statement.host_variables:
            if hv.usage in [HostVariableUsage.INPUT, HostVariableUsage.INPUT_OUTPUT]:
                param_name = self._to_camel_case(hv.cobol_name)
                java_type = self._map_host_variable_type(hv)
                
                if java_type == "String":
                    bindings.append(f"query.setParameter({param_index}, {param_name});")
                elif java_type == "Integer":
                    bindings.append(f"query.setParameter({param_index}, {param_name});")
                elif java_type == "BigDecimal":
                    bindings.append(f"query.setParameter({param_index}, {param_name});")
                else:
                    bindings.append(f"query.setParameter({param_index}, {param_name});")
                
                param_index += 1
        
        return "\n            ".join(bindings) if bindings else "// No parameters to bind"
    
    def _generate_result_processing(self, statement: SqlStatement) -> str:
        """Generate result processing code for SELECT statements"""
        output_vars = [hv for hv in statement.host_variables 
                      if hv.usage in [HostVariableUsage.OUTPUT, HostVariableUsage.INPUT_OUTPUT]]
        
        if not output_vars:
            return "// Process results as needed"
        
        processing = []
        for hv in output_vars:
            param_name = self._to_camel_case(hv.cobol_name)
            java_type = self._map_host_variable_type(hv)
            
            if java_type == "String":
                processing.append(f"{param_name}Holder.value = rs.getString(\"{hv.cobol_name}\");")
            elif java_type == "Integer":
                processing.append(f"{param_name}Holder.value = rs.getInt(\"{hv.cobol_name}\");")
            elif java_type == "BigDecimal":
                processing.append(f"{param_name}Holder.value = rs.getBigDecimal(\"{hv.cobol_name}\");")
            else:
                processing.append(f"{param_name}Holder.value = rs.getObject(\"{hv.cobol_name}\");")
        
        return "\n                ".join(processing)
    
    def _generate_return_statement(self, statement: SqlStatement) -> str:
        """Generate return statement for SQL method"""
        if statement.sql_type == SqlStatementType.SELECT:
            return_type = self._determine_return_type(statement)
            if return_type.startswith("List"):
                return "query.getResultList()"
            else:
                return "query.getSingleResult()"
        else:
            return "// No return value"
    
    def _generate_entity_mapping(self, statement: SqlStatement) -> str:
        """Generate entity mapping code for INSERT statements"""
        mappings = []
        
        for hv in statement.host_variables:
            if hv.usage in [HostVariableUsage.INPUT, HostVariableUsage.INPUT_OUTPUT]:
                param_name = self._to_camel_case(hv.cobol_name)
                setter_name = f"set{self._to_pascal_case(hv.cobol_name)}"
                mappings.append(f"entity.{setter_name}({param_name});")
        
        return "\n            ".join(mappings) if mappings else "// Map host variables to entity"
    
    def _extract_entity_class_name(self, statement: SqlStatement) -> str:
        """Extract entity class name from SQL statement"""
        table_name = self._extract_table_name(statement.sql_text)
        if table_name:
            return f"{self._to_pascal_case(table_name)}Entity"
        else:
            return "DataEntity"
    
    def _generate_sql_error_handling(self, statement: SqlStatement) -> str:
        """Generate error handling code for SQL statement"""
        if statement.sqlcode_field:
            return f"""
            // Set SQL error code
            {statement.sqlcode_field}.setValue(e.getErrorCode());
            logger.error("SQL {statement.sql_type.value} failed at line {statement.line_number}", e);
            throw new SqlOperationException("SQL operation failed", e);"""
        else:
            return f"""
            logger.error("SQL {statement.sql_type.value} failed at line {statement.line_number}", e);
            throw new SqlOperationException("SQL operation failed", e);"""
    
    def _generate_cursor_methods(self, cursor: CursorDefinition) -> List[str]:
        """Generate methods for cursor operations"""
        methods = []
        
        # DECLARE CURSOR (initialization method)
        methods.append(f"""
    /**
     * Initialize cursor: {cursor.cursor_name}
     * Original SQL: {cursor.select_statement.sql_text}
     */
    @Transactional(readOnly = true)
    public void declare{self._to_pascal_case(cursor.cursor_name)}() {{
        // Cursor declaration - prepare query for execution
        String sql = "{cursor.select_statement.sql_text}";
        // Implementation depends on cursor usage pattern
    }}""")
        
        # FETCH cursor method
        methods.append(f"""
    /**
     * Fetch from cursor: {cursor.cursor_name}
     */
    @Transactional(readOnly = true)
    public boolean fetch{self._to_pascal_case(cursor.cursor_name)}({self._generate_method_parameters(cursor.select_statement)}) {{
        // Fetch next row from cursor
        // Return true if row found, false if end of data
        return false; // Implementation needed
    }}""")
        
        return methods
    
    def _generate_unsupported_sql_method(self, statement: SqlStatement) -> str:
        """Generate placeholder method for unsupported SQL statements"""
        method_name = f"sql{statement.sql_type.value.capitalize()}Unsupported"
        return f"""
    /**
     * Unsupported SQL statement: {statement.sql_type.value}
     * Original SQL: {statement.sql_text}
     * Line: {statement.line_number}
     * TODO: Implement conversion for this SQL statement
     */
    public void {method_name}() {{
        throw new UnsupportedOperationException("SQL {statement.sql_type.value} not yet implemented");
    }}"""
    
    def _generate_fallback_sql_method(self, statement: SqlStatement, error_msg: str) -> str:
        """Generate fallback method when template generation fails"""
        method_name = f"sql{statement.sql_type.value.capitalize()}Fallback"
        return f"""
    /**
     * Fallback method for SQL statement: {statement.sql_type.value}
     * Original SQL: {statement.sql_text}
     * Line: {statement.line_number}
     * Generation error: {error_msg}
     */
    public void {method_name}() {{
        // TODO: Implement proper conversion
        logger.warn("Using fallback implementation for SQL {statement.sql_type.value}");
    }}"""
    
    def _format_host_variables(self, host_variables: List[HostVariable]) -> str:
        """Format host variables for documentation"""
        if not host_variables:
            return "None"
        
        var_info = []
        for hv in host_variables:
            var_info.append(f"{hv.cobol_name} ({hv.usage.value})")
        
        return ", ".join(var_info)
    
    def _format_imports(self) -> str:
        """Format import statements"""
        if not self.required_imports:
            return ""
        
        sorted_imports = sorted(self.required_imports)
        return "\n".join(f"import {imp};" for imp in sorted_imports)
    
    def _generate_repository_dependencies(self, sql_ir: SqlIR) -> str:
        """Generate repository dependency declarations"""
        repositories = set()
        
        for statement in sql_ir.statements:
            table_name = self._extract_table_name(statement.sql_text)
            if table_name:
                repo_name = f"{self._to_camel_case(table_name)}Repository"
                repo_type = f"{self._to_pascal_case(table_name)}Repository"
                repositories.add(f"    @Autowired\n    private {repo_type} {repo_name};")
        
        return "\n\n".join(repositories) if repositories else "    // No repository dependencies needed"
    
    def _generate_sql_error_utilities(self) -> str:
        """Generate SQL error handling utility methods"""
        return """
    /**
     * Utility method to handle SQL error codes
     */
    private void setSqlCode(CobolField sqlcodeField, int errorCode) {
        if (sqlcodeField != null) {
            sqlcodeField.setValue(errorCode);
        }
    }
    
    /**
     * Utility method to check if SQL operation was successful
     */
    private boolean isSqlSuccess(int sqlcode) {
        return sqlcode == 0;
    }"""
    
    def _to_camel_case(self, text: str) -> str:
        """Convert text to camelCase"""
        if not text:
            return ""
        words = re.split(r'[-_\s]+', text.lower())
        return words[0] + ''.join(word.capitalize() for word in words[1:])
    
    def _to_pascal_case(self, text: str) -> str:
        """Convert text to PascalCase"""
        if not text:
            return ""
        words = re.split(r'[-_\s]+', text.lower())
        return ''.join(word.capitalize() for word in words)