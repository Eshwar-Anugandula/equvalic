"""
ALTER Statement Handler for COBOL to Java Conversion

The COBOL ALTER statement dynamically changes program flow at runtime by modifying
GO TO targets. Since Java doesn't support dynamic code modification, we implement
this using state patterns and strategy patterns.

COBOL ALTER Examples:
    ALTER paragraph-1 TO PROCEED TO paragraph-2
    ALTER paragraph-1 TO PROCEED TO paragraph-3

Java Equivalent Strategy:
    - State Machine Pattern for flow control
    - Strategy Pattern for different execution paths
    - Flag-based conditional logic
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Set, Any
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class AlterStatementType(Enum):
    """Types of ALTER statements we can handle"""
    SIMPLE_ALTER = "simple_alter"           # ALTER para-1 TO PROCEED TO para-2
    CONDITIONAL_ALTER = "conditional_alter" # ALTER with conditions
    MULTIPLE_ALTER = "multiple_alter"       # Multiple ALTER targets


@dataclass
class AlterTarget:
    """Represents an ALTER statement target"""
    source_paragraph: str
    target_paragraph: str
    condition: Optional[str] = None
    alter_id: str = ""


@dataclass
class AlterStateMachine:
    """State machine representation of ALTER logic"""
    state_name: str
    possible_targets: List[str] = field(default_factory=list)
    default_target: str = ""
    state_variable: str = ""


@dataclass
class AlterConversionResult:
    """Result of ALTER statement conversion"""
    java_code: str
    state_variables: List[str] = field(default_factory=list)
    helper_methods: List[str] = field(default_factory=list)
    initialization_code: str = ""
    validation_errors: List[str] = field(default_factory=list)


class AlterStatementHandler:
    """
    Handles conversion of COBOL ALTER statements to Java equivalents
    using state machines and strategy patterns.
    """
    
    def __init__(self):
        self.alter_statements: List[AlterTarget] = []
        self.state_machines: Dict[str, AlterStateMachine] = {}
        self.conversion_strategy = "state_machine"  # or "flag_based" or "strategy_pattern"
        
    def analyze_alter_statements(self, cobol_code: str) -> List[AlterTarget]:
        """
        Analyze COBOL code to identify ALTER statements and their patterns.
        
        Args:
            cobol_code: COBOL source code containing ALTER statements
            
        Returns:
            List of AlterTarget objects representing found ALTER statements
        """
        logger.info("Analyzing COBOL code for ALTER statements")
        
        alter_targets = []
        lines = cobol_code.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            line = line.strip().upper()
            
            if line.startswith('ALTER '):
                alter_target = self._parse_alter_statement(line, line_num)
                if alter_target:
                    alter_targets.append(alter_target)
                    logger.debug(f"Found ALTER: {alter_target.source_paragraph} -> {alter_target.target_paragraph}")
        
        self.alter_statements = alter_targets
        return alter_targets
    
    def _parse_alter_statement(self, line: str, line_num: int) -> Optional[AlterTarget]:
        """Parse a single ALTER statement line"""
        try:
            # Pattern: ALTER paragraph-1 TO PROCEED TO paragraph-2
            if ' TO PROCEED TO ' in line:
                parts = line.replace('ALTER ', '').split(' TO PROCEED TO ')
                if len(parts) == 2:
                    source = parts[0].strip()
                    target = parts[1].strip().rstrip('.')
                    
                    return AlterTarget(
                        source_paragraph=source,
                        target_paragraph=target,
                        alter_id=f"alter_{source}_{target}_{line_num}"
                    )
            
            # Pattern: ALTER paragraph-1 TO paragraph-2 (simplified)
            elif ' TO ' in line and 'PROCEED' not in line:
                parts = line.replace('ALTER ', '').split(' TO ')
                if len(parts) == 2:
                    source = parts[0].strip()
                    target = parts[1].strip().rstrip('.')
                    
                    return AlterTarget(
                        source_paragraph=source,
                        target_paragraph=target,
                        alter_id=f"alter_{source}_{target}_{line_num}"
                    )
                    
        except Exception as e:
            logger.warning(f"Failed to parse ALTER statement at line {line_num}: {line} - {e}")
        
        return None
    
    def build_state_machines(self) -> Dict[str, AlterStateMachine]:
        """
        Build state machines from identified ALTER statements.
        
        Each source paragraph becomes a state that can transition to different targets.
        """
        logger.info("Building state machines from ALTER statements")
        
        # Group ALTER statements by source paragraph
        source_groups: Dict[str, List[AlterTarget]] = {}
        
        for alter in self.alter_statements:
            source = alter.source_paragraph
            if source not in source_groups:
                source_groups[source] = []
            source_groups[source].append(alter)
        
        # Create state machine for each source paragraph
        for source_para, alters in source_groups.items():
            targets = [alter.target_paragraph for alter in alters]
            default_target = targets[0] if targets else ""
            
            state_machine = AlterStateMachine(
                state_name=source_para,
                possible_targets=targets,
                default_target=default_target,
                state_variable=f"{source_para.lower().replace('-', '_')}_state"
            )
            
            self.state_machines[source_para] = state_machine
            logger.debug(f"Created state machine for {source_para}: {targets}")
        
        return self.state_machines
    
    def convert_to_java_state_machine(self) -> AlterConversionResult:
        """
        Convert ALTER statements to Java using State Machine pattern.
        
        This is the most robust approach for complex ALTER logic.
        """
        logger.info("Converting ALTER statements to Java State Machine pattern")
        
        if not self.state_machines:
            self.build_state_machines()
        
        java_code_parts = []
        state_variables = []
        helper_methods = []
        initialization_parts = []
        
        # Generate state variables
        for source_para, state_machine in self.state_machines.items():
            state_var = state_machine.state_variable
            state_variables.append(state_var)
            
            # Initialize state variable
            initialization_parts.append(
                f"private String {state_var} = \"{state_machine.default_target}\";"
            )
        
        # Generate ALTER method implementations
        for alter in self.alter_statements:
            method_name = f"alter_{alter.source_paragraph.lower().replace('-', '_')}"
            
            alter_method = f"""
    /**
     * ALTER {alter.source_paragraph} TO PROCEED TO {alter.target_paragraph}
     * Equivalent to COBOL: ALTER {alter.source_paragraph} TO PROCEED TO {alter.target_paragraph}
     */
    private void {method_name}ToTarget(String targetParagraph) {{
        {alter.source_paragraph.lower().replace('-', '_')}_state = targetParagraph;
        logger.debug("ALTER: {alter.source_paragraph} state changed to " + targetParagraph);
    }}
    
    private void {method_name}To{alter.target_paragraph.replace('-', '_')}() {{
        {method_name}ToTarget("{alter.target_paragraph}");
    }}"""
            
            helper_methods.append(alter_method)
        
        # Generate execution logic for each state machine
        for source_para, state_machine in self.state_machines.items():
            execution_method = self._generate_state_execution_method(source_para, state_machine)
            helper_methods.append(execution_method)
        
        # Combine all parts
        result = AlterConversionResult(
            java_code="\n".join(java_code_parts),
            state_variables=state_variables,
            helper_methods=helper_methods,
            initialization_code="\n".join(initialization_parts)
        )
        
        return result
    
    def _generate_state_execution_method(self, source_para: str, state_machine: AlterStateMachine) -> str:
        """Generate execution method for a state machine"""
        method_name = f"execute_{source_para.lower().replace('-', '_')}"
        state_var = state_machine.state_variable
        
        # Build switch cases for each possible target
        switch_cases = []
        for target in state_machine.possible_targets:
            case_code = f"""
            case "{target}":
                {target.lower().replace('-', '_')}();
                break;"""
            switch_cases.append(case_code)
        
        # Add default case
        default_case = f"""
            default:
                {state_machine.default_target.lower().replace('-', '_')}();
                break;"""
        switch_cases.append(default_case)
        
        switch_cases_joined = ''.join(switch_cases)
        execution_method = f"""
    /**
     * Execute {source_para} based on current ALTER state
     * Replaces COBOL paragraph with dynamic GO TO behavior
     */
    private void {method_name}() {{
        switch ({state_var}) {{
            {switch_cases_joined}
        }}
    }}"""
        
        return execution_method
    
    def convert_to_java_flag_based(self) -> AlterConversionResult:
        """
        Convert ALTER statements to Java using flag-based conditional logic.
        
        This is simpler but less scalable for complex ALTER patterns.
        """
        logger.info("Converting ALTER statements to Java flag-based pattern")
        
        java_code_parts = []
        state_variables = []
        helper_methods = []
        initialization_parts = []
        
        # Generate flags for each ALTER target
        for alter in self.alter_statements:
            flag_name = f"{alter.source_paragraph.lower().replace('-', '_')}_target_flag"
            state_variables.append(flag_name)
            
            # Initialize flag
            initialization_parts.append(
                f"private String {flag_name} = \"{alter.target_paragraph}\";"
            )
            
            # Generate ALTER method
            alter_method = f"""
    /**
     * ALTER {alter.source_paragraph} TO PROCEED TO {alter.target_paragraph}
     */
    private void alter_{alter.source_paragraph.lower().replace('-', '_')}To{alter.target_paragraph.replace('-', '_')}() {{
        {flag_name} = "{alter.target_paragraph}";
        logger.debug("ALTER: {alter.source_paragraph} target changed to {alter.target_paragraph}");
    }}"""
            
            helper_methods.append(alter_method)
            
            # Generate execution method
            execution_method = f"""
    /**
     * Execute {alter.source_paragraph} based on ALTER flag
     */
    private void execute_{alter.source_paragraph.lower().replace('-', '_')}() {{
        if ("{alter.target_paragraph}".equals({flag_name})) {{
            {alter.target_paragraph.lower().replace('-', '_')}();
        }} else {{
            // Default behavior - could be enhanced with more targets
            {alter.target_paragraph.lower().replace('-', '_')}();
        }}
    }}"""
            
            helper_methods.append(execution_method)
        
        result = AlterConversionResult(
            java_code="\n".join(java_code_parts),
            state_variables=state_variables,
            helper_methods=helper_methods,
            initialization_code="\n".join(initialization_parts)
        )
        
        return result
    
    def convert_to_java_strategy_pattern(self) -> AlterConversionResult:
        """
        Convert ALTER statements to Java using Strategy pattern.
        
        This provides the most flexible and maintainable solution.
        """
        logger.info("Converting ALTER statements to Java Strategy pattern")
        
        java_code_parts = []
        state_variables = []
        helper_methods = []
        initialization_parts = []
        
        # Generate strategy interface
        strategy_interface = """
    /**
     * Strategy interface for ALTER statement behavior
     */
    private interface ParagraphExecutionStrategy {
        void execute();
        String getTargetParagraph();
    }"""
        
        helper_methods.append(strategy_interface)
        
        # Generate strategy implementations for each target
        target_strategies = set()
        for alter in self.alter_statements:
            target_strategies.add(alter.target_paragraph)
        
        for target in target_strategies:
            strategy_impl = f"""
    /**
     * Strategy for executing {target}
     */
    private class {target.replace('-', '_')}Strategy implements ParagraphExecutionStrategy {{
        @Override
        public void execute() {{
            {target.lower().replace('-', '_')}();
        }}
        
        @Override
        public String getTargetParagraph() {{
            return "{target}";
        }}
    }}"""
            
            helper_methods.append(strategy_impl)
        
        # Generate strategy context for each source paragraph
        for alter in self.alter_statements:
            context_var = f"{alter.source_paragraph.lower().replace('-', '_')}_strategy"
            state_variables.append(context_var)
            
            # Initialize with default strategy
            initialization_parts.append(
                f"private ParagraphExecutionStrategy {context_var} = new {alter.target_paragraph.replace('-', '_')}Strategy();"
            )
            
            # Generate ALTER method
            alter_method = f"""
    /**
     * ALTER {alter.source_paragraph} TO PROCEED TO {alter.target_paragraph}
     */
    private void alter_{alter.source_paragraph.lower().replace('-', '_')}To{alter.target_paragraph.replace('-', '_')}() {{
        {context_var} = new {alter.target_paragraph.replace('-', '_')}Strategy();
        logger.debug("ALTER: {alter.source_paragraph} strategy changed to {alter.target_paragraph}");
    }}"""
            
            helper_methods.append(alter_method)
            
            # Generate execution method
            execution_method = f"""
    /**
     * Execute {alter.source_paragraph} using current strategy
     */
    private void execute_{alter.source_paragraph.lower().replace('-', '_')}() {{
        {context_var}.execute();
    }}"""
            
            helper_methods.append(execution_method)
        
        result = AlterConversionResult(
            java_code="\n".join(java_code_parts),
            state_variables=state_variables,
            helper_methods=helper_methods,
            initialization_code="\n".join(initialization_parts)
        )
        
        return result
    
    def convert_alter_statements(self, strategy: str = "state_machine") -> AlterConversionResult:
        """
        Convert ALTER statements using the specified strategy.
        
        Args:
            strategy: "state_machine", "flag_based", or "strategy_pattern"
            
        Returns:
            AlterConversionResult with Java code and supporting elements
        """
        self.conversion_strategy = strategy
        
        if strategy == "state_machine":
            return self.convert_to_java_state_machine()
        elif strategy == "flag_based":
            return self.convert_to_java_flag_based()
        elif strategy == "strategy_pattern":
            return self.convert_to_java_strategy_pattern()
        else:
            raise ValueError(f"Unknown conversion strategy: {strategy}")
    
    def generate_integration_code(self, conversion_result: AlterConversionResult) -> str:
        """
        Generate integration code to incorporate ALTER handling into existing Java classes.
        """
        integration_parts = [
            "// ============================================================================",
            "// ALTER STATEMENT INTEGRATION",
            "// ============================================================================",
            "",
            "// State variables for ALTER statement handling",
            conversion_result.initialization_code,
            "",
            "// Helper methods for ALTER statement execution",
        ]
        
        integration_parts.extend(conversion_result.helper_methods)
        
        integration_parts.extend([
            "",
            "// ============================================================================",
            "// END ALTER STATEMENT INTEGRATION", 
            "// ============================================================================"
        ])
        
        return "\n".join(integration_parts)
    
    def validate_conversion(self, conversion_result: AlterConversionResult) -> List[str]:
        """
        Validate the ALTER statement conversion for potential issues.
        """
        validation_errors = []
        
        # Check for missing state variables
        if not conversion_result.state_variables:
            validation_errors.append("No state variables generated - ALTER statements may not work")
        
        # Check for missing helper methods
        if not conversion_result.helper_methods:
            validation_errors.append("No helper methods generated - ALTER functionality missing")
        
        # Check for initialization code
        if not conversion_result.initialization_code:
            validation_errors.append("No initialization code - state variables may be uninitialized")
        
        # Validate that each ALTER statement has corresponding methods
        for alter in self.alter_statements:
            method_name = f"alter_{alter.source_paragraph.lower().replace('-', '_')}"
            found_method = any(method_name in method for method in conversion_result.helper_methods)
            
            if not found_method:
                validation_errors.append(f"Missing ALTER method for {alter.source_paragraph}")
        
        return validation_errors


# =============================================================================
# INTEGRATION WITH EXISTING SYSTEM
# =============================================================================

def integrate_alter_handler_with_code_generator(java_code_generator, cobol_code: str) -> str:
    """
    Integrate ALTER statement handler with existing Java code generator.
    
    Args:
        java_code_generator: Existing JavaCodeGenerator instance
        cobol_code: COBOL source code containing ALTER statements
        
    Returns:
        Enhanced Java code with ALTER statement handling
    """
    logger.info("Integrating ALTER statement handler with code generator")
    
    # Create ALTER handler
    alter_handler = AlterStatementHandler()
    
    # Analyze COBOL code for ALTER statements
    alter_targets = alter_handler.analyze_alter_statements(cobol_code)
    
    if not alter_targets:
        logger.info("No ALTER statements found in COBOL code")
        return ""
    
    logger.info(f"Found {len(alter_targets)} ALTER statements to convert")
    
    # Choose conversion strategy based on complexity
    if len(alter_targets) <= 2:
        strategy = "flag_based"  # Simple cases
    elif len(alter_targets) <= 5:
        strategy = "state_machine"  # Medium complexity
    else:
        strategy = "strategy_pattern"  # Complex cases
    
    logger.info(f"Using conversion strategy: {strategy}")
    
    # Convert ALTER statements
    conversion_result = alter_handler.convert_alter_statements(strategy)
    
    # Validate conversion
    validation_errors = alter_handler.validate_conversion(conversion_result)
    if validation_errors:
        logger.warning(f"ALTER conversion validation issues: {validation_errors}")
    
    # Generate integration code
    integration_code = alter_handler.generate_integration_code(conversion_result)
    
    return integration_code


# =============================================================================
# USAGE EXAMPLE AND TESTING
# =============================================================================

def example_usage():
    """Example of how to use the ALTER statement handler"""
    
    # Sample COBOL code with ALTER statements
    cobol_sample = """
    WORKING-STORAGE SECTION.
    01 WS-FLAG PIC X(1) VALUE 'N'.
    
    PROCEDURE DIVISION.
    MAIN-LOGIC.
        ALTER PARA-001 TO PROCEED TO PARA-002.
        PERFORM PARA-001.
        ALTER PARA-001 TO PROCEED TO PARA-003.
        PERFORM PARA-001.
        STOP RUN.
    
    PARA-001.
        GO TO PARA-002.
    
    PARA-002.
        DISPLAY 'Executing PARA-002'.
    
    PARA-003.
        DISPLAY 'Executing PARA-003'.
    """
    
    # Create handler and analyze
    handler = AlterStatementHandler()
    alter_targets = handler.analyze_alter_statements(cobol_sample)
    
    print(f"Found {len(alter_targets)} ALTER statements:")
    for alter in alter_targets:
        print(f"  {alter.source_paragraph} -> {alter.target_paragraph}")
    
    # Convert using different strategies
    for strategy in ["flag_based", "state_machine", "strategy_pattern"]:
        print(f"\n=== {strategy.upper()} STRATEGY ===")
        result = handler.convert_alter_statements(strategy)
        
        print("State Variables:")
        for var in result.state_variables:
            print(f"  {var}")
        
        print(f"\nGenerated {len(result.helper_methods)} helper methods")
        
        integration_code = handler.generate_integration_code(result)
        print(f"Integration code length: {len(integration_code)} characters")


if __name__ == "__main__":
    example_usage()