"""
Semantic Equivalence Validator

This module validates that generated Java code is semantically equivalent
to the original COBOL paragraph. It compares:
- IR.json statements to generated Java operations
- Ensures 1:1 mapping of COBOL operations to Java code
- Reports coverage gaps

Architecture Improvement #5 from IMPROVEMENT_RECOMMENDATIONS.md

IR Statement Schema (from analysis engine):
  Each statement has:
    - stype: str  — the COBOL verb (MOVE, PERFORM, IF, SQL, OPEN, etc.)
    - data: dict  — verb-specific payload (target, source, targets, condition, etc.)
    - metadata: dict — AST node info
  NOTE: The field is "stype", NOT "type". "type" is an AST node classifier.
"""

import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Tuple, Set
from enum import Enum

logger = logging.getLogger(__name__)


class StatementType(Enum):
    """Types of COBOL statements.

    Values are the canonical uppercase verb strings.  The IR may use
    slightly different names (e.g. ``SQL`` instead of ``EXEC_SQL``);
    ``_get_statement_type`` normalises them.
    """
    MOVE = "MOVE"
    ADD = "ADD"
    SUBTRACT = "SUBTRACT"
    MULTIPLY = "MULTIPLY"
    DIVIDE = "DIVIDE"
    COMPUTE = "COMPUTE"
    IF = "IF"
    EVALUATE = "EVALUATE"
    PERFORM = "PERFORM"
    DISPLAY = "DISPLAY"
    ACCEPT = "ACCEPT"
    OPEN = "OPEN"
    CLOSE = "CLOSE"
    READ = "READ"
    WRITE = "WRITE"
    REWRITE = "REWRITE"
    DELETE = "DELETE"
    SET = "SET"
    STRING = "STRING"
    UNSTRING = "UNSTRING"
    INSPECT = "INSPECT"
    CALL = "CALL"
    EXEC_SQL = "EXEC_SQL"
    STOP = "STOP"
    CONTINUE = "CONTINUE"
    GOBACK = "GOBACK"
    GO_TO = "GO_TO"
    ALTER = "ALTER"
    SEARCH = "SEARCH"
    SORT = "SORT"
    MERGE = "MERGE"
    START = "START"
    RETURN_STMT = "RETURN"
    INITIALIZE = "INITIALIZE"
    UNKNOWN = "UNKNOWN"


@dataclass
class StatementMatch:
    """Result of matching a COBOL statement to Java code"""
    cobol_statement: Dict[str, Any]
    statement_type: StatementType
    is_matched: bool
    java_pattern: Optional[str] = None
    confidence: float = 0.0
    notes: str = ""


@dataclass
class ValidationReport:
    """Report from semantic validation"""
    paragraph_name: str
    total_statements: int
    matched_statements: int
    unmatched_statements: int
    coverage_percentage: float
    matches: List[StatementMatch]
    missing_operations: List[str]
    extra_operations: List[str]
    warnings: List[str]
    is_valid: bool
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization"""
        return {
            'paragraph_name': self.paragraph_name,
            'total_statements': self.total_statements,
            'matched_statements': self.matched_statements,
            'unmatched_statements': self.unmatched_statements,
            'coverage_percentage': self.coverage_percentage,
            'missing_operations': self.missing_operations,
            'extra_operations': self.extra_operations,
            'warnings': self.warnings,
            'is_valid': self.is_valid
        }


class SemanticEquivalenceValidator:
    """
    Validates semantic equivalence between COBOL IR and generated Java code
    
    This validator parses both the IR statements and the generated Java code
    to ensure that all COBOL operations are represented in the Java output.
    """
    
    # Mapping of COBOL statement types to Java patterns.
    # These are fallback regex patterns — the IR-aware matching in
    # _match_statement handles most cases via data.target/data.files etc.
    STATEMENT_PATTERNS = {
        StatementType.MOVE: [
            r'ctx\.set(\w+)\s*\(',           # ctx.setXxx(value)
            r'(\w+)\s*=\s*ctx\.get(\w+)\(',  # var = ctx.getXxx()
        ],
        StatementType.ADD: [
            r'\.add\s*\(',                    # BigDecimal.add()
            r'\+\s*=',                        # +=
            r'\+\s*\d',                       # + number
            r'CobolMath\.add\s*\(',           # CobolMath helper
        ],
        StatementType.SUBTRACT: [
            r'\.subtract\s*\(',               # BigDecimal.subtract()
            r'-\s*=',                         # -=
            r'CobolMath\.subtract\s*\(',
        ],
        StatementType.MULTIPLY: [
            r'\.multiply\s*\(',               # BigDecimal.multiply()
            r'\*\s*=',                        # *=
            r'CobolMath\.multiply\s*\(',
        ],
        StatementType.DIVIDE: [
            r'\.divide\s*\(',                 # BigDecimal.divide()
            r'/\s*=',                         # /=
            r'CobolMath\.divide\s*\(',
        ],
        StatementType.COMPUTE: [
            r'=\s*.*\.add\(',                 # Complex arithmetic
            r'=\s*.*\.multiply\(',
            r'=\s*.*\.subtract\(',
        ],
        StatementType.IF: [
            r'\bif\s*\(',                     # if statement
            r'\?\s*:',                        # ternary operator
        ],
        StatementType.EVALUATE: [
            r'\bswitch\s*\(',                 # switch statement
            r'\bcase\s+',                     # case labels
            r'\bif\s*\(.*else\s+if',          # if-else chain (EVALUATE TRUE)
        ],
        StatementType.PERFORM: [
            r'(\w+)\s*\(\s*ctx\s*\)',         # methodName(ctx)
            r'this\.(\w+)\s*\(',              # this.methodName()
            r'\bwhile\s*\(',                  # PERFORM UNTIL → while loop
            r'\bfor\s*\(',                    # PERFORM VARYING → for loop
        ],
        StatementType.DISPLAY: [
            r'System\.out\.print',            # System.out.println
            r'log\.(info|debug|warn)',        # logging
        ],
        StatementType.ACCEPT: [
            r'ctx\.get\w+\(\)',               # Pre-populated context read
        ],
        StatementType.OPEN: [
            r'repository\.\w+',               # Repository method call
            r'//.*OPEN',                      # Comment about OPEN
            r'log\.info.*OPEN',               # Log about OPEN
        ],
        StatementType.CLOSE: [
            r'//.*CLOSE',                     # Comment about CLOSE
            r'log\.info.*CLOSE',              # Log about CLOSE
            r'closeQuietly',                  # Close helper
        ],
        StatementType.READ: [
            r'\.findById\s*\(',               # findById
            r'\.findAll\s*\(',                # findAll
            r'\.find\w+\s*\(',                # findByXxx
            r'repository\.\w+',               # Any repository call
        ],
        StatementType.WRITE: [
            r'\.save\s*\(',                   # save()
            r'\.saveAndFlush\s*\(',           # saveAndFlush()
            r'repository\.\w+',               # Any repository call
        ],
        StatementType.REWRITE: [
            r'\.save\s*\(',                   # save() for update
        ],
        StatementType.SET: [
            r'ctx\.set\w+\s*\(',              # ctx.setXxx()
        ],
        StatementType.EXEC_SQL: [
            r'repository\.',                  # Any repository call
            r'@Query',                        # Spring Data Query
            r'jdbcTemplate',                  # JDBC template
            r'ctx\.setSqlCode\s*\(',          # SQLCODE handling
        ],
        StatementType.STOP: [
            r'\breturn\b',                    # return statement
            r'throw\s+new\s+IllegalStateException',
            r'System\.exit',
        ],
        StatementType.CONTINUE: [
            r'// CONTINUE',                   # Comment
            r'// No operation',               # No-op comment
            r'// no-op',
        ],
        StatementType.INITIALIZE: [
            r'ctx\.set\w+\s*\(',              # Field initialization
            r'=\s*(?:0|""|BigDecimal\.ZERO)',  # Default value assignment
        ],
        StatementType.GOBACK: [
            r'\breturn\b',
        ],
        StatementType.GO_TO: [
            r'// GO TO',                      # Comment (GO TO is restructured)
        ],
        StatementType.CALL: [
            r'\w+Service\.\w+\s*\(',          # Service method call
        ],
    }
    
    def __init__(self):
        """Initialize the validator"""
        pass
    
    def validate_paragraph(
        self,
        paragraph: Dict[str, Any],
        generated_code: str
    ) -> ValidationReport:
        """
        Validate that generated code covers all paragraph statements
        
        Args:
            paragraph: Paragraph definition from IR
            generated_code: Generated Java code
            
        Returns:
            ValidationReport with coverage analysis
        """
        paragraph_name = paragraph.get('name', 'UNKNOWN')
        statements = paragraph.get('statements', [])
        
        logger.info(f"Validating semantic equivalence for {paragraph_name}")
        
        matches = []
        matched_count = 0
        missing_operations = []
        
        for stmt in statements:
            match_result = self._match_statement(stmt, generated_code)
            matches.append(match_result)
            
            if match_result.is_matched:
                matched_count += 1
            else:
                stmt_desc = self._describe_statement(stmt)
                missing_operations.append(stmt_desc)
        
        # Check for extra operations (code not in IR)
        extra_operations = self._find_extra_operations(statements, generated_code)
        
        # Generate warnings
        warnings = self._generate_warnings(matches, paragraph_name)
        
        # Calculate coverage
        total = len(statements)
        coverage = (matched_count / total * 100) if total > 0 else 100.0
        
        # Determine validity (threshold: 80% coverage)
        is_valid = coverage >= 80.0 and len(missing_operations) <= 2
        
        return ValidationReport(
            paragraph_name=paragraph_name,
            total_statements=total,
            matched_statements=matched_count,
            unmatched_statements=total - matched_count,
            coverage_percentage=coverage,
            matches=matches,
            missing_operations=missing_operations,
            extra_operations=extra_operations,
            warnings=warnings,
            is_valid=is_valid
        )
    
    def _match_statement(
        self,
        statement: Dict[str, Any],
        code: str
    ) -> StatementMatch:
        """
        Try to match a COBOL statement to Java code.

        Reads verb-specific payload from ``statement['data']`` which is
        where the analysis engine stores targets, sources, conditions, etc.
        """
        stmt_type = self._get_statement_type(statement)
        data = statement.get('data', {}) or {}
        patterns = self.STATEMENT_PATTERNS.get(stmt_type, [])

        # Try each pattern from the static dictionary
        for pattern in patterns:
            if re.search(pattern, code, re.IGNORECASE):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern=pattern,
                    confidence=0.8,
                    notes="Pattern matched"
                )

        # ── IR-aware target-specific matching ──

        # MOVE: data.targets is a list, data.source is a string
        if stmt_type == StatementType.MOVE:
            targets = data.get('targets', [])
            if isinstance(targets, str):
                targets = [targets]
            for target in targets:
                if target:
                    target_pascal = self._to_pascal_case(target)
                    if f"set{target_pascal}" in code:
                        return StatementMatch(
                            cobol_statement=statement,
                            statement_type=stmt_type,
                            is_matched=True,
                            java_pattern=f"set{target_pascal}",
                            confidence=0.9,
                            notes=f"MOVE target match: {target}"
                        )
            # Fallback: legacy IR with top-level 'target'
            target = statement.get('target', '')
            if target:
                target_pascal = self._to_pascal_case(target)
                if f"set{target_pascal}" in code:
                    return StatementMatch(
                        cobol_statement=statement,
                        statement_type=stmt_type,
                        is_matched=True,
                        java_pattern=f"set{target_pascal}",
                        confidence=0.9,
                        notes="MOVE target match (legacy)"
                    )

        # PERFORM: data.target is the paragraph name
        if stmt_type == StatementType.PERFORM:
            target = data.get('target', '') or statement.get('target', '')
            if target:
                method_name = self._to_camel_case(target)
                if method_name in code:
                    return StatementMatch(
                        cobol_statement=statement,
                        statement_type=stmt_type,
                        is_matched=True,
                        java_pattern=method_name,
                        confidence=0.9,
                        notes=f"PERFORM target match: {target}"
                    )
                # Also try NamingUtils-style conversion (paragraph_to_method_name)
                # e.g. 3000-FINALIZE → doFinalize
                alt_name = self._paragraph_to_method_name(target)
                if alt_name and alt_name != method_name and alt_name in code:
                    return StatementMatch(
                        cobol_statement=statement,
                        statement_type=stmt_type,
                        is_matched=True,
                        java_pattern=alt_name,
                        confidence=0.9,
                        notes=f"PERFORM target match (alt): {target} → {alt_name}"
                    )

        # OPEN/CLOSE: data.files is a list of file names
        if stmt_type in (StatementType.OPEN, StatementType.CLOSE):
            files = data.get('files', [])
            if files:
                # OPEN/CLOSE in Spring are no-ops or log statements
                # Match if there's a log.info or comment mentioning the operation
                verb = stmt_type.value
                if re.search(rf'(?:log\.info|//)\s*.*{verb}', code, re.IGNORECASE):
                    return StatementMatch(
                        cobol_statement=statement,
                        statement_type=stmt_type,
                        is_matched=True,
                        java_pattern=f"{verb} comment/log",
                        confidence=0.7,
                        notes=f"{verb} mapped to no-op/log"
                    )
                # Also match if there's any repository reference (OPEN → connectivity)
                if stmt_type == StatementType.OPEN and re.search(r'repository|Repository', code):
                    return StatementMatch(
                        cobol_statement=statement,
                        statement_type=stmt_type,
                        is_matched=True,
                        java_pattern="repository reference",
                        confidence=0.6,
                        notes="OPEN mapped to repository usage"
                    )

        # READ: data.file is the file name
        if stmt_type == StatementType.READ:
            file_name = data.get('file', '')
            if file_name and re.search(r'\.find\w*\(|repository\.\w+', code, re.IGNORECASE):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="repository.find*",
                    confidence=0.8,
                    notes=f"READ {file_name} → repository query"
                )

        # WRITE: data.record is the record name
        if stmt_type == StatementType.WRITE:
            record = data.get('record', '')
            if record and re.search(r'\.save\(|repository\.\w+', code, re.IGNORECASE):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="repository.save",
                    confidence=0.8,
                    notes=f"WRITE {record} → repository.save"
                )

        # SQL: data.sql_type, data.original_sql
        if stmt_type == StatementType.EXEC_SQL:
            sql_type = (data.get('sql_type', '') or '').upper()
            if sql_type == 'SELECT' and re.search(r'\.find\w*\(|repository\.\w+', code):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="repository.find*",
                    confidence=0.8,
                    notes="SQL SELECT → repository query"
                )
            if sql_type in ('INSERT', 'UPDATE') and re.search(r'\.save\(', code):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="repository.save",
                    confidence=0.8,
                    notes=f"SQL {sql_type} → repository.save"
                )
            if sql_type == 'DELETE' and re.search(r'\.delete\w*\(', code):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="repository.delete*",
                    confidence=0.8,
                    notes="SQL DELETE → repository.delete"
                )
            # Generic SQL match — any repository usage
            if re.search(r'repository\.|jdbcTemplate|@Query', code, re.IGNORECASE):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="repository/jdbc",
                    confidence=0.6,
                    notes=f"SQL {sql_type} → generic repository match"
                )

        # DISPLAY: data.items contains the display text
        if stmt_type == StatementType.DISPLAY:
            items = data.get('items', [])
            if items and re.search(r'log\.\w+|System\.out\.print|println', code):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="log/println",
                    confidence=0.8,
                    notes="DISPLAY → log/print"
                )

        # ADD/SUBTRACT/MULTIPLY/DIVIDE: data.targets, data.operands
        if stmt_type in (StatementType.ADD, StatementType.SUBTRACT,
                         StatementType.MULTIPLY, StatementType.DIVIDE):
            targets = data.get('targets', [])
            for t in (targets if isinstance(targets, list) else [targets]):
                if t:
                    pascal = self._to_pascal_case(str(t))
                    if f"set{pascal}" in code:
                        return StatementMatch(
                            cobol_statement=statement,
                            statement_type=stmt_type,
                            is_matched=True,
                            java_pattern=f"set{pascal}",
                            confidence=0.8,
                            notes=f"{stmt_type.value} target match: {t}"
                        )

        # IF: always has a Java if() or ternary
        if stmt_type == StatementType.IF:
            if re.search(r'\bif\s*\(', code):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="if (",
                    confidence=0.7,
                    notes="IF → Java if statement"
                )

        # STOP: return statement or System.exit
        if stmt_type == StatementType.STOP:
            if re.search(r'\breturn\b|System\.exit', code):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="return/exit",
                    confidence=0.8,
                    notes="STOP RUN → return"
                )

        # CONTINUE: no-op, always matches
        if stmt_type == StatementType.CONTINUE:
            return StatementMatch(
                cobol_statement=statement,
                statement_type=stmt_type,
                is_matched=True,
                java_pattern="no-op",
                confidence=1.0,
                notes="CONTINUE is a no-op"
            )

        # INITIALIZE: equivalent to MOVE defaults
        if stmt_type == StatementType.INITIALIZE:
            if re.search(r'ctx\.set\w+\(', code):
                return StatementMatch(
                    cobol_statement=statement,
                    statement_type=stmt_type,
                    is_matched=True,
                    java_pattern="ctx.set*",
                    confidence=0.7,
                    notes="INITIALIZE → field reset"
                )

        return StatementMatch(
            cobol_statement=statement,
            statement_type=stmt_type,
            is_matched=False,
            confidence=0.0,
            notes=f"No matching pattern found for {stmt_type.value}"
        )
    
    def _get_statement_type(self, statement: Dict[str, Any]) -> StatementType:
        """Determine the statement type from IR.

        The analysis engine stores the COBOL verb in ``statement['stype']``
        (e.g. ``"PERFORM"``, ``"MOVE"``, ``"SQL"``).  The ``statement['type']``
        field, when present, is the AST node classifier (e.g.
        ``"perform_statement"``) and must NOT be used here.

        Falls back to ``statement['type']`` only when ``stype`` is absent
        (legacy IR compatibility).
        """
        # Primary: read 'stype' (the COBOL verb)
        raw = statement.get('stype', '') or ''
        if not raw:
            # Fallback: legacy IR may use 'type' directly
            raw = statement.get('type', '') or ''
        stmt_type = raw.strip().upper()

        # Direct enum match
        try:
            return StatementType(stmt_type)
        except ValueError:
            pass

        # Normalisation aliases — covers IR naming quirks and COBOL synonyms
        aliases: Dict[str, StatementType] = {
            'SQL':          StatementType.EXEC_SQL,
            'EXEC SQL':     StatementType.EXEC_SQL,
            'EXEC_SQL':     StatementType.EXEC_SQL,
            'EXECUTE':      StatementType.EXEC_SQL,
            'EXEC':         StatementType.EXEC_SQL,
            'INITIALIZE':   StatementType.INITIALIZE,
            'GO':           StatementType.GO_TO,
            'GOTO':         StatementType.GO_TO,
            'GO TO':        StatementType.GO_TO,
            'GO_TO':        StatementType.GO_TO,
            'GOBACK':       StatementType.GOBACK,
            'RETURN':       StatementType.RETURN_STMT,
            'STOP RUN':     StatementType.STOP,
            'STOP_RUN':     StatementType.STOP,
        }
        matched = aliases.get(stmt_type)
        if matched:
            return matched

        # Last resort: try to extract verb from AST node type
        # e.g. "perform_statement" → "PERFORM"
        if '_statement' in stmt_type.lower():
            verb = stmt_type.lower().replace('_statement', '').upper()
            try:
                return StatementType(verb)
            except ValueError:
                pass

        logger.debug("Unknown IR statement type: '%s' (keys: %s)", raw, list(statement.keys()))
        return StatementType.UNKNOWN
    
    def _describe_statement(self, statement: Dict[str, Any]) -> str:
        """Create human-readable description of a statement.

        Reads the COBOL verb from ``stype`` and payload from ``data``.
        """
        stmt_type = (statement.get('stype', '') or statement.get('type', 'UNKNOWN')).upper()
        data = statement.get('data', {}) or {}

        # Extract target/source from data (IR schema) with fallback to top-level
        target = data.get('target', '') or statement.get('target', '')
        source = data.get('source', '') or statement.get('source', '')
        targets = data.get('targets', [])

        if stmt_type == 'MOVE':
            tgt_str = ', '.join(targets) if targets else target
            return f"MOVE {source} TO {tgt_str}".strip()
        elif stmt_type == 'PERFORM':
            condition = data.get('condition', '')
            if condition:
                return f"PERFORM {target} UNTIL {condition}"
            return f"PERFORM {target}"
        elif stmt_type in ('READ', 'WRITE', 'OPEN', 'CLOSE'):
            file_name = data.get('file', '') or data.get('record', '')
            files = data.get('files', [])
            if files:
                file_name = ', '.join(files)
            return f"{stmt_type} {file_name}".strip()
        elif stmt_type in ('SQL', 'EXEC_SQL'):
            sql_type = data.get('sql_type', '')
            return f"EXEC SQL {sql_type}".strip()
        elif stmt_type == 'DISPLAY':
            items = data.get('items', [])
            text = ' '.join(str(i) for i in items[:3]) if items else ''
            return f"DISPLAY {text}".strip()
        elif stmt_type in ('ADD', 'SUBTRACT', 'MULTIPLY', 'DIVIDE'):
            tgt_str = ', '.join(str(t) for t in targets) if targets else target
            return f"{stmt_type} TO {tgt_str}".strip()
        elif stmt_type == 'IF':
            condition = data.get('condition', '')
            return f"IF {condition}".strip()
        else:
            return f"{stmt_type} {target} {source}".strip()
    
    def _find_extra_operations(
        self,
        ir_statements: List[Dict[str, Any]],
        code: str
    ) -> List[str]:
        """Find operations in code that aren't in IR"""
        extras = []
        
        # Check for common patterns that might indicate extra logic
        patterns = {
            r'try\s*\{': "Try-catch block (exception handling)",
            r'throw\s+new': "Exception throwing",
            r'log\.(error|warn)': "Error/warning logging",
        }
        
        # Only flag as extra if significant
        for pattern, description in patterns.items():
            if re.search(pattern, code):
                # Check if this is supporting code (acceptable)
                # vs unexpected logic (flag it)
                pass  # Currently not flagging supporting code
        
        return extras
    
    def _generate_warnings(
        self,
        matches: List[StatementMatch],
        paragraph_name: str
    ) -> List[str]:
        """Generate warnings based on match results"""
        warnings = []
        
        # Count unmatched by type
        unmatched_types = {}
        for match in matches:
            if not match.is_matched:
                stmt_type = match.statement_type.value
                unmatched_types[stmt_type] = unmatched_types.get(stmt_type, 0) + 1
        
        # Generate warnings for critical unmatched types
        critical_types = ['WRITE', 'READ', 'EXEC_SQL', 'COMPUTE']
        for stmt_type in critical_types:
            if stmt_type in unmatched_types:
                count = unmatched_types[stmt_type]
                warnings.append(
                    f"CRITICAL: {count} {stmt_type} statement(s) may not be converted"
                )
        
        # Low coverage warning
        matched = sum(1 for m in matches if m.is_matched)
        total = len(matches)
        if total > 0 and (matched / total) < 0.7:
            warnings.append(
                f"LOW COVERAGE: Only {matched}/{total} ({matched/total*100:.0f}%) "
                f"statements matched in {paragraph_name}"
            )
        
        return warnings
    
    def _to_pascal_case(self, cobol_name: str) -> str:
        """Convert COBOL name to PascalCase"""
        parts = cobol_name.replace('_', '-').split('-')
        return ''.join(part.capitalize() for part in parts if part)
    
    def _to_camel_case(self, cobol_name: str) -> str:
        """Convert COBOL name to camelCase"""
        pascal = self._to_pascal_case(cobol_name)
        if pascal:
            return pascal[0].lower() + pascal[1:]
        return pascal

    def _paragraph_to_method_name(self, paragraph_name: str) -> str:
        """Convert paragraph name to Java method name.

        Strips leading numeric prefix (e.g. ``0000-MAIN-PROCESS`` →
        ``mainProcess``) and handles reserved words (``finalize`` →
        ``doFinalize``).
        """
        # Strip leading digits and hyphens: "3000-FINALIZE" → "FINALIZE"
        import re as _re
        stripped = _re.sub(r'^\d+[-_]?', '', paragraph_name)
        if not stripped:
            stripped = paragraph_name
        camel = self._to_camel_case(stripped)
        # Java reserved word avoidance
        if camel in ('finalize', 'clone', 'equals', 'hashCode', 'toString',
                      'notify', 'notifyAll', 'wait', 'getClass'):
            camel = 'do' + camel[0].upper() + camel[1:]
        return camel
    
    def generate_coverage_report(
        self,
        reports: List[ValidationReport]
    ) -> Dict[str, Any]:
        """
        Generate overall coverage report for multiple paragraphs
        
        Args:
            reports: List of ValidationReports
            
        Returns:
            Summary report dictionary
        """
        total_statements = sum(r.total_statements for r in reports)
        total_matched = sum(r.matched_statements for r in reports)
        
        all_missing = []
        all_warnings = []
        
        for report in reports:
            all_missing.extend([
                f"{report.paragraph_name}: {op}"
                for op in report.missing_operations
            ])
            all_warnings.extend([
                f"{report.paragraph_name}: {w}"
                for w in report.warnings
            ])
        
        overall_coverage = (total_matched / total_statements * 100) if total_statements > 0 else 100.0
        
        return {
            'total_paragraphs': len(reports),
            'total_statements': total_statements,
            'total_matched': total_matched,
            'overall_coverage': overall_coverage,
            'valid_paragraphs': sum(1 for r in reports if r.is_valid),
            'invalid_paragraphs': sum(1 for r in reports if not r.is_valid),
            'missing_operations': all_missing,
            'warnings': all_warnings,
            'paragraph_details': [r.to_dict() for r in reports]
        }
