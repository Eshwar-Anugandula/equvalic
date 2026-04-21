"""
Tiered prompt building for LLM code generation
Builds context-aware prompts with ground truth from IR.json
"""

import re

import logging

try:
    from utils.config_loader import get_config
except Exception:
    get_config = None

logger = logging.getLogger(__name__)

# Primitive type defaults for null-guard rendering (R4.3)
_PRIMITIVE_DEFAULTS = {
    'int': '0',
    'long': '0L',
    'double': '0.0',
    'float': '0.0f',
    'boolean': 'false',
    'short': '(short) 0',
    'byte': '(byte) 0',
}

_PRIMITIVE_TYPES = set(_PRIMITIVE_DEFAULTS.keys())

# Type coercion mappings for parameter passing in JPA call patterns.
# Key: (host_var_type, repo_param_type) → value: format template with {} placeholder.
_TYPE_COERCIONS = {
    ('String', 'Long'):       'Long.valueOf({})',
    ('String', 'Integer'):    'Integer.valueOf({})',
    ('String', 'int'):        'Integer.parseInt({})',
    ('String', 'long'):       'Long.parseLong({})',
    ('String', 'Short'):      'Short.valueOf({})',
    ('String', 'BigDecimal'): 'new java.math.BigDecimal({})',
    ('Integer', 'Long'):      '{}.longValue()',
    ('Integer', 'String'):    'String.valueOf({})',
    ('Long', 'Integer'):      '{}.intValue()',
    ('Long', 'String'):       'String.valueOf({})',
    ('int', 'Long'):          'Long.valueOf({})',
    ('int', 'Integer'):       'Integer.valueOf({})',
    ('int', 'String'):        'String.valueOf({})',
    ('long', 'Integer'):      'Integer.valueOf((int) {})',
    ('long', 'String'):       'String.valueOf({})',
    ('BigDecimal', 'String'): '{}.toPlainString()',
    ('BigDecimal', 'Long'):   '{}.longValue()',
    ('BigDecimal', 'Integer'):'{}.intValue()',
}

# Wrapper ↔ primitive equivalence for coercion normalization
_WRAPPER_MAP = {
    'int': 'Integer', 'long': 'Long', 'double': 'Double',
    'float': 'Float', 'boolean': 'Boolean', 'short': 'Short',
    'byte': 'Byte', 'char': 'Character',
}


def _normalize_java_type(raw_type: str) -> str:
    """Normalize a Java type: strip FQN prefix (e.g. ``java.math.BigDecimal`` → ``BigDecimal``)."""
    t = (raw_type or 'String').strip()
    if '.' in t:
        return t.rsplit('.', 1)[-1]
    return t


class PromptBuilder:
    """Builds tiered prompts for LLM code generation"""

    def get_system_prompt(self) -> str:
        """Return the v2 system prompt (§6.1) for the LLM system message role."""
        return self._build_header()

    def build_prompt(self, method_def: dict, context: dict, tier: str,
                     exception_templates: list = None,
                     entity_catalog: list = None,
                     host_var_registry: dict = None,
                     sql_derived_methods: list = None) -> str:
        """
        Build tiered prompt for method generation
        
        Args:
            method_def: Method definition
            context: Context including IR statements, entities, etc.
            tier: 'MINIMAL' | 'STANDARD' | 'FULL' | 'FULL_WITH_REFACTORING'
            exception_templates: Optional list of ExceptionTemplate objects
                from ServiceGenerator._select_exception_templates()
            entity_catalog: Optional list of entity definition dicts for JPA
                mapping section (R4).
            host_var_registry: Optional dict mapping host-var name to
                ``{'java_type': ...}`` for null-guard rendering (R4.3).
            sql_derived_methods: Optional list of method dicts produced by
                ``SQLAnalyzer.extract_repository_methods`` (R4.2).
        
        Returns:
            Complete prompt string
        """
        # Extract ProgramContext type from method_def
        program_context_type = "ProgramContext"
        if method_def.get('parameters'):
            for param in method_def['parameters']:
                if 'Context' in param.get('type', ''):
                    program_context_type = param['type']
                    break
        
        # Detect EVALUATE statements (CRITICAL!)
        evaluate_warning = self._detect_evaluate_statements(context.get('ir_statements', []))
        
        # HIGH PRIORITY FIX #6: Detect error handling paragraphs
        error_handling_instructions = self._build_error_handling_section(
            method_def.get('name', ''),
            context.get('paragraph_summary', {}),
            program_context_type,
        )
        
        # ── v2.0 Prompt Structure (§6.2) ──
        # System prompt (header) -> FIELD_TYPES -> method signature -> IR statements
        # -> PERFORM targets -> repositories -> entities -> blueprint context
        # -> service dependencies -> requirements/verification checklist

        # Enhanced type constraints (FIELD_TYPES) placed first in user prompt
        # per §5.2 — authoritative type reference the LLM must follow
        enhanced_constraints = context.get('enhanced_type_constraints', '')

        prompt_parts = [
            # ── System prompt is now sent via LLM system message role ──
            # _build_header() is NOT included here; it goes via get_system_prompt()
            evaluate_warning,
            error_handling_instructions,
            self._build_exception_mappings_block(exception_templates or []),
            self._build_connection_management_section(context.get('ir_statements', [])),

            # ── FIELD_TYPES (Defense Layer 2) ──
            enhanced_constraints if enhanced_constraints and enhanced_constraints.strip() else '',

            # ── ProgramContext ownership constraint (Defense Layer 3) ──
            self._build_context_ownership_constraint(program_context_type, context),

            # ── Method signature + IR statements ──
            self._build_method_signature(method_def),
            self._build_ground_truth_section(context['ir_statements']),

            # ── PERFORM targets (pruned per §5.1) ──
            self._build_perform_calls_section(context.get('perform_calls', [])),
            self._build_cursor_iteration_section(context.get('cursor_pattern')),
            self._build_paragraph_methods_section(context.get('all_paragraphs', [])),
            self._build_peer_method_contracts_section(
                program_context_type,
                context.get('peer_method_contracts') or {},
            ),

            # ── Variable mapping ──
            self._build_variable_mapping(context.get('variable_mapping', {})),
            self._build_business_context(context.get('paragraph_summary', {})),
        ]

        # Entities and repositories (pruned per §5.1) — all tiers except MINIMAL
        if tier in ['STANDARD', 'FULL', 'FULL_WITH_REFACTORING']:
            prompt_parts.append(self._build_entities(context.get('entities', [])))
            prompt_parts.append(self._build_entity_field_types_section(context.get('entity_field_catalog', [])))

            # ── SQL → JPA MAPPING (R4.7, R4.8) ──
            # Inserted between GROUND TRUTH and REPOSITORIES per R4.7.
            # Omitted when no SQL statements are present (R4.8).
            ir_stmts = context.get('ir_statements', [])
            if ir_stmts and entity_catalog and sql_derived_methods is not None:
                jpa_section = self._build_jpa_mapping_section(
                    ir_stmts,
                    context.get('repositories', []),
                    sql_derived_methods or [],
                    entity_catalog or [],
                    host_var_registry or {},
                )
                if jpa_section:
                    prompt_parts.append(jpa_section)

            # ── Unmapped file write detection ──
            # Detects WRITE/REWRITE on records with no JPA entity and
            # instructs the LLM to emit a stub instead of hallucinating.
            prompt_parts.append(self._build_unmapped_file_write_section(
                context.get('ir_statements', []),
                context.get('entity_field_catalog', []),
            ))

            prompt_parts.append(self._build_repositories_section(context.get('repositories', [])))
            prompt_parts.append(self._build_service_dependencies_section(context.get('service_dependencies', [])))
            prompt_parts.append(self._build_callee_service_signatures_section(context.get('callee_service_signatures', [])))

        # Blueprint context (§6.3) — architecture-aware generation
        prompt_parts.append(self._build_blueprint_context_section(context))

        # Gate A Bridge: analysis artifact slices + Gate A output signatures
        # Gated to STANDARD+ per §5.1 — MINIMAL prompts are intentionally lean
        if tier in ['STANDARD', 'FULL', 'FULL_WITH_REFACTORING']:
            prompt_parts.append(self._build_artifact_context_section(context))
            prompt_parts.append(self._build_gate_a_signatures_section(context))

        if tier == 'FULL_WITH_REFACTORING':
            complexity = context.get('complexity', 0)
            prompt_parts.append(self._build_complexity_guidance(complexity))

        # [Deterministic Seed] Reference implementation (second-to-last, before requirements)
        ref_impl = context.get('reference_implementation', '')
        is_partial = context.get('reference_implementation_partial', False)
        if ref_impl and ref_impl.strip():
            prompt_parts.append(self._build_reference_implementation(ref_impl, is_partial=is_partial))

        # §1.2 — Prior compilation errors from retry (injected before requirements)
        prompt_parts.append(self._build_prior_compilation_errors_section(context))

        # Requirements / verification checklist (always last)
        prompt_parts.append(self._build_requirements(program_context_type))

        # [Deterministic Seed] Inject top-of-prompt reminder when reference_implementation present.
        # Prepend at index 0 unconditionally — always the first thing the LLM reads.
        if ref_impl and ref_impl.strip():
            reminder = (
                "[SYSTEM NOTE: A structurally correct reference implementation is "
                "provided at the bottom of this prompt. You must use it as your "
                "starting point.]"
            )
            prompt_parts.insert(0, reminder)

        return '\n\n'.join([p for p in prompt_parts if p])
    
    def _build_header(self) -> str:
        """Build prompt header — v2.0 system prompt aligned to Gate B design doc §6.1"""
        return """You are a Java developer converting COBOL business logic to Spring Boot Java 17.
    

    You will receive:
    - The COBOL paragraph's IR statements (structured as JSON/pseudocode)
    - The Java method signature to implement
    - Available field type mappings (FIELD_TYPES)
    - Available entities and repositories injected into the service class
    - Blueprint context (entity structure, CICS intent, method signatures)

    YOUR TASK:
    Generate the body of the Java method described. Return only the method body
    (from the opening { to the closing }), including the method signature.
    No class declaration. No import statements. No markdown fences.

    ABSOLUTE RULES:

    RULE 1 — ProgramContext is the field store:
    Every working-storage field is on the ProgramContext object passed as `ctx`.
    Access all fields via ctx.getFieldName() and ctx.setFieldName(value).
    Never declare standalone local variables for COBOL working-storage fields.

    RULE 2 — Getter/setter naming:
    All getters: ctx.getWsFieldName() (camelCase, get prefix)
    All setters: ctx.setWsFieldName(value) (camelCase, set prefix)
    Never access ctx fields directly (e.g., ctx.wsFieldName is WRONG).

    GETTERS take ZERO arguments:
      ✅ ctx.getHcustid()     — no arguments
      ❌ ctx.getHcustid(0)    — getter cannot take arguments!

    SETTERS take EXACTLY ONE argument:
      ✅ ctx.setHcustid(0)    — one argument
      ❌ ctx.setHcustid()     — setter MUST have an argument!

    RULE 3 — COBOL arithmetic uses CobolMath:
    COMPUTE A = B + C  ->  ctx.setA(CobolMath.add(ctx.getB(), ctx.getC()))
    COMPUTE A ROUNDED  ->  ctx.setA(CobolMath.round(...))
    DIVIDE with ROUNDED ->  ctx.setA(CobolMath.divideRounded(dividend, divisor))
    Never use raw Java +, -, *, / operators for BigDecimal arithmetic.
    CobolMath methods always take exactly 2 arguments.

    RULE 4 — Respect FIELD_TYPES:
    The FIELD_TYPES instruction lists exact Java types for each COBOL field.
    Use BigDecimal for decimal fields, Integer for short counters, Long for large
    integers, String for PIC X fields. Never assign a String value to an Integer
    field or a BigDecimal value to a String field.

    RULE 5 — PERFORM -> method calls:
    PERFORM PARA-NAME  ->  paraName(ctx);
    PERFORM PARA-NAME UNTIL cond  ->  while (!(cond)) { paraName(ctx); }
    Call only methods listed in the AVAILABLE METHODS section. Never invent method names.

    RULE 6 — CICS repository calls:
    When the blueprint CICS metadata shows a repository for this paragraph, use the
    exact repository_field, spring_operation, and target_entity specified.
    Pattern for READ: Optional<Entity> result = repo.findById(key);
                  if (result.isPresent()) { ... } else { ... }

    RULE 7 — Return type and STOP RUN:
    Every method is void unless explicitly stated otherwise in the method definition.
    Do not add bare `return;` statements to void methods.

    STOP RUN is NOT a `return;`. STOP RUN terminates the entire COBOL program — it
    does not merely exit the current paragraph. Translating it as `return;` only exits
    the current Java method; the PERFORM loop that called it continues executing.

    STOP RUN must always be translated as:
      throw new CobolStopRunException("STOP RUN in <current paragraph>");

    EXEC CICS RETURN in a service method must be translated as:
      throw new CobolStopRunException("EXEC CICS RETURN in <current paragraph>");

    CobolStopRunException is an unchecked RuntimeException from the shared exception
    hierarchy. The entry-point controller catches it and terminates cleanly.

    RULE 8 — COBOL FILES -> Spring JPA Repositories (NEVER file readers/writers!):
    OPEN/READ/WRITE/CLOSE file -> repository.findAll()/save()/delete()
    ❌ FORBIDDEN: FileReader, FileWriter, BufferedReader, BufferedWriter
    ✅ REQUIRED: repository.findById(), repository.save(), repository.delete()

    RULE 9 — Java does NOT support nested methods:
    ❌ FORBIDDEN: Defining helper methods inside another method
    ✅ REQUIRED: Use inline logic, lambdas, or leave TODO for complex helpers

    RULE 10 — SQLCODE handling:
    SQLCODE = 0     -> if (ctx.getSqlCode() == null || ctx.getSqlCode() == 0)
    SQLCODE NOT = 0 -> if (ctx.getSqlCode() != null && ctx.getSqlCode() != 0)
    Use ctx.getSqlCode() (capital C), NOT ctx.getSqlcode().

    RULE 11 — Consolidation map:
    When a consolidation_map is provided, use the merged WorkingStorage class name
    instead of stale record class names. E.g., if the map says
    {"AccountTypeRecord": "BankcicsWorkingStorage"}, use BankcicsWorkingStorage.

    RULE 12 — Output format:
    Return only the Java method — from the Javadoc comment (if any) through the
    closing brace. No class wrapper. No imports. No package declaration.
    No markdown code fences (``` or ```java). No explanatory text.

    RULE 13 — Do NOT reproduce prompt content in output:
    The variable mapping table, COBOL field list, and IR statements above
    are INPUT CONTEXT for you to read, not OUTPUT content to reproduce.
    Do NOT copy any line starting with '|', 'COBOL:', 'FIELD', or 'ctx.get'
    into your Javadoc comments or method body.
    Your output must contain ONLY the Java method implementation.

    RULE 14 — ProgramContext type ownership:
    Each service owns exactly ONE ProgramContext type — the one matching its
    program name. Do NOT import, reference, or construct any sibling program's
    ProgramContext type. Violation causes compilation failure.
    ✅ CORRECT: DatedaysService uses DatedaysProgramContext
    ❌ WRONG:   DatedaysService uses DatecalcProgramContext directly
    If this service calls another program (COBOL CALL), inject that program's
    *Service via @Autowired and call its execute() method. Let the called
    service manage its own ProgramContext internally. Never manipulate a
    sibling program's context directly."""

    
    def _detect_evaluate_statements(self, ir_statements: list) -> str:
        """Detect EVALUATE statements and generate prominent warning"""
        evaluate_stmts = []
        
        for stmt in ir_statements:
            if stmt.get('stype') == 'EVALUATE':
                data = stmt.get('data', {})
                when_clauses = data.get('when_clauses', [])
                evaluate_stmts.append({
                    'subject': data.get('subject', 'TRUE'),
                    'branches': len(when_clauses),
                    'clauses': when_clauses,
                    'data': data
                })
        
        if not evaluate_stmts:
            return ""
        
        warning = f"""
╔═══════════════════════════════════════════════════════════════╗
║  🚨 ALERT: EVALUATE STATEMENT DETECTED ({len(evaluate_stmts)} found)           ║
║  This contains CRITICAL business logic - DO NOT SKIP!        ║
╚═══════════════════════════════════════════════════════════════╝

"""
        
        for i, eval_stmt in enumerate(evaluate_stmts, 1):
            warning += f"EVALUATE #{i} - QUICK REFERENCE:\n"
            warning += f"  Subject: {eval_stmt['subject']}\n"
            warning += f"  Branches: {eval_stmt['branches']}\n"
            
            # Show actual conditions from IR (first 3 only for brevity)
            for j, clause in enumerate(eval_stmt['clauses'][:3], 1):
                condition = clause.get('condition', 'OTHER')
                is_other = clause.get('is_other', False)
                if is_other:
                    warning += f"    Branch {j}: WHEN OTHER\n"
                else:
                    warning += f"    Branch {j}: WHEN {condition}\n"
            
            if len(eval_stmt['clauses']) > 3:
                warning += f"    ... and {len(eval_stmt['clauses']) - 3} more branches\n"
            
            warning += "\n"
            
            # Add conversion example based on actual IR
            warning += self._generate_conversion_example(eval_stmt)
        
        warning += """📋 See GROUND TRUTH section below for complete EVALUATE details
📋 See section 3 (REQUIREMENTS) for conversion rules

"""
        
        return warning
    
    def _generate_conversion_example(self, eval_stmt: dict) -> str:
        """Generate conversion example from actual IR data"""
        clauses = eval_stmt['clauses']
        if not clauses:
            return ""
        
        # Validate that we can generate a meaningful example
        first_condition = clauses[0].get('condition', '')
        
        # Only generate example for simple numeric comparison patterns
        # IR conditions may have spaces (e.g., "WHEN FIELD <= 100") or be compact
        if not re.search(r'WHEN\s*\w+\s*[<>=]+\s*\d+', first_condition):
            # Complex pattern - use generic example instead
            return """CONVERSION EXAMPLE (Generic Pattern):
Java code should use if-else chain:

    if (condition1) {
        // statements for branch 1
    } else if (condition2) {
        // statements for branch 2
    } else {
        // statements for WHEN OTHER
    }

"""
        
        example = "CONVERSION EXAMPLE for this EVALUATE:\n"
        example += "Java code should look like:\n\n"
        
        # Extract variable names from first condition
        # Try to extract variable name (e.g., "HSALES" from "WHENHSALES<=50000")
        var_match = re.search(r'WHEN\s*(\w+)\s*[<>=]', first_condition)
        if var_match:
            cobol_var = var_match.group(1)
            java_var = self._to_camel_case(cobol_var)
            
            # Extract target variable from MOVE statement
            first_stmt = clauses[0].get('statements', [{}])[0]
            if first_stmt.get('stype') == 'MOVE':
                targets = first_stmt.get('data', {}).get('targets', [])
                if targets:
                    target_var = targets[0]
                    java_target = self._to_camel_case(target_var)
                    
                    example += f"    BigDecimal {java_target};\n"
                    
                    for i, clause in enumerate(clauses):
                        condition = clause.get('condition', '')
                        is_other = clause.get('is_other', False)
                        
                        if is_other:
                            example += f"    }} else {{\n"
                        elif i == 0:
                            # Extract comparison
                            comp_match = re.search(r'[<>=]+\s*(\d+)', condition)
                            if comp_match:
                                value = comp_match.group(1)
                                op = '<=' if '<=' in condition else '<' if '<' in condition else '>=' if '>=' in condition else '>'
                                example += f"    if ({java_var}.compareTo(new BigDecimal(\"{value}\")) {op} 0) {{\n"
                        else:
                            comp_match = re.search(r'[<>=]+\s*(\d+)', condition)
                            if comp_match:
                                value = comp_match.group(1)
                                op = '<=' if '<=' in condition else '<' if '<' in condition else '>=' if '>=' in condition else '>'
                                example += f"    }} else if ({java_var}.compareTo(new BigDecimal(\"{value}\")) {op} 0) {{\n"
                        
                        # Get value to assign
                        stmt = clause.get('statements', [{}])[0]
                        if stmt.get('stype') == 'MOVE':
                            source = stmt.get('data', {}).get('source', '')
                            example += f"        {java_target} = new BigDecimal(\"{source}\");\n"
                    
                    example += "    }\n"
                    example += f"    ctx.set{self._to_pascal_case(target_var)}({java_target});\n\n"
        
        return example
    
    def _build_error_handling_section(self, method_name: str, paragraph_summary: dict,
                                       program_context_type: str = "ProgramContext") -> str:
        """
        HIGH PRIORITY FIX #6: Build error handling instructions
        
        Detects error handling paragraphs and provides specific instructions
        for using correct SQL error variables (SQLCODE, SQLERRMC).
        
        Args:
            method_name: Name of the method being generated
            paragraph_summary: Paragraph summary with business logic
            program_context_type: The actual ProgramContext type for this program
        
        Returns:
            Error handling instructions if this is an error handling paragraph
        """
        # Detect error handling paragraphs by name pattern
        method_upper = method_name.upper()
        is_error_handler = any(pattern in method_upper for pattern in [
            'ERROR', 'ERR', 'SQLERR', 'EXCEPTION', 'FAILURE', 'ABORT'
        ])
        
        # Also check paragraph summary for error handling keywords
        summary = paragraph_summary.get('summary', '').upper()
        if not is_error_handler and summary:
            is_error_handler = any(keyword in summary for keyword in [
                'ERROR', 'EXCEPTION', 'FAILURE', 'SQL ERROR', 'ROLLBACK'
            ])
        
        if not is_error_handler:
            return ""
        
        return f"""
╔═══════════════════════════════════════════════════════════════╗
║  🚨 ERROR HANDLING PARAGRAPH DETECTED                         ║
║  Use correct SQL error variables from context!               ║
╚═══════════════════════════════════════════════════════════════╝

This paragraph handles SQL errors. You MUST use the correct variables:

CRITICAL RULES FOR ERROR HANDLING:

1. SQL ERROR CODE:
   ✅ CORRECT: ctx.getSqlCode()
   ❌ WRONG: ctx.getErrorCode(), ctx.getReturnCode(), ctx.getStatus()
   
2. SQL ERROR MESSAGE:
   ✅ CORRECT: ctx.getSqlerrmc()
   ❌ WRONG: ctx.getUsername(), ctx.getErrorMessage(), ctx.getMessage()
   
3. TYPICAL ERROR HANDLING PATTERN:
   
   public void errorRtn({program_context_type} ctx) {{
       // Log SQL error details
       System.out.println("SQL Error Code: " + ctx.getSqlCode());
       System.out.println("SQL Error Message: " + ctx.getSqlerrmc());
       
       // Rollback transaction
       org.springframework.transaction.interceptor.TransactionAspectSupport
           .currentTransactionStatus().setRollbackOnly();
       
       // Set error flag if needed
       if (ctx.getErrorFlag() != null) {{
           ctx.setErrorFlag("Y");
       }}
   }}

4. VARIABLE MAPPING REFERENCE:
   - COBOL: SQLCODE -> Java: ctx.getSqlCode() / ctx.setSqlCode(Integer)
   - COBOL: SQLERRMC -> Java: ctx.getSqlerrmc() / ctx.setSqlerrmc(String)
   
5. DO NOT USE WRONG VARIABLES:
   - DO NOT use ctx.getUsername() for error messages
   - DO NOT use ctx.getPassword() for error codes
   - DO NOT invent new error variables
   - ONLY use getSqlCode() and getSqlerrmc()

"""
    
    def _build_exception_mappings_block(self, templates: list) -> str:
        """Build EXCEPTION_MAPPINGS prompt block from pre-selected templates.

        Receives the ExceptionTemplate list pre-built by
        ServiceGenerator._select_exception_templates().  Returns empty string
        when templates is empty (no error-handling conditions in paragraph).
        """
        if not templates:
            return ""

        lines = [
            "## EXCEPTION_MAPPINGS — Required Exception Types",
            "",
            "For this paragraph, use ONLY the following exception classes.",
            "DO NOT use RuntimeException, EOFException, or bare Exception.",
            "Each catch block MUST use the specific taxonomy class listed below.",
            "",
        ]

        for tmpl in templates:
            spec = tmpl.exception_spec
            lines.append(
                f"- COBOL condition `{tmpl.cobol_condition}` -> "
                f"`catch ({spec.class_name} e)`"
            )
            lines.append(
                f"  (import {spec.package}.{spec.class_name} is already in the class header)"
            )

        lines.append("")
        lines.append("### Correct vs Incorrect Examples")
        for tmpl in templates:
            spec = tmpl.exception_spec
            lines.append(
                f"  ✅ CORRECT: `catch ({spec.class_name} e) {{ ... }}`"
            )
            lines.append(
                f"  ❌ WRONG:   `catch (RuntimeException e) {{ ... }}`"
            )

        return "\n".join(lines)

    def _build_connection_management_section(self, ir_statements: list) -> str:
        """
        RUNTIME FIX #11: Build Spring Boot connection management instructions
        
        Detects EXEC SQL CONNECT/DISCONNECT statements and provides instructions
        for generating Spring-friendly code instead of literal COBOL translation.
        
        Args:
            ir_statements: List of IR statements to check for connection statements
            
        Returns:
            Connection management instructions if CONNECT/DISCONNECT detected
        """
        # Detect CONNECT or DISCONNECT statements
        has_connect = False
        has_disconnect = False
        
        for stmt in ir_statements:
            if stmt.get('stype') == 'SQL':
                data = stmt.get('data', {})
                sql_type = (data.get('sql_type', '') or '').upper()
                original_sql = (data.get('original_sql', '') or '').upper()
                if sql_type == 'CONNECT' or 'CONNECT' in original_sql.split():
                    has_connect = True
                if sql_type == 'DISCONNECT' or 'DISCONNECT' in original_sql.split():
                    has_disconnect = True
        
        if not has_connect and not has_disconnect:
            return ""
        
        return """
╔═══════════════════════════════════════════════════════════════════════════════╗
║  🚨🚨🚨 SPRING BOOT CONNECTION MANAGEMENT - CRITICAL! 🚨🚨🚨                   ║
╚═══════════════════════════════════════════════════════════════════════════════╝

COBOL CONNECT/DISCONNECT statements detected in this paragraph.

⚠️  CRITICAL: DO NOT translate these literally!

Spring Boot manages database connections AUTOMATICALLY via DataSource.
Manual connection management is UNNECESSARY and will cause ERRORS.

RULES FOR CONNECTION STATEMENTS:

1. For EXEC SQL CONNECT statements:
   
   ❌ WRONG (Literal translation):
   public void connectDb(ProgramContext ctx) {
       String username = ctx.getUsername();
       String passwd = ctx.getPasswd();
       String dbname = ctx.getDbname();
       
       if (username == null || username.trim().isEmpty() || ...) {
           throw new DataAccessResourceFailureException("CONNECT FAILED...");
       }
   }
   
   ✅ CORRECT (Spring-friendly):
   public void connectDb(ProgramContext ctx) {
       log.info("Database connection managed by Spring Boot DataSource");
       // Spring Boot automatically manages database connections via DataSource
       // Connection pooling, transaction management, and error handling are handled by Spring
   }

2. For EXEC SQL DISCONNECT statements:
   
   ✅ CORRECT:
   public void disconnectDb(ProgramContext ctx) {
       log.info("Connection will be returned to pool by Spring");
       // Spring Boot automatically returns connections to the pool
       // No manual disconnection needed
   }

3. WHY THIS MATTERS:
   - Spring Boot uses HikariCP connection pooling by default
   - Connections are managed automatically via application.yml configuration
   - Transaction boundaries are managed by @Transactional annotations
   - Manual connection validation CONFLICTS with Spring's automatic management
   - Context fields (username, passwd, dbname) are initialized to empty strings
   - Validating these fields will cause DataAccessResourceFailureException

4. DO NOT:
   ❌ Validate username/password/dbname fields
   ❌ Throw DataAccessResourceFailureException for missing credentials
   ❌ Attempt manual connection management
   ❌ Use JDBC DriverManager.getConnection()

5. DO:
   ✅ Log that Spring manages connections
   ✅ Add comment explaining Spring's automatic management
   ✅ Keep method simple (just logging)
   ✅ Trust Spring Boot's DataSource configuration

╔══════════════════════════════════════════════════════════════════╗
║  ⚠️  REMINDER: This is a PARADIGM SHIFT!                         ║
║  COBOL: Explicit connection management                           ║
║  Spring Boot: Automatic connection management                    ║
║  Translate the CONCEPT, not the syntax!                          ║
╚══════════════════════════════════════════════════════════════════╝

"""
    
    def _to_camel_case(self, name: str) -> str:
        """Convert COBOL name to camelCase"""
        parts = name.lower().replace('-', '_').split('_')
        return parts[0] + ''.join(p.capitalize() for p in parts[1:])
    
    def _to_pascal_case(self, name: str) -> str:
        """Convert COBOL name to PascalCase"""
        parts = name.lower().replace('-', '_').split('_')
        return ''.join(p.capitalize() for p in parts)
    
    def _repository_class_to_variable(self, class_name: str) -> str:
        """
        Convert repository class name to proper camelCase variable name
        
        Handles edge cases like:
        - URLMappingRepository -> urlMappingRepository (not uRLMappingRepository)
        - HTTPClientRepository -> httpClientRepository (not hTTPClientRepository)
        - DailyDiscountsRepository -> dailyDiscountsRepository
        
        Args:
            class_name: Repository class name (e.g., "DailyDiscountsRepository")
            
        Returns:
            Proper camelCase variable name
        """
        if not class_name:
            return "repository"
        
        # Simple approach: lowercase first character, keep rest as-is
        # This works for standard JavaBean naming (DailyDiscountsRepository -> dailyDiscountsRepository)
        result = class_name[0].lower() + class_name[1:]
        
        # Handle acronyms at start (URLMapping -> urlMapping, not uRLMapping)
        # If first 2+ chars are uppercase, lowercase them all except last
        if len(result) > 2:
            i = 0
            while i < len(result) - 1 and result[i].isupper():
                i += 1
            if i > 1:
                # Found acronym: URLMapping -> urlMapping
                result = result[:i-1].lower() + result[i-1:]
        
        return result
    
    def _build_method_signature(self, method_def: dict) -> str:
        """Build method signature section"""
        return f"""
═══════════════════════════════════════════════════════════════
METHOD TO GENERATE
═══════════════════════════════════════════════════════════════

Method Name: {method_def['name']}
COBOL Paragraph: {method_def.get('mapped_from_paragraph', 'N/A')}
"""

    
    def _build_ground_truth_section(self, ir_statements: list) -> str:
        """Build ground truth section - MOST IMPORTANT"""
        formatted_stmts = self._format_ir_statements(ir_statements)
        
        return f"""
═══════════════════════════════════════════════════════════════
GROUND TRUTH - COBOL LOGIC SEQUENCE (from IR.json)
═══════════════════════════════════════════════════════════════

You MUST follow this exact sequence:

{formatted_stmts}

This sequence is extracted from COBOL source by ANTLR parser.
It is the authoritative source of truth for business logic.
"""
    
    def _build_perform_calls_section(self, perform_calls: list) -> str:
        """
        CRITICAL FIX #2: Build section with explicit PERFORM call instructions
        
        This tells the LLM EXACTLY which methods to call and in what order.
        This is the most critical section for ensuring method calls are wired correctly.
        
        Args:
            perform_calls: List of PERFORM call dictionaries from _extract_perform_calls()
            
        Returns:
            Formatted prompt section with method call instructions
        """
        if not perform_calls:
            return ""
        
        section = """
╔═══════════════════════════════════════════════════════════════════════════════╗
║  🚨🚨🚨 CRITICAL: METHOD CALLS REQUIRED - DO NOT SKIP! 🚨🚨🚨                  ║
╚═══════════════════════════════════════════════════════════════════════════════╝

This paragraph PERFORMS the following paragraphs. You MUST call these methods in the
EXACT order shown below. DO NOT skip any calls. DO NOT add TODO comments.

"""
        
        for i, call in enumerate(perform_calls, 1):
            perform_type = call.get('perform_type', 'procedure')
            method_name = call['method_name']
            target = call['target']
            condition = call.get('condition')
            loop_type = call.get('loop_type')
            
            if perform_type == 'until' and condition:
                # PERFORM UNTIL loop
                section += f"{i}. PERFORM {target} UNTIL {condition}\n"
                section += f"   Java: while (!({self._convert_condition_to_java(condition)})) {{\n"
                section += f"       {method_name}(ctx);\n"
                section += f"   }}\n\n"
            elif perform_type == 'times':
                # PERFORM n TIMES
                times_count = call.get('times_count', call.get('count', 'N'))
                section += f"{i}. PERFORM {target} {times_count} TIMES\n"
                section += f"   Java: for (int i = 0; i < {times_count}; i++) {{\n"
                section += f"       {method_name}(ctx);\n"
                section += f"   }}\n\n"
            else:
                # Simple PERFORM (procedure call)
                section += f"{i}. PERFORM {target}\n"
                section += f"   Java: {method_name}(ctx);\n\n"
        
        section += """
╔══════════════════════════════════════════════════════════════════╗
║  ⚠️  REMINDER: These method calls are MANDATORY!                 ║
║  The methods already exist in the service class.                 ║
║  Just call them in the order shown above.                        ║
╚══════════════════════════════════════════════════════════════════╝

"""
        
        return section
    
    def _convert_condition_to_java(self, condition: str) -> str:
        """
        Convert COBOL condition to Java expression
        
        Examples:
        - WS-STOP -> "Y".equals(ctx.getWsStop())
        - WS-EOF -> "Y".equals(ctx.getWsEof())
        """
        if not condition:
            return "false"
        
        # Simple conversion - just convert to camelCase getter
        # The actual condition logic will be in the context
        # Convert full COBOL name to camelCase (do NOT strip prefixes like WS-, FS-, SW-)
        var_name = condition.replace('-', '_')
        parts = var_name.lower().split('_')
        if parts:
            camel_name = parts[0] + ''.join(p.capitalize() for p in parts[1:])
            return f'"Y".equalsIgnoreCase(ctx.get{camel_name[0].upper()}{camel_name[1:]}())'
        
        return f'ctx.get{condition}() != null'
    
    def _build_cursor_iteration_section(self, cursor_pattern: dict) -> str:
        """
        CRITICAL FIX #3: Build section with explicit cursor iteration instructions
        
        This tells the LLM EXACTLY how to implement cursor patterns.
        
        Args:
            cursor_pattern: Cursor pattern dictionary from _detect_cursor_pattern()
            
        Returns:
            Formatted prompt section with cursor iteration instructions
        """
        if not cursor_pattern:
            return ""
        
        pattern_type = cursor_pattern.get('type')
        cursor_name = cursor_pattern.get('cursor_name', 'C1')
        dto_class = cursor_pattern.get('dto_class', 'CursorResult')
        storage_field = cursor_pattern.get('storage_field', 'c1Rows')
        
        if pattern_type == 'DECLARE':
            return self._build_declare_cursor_instructions(cursor_name, dto_class, storage_field)
        elif pattern_type == 'FETCH_LOOP':
            return self._build_fetch_loop_instructions(cursor_pattern)
        elif pattern_type == 'CLOSE':
            return self._build_close_cursor_instructions(cursor_name)
        
        return ""
    
    def _build_declare_cursor_instructions(self, cursor_name: str, dto_class: str, storage_field: str) -> str:
        """Generate instructions for DECLARE CURSOR paragraph"""
        storage_getter = storage_field[0].upper() + storage_field[1:]  # Capitalize first letter
        
        return f"""
╔═══════════════════════════════════════════════════════════════════════════════╗
║  🚨🚨🚨 CURSOR PATTERN DETECTED: DECLARE CURSOR {cursor_name}                 ║
╚═══════════════════════════════════════════════════════════════════════════════╝

This paragraph declares cursor {cursor_name} and materializes the result set.

CRITICAL: You MUST store the results in context!

Required code pattern:

    // ... your query logic to fetch rows ...
    List<{dto_class}> rows = /* your query result */;
    
    // CRITICAL: Store in context (DO NOT SKIP THIS!)
    ctx.set{storage_getter}(rows);
    
    log.info("DECLARE CURSOR {cursor_name} materialized: {{}} row(s)", rows.size());

DO NOT forget the ctx.set{storage_getter}(rows) line!
This is MANDATORY for the FETCH loop to work!
"""
    
    def _build_fetch_loop_instructions(self, cursor_pattern: dict) -> str:
        """Generate instructions for FETCH loop paragraph"""
        cursor_name = cursor_pattern.get('cursor_name', 'C1')
        dto_class = cursor_pattern.get('dto_class', 'CursorResult')
        storage_field = cursor_pattern.get('storage_field', 'c1Rows')
        process_methods = cursor_pattern.get('process_methods', [])
        
        storage_getter = storage_field[0].upper() + storage_field[1:]  # Capitalize first letter
        
        # Generate process method calls
        process_calls = ""
        if process_methods:
            for method in process_methods:
                process_calls += f"            {method}(ctx);\n"
        else:
            process_calls = "            // Call business logic methods here\n"
            process_calls += "            // Example: calculateDiscount(ctx);\n"
            process_calls += "            // Example: insertDiscount(ctx);\n"
        
        return f"""
╔═══════════════════════════════════════════════════════════════════════════════╗
║  🚨🚨🚨 CURSOR PATTERN DETECTED: FETCH AND PROCESS                            ║
╚═══════════════════════════════════════════════════════════════════════════════╝

This paragraph implements the FETCH loop for cursor {cursor_name}.

CRITICAL: You MUST implement the complete iteration pattern!

Required code pattern:

    // 1. Retrieve cursor results from context
    List<{dto_class}> rows = ctx.get{storage_getter}();
    
    // 2. Check if rows exist
    if (rows != null && !rows.isEmpty()) {{
        
        // 3. Display header (if displayHeader method exists)
        displayHeader(ctx);
        
        // 4. Iterate over each row
        for ({dto_class} row : rows) {{
            
            // 5. Map row columns to context fields
            // Example: ctx.setHcustid(row.getCustomerId());
            // Example: ctx.setHname(row.getCustomerName());
            // Example: ctx.setHsales(row.getSaleAmount());
            // TODO: Add mappings based on cursor columns and context fields
            
            // 6. Call business logic methods for each row
{process_calls}
            
            // 7. Update counters
            Integer count = ctx.getWsCustomerCount();
            ctx.setWsCustomerCount(count == null ? 1 : count + 1);
            Integer recCount = ctx.getWsRecordCount();
            ctx.setWsRecordCount(recCount == null ? 1 : recCount + 1);
        }}
        
        // 8. Display totals (if displayTotals method exists)
        displayTotals(ctx);
    }}

╔══════════════════════════════════════════════════════════════════╗
║  ⚠️  CRITICAL REMINDERS:                                         ║
║  - DO NOT leave this method empty!                               ║
║  - DO NOT write "// Intentionally no-op"!                        ║
║  - This is CRITICAL business logic!                              ║
║  - The iteration loop is MANDATORY!                              ║
╚══════════════════════════════════════════════════════════════════╝
"""
    
    def _build_close_cursor_instructions(self, cursor_name: str) -> str:
        """Generate instructions for CLOSE CURSOR paragraph"""
        return f"""
╔═══════════════════════════════════════════════════════════════════════════════╗
║  CURSOR PATTERN DETECTED: CLOSE CURSOR {cursor_name}                          ║
╚═══════════════════════════════════════════════════════════════════════════════╝

This paragraph closes cursor {cursor_name}.

In Spring JPA, cursors are automatically managed, so this is typically a no-op.

Suggested code:

    // CLOSE CURSOR -> No-op in Spring JPA
    log.info("CLOSE CURSOR {cursor_name} (no-op under Spring JPA)");
"""
    
    def _build_paragraph_methods_section(self, all_paragraphs: list) -> str:
        """
        Build section listing available paragraph methods.
        
        This tells the LLM what methods exist so it can generate proper calls
        instead of TODO comments.
        """
        if not all_paragraphs:
            return ""
        
        from utils.naming_utils import NamingUtils
        method_mappings = []
        for para in all_paragraphs:
            para_name = para if isinstance(para, str) else para.get('name', '')
            if para_name:
                # Convert paragraph name to Java method name (avoids finalize->doFinalize etc.)
                method_name = NamingUtils.paragraph_to_method_name(para_name)
                method_mappings.append(f"| {para_name:30} | {method_name}(ctx) |")
        
        if not method_mappings:
            return ""
        
        return f"""
═══════════════════════════════════════════════════════════════
AVAILABLE PARAGRAPH METHODS (USE THESE FOR PERFORM STATEMENTS!)
═══════════════════════════════════════════════════════════════

╔══════════════════════════════════════════════════════════════════╗
║  🚨 CRITICAL: When you see PERFORM XXXX, call the method below!  ║
║  DO NOT write "// TODO: Missing paragraph implementation"        ║
║  The method ALREADY EXISTS - just call it!                       ║
╚══════════════════════════════════════════════════════════════════╝

| COBOL Paragraph                | Java Method Call |
|--------------------------------|------------------|
{chr(10).join(method_mappings)}

Example:
  COBOL: PERFORM 1000-INITIALIZE
  Java:  initialize(ctx);

  COBOL: PERFORM 2000-PROCESS-DATA
  Java:  processData(ctx);
"""

    def _build_peer_method_contracts_section(
        self,
        program_context_type: str,
        peer_contracts: dict,
    ) -> str:
        """B.1 cross-method awareness: real signatures already emitted + pending callees."""
        if not peer_contracts:
            return ""
        done = peer_contracts.get("completed_signatures") or []
        pending = peer_contracts.get("pending_signatures") or []
        if not done and not pending:
            return ""

        lines = [
            "",
            "═══════════════════════════════════════════════════════════════",
            "PEER METHOD CONTRACTS (cross-paragraph — use EXACTLY these signatures)",
            "═══════════════════════════════════════════════════════════════",
            "",
            f"Program context parameter type for all paragraph methods: **{program_context_type}**",
            "",
        ]
        if done:
            lines.append("Already generated earlier in this service (authoritative Java signatures):")
            lines.append("```java")
            lines.extend(done)
            lines.append("```")
            lines.append("")
        if pending:
            lines.append(
                "Not generated yet in file order — you MUST call them using this exact shape "
                "(single context parameter):",
            )
            lines.append("```java")
            lines.extend(pending)
            lines.append("```")
            lines.append("")
        lines.extend([
            "Rules:",
            "  - When you PERFORM another paragraph, emit a call that matches the signature above.",
            "  - Do not invent extra parameters, different context types, or overloads for peer methods.",
            "",
        ])
        return "\n".join(lines)
    
    def _format_ir_statements(self, statements: list) -> str:
        """Format IR statements for prompt"""
        lines = []
        for stmt in statements:
            stmt_type = stmt.get('stype', stmt.get('type', 'UNKNOWN'))
            
            if stmt_type == 'SQL':
                # Handle SQL statements with full metadata
                data = stmt.get('data', {})
                sql_type = data.get('sql_type', 'UNKNOWN')
                original_sql = data.get('original_sql', '')
                parsed_sql = data.get('parsed_sql', {})
                conversion_hint = data.get('conversion_hint', '')
                
                lines.append(f"SQL {sql_type}:")
                lines.append(f"  Original: {original_sql}")
                
                # Add parsed details
                host_vars = parsed_sql.get('host_variables', [])
                if host_vars:
                    lines.append(f"  Host Variables: {', '.join(host_vars)}")
                
                tables = parsed_sql.get('tables', [])
                if tables:
                    lines.append(f"  Tables: {', '.join(tables)}")
                
                columns = parsed_sql.get('columns', [])
                if columns:
                    lines.append(f"  Columns: {', '.join(columns)}")
                
                # Add conversion hint with clear explanation
                if conversion_hint:
                    hint_explanation = self._get_hint_explanation(conversion_hint)
                    lines.append(f"  -> Conversion Strategy: {hint_explanation}")
                lines.append("")  # Blank line for readability
                
            elif stmt_type == 'IF':
                data = stmt.get('data', {})
                condition = data.get('condition', '')
                lines.append(f"IF {condition}")
            elif stmt_type == 'MOVE':
                data = stmt.get('data', {})
                source = data.get('source', '') or data.get('from', '')
                targets = data.get('targets', []) or []
                if isinstance(targets, str):
                    targets = [targets]
                # Fallback to legacy 'to' key
                if not targets:
                    to_val = data.get('to', '')
                    if to_val:
                        targets = [to_val]
                target_str = ', '.join(targets) if targets else ''
                lines.append(f"MOVE {source} TO {target_str}")
            elif stmt_type == 'CALL':
                data = stmt.get('data', {})
                program = data.get('program', '')
                using_params = data.get('using_params', [])
                returning = data.get('returning', '')
                param_str = ', '.join(using_params) if using_params else ''
                call_line = f"CALL '{program}'"
                if param_str:
                    call_line += f" USING {param_str}"
                if returning:
                    call_line += f" RETURNING {returning}"
                lines.append(call_line)
            elif stmt_type == 'READ':
                data = stmt.get('data', {})
                lines.append(f"READ {data.get('file', '')} KEY IS {data.get('key_is', '')}")
            elif stmt_type == 'WRITE':
                data = stmt.get('data', {})
                lines.append(f"WRITE {data.get('record', '')}")
            elif stmt_type == 'DISPLAY':
                data = stmt.get('data', {})
                items = data.get('items', [])
                lines.append(f"DISPLAY {', '.join(str(i) for i in items)}")
            elif stmt_type == 'PERFORM':
                data = stmt.get('data', {})
                target = data.get('target', '')
                lines.append(f"PERFORM {target}")
            elif stmt_type == 'COMPUTE':
                data = stmt.get('data', {})
                lines.append(f"COMPUTE {data.get('target', '')} = {data.get('expression', '')}")
            elif stmt_type == 'ADD':
                data = stmt.get('data', {})
                lines.append(f"ADD {data.get('source', '')} TO {data.get('target', '')}")
            elif stmt_type == 'SUBTRACT':
                data = stmt.get('data', {})
                lines.append(f"SUBTRACT {data.get('source', '')} FROM {data.get('target', '')}")
            elif stmt_type == 'MULTIPLY':
                data = stmt.get('data', {})
                lines.append(f"MULTIPLY {data.get('source', '')} BY {data.get('target', '')}")
            elif stmt_type == 'DIVIDE':
                data = stmt.get('data', {})
                lines.append(f"DIVIDE {data.get('source', '')} INTO {data.get('target', '')}")
            elif stmt_type == 'EVALUATE':
                data = stmt.get('data', {})
                when_clauses = data.get('when_clauses', [])
                lines.append(f"EVALUATE {data.get('subject', 'TRUE')}:")
                for i, clause in enumerate(when_clauses, 1):
                    condition = clause.get('condition', 'OTHER')
                    is_other = clause.get('is_other', False)
                    if is_other:
                        lines.append(f"  WHEN OTHER:")
                    else:
                        lines.append(f"  WHEN {condition}:")
                    # Show statements in this branch
                    branch_stmts = clause.get('statements', [])
                    for branch_stmt in branch_stmts:
                        stmt_type_inner = branch_stmt.get('stype', 'UNKNOWN')
                        if stmt_type_inner == 'MOVE':
                            stmt_data = branch_stmt.get('data', {})
                            source = stmt_data.get('source', '')
                            targets = stmt_data.get('targets', [])
                            if targets:
                                lines.append(f"    MOVE {source} TO {targets[0]}")
                        else:
                            lines.append(f"    {stmt_type_inner}")
                lines.append("")
            elif stmt_type == 'STOP':
                lines.append("STOP RUN")
            elif stmt_type == 'EXIT':
                lines.append("EXIT")
            else:
                lines.append(f"{stmt_type}")
        return '\n'.join(lines)
    
    def _get_hint_explanation(self, hint: str) -> str:
        """
        Convert conversion hint to clear Java implementation guidance.
        
        The hints in IR are shorthand. This expands them to avoid LLM
        literally writing the hint as a method call.
        """
        hint_map = {
            'spring_transaction_commit': 'Use @Transactional annotation - Spring commits automatically on method success',
            'cursor_to_stream': 'Use repository.findAll() and Java Stream API for iteration',
            'repository_save': 'Use repository.save(entity) to persist the record',
            'repository_delete': 'Use repository.delete(entity) or repository.deleteById(id)',
            'repository_find': 'Use repository.findById(id) or repository.findAll()',
            'jdbc_template': 'Use JdbcTemplate for complex SQL operations',
            'native_query': 'Use @Query(nativeQuery=true) for native SQL',
            'sql_to_jpql': 'Convert to JPQL query with @Query annotation',
            'connect': 'Spring auto-connects via DataSource - no explicit connect needed',
            'disconnect': 'Spring manages connections - no explicit disconnect needed',
        }
        
        # Check for exact match first
        if hint in hint_map:
            return hint_map[hint]
        
        # Check for partial match
        hint_lower = hint.lower()
        for key, explanation in hint_map.items():
            if key in hint_lower:
                return explanation
        
        # Default: parse the hint name into readable guidance
        # Convert snake_case hint to readable form: "spring_transaction_commit" -> "Spring transaction commit"
        readable = hint.replace('_', ' ').title()
        return f"{readable} - implement using appropriate Spring/Java pattern (this is guidance, NOT a method name to call)"
    
    def _build_variable_mapping(self, mapping: dict) -> str:
        """Build variable mapping table with ALL available methods.

        IMPORTANT: No field cap — every ProgramContext field is listed so the
        LLM never has to guess getter/setter names.
        """
        if not mapping:
            return ""

        table_rows = []
        method_reference = []
        eof_flag_fields = []  # Track EOF/flag fields for dynamic forbidden section
        mapping_items = list(mapping.items())

        for cobol_name, java_info in mapping_items:
            java_name = java_info['java_name']
            java_type = java_info['type']
            table_rows.append(
                f"| {cobol_name:<25} | {java_name:<25} | {java_type:<15} |"
            )
            pascal_name = java_name[0].upper() + java_name[1:]
            method_reference.append(
                f"  ctx.get{pascal_name}() : {java_type}  ← COBOL: {cobol_name}"
            )
            # Detect flag/EOF fields for dynamic forbidden-method generation
            cobol_upper = cobol_name.upper()
            if any(kw in cobol_upper for kw in ('EOF', 'END-OF-FILE', 'STOP', 'CONTINUE', 'FLAG')):
                eof_flag_fields.append((cobol_name, java_name, java_type))

        table = '\n'.join(table_rows)
        methods_text = '\n'.join(method_reference)

        # --- Dynamic forbidden boolean helpers ---
        # LLMs love to invent ctx.isEndOfFile(), ctx.isStop(), etc.
        # Generate explicit corrections pointing to the real flag field.
        dynamic_forbidden = []
        for cobol_name, java_name, java_type in eof_flag_fields:
            pascal = java_name[0].upper() + java_name[1:]
            # Common hallucinated boolean helpers
            cobol_words = cobol_name.replace('-', ' ').title().replace(' ', '')
            dynamic_forbidden.append(
                f'  ❌ ctx.is{cobol_words}() -> DOES NOT EXIST! '
                f'Use: "Y".equals(ctx.get{pascal}()) or compare to flag value'
            )
        if not dynamic_forbidden:
            # Fallback generic warning
            dynamic_forbidden.append(
                '  ❌ ctx.isEndOfFile(), ctx.isStop(), ctx.isContinue() '
                '-> Use flag field comparison from mapping above'
            )
        dynamic_forbidden_text = '\n'.join(dynamic_forbidden)

        return f"""
═══════════════════════════════════════════════════════════════
PROGRAMCONTEXT API CONTRACT (AUTHORITATIVE — COMPLETE LIST)
═══════════════════════════════════════════════════════════════

The ProgramContext class uses Lombok @Data. The ONLY methods available
are the getters and setters listed below. There are NO other methods.

| COBOL Original            | Java Field                | Type            |
|---------------------------|---------------------------|-----------------|
{table}

Total fields: {len(mapping_items)}

╔═══════════════════════════════════════════════════════════════╗
║  🚨 EXHAUSTIVE LIST OF ctx METHODS — NOTHING ELSE EXISTS!    ║
║  ANY ctx.getXxx() / ctx.setXxx() NOT BELOW = COMPILE ERROR  ║
╚═══════════════════════════════════════════════════════════════╝

{methods_text}

For each getter, there is a matching setter:
  ctx.getFieldName() → ctx.setFieldName(value)

╔═══════════════════════════════════════════════════════════════╗
║  ❌ FORBIDDEN — THESE METHODS/VARIABLES DO NOT EXIST!         ║
║  Using ANY of these causes COMPILATION FAILURE!              ║
╚═══════════════════════════════════════════════════════════════╝

BOOLEAN HELPERS THAT DO NOT EXIST (use flag field comparison instead):
{dynamic_forbidden_text}

RECORD-LEVEL ACCESSORS THAT DO NOT EXIST:
  ❌ ctx.getOrderRecord(), ctx.getAccountRecord(), ctx.getTransactionRecord()
     -> COBOL records are FLATTENED into individual fields on the context.
     -> Use the individual field getters from the list above.
  ❌ ctx.setValidOrderRecord(x), ctx.setErrorOrderRecord(x)
     -> There are no composite record objects. Use individual field setters.

FILE I/O OBJECTS THAT DO NOT EXIST:
  ❌ orderFileGateway, validOrderFileGateway, errorOrderFileGateway
  ❌ Any variable ending in FileGateway, FileReader, FileWriter
     -> COBOL files are converted to Spring JPA repositories.
     -> Use the repositories listed in AVAILABLE REPOSITORIES section.
     -> OPEN/CLOSE are no-ops. READ → repository.findXxx(). WRITE → repository.save().

SERVICE FIELDS THAT DO NOT EXIST:
  ❌ ordvalWorkingStorageRepository, ordinvWorkingStorageRepository
     -> There is no "working storage repository". Working storage = ProgramContext fields.
  ❌ Any variable not declared in AVAILABLE REPOSITORIES section.

OTHER FORBIDDEN PATTERNS:
  ❌ ctx.isStop(), ctx.isContinue() -> Use flag field comparison
  ❌ ctx.getScanner(), ctx.getConsoleScanner() -> ACCEPT values are pre-populated
  ❌ ctx.openXxxForInput(), ctx.openXxxForOutput() -> OPEN is a no-op in Spring
  ❌ ctx.setOrderFileReader(x), ctx.setValidOrderFileWriter(x) -> No file handles on ctx

⚠️ CRITICAL RULE: DO NOT SHORTEN OR ABBREVIATE METHOD NAMES!
  ALWAYS use the FULL Java name exactly as shown in the mapping table.
  Example: OS-CUSTOMER-ID → osCustomerId → ctx.getOsCustomerId()
  ❌ WRONG: ctx.getOrdCustomerId(), ctx.getCustomerId()

⚠️ TYPE-SAFE COMPARISONS (CHECK TYPE COLUMN ABOVE!):
  INTEGER fields:  ctx.getField() == 0, ctx.getField() != 100
  BIGDECIMAL fields: ctx.getField().compareTo(BigDecimal.ZERO) == 0
  STRING fields: "value".equals(ctx.getField())

✅ HOW TO HANDLE EOF / LOOP FLAGS:
  COBOL: PERFORM UNTIL END-OF-FILE
  Java:  while (!"Y".equals(ctx.getWsEofFlag())) {{ ... }}
  ⚠️ Find the actual flag field name in the mapping table above!
""" + self._build_sql_fields_guidance(mapping)
    
    def _build_sql_fields_guidance(self, mapping: dict) -> str:
        """Build SQL-specific field guidance if SQL fields are present in mapping."""
        if not mapping:
            return ""
        
        # Check if SQL fields are present
        has_sqlcode = 'SQLCODE' in mapping
        cursor_fields = [k for k in mapping.keys() if k.endswith('-RESULTS') or k.endswith('-ROWS')]
        
        if not has_sqlcode and not cursor_fields:
            return ""
        
        guidance = """
╔═══════════════════════════════════════════════════════════════╗
║  🔷 SQL-SPECIFIC FIELDS (CRITICAL FOR DATABASE PROGRAMS!)     ║
╚═══════════════════════════════════════════════════════════════╝

"""
        
        if has_sqlcode:
            guidance += """
╔══════════════════════════════════════════════════════════════════════════════╗
║  🚨🚨🚨 SQLCODE HANDLING - THE MOST COMMON ERROR! READ CAREFULLY! 🚨🚨🚨       ║
╚══════════════════════════════════════════════════════════════════════════════╝

SQLCODE is a SPECIAL FIELD for SQL status - NEVER confuse it with other fields!

  COBOL: IF SQLCODE = ZERO          -> Java: if (ctx.getSqlCode() == null || ctx.getSqlCode() == 0)
  COBOL: IF SQLCODE NOT = ZERO      -> Java: if (ctx.getSqlCode() != null && ctx.getSqlCode() != 0)
  COBOL: IF SQLCODE = 100           -> Java: if (ctx.getSqlCode() != null && ctx.getSqlCode() == 100)
  COBOL: MOVE 0 TO SQLCODE          -> Java: ctx.setSqlCode(0)
  COBOL: DISPLAY SQLCODE            -> Java: ctx.getSqlCode()

SQLCODE is an INTEGER - use == comparison, NOT .equals() or .compareTo()!

✅ CORRECT SQLCODE USAGE:
   ctx.getSqlCode()              // Returns Integer
   ctx.setSqlCode(0)             // Set to 0 (success)
   ctx.setSqlCode(-1)            // Set to -1 (error)
   ctx.getSqlCode() == 0         // Compare with ==
   ctx.getSqlCode() != 0         // Compare with !=

❌ ABSOLUTELY WRONG (WILL NOT COMPILE):
   ctx.getHcustid() for SQLCODE check     // HCUSTID is String, not SQLCODE!
   ctx.getPasswd() for SQLCODE check      // PASSWD is String, not SQLCODE!
   ctx.getSqlcode()                       // Wrong case - must be getSqlCode()
   ctx.getSqlCode().compareTo(0)          // Integer doesn't have compareTo(int)
   ctx.setHcustid(0) for SQLCODE          // Wrong field!

"""
        
        if cursor_fields:
            guidance += """⚠️ CURSOR RESULT HANDLING:
  - Cursor results are stored in List fields (check mapping table for exact field names)
  - Use the EXACT field name from the mapping table above
  
  Example for cursor C1:
  COBOL: FETCH C1 INTO :HCUSTID, :HNAME, :HSALES
  Java:
      List<CustomerResult> rows = ctx.getCustomerRows();  // Use getter from mapping!
      for (CustomerResult row : rows) {
          ctx.setHcustid(row.getCustomerId());
          ctx.setHname(row.getCustomerName());
          ctx.setHsales(row.getSaleAmount());
          // ... process row
      }
  
  ❌ WRONG: ctx.getUsername() to access cursor results
  ✅ CORRECT: Use the exact getter from the mapping table (e.g., ctx.getCustomerRows())

"""
        guidance += self._build_sql_host_variable_type_table()
        return guidance

    def _build_sql_host_variable_type_table(self) -> str:
        """Phase 6: DB2 host variable type table from config (COBOL suffix -> Java type)."""
        if not get_config:
            return ""
        try:
            cfg = get_config()
            table = (cfg.get("generation") or {}).get("sql_host_variable_types") or {}
            if not table:
                return ""
            lines = ["\nDB2 HOST VARIABLE TYPES (COBOL suffix -> Java type):"]
            for suffix, java_type in list(table.items())[:20]:
                lines.append(f"  SUFFIX {suffix} : {java_type}")
            return "\n".join(lines) + "\n"
        except Exception:
            return ""
    
    def _build_business_context(self, paragraph_summary: dict) -> str:
        """Build business context section"""
        if not paragraph_summary:
            return ""
        
        return f"""
═══════════════════════════════════════════════════════════════
BUSINESS CONTEXT
═══════════════════════════════════════════════════════════════

Purpose: {paragraph_summary.get('summary', 'N/A')}

Business Rules:
{self._format_business_rules(paragraph_summary.get('business_rules', []))}
"""
    
    def _format_business_rules(self, rules: list) -> str:
        """Format business rules as bullet points"""
        if not rules:
            return "- None specified"
        return '\n'.join(f"- {rule}" for rule in rules)
    
    def _build_entities(self, entities: list) -> str:
        """Build entities section with exact names"""
        if not entities:
            return ""
        
        entity_list = '\n'.join(f"- {e['name']}" for e in entities)
        return f"""
╔═══════════════════════════════════════════════════════════════╗
║  🚨 CRITICAL: USE EXACT ENTITY CLASS NAMES!                   ║
║  DO NOT ADD 'Entity' OR 'Model' SUFFIX!                       ║
╚═══════════════════════════════════════════════════════════════╝

AVAILABLE ENTITIES (COPY THESE EXACT NAMES):

{entity_list}

⚠️  CRITICAL RULES FOR ENTITY USAGE:
1. Use EXACT class names from the list above
2. DO NOT add 'Entity' suffix (e.g., DailyDiscountsEntity ❌)
3. DO NOT add 'Model' suffix (e.g., DailyDiscountsModel ❌)
4. DO NOT add 'DTO' suffix (e.g., DailyDiscountsDTO ❌)
5. DO NOT abbreviate (e.g., DailyDisc ❌)
6. COPY the class name EXACTLY as shown above

EXAMPLES OF WRONG VS CORRECT USAGE:

❌ WRONG - Added Suffixes:
- DailyDiscountsEntity entity = new DailyDiscountsEntity();
- CustomerMasterEntity customer = new CustomerMasterEntity();
- DailyDiscountsModel model = new DailyDiscountsModel();
- CustomerMasterDTO dto = new CustomerMasterDTO();

✅ CORRECT - Exact Names:
- DailyDiscounts entity = new DailyDiscounts();
- CustomerMaster customer = new CustomerMaster();
- DailyDiscounts discount = new DailyDiscounts();
- CustomerMaster master = new CustomerMaster();

⚠️  VARIABLE NAMING:
- Use lowercase for variable names (entity, discount, customer)
- Use the exact class name for the type
- Example: DailyDiscounts discount = new DailyDiscounts();
"""

    def _build_entity_field_types_section(self, catalog: list) -> str:
        """Ground-truth JPA entity field types for repository and persistence calls (Gate B.1)."""
        if not catalog:
            return ""
        lines = [
            "═══════════════════════════════════════════════════════════════",
            "ENTITY FIELD TYPES (ground truth — use these Java types in repository calls)",
            "═══════════════════════════════════════════════════════════════",
        ]
        for block in catalog[:25]:
            if not isinstance(block, dict):
                continue
            ec = block.get("entity_class") or "?"
            src = block.get("source") or ""
            tbl = block.get("table_name")
            header = f"  {ec}"
            if src:
                header += f" [{src}]"
            if tbl:
                header += f" table={tbl}"
            lines.append(header)
            for f in (block.get("fields") or [])[:40]:
                if not isinstance(f, dict):
                    continue
                jn = f.get("java_name") or f.get("name") or "?"
                jt = f.get("java_type") or "String"
                lines.append(f"    - {jn}: {jt}")
        lines.append(
            "Use the types above when calling save/findById — do not guess String vs Long vs BigDecimal."
        )
        return "\n".join(lines) + "\n"

    def _build_callee_service_signatures_section(self, callee_blocks: list) -> str:
        """Callee service methods from blueprints (inter-program CALL)."""
        if not callee_blocks:
            return ""
        lines = [
            "═══════════════════════════════════════════════════════════════",
            "CALLEE SERVICES (inject these — use exact method names and return types)",
            "═══════════════════════════════════════════════════════════════",
        ]
        for block in callee_blocks:
            if not isinstance(block, dict):
                continue
            svc = block.get("service_class") or "?"
            prog = block.get("program")
            resolved = block.get("resolved", True)
            if not resolved or prog is None:
                lines.append(f"  {svc}: blueprint not resolved for this dependency — avoid guessing method names.")
                continue
            lines.append(f"  {svc} (program {prog}):")
            for m in (block.get("methods") or [])[:35]:
                if not isinstance(m, dict):
                    continue
                name = m.get("name") or "?"
                ret = m.get("return_type") or "void"
                params = m.get("parameters") or []
                if isinstance(params, list) and params:
                    plist = ", ".join(
                        f"{p.get('type', '?')} {p.get('name', '?')}" if isinstance(p, dict) else str(p)
                        for p in params
                    )
                else:
                    plist = ""
                para = m.get("mapped_from_paragraph")
                extra = f"  // COBOL paragraph: {para}" if para else ""
                lines.append(f"    - {ret} {name}({plist}){extra}")
        return "\n".join(lines) + "\n"

    def _build_unmapped_file_write_section(
        self,
        ir_statements: list,
        entity_catalog: list,
    ) -> str:
        """Detect WRITE/REWRITE to records with no JPA entity and inject FORBIDDEN block.

        Scans the paragraph's IR statements for WRITE or REWRITE operations.
        For each target record, checks whether a matching entity exists in the
        entity_field_catalog. If no match is found, emits a FORBIDDEN block
        that prevents the LLM from hallucinating setters, classes, or
        repository calls for the unmapped record.

        Args:
            ir_statements: List of IR statement dicts for the current paragraph.
            entity_catalog: List of entity field catalog dicts (from context).

        Returns:
            Prompt section string (empty if no unmapped writes detected).
        """
        if not ir_statements:
            return ""

        # Build a set of known entity/table names (upper-cased, with and without
        # separators) so we can match against WRITE target records.
        known_names: set = set()
        for entry in (entity_catalog or []):
            if isinstance(entry, dict):
                for key in ('entity_class', 'class_name', 'name', 'table_name'):
                    val = entry.get(key, '')
                    if val:
                        upper = val.upper()
                        known_names.add(upper)
                        known_names.add(upper.replace('_', ''))
                        known_names.add(upper.replace('-', ''))
                        known_names.add(upper.replace('-', '_'))

        # Recursively scan statements for WRITE/REWRITE
        unmapped_records: list = []

        def _scan(stmts):
            for stmt in stmts:
                if not isinstance(stmt, dict):
                    continue
                stmt_type = (stmt.get('type') or stmt.get('stype') or '').upper()

                if stmt_type in ('WRITE', 'REWRITE'):
                    data = stmt.get('data', {})
                    record = (
                        data.get('record', '')
                        or data.get('target', '')
                        or ''
                    )
                    if record:
                        record_upper = record.upper().replace('-', '_')
                        record_no_sep = record_upper.replace('_', '')
                        if (record_upper not in known_names
                                and record_no_sep not in known_names):
                            if record not in unmapped_records:
                                unmapped_records.append(record)

                # Also check text/original for WRITE in non-structured stmts
                if not stmt_type or stmt_type == 'SQL':
                    data = stmt.get('data', {})
                    op_text = (
                        data.get('text', '') or data.get('original', '') or ''
                    ).upper()
                    if any(verb in op_text for verb in ('WRITE ', 'REWRITE ')):
                        tokens = op_text.split()
                        if len(tokens) >= 2:
                            record = tokens[1].rstrip('.,;')
                            record_upper = record.replace('-', '_')
                            record_no_sep = record_upper.replace('_', '')
                            if (record_upper not in known_names
                                    and record_no_sep not in known_names):
                                if record not in unmapped_records:
                                    unmapped_records.append(record)

                # Recurse into nested statement blocks
                for nested_key in ('then_statements', 'else_statements',
                                   'statements', 'when_clauses'):
                    nested = stmt.get(nested_key)
                    if isinstance(nested, list):
                        _scan(nested)
                    elif isinstance(nested, dict):
                        for clause_stmts in nested.values():
                            if isinstance(clause_stmts, list):
                                _scan(clause_stmts)

        _scan(ir_statements)

        if not unmapped_records:
            return ""

        # Build the FORBIDDEN block
        lines = [
            "╔═══════════════════════════════════════════════════════════════╗",
            "║  ⛔ FORBIDDEN — UNMAPPED FILE RECORD WRITES                  ║",
            "╚═══════════════════════════════════════════════════════════════╝",
            "",
        ]
        for rec in unmapped_records:
            # Derive likely field prefixes from the record name
            parts = rec.upper().replace('_', '-').split('-')
            prefix_guess = parts[0][:3] if parts else 'UPD'
            lines.extend([
                f"The COBOL record '{rec}' is a sequential file output record.",
                f"There is NO JPA entity, DTO, or repository for '{rec}' in this project.",
                "",
                "DO NOT:",
                f"  - Call any ctx.set{prefix_guess}*() or ctx.get{prefix_guess}*() methods",
                f"  - Reference any class named '{rec.replace('-', '')}' or similar",
                f"  - Call ctx.getVo*() methods (VO-* are input file fields, not on ProgramContext)",
                f"  - Call any repository.save() for '{rec}'",
                "",
                "INSTEAD, implement the method body as:",
                f'    // WRITE {rec} — sequential file output not mapped to JPA',
                f'    log.warn("{rec} write not implemented (no entity/repository mapping). '
                f'orderId={{}}", ctx.getSqlOrderId());',
                "",
            ])
        return "\n".join(lines)

    def _build_repositories_section(self, repositories: list) -> str:
        """Build repositories section with exact names and usage instructions"""
        if not repositories:
            return ""

        repo_lines = []
        for repo in repositories:
            repo_name = repo['name']
            repo_var = repo.get('variable', self._repository_class_to_variable(repo_name))
            repo_lines.append(f"- {repo_name} -> {repo_var}")
            methods = repo.get('methods', [])
            if methods:
                for method in methods:
                    params = ', '.join([f"{p['type']} {p['name']}" for p in method.get('parameters', [])])
                    method_name = method.get('name') or method.get('method_name', '?')
                    return_type = method.get('return_type', 'void')
                    repo_lines.append(f"  • {return_type} {method_name}({params})")

        repo_list = '\n'.join(repo_lines)
        
        return f"""
╔═══════════════════════════════════════════════════════════════╗
║  🚨 CRITICAL: USE EXACT REPOSITORY VARIABLE NAMES!            ║
║  DO NOT INVENT NAMES LIKE 'repository_delete' or 'repo'!     ║
║  USE CUSTOM METHODS ONLY IF LISTED BELOW!                     ║
╚═══════════════════════════════════════════════════════════════╝

AVAILABLE REPOSITORIES (COPY THESE EXACT NAMES):

{repo_list}

⚠️  CRITICAL RULES FOR REPOSITORY USAGE:
1. Use EXACT variable names from the list above
2. DO NOT abbreviate (e.g., 'repo', 'repository')
3. DO NOT add prefixes (e.g., 'repository_delete', 'delete_repository')
4. DO NOT add suffixes (e.g., 'Repository' - it's already in the name)
5. COPY the variable name EXACTLY as shown above
6. USE ONLY STANDARD CRUD METHODS UNLESS CUSTOM METHODS ARE LISTED ABOVE

ALLOWED METHODS (Standard Spring Data JPA):
- save(entity) - Save or update entity
- findAll() - Get all entities
- findById(id) - Get entity by ID
- deleteById(id) - Delete by ID
- delete(entity) - Delete entity
- count() - Count all entities
- existsById(id) - Check if exists

⚠️  DO NOT INVENT CUSTOM QUERY METHODS!
If a custom method is required, it MUST be listed above. Otherwise, use standard CRUD methods.

EXAMPLES OF WRONG VS CORRECT USAGE:

❌ WRONG - Invented Names:
- repository_delete.delete()
- repo.findAll()
- dailyDiscountsRepo.save()
- delete_repository.deleteAll()
- customerRepo.findById()

❌ WRONG - Invented Methods (not listed above):
- dailyDiscountsRepository.deleteByBusinessDate(date)
- customerMasterRepository.findByCustomerId(id)
- dailyDiscountsRepository.findCustomersWithPositiveSales()
- customerMasterRepository.streamCustomersWithTodaySales()

✅ CORRECT - Exact Names + Standard Methods:
- dailyDiscountsRepository.save(entity)
- customerMasterRepository.findAll()
- dailyDiscountsRepository.deleteById(id)
- customerMasterRepository.delete(entity)
- dailyDiscountsRepository.findById(id)

⚠️  IF YOU THINK YOU NEED A CUSTOM METHOD:
Use a standard method instead:
- Need to delete by date? -> Use findAll() + filter + delete()

╔═══════════════════════════════════════════════════════════════╗
║  🚨🚨🚨 COBOL FILE I/O -> JPA REPOSITORY CONVERSION 🚨🚨🚨      ║
║  THIS IS THE MOST COMMON ERROR - READ CAREFULLY!              ║
╚═══════════════════════════════════════════════════════════════╝

COBOL files are converted to Spring JPA repositories. 
DO NOT use Java file I/O classes!

❌ FORBIDDEN PATTERNS (will NOT compile):
  FileReader accountFileReader = new FileReader("accounts.dat");
  FileWriter accountFileWriter = new FileWriter("accounts.dat");
  BufferedReader reader = new BufferedReader(...);
  accountFileReader.read();
  accountFileWriter.write();

✅ CORRECT PATTERN (use repository):
  @Autowired private AccountRecordRepository accountRecordRepository;
  
  // OPEN file -> No-op (Spring manages connections)
  // CLOSE file -> No-op (Spring manages connections)
  
  // READ file -> repository.findById() or findAll()
  Optional<AccountRecord> record = accountRecordRepository.findById(accountId);
  
  // WRITE record -> repository.save()
  accountRecordRepository.save(accountRecord);
  
  // DELETE record -> repository.delete()
  accountRecordRepository.delete(accountRecord);

CONVERSION TABLE:
| COBOL Operation      | Java Repository Pattern                    |
|---------------------|-------------------------------------------|
| OPEN INPUT file     | // No-op - Spring manages                  |
| OPEN OUTPUT file    | // No-op - Spring manages                  |
| CLOSE file          | // No-op - Spring manages                  |
| READ file INTO rec  | repository.findById(id) or findAll()      |
| WRITE record        | repository.save(entity)                    |
| REWRITE record      | repository.save(entity)                    |
| DELETE record       | repository.delete(entity)                  |
| START file KEY = x  | repository.findById(x)                     |
- Need to find by field? -> Use findAll() + filter
- Need to check existence? -> Use existsById()
"""

    def _build_service_dependencies_section(self, service_dependencies: list) -> str:
        """Build section describing available injected services for CALL conversion"""
        if not service_dependencies:
            return ""
        
        service_lines = []
        for svc in service_dependencies:
            svc_name = svc.get('name', 'UnknownService')
            svc_var = svc.get('variable', svc_name[0].lower() + svc_name[1:])
            # Derive context class from service name (CalcutilService -> CalcutilProgramContext)
            ctx_class = svc_name.replace('Service', 'ProgramContext')
            service_lines.append(f"  - {svc_name} (injected as: {svc_var})")
            service_lines.append(f"    Entry method: {svc_var}.execute({ctx_class} ctx)")
            service_lines.append(
                f"    Use these EXACT Java identifiers: class {ctx_class}, variable {svc_var} "
                f"(do not misspell or reorder letters; e.g. keep QUERY spelled QUERY)."
            )
        
        service_list = '\n'.join(service_lines)
        
        return f"""
╔═══════════════════════════════════════════════════════════════╗
║  🚨 AVAILABLE SERVICES FOR COBOL CALL CONVERSION             ║
╚═══════════════════════════════════════════════════════════════╝

The following services are injected via @Autowired and available for CALL:

{service_list}

⛔ FORBIDDEN (hard failure in review) when a callee appears above:
   - throw new IllegalStateException("Missing ... CALL ...") or "... missing injected service ..."
   - Any stub that does NOT invoke the matching `variable.execute(...ProgramContext)` after mapping parameters.
   You MUST emit a real delegation — the engine has already wired the bean.

HOW TO CONVERT COBOL CALL:

COBOL:
    CALL 'CALCUTIL' USING WS-CALC-RECORD.

Java (CORRECT):
    // 1. Create context for subprogram
    CalcutilProgramContext calcutilCtx = new CalcutilProgramContext();
    
    // 2. Copy input fields from current context
    calcutilCtx.setWsOperation(ctx.getWsOperation());
    calcutilCtx.setWsOperand1(ctx.getWsOperand1());
    calcutilCtx.setWsOperand2(ctx.getWsOperand2());
    
    // 3. Call the service
    calcutilCtx = calcutilService.execute(calcutilCtx);
    
    // 4. Copy results back to current context
    ctx.setWsResult(calcutilCtx.getWsResult());
    ctx.setWsReturnCode(calcutilCtx.getWsReturnCode());
    ctx.setWsErrorMessage(calcutilCtx.getWsErrorMessage());

❌ DO NOT USE:
    wsCalcRecord.call();              // Records don't have call() method
    ctx.getWsCalcRecord().execute();  // Nested objects don't exist
    new WsCalcRecord().callCalculator();  // Wrong pattern
"""
    
    def _build_blueprint_context_section(self, context: dict) -> str:
        """
        Build blueprint context section for architecture-aware generation (§6.3).
        
        Extracts per-paragraph CICS details and consolidation map from the
        blueprint context injected by ServiceGenerator. Only includes data
        relevant to the current paragraph to minimize token consumption.
        """
        blueprint_entities = context.get('blueprint_entities', [])
        blueprint_cics_intent = context.get('blueprint_cics_intent', {})
        consolidation_map = context.get('consolidation_map', {})
        paragraph_cics_details = context.get('paragraph_cics_details', {})
        
        # Nothing to show if no blueprint data at all
        if not blueprint_entities and not blueprint_cics_intent and not consolidation_map:
            return ""
        
        parts = []
        parts.append("""
═══════════════════════════════════════════════════════════════
BLUEPRINT CONTEXT (Architecture-Aware Generation)
═══════════════════════════════════════════════════════════════""")
        
        # Consolidation map — stale record name -> merged WorkingStorage class
        if consolidation_map:
            map_lines = '\n'.join(
                f"    {old} -> {new}" for old, new in consolidation_map.items()
            )
            parts.append(f"""
Consolidation map (old record name -> merged WorkingStorage class):
{map_lines}

Use the WorkingStorage class name (right side) when generating field access code.
Do NOT use the stale record class name (left side).""")
        
        # Blueprint entities — entity names and field lists for preventing
        # WRONG_ENTITY_GETTER errors (the LLM needs to know what entities exist)
        if blueprint_entities:
            entity_lines = []
            for ent in blueprint_entities:
                ent_name = ent.get('name', '') if isinstance(ent, dict) else str(ent)
                fields = ent.get('fields', []) if isinstance(ent, dict) else []
                if fields:
                    field_names = ', '.join(
                        f.get('name', '') if isinstance(f, dict) else str(f)
                        for f in fields
                    )
                    entity_lines.append(f"    {ent_name}: [{field_names}]")
                else:
                    entity_lines.append(f"    {ent_name}")
            if entity_lines:
                ent_block = '\n'.join(entity_lines)
                parts.append(f"""
Blueprint entities (use these exact names and fields):
{ent_block}""")

        # Per-paragraph CICS metadata (scoped to current paragraph only per §6.3)
        if paragraph_cics_details:
            cics_lines = []
            cmd_type = paragraph_cics_details.get('command_type', '')
            repo_field = paragraph_cics_details.get('repository_field', '')
            spring_op = paragraph_cics_details.get('spring_operation', '')
            target_entity = paragraph_cics_details.get('target_entity', '')
            key_field = paragraph_cics_details.get('key_field', '')
            
            if cmd_type:
                cics_lines.append(f"    Command type: {cmd_type}")
            if repo_field:
                cics_lines.append(f"    Repository field: {repo_field}")
            if spring_op:
                cics_lines.append(f"    Spring operation: {spring_op}")
            if target_entity:
                cics_lines.append(f"    Target entity: {target_entity}")
            if key_field:
                cics_lines.append(f"    Key field: {key_field}")
            
            if cics_lines:
                cics_block = '\n'.join(cics_lines)
                parts.append(f"""
CICS metadata for this paragraph:
{cics_block}

Use the exact repository_field and spring_operation shown above for CICS operations.""")
        
        return '\n'.join(parts)


    # ── Gate A Bridge prompt sections ──

    def _build_artifact_context_section(self, context: dict) -> str:
        """Build prompt section from per-program analysis artifact slices.

        Shows the LLM what CICS transactions, BMS maps, JCL datasets, and
        DB2 tables are relevant to this specific program.
        """
        artifact_ctx = context.get('program_artifact_context')
        if not artifact_ctx or artifact_ctx.is_empty():
            return ""

        parts = ["""
═══════════════════════════════════════════════════════════════
ANALYSIS ARTIFACTS (scoped to this program)
═══════════════════════════════════════════════════════════════"""]

        # CICS response code declaration guidance -- prevents Gate B from
        # emitting switch(resp) without the preceding declaration.
        if artifact_ctx.cics_transactions or artifact_ctx.cics_vsam_files:
            parts.append("""CICS Response Code Pattern:
    Every EXEC CICS command must declare its response variable BEFORE the switch:
        int resp = 0;
        // ... CICS call that sets resp ...
        switch (resp) { case 0: /* normal */ break; default: throw ...; }
    Do NOT use resp without declaring it first.""")

        # CICS
        if artifact_ctx.cics_transactions:
            txn_lines = []
            for txn in artifact_ctx.cics_transactions:
                tid = txn.get("name") or txn.get("transaction_id") or "?"
                prog = txn.get("program") or "?"
                txn_lines.append(f"    {tid} -> {prog}")
            parts.append("CICS Transactions mapped to this program:\n" + "\n".join(txn_lines))

        if artifact_ctx.cics_vsam_files:
            file_lines = []
            for f in artifact_ctx.cics_vsam_files:
                fname = f.get("name") or "?" if isinstance(f, dict) else str(f)
                dsname = f.get("dsname", "") if isinstance(f, dict) else ""
                ops = []
                for op in ["read", "update", "add", "delete", "browse"]:
                    if isinstance(f, dict) and f.get(op):
                        ops.append(op.upper())
                ops_str = ", ".join(ops) if ops else "READ"
                file_lines.append(f"    {fname} ({dsname}) — {ops_str}")
            parts.append("CICS VSAM Files:\n" + "\n".join(file_lines))

        # BMS
        if artifact_ctx.bms_maps:
            for bms in artifact_ctx.bms_maps:
                map_name = bms.get("map_name", "?")
                dto_class = bms.get("dto_class", "?")
                fields = bms.get("fields", [])
                field_lines = [f"      - {f.get('name', '?')} (getter: {f.get('getter', '?')}, setter: {f.get('setter', '?')})" for f in fields[:20]]
                if len(fields) > 20:
                    field_lines.append(f"      ... and {len(fields) - 20} more fields — see BMS DTO definition for {dto_class}")
                parts.append(f"BMS Map: {map_name} -> DTO: {dto_class}\n" + "\n".join(field_lines))

        # JCL
        if artifact_ctx.jcl_step_name:
            parts.append(f"JCL Step: {artifact_ctx.jcl_step_name}")
        if artifact_ctx.jcl_datasets:
            ds_lines = []
            for ds in artifact_ctx.jcl_datasets[:15]:
                dd = ds.get("dd_name") or ds.get("name") or "?" if isinstance(ds, dict) else str(ds)
                dsn = ds.get("dataset") or ds.get("dsname") or "" if isinstance(ds, dict) else ""
                disp = ds.get("disposition") or "" if isinstance(ds, dict) else ""
                ds_lines.append(f"    {dd}: {dsn} ({disp})")
            parts.append("JCL Datasets:\n" + "\n".join(ds_lines))

        # DB2
        if artifact_ctx.db2_tables:
            for tbl in artifact_ctx.db2_tables:
                tbl_name = tbl.get("name", "?")
                cols = tbl.get("columns", [])
                col_lines = [f"      - {c.get('name', '?')}: {c.get('type', 'VARCHAR')}" + (" NOT NULL" if not c.get('nullable', True) else "") for c in cols[:20]]
                parts.append(f"DB2 Table: {tbl_name}\n" + "\n".join(col_lines))

        return "\n\n".join(parts)

    def _build_gate_a_signatures_section(self, context: dict) -> str:
        """Build prompt section showing exact Gate A output signatures.

        Tells the LLM the exact class names, method signatures, and field
        accessors that Gate A generated, so it references real classes.
        """
        sigs = context.get('gate_a_signatures')
        if not sigs or sigs.is_empty():
            return ""

        parts = ["""
═══════════════════════════════════════════════════════════════
GATE A OUTPUT — USE THESE EXACT NAMES (do NOT invent your own)
═══════════════════════════════════════════════════════════════"""]

        # BMS DTOs
        if sigs.bms_dtos:
            dto_lines = []
            for map_name, info in sigs.bms_dtos.items():
                cls = info.get("class_name", "?")
                fields = info.get("fields", [])
                dto_lines.append(f"    {map_name} -> {cls}")
                for f in fields[:15]:
                    dto_lines.append(f"        .{f.get('getter', '?')}() / .{f.get('setter', '?')}(value)")
            parts.append("BMS DTO classes (use these exact class and method names):\n" + "\n".join(dto_lines))

        # Repositories
        if sigs.repositories:
            repo_lines = []
            for entity_name, info in sigs.repositories.items():
                cls = info.get("class_name", "?")
                methods = info.get("methods", [])
                repo_lines.append(f"    {cls} — methods: {', '.join(methods)}")
            parts.append("Repository interfaces (use these exact names):\n" + "\n".join(repo_lines))

        # SQL entities
        if sigs.sql_entities:
            entity_lines = []
            for table_name, info in sigs.sql_entities.items():
                cls = info.get("class_name", "?")
                cols = info.get("columns", [])
                col_summary = ", ".join(f"{c.get('java_name', '?')}:{c.get('type', 'String')}" for c in cols[:10])
                entity_lines.append(f"    {table_name} -> {cls} ({col_summary})")
            parts.append("JPA Entity classes (use these exact names and field types):\n" + "\n".join(entity_lines))

        # Shared utilities / exceptions (Phase 2)
        if sigs.utility_classes:
            parts.append(
                "Utility & exception classes (Gate A Phase 2 — use exact class names):\n    "
                + "\n    ".join(sigs.utility_classes)
            )

        # CICS exceptions
        if sigs.cics_exceptions:
            parts.append("CICS Exception classes (use these for CICS error handling):\n    " + "\n    ".join(sigs.cics_exceptions))

        return "\n\n".join(parts)
    
    def _build_complexity_guidance(self, complexity: int) -> str:
        """Build complexity-specific guidance"""
        if complexity > 15:
            return f"""
═══════════════════════════════════════════════════════════════
CRITICAL: HIGH COMPLEXITY LOGIC (Cyclomatic Complexity: {complexity})
═══════════════════════════════════════════════════════════════

This COBOL logic contains GO TO statements and/or complex PERFORM THRU patterns.
You MUST refactor into maintainable Java:

1. STATE MACHINE PATTERN:
   - Convert GO TO logic into a State Machine
   - Use Switch/Case with enum states
   - Each paragraph becomes a state

2. EXTRACT HELPER METHODS:
   - Each COBOL paragraph -> separate Java method
   - Keep methods under 30 lines

3. GUARD CLAUSES:
   - Use early returns instead of nested IF/ELSE
   - Reduce nesting depth to max 2 levels
"""
        elif complexity > 10:
            return f"""
WARNING: Moderate complexity logic (Cyclomatic Complexity: {complexity})
- Extract helper methods for clarity
- Use guard clauses (early returns)
- Keep methods under 50 lines
"""
        return ""
    
    def _build_reference_implementation(self, snippet: str, is_partial: bool = False) -> str:
        """Build the reference implementation prompt section.

        Args:
            snippet: Java code snippet from DeterministicSeedGenerator.
            is_partial: True when some CICS context fields were unresolved.

        Returns:
            Formatted prompt section string.
        """
        if is_partial:
            return (
                "## REFERENCE IMPLEMENTATION (PARTIAL) — Note: Some JPA "
                "repositories/entities could not be resolved\n\n"
                "The following code was generated deterministically from the IR "
                "and blueprint.\n"
                "Some CICS context fields could not be resolved — you MUST "
                "determine the correct\n"
                "repository, entity type, or finder method for the TODO-marked "
                "sections.\n"
                "Preserve the overall structure and BigDecimal scale/rounding.\n\n"
                f"```java\n{snippet}\n```"
            )
        return (
            "## REFERENCE IMPLEMENTATION — use this as your starting point, "
            "refine as needed\n\n"
            "The following code was generated deterministically from the IR "
            "and blueprint.\n"
            "It is structurally correct for CICS/COMPUTE operations. Refine it "
            "to match\n"
            "the full method context, but preserve the repository calls, entity "
            "types,\n"
            "finder methods, and BigDecimal scale/rounding.\n\n"
            f"```java\n{snippet}\n```"
        )

    def _build_context_ownership_constraint(
        self, program_context_type: str, context: dict
    ) -> str:
        """Build a dynamic constraint that names the exact ProgramContext type.

        Tells the LLM which ProgramContext it may use and explicitly forbids
        sibling program contexts.  This reduces cross-program type confusion
        in multi-program wave conversions.
        """
        if not program_context_type or program_context_type == "ProgramContext":
            return ""

        # Build examples of sibling context types to forbid
        service_deps = context.get("service_dependencies", [])
        sibling_examples = []
        for dep in service_deps:
            dep_name = dep.get("name", "") if isinstance(dep, dict) else str(dep)
            if dep_name and dep_name.endswith("Service"):
                sibling_ctx = dep_name.replace("Service", "ProgramContext")
                sibling_examples.append(sibling_ctx)

        forbidden_line = ""
        if sibling_examples:
            forbidden_line = (
                f"\n  ❌ FORBIDDEN context types: {', '.join(sibling_examples)}"
                f"\n     These exist in shared-module but belong to their own programs."
            )

        return (
            f"═══ PROGRAMCONTEXT TYPE CONSTRAINT ═══\n"
            f"  The ONLY ProgramContext type you may reference: {program_context_type}\n"
            f"  All ctx.getX() / ctx.setX() calls MUST be on {program_context_type}.{forbidden_line}\n"
            f"\n"
            f"  ❌ FORBIDDEN: Do NOT write the bare class name `ProgramContext` anywhere.\n"
            f"     Always use the full prefixed name `{program_context_type}`.\n"
            f"     This applies to: method parameters, field declarations, local variables,\n"
            f"     casts, generic type arguments, and import statements.\n"
            f"     ❌ WRONG:   private ProgramContext ctx;\n"
            f"     ✅ CORRECT: private {program_context_type} ctx;\n"
            f"\n"
            f"  If this program CALLs another program, inject that program's *Service\n"
            f"  via @Autowired and call service.execute(). Do NOT construct or reference\n"
            f"  the called program's ProgramContext directly.\n"
            f"  Violation of this constraint will cause compilation failure.\n"
            f"═══════════════════════════════════════"
        )

    def _build_requirements(self, program_context_type: str = "ProgramContext") -> str:
        """Build requirements section - CRITICAL STATE MANAGEMENT RULES"""
        return f"""
╔═══════════════════════════════════════════════════════════════╗
║  🚨🚨🚨 CRITICAL: USE EXACT NAMES - DO NOT INVENT! 🚨🚨🚨      ║
╚═══════════════════════════════════════════════════════════════╝

BEFORE YOU START CODING:
1. Check the AVAILABLE REPOSITORIES section above
2. Check the AVAILABLE ENTITIES section above
3. Use EXACT names - DO NOT invent or modify them!

═══════════════════════════════════════════════════════════════
CRITICAL REQUIREMENTS
═══════════════════════════════════════════════════════════════

0. NAMING (MOST CRITICAL - READ THIS FIRST!):
   ⚠️  USE EXACT NAMES FROM CONTEXT - DO NOT INVENT!
   
   Repository Variables:
   - Use EXACT variable names from AVAILABLE REPOSITORIES section
   - ❌ NEVER invent: repository_delete, repo, customerRepo
   - ✅ ALWAYS use exact: dailyDiscountsRepository, customerMasterRepository
   
   Entity Classes:
   - Use EXACT class names from AVAILABLE ENTITIES section
   - ❌ NEVER add suffix: DailyDiscountsEntity, CustomerMasterEntity
   - ✅ ALWAYS use exact: DailyDiscounts, CustomerMaster
   
   IF YOU INVENT A NAME, THE CODE WILL NOT COMPILE!

1. STATE MANAGEMENT (CRITICAL):
   - ALL WORKING-STORAGE variables MUST be in {program_context_type}
   - Every method MUST take {program_context_type} as first parameter
   - NEVER store state in service class fields
   - Spring @Service classes are Singletons (shared across requests)

╔═══════════════════════════════════════════════════════════════╗
║  🚨 COBOL COPYBOOK RECORDS ARE FLATTENED - NOT NESTED!       ║
╚═══════════════════════════════════════════════════════════════╝

When COBOL uses COPY to include a record (like WS-CALC-RECORD from DATADEF),
the fields are FLATTENED directly into the ProgramContext.

COBOL:
    01  WS-CALC-RECORD.
        05  WS-OPERATION      PIC X(10).
        05  WS-OPERAND-1      PIC S9(9)V99.
        05  WS-OPERAND-2      PIC S9(9)V99.
        05  WS-RESULT         PIC S9(9)V99.

Java ProgramContext (FLATTENED - fields are directly on context):
    - ctx.getWsOperation()    -> String
    - ctx.setWsOperation(value)
    - ctx.getWsOperand1()     -> BigDecimal
    - ctx.setWsOperand1(value)
    - ctx.getWsOperand2()     -> BigDecimal
    - ctx.setWsOperand2(value)
    - ctx.getWsResult()       -> BigDecimal
    - ctx.setWsResult(value)

❌ WRONG - DO NOT USE NESTED OBJECTS:
    WsCalcRecord record = ctx.getWsCalcRecord();  // NO! Method doesn't exist
    ctx.setWsCalcRecord(new WsCalcRecord());      // NO! Don't create nested object
    record.setWsOperation("ADD");                  // NO! Fields are on ctx directly

✅ CORRECT - USE FLATTENED FIELDS:
    ctx.setWsOperation("ADD");
    ctx.setWsOperand1(new BigDecimal("10"));
    ctx.setWsOperand2(new BigDecimal("20"));
    // After calculation:
    ctx.setWsResult(result);

╔═══════════════════════════════════════════════════════════════╗
║  🚨 COBOL CALL STATEMENT CONVERSION (CRITICAL!)              ║
╚═══════════════════════════════════════════════════════════════╝

COBOL programs call subprograms using CALL with BY REFERENCE parameters.
In Java, this is converted to Spring service injection.

COBOL:
    CALL 'CALCUTIL' USING WS-CALC-RECORD.

Java (CORRECT - use injected service):
    // Service is injected via @Autowired (already done in class header)
    // @Autowired private CalcutilService calcutilService;
    
    // Create subprogram context from current context fields
    CalcutilProgramContext calcutilCtx = new CalcutilProgramContext();
    calcutilCtx.setWsOperation(ctx.getWsOperation());
    calcutilCtx.setWsOperand1(ctx.getWsOperand1());
    calcutilCtx.setWsOperand2(ctx.getWsOperand2());
    
    // Call the service
    calcutilCtx = calcutilService.execute(calcutilCtx);
    
    // Copy results back to current context
    ctx.setWsResult(calcutilCtx.getWsResult());
    ctx.setWsReturnCode(calcutilCtx.getWsReturnCode());
    ctx.setWsErrorMessage(calcutilCtx.getWsErrorMessage());

❌ WRONG - DO NOT USE:
    wsCalcRecord.call();              // NO! Records don't have call() method
    wsCalcRecord.callCalculator();    // NO! This doesn't exist
    ctx.getWsCalcRecord().execute();  // NO! Nested object doesn't exist

✅ CHECK: If you see 'CALL' in IR statements, the called service is available as:
    - Service name: CalcutilService (injected as calcutilService)
    - Entry method: calcutilService.execute(CalcutilProgramContext ctx)

╔═══════════════════════════════════════════════════════════════╗
║  🚨 COBOL ACCEPT/DISPLAY CONVERSION (CONSOLE I/O)            ║
╚═══════════════════════════════════════════════════════════════╝

COBOL ACCEPT gets input from console. COBOL DISPLAY writes to console.

COBOL:
    DISPLAY "Enter operation: ".
    ACCEPT WS-OPERATION.

In a Spring Boot REST/batch deployment, ACCEPT is typically a no-op because
there is no interactive console. The value should already be pre-populated
on the ProgramContext by the caller (controller or batch runner).

Java (CORRECT — read from pre-populated context field):
    // ACCEPT WS-OPERATION -> value is pre-populated on context by caller
    String operation = ctx.getWsOperation();
    if (operation == null || operation.isBlank()) {{
        log.warn("WS-OPERATION not pre-populated on context");
    }}

❌ WRONG - DO NOT USE:
    ctx.getScanner().nextLine();         // NO! Context has no scanner
    ctx.getConsoleScanner().nextLine();  // NO! This doesn't exist
    ctx.acceptInput();                   // NO! This doesn't exist
    new java.util.Scanner(System.in)     // NO! No interactive console in Spring Boot

✅ CORRECT - READ FROM CONTEXT:
    ctx.getWsOperation()  // Value pre-populated by caller

  2. COBOL FILE I/O CONVERSION (CRITICAL - NO FILE READERS!):
   COBOL files are converted to Spring JPA repositories. DO NOT use file readers/writers!
   
   COBOL FILE-CONTROL:
       SELECT ACCOUNT-FILE ASSIGN TO "accounts.dat"
       
   Java Conversion:
   ❌ WRONG - DO NOT USE:
       accountFileReader = new FileReader("accounts.dat");
       accountFileWriter = new FileWriter("accounts.dat");
       BufferedReader reader = ...
       
   ✅ CORRECT - USE REPOSITORY:
       @Autowired AccountRecordRepository accountRecordRepository;
       
   FILE OPERATION CONVERSION:
   - OPEN INPUT file -> // No-op (Spring manages connections)
   - OPEN OUTPUT file -> // No-op (Spring manages connections)
   - CLOSE file -> // No-op (Spring manages connections)
   - READ file -> repository.findById() or repository.findAll()
   - WRITE record -> repository.save(entity)
   - REWRITE record -> repository.save(entity)
   - DELETE record -> repository.delete(entity)
   - START file -> // No-op or use repository query
   
   Example:
   COBOL:
       READ ACCOUNT-FILE INTO WS-ACCOUNT-REC
           INVALID KEY
               SET ACCOUNT-NOT-FOUND TO TRUE
       END-READ
   
   Java:
       Optional<AccountRecord> record = accountRecordRepository.findById(accountId);
       if (record.isEmpty()) {{
           ctx.setAccountFoundFlag("N");  // ACCOUNT-NOT-FOUND
       }} else {{
           // Copy fields to context
           ctx.setWorkAccountNumber(record.get().getAccountNumber());
           ctx.setWorkBalance(record.get().getBalance());
       }}

  3. SQL CONVERSION (CRITICAL):
   - CONNECT -> No code needed (Spring manages connections automatically)
   - DISCONNECT -> No code needed (Spring manages connections automatically)
   - DO NOT use DataSource.getConnection() directly
   - COMMIT -> Use @Transactional annotation (auto-commit)
   - ROLLBACK -> Exception handling in @Transactional
   - SELECT -> Prefer listed repository methods; otherwise use findAll() + Java Stream filtering
   - INSERT -> Use repository.save(entity)
   - UPDATE -> Load entity, modify fields, repository.save(entity)
   - DELETE -> Use repository.deleteById(id) or repository.delete(entity)
   - DECLARE CURSOR -> Prefer listed repository cursor methods; otherwise repository.findAll()
   - FETCH -> Use Java for-each loop or Stream over List
   - DO NOT use cursor index/rows pattern (c1CursorIndex, c1CursorRows)
   - SQLCODE checks -> Use try-catch blocks:
     * SQLCODE = 0 -> Success (no exception)
     * SQLCODE != 0 -> Catch SQLException or DataAccessException
     * SQLCODE = 100 -> Empty result (Optional.empty() or empty list)
   
   ⚠️  CRITICAL: DO NOT INVENT CUSTOM REPOSITORY METHODS!
   - Use ONLY methods listed in AVAILABLE REPOSITORIES (including any custom methods shown)
   - If a required method is NOT listed, use standard CRUD or leave a TODO comment
   - Custom @Query methods are allowed ONLY if listed above
   
   CRITICAL NAMING CONVENTIONS:
   - Use ctx.setSqlCode() NOT ctx.setSqlcode() (camelCase with capital 'C')
   - Use ctx.getSqlCode() NOT ctx.getSqlcode()
   - Use ctx.setSqlerrmc() for error messages
   
   Example:
   ❌ WRONG: ctx.setSqlcode(0);
   ✅ CORRECT: ctx.setSqlCode(0);
   
   ❌ WRONG: if (ctx.getSqlcode() == 0)
   ✅ CORRECT: if (ctx.getSqlCode() == 0)

2.5. PERFORM UNTIL CONVERSION (CRITICAL - LOOP CONTROL):
   COBOL uses 88-level condition names (like WS-STOP, WS-CONTINUE, WS-EOF) to control loops.
   These are NOT methods on the context - they are FLAG FIELD comparisons.
   
   COBOL:
       01  WS-CONTINUE-FLAG    PIC X(1) VALUE 'Y'.
           88  WS-STOP         VALUE 'N'.
           88  WS-CONTINUE     VALUE 'Y'.
       
       PERFORM 2000-PROCESS UNTIL WS-STOP.
   
   ❌ WRONG - DO NOT USE:
       while (!ctx.isStop()) {{ ... }}       // NO! isStop() doesn't exist
       while (ctx.isContinue()) {{ ... }}    // NO! isContinue() doesn't exist
       while (!ctx.getWsStop()) {{ ... }}    // NO! WS-STOP is not a field
   
   ✅ CORRECT - USE FLAG FIELD COMPARISON:
       // WS-STOP means wsContinueFlag == "N"
       while (!"N".equalsIgnoreCase(ctx.getWsContinueFlag() != null ? 
              ctx.getWsContinueFlag().trim() : "Y")) {{
           process(ctx);
       }}
       
       // Or more simply:
       while ("Y".equalsIgnoreCase(ctx.getWsContinueFlag())) {{
           process(ctx);
       }}
   
   KEY INSIGHT:
   - 88-level WS-STOP with VALUE 'N' -> check if flag == "N"
   - 88-level WS-CONTINUE with VALUE 'Y' -> check if flag == "Y"
   - PERFORM UNTIL WS-STOP -> loop WHILE flag != "N" (or while flag == "Y")
   - Look for the parent field (e.g., WS-CONTINUE-FLAG) in the variable mapping

3. EVALUATE STATEMENT CONVERSION (CRITICAL - BUSINESS LOGIC!):
   ⚠️  EVALUATE statements contain CRITICAL business logic that MUST be preserved!
   
   **Pattern 1: EVALUATE TRUE (Condition Chain)**
   COBOL:
       EVALUATE TRUE
           WHEN condition1
               statements1
           WHEN condition2
               statements2
           WHEN OTHER
               statements3
       END-EVALUATE
   
   Java (MUST use if-else):
       if (condition1) {{
           statements1
       }} else if (condition2) {{
           statements2
       }} else {{
           statements3
       }}
   
   **Pattern 2: EVALUATE variable (Value Match)**
   COBOL:
       EVALUATE STATUS-CODE
           WHEN 'A'
               statements1
           WHEN 'B'
               statements2
           WHEN OTHER
               statements3
       END-EVALUATE
   
   Java (use switch):
       switch (statusCode) {{
           case "A":
               statements1
               break;
           case "B":
               statements2
               break;
           default:
               statements3
       }}
   
   **CRITICAL RULES FOR EVALUATE CONVERSION**:
   ✅ ALWAYS check IR for EVALUATE statements in the paragraph
   ✅ WHEN OTHER -> else or default clause
   ✅ Preserve ALL conditions and branches
   ✅ Use BigDecimal.compareTo() for numeric comparisons
   ✅ Test boundary conditions (<=, >=, <, >)
   ✅ NEVER skip EVALUATE - it contains business logic!
   
   **Example: Tiered Calculation (Generic Pattern)**
   COBOL:
       EVALUATE TRUE
           WHEN AMOUNT <= 1000
               MOVE 5 TO RATE
           WHEN AMOUNT <= 5000
               MOVE 10 TO RATE
           WHEN AMOUNT <= 10000
               MOVE 15 TO RATE
           WHEN OTHER
               MOVE 20 TO RATE
       END-EVALUATE
   
   Java (CORRECT):
       BigDecimal rate;
       if (amount.compareTo(new BigDecimal("1000")) <= 0) {{
           rate = new BigDecimal("5");
       }} else if (amount.compareTo(new BigDecimal("5000")) <= 0) {{
           rate = new BigDecimal("10");
       }} else if (amount.compareTo(new BigDecimal("10000")) <= 0) {{
           rate = new BigDecimal("15");
       }} else {{
           rate = new BigDecimal("20");
       }}
       ctx.setRate(rate);
   
   ❌ WRONG: rate = ctx.getRate(); // This skips the business logic!

4. NUMERIC PRECISION:
   - Use BigDecimal for ALL financial calculations
   - NEVER use double or float for money
   - Use compareTo() for comparisons, not equals()

5. EXCEPTION HANDLING:
   - Throw specific exceptions
   - Log before throwing
   - Include business context in messages
   - Use concrete exception classes (NOT abstract DataAccessException)
   - For database errors, use: DataAccessResourceFailureException
   - CRITICAL: Add import: import org.springframework.dao.DataAccessResourceFailureException;
   
   ⚠️ VARIABLE SCOPING IN TRY-CATCH (CRITICAL!):
   Variables declared inside try block are NOT visible in catch block!
   
   ❌ WRONG - Variable out of scope:
       try {{
           String customerId = ctx.getHcustid();  // Declared in try
           repository.save(entity);
       }} catch (Exception ex) {{
           throw new Exception("Failed for " + customerId);  // ERROR! customerId not in scope
       }}
   
   ✅ CORRECT - Declare variable BEFORE try:
       String customerId = ctx.getHcustid();  // Declared BEFORE try
       try {{
           repository.save(entity);
       }} catch (Exception ex) {{
           throw new Exception("Failed for " + customerId);  // OK! customerId is in scope
       }}

6. LOGGING:
   - CRITICAL: Use 'log' for logging (NOT 'logger')
   - The service class uses @Slf4j which creates a 'log' variable
   - Example: log.info("message"), log.error("error", exception)

7. REPOSITORY USAGE:
   - Use repository methods for ALL database access
   - USE ONLY STANDARD CRUD METHODS:
     * save(entity) - Save or update
     * findAll() - Get all records
     * findById(id) - Get by ID
     * deleteById(id) - Delete by ID
     * delete(entity) - Delete entity
     * count() - Count records
     * existsById(id) - Check existence
   - DO NOT INVENT CUSTOM QUERY METHODS
   - If you need filtering, use findAll() + Java Stream AS LAST RESORT ONLY
     (Note: This is not optimal for performance, but acceptable for correctness)
   - Handle Optional<> properly
   - Use @Transactional for write operations
   
   ⚠️  STOP CONDITIONS - IF ANY OF THESE ARE TRUE, FAIL EXPLICITLY:
   - Required entity is missing from AVAILABLE ENTITIES list
   - Required repository is missing from AVAILABLE REPOSITORIES list
   - Required DTO is missing from context
   
   IF MISSING:
   - DO NOT guess or invent
   - Leave a TODO comment: // TODO: Missing [entity/repository/DTO] - [name]
   - Throw an exception or use placeholder

8. CODE QUALITY:
   - Use meaningful variable names
   - Add JavaDoc comments
   - Keep methods under 50 lines
   - Use Java 17 features

═══════════════════════════════════════════════════════════════
🛑 STOP! MANDATORY VERIFICATION BEFORE SUBMITTING CODE 🛑
═══════════════════════════════════════════════════════════════

Go through EACH item below. If ANY check fails, FIX IT before submitting:

STEP 0: VERIFY GETTER/SETTER SIGNATURES (MOST CRITICAL!)
  □ Every ctx.getXxx() call has ZERO arguments inside parentheses
  □ Every ctx.setXxx(value) call has EXACTLY ONE argument
  □ NO ctx.getXxx(value) - this is INVALID!
  □ NO ctx.setXxx() without argument - this is INVALID!
  
  EXAMPLES TO CHECK:
  ❌ ctx.getHcustid(0);     -> WRONG! Change to: ctx.setHcustid(0);
  ❌ ctx.getUsername("x");  -> WRONG! Change to: ctx.setUsername("x");
  ❌ ctx.getHcustid(-1);    -> WRONG! Change to: ctx.setHcustid(-1);
  ❌ ctx.setWsRecordCount() -> WRONG! Change to: ctx.getWsRecordCount()

STEP 1: VERIFY EVERY ctx.getXxx() CALL
  □ Find each ctx.getXxx() in your code
  □ Ensure it has NO arguments (empty parentheses only!)
  □ Look up the method in the VARIABLE MAPPING table above
  □ If the method is NOT in the table, it DOES NOT EXIST - remove it!
  □ Verify you used the FULL method name (not abbreviated)

STEP 2: VERIFY NO FILE I/O PATTERNS
  □ Search your code for: FileReader, FileWriter, BufferedReader, BufferedWriter
  □ Search your code for: accountFile, transactionFile, or any *File* variable
  □ If found, REPLACE with repository pattern

STEP 3: VERIFY NO NESTED METHODS
  □ Check that you have ONLY ONE method definition
  □ No helper methods defined inside the main method
  □ If you need helper logic, use inline code or lambdas

STEP 4: VERIFY TYPE CONSISTENCY
  □ Check each arithmetic operation uses correct types
  □ Integer fields: use +, -, *, / operators
  □ BigDecimal fields: use CobolMath.add(), CobolMath.subtract(), CobolMath.multiply(), CobolMath.divide()
  □ No mixing Long/Integer/BigDecimal without explicit conversion

STEP 5: VERIFY ENTITY/REPOSITORY METHODS
  □ Every entity method (entity.setXxx) must exist on the entity
  □ Every repository method must be standard CRUD or listed above
  □ No invented custom query methods

Final verification:

✅ Did you convert ALL IR statements in the exact order shown?
✅ Did you handle every EVALUATE branch (including WHEN OTHER)?
✅ Did you use ONLY approved entity/repository/DTO names from context?
✅ Did you avoid inventing any custom repository methods?
✅ Does the method compile standalone (no missing imports/types)?
✅ Did you use ctx.setSqlCode() (capital C) not ctx.setSqlcode()?
✅ Did you use 'log' for logging (not 'logger')?
✅ Did you avoid cursor patterns (openCursor, setC1CursorRows, etc.)?
✅ CRITICAL: Every ctx.getXxx() has NO ARGUMENTS?
✅ CRITICAL: Every ctx.setXxx() has EXACTLY ONE ARGUMENT?
✅ NO ctx.getXxx(value) patterns anywhere? (should be setXxx!)
✅ NO ctx.setXxx() empty patterns anywhere? (should be getXxx!)

IF ANY CHECK FAILS:
- Fix the issue before submitting
- If you cannot fix it, leave a TODO comment

═══════════════════════════════════════════════════════════════
OUTPUT FORMAT (CRITICAL - READ CAREFULLY)
═══════════════════════════════════════════════════════════════

Generate ONLY the method implementation. Nothing else.

DO NOT INCLUDE:
❌ import statements
❌ package declarations
❌ class declarations (public class ...)
❌ @Service or other class-level annotations
❌ class opening/closing braces
❌ other methods or helper methods
❌ explanatory text before or after the code
❌ NESTED METHOD DEFINITIONS (Java does NOT support methods inside methods!)

⚠️ CRITICAL: JAVA DOES NOT SUPPORT NESTED METHODS!
❌ WRONG - This is INVALID Java syntax:
    public void mainMethod(Context ctx) {{
        ... some code ...
        
        ... local helper - THIS IS INVALID! ...
        int helperMethod(String s) {{
            return s.length();
        }}
    }}

✅ CORRECT - Use inline code or lambda if needed:
    public void mainMethod(Context ctx) {{
        ... Use inline logic instead of helper methods ...
        int length = input != null ? input.length() : 0;
        
        ... Or use a lambda for functional operations ...
        java.util.function.Function<String, Integer> getLength = s -> s != null ? s.length() : 0;
    }}

NEVER generate "local helper methods" inside another method. Java will NOT compile.

ONLY INCLUDE:
✅ JavaDoc comment for the method (/** ... */)
✅ Method-level annotations (@Transactional, etc.) if needed
✅ The method signature (public void methodName(...))
✅ The method body with implementation
✅ Method closing brace

EXAMPLE OF CORRECT OUTPUT:
/**
 * Validates the account number.
 *
 * @param ctx The program context
 * @throws ValidationException if validation fails
 */
public void validateAccountNumber({program_context_type} ctx) throws ValidationException {{
    Integer accountNumber = ctx.getInputAccountNumber();
    
    if (accountNumber == null) {{
        ctx.setValidationFlag("N");
        ctx.setErrorMessage("INVALID ACCOUNT NUMBER");
        log.error("Account number is null");
        throw new ValidationException("Account number cannot be null");
    }} else {{
        ctx.setValidationFlag("Y");
        log.info("Account number validated: {{}}", accountNumber);
    }}
}}

IMPORTANT: Start your response directly with the JavaDoc comment (/**).
Do NOT include any explanatory text like "Here is the code..." or "This method...".
Just output the method code exactly as shown above.
Use {program_context_type} as the parameter type, NOT generic ProgramContext.
"""

    def _build_prior_compilation_errors_section(self, context: dict) -> str:
        """§1.2 — Inject prior compilation errors from retry_error_context.json.

        When the retry orchestrator writes ``retry_error_context.json`` to the
        output directory, this method reads it and builds a "MUST AVOID" block
        so the LLM sees exactly what went wrong in the previous attempt.

        Locates the file via the ``CONVERSION_OUTPUT_DIR`` environment variable
        (set by the runner during conversion).
        """
        import json as _json
        import os as _os
        from pathlib import Path as _Path

        output_dir = context.get("output_dir") or _os.environ.get("CONVERSION_OUTPUT_DIR", "")
        if not output_dir:
            return ""

        ctx_path = _Path(output_dir) / "retry_error_context.json"
        if not ctx_path.is_file():
            return ""

        try:
            payload = _json.loads(ctx_path.read_text(encoding="utf-8"))
        except Exception:
            return ""

        errors = payload.get("prior_compilation_errors", [])
        if not errors:
            return ""

        lines = [
            "╔═══════════════════════════════════════════════════════════════╗",
            "║  ⚠️  PRIOR COMPILATION ERRORS — MUST AVOID THESE MISTAKES   ║",
            "╚═══════════════════════════════════════════════════════════════╝",
            "",
            "The previous conversion attempt produced these compilation errors.",
            "You MUST avoid generating code that triggers the same errors.",
            "",
        ]
        for i, err in enumerate(errors[:15], 1):
            loc = err.get("file", "")
            if err.get("line"):
                loc += ":" + str(err["line"])
            msg = err.get("message", "")
            lines.append(f"  {i}. {loc}  →  {msg}")

        lines.append("")
        lines.append("Fix each issue in your generated code. Do NOT repeat these errors.")
        return "\n".join(lines)

    # ── v1.3: INTO-clause host-var extraction regex ──
    _INTO_HOST_VAR_RE = re.compile(
        r'\bINTO\s+'
        r'(:[A-Za-z][\w-]*'
        r'(?:\s*,\s*:[A-Za-z][\w-]*)*)',
        re.IGNORECASE,
    )

    # ── v1.3: table extraction regexes (mirrors SQLAnalyzer patterns) ──
    _FROM_TABLE_RE = re.compile(
        r'\bFROM\s+([A-Za-z][\w]*)', re.IGNORECASE,
    )
    _UPDATE_TABLE_RE = re.compile(
        r'\bUPDATE\s+([A-Za-z][\w]*)', re.IGNORECASE,
    )
    _INSERT_TABLE_RE = re.compile(
        r'\bINSERT\s+INTO\s+([A-Za-z][\w]*)', re.IGNORECASE,
    )

    def _build_jpa_mapping_section(
        self,
        ir_statements: list,
        repositories: list,
        sql_derived_methods: list,
        entity_catalog: list,
        host_var_registry: dict,
    ) -> str:
        """Build the ``## SQL → JPA MAPPING`` prompt section (R4.1–R4.12).

        Iterates SQL statements in source order and renders an authoritative
        JPA mapping block that the LLM must follow exactly.

        Args:
            ir_statements: IR statement list (may contain nested SQL stmts).
            repositories: List of repository dicts (for variable-name lookup).
            sql_derived_methods: List of method dicts produced by
                ``SQLAnalyzer.extract_repository_methods``.
            entity_catalog: List of entity definition dicts.
            host_var_registry: Dict mapping host-var name → ``{'java_type': …}``.

        Returns:
            Complete JPA mapping section string, or empty string when no SQL
            statements are present (R4.8).
        """
        # Collect SQL statements in source order
        sql_stmts = self._collect_sql_statements(ir_statements)
        if not sql_stmts:
            return ""

        # Build statement blocks first, then prepend header only if non-empty
        stmt_lines: list[str] = []

        for idx, stmt in enumerate(sql_stmts, 1):
            data = stmt.get('data', {})
            sql_type = (data.get('sql_type', '') or '').upper()
            if sql_type not in ('SELECT', 'UPDATE', 'INSERT', 'DELETE'):
                continue

            parsed_sql = data.get('parsed_sql', {})
            original_sql = data.get('original_sql', '') or ''

            # Resolve table → entity
            table_name = self._extract_table_from_sql(original_sql, sql_type, parsed_sql)
            if not table_name:
                continue

            entity_def = self._resolve_entity(table_name, entity_catalog)
            if entity_def is None:
                continue

            entity_name = (
                entity_def.get('class_name')
                or entity_def.get('name')
                or self._to_pascal_case(table_name.replace('_', '-'))
            )

            # Find matching method from sql_derived_methods
            method = self._find_method_for_stmt(
                sql_type, entity_name, original_sql, sql_derived_methods,
            )

            # Derive repository variable name
            repo_var = self._entity_to_repo_var(entity_name, repositories)

            # ── Render statement block ──
            stmt_lines.append(f"--- SQL Statement #{idx} ---")
            stmt_lines.append(f"-- Original: {original_sql}")
            stmt_lines.append(f"Entity: {entity_name}")
            stmt_lines.append(f"Repository: {repo_var}")

            if method:
                return_type = method.get('return_type', f'Optional<{entity_name}>')
                method_name = method.get('method_name', 'findAll')
                params = method.get('parameters', [])
                param_str = ', '.join(
                    f"{p.get('type', 'Object')} {p.get('name', 'param')}"
                    for p in params
                )
                stmt_lines.append(f"Method: {return_type} {method_name}({param_str})")

                # PK basis line (R4.11)
                stmt_lines.append(
                    self._render_pk_basis(entity_def, parsed_sql, original_sql, return_type)
                )

                # Performance note for UPDATE (R4.12)
                if sql_type == 'UPDATE':
                    perf_note = self._render_performance_note(
                        method.get('update_classification', 'targeted')
                    )
                    if perf_note:
                        stmt_lines.append(perf_note)

                # Locking line (R4.10)
                if method.get('is_locked'):
                    stmt_lines.append(
                        "**Locking**: @Lock(LockModeType.PESSIMISTIC_WRITE) "
                        "is applied to this repository method."
                    )

                # Call pattern
                stmt_lines.append("Call Pattern:")
                stmt_lines.extend(
                    self._render_call_pattern(
                        sql_type, entity_name, repo_var, method,
                        parsed_sql, original_sql,
                        entity_def, host_var_registry,
                    )
                )
            else:
                # No derived method — render minimal info
                stmt_lines.append(f"Method: (no derived method available)")

            stmt_lines.append("")  # blank separator between statements

        if not stmt_lines:
            return ""

        lines = [
            "## SQL → JPA MAPPING (Authoritative — use these exact calls)",
            "",
            "CRITICAL TYPE NOTE: Entity field types may differ from ProgramContext",
            "field types. When assigning entity getter values to context setters:",
            "- If entity field is String but context field is Integer: use Integer.valueOf(entity.getField())",
            "- If entity field is String but context field is BigDecimal: use new BigDecimal(entity.getField())",
            "- If entity field is Integer but context field is String: use String.valueOf(entity.getField())",
            "Always check the ProgramContext field type before assigning.",
            "",
        ]
        lines.extend(stmt_lines)
        return '\n'.join(lines)

    # ── _build_jpa_mapping_section helpers ──

    @staticmethod
    def _collect_sql_statements(ir_statements: list) -> list:
        """Collect SQL statements from IR in source order."""
        sql_stmts = []
        for stmt in ir_statements:
            if isinstance(stmt, dict) and stmt.get('stype') == 'SQL':
                sql_stmts.append(stmt)
        return sql_stmts

    def _extract_table_from_sql(
        self, original_sql: str, sql_type: str, parsed_sql: dict,
    ) -> str | None:
        """Extract the primary table name from a SQL statement."""
        # Try parsed_sql tables first
        tables = parsed_sql.get('tables', [])
        if tables:
            return tables[0] if isinstance(tables, list) else None

        # Regex fallback based on SQL type
        if sql_type == 'SELECT' or sql_type == 'DELETE':
            m = self._FROM_TABLE_RE.search(original_sql)
            if m:
                return m.group(1)
        elif sql_type == 'UPDATE':
            m = self._UPDATE_TABLE_RE.search(original_sql)
            if m:
                return m.group(1)
        elif sql_type == 'INSERT':
            m = self._INSERT_TABLE_RE.search(original_sql)
            if m:
                return m.group(1)
        return None

    @staticmethod
    def _resolve_entity(
        table_name: str, entity_catalog: list,
    ) -> dict | None:
        """Resolve a table name to an entity definition (case-insensitive)."""
        if not table_name or not entity_catalog:
            return None
        target = table_name.strip().upper()
        for field_name in ('table_name', 'mapped_from', 'cobol_record_name'):
            for entity_def in entity_catalog:
                candidate = (entity_def.get(field_name) or '').strip().upper()
                if candidate and candidate == target:
                    return entity_def
        return None

    @staticmethod
    def _find_method_for_stmt(
        sql_type: str, entity_name: str, original_sql: str,
        sql_derived_methods: list,
    ) -> dict | None:
        """Find the matching derived method for a SQL statement.

        Matches by entity_name and sql_type.  When multiple methods match
        the same entity+type, prefer the one whose original_sql matches.
        """
        if not sql_derived_methods:
            return None

        # Exact match on entity + sql_type + original_sql
        for m in sql_derived_methods:
            if (m.get('entity_name') == entity_name
                    and m.get('sql_type', '').upper() == sql_type
                    and m.get('original_sql', '') == original_sql):
                return m

        # Fallback: match on entity + sql_type only
        for m in sql_derived_methods:
            if (m.get('entity_name') == entity_name
                    and m.get('sql_type', '').upper() == sql_type):
                return m

        # Last resort: match on entity only
        for m in sql_derived_methods:
            if m.get('entity_name') == entity_name:
                return m

        return None

    def _entity_to_repo_var(
        self, entity_name: str, repositories: list,
    ) -> str:
        """Derive the repository variable name for an entity.

        Checks the repositories list first; falls back to camelCase convention.
        """
        for repo in (repositories or []):
            repo_entity = repo.get('entity_name', '')
            if repo_entity == entity_name:
                var = repo.get('variable_name') or repo.get('repository_field')
                if var:
                    return var
        # Convention: EntityName → entityNameRepository
        return entity_name[0].lower() + entity_name[1:] + 'Repository'

    def _render_call_pattern(
        self,
        sql_type: str,
        entity_name: str,
        repo_var: str,
        method: dict,
        parsed_sql: dict,
        original_sql: str,
        entity_def: dict,
        host_var_registry: dict,
    ) -> list:
        """Render the Call Pattern lines for a SQL statement with type coercion."""
        return_type = method.get('return_type', '')
        method_name = method.get('method_name', '')
        params = method.get('parameters', [])

        # Extract WHERE-clause host variables for param→host-var matching
        input_host_vars = self._extract_where_host_vars(original_sql)

        # Build parameter call expressions with type coercion
        coercion_notes = []
        param_exprs = []
        for p in params:
            p_name = p.get('name', 'param')
            p_type = p.get('type', 'Object')

            # Match param to its source host variable
            matched_hv = self._match_param_to_host_var(p, input_host_vars)
            if matched_hv:
                pascal_hv = self._host_var_to_pascal_name(matched_hv)
                getter = f"ctx.get{pascal_hv}()"
                host_type = self._lookup_host_var_type(matched_hv, host_var_registry)
            else:
                getter = f"ctx.get{self._pascal(p_name)}()"
                host_type = self._lookup_host_var_type(p_name, host_var_registry)

            coerced = self._coerce_param(getter, host_type, p_type)
            logger.info(
                "[Coercion] method=%s param=%s host_var=%s host_type=%s "
                "param_type=%s coerced=%s: %s → %s",
                method_name, p_name, matched_hv, host_type, p_type,
                'YES' if coerced != getter else 'no', getter, coerced,
            )
            if coerced != getter:
                coercion_notes.append(
                    f"{getter} returns {host_type}; parameter expects "
                    f"{p_type} → {coerced}"
                )
            param_exprs.append(coerced)

        param_call = ', '.join(param_exprs)
        call_expr = f"{repo_var}.{method_name}({param_call})"

        lines = []

        # Type coercion annotation line
        if coercion_notes:
            for note in coercion_notes:
                lines.append(f"**Type coercion**: {note}")

        entity_fields = entity_def.get('fields', [])

        if sql_type == 'SELECT':
            lines.extend(self._render_select_pattern(
                return_type, entity_name, call_expr,
                parsed_sql, original_sql,
                entity_fields, host_var_registry,
            ))
        elif sql_type == 'UPDATE':
            lines.extend(self._render_update_pattern(
                return_type, entity_name, repo_var, call_expr,
                parsed_sql, original_sql,
                entity_def, host_var_registry,
            ))
        elif sql_type == 'INSERT':
            lines.extend(self._render_insert_pattern(
                entity_name, repo_var, parsed_sql, original_sql,
                entity_def, host_var_registry,
            ))
        elif sql_type == 'DELETE':
            lines.append(f"  {call_expr};")
        return lines

    # ── Host-var matching helpers for call pattern rendering ──

    _WHERE_HOST_VAR_RE = re.compile(r'WHERE\b.*', re.IGNORECASE | re.DOTALL)
    _HOST_VAR_IN_WHERE_RE = re.compile(r':([A-Za-z][\w-]*)')

    def _extract_where_host_vars(self, original_sql: str) -> list:
        """Extract host variable names from the WHERE clause of a SQL statement."""
        if not original_sql:
            return []
        where_match = self._WHERE_HOST_VAR_RE.search(original_sql)
        if not where_match:
            return []
        where_text = where_match.group(0)
        return [m.group(1) for m in self._HOST_VAR_IN_WHERE_RE.finditer(where_text)]

    def _match_param_to_host_var(self, param: dict, input_host_vars: list) -> str | None:
        """Match a repository method parameter to its source host variable.

        Matching rules (in order):
          1. Exact camelCase match: param.name == host_var converted to camelCase
          2. Fallback: first unmatched host var

        Returns the COBOL host variable name (e.g., 'SQL-PRODUCT-ID') or None.
        """
        if not input_host_vars:
            return None
        param_name_lower = param.get('name', '').lower()
        for hv in input_host_vars:
            camel = self._host_var_to_field_name(hv)
            if camel.lower() == param_name_lower:
                return hv
        # Fallback: first input host var
        return input_host_vars[0] if input_host_vars else None

    def _host_var_to_pascal_name(self, host_var: str) -> str:
        """Convert COBOL host variable name to Java PascalCase.

        'SQL-PRODUCT-ID' → 'SqlProductId'
        """
        parts = host_var.lower().replace('_', '-').split('-')
        return ''.join(p.capitalize() for p in parts)

    def _render_select_pattern(
        self,
        return_type: str,
        entity_name: str,
        call_expr: str,
        parsed_sql: dict,
        original_sql: str,
        entity_fields: list,
        host_var_registry: dict,
    ) -> list:
        """Render SELECT call pattern with SQLCODE handling and assignments."""
        lines = []

        # Extract projected columns and host vars for assignment rendering
        projected_cols = self._extract_projected_columns(parsed_sql, original_sql)
        host_vars = self._extract_into_host_vars(original_sql)

        if 'Optional' in return_type:
            # Optional<Entity> pattern with SQLCODE handling (R4.4)
            lines.append(f"  {return_type} result = {call_expr};")
            lines.append("  if (result.isEmpty()) {")
            lines.append("      ctx.setSqlCode(100);")
            lines.append("  } else {")
            lines.append(f"      {entity_name} entity = result.get();")

            # Render assignments for projected columns (R4.3)
            if projected_cols and host_vars:
                for col, hv in zip(projected_cols, host_vars):
                    assignment = self._render_assignment(
                        col, hv, entity_name, entity_fields, host_var_registry,
                    )
                    lines.append(f"      {assignment}")

            lines.append("      ctx.setSqlCode(0);")
            lines.append("  }")
        else:
            # List<Entity> pattern
            lines.append(f"  {return_type} results = {call_expr};")

        return lines

    def _render_update_pattern(
        self,
        return_type: str,
        entity_name: str,
        repo_var: str,
        call_expr: str,
        parsed_sql: dict,
        original_sql: str,
        entity_def: dict = None,
        host_var_registry: dict = None,
    ) -> list:
        """Render UPDATE fetch-mutate-save pattern (R4.5) with setter coercion."""
        lines = []
        set_cols = self._extract_set_columns(original_sql)
        entity_fields = (entity_def or {}).get('fields') or (entity_def or {}).get('columns') or []

        def _coerce_setter_value(col_name: str, raw_val: str) -> str:
            """Apply type coercion for entity.setXxx(value) calls."""
            if not entity_fields or not host_var_registry:
                return raw_val
            # Find entity field type for this column
            col_upper = col_name.strip().upper()
            entity_field = next(
                (f for f in entity_fields
                 if (f.get('column_name') or f.get('name', '')).upper() == col_upper),
                None,
            )
            if not entity_field:
                return raw_val
            entity_type = _normalize_java_type(entity_field.get('java_type') or entity_field.get('type', 'Object'))
            # Extract host var name from the value (e.g., ":SQL-PROCESS-DATE" → "SQL-PROCESS-DATE")
            hv_match = re.search(r':([A-Za-z][\w-]*)', raw_val) if ':' in raw_val else None
            if hv_match:
                hv_name = hv_match.group(1)
                hv_type = self._lookup_host_var_type(hv_name, host_var_registry)
                getter = f"ctx.get{self._host_var_to_pascal_name(hv_name)}()"
                return self._coerce_param(getter, hv_type, entity_type)
            return raw_val

        if 'Optional' in return_type:
            lines.append(f"  {return_type} result = {call_expr};")
            lines.append("  if (result.isPresent()) {")
            lines.append(f"      {entity_name} entity = result.get();")
            for col, val in set_cols:
                field = self._to_camel_case(col)
                coerced_val = _coerce_setter_value(col, val)
                lines.append(f"      entity.set{self._pascal(field)}({coerced_val});")
            lines.append(f"      {repo_var}.save(entity);")
            lines.append("  }")
        else:
            # List-based fetch-mutate-save
            lines.append(f"  {return_type} results = {call_expr};")
            lines.append(f"  for ({entity_name} entity : results) {{")
            for col, val in set_cols:
                field = self._to_camel_case(col)
                coerced_val = _coerce_setter_value(col, val)
                lines.append(f"      entity.set{self._pascal(field)}({coerced_val});")
            lines.append(f"      {repo_var}.save(entity);")
            lines.append("  }")

        return lines

    def _render_insert_pattern(
        self,
        entity_name: str,
        repo_var: str,
        parsed_sql: dict,
        original_sql: str,
        entity_def: dict = None,
        host_var_registry: dict = None,
    ) -> list:
        """Render INSERT construct-save pattern (R4.6) with setter coercion."""
        lines = []
        lines.append(f"  {entity_name} entity = new {entity_name}();")

        entity_fields = (entity_def or {}).get('fields') or (entity_def or {}).get('columns') or []

        # Extract INSERT columns and values
        insert_cols = self._extract_insert_columns(original_sql)
        for col, val in insert_cols:
            field = self._to_camel_case(col)
            # Apply setter coercion if entity field type differs from host var type
            coerced_val = val
            if entity_fields and host_var_registry:
                col_upper = col.strip().upper()
                entity_field = next(
                    (f for f in entity_fields
                     if (f.get('column_name') or f.get('name', '')).upper() == col_upper),
                    None,
                )
                if entity_field and ':' in val:
                    entity_type = _normalize_java_type(entity_field.get('java_type') or entity_field.get('type', 'Object'))
                    hv_match = re.search(r':([A-Za-z][\w-]*)', val)
                    if hv_match:
                        hv_name = hv_match.group(1)
                        hv_type = self._lookup_host_var_type(hv_name, host_var_registry)
                        getter = f"ctx.get{self._host_var_to_pascal_name(hv_name)}()"
                        coerced_val = self._coerce_param(getter, hv_type, entity_type)
            lines.append(f"  entity.set{self._pascal(field)}({coerced_val});")

        lines.append(f"  {repo_var}.save(entity);")
        return lines

    def _extract_projected_columns(
        self, parsed_sql: dict, original_sql: str,
    ) -> list:
        """Extract projected column names from a SELECT statement."""
        cols = parsed_sql.get('columns', [])
        if cols:
            return cols

        # Regex fallback: extract between SELECT and FROM
        m = re.search(
            r'\bSELECT\s+(.*?)\s+FROM\b', original_sql, re.IGNORECASE | re.DOTALL,
        )
        if not m:
            return []

        projection = m.group(1)
        # Strip INTO clause if present
        into_m = self._INTO_HOST_VAR_RE.search(projection)
        if into_m:
            projection = (
                projection[:into_m.start()] + projection[into_m.end():]
            ).strip()

        # Split by comma, strip whitespace and aliases
        result = []
        for part in projection.split(','):
            part = part.strip()
            if not part:
                continue
            # Take last token as column name (handles "TABLE.COL" and "COL AS alias")
            tokens = part.split()
            col = tokens[0] if tokens else part
            # Strip table prefix
            if '.' in col:
                col = col.split('.')[-1]
            result.append(col)
        return result

    def _extract_into_host_vars(self, original_sql: str) -> list:
        """Extract host variable names from a SELECT … INTO clause."""
        m = self._INTO_HOST_VAR_RE.search(original_sql)
        if not m:
            return []
        host_var_text = m.group(1)
        return [
            v.strip().lstrip(':')
            for v in host_var_text.split(',')
            if v.strip()
        ]

    @staticmethod
    def _extract_set_columns(original_sql: str) -> list:
        """Extract SET column=value pairs from an UPDATE statement.

        Returns list of (column_name, value_expression) tuples.
        """
        m = re.search(
            r'\bSET\s+(.*?)(?:\bWHERE\b|$)', original_sql,
            re.IGNORECASE | re.DOTALL,
        )
        if not m:
            return []
        set_clause = m.group(1).strip()
        pairs = []
        for part in set_clause.split(','):
            part = part.strip()
            if '=' not in part:
                continue
            col, val = part.split('=', 1)
            col = col.strip()
            val = val.strip()
            # Convert :HOST-VAR to ctx.get call
            if val.startswith(':'):
                hv_name = val.lstrip(':')
                camel = hv_name.lower().replace('-', '_').split('_')
                camel = camel[0] + ''.join(p.capitalize() for p in camel[1:])
                val = f"ctx.get{camel[0].upper() + camel[1:]}()"
            pairs.append((col, val))
        return pairs

    @staticmethod
    def _extract_insert_columns(original_sql: str) -> list:
        """Extract column-value pairs from an INSERT statement.

        Returns list of (column_name, value_expression) tuples.
        """
        # Extract columns: INSERT INTO TABLE (COL1, COL2, ...)
        col_m = re.search(
            r'\bINSERT\s+INTO\s+\w+\s*\(\s*(.*?)\s*\)',
            original_sql, re.IGNORECASE | re.DOTALL,
        )
        # Extract values: VALUES (VAL1, VAL2, ...)
        val_m = re.search(
            r'\bVALUES\s*\(\s*(.*?)\s*\)',
            original_sql, re.IGNORECASE | re.DOTALL,
        )
        if not col_m or not val_m:
            return []

        cols = [c.strip() for c in col_m.group(1).split(',')]
        vals = [v.strip() for v in val_m.group(1).split(',')]

        pairs = []
        for col, val in zip(cols, vals):
            if val.startswith(':'):
                hv_name = val.lstrip(':')
                camel = hv_name.lower().replace('-', '_').split('_')
                camel = camel[0] + ''.join(p.capitalize() for p in camel[1:])
                val = f"ctx.get{camel[0].upper() + camel[1:]}()"
            pairs.append((col, val))
        return pairs

    # ── v1.3 helpers: null-guard rendering + naming utilities ──

    @staticmethod
    def _column_to_field_name(projected_col: str, entity_field_catalog: list) -> str:
        """Map a DB column name to the Java field name using the entity field catalog.

        Looks up ``column_name`` (case-insensitive) in the catalog.  Falls back
        to a simple snake_case → camelCase conversion when no match is found.

        Args:
            projected_col: DB column name, e.g. ``'AVAILABLE_QTY'``.
            entity_field_catalog: List of field dicts, each with at least
                ``'name'`` (Java camelCase) and optionally ``'column_name'``.

        Returns:
            Java camelCase field name, e.g. ``'availableQty'``.
        """
        col_upper = projected_col.upper()
        for field in entity_field_catalog:
            if field.get('column_name', '').upper() == col_upper:
                return field['name']
        # Fallback: snake_case → camelCase
        parts = projected_col.lower().split('_')
        return parts[0] + ''.join(p.capitalize() for p in parts[1:])

    @staticmethod
    def _host_var_to_field_name(host_var: str) -> str:
        """Convert a COBOL host-variable name to a Java field name.

        Example: ``'SQL-AVAILABLE-QTY'`` → ``'sqlAvailableQty'``

        Handles both hyphen-separated COBOL names and already-camelCase names.
        """
        parts = host_var.lower().replace('-', '_').split('_')
        return parts[0] + ''.join(p.capitalize() for p in parts[1:])

    @staticmethod
    def _pascal(name: str) -> str:
        """Convert a camelCase name to PascalCase (capitalize first letter).

        Example: ``'availableQty'`` → ``'AvailableQty'``
        """
        if not name:
            return name
        return name[0].upper() + name[1:]

    def _coerce_param(self, getter_expr: str, host_var_type: str, param_type: str) -> str:
        """Wrap a getter expression with type coercion if the host variable type
        doesn't match the repository method parameter type.

        If types match (case-insensitive, ignoring wrapper/primitive equivalence),
        returns the expression unchanged.
        If a known coercion exists in _TYPE_COERCIONS, applies the template.
        Otherwise returns the expression with a WARNING comment so the LLM
        and the developer both see the mismatch.
        """
        if not host_var_type or not param_type:
            return getter_expr

        # Normalize: treat wrapper and primitive as equivalent
        norm_host = _WRAPPER_MAP.get(host_var_type, host_var_type)
        norm_param = _WRAPPER_MAP.get(param_type, param_type)

        # Exact match after normalization → no coercion needed
        if norm_host == norm_param:
            return getter_expr

        # Look up coercion template (try exact types first)
        key = (host_var_type, param_type)
        template = _TYPE_COERCIONS.get(key)
        if not template:
            # Try with normalized types as fallback
            for (src, dst), tmpl in _TYPE_COERCIONS.items():
                src_n = _WRAPPER_MAP.get(src, src)
                dst_n = _WRAPPER_MAP.get(dst, dst)
                if src_n == norm_host and dst_n == norm_param:
                    template = tmpl
                    break

        if template:
            return template.format(getter_expr)

        # No known coercion — emit with warning comment
        return f'{getter_expr} /* WARNING: type mismatch {host_var_type} → {param_type} */'

    def _lookup_host_var_type(self, host_var_name: str, variable_mapping: dict) -> str:
        """Look up the Java type for a COBOL host variable from the variable mapping.

        Tries multiple key formats:
          1. Exact COBOL name (e.g., 'SQL-PRODUCT-ID')
          2. Uppercase (e.g., 'SQL-PRODUCT-ID')
          3. Without common prefix (e.g., 'PRODUCT-ID')
          4. Java camelCase form (e.g., 'sqlProductId')

        Returns the type string (e.g., 'String', 'Integer') or 'Object' if not found.
        """
        if not variable_mapping:
            return 'Object'

        # Try exact match
        info = variable_mapping.get(host_var_name)
        if info and isinstance(info, dict):
            return info.get('type') or info.get('java_type') or 'Object'

        # Try uppercase
        info = variable_mapping.get(host_var_name.upper())
        if info and isinstance(info, dict):
            return info.get('type') or info.get('java_type') or 'Object'

        # Try Java camelCase form
        camel = self._host_var_to_field_name(host_var_name)
        info = variable_mapping.get(camel)
        if info and isinstance(info, dict):
            return info.get('type') or info.get('java_type') or 'Object'

        # Try common prefixes stripped
        for prefix in ('SQL-', 'WS-', 'VO-', 'UPD-'):
            if host_var_name.upper().startswith(prefix):
                stripped = host_var_name[len(prefix):]
                info = variable_mapping.get(stripped) or variable_mapping.get(stripped.upper())
                if info and isinstance(info, dict):
                    return info.get('type') or info.get('java_type') or 'Object'

        return 'Object'

    def _render_assignment(
        self, projected_col: str, host_var: str,
        entity_name: str, entity_field_catalog: list,
        host_var_registry: dict,
    ) -> str:
        """Render one column-to-host-variable assignment line for the JPA mapping block.

        Decision tree (R4.3, extended with type coercion):
          1. Look up entity field by column → get Java type and nullable flag
          2. Look up host-var setter type from host_var_registry
          3. IF entity field type != setter type → apply type coercion
          4. IF host_var type is primitive AND entity field is nullable → null-guard
          5. ELSE → direct assignment

        Args:
            projected_col: DB column name (e.g. ``'AVAILABLE_QTY'``).
            host_var: COBOL host-var name (e.g. ``'SQL-AVAILABLE-QTY'``).
            entity_name: Entity class name (e.g. ``'Inventory'``).
            entity_field_catalog: List of field dicts with ``'name'``,
                ``'type'``, ``'nullable'``, and ``'column_name'``.
            host_var_registry: Dict mapping host-var name → ``{'java_type': ...}``.

        Returns:
            Single-line assignment string with type coercion when needed.
        """
        # Resolve entity field
        entity_field_name = self._column_to_field_name(projected_col, entity_field_catalog)
        entity_field = next(
            (f for f in entity_field_catalog if f['name'] == entity_field_name),
            None,
        )
        is_nullable = entity_field.get('nullable', True) if entity_field else True
        entity_field_type = _normalize_java_type(
            entity_field.get('java_type')
            or entity_field.get('type', 'Object')
        ) if entity_field else 'Object'

        # Resolve host-var setter type
        host_var_name = self._host_var_to_field_name(host_var)
        host_var_info = (
            host_var_registry.get(host_var, {})
            or host_var_registry.get(host_var_name, {})
        )
        setter_type = host_var_info.get('java_type') or host_var_info.get('type', 'Object')

        entity_getter = f"entity.get{self._pascal(entity_field_name)}()"
        host_setter = f"ctx.set{self._pascal(host_var_name)}"

        # Apply type coercion if entity field type differs from context setter type
        # Skip coercion when setter_type is 'Object' (unknown — registry miss)
        if setter_type and setter_type != 'Object':
            coerced_getter = self._coerce_param(entity_getter, entity_field_type, setter_type)
        else:
            coerced_getter = entity_getter

        if setter_type in _PRIMITIVE_TYPES and is_nullable:
            default = _PRIMITIVE_DEFAULTS[setter_type]
            # Use the raw getter for the null check, coerced getter for the value
            if coerced_getter != entity_getter:
                return (
                    f"{host_setter}({entity_getter} != null "
                    f"? {coerced_getter} : {default});"
                )
            return (
                f"{host_setter}({entity_getter} != null "
                f"? {entity_getter} : {default});"
            )

        return f"{host_setter}({coerced_getter});"

    # ── INTO-clause detection regex (mirrors SQLAnalyzer._INTO_DETECT_RE) ──
    _INTO_DETECT_RE = re.compile(r'\bINTO\s+:[A-Za-z][\w-]*', re.IGNORECASE)

    def _render_pk_basis(
        self, entity_def: dict, parsed_sql: dict, original_sql: str,
        return_type: str,
    ) -> str:
        """Render the ``**PK basis**:`` line documenting the return-type choice.

        Four cases (R4.11):
          - INTO clause → COBOL single-row convention, Optional.
          - Single-field PK → Optional.
          - Composite PK + superset WHERE → Optional.
          - Non-PK WHERE → List.

        Args:
            entity_def: Entity definition dict with ``'primary_key_fields'``.
            parsed_sql: Parsed SQL dict (may contain ``'has_into'``).
            original_sql: Original SQL text for regex INTO fallback.
            return_type: Derived return type string (e.g. ``'Optional<Entity>'``
                or ``'List<Entity>'``).

        Returns:
            Formatted ``**PK basis**:`` line string.
        """
        pk_fields = entity_def.get('primary_key_fields') or []

        # Case 1: INTO clause detected
        has_into = parsed_sql.get('has_into', False)
        if not has_into and original_sql:
            has_into = bool(self._INTO_DETECT_RE.search(original_sql))
        if has_into:
            return (
                "**PK basis**: SELECT ... INTO :host-var "
                "(COBOL single-row convention). Return type is Optional."
            )

        # Case 4: Non-PK WHERE → List
        if 'List' in return_type:
            return (
                "**PK basis**: WHERE clause does not match primary key. "
                "Return type is List."
            )

        # Case 2: Single-field PK → Optional
        if len(pk_fields) == 1:
            return (
                f"**PK basis**: Single-field primary key ({pk_fields[0]}). "
                f"Return type is Optional."
            )

        # Case 3: Composite PK + superset WHERE → Optional
        field_list = ', '.join(pk_fields)
        return (
            f"**PK basis**: Composite primary key ({field_list}). "
            f"WHERE clause is a superset; return type is Optional."
        )

    def _render_performance_note(self, update_classification: str) -> str:
        """Emit ``**Performance note**:`` line only for bulk updates.

        Returns empty string for targeted updates (no note needed).

        Args:
            update_classification: ``'bulk'`` or ``'targeted'`` as returned
                by ``SQLAnalyzer._classify_update``.

        Returns:
            Performance note string for bulk updates, empty string otherwise.
        """
        if update_classification == 'bulk':
            return (
                "**Performance note**: This UPDATE operates on a set of rows "
                "(WHERE does not reference primary key). v1.3 uses fetch-mutate-save "
                "which is O(N) in rows affected. Flagged for v1.4 bulk-update "
                "optimization."
            )
        return ""
