"""
JPA and Spring Data Integration

Implements JPA entity generation and Spring Data repository patterns for SQL conversions.
This module provides comprehensive database integration capabilities for converted COBOL programs.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple
import re

from .advanced_ir_models import SqlIR, HostVariable, SqlStatement, SqlStatementType, HostVariableUsage
from .ir_model_v2 import IRField, IRFieldType
from utils.system_logging import SystemLogger

logger = SystemLogger("core.jpa_spring_data_integration")


class JpaDataType(str, Enum):
    """JPA data types for entity fields"""
    STRING = "String"
    INTEGER = "Integer"
    LONG = "Long"
    BIG_DECIMAL = "BigDecimal"
    DOUBLE = "Double"
    FLOAT = "Float"
    BOOLEAN = "Boolean"
    DATE = "Date"
    TIMESTAMP = "Timestamp"
    BYTE_ARRAY = "byte[]"
    CLOB = "Clob"
    BLOB = "Blob"


class JpaAnnotationType(str, Enum):
    """JPA annotation types"""
    ENTITY = "@Entity"
    TABLE = "@Table"
    ID = "@Id"
    GENERATED_VALUE = "@GeneratedValue"
    COLUMN = "@Column"
    TEMPORAL = "@Temporal"
    LOB = "@Lob"
    ENUMERATED = "@Enumerated"
    EMBEDDED = "@Embedded"
    EMBEDDABLE = "@Embeddable"
    ONE_TO_ONE = "@OneToOne"
    ONE_TO_MANY = "@OneToMany"
    MANY_TO_ONE = "@ManyToOne"
    MANY_TO_MANY = "@ManyToMany"
    JOIN_COLUMN = "@JoinColumn"
    JOIN_TABLE = "@JoinTable"


@dataclass
class JpaEntityField:
    """JPA entity field definition"""
    name: str
    java_type: JpaDataType
    cobol_source: Optional[str] = None  # Original COBOL field name
    
    # JPA annotations
    annotations: List[str] = field(default_factory=list)
    
    # Column properties
    column_name: Optional[str] = None
    nullable: bool = True
    unique: bool = False
    length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None
    
    # Validation constraints
    validation_annotations: List[str] = field(default_factory=list)
    
    # Relationships
    is_primary_key: bool = False
    is_foreign_key: bool = False
    referenced_entity: Optional[str] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JpaEntity:
    """JPA entity definition"""
    class_name: str
    table_name: str
    package_name: str = "com.cobol.conversion.entities"
    
    # Fields
    fields: List[JpaEntityField] = field(default_factory=list)
    
    # Entity annotations
    entity_annotations: List[str] = field(default_factory=list)
    
    # Relationships
    relationships: List[Dict[str, Any]] = field(default_factory=list)
    
    # Indexes and constraints
    indexes: List[Dict[str, Any]] = field(default_factory=list)
    unique_constraints: List[List[str]] = field(default_factory=list)
    
    # Source mapping
    cobol_copybook: Optional[str] = None
    cobol_fields: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SpringDataRepository:
    """Spring Data repository definition"""
    interface_name: str
    entity_class: str
    id_type: str = "Long"
    package_name: str = "com.cobol.conversion.repositories"
    
    # Custom query methods
    query_methods: List[Dict[str, Any]] = field(default_factory=list)
    
    # Native queries
    native_queries: List[Dict[str, Any]] = field(default_factory=list)
    
    # Repository annotations
    annotations: List[str] = field(default_factory=list)
    
    # Source mapping
    cobol_program: Optional[str] = None
    sql_statements: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DatabaseConfiguration:
    """Database configuration for Spring Boot"""
    datasource_url: str
    driver_class: str
    dialect: str
    
    # Connection pool settings
    initial_size: int = 5
    max_active: int = 20
    max_idle: int = 10
    min_idle: int = 2
    
    # JPA settings
    show_sql: bool = False
    format_sql: bool = True
    ddl_auto: str = "validate"  # none, validate, update, create, create-drop
    
    # Transaction settings
    default_isolation: str = "READ_COMMITTED"
    default_timeout: int = 30
    
    metadata: Dict[str, Any] = field(default_factory=dict)


class CobolToJpaTypeMapper:
    """Maps COBOL data types to JPA types"""
    
    def __init__(self):
        self.type_mappings = {
            IRFieldType.STRING: JpaDataType.STRING,
            IRFieldType.DECIMAL: JpaDataType.BIG_DECIMAL,
            IRFieldType.INTEGER: JpaDataType.LONG,
            IRFieldType.PACKED_DECIMAL: JpaDataType.BIG_DECIMAL,
            IRFieldType.BINARY: JpaDataType.LONG,
            IRFieldType.BINARY_SIGNED: JpaDataType.LONG,
            IRFieldType.FLOAT: JpaDataType.FLOAT,
            IRFieldType.DOUBLE: JpaDataType.DOUBLE,
            IRFieldType.DATE: JpaDataType.DATE,
            IRFieldType.TIME: JpaDataType.TIMESTAMP,
            IRFieldType.DATETIME: JpaDataType.TIMESTAMP,
            IRFieldType.BOOLEAN: JpaDataType.BOOLEAN,
        }
    
    def map_cobol_type(self, cobol_field: IRField) -> Tuple[JpaDataType, List[str]]:
        """
        Map COBOL field to JPA type and annotations.
        
        Args:
            cobol_field: COBOL field from IR
            
        Returns:
            Tuple of (JPA type, list of annotations)
        """
        annotations = []
        
        # Get base type
        jpa_type = self.type_mappings.get(cobol_field.type, JpaDataType.STRING)
        
        # Refine based on PIC clause
        if cobol_field.pic:
            jpa_type, pic_annotations = self._analyze_pic_clause(cobol_field.pic, jpa_type)
            annotations.extend(pic_annotations)
        
        # Add length constraints
        if cobol_field.length and jpa_type == JpaDataType.STRING:
            annotations.append(f'@Column(length = {cobol_field.length})')
        
        # Handle numeric precision
        if jpa_type == JpaDataType.BIG_DECIMAL and cobol_field.pic:
            precision, scale = self._extract_numeric_precision(cobol_field.pic)
            if precision:
                annotations.append(f'@Column(precision = {precision}, scale = {scale})')
        
        return jpa_type, annotations
    
    def _analyze_pic_clause(self, pic: str, base_type: JpaDataType) -> Tuple[JpaDataType, List[str]]:
        """Analyze PIC clause for type refinement"""
        annotations = []
        pic_upper = pic.upper()
        
        # Numeric types
        if '9' in pic_upper:
            if 'V' in pic_upper or '.' in pic_upper:
                return JpaDataType.BIG_DECIMAL, annotations
            else:
                # Integer types based on size
                total_digits = self._count_digits(pic_upper)
                if total_digits <= 9:
                    return JpaDataType.INTEGER, annotations
                else:
                    return JpaDataType.LONG, annotations
        
        # Character types
        if 'X' in pic_upper or 'A' in pic_upper:
            return JpaDataType.STRING, annotations
        
        return base_type, annotations
    
    def _extract_numeric_precision(self, pic: str) -> Tuple[Optional[int], int]:
        """Extract precision and scale from numeric PIC"""
        pic_upper = pic.upper()
        
        # Count total digits
        total_digits = self._count_digits(pic_upper)
        
        # Count decimal places
        decimal_places = 0
        if 'V' in pic_upper:
            # Find digits after V
            v_pos = pic_upper.find('V')
            after_v = pic_upper[v_pos + 1:]
            decimal_places = self._count_digits(after_v)
        
        return total_digits, decimal_places
    
    def _count_digits(self, pic: str) -> int:
        """Count total digits in PIC clause"""
        count = 0
        
        # Count 9(n) patterns
        for match in re.finditer(r'9\((\d+)\)', pic):
            count += int(match.group(1))
        
        # Count individual 9s
        pic_without_parens = re.sub(r'9\(\d+\)', '', pic)
        count += pic_without_parens.count('9')
        
        return count


class JpaEntityGenerator:
    """Generates JPA entities from COBOL data structures"""
    
    def __init__(self):
        # Use unified TypeMapper for consistent type mapping
        try:
            from .type_mapper import TypeMapper
            self.type_mapper = TypeMapper()
            self.use_unified_mapper = True
            logger.info("✅ Using unified TypeMapper for JPA entity generation")
        except ImportError:
            # Fallback to old mapper if TypeMapper not available
            self.type_mapper = CobolToJpaTypeMapper()
            self.use_unified_mapper = False
            logger.warning("⚠️  TypeMapper not available, using CobolToJpaTypeMapper")
        
        self.generated_entities: List[JpaEntity] = []
    
    def generate_entity_from_copybook(self, copybook_fields: List[IRField], 
                                    entity_name: str, table_name: str) -> JpaEntity:
        """
        Generate JPA entity from COBOL copybook fields.
        
        Args:
            copybook_fields: List of COBOL fields from copybook
            entity_name: Name for the JPA entity class
            table_name: Database table name
            
        Returns:
            Generated JPA entity
        """
        logger.info(f"Generating JPA entity {entity_name} for table {table_name}")
        
        entity = JpaEntity(
            class_name=entity_name,
            table_name=table_name
        )
        
        # Add entity annotations
        entity.entity_annotations.extend([
            JpaAnnotationType.ENTITY.value,
            f'@Table(name = "{table_name}")'
        ])
        
        # Process fields
        for cobol_field in copybook_fields:
            if not cobol_field.is_group:  # Only process elementary fields
                jpa_field = self._convert_cobol_field_to_jpa(cobol_field)
                entity.fields.append(jpa_field)
                entity.cobol_fields.append(cobol_field.name)
        
        # Identify primary key (first field by default, or field named ID)
        if entity.fields:
            primary_key_field = self._identify_primary_key(entity.fields)
            if primary_key_field:
                primary_key_field.is_primary_key = True
                primary_key_field.annotations.extend([
                    JpaAnnotationType.ID.value,
                    "@GeneratedValue(strategy = GenerationType.IDENTITY)"
                ])
        
        self.generated_entities.append(entity)
        return entity
    
    def _convert_cobol_field_to_jpa(self, cobol_field: IRField) -> JpaEntityField:
        """Convert COBOL field to JPA entity field"""
        
        if self.use_unified_mapper:
            # NEW: Use unified TypeMapper for consistent type mapping
            from .type_mapper import CobolField
            
            # Create CobolField for TypeMapper
            cobol_field_obj = CobolField(
                name=cobol_field.name,
                pic_clause=cobol_field.pic or "",
                length=cobol_field.length or 0,
                decimals=cobol_field.scale or 0,
                usage=cobol_field.usage if hasattr(cobol_field, 'usage') else None
            )
            
            # Get type mapping (use DOMAIN type for entity classes)
            mapping = self.type_mapper.get_type_mapping(cobol_field_obj)
            jpa_type_str = mapping.domain_type
            
            # Convert string type to JpaDataType enum
            jpa_type = self._string_to_jpa_type(jpa_type_str)
            type_annotations = []
            
            logger.debug(f"Mapped {cobol_field.name} ({cobol_field.pic}) → {jpa_type_str} (rule: {mapping.rule_id})")
        else:
            # OLD: Use legacy CobolToJpaTypeMapper
            jpa_type, type_annotations = self.type_mapper.map_cobol_type(cobol_field)
        
        # Create JPA field
        jpa_field = JpaEntityField(
            name=self._to_camel_case(cobol_field.name),
            java_type=jpa_type,
            cobol_source=cobol_field.name,
            column_name=cobol_field.name.replace('-', '_').lower(),
            length=cobol_field.length,
            nullable=not cobol_field.required if hasattr(cobol_field, 'required') else True
        )
        
        # Add annotations
        jpa_field.annotations.extend(type_annotations)
        
        # Add column annotation
        column_attrs = []
        if jpa_field.column_name != jpa_field.name.lower():
            column_attrs.append(f'name = "{jpa_field.column_name}"')
        if not jpa_field.nullable:
            column_attrs.append('nullable = false')
        if jpa_field.length and jpa_type == JpaDataType.STRING:
            column_attrs.append(f'length = {jpa_field.length}')
        
        if column_attrs:
            jpa_field.annotations.append(f'@Column({", ".join(column_attrs)})')
        
        # Add validation annotations
        if jpa_type == JpaDataType.STRING and jpa_field.length:
            jpa_field.validation_annotations.append(f'@Size(max = {jpa_field.length})')
        if not jpa_field.nullable:
            jpa_field.validation_annotations.append('@NotNull')
        
        return jpa_field
    
    def _string_to_jpa_type(self, type_str: str) -> JpaDataType:
        """Convert string type name to JpaDataType enum"""
        type_mapping = {
            "String": JpaDataType.STRING,
            "Integer": JpaDataType.INTEGER,
            "Long": JpaDataType.LONG,
            "BigDecimal": JpaDataType.BIG_DECIMAL,
            "Double": JpaDataType.DOUBLE,
            "Float": JpaDataType.FLOAT,
            "Boolean": JpaDataType.BOOLEAN,
            "LocalDate": JpaDataType.DATE,
            "LocalTime": JpaDataType.TIMESTAMP,
            "LocalDateTime": JpaDataType.TIMESTAMP,
            "Date": JpaDataType.DATE,
            "Timestamp": JpaDataType.TIMESTAMP,
        }
        return type_mapping.get(type_str, JpaDataType.STRING)
    
    def _identify_primary_key(self, fields: List[JpaEntityField]) -> Optional[JpaEntityField]:
        """Identify primary key field"""
        # Look for fields with ID-like names
        for field in fields:
            if field.name.lower() in ['id', 'key', 'primarykey'] or field.name.lower().endswith('id'):
                return field
        
        # Default to first field
        return fields[0] if fields else None
    
    def _to_camel_case(self, cobol_name: str) -> str:
        """Convert COBOL field name to camelCase"""
        parts = cobol_name.lower().split('-')
        return parts[0] + ''.join(word.capitalize() for word in parts[1:])


class SpringDataRepositoryGenerator:
    """Generates Spring Data repositories from SQL statements"""
    
    def __init__(self):
        self.generated_repositories: List[SpringDataRepository] = []
    
    def generate_repository_for_entity(self, entity: JpaEntity, 
                                     sql_statements: List[SqlStatement]) -> SpringDataRepository:
        """
        Generate Spring Data repository for JPA entity.
        
        Args:
            entity: JPA entity
            sql_statements: Related SQL statements
            
        Returns:
            Generated Spring Data repository
        """
        logger.info(f"Generating Spring Data repository for entity {entity.class_name}")
        
        repository = SpringDataRepository(
            interface_name=f"{entity.class_name}Repository",
            entity_class=entity.class_name,
            id_type=self._determine_id_type(entity)
        )
        
        # Add repository annotation
        repository.annotations.append("@Repository")
        
        # Generate query methods from SQL statements
        for sql_stmt in sql_statements:
            if sql_stmt.sql_type == SqlStatementType.SELECT:
                query_method = self._generate_query_method_from_select(sql_stmt, entity)
                if query_method:
                    repository.query_methods.append(query_method)
            elif sql_stmt.sql_type in [SqlStatementType.INSERT, SqlStatementType.UPDATE, SqlStatementType.DELETE]:
                native_query = self._generate_native_query_from_dml(sql_stmt)
                if native_query:
                    repository.native_queries.append(native_query)
        
        self.generated_repositories.append(repository)
        return repository
    
    def _determine_id_type(self, entity: JpaEntity) -> str:
        """Determine ID type for repository"""
        for field in entity.fields:
            if field.is_primary_key:
                return field.java_type.value
        return "Long"  # Default
    
    def _generate_query_method_from_select(self, sql_stmt: SqlStatement, 
                                         entity: JpaEntity) -> Optional[Dict[str, Any]]:
        """Generate query method from SELECT statement"""
        # Analyze WHERE clause for method parameters
        where_conditions = self._extract_where_conditions(sql_stmt.sql_text)
        
        if not where_conditions:
            return None
        
        # Generate method name
        method_name = self._generate_method_name(where_conditions)
        
        # Generate method signature
        parameters = []
        for condition in where_conditions:
            param_type = self._map_condition_to_java_type(condition, entity)
            parameters.append({
                "name": condition["field"].lower(),
                "type": param_type,
                "cobol_source": condition.get("cobol_field")
            })
        
        return {
            "method_name": method_name,
            "return_type": f"List<{entity.class_name}>",
            "parameters": parameters,
            "query_annotation": f'@Query("SELECT e FROM {entity.class_name} e WHERE {self._build_jpql_where(where_conditions)}")',
            "original_sql": sql_stmt.sql_text
        }
    
    def _generate_native_query_from_dml(self, sql_stmt: SqlStatement) -> Dict[str, Any]:
        """Generate native query from DML statement"""
        return {
            "method_name": f"execute{sql_stmt.sql_type.value.capitalize()}Query",
            "return_type": "int",
            "parameters": [
                {
                    "name": hv.cobol_name.lower(),
                    "type": self._map_host_variable_to_java_type(hv),
                    "cobol_source": hv.cobol_name
                }
                for hv in sql_stmt.host_variables
            ],
            "query_annotation": f'@Query(value = "{sql_stmt.sql_text}", nativeQuery = true)',
            "modifying_annotation": "@Modifying",
            "original_sql": sql_stmt.sql_text
        }
    
    def _extract_where_conditions(self, sql_text: str) -> List[Dict[str, Any]]:
        """Extract WHERE conditions from SQL"""
        # Simplified WHERE clause parsing
        conditions = []
        
        # Look for WHERE clause
        where_match = re.search(r'WHERE\s+(.+?)(?:ORDER BY|GROUP BY|$)', sql_text, re.IGNORECASE | re.DOTALL)
        if not where_match:
            return conditions
        
        where_clause = where_match.group(1).strip()
        
        # Find field = :hostvar patterns
        condition_matches = re.finditer(r'(\w+)\s*=\s*:(\w+)', where_clause, re.IGNORECASE)
        for match in condition_matches:
            conditions.append({
                "field": match.group(1),
                "operator": "=",
                "host_variable": match.group(2),
                "cobol_field": match.group(2)
            })
        
        return conditions
    
    def _generate_method_name(self, conditions: List[Dict[str, Any]]) -> str:
        """Generate method name from conditions"""
        if len(conditions) == 1:
            field_name = self._to_camel_case(conditions[0]["field"])
            return f"findBy{field_name.capitalize()}"
        else:
            field_names = [self._to_camel_case(c["field"]).capitalize() for c in conditions]
            return f"findBy{'And'.join(field_names)}"
    
    def _build_jpql_where(self, conditions: List[Dict[str, Any]]) -> str:
        """Build JPQL WHERE clause"""
        jpql_conditions = []
        for i, condition in enumerate(conditions):
            field_name = self._to_camel_case(condition["field"])
            jpql_conditions.append(f"e.{field_name} = ?{i+1}")
        
        return " AND ".join(jpql_conditions)
    
    def _map_condition_to_java_type(self, condition: Dict[str, Any], entity: JpaEntity) -> str:
        """Map WHERE condition to Java type"""
        field_name = self._to_camel_case(condition["field"])
        
        # Find corresponding entity field
        for field in entity.fields:
            if field.name == field_name:
                return field.java_type.value
        
        return "String"  # Default
    
    def _map_host_variable_to_java_type(self, host_var: HostVariable) -> str:
        """Map host variable to Java type"""
        type_mapping = {
            IRFieldType.ALPHANUMERIC: "String",
            IRFieldType.NUMERIC: "BigDecimal",
            IRFieldType.PACKED_DECIMAL: "BigDecimal",
            IRFieldType.BINARY: "Long",
            IRFieldType.FLOAT: "Double",
            IRFieldType.DATE: "Date",
            IRFieldType.BOOLEAN: "Boolean"
        }
        
        return type_mapping.get(host_var.cobol_type, "String")
    
    def _to_camel_case(self, name: str) -> str:
        """Convert name to camelCase"""
        parts = name.lower().split('_')
        return parts[0] + ''.join(word.capitalize() for word in parts[1:])


class DatabaseConfigurationGenerator:
    """Generates Spring Boot database configuration"""
    
    def generate_configuration(self, database_type: str = "postgresql") -> DatabaseConfiguration:
        """
        Generate database configuration for Spring Boot.
        
        Args:
            database_type: Type of database (postgresql, oracle, db2, etc.)
            
        Returns:
            Database configuration
        """
        logger.info(f"Generating database configuration for {database_type}")
        
        config_map = {
            "postgresql": {
                "datasource_url": "jdbc:postgresql://localhost:5432/cobol_conversion",
                "driver_class": "org.postgresql.Driver",
                "dialect": "org.hibernate.dialect.PostgreSQLDialect"
            },
            "oracle": {
                "datasource_url": "jdbc:oracle:thin:@localhost:1521:xe",
                "driver_class": "oracle.jdbc.OracleDriver",
                "dialect": "org.hibernate.dialect.Oracle12cDialect"
            },
            "db2": {
                "datasource_url": "jdbc:db2://localhost:50000/cobol_db",
                "driver_class": "com.ibm.db2.jcc.DB2Driver",
                "dialect": "org.hibernate.dialect.DB2Dialect"
            },
            "sqlserver": {
                "datasource_url": "jdbc:sqlserver://localhost:1433;databaseName=cobol_conversion",
                "driver_class": "com.microsoft.sqlserver.jdbc.SQLServerDriver",
                "dialect": "org.hibernate.dialect.SQLServerDialect"
            }
        }
        
        config_data = config_map.get(database_type, config_map["postgresql"])
        
        return DatabaseConfiguration(
            datasource_url=config_data["datasource_url"],
            driver_class=config_data["driver_class"],
            dialect=config_data["dialect"]
        )


class JpaSpringDataIntegrator:
    """Main integrator for JPA and Spring Data functionality"""
    
    def __init__(self):
        self.entity_generator = JpaEntityGenerator()
        self.repository_generator = SpringDataRepositoryGenerator()
        self.config_generator = DatabaseConfigurationGenerator()
    
    def integrate_sql_ir(self, sql_ir: SqlIR, cobol_fields: List[IRField]) -> Dict[str, Any]:
        """
        Integrate SQL IR with JPA and Spring Data.
        
        Args:
            sql_ir: SQL IR from COBOL program
            cobol_fields: COBOL data fields
            
        Returns:
            Integration results with entities, repositories, and configuration
        """
        logger.info("Starting JPA and Spring Data integration")
        
        results = {
            "entities": [],
            "repositories": [],
            "configuration": None,
            "integration_metadata": {}
        }
        
        try:
            # Analyze SQL statements to identify tables
            tables = self._identify_tables_from_sql(sql_ir)
            
            # Generate entities for each table
            for table_name, table_fields in tables.items():
                entity_name = self._generate_entity_name(table_name)
                entity = self.entity_generator.generate_entity_from_copybook(
                    table_fields, entity_name, table_name
                )
                results["entities"].append(entity)
                
                # Generate repository for entity
                related_sql = self._find_sql_for_table(sql_ir, table_name)
                repository = self.repository_generator.generate_repository_for_entity(
                    entity, related_sql
                )
                results["repositories"].append(repository)
            
            # Generate database configuration
            results["configuration"] = self.config_generator.generate_configuration()
            
            # Add integration metadata
            results["integration_metadata"] = {
                "total_entities": len(results["entities"]),
                "total_repositories": len(results["repositories"]),
                "sql_statements_processed": len(sql_ir.statements),
                "host_variables_mapped": len(sql_ir.all_host_variables),
                "tables_identified": list(tables.keys())
            }
            
            logger.info(f"JPA integration completed: {len(results['entities'])} entities, {len(results['repositories'])} repositories")
            
        except Exception as e:
            logger.error(f"Error during JPA integration: {str(e)}")
            results["error"] = str(e)
        
        return results
    
    def _identify_tables_from_sql(self, sql_ir: SqlIR) -> Dict[str, List[IRField]]:
        """Identify database tables from SQL statements"""
        tables = {}
        
        for stmt in sql_ir.statements:
            table_names = self._extract_table_names(stmt.sql_text)
            for table_name in table_names:
                if table_name not in tables:
                    tables[table_name] = []
                
                # Map host variables to table fields
                for host_var in stmt.host_variables:
                    # Create IRField from host variable
                    ir_field = IRField(
                        name=host_var.cobol_name,
                        type=host_var.cobol_type,
                        length=host_var.length or 0,
                        pic=None,  # Would need to be derived
                        level=1,
                        is_group=False
                    )
                    tables[table_name].append(ir_field)
        
        return tables
    
    def _extract_table_names(self, sql_text: str) -> List[str]:
        """Extract table names from SQL text"""
        table_names = []
        
        # FROM clause
        from_matches = re.finditer(r'FROM\s+(\w+)', sql_text, re.IGNORECASE)
        for match in from_matches:
            table_names.append(match.group(1).upper())
        
        # INSERT INTO
        insert_matches = re.finditer(r'INSERT\s+INTO\s+(\w+)', sql_text, re.IGNORECASE)
        for match in insert_matches:
            table_names.append(match.group(1).upper())
        
        # UPDATE
        update_matches = re.finditer(r'UPDATE\s+(\w+)', sql_text, re.IGNORECASE)
        for match in update_matches:
            table_names.append(match.group(1).upper())
        
        return list(set(table_names))  # Remove duplicates
    
    def _find_sql_for_table(self, sql_ir: SqlIR, table_name: str) -> List[SqlStatement]:
        """Find SQL statements that reference a specific table"""
        related_sql = []
        
        for stmt in sql_ir.statements:
            if table_name.upper() in stmt.sql_text.upper():
                related_sql.append(stmt)
        
        return related_sql
    
    def _generate_entity_name(self, table_name: str) -> str:
        """Generate entity class name from table name"""
        # Convert TABLE_NAME to TableName
        parts = table_name.lower().split('_')
        return ''.join(word.capitalize() for word in parts)


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def integrate_cobol_sql_with_jpa(sql_ir: SqlIR, cobol_fields: List[IRField]) -> Dict[str, Any]:
    """
    Convenience function to integrate COBOL SQL with JPA.
    
    Args:
        sql_ir: SQL IR from COBOL program
        cobol_fields: COBOL data fields
        
    Returns:
        Integration results
    """
    integrator = JpaSpringDataIntegrator()
    return integrator.integrate_sql_ir(sql_ir, cobol_fields)


def generate_jpa_entity_from_cobol(cobol_fields: List[IRField], 
                                 entity_name: str, table_name: str) -> JpaEntity:
    """
    Convenience function to generate JPA entity from COBOL fields.
    
    Args:
        cobol_fields: COBOL fields
        entity_name: Entity class name
        table_name: Database table name
        
    Returns:
        Generated JPA entity
    """
    generator = JpaEntityGenerator()
    return generator.generate_entity_from_copybook(cobol_fields, entity_name, table_name)


def generate_spring_data_repository(entity: JpaEntity, 
                                  sql_statements: List[SqlStatement]) -> SpringDataRepository:
    """
    Convenience function to generate Spring Data repository.
    
    Args:
        entity: JPA entity
        sql_statements: Related SQL statements
        
    Returns:
        Generated Spring Data repository
    """
    generator = SpringDataRepositoryGenerator()
    return generator.generate_repository_for_entity(entity, sql_statements)