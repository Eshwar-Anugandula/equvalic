"""
CICS Documentation Generator

Generates comprehensive documentation for CICS to Java conversions,
including architectural decision records and conversion rationale.
"""

from __future__ import annotations
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from datetime import datetime

from .advanced_ir_models import (
    CicsCommand, CicsCommandType, CicsParameter, CicsResourceType,
    TransactionBoundary, ProgramLink, TerminalIO, CicsIR
)


@dataclass
class ConversionDecision:
    """Represents an architectural decision for CICS conversion"""
    decision_id: str
    title: str
    context: str
    decision: str
    rationale: str
    consequences: List[str]
    alternatives_considered: List[str]
    status: str = "Accepted"  # Accepted, Rejected, Superseded


class CicsDocumentationGenerator:
    """Generates documentation for CICS conversions"""
    
    def __init__(self, base_package: str = "com.company.cobol"):
        self.base_package = base_package
        self.conversion_decisions: List[ConversionDecision] = []
        self.command_mappings: Dict[CicsCommandType, str] = {}
    
    def generate_conversion_overview(self, cics_ir: CicsIR, program_name: str) -> str:
        """Generate high-level overview of CICS conversion"""
        total_commands = len(cics_ir.commands)
        command_types = set(cmd.command_type for cmd in cics_ir.commands)
        
        # Count commands by type
        command_counts = {}
        for cmd in cics_ir.commands:
            command_counts[cmd.command_type] = command_counts.get(cmd.command_type, 0) + 1
        
        overview = f"""# CICS Conversion Overview - {program_name}

## Summary

This document provides an overview of the CICS to Java conversion for program `{program_name}`.

**Conversion Statistics:**
- Total CICS commands: {total_commands}
- Unique command types: {len(command_types)}
- Transaction boundaries: {len(cics_ir.transaction_boundaries)}
- Program links: {len(cics_ir.program_links)}
- Terminal I/O operations: {len(cics_ir.terminal_io)}

## CICS Commands Converted

| Command Type | Count | Java Pattern |
|--------------|-------|--------------|"""
        
        for cmd_type, count in sorted(command_counts.items()):
            java_pattern = self._get_java_pattern_description(cmd_type)
            overview += f"\n| {cmd_type.value} | {count} | {java_pattern} |"
        
        overview += f"""

## Files Accessed
{self._format_list(cics_ir.files_accessed, "No files accessed")}

## Programs Called
{self._format_list(cics_ir.programs_called, "No programs called")}

## Maps Used
{self._format_list(cics_ir.maps_used, "No maps used")}

## Conversion Approach

The CICS commands have been converted to Java using Spring Framework patterns:

1. **Transaction Management**: CICS transaction boundaries are mapped to Spring `@Transactional` methods
2. **File Operations**: CICS file I/O is converted to JPA repository operations
3. **Program Linkage**: CICS LINK/XCTL commands become Spring service method calls
4. **Terminal I/O**: CICS SEND/RECEIVE operations are converted to message handling patterns
5. **Error Handling**: CICS RESP codes are mapped to Java exceptions with appropriate error handling

## Generated Components

- **Service Classes**: Main business logic with `@Transactional` methods
- **Repository Interfaces**: JPA repositories for CICS file operations
- **Exception Classes**: Custom exceptions for CICS error conditions
- **Configuration Classes**: Spring configuration for transaction management
- **Message Services**: Handlers for CICS terminal I/O operations

## Next Steps

1. Review generated Java code for business logic accuracy
2. Implement data mapping between COBOL and Java structures
3. Configure database connections for file operations
4. Set up message handling infrastructure for terminal I/O
5. Test transaction boundaries and error handling

Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
        return overview
    
    def generate_architectural_decision_records(self, cics_ir: CicsIR) -> str:
        """Generate Architectural Decision Records (ADRs) for CICS conversion"""
        self._create_conversion_decisions(cics_ir)
        
        adr_doc = f"""# Architectural Decision Records - CICS Conversion

This document contains the architectural decisions made during the CICS to Java conversion process.

"""
        
        for i, decision in enumerate(self.conversion_decisions, 1):
            adr_doc += f"""## ADR-{i:03d}: {decision.title}

**Status:** {decision.status}
**Decision ID:** {decision.decision_id}

### Context

{decision.context}

### Decision

{decision.decision}

### Rationale

{decision.rationale}

### Consequences

"""
            for consequence in decision.consequences:
                adr_doc += f"- {consequence}\n"
            
            adr_doc += "\n### Alternatives Considered\n\n"
            for alternative in decision.alternatives_considered:
                adr_doc += f"- {alternative}\n"
            
            adr_doc += "\n---\n\n"
        
        return adr_doc
    
    def generate_command_mapping_guide(self, cics_ir: CicsIR) -> str:
        """Generate detailed mapping guide for CICS commands"""
        guide = f"""# CICS Command Mapping Guide

This guide provides detailed mappings from CICS commands to Java implementations.

## Command Mappings

"""
        
        # Group commands by type
        commands_by_type = {}
        for cmd in cics_ir.commands:
            if cmd.command_type not in commands_by_type:
                commands_by_type[cmd.command_type] = []
            commands_by_type[cmd.command_type].append(cmd)
        
        for cmd_type, commands in sorted(commands_by_type.items()):
            guide += f"### {cmd_type.value} Commands\n\n"
            guide += self._generate_command_type_documentation(cmd_type, commands)
            guide += "\n"
        
        return guide
    
    def generate_framework_documentation(self, cics_ir: CicsIR) -> str:
        """Generate documentation for Java frameworks used"""
        frameworks_used = self._identify_frameworks_used(cics_ir)
        
        doc = f"""# Java Frameworks and Libraries Used

This document describes the Java frameworks and libraries used in the CICS conversion.

## Framework Overview

The following frameworks and libraries are used to implement CICS functionality in Java:

"""
        
        for framework in frameworks_used:
            doc += f"### {framework['name']}\n\n"
            doc += f"**Purpose:** {framework['purpose']}\n\n"
            doc += f"**Usage:** {framework['usage']}\n\n"
            doc += f"**Dependencies:**\n"
            for dep in framework['dependencies']:
                doc += f"- `{dep}`\n"
            doc += "\n"
            
            if framework.get('configuration'):
                doc += f"**Configuration:** {framework['configuration']}\n\n"
            
            doc += "---\n\n"
        
        return doc
    
    def generate_conversion_rationale(self, command: CicsCommand) -> str:
        """Generate detailed rationale for individual command conversion"""
        rationale = f"""
/**
 * CICS Command Conversion Rationale
 * 
 * Original COBOL: EXEC CICS {command.command_type.value}"""
        
        for param in command.parameters:
            rationale += f" {param.name}({param.value})"
        
        rationale += f" END-EXEC (Line {command.line_number})\n *\n"
        
        # Add command-specific rationale
        if command.command_type == CicsCommandType.READ:
            rationale += """ * Conversion Approach:
 * - CICS file READ converted to JPA repository findById() operation
 * - File name mapped to JPA entity and repository
 * - INTO parameter mapped to method return type
 * - RESP parameter mapped to exception handling
 * - Transaction boundary preserved with @Transactional annotation
 * 
 * Benefits:
 * - Leverages Spring Data JPA for database operations
 * - Maintains ACID properties through Spring Transaction management
 * - Provides type-safe data access
 * - Enables connection pooling and caching
 * 
 * Considerations:
 * - Requires mapping between COBOL data structures and JPA entities
 * - Database schema must match COBOL file structure
 * - Error handling differs from CICS RESP codes"""
        
        elif command.command_type == CicsCommandType.WRITE:
            rationale += """ * Conversion Approach:
 * - CICS file WRITE converted to JPA repository save() operation
 * - FROM parameter mapped to method parameter
 * - Entity creation and population from COBOL data structure
 * - Transaction boundary preserved with @Transactional annotation
 * 
 * Benefits:
 * - Automatic primary key generation if configured
 * - Optimistic locking support
 * - Cascade operations for related entities
 * - Built-in validation support
 * 
 * Considerations:
 * - May require custom mapping logic for complex COBOL structures
 * - Database constraints must be configured appropriately"""
        
        elif command.command_type == CicsCommandType.LINK:
            rationale += """ * Conversion Approach:
 * - CICS LINK converted to Spring service method call
 * - Program name mapped to service class and method
 * - COMMAREA parameter mapped to method parameter/return type
 * - Transaction propagation configured appropriately
 * 
 * Benefits:
 * - Maintains separation of concerns
 * - Enables dependency injection
 * - Supports AOP for cross-cutting concerns
 * - Facilitates unit testing
 * 
 * Considerations:
 * - Service interfaces must be designed carefully
 * - COMMAREA structure must be mapped to Java objects"""
        
        elif command.command_type in [CicsCommandType.SEND, CicsCommandType.RECEIVE]:
            rationale += """ * Conversion Approach:
 * - CICS terminal I/O converted to message handling pattern
 * - MAP/MAPSET parameters mapped to request/response objects
 * - Integration with web framework or messaging system
 * 
 * Benefits:
 * - Decouples presentation from business logic
 * - Enables modern UI frameworks
 * - Supports multiple client types (web, mobile, API)
 * 
 * Considerations:
 * - Requires design of appropriate message formats
 * - May need session management for conversational programs"""
        
        elif command.command_type == CicsCommandType.SYNCPOINT:
            rationale += """ * Conversion Approach:
 * - CICS SYNCPOINT converted to Spring transaction commit
 * - Uses EntityManager.flush() to ensure changes are written
 * - Relies on Spring's transaction management for actual commit
 * 
 * Benefits:
 * - Maintains transaction semantics
 * - Integrates with Spring's declarative transaction management
 * - Supports distributed transactions if needed
 * 
 * Considerations:
 * - Commit timing may differ slightly from CICS
 * - Requires proper transaction configuration"""
        
        elif command.command_type == CicsCommandType.ROLLBACK:
            rationale += """ * Conversion Approach:
 * - CICS ROLLBACK converted to Spring transaction rollback
 * - Uses TransactionAspectSupport.setRollbackOnly()
 * - Ensures all changes in current transaction are rolled back
 * 
 * Benefits:
 * - Maintains transaction integrity
 * - Works with Spring's transaction management
 * - Supports nested transaction scenarios
 * 
 * Considerations:
 * - Rollback scope may differ from CICS in complex scenarios
 * - Requires careful exception handling design"""
        
        else:
            rationale += f""" * Conversion Approach:
 * - {command.command_type.value} command converted using appropriate Java pattern
 * - Maintains original CICS semantics where possible
 * - Integrates with Spring Framework ecosystem
 * 
 * Benefits:
 * - Leverages modern Java frameworks
 * - Improves maintainability and testability
 * - Enables integration with other systems
 * 
 * Considerations:
 * - May require additional configuration or setup
 * - Behavior may differ slightly from original CICS implementation"""
        
        rationale += "\n */"
        return rationale
    
    def _create_conversion_decisions(self, cics_ir: CicsIR):
        """Create architectural decisions for CICS conversion"""
        self.conversion_decisions = []
        
        # Decision 1: Transaction Management
        if any(cmd.command_type in [CicsCommandType.SYNCPOINT, CicsCommandType.ROLLBACK] 
               for cmd in cics_ir.commands):
            self.conversion_decisions.append(ConversionDecision(
                decision_id="CICS-001",
                title="Use Spring Transaction Management for CICS Transaction Boundaries",
                context="CICS programs use explicit transaction control with SYNCPOINT and ROLLBACK commands. Java applications need equivalent transaction management.",
                decision="Use Spring's @Transactional annotation and TransactionManager to handle CICS transaction boundaries.",
                rationale="Spring Transaction management provides declarative transaction control that closely matches CICS semantics. It supports ACID properties, rollback scenarios, and integrates well with JPA for database operations.",
                consequences=[
                    "All CICS file operations become transactional by default",
                    "SYNCPOINT commands become explicit flush operations",
                    "ROLLBACK commands use Spring's rollback mechanisms",
                    "Transaction configuration can be fine-tuned per method",
                    "Supports distributed transactions if needed"
                ],
                alternatives_considered=[
                    "Manual transaction management with JDBC",
                    "JTA for distributed transactions only",
                    "No transaction management (not viable for CICS semantics)"
                ]
            ))
        
        # Decision 2: File Operations
        if any(cmd.command_type in [CicsCommandType.READ, CicsCommandType.WRITE, CicsCommandType.REWRITE, CicsCommandType.DELETE] 
               for cmd in cics_ir.commands):
            self.conversion_decisions.append(ConversionDecision(
                decision_id="CICS-002",
                title="Use JPA Repositories for CICS File Operations",
                context="CICS programs perform file I/O operations (READ, WRITE, REWRITE, DELETE) on VSAM files. Java applications need equivalent data access patterns.",
                decision="Convert CICS file operations to JPA repository operations with appropriate entity mappings.",
                rationale="JPA provides object-relational mapping that can represent COBOL record structures. Spring Data repositories offer CRUD operations that map well to CICS file operations. This approach provides type safety, connection pooling, and caching.",
                consequences=[
                    "COBOL record structures become JPA entities",
                    "File names become repository interfaces",
                    "CICS file operations become repository method calls",
                    "Database schema must match COBOL file layouts",
                    "Enables modern database features (indexing, constraints, etc.)"
                ],
                alternatives_considered=[
                    "Direct JDBC operations",
                    "MyBatis for SQL mapping",
                    "NoSQL databases for document-like structures",
                    "File-based storage to maintain VSAM-like behavior"
                ]
            ))
        
        # Decision 3: Program Linkage
        if any(cmd.command_type in [CicsCommandType.LINK, CicsCommandType.XCTL] 
               for cmd in cics_ir.commands):
            self.conversion_decisions.append(ConversionDecision(
                decision_id="CICS-003",
                title="Use Spring Service Calls for CICS Program Linkage",
                context="CICS programs use LINK and XCTL commands to call other programs, passing data through COMMAREA.",
                decision="Convert CICS program calls to Spring service method invocations with appropriate parameter passing.",
                rationale="Spring's dependency injection and service layer pattern provide a natural mapping for CICS program linkage. Service methods can accept and return objects that represent COMMAREA data structures.",
                consequences=[
                    "Each called CICS program becomes a Spring service",
                    "COMMAREA structures become method parameters/return types",
                    "LINK commands become service method calls",
                    "XCTL commands become service calls with new transaction context",
                    "Enables unit testing and mocking of program interactions"
                ],
                alternatives_considered=[
                    "Direct method calls without Spring context",
                    "Message-based communication (JMS)",
                    "REST API calls for program separation",
                    "Microservices architecture for each program"
                ]
            ))
        
        # Decision 4: Terminal I/O
        if any(cmd.command_type in [CicsCommandType.SEND, CicsCommandType.RECEIVE] 
               for cmd in cics_ir.commands):
            self.conversion_decisions.append(ConversionDecision(
                decision_id="CICS-004",
                title="Use Message Handling Pattern for CICS Terminal I/O",
                context="CICS programs use SEND and RECEIVE commands for terminal interaction with maps and mapsets.",
                decision="Convert CICS terminal I/O to message handling patterns that can integrate with modern UI frameworks.",
                rationale="Terminal I/O in CICS is fundamentally about sending and receiving structured data. Message handling patterns provide flexibility to integrate with web UIs, REST APIs, or other client types while maintaining the data structure concepts.",
                consequences=[
                    "MAP/MAPSET structures become request/response objects",
                    "SEND commands become response message creation",
                    "RECEIVE commands become request message processing",
                    "Enables integration with web frameworks, REST APIs, or messaging systems",
                    "Requires design of appropriate message formats"
                ],
                alternatives_considered=[
                    "Direct web controller integration",
                    "WebSocket-based real-time communication",
                    "Traditional servlet-based approach",
                    "GraphQL for flexible data querying"
                ]
            ))
    
    def _get_java_pattern_description(self, cmd_type: CicsCommandType) -> str:
        """Get description of Java pattern for CICS command type"""
        patterns = {
            CicsCommandType.READ: "JPA Repository findById()",
            CicsCommandType.WRITE: "JPA Repository save()",
            CicsCommandType.REWRITE: "JPA Repository save() (update)",
            CicsCommandType.DELETE: "JPA Repository deleteById()",
            CicsCommandType.LINK: "Spring Service method call",
            CicsCommandType.XCTL: "Spring Service call (new transaction)",
            CicsCommandType.SEND: "Message response handling",
            CicsCommandType.RECEIVE: "Message request processing",
            CicsCommandType.SYNCPOINT: "Transaction commit (flush)",
            CicsCommandType.ROLLBACK: "Transaction rollback",
            CicsCommandType.RETURN: "Method return",
        }
        return patterns.get(cmd_type, "Custom implementation")
    
    def _generate_command_type_documentation(self, cmd_type: CicsCommandType, commands: List[CicsCommand]) -> str:
        """Generate documentation for a specific command type"""
        doc = f"**Pattern:** {self._get_java_pattern_description(cmd_type)}\n\n"
        doc += f"**Occurrences:** {len(commands)}\n\n"
        
        # Show example conversion
        if commands:
            example_cmd = commands[0]
            doc += "**Example Conversion:**\n\n"
            doc += "```cobol\n"
            doc += f"EXEC CICS {cmd_type.value}"
            for param in example_cmd.parameters:
                doc += f" {param.name}({param.value})"
            doc += " END-EXEC\n"
            doc += "```\n\n"
            
            doc += "```java\n"
            doc += self._generate_example_java_code(example_cmd)
            doc += "\n```\n\n"
        
        return doc
    
    def _generate_example_java_code(self, command: CicsCommand) -> str:
        """Generate example Java code for a CICS command"""
        if command.command_type == CicsCommandType.READ:
            return f"""@Transactional(readOnly = true)
public CustomerEntity readCustomer(String customerId) {{
    return customerRepository.findById(customerId)
        .orElseThrow(() -> new CicsFileNotFoundException("Customer not found"));
}}"""
        
        elif command.command_type == CicsCommandType.WRITE:
            return f"""@Transactional
public void writeCustomer(CustomerEntity customer) {{
    customerRepository.save(customer);
}}"""
        
        elif command.command_type == CicsCommandType.LINK:
            return f"""@Transactional
public ValidationResult linkValidation(ValidationRequest request) {{
    return validationService.validateCustomer(request);
}}"""
        
        elif command.command_type == CicsCommandType.SYNCPOINT:
            return f"""@Transactional
public void commitTransaction() {{
    entityManager.flush(); // Ensure changes are written
    // Spring handles actual commit at method boundary
}}"""
        
        else:
            return f"// {command.command_type.value} implementation"
    
    def _identify_frameworks_used(self, cics_ir: CicsIR) -> List[Dict[str, Any]]:
        """Identify Java frameworks used in the conversion"""
        frameworks = []
        
        # Spring Framework (always used)
        frameworks.append({
            "name": "Spring Framework",
            "purpose": "Dependency injection, transaction management, and application context",
            "usage": "Core framework for managing application components and cross-cutting concerns",
            "dependencies": [
                "org.springframework:spring-context",
                "org.springframework:spring-tx",
                "org.springframework.boot:spring-boot-starter"
            ],
            "configuration": "Java-based configuration with @Configuration classes"
        })
        
        # Spring Data JPA (if file operations present)
        if any(cmd.command_type in [CicsCommandType.READ, CicsCommandType.WRITE, CicsCommandType.REWRITE, CicsCommandType.DELETE] 
               for cmd in cics_ir.commands):
            frameworks.append({
                "name": "Spring Data JPA",
                "purpose": "Data access layer for CICS file operations",
                "usage": "Repository pattern for CRUD operations on CICS files converted to database tables",
                "dependencies": [
                    "org.springframework.boot:spring-boot-starter-data-jpa",
                    "org.hibernate:hibernate-core"
                ],
                "configuration": "Entity classes with JPA annotations, repository interfaces"
            })
        
        # Spring Transaction (if transaction commands present)
        if any(cmd.command_type in [CicsCommandType.SYNCPOINT, CicsCommandType.ROLLBACK] 
               for cmd in cics_ir.commands):
            frameworks.append({
                "name": "Spring Transaction Management",
                "purpose": "Declarative transaction management for CICS transaction boundaries",
                "usage": "@Transactional annotations on service methods, programmatic transaction control",
                "dependencies": [
                    "org.springframework:spring-tx",
                    "org.springframework:spring-orm"
                ],
                "configuration": "@EnableTransactionManagement, PlatformTransactionManager bean"
            })
        
        # Bean Validation (for data validation)
        frameworks.append({
            "name": "Bean Validation (Jakarta Validation)",
            "purpose": "Data validation for COBOL data structures converted to Java objects",
            "usage": "Validation annotations on entity fields, method parameter validation",
            "dependencies": [
                "jakarta.validation:jakarta.validation-api",
                "org.hibernate.validator:hibernate-validator"
            ],
            "configuration": "Validation annotations on entity classes"
        })
        
        return frameworks
    
    def _format_list(self, items: List[str], empty_message: str) -> str:
        """Format a list of items for documentation"""
        if not items:
            return f"- {empty_message}"
        return "\n".join(f"- {item}" for item in items)
    
    def generate_complete_documentation_package(self, cics_ir: CicsIR, program_name: str) -> Dict[str, str]:
        """Generate complete documentation package for CICS conversion"""
        docs = {}
        
        # Main overview document
        docs["CICS_Conversion_Overview.md"] = self.generate_conversion_overview(cics_ir, program_name)
        
        # Architectural Decision Records
        docs["Architectural_Decision_Records.md"] = self.generate_architectural_decision_records(cics_ir)
        
        # Command mapping guide
        docs["CICS_Command_Mapping_Guide.md"] = self.generate_command_mapping_guide(cics_ir)
        
        # Framework documentation
        docs["Java_Frameworks_Used.md"] = self.generate_framework_documentation(cics_ir)
        
        # Individual command rationales (as code comments)
        for i, command in enumerate(cics_ir.commands):
            docs[f"Command_{i+1:03d}_Rationale.txt"] = self.generate_conversion_rationale(command)
        
        return docs