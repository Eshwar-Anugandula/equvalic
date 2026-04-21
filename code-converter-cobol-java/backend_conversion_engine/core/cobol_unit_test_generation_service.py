"""
Cobol Unit Test Generation Service
Generates JUnit test scaffolding for Java code produced from COBOL.
Refactored to enforce strict variable declaration and type safety.
"""

from __future__ import annotations

import json
import sys
import logging
import time
import re
from pathlib import Path
from typing import Dict, Any, Optional

try:
    from ..utils.llm import get_gpt5_client
except ImportError:
    get_gpt5_client = None

try:
    from ..config.config_loader import get_config_loader
except ImportError:
    get_config_loader = None

try:
    from ..utils.system_logging import log_system_event
except ImportError:
    def log_system_event(*args, **kwargs):
        pass

logger = logging.getLogger(__name__)


class CobolUnitTestGenerationService:
    """Service for generating JUnit tests for converted Java code.
    Enforces strict variable declaration to prevent compilation errors."""
    
    def __init__(self):
        self.config = get_config_loader()
        self.client = get_gpt5_client()
    
    def generate_test_suite(self, java_code: str, class_name: str, package_name: str, context_pojo: str) -> str:
        """Generates a complete JUnit test suite for a given Java class."""
        prompt = self._construct_test_generation_prompt(java_code, class_name, package_name, context_pojo)
        
        try:
            # Call LLM to generate test code using LangChain API
            from langchain_core.messages import SystemMessage, HumanMessage
            
            messages = [
                SystemMessage(content=self._get_system_prompt()),
                HumanMessage(content=prompt)
            ]
            
            response = self.client.invoke(messages)
            test_code = response.content
            
            # Clean up markdown code blocks if present
            if "```java" in test_code:
                test_code = test_code.split("```java")[1].split("```")[0]
            elif "```" in test_code:
                test_code = test_code.split("```")[1].split("```")[0]
            
            # Post-processing: Validate and Fix
            test_code = self._validate_and_fix_test_code(test_code, context_pojo)
            
            return test_code.strip()
            
        except Exception as e:
            logger.error(f"Failed to generate test suite for {class_name}: {e}")
            raise
    
    def _get_system_prompt(self) -> str:
        """Returns the system prompt with strict coding standards.
        Explicitly forbids 'naked' variable assignments."""
        return """You are a Senior Java QA Automation Engineer.
Your task is to generate strict, compilation-ready JUnit 5 tests for Spring Boot services.

CRITICAL RULES:
1. NEVER use undeclared variables.
   ❌ WRONG: result = service.execute();
   ✅ RIGHT: int result = service.execute();

2. ALWAYS declare types for objects.
   ❌ WRONG: input = new MyContext();
   ✅ RIGHT: MyContext input = new MyContext();

3. ALWAYS Use @Autowired for dependencies in the Test class.

4. Use 'var' only if the type is obvious from the right-hand side, otherwise explicit types are preferred.

5. Do not hallucinate fields. Only use fields present in the source class."""
    
    def _construct_test_generation_prompt(self, java_code: str, class_name: str, package_name: str, context_pojo: str) -> str:
        """Constructs the prompt with the source code context."""
        return f"""Generate a JUnit 5 test class for the following Java Service.

**Source Class:**
{java_code}

**Requirements:**
1. Test Class Name: {class_name}Test
2. Package: {package_name}
3. Context POJO: {context_pojo}
4. Annotations: @SpringBootTest, @ActiveProfiles("test")
5. Use @Autowired for service dependency injection
6. Generate standalone test class (no base class inheritance)

**Test Structure:**
```java
package {package_name};

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest
@ActiveProfiles("test")
public class {class_name}Test {{
    
    @Autowired
    private {class_name} service;
    
    @Test
    public void testServiceInitialization() {{
        assertNotNull(service, "Service should be autowired");
    }}
    
    // Add more test methods here
}}
```

**Scenario Coverage:**
- Test service initialization (autowiring).
- Test execution (execute methods).
- Test each public method (paragraphs).

**IMPORTANT:** 
- Ensure all local variables inside test methods are strictly declared with their types.
- Use standard Spring Boot testing patterns.
- No custom framework base classes."""
    
    def _validate_and_fix_test_code(self, code: str, context_pojo: str) -> str:
        """Generic fix for missing variable declarations.
        Scans line-by-line and injects types for assignments."""
        lines = code.split('\n')
        fixed_lines = []
        
        # Track defined variables within the current method scope
        # Reset this set whenever we see a method signature
        local_vars = set()
        in_method = False
        
        for line in lines:
            stripped = line.strip()
            
            # Detect method start
            if re.match(r'.*public\s+void\s+\w+\(\).*', stripped) or "@Test" in stripped:
                in_method = True
                local_vars = set(['this'])  # Reset scope
            
            # Detect existing declarations: "Type var ="
            decl_match = re.search(r'\b([A-Z]\w+|int|long|boolean|var)\s+(\w+)\s*=', stripped)
            if decl_match:
                local_vars.add(decl_match.group(2))
            
            # Detect assignments: "var ="
            # We want to catch cases where 'var' is NOT in local_vars
            assign_match = re.match(r'^(\s+)(\w+)\s*=(.*);', line)
            if assign_match:
                indent = assign_match.group(1)
                var_name = assign_match.group(2)
                rhs = assign_match.group(3).strip()
                
                # If variable is used but not declared...
                if var_name not in local_vars and not var_name.startswith("this."):
                    inferred_type = "var"  # Fallback
                    
                    # 1. Constructor pattern: input = new Context() -> Context input = ...
                    ctor_match = re.search(r'new\s+(\w+)\s*\(', rhs)
                    if ctor_match:
                        inferred_type = ctor_match.group(1)
                    
                    # 2. Execution pattern: returnCode = service.execute() -> int returnCode = ...
                    elif ".execute(" in rhs or "returnCode" in var_name:
                        inferred_type = "int"
                    
                    # 3. Context pattern: input = this.context -> Context input = ...
                    elif "context" in rhs or "input" in var_name:
                        inferred_type = context_pojo
                    
                    # 4. Result pattern: result = service.method() -> Context result = ...
                    elif "result" in var_name:
                        inferred_type = context_pojo  # Heuristic: Services usually return the updated context
                    
                    # Apply fix
                    logger.info(f"🔧 [TestGen] Fixing missing declaration: {var_name} -> {inferred_type} {var_name}")
                    line = f"{indent}{inferred_type} {var_name} = {rhs};"
                    local_vars.add(var_name)
            
            fixed_lines.append(line)
        
        return "\n".join(fixed_lines)