"""
CICS Code Generation Templates

Generates Java code patterns for CICS commands, integrating with Spring Transaction
management and enterprise patterns.
"""

from __future__ import annotations
from typing import Dict, Any, List, Optional, Set
from dataclasses import dataclass
from pathlib import Path
import re

import jinja2

from .advanced_ir_models import (
    CicsCommand, CicsCommandType, CicsParameter, CicsResourceType,
    TransactionBoundary, ProgramLink, TerminalIO, CicsIR
)


@dataclass
class CicsJavaPattern:
    """Represents a Java code pattern for a CICS command"""
    command_type: CicsCommandType
    java_method_template: str
    required_imports: Set[str]
    spring_annotations: List[str]
    error_handling_template: str
    documentation_template: str


class CicsCodeGenerator:
    """Generates Java code patterns for CICS commands"""
    
    def __init__(self, base_package: str = "com.company.cobol"):
        self.base_package = base_package
        self.cics_patterns = self._initialize_cics_patterns()
        self.required_imports = set()
        self.generated_methods = []
    
    def _initialize_cics_patterns(self) -> Dict[CicsCommandType, CicsJavaPattern]:
        """Initialize CICS command to Java pattern mappings"""
        patterns = {}
        
        # CICS READ command pattern
        patterns[CicsCommandType.READ] = CicsJavaPattern(
            command_type=CicsCommandType.READ,
            java_method_template="""
    /**
     * CICS READ operation converted to Java
     * Original COBOL: EXEC CICS READ FILE({file_name}) INTO({into_var}) {parameters} END-EXEC
     */
    @Transactional
    public {return_type} cicsRead{file_name_camel}({method_params}) {{
        try {{
            // CICS READ converted to JPA repository operation
            {entity_class} entity = {repository_name}.findById({key_param})
                .orElseThrow(() -> new CicsFileNotFoundException("Record not found in {file_name}"));
            
            // Map entity to COBOL data structure
            {mapping_code}
            
            return entity;
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "org.springframework.beans.factory.annotation.Autowired",
                "jakarta.persistence.EntityNotFoundException"
            },
            spring_annotations=["@Transactional"],
            error_handling_template="""
            // CICS error handling - map to RESP codes
            if ({resp_field} != null) {{
                {resp_field}.setValue(CicsResponseCodes.{error_code});
            }}
            throw new CicsOperationException("CICS READ failed", e);""",
            documentation_template="""
     * Converted from CICS READ command
     * File: {file_name}
     * Into: {into_variable}
     * Error handling: {error_handling_info}"""
        )
        
        # CICS WRITE command pattern
        patterns[CicsCommandType.WRITE] = CicsJavaPattern(
            command_type=CicsCommandType.WRITE,
            java_method_template="""
    /**
     * CICS WRITE operation converted to Java
     * Original COBOL: EXEC CICS WRITE FILE({file_name}) FROM({from_var}) {parameters} END-EXEC
     */
    @Transactional
    public void cicsWrite{file_name_camel}({method_params}) {{
        try {{
            // CICS WRITE converted to JPA repository operation
            {entity_class} entity = new {entity_class}();
            
            // Map COBOL data structure to entity
            {mapping_code}
            
            {repository_name}.save(entity);
            
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "org.springframework.beans.factory.annotation.Autowired"
            },
            spring_annotations=["@Transactional"],
            error_handling_template="""
            // CICS error handling - map to RESP codes
            if ({resp_field} != null) {{
                {resp_field}.setValue(CicsResponseCodes.{error_code});
            }}
            throw new CicsOperationException("CICS WRITE failed", e);""",
            documentation_template="""
     * Converted from CICS WRITE command
     * File: {file_name}
     * From: {from_variable}
     * Error handling: {error_handling_info}"""
        )
        
        # CICS SEND command pattern
        patterns[CicsCommandType.SEND] = CicsJavaPattern(
            command_type=CicsCommandType.SEND,
            java_method_template="""
    /**
     * CICS SEND operation converted to Java
     * Original COBOL: EXEC CICS SEND MAP({map_name}) MAPSET({mapset_name}) {parameters} END-EXEC
     */
    @Transactional
    public void cicsSend{map_name_camel}({method_params}) {{
        try {{
            // CICS SEND converted to message/response handling
            {response_class} response = new {response_class}();
            
            // Map COBOL data to response
            {mapping_code}
            
            // Send response (implementation depends on UI framework)
            messageService.sendResponse(response);
            
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "org.springframework.beans.factory.annotation.Autowired"
            },
            spring_annotations=["@Transactional"],
            error_handling_template="""
            // CICS error handling for terminal I/O
            if ({resp_field} != null) {{
                {resp_field}.setValue(CicsResponseCodes.{error_code});
            }}
            throw new CicsTerminalException("CICS SEND failed", e);""",
            documentation_template="""
     * Converted from CICS SEND command
     * Map: {map_name}
     * Mapset: {mapset_name}
     * Error handling: {error_handling_info}"""
        )
        
        # CICS RECEIVE command pattern
        patterns[CicsCommandType.RECEIVE] = CicsJavaPattern(
            command_type=CicsCommandType.RECEIVE,
            java_method_template="""
    /**
     * CICS RECEIVE operation converted to Java
     * Original COBOL: EXEC CICS RECEIVE MAP({map_name}) MAPSET({mapset_name}) {parameters} END-EXEC
     */
    @Transactional
    public {return_type} cicsReceive{map_name_camel}({method_params}) {{
        try {{
            // CICS RECEIVE converted to request/input handling
            {request_class} request = messageService.receiveRequest({request_class}.class);
            
            // Map request to COBOL data structure
            {mapping_code}
            
            return request;
            
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "org.springframework.beans.factory.annotation.Autowired"
            },
            spring_annotations=["@Transactional"],
            error_handling_template="""
            // CICS error handling for terminal I/O
            if ({resp_field} != null) {{
                {resp_field}.setValue(CicsResponseCodes.{error_code});
            }}
            throw new CicsTerminalException("CICS RECEIVE failed", e);""",
            documentation_template="""
     * Converted from CICS RECEIVE command
     * Map: {map_name}
     * Mapset: {mapset_name}
     * Error handling: {error_handling_info}"""
        )
        
        # CICS LINK command pattern
        patterns[CicsCommandType.LINK] = CicsJavaPattern(
            command_type=CicsCommandType.LINK,
            java_method_template="""
    /**
     * CICS LINK operation converted to Java
     * Original COBOL: EXEC CICS LINK PROGRAM({program_name}) COMMAREA({commarea}) {parameters} END-EXEC
     */
    @Transactional
    public {return_type} cicsLink{program_name_camel}({method_params}) {{
        try {{
            // CICS LINK converted to service method call
            {service_result} result = {service_name}.{method_name}({commarea_param});
            
            // Handle return data
            {return_handling}
            
            return result;
            
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "org.springframework.beans.factory.annotation.Autowired"
            },
            spring_annotations=["@Transactional"],
            error_handling_template="""
            // CICS error handling for program linkage
            if ({resp_field} != null) {{
                {resp_field}.setValue(CicsResponseCodes.{error_code});
            }}
            throw new CicsProgramException("CICS LINK failed", e);""",
            documentation_template="""
     * Converted from CICS LINK command
     * Program: {program_name}
     * Commarea: {commarea_info}
     * Error handling: {error_handling_info}"""
        )
        
        # CICS SYNCPOINT command pattern
        patterns[CicsCommandType.SYNCPOINT] = CicsJavaPattern(
            command_type=CicsCommandType.SYNCPOINT,
            java_method_template="""
    /**
     * CICS SYNCPOINT operation converted to Java
     * Original COBOL: EXEC CICS SYNCPOINT {parameters} END-EXEC
     */
    @Transactional
    public void cicsSyncpoint() {{
        try {{
            // CICS SYNCPOINT converted to transaction commit
            // Spring will handle the actual commit at method boundary
            // This is a marker for explicit commit point
            transactionManager.flush();
            
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "jakarta.persistence.EntityManager",
                "org.springframework.beans.factory.annotation.Autowired"
            },
            spring_annotations=["@Transactional"],
            error_handling_template="""
            // CICS error handling for transaction control
            throw new CicsTransactionException("CICS SYNCPOINT failed", e);""",
            documentation_template="""
     * Converted from CICS SYNCPOINT command
     * Commits current transaction
     * Error handling: {error_handling_info}"""
        )
        
        # CICS ROLLBACK command pattern
        patterns[CicsCommandType.ROLLBACK] = CicsJavaPattern(
            command_type=CicsCommandType.ROLLBACK,
            java_method_template="""
    /**
     * CICS ROLLBACK operation converted to Java
     * Original COBOL: EXEC CICS ROLLBACK {parameters} END-EXEC
     */
    @Transactional
    public void cicsRollback() {{
        try {{
            // CICS ROLLBACK converted to transaction rollback
            TransactionAspectSupport.currentTransactionStatus().setRollbackOnly();
            
        }} catch (Exception e) {{
            {error_handling}
        }}
    }}""",
            required_imports={
                "org.springframework.transaction.annotation.Transactional",
                "org.springframework.transaction.interceptor.TransactionAspectSupport"
            },
            spring_annotations=["@Transactional"],
            error_handling_template="""
            // CICS error handling for transaction control
            throw new CicsTransactionException("CICS ROLLBACK failed", e);""",
            documentation_template="""
     * Converted from CICS ROLLBACK command
     * Rolls back current transaction
     * Error handling: {error_handling_info}"""
        )

        # ---- Queue Operation Patterns ----
        _queue_imports = {
            "org.springframework.beans.factory.annotation.Autowired",
            f"{self.base_package}.exceptions.CicsQueueException",
            f"{self.base_package}.exceptions.CicsResponseCodes",
            f"{self.base_package}.util.QueueDataSerializer",
        }
        _queue_doc = "Converted from CICS {cmd} command — delegates to CicsQueueService"

        # WRITEQ_TS
        patterns[CicsCommandType.WRITEQ_TS] = CicsJavaPattern(
            command_type=CicsCommandType.WRITEQ_TS,
            java_method_template="__QUEUE_CALLABLE__",
            required_imports=_queue_imports,
            spring_annotations=[],
            error_handling_template="",
            documentation_template=_queue_doc.format(cmd="WRITEQ TS"),
        )

        # READQ_TS
        patterns[CicsCommandType.READQ_TS] = CicsJavaPattern(
            command_type=CicsCommandType.READQ_TS,
            java_method_template="__QUEUE_CALLABLE__",
            required_imports=_queue_imports,
            spring_annotations=[],
            error_handling_template="",
            documentation_template=_queue_doc.format(cmd="READQ TS"),
        )

        # DELETEQ_TS
        patterns[CicsCommandType.DELETEQ_TS] = CicsJavaPattern(
            command_type=CicsCommandType.DELETEQ_TS,
            java_method_template="__QUEUE_CALLABLE__",
            required_imports=_queue_imports,
            spring_annotations=[],
            error_handling_template="",
            documentation_template=_queue_doc.format(cmd="DELETEQ TS"),
        )

        # WRITEQ_TD
        patterns[CicsCommandType.WRITEQ_TD] = CicsJavaPattern(
            command_type=CicsCommandType.WRITEQ_TD,
            java_method_template="__QUEUE_CALLABLE__",
            required_imports=_queue_imports,
            spring_annotations=[],
            error_handling_template="",
            documentation_template=_queue_doc.format(cmd="WRITEQ TD"),
        )

        # READQ_TD
        patterns[CicsCommandType.READQ_TD] = CicsJavaPattern(
            command_type=CicsCommandType.READQ_TD,
            java_method_template="__QUEUE_CALLABLE__",
            required_imports=_queue_imports,
            spring_annotations=[],
            error_handling_template="",
            documentation_template=_queue_doc.format(cmd="READQ TD"),
        )

        # DELETEQ_TD
        patterns[CicsCommandType.DELETEQ_TD] = CicsJavaPattern(
            command_type=CicsCommandType.DELETEQ_TD,
            java_method_template="__QUEUE_CALLABLE__",
            required_imports=_queue_imports,
            spring_annotations=[],
            error_handling_template="",
            documentation_template=_queue_doc.format(cmd="DELETEQ TD"),
        )

        return patterns
    
    # Queue command types used to detect whether CicsQueueService dependency is needed
    _QUEUE_COMMAND_TYPES = frozenset({
        CicsCommandType.WRITEQ_TS,
        CicsCommandType.READQ_TS,
        CicsCommandType.DELETEQ_TS,
        CicsCommandType.WRITEQ_TD,
        CicsCommandType.READQ_TD,
        CicsCommandType.DELETEQ_TD,
    })

    def generate_cics_service_class(self, cics_ir: CicsIR, class_name: str) -> str:
        """Generate a complete CICS service class from CICS IR"""
        self.required_imports.clear()
        self.generated_methods.clear()
        
        # Add base imports
        self.required_imports.update([
            "org.springframework.stereotype.Service",
            "org.springframework.transaction.annotation.Transactional",
            "org.springframework.beans.factory.annotation.Autowired",
            f"{self.base_package}.exceptions.CicsOperationException",
            f"{self.base_package}.exceptions.CicsResponseCodes"
        ])

        # Check if any queue commands are present and add queue service import
        has_queue_commands = any(
            cmd.command_type in self._QUEUE_COMMAND_TYPES
            for cmd in cics_ir.commands
        )
        if has_queue_commands:
            self.required_imports.add(
                f"{self.base_package}.service.CicsQueueService"
            )
        
        # Generate methods for each CICS command
        for command in cics_ir.commands:
            method_code = self._generate_cics_method(command)
            if method_code:
                self.generated_methods.append(method_code)
        
        # Generate class template
        imports_section = self._format_imports()
        methods_section = "\n\n".join(self.generated_methods)
        
        class_template = f"""package {self.base_package}.services;

{imports_section}

/**
 * CICS Service Class
 * Generated from COBOL CICS commands
 * 
 * This service provides Java equivalents for CICS operations using:
 * - Spring Transaction management for CICS transaction boundaries
 * - JPA repositories for CICS file operations
 * - Service calls for CICS program linkage
 * - Message handling for CICS terminal I/O
 */
@Service
@Transactional
public class {class_name} {{

    // Repository dependencies for CICS file operations
{self._generate_repository_dependencies(cics_ir)}

    // Service dependencies for CICS program links
{self._generate_service_dependencies(cics_ir)}

    // Queue service dependency for CICS TS/TD queue operations
{self._generate_queue_service_dependency(cics_ir)}

    // Message service for CICS terminal I/O
    @Autowired
    private CicsMessageService messageService;

    // Transaction manager for explicit transaction control
    @Autowired
    private EntityManager entityManager;

{methods_section}

    // CICS Response Code utilities
{self._generate_response_code_utilities()}
}}"""
        
        return class_template
    
    def _generate_cics_method(self, command: CicsCommand) -> Optional[str]:
        """Generate Java method for a single CICS command"""
        pattern = self.cics_patterns.get(command.command_type)
        if not pattern:
            return self._generate_unsupported_command_method(command)
        
        # Add pattern imports
        self.required_imports.update(pattern.required_imports)
        
        # Queue commands use a callable-style generator instead of .format()
        if pattern.java_method_template == "__QUEUE_CALLABLE__":
            return self._generate_queue_method(command)
        
        # Extract parameters for template substitution
        template_params = self._extract_template_parameters(command)
        
        # Generate method code
        try:
            method_code = pattern.java_method_template.format(**template_params)
            return method_code
        except KeyError as e:
            # Handle missing template parameters
            return self._generate_fallback_method(command, f"Missing template parameter: {e}")
    
    def _extract_template_parameters(self, command: CicsCommand) -> Dict[str, str]:
        """Extract parameters from CICS command for template substitution"""
        params = {
            "command_type": command.command_type.value,
            "line_number": str(command.line_number or 0),
            "error_handling": self._generate_error_handling(command),
            "method_params": self._generate_method_parameters(command),
            "return_type": self._determine_return_type(command)
        }
        
        # Extract command-specific parameters
        param_dict = {p.name: p.value for p in command.parameters}
        
        if command.command_type in [CicsCommandType.READ, CicsCommandType.WRITE]:
            file_name = param_dict.get("FILE", "UNKNOWN_FILE")
            params.update({
                "file_name": file_name,
                "file_name_camel": self._to_camel_case(file_name),
                "entity_class": f"{self._to_pascal_case(file_name)}Entity",
                "repository_name": f"{self._to_camel_case(file_name)}Repository",
                "key_param": "id",  # Default, should be extracted from context
                "mapping_code": self._generate_mapping_code(command),
            })
            
            if command.command_type == CicsCommandType.READ:
                params["into_var"] = param_dict.get("INTO", "record")
            else:  # WRITE
                params["from_var"] = param_dict.get("FROM", "record")
        
        elif command.command_type in [CicsCommandType.SEND, CicsCommandType.RECEIVE]:
            map_name = param_dict.get("MAP", "UNKNOWN_MAP")
            mapset_name = param_dict.get("MAPSET", "UNKNOWN_MAPSET")
            params.update({
                "map_name": map_name,
                "map_name_camel": self._to_camel_case(map_name),
                "mapset_name": mapset_name,
                "response_class": f"{self._to_pascal_case(map_name)}Response",
                "request_class": f"{self._to_pascal_case(map_name)}Request",
                "mapping_code": self._generate_mapping_code(command),
            })
        
        elif command.command_type == CicsCommandType.LINK:
            program_name = param_dict.get("PROGRAM", "UNKNOWN_PROGRAM")
            params.update({
                "program_name": program_name,
                "program_name_camel": self._to_camel_case(program_name),
                "service_name": f"{self._to_camel_case(program_name)}Service",
                "method_name": f"execute{self._to_pascal_case(program_name)}",
                "commarea_param": param_dict.get("COMMAREA", "commarea"),
                "service_result": f"{self._to_pascal_case(program_name)}Result",
                "return_handling": "// Return handling implementation needed",
            })
        
        return params
    
    def _generate_error_handling(self, command: CicsCommand) -> str:
        """Generate error handling code for CICS command"""
        if command.resp_field:
            return f"""
            // Set CICS response code
            {command.resp_field}.setValue(CicsResponseCodes.getErrorCode(e));
            logger.error("CICS {command.command_type.value} failed at line {command.line_number}", e);"""
        else:
            return f"""
            logger.error("CICS {command.command_type.value} failed at line {command.line_number}", e);
            throw new CicsOperationException("CICS operation failed", e);"""

    # ------------------------------------------------------------------
    # Queue command code generation helpers
    # ------------------------------------------------------------------

    def _resolve_queue_name(self, command: CicsCommand) -> str:
        """Resolve the Java expression for the QUEUE parameter.

        When ``CicsParameter.is_expression`` is ``True`` the queue name comes
        from a working-storage variable, so we emit ``ctx.get<PascalName>()``
        using the same variable-mapping lookup as CICS READ/WRITE filename
        handling.  When ``False`` the value is a string literal and we emit it
        directly as a quoted Java string.
        """
        for p in command.parameters:
            if p.name == "QUEUE":
                if p.is_expression:
                    # Variable reference — use ctx getter (same as file-name handling)
                    getter = f"ctx.get{self._to_pascal_case(p.value)}()"
                    return getter
                else:
                    # Literal string
                    return f'"{p.value}"'
        # Fallback — use resource_name if QUEUE param missing
        return f'"{command.resource_name or "UNKNOWN"}"'

    def _generate_queue_method(self, command: CicsCommand) -> str:
        """Generate Java method body for a queue command.

        Produces the correct ``cicsQueueService.*`` call based on the
        ``CicsCommandType`` and the presence of modifier flags (REWRITE,
        NEXT).  FROM parameters are wrapped with
        ``QueueDataSerializer.toBytes()``, INTO parameters are assigned via
        ``QueueDataSerializer.fromBytes()``.  RESP error handling is included
        when ``resp_field`` is set.
        """
        param_dict: Dict[str, CicsParameter] = {
            p.name: p for p in command.parameters
        }
        queue_expr = self._resolve_queue_name(command)
        cmd = command.command_type
        line = command.line_number or 0

        # Resolve FROM / INTO variable names
        from_var = param_dict["FROM"].value if "FROM" in param_dict else "data"
        into_var = param_dict["INTO"].value if "INTO" in param_dict else "intoVar"
        item_param = param_dict.get("ITEM")
        item_expr = (
            f"ctx.get{self._to_pascal_case(item_param.value)}()"
            if item_param and item_param.is_expression
            else (item_param.value if item_param else "1")
        )
        has_rewrite = "REWRITE" in param_dict
        has_next = "NEXT" in param_dict

        # Build the core service call
        if cmd == CicsCommandType.WRITEQ_TS:
            if has_rewrite:
                call = (
                    f"cicsQueueService.rewriteTsQueue({queue_expr}, "
                    f"{item_expr}, QueueDataSerializer.toBytes({from_var}))"
                )
            else:
                call = (
                    f"cicsQueueService.writeTsQueue({queue_expr}, "
                    f"QueueDataSerializer.toBytes({from_var}))"
                )
        elif cmd == CicsCommandType.READQ_TS:
            if has_next:
                call = f"cicsQueueService.readNextTsQueue({queue_expr})"
            else:
                call = f"cicsQueueService.readTsQueue({queue_expr}, {item_expr})"
        elif cmd == CicsCommandType.DELETEQ_TS:
            call = f"cicsQueueService.deleteTsQueue({queue_expr})"
        elif cmd == CicsCommandType.WRITEQ_TD:
            call = (
                f"cicsQueueService.writeTdQueue({queue_expr}, "
                f"QueueDataSerializer.toBytes({from_var}))"
            )
        elif cmd == CicsCommandType.READQ_TD:
            call = f"cicsQueueService.readTdQueue({queue_expr})"
        elif cmd == CicsCommandType.DELETEQ_TD:
            call = f"cicsQueueService.deleteTdQueue({queue_expr})"
        else:
            call = f"// Unsupported queue command: {cmd.value}"

        # Build the try-body: for READ commands with INTO, wrap result
        is_read = cmd in (
            CicsCommandType.READQ_TS,
            CicsCommandType.READQ_TD,
        )
        if is_read and "INTO" in param_dict:
            try_body = (
                f"byte[] _qData = {call};\n"
                f"            {into_var} = QueueDataSerializer.fromBytes(_qData);"
            )
        else:
            try_body = f"{call};"

        # Build catch block
        if command.resp_field:
            catch_block = (
                f"}} catch (CicsQueueException e) {{\n"
                f"            {command.resp_field}.setValue(CicsResponseCodes.getErrorCode(e));\n"
                f"        }}"
            )
        else:
            catch_block = (
                f"}} catch (CicsQueueException e) {{\n"
                f"            throw e;\n"
                f"        }}"
            )

        method_name = f"cics{self._to_pascal_case(cmd.value)}"
        return (
            f"\n"
            f"    /**\n"
            f"     * CICS {cmd.value} operation converted to Java\n"
            f"     * Original COBOL at line {line}\n"
            f"     */\n"
            f"    public void {method_name}() {{\n"
            f"        try {{\n"
            f"            {try_body}\n"
            f"        {catch_block}\n"
            f"    }}"
        )
    
    def _generate_method_parameters(self, command: CicsCommand) -> str:
        """Generate method parameters based on CICS command"""
        params = []
        
        # Add parameters based on command type
        if command.command_type == CicsCommandType.READ:
            params.append("String recordKey")
            for param in command.parameters:
                if param.name == "INTO":
                    params.append(f"{self._get_java_type(param.value)} {param.value}")
        
        elif command.command_type == CicsCommandType.WRITE:
            for param in command.parameters:
                if param.name == "FROM":
                    params.append(f"{self._get_java_type(param.value)} {param.value}")
        
        elif command.command_type in [CicsCommandType.SEND, CicsCommandType.RECEIVE]:
            params.append("Object mapData")
        
        elif command.command_type == CicsCommandType.LINK:
            for param in command.parameters:
                if param.name == "COMMAREA":
                    params.append(f"Object {param.value}")
        
        # Add RESP parameter if present
        if command.resp_field:
            params.append(f"CobolField {command.resp_field}")
        
        return ", ".join(params) if params else ""
    
    def _determine_return_type(self, command: CicsCommand) -> str:
        """Determine return type for CICS method"""
        if command.command_type == CicsCommandType.READ:
            return "Object"  # Should be specific entity type
        elif command.command_type == CicsCommandType.RECEIVE:
            return "Object"  # Should be specific request type
        elif command.command_type == CicsCommandType.LINK:
            return "Object"  # Should be specific result type
        else:
            return "void"
    
    def _generate_mapping_code(self, command: CicsCommand) -> str:
        """Generate data mapping code for CICS command"""
        return "// Data mapping implementation needed - convert between COBOL and Java structures"
    
    def _get_java_type(self, cobol_var: str) -> str:
        """Get Java type for COBOL variable (simplified)"""
        return "Object"  # Should be enhanced with actual type mapping
    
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
    
    def _generate_unsupported_command_method(self, command: CicsCommand) -> str:
        """Generate placeholder method for unsupported CICS commands"""
        method_name = f"cics{command.command_type.value.capitalize()}Unsupported"
        return f"""
    /**
     * Unsupported CICS command: {command.command_type.value}
     * Original COBOL at line {command.line_number}
     * TODO: Implement conversion for this CICS command
     */
    public void {method_name}() {{
        throw new UnsupportedOperationException("CICS {command.command_type.value} not yet implemented");
    }}"""
    
    def _generate_fallback_method(self, command: CicsCommand, error_msg: str) -> str:
        """Generate fallback method when template generation fails"""
        method_name = f"cics{command.command_type.value.capitalize()}Fallback"
        return f"""
    /**
     * Fallback method for CICS command: {command.command_type.value}
     * Original COBOL at line {command.line_number}
     * Generation error: {error_msg}
     */
    public void {method_name}() {{
        // TODO: Implement proper conversion
        logger.warn("Using fallback implementation for CICS {command.command_type.value}");
    }}"""
    
    def _format_imports(self) -> str:
        """Format import statements"""
        if not self.required_imports:
            return ""
        
        sorted_imports = sorted(self.required_imports)
        return "\n".join(f"import {imp};" for imp in sorted_imports)
    
    def _generate_repository_dependencies(self, cics_ir: CicsIR) -> str:
        """Generate repository dependency declarations"""
        repositories = set()
        
        for command in cics_ir.commands:
            if command.command_type in [CicsCommandType.READ, CicsCommandType.WRITE]:
                if command.resource_name:
                    repo_name = f"{self._to_camel_case(command.resource_name)}Repository"
                    repo_type = f"{self._to_pascal_case(command.resource_name)}Repository"
                    repositories.add(f"    @Autowired\n    private {repo_type} {repo_name};")
        
        return "\n\n".join(repositories) if repositories else "    // No repository dependencies needed"
    
    def _generate_service_dependencies(self, cics_ir: CicsIR) -> str:
        """Generate service dependency declarations for CICS LINK commands"""
        services = set()
        
        for command in cics_ir.commands:
            if command.command_type == CicsCommandType.LINK:
                if command.resource_name:
                    service_name = f"{self._to_camel_case(command.resource_name)}Service"
                    service_type = f"{self._to_pascal_case(command.resource_name)}Service"
                    services.add(f"    @Autowired\n    private {service_type} {service_name};")
        
        return "\n\n".join(services) if services else "    // No service dependencies needed"

    def _generate_queue_service_dependency(self, cics_ir: CicsIR) -> str:
        """Generate CicsQueueService dependency when any queue command is present."""
        has_queue = any(
            cmd.command_type in self._QUEUE_COMMAND_TYPES
            for cmd in cics_ir.commands
        )
        if has_queue:
            return "    @Autowired\n    private CicsQueueService cicsQueueService;"
        return "    // No queue service dependency needed"
    
    def _generate_response_code_utilities(self) -> str:
        """Generate CICS response code utility methods"""
        return """
    /**
     * Utility method to handle CICS response codes
     */
    private void setCicsResponse(CobolField respField, String responseCode) {
        if (respField != null) {
            respField.setValue(responseCode);
        }
    }
    
    /**
     * Utility method to check if CICS operation was successful
     */
    private boolean isCicsSuccess(String responseCode) {
        return "NORMAL".equals(responseCode);
    }"""
    
    def generate_cics_exception_classes(self) -> Dict[str, str]:
        """Generate CICS-specific exception classes"""
        exceptions = {}
        
        # Base CICS exception
        exceptions["CicsOperationException.java"] = f"""package {self.base_package}.exceptions;

/**
 * Base exception for CICS operations
 */
public class CicsOperationException extends RuntimeException {{
    
    public CicsOperationException(String message) {{
        super(message);
    }}
    
    public CicsOperationException(String message, Throwable cause) {{
        super(message, cause);
    }}
}}"""
        
        # File operation exception
        exceptions["CicsFileNotFoundException.java"] = f"""package {self.base_package}.exceptions;

/**
 * Exception for CICS file not found conditions
 */
public class CicsFileNotFoundException extends CicsOperationException {{
    
    public CicsFileNotFoundException(String message) {{
        super(message);
    }}
}}"""
        
        # Program exception
        exceptions["CicsProgramException.java"] = f"""package {self.base_package}.exceptions;

/**
 * Exception for CICS program linkage errors
 */
public class CicsProgramException extends CicsOperationException {{
    
    public CicsProgramException(String message) {{
        super(message);
    }}
    
    public CicsProgramException(String message, Throwable cause) {{
        super(message, cause);
    }}
}}"""
        
        # Terminal exception
        exceptions["CicsTerminalException.java"] = f"""package {self.base_package}.exceptions;

/**
 * Exception for CICS terminal I/O errors
 */
public class CicsTerminalException extends CicsOperationException {{
    
    public CicsTerminalException(String message) {{
        super(message);
    }}
    
    public CicsTerminalException(String message, Throwable cause) {{
        super(message, cause);
    }}
}}"""
        
        # Transaction exception
        exceptions["CicsTransactionException.java"] = f"""package {self.base_package}.exceptions;

/**
 * Exception for CICS transaction control errors
 */
public class CicsTransactionException extends CicsOperationException {{
    
    public CicsTransactionException(String message) {{
        super(message);
    }}
    
    public CicsTransactionException(String message, Throwable cause) {{
        super(message, cause);
    }}
}}"""
        
        # Queue exception
        exceptions["CicsQueueException.java"] = f"""package {self.base_package}.exceptions;

/**
 * Exception for CICS queue operation errors (TS and TD queues)
 * Carries a responseCode corresponding to CICS RESP values (QIDERR, ITEMERR, NOSPACE).
 */
public class CicsQueueException extends CicsOperationException {{

    private final String responseCode;

    public CicsQueueException(String message, String responseCode) {{
        super(message);
        this.responseCode = responseCode;
    }}

    public String getResponseCode() {{
        return responseCode;
    }}
}}"""

        # Queue data serializer utility
        exceptions["QueueDataSerializer.java"] = f"""package {self.base_package}.util;

import java.nio.charset.StandardCharsets;

/**
 * Utility class for converting between String and byte[] for CICS queue data.
 * Uses UTF-8 encoding for all conversions.
 */
public class QueueDataSerializer {{

    private QueueDataSerializer() {{
        // Utility class — not instantiable
    }}

    /**
     * Convert a String to byte[] using UTF-8 encoding.
     */
    public static byte[] toBytes(String s) {{
        if (s == null) {{
            return new byte[0];
        }}
        return s.getBytes(StandardCharsets.UTF_8);
    }}

    /**
     * Convert a byte[] to String using UTF-8 encoding.
     */
    public static String fromBytes(byte[] data) {{
        if (data == null) {{
            return "";
        }}
        return new String(data, StandardCharsets.UTF_8);
    }}
}}"""

        # Response codes utility
        exceptions["CicsResponseCodes.java"] = f"""package {self.base_package}.exceptions;

/**
 * CICS Response Codes utility class
 */
public class CicsResponseCodes {{
    
    public static final String NORMAL = "00";
    public static final String NOTFND = "01";
    public static final String DUPKEY = "02";
    public static final String INVREQ = "16";
    public static final String IOERR = "17";
    public static final String NOSPACE = "18";
    public static final String NOTOPEN = "19";
    public static final String ITEMERR = "26";
    public static final String QIDERR = "44";
    
    public static String getErrorCode(Exception e) {{
        if (e instanceof CicsFileNotFoundException) {{
            return NOTFND;
        }} else if (e instanceof CicsProgramException) {{
            return INVREQ;
        }} else if (e instanceof CicsTerminalException) {{
            return IOERR;
        }} else if (e instanceof CicsTransactionException) {{
            return INVREQ;
        }} else if (e instanceof CicsQueueException) {{
            return ((CicsQueueException) e).getResponseCode();
        }} else {{
            return IOERR;  // Generic error
        }}
    }}
}}"""
        
        return exceptions
    
    def generate_cics_message_service(self, service_package: Optional[str] = None) -> str:
        """Generate CICS message service for terminal I/O.

        *service_package* must match the directory used by ``write_java_class``
        (typically ``{{shared_package}}.service``), not a loose ``.services`` suffix.
        """
        pkg = (service_package or f"{self.base_package}.shared.service").strip()
        return f"""package {pkg};

import org.springframework.stereotype.Service;

/**
 * CICS Message Service for terminal I/O operations
 * Handles SEND/RECEIVE map operations
 */
@Service
public class CicsMessageService {{
    
    /**
     * Send response to terminal (CICS SEND equivalent)
     */
    public void sendResponse(Object response) {{
        // Implementation depends on UI framework
        // Could be REST response, WebSocket message, etc.
        // TODO: Implement based on application architecture
    }}
    
    /**
     * Receive request from terminal (CICS RECEIVE equivalent)
     */
    public <T> T receiveRequest(Class<T> requestType) {{
        // Implementation depends on UI framework
        // Could be REST request, WebSocket message, etc.
        // TODO: Implement based on application architecture
        return null;
    }}
}}"""

    # TS and TD command type subsets for has_ts/has_td detection
    _TS_COMMAND_TYPES = frozenset({
        CicsCommandType.WRITEQ_TS,
        CicsCommandType.READQ_TS,
        CicsCommandType.DELETEQ_TS,
    })

    _TD_COMMAND_TYPES = frozenset({
        CicsCommandType.WRITEQ_TD,
        CicsCommandType.READQ_TD,
        CicsCommandType.DELETEQ_TD,
    })

    def generate_queue_service(self, cics_ir: CicsIR, config: Dict[str, Any]) -> Optional[str]:
        """Render the CicsQueueService Java class from the Jinja2 template.

        Returns the rendered Java source string, or None if generation is
        skipped (disabled via config or no queue commands in the IR).

        Args:
            cics_ir: The CICS intermediate representation containing commands.
            config: The generation configuration dictionary.

        Returns:
            Rendered Java source for CicsQueueService, or None.
        """
        cics_gen = config.get("cics_generation", {})

        # Check config toggle
        if not cics_gen.get("generate_queue_service", True):
            return None

        # Check if any queue commands exist
        has_queue_commands = any(
            cmd.command_type in self._QUEUE_COMMAND_TYPES
            for cmd in cics_ir.commands
        )
        if not has_queue_commands:
            return None

        # Determine TS/TD presence
        has_ts_queues = any(
            cmd.command_type in self._TS_COMMAND_TYPES
            for cmd in cics_ir.commands
        )
        has_td_queues = any(
            cmd.command_type in self._TD_COMMAND_TYPES
            for cmd in cics_ir.commands
        )

        # Resolve templates directory using pathlib (cross-platform)
        templates_dir = Path(__file__).resolve().parent.parent / "templates"

        # Set up Jinja2 environment
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(templates_dir)),
            trim_blocks=True,
            lstrip_blocks=True,
        )

        template = env.get_template("config/cics_queue_service.java.j2")

        # Render with template parameters
        rendered = template.render(
            package=self.base_package + ".service",
            queue_names=cics_ir.queues_accessed,
            has_ts_queues=has_ts_queues,
            has_td_queues=has_td_queues,
            max_bytes_per_queue=cics_gen.get("queue_max_bytes_per_queue", 0),
            exception_package=self.base_package + ".exceptions",
        )

        return rendered

    def generate_queue_service_it(self, cics_ir: CicsIR, config: Dict[str, Any]) -> Optional[str]:
        """Render the CicsQueueServiceIT JUnit integration test from the Jinja2 template.

        Returns the rendered Java test source string, or None if generation is
        skipped (disabled via config or no queue commands in the IR).

        Args:
            cics_ir: The CICS intermediate representation containing commands.
            config: The generation configuration dictionary.

        Returns:
            Rendered Java source for CicsQueueServiceIT, or None.
        """
        cics_gen = config.get("cics_generation", {})

        # Check config toggle
        if not cics_gen.get("generate_queue_service", True):
            return None

        # Check if any queue commands exist
        has_queue_commands = any(
            cmd.command_type in self._QUEUE_COMMAND_TYPES
            for cmd in cics_ir.commands
        )
        if not has_queue_commands:
            return None

        # Resolve templates directory using pathlib (cross-platform)
        templates_dir = Path(__file__).resolve().parent.parent / "templates"

        # Set up Jinja2 environment
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(templates_dir)),
            trim_blocks=True,
            lstrip_blocks=True,
        )

        template = env.get_template("config/cics_queue_service_it.java.j2")

        # Render with template parameters
        rendered = template.render(
            package=self.base_package + ".service",
            exception_package=self.base_package + ".exceptions",
            util_package=self.base_package + ".util",
        )

        return rendered