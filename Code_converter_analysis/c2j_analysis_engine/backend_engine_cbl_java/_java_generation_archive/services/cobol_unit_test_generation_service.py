"""
Cobol Unit Test Generation Service
Generates JUnit test scaffolding for Java code produced from COBOL.
"""
from __future__ import annotations
import logging

import json
import sys
import time
from pathlib import Path
from typing import Dict, Any, Optional

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from config.config_loader import get_config
from utils.system_logging import log_system_event
from utils.system_logging import SystemLogger

logger = SystemLogger("services.cobol_unit_test_generation_service")


def validate_test_code(test_code: str, class_name: str) -> tuple[bool, list[str]]:
    """
    Validate generated test code for common issues.
    
    Args:
        test_code: Generated Java test code
        class_name: Name of the class being tested
        
    Returns:
        Tuple of (is_valid, list_of_issues)
    """
    issues = []
    
    # Check for invalid JUnit annotations
    invalid_annotations = [
        '@EnabledIfClassPresent',
        '@EnabledIfClassAvailable',
        '@DisabledIfClassPresent',
        '@DisabledIfClassAvailable',
        '@EnabledIfClassLoaded',
    ]
    
    for annotation in invalid_annotations:
        if annotation in test_code:
            issues.append(f"Invalid JUnit annotation found: {annotation} (does not exist in JUnit 5)")
    
    # Check for problematic Mockito usage
    if 'verifyNoInteractions' in test_code:
        # Check if it's used with Spring annotations
        if '@SpringBootTest' in test_code or '@Repository' in test_code or '@Service' in test_code:
            issues.append(
                "verifyNoInteractions() used with Spring-managed bean - "
                "this is too strict and may fail due to Spring's internal method calls"
            )
    
    if 'verifyZeroInteractions' in test_code:
        issues.append(
            "verifyZeroInteractions() is deprecated - use verify(mock, never()).method() instead"
        )
    
    # Check for parameterized tests without mock reset
    has_parameterized_test = '@ParameterizedTest' in test_code
    has_spring_boot_test = '@SpringBootTest' in test_code
    has_mock_verification = 'verify(' in test_code
    has_after_each_reset = '@AfterEach' in test_code and 'Mockito.reset' in test_code
    
    if has_parameterized_test and has_spring_boot_test and has_mock_verification and not has_after_each_reset:
        issues.append(
            "@ParameterizedTest with mock verification requires @AfterEach with Mockito.reset() "
            "to prevent interaction count accumulation across test iterations"
        )
    
    # Check for basic structure
    if f'class {class_name}Test' not in test_code and f'public class {class_name}Test' not in test_code:
        issues.append(f"Test class name should be {class_name}Test")
    
    # Check for package statement
    if not test_code.strip().startswith('package '):
        issues.append("Test code should start with package statement")
    
    # Check for @Test annotation
    if '@Test' not in test_code and '@ParameterizedTest' not in test_code:
        issues.append("No test methods found (missing @Test or @ParameterizedTest)")
    
    is_valid = len(issues) == 0
    return is_valid, issues


class CobolUnitTestGenerationService:
    """Service for generating JUnit tests for converted Java classes."""

    def __init__(self, llm_client=None):
        self.llm = get_llm(llm_client=llm_client)

    def generate_tests(
        self,
        java_code: str,
        class_name: str,
        project_dir: str,
        package_name: Optional[str] = None,
        include_mockito: bool = True,
        cobol_code: Optional[str] = None,
        project_name: Optional[str] = None,
        synthetic_data: Optional[Dict[str, Any]] = None,
        ast_data: Optional[Dict[str, Any]] = None,
        blocks_data: Optional[Dict[str, Any]] = None,
        class_info: Optional[Dict[str, Any]] = None,  # NEW: Class analysis info
    ) -> Dict[str, Any]:
        """Generate JUnit tests for a Java class and COBOL tests, persist artefacts."""
        start_time = time.time()
        package_name = package_name or get_config('java.package.tests', 'com.company.cobol.tests')
        test_class_name = f"{class_name}Test"
        project_path = Path(project_dir)
        
        # Check if project_dir is already a Maven test directory (src/test/java)
        if project_path.name == "java" and project_path.parent.name == "test":
            # Already in Maven structure, use it directly
            test_dir = project_path
            logger.info(f"✅ Using Maven test directory directly: {test_dir}")
        else:
            # Old behavior: create tests subdirectory
            test_dir = project_path / "tests"
            logger.info(f"⚠️  Using legacy test directory: {test_dir}")
        
        test_dir.mkdir(parents=True, exist_ok=True)

        # Load synthetic data if not provided
        if synthetic_data is None and project_name:
            synthetic_data_file = project_path / "synthetic_data" / f"{project_name}_synthetic_data.json"
            if synthetic_data_file.exists():
                try:
                    synthetic_data = json.loads(synthetic_data_file.read_text(encoding="utf-8"))
                    logger.info(f"Loaded synthetic data from {synthetic_data_file}")
                except Exception as e:
                    logger.warning(f"Failed to load synthetic data: {e}")

        # Load AST and blocks if not provided
        if ast_data is None and project_name:
            from config.config_loader import get_file_pattern
            ast_file = project_path / f"{project_name}{get_file_pattern('ast_json_suffix')}"
            if ast_file.exists():
                try:
                    ast_data = json.loads(ast_file.read_text(encoding="utf-8"))
                    logger.info(f"Loaded AST data from {ast_file}")
                except Exception as e:
                    logger.warning(f"Failed to load AST data: {e}")
        
        if blocks_data is None and project_name:
            from config.config_loader import get_file_pattern
            blocks_file = project_path / f"{project_name}{get_file_pattern('blocks_json_suffix')}"
            if blocks_file.exists():
                try:
                    blocks_data = json.loads(blocks_file.read_text(encoding="utf-8"))
                    logger.info(f"Loaded blocks data from {blocks_file}")
                except Exception as e:
                    logger.warning(f"Failed to load blocks data: {e}")

        log_system_event(
            component="service.test_generation",
            event_type="TEST_GENERATION_SERVICE_STARTED",
            message="Test generation service started",
            metadata={
                "class_name": class_name,
                "test_class_name": test_class_name,
                "package_name": package_name,
                "include_mockito": include_mockito,
                "has_cobol_code": cobol_code is not None,
                "has_synthetic_data": synthetic_data is not None,
                "has_ast_data": ast_data is not None,
                "has_blocks_data": blocks_data is not None,
                "project_name": project_name,
            },
        )
        logger.info(f"Generating tests for class: {class_name}, test class: {test_class_name}")

        # Generate Java tests
        logger.info("Generating Java test code...")
        java_test_start = time.time()
        system_prompt = (
            "You are a senior Java engineer specializing in COBOL-to-Java migration testing. "
            "Generate comprehensive JUnit 5 tests that validate Java code against original "
            "COBOL business logic.\n\n"
            "CRITICAL OUTPUT RULES:\n"
            "1. Return ONLY valid Java code - no markdown, no explanations, no commentary\n"
            "2. Do NOT wrap code in ```java or ``` fences\n"
            "3. Do NOT add explanatory text before or after the code\n"
            "4. Start directly with 'package' statement\n"
            "5. End with the closing brace of the class\n"
            "6. The code must compile without any modifications\n\n"
            "JUNIT 5 ANNOTATION RULES (CRITICAL):\n"
            "✅ VALID annotations to use:\n"
            "   - @Test (for test methods)\n"
            "   - @BeforeEach / @AfterEach (for setup/teardown)\n"
            "   - @BeforeAll / @AfterAll (for class-level setup)\n"
            "   - @Disabled (to skip tests)\n"
            "   - @ParameterizedTest (for parameterized tests)\n"
            "   - @SpringBootTest (for Spring integration tests)\n"
            "❌ INVALID annotations - DO NOT USE:\n"
            "   - @EnabledIfClassPresent (does not exist in JUnit 5)\n"
            "   - @EnabledIfClassAvailable (does not exist in JUnit 5)\n"
            "   - @DisabledIfClassPresent (does not exist in JUnit 5)\n"
            "   - Any annotation not in the JUnit 5 API\n\n"
            "PARAMETERIZED TEST RULES (CRITICAL):\n"
            "When using @ParameterizedTest with Spring-managed mocks:\n"
            "✅ REQUIRED: Add @AfterEach method to reset mocks between test iterations\n"
            "   @AfterEach\n"
            "   void resetMocks() {\n"
            "       Mockito.reset(mockBean1, mockBean2, ...);\n"
            "   }\n"
            "REASON: Spring context is shared across parameterized test iterations.\n"
            "Without reset, mock interaction counts accumulate, causing verification failures.\n"
            "Example: verify(mock, times(1)).method() fails on 2nd iteration because count is 2.\n\n"
            "MOCKITO VERIFICATION RULES (CRITICAL):\n"
            "✅ CORRECT verification patterns:\n"
            "   - verify(mock, never()).specificMethod(any()) - Verify specific method not called\n"
            "   - verify(mock, times(1)).specificMethod(any()) - Verify specific method called once\n"
            "   - verify(mock).specificMethod(expectedArg) - Verify method called with specific arg\n"
            "❌ INCORRECT patterns - DO NOT USE:\n"
            "   - verifyNoInteractions(mock) - Too strict for Spring-managed beans\n"
            "   - verifyZeroInteractions(mock) - Deprecated and too strict\n"
            "REASON: Spring's dependency injection and proxy creation may invoke methods\n"
            "during context initialization, causing verifyNoInteractions() to fail.\n"
        )
        
        # Build COBOL business logic context
        cobol_context_section = ""
        if cobol_code:
            cobol_context_section = f"""
## ORIGINAL COBOL BUSINESS LOGIC & INTENT:

### Program Summary:
- Program: {project_name or class_name}
- Purpose: Analyze the COBOL code to understand business logic

### COBOL Source Code:
```cobol
{cobol_code[:3000]}{"..." if len(cobol_code) > 3000 else ""}
```

**CRITICAL**: The Java tests MUST validate that the converted Java code 
preserves the COBOL business logic described above.
"""
        
        # Build COBOL analysis sections
        cobol_analysis_section = ""
        if ast_data:
            ast_preview = json.dumps(ast_data, indent=2)[:1500]
            cobol_analysis_section += f"\n### COBOL AST Analysis:\n```json\n{ast_preview}\n```\n"
        if blocks_data:
            blocks_preview = json.dumps(blocks_data, indent=2)[:1500]
            cobol_analysis_section += f"\n### COBOL Blocks Analysis:\n```json\n{blocks_preview}\n```\n"
        
        # Build synthetic data section
        synthetic_data_section = ""
        if synthetic_data and "data_sets" in synthetic_data:
            data_sets = synthetic_data.get("data_sets", [])
            # Show first 3 data sets as examples
            example_data = json.dumps(data_sets[:3], indent=2)
            synthetic_data_section = f"""
## SYNTHETIC TEST DATA AVAILABLE:
The following test datasets have been generated and are available for use:

{example_data}

**IMPORTANT**: Use this synthetic data in your test cases:
- File path: synthetic_data/{project_name}_synthetic_data.json
- Include helper methods to load and parse this test data
- Create parameterized tests using @ParameterizedTest
- Use expected_output as ground truth for assertions
- Load data using: Files.readAllBytes(Paths.get("synthetic_data/{project_name}_synthetic_data.json"))
"""
        
        # Build class analysis section
        class_analysis_section = ""
        if class_info:
            actual_package = class_info.get('package', package_name)
            methods_list = class_info.get('methods', [])
            dependencies = class_info.get('dependencies', [])
            is_service = class_info.get('is_service', False)
            is_spring_component = class_info.get('is_spring_component', False)
            
            methods_str = "\n".join([f"  - {m['signature']}" for m in methods_list])
            deps_str = "\n".join([f"  - {d['type']} {d['name']}" for d in dependencies])
            
            class_analysis_section = f"""
## CLASS BEING TESTED:
- Class: {class_name}
- Package: {actual_package}
- Type: {"Spring Service" if is_service else "Spring Component" if is_spring_component else "Regular Class"}
- Methods available:
{methods_str if methods_str else "  (No public methods found)"}
- Dependencies (constructor params):
{deps_str if deps_str else "  (No dependencies)"}

**CRITICAL TESTING RULES:**
1. Use the ACTUAL package: {actual_package}
2. Call the ACTUAL methods listed above - DO NOT implement your own conversion logic
3. {"Use @SpringBootTest and @Autowired for dependency injection" if is_spring_component else "Create instances directly"}
4. Create proper domain objects (like WsTempsVars) before calling methods
5. Test the ACTUAL generated code, not self-implemented logic
"""
            # Override package_name with actual package
            package_name = actual_package
        
        user_prompt = f"""
## OUTPUT FORMAT - CRITICAL:
⚠️ Return ONLY the Java test class code
⚠️ Do NOT include markdown code fences (```)
⚠️ Do NOT add explanations or commentary
⚠️ Start with: package {package_name};
⚠️ End with: }} (closing brace of class)

## REQUIREMENTS:
- Package: "{package_name}"
- Class name: {test_class_name}
- Framework: JUnit 5 (org.junit.jupiter.api)
- Mocking: Use Mockito for external dependencies if needed
- Testing approach: Test the ACTUAL methods from the class being tested
{class_analysis_section}
{cobol_context_section}
{cobol_analysis_section}
{synthetic_data_section}

## TEST GENERATION RULES:

1. **Call Actual Methods**: 
   - DO call the actual methods listed in "CLASS BEING TESTED" section
   - DO NOT implement your own conversion/calculation logic
   - DO use the actual class instance to test

2. **Use Spring Boot Testing** (if class is a Spring component):
   - Use @SpringBootTest annotation
   - Use @Autowired for dependency injection
   - Let Spring manage the dependencies

3. **Create Proper Context**:
   - Create domain objects (like WsTempsVars) before calling methods
   - Set up all required fields
   - Use BigDecimal for numeric values

4. **Test Structure Example**:
   @SpringBootTest
   class {test_class_name} {{
       
       @Autowired
       private {class_name} serviceUnderTest;
       
       @Autowired
       private SomeMockDao mockDao;  // If using mocks
       
       @AfterEach
       void resetMocks() {{
           // CRITICAL: Reset mocks after each test to prevent interaction count accumulation
           // This is especially important for @ParameterizedTest
           Mockito.reset(mockDao);
       }}
       
       @Test
       void testMethodName() {{
           // Given: Set up context
           WsTempsVars context = new WsTempsVars();
           context.setField(value);
           
           // When: Call ACTUAL method
           WsTempsVars result = serviceUnderTest.actualMethod(context);
           
           // Then: Assert results
           assertEquals(expected, result.getField());
       }}
   }}

5. **Data-Driven Tests** (if synthetic data available):
   - Use @ParameterizedTest
   - Use @MethodSource for test data
   - Test multiple scenarios
   - CRITICAL: Ensure @AfterEach resetMocks() is present to avoid verification failures

## JAVA SOURCE CODE TO TEST:
{java_code}

## FINAL REMINDER:
- Output ONLY valid Java code
- NO markdown fences
- NO explanations
- Start with package statement
- End with class closing brace
- Code must compile as-is
"""
        from langchain_core.messages import HumanMessage, SystemMessage
        from utils.detailed_trace_logging import add_file_to_details
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        # Save prompt for logging
        debug_dir = project_path / "debug"
        debug_dir.mkdir(parents=True, exist_ok=True)
        prompt_path = debug_dir / f"{class_name}_java_test_prompt.txt"
        prompt_path.write_text(f"SYSTEM:\n{system_prompt}\n\nUSER:\n{user_prompt}", encoding="utf-8")
        
        # Log LLM call
        log_system_event(
            component="service.test_generation",
            event_type="LLM_CALL_STARTED",
            message="LLM call for Java test generation",
            metadata={
                "class_name": class_name,
                "test_class_name": test_class_name,
                "prompt_size_chars": len(user_prompt),
                "java_code_size": len(java_code),
                "prompt_path": str(prompt_path),
            },
            file_details=[
                add_file_to_details(str(prompt_path), role="llm_prompt", include_content=True),
            ],
        )
        
        try:
            llm_start_time = time.time()
            response = self.llm.invoke(messages)
            llm_time = time.time() - llm_start_time
            
            java_test_code = response.content if hasattr(response, 'content') else str(response)
            java_test_code_raw = java_test_code
            java_test_code = java_test_code.strip()
            
            # Remove markdown code fences
            if java_test_code.startswith("```java"):
                java_test_code = java_test_code[7:]
            elif java_test_code.startswith("```"):
                java_test_code = java_test_code[3:]
            
            # Find the last closing fence and remove everything after it
            if "```" in java_test_code:
                # Split by ``` and take only the first part (the actual code)
                java_test_code = java_test_code.split("```")[0]
            
            java_test_code = java_test_code.strip()

            # VALIDATION: Check for common issues
            is_valid, validation_issues = validate_test_code(java_test_code, class_name)
            if not is_valid:
                logger.warning(f"⚠️  Test code validation found {len(validation_issues)} issue(s):")
                for issue in validation_issues:
                    logger.warning(f"   - {issue}")
                
                # Log validation issues
                log_system_event(
                    component="service.test_generation",
                    event_type="TEST_VALIDATION_ISSUES",
                    message=f"Test code validation found {len(validation_issues)} issues",
                    metadata={
                        "class_name": class_name,
                        "issues": validation_issues,
                    },
                )

            # Save response for logging
            response_path = debug_dir / f"{class_name}_java_test_response.txt"
            response_path.write_text(java_test_code_raw, encoding="utf-8")
            
            # Save validation report if issues found
            if not is_valid:
                validation_path = debug_dir / f"{class_name}_test_validation_issues.txt"
                validation_report = "TEST CODE VALIDATION ISSUES\n"
                validation_report += "=" * 80 + "\n\n"
                validation_report += f"Class: {class_name}\n"
                validation_report += f"Issues Found: {len(validation_issues)}\n\n"
                for i, issue in enumerate(validation_issues, 1):
                    validation_report += f"{i}. {issue}\n"
                validation_report += "\n" + "=" * 80 + "\n"
                validation_report += "RECOMMENDATIONS:\n"
                validation_report += "- Review BUILD_FAILURE_ANALYSIS.md for detailed guidance\n"
                validation_report += "- Fix issues before running Maven build\n"
                validation_path.write_text(validation_report, encoding="utf-8")
                logger.info(f"📋 Validation report saved to {validation_path}")
            
            # Log LLM response
            log_system_event(
                component="service.test_generation",
                event_type="LLM_CALL_COMPLETED",
                message="LLM call completed for Java test generation",
                metadata={
                    "class_name": class_name,
                    "test_class_name": test_class_name,
                    "llm_time": round(llm_time, 4),
                    "response_size_chars": len(java_test_code),
                    "response_path": str(response_path),
                },
                file_details=[
                    add_file_to_details(str(response_path), role="llm_response", include_content=True),
                ],
            )

            # Extract package from Java test code
            import re
            package_match = re.search(r'package\s+([\w\.]+)\s*;', java_test_code)
            
            if package_match:
                package = package_match.group(1)
                # Convert package to directory path
                package_path = package.replace('.', '/')
                package_dir = test_dir / package_path
                package_dir.mkdir(parents=True, exist_ok=True)
                java_test_file = package_dir / f"{test_class_name}.java"
                logger.info(f"✅ Saving test with package structure: {package} → {java_test_file.relative_to(test_dir)}")
            else:
                # No package, save directly in test_dir
                java_test_file = test_dir / f"{test_class_name}.java"
                logger.info(f"⚠️  Saving test without package: {java_test_file}")
            
            java_test_file.write_text(java_test_code, encoding="utf-8")
            java_test_time = time.time() - java_test_start
            logger.info(f"Java test generated in {java_test_time:.2f}s, saved to {java_test_file}")
            
            # Validate generated test if class_info provided
            if class_info:
                import sys
                sys.path.insert(0, str(Path(__file__).parent.parent))
                from utils.java_class_analyzer import validate_generated_test
                
                validation_issues = validate_generated_test(java_test_code, class_info)
                if validation_issues:
                    logger.warning(f"⚠️  Test validation found {len(validation_issues)} issue(s):")
                    for issue in validation_issues:
                        logger.warning(f"   - {issue}")
                else:
                    logger.info(f"✅ Test validation passed - test looks good!")
            
            log_system_event(
                component="service.test_generation",
                event_type="JAVA_TEST_GENERATED",
                message="Java test code generated successfully",
                metadata={
                    "test_class_name": test_class_name,
                    "file_path": str(java_test_file),
                    "code_size": len(java_test_code),
                    "processing_time": round(java_test_time, 4),
                },
            )
        except Exception as e:
            java_test_time = time.time() - java_test_start
            logger.error(f"Failed to generate Java test: {str(e)}", exc_info=True)
            log_system_event(
                component="service.test_generation",
                event_type="JAVA_TEST_GENERATION_FAILED",
                message="Java test generation failed",
                metadata={
                    "class_name": class_name,
                    "error": str(e),
                    "processing_time": round(java_test_time, 4),
                },
                level=logging.ERROR,
            )
            raise

        # Generate COBOL tests if source COBOL code is provided
        cobol_test_file = None
        cobol_test_code = None
        if cobol_code:
            logger.info("Generating COBOL test code...")
            cobol_test_start = time.time()
            cobol_system_prompt = (
                "You are a senior COBOL engineer. Generate high-quality test cases for COBOL programs. "
                "Create test scenarios that validate the business logic."
            )
            cobol_user_prompt = f"""
Generate comprehensive test cases for the following COBOL program.
Follow these rules:
- Create test scenarios covering all major program paths
- Include test data for various input conditions
- Document expected outputs for each test case
- Cover edge cases and error conditions
- Use COBOL test framework conventions
- Output valid COBOL test code or structured test documentation

COBOL SOURCE:
{cobol_code}
"""
            cobol_messages = [
                SystemMessage(content=cobol_system_prompt),
                HumanMessage(content=cobol_user_prompt)
            ]
            
            # Save prompt for logging
            cobol_prompt_path = debug_dir / f"{project_name or class_name}_cobol_test_prompt.txt"
            cobol_prompt_path.write_text(f"SYSTEM:\n{cobol_system_prompt}\n\nUSER:\n{cobol_user_prompt}", encoding="utf-8")
            
            # Log LLM call
            log_system_event(
                component="service.test_generation",
                event_type="LLM_CALL_STARTED",
                message="LLM call for COBOL test generation",
                metadata={
                    "project_name": project_name,
                    "class_name": class_name,
                    "prompt_size_chars": len(cobol_user_prompt),
                    "cobol_code_size": len(cobol_code),
                    "prompt_path": str(cobol_prompt_path),
                },
                file_details=[
                    add_file_to_details(str(cobol_prompt_path), role="llm_prompt", include_content=True),
                ],
            )
            
            try:
                cobol_llm_start_time = time.time()
                cobol_response = self.llm.invoke(cobol_messages)
                cobol_llm_time = time.time() - cobol_llm_start_time
                
                cobol_test_code = cobol_response.content if hasattr(cobol_response, 'content') else str(cobol_response)
                cobol_test_code_raw = cobol_test_code
                cobol_test_code = cobol_test_code.strip()
                if cobol_test_code.startswith("```cobol") or cobol_test_code.startswith("```cob"):
                    cobol_test_code = cobol_test_code.split("```", 2)[-1]
                if cobol_test_code.endswith("```"):
                    cobol_test_code = cobol_test_code.rsplit("```", 1)[0]
                cobol_test_code = cobol_test_code.strip()

                # Save response for logging
                cobol_response_path = debug_dir / f"{project_name or class_name}_cobol_test_response.txt"
                cobol_response_path.write_text(cobol_test_code_raw, encoding="utf-8")
                
                # Log LLM response
                log_system_event(
                    component="service.test_generation",
                    event_type="LLM_CALL_COMPLETED",
                    message="LLM call completed for COBOL test generation",
                    metadata={
                        "project_name": project_name,
                        "class_name": class_name,
                        "llm_time": round(cobol_llm_time, 4),
                        "response_size_chars": len(cobol_test_code),
                        "response_path": str(cobol_response_path),
                    },
                    file_details=[
                        add_file_to_details(str(cobol_response_path), role="llm_response", include_content=True),
                    ],
                )

                # Use project name if provided, otherwise use directory name or class name
                cobol_test_name = project_name or (project_path.name if project_path.name else class_name)
                cobol_test_file = test_dir / f"{cobol_test_name}_test.cob"
                cobol_test_file.write_text(cobol_test_code, encoding="utf-8")
                cobol_test_time = time.time() - cobol_test_start
                logger.info(f"COBOL test generated in {cobol_test_time:.2f}s, saved to {cobol_test_file}")
                
                log_system_event(
                    component="service.test_generation",
                    event_type="COBOL_TEST_GENERATED",
                    message="COBOL test code generated successfully",
                    metadata={
                        "test_name": cobol_test_name,
                        "file_path": str(cobol_test_file),
                        "code_size": len(cobol_test_code),
                        "processing_time": round(cobol_test_time, 4),
                    },
                )
            except Exception as e:
                cobol_test_time = time.time() - cobol_test_start
                logger.error(f"Failed to generate COBOL test: {str(e)}", exc_info=True)
                log_system_event(
                    component="service.test_generation",
                    event_type="COBOL_TEST_GENERATION_FAILED",
                    message="COBOL test generation failed",
                    metadata={
                        "project_name": project_name,
                        "error": str(e),
                        "processing_time": round(cobol_test_time, 4),
                    },
                    level=logging.ERROR,
                )
                # Don't raise - continue with Java test only
                logger.warning("Continuing with Java test only after COBOL test generation failure")
        else:
            logger.info("No COBOL source code provided, skipping COBOL test generation")

        metadata = {
            "class_name": class_name,
            "test_class": test_class_name,
            "package": package_name,
            "file_path": str(java_test_file),
            "java_test_file": str(java_test_file),
            "cobol_test_file": str(cobol_test_file) if cobol_test_file else None,
            "include_mockito": include_mockito,
            "test_files": [str(java_test_file)] + ([str(cobol_test_file)] if cobol_test_file else []),
        }
        (test_dir / f"{test_class_name}.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        
        total_time = time.time() - start_time
        logger.info(f"Test generation completed in {total_time:.2f}s")
        logger.info(f"Generated {len(metadata['test_files'])} test file(s)")
        
        log_system_event(
            component="service.test_generation",
            event_type="TEST_GENERATION_SERVICE_COMPLETED",
            message="Test generation service completed successfully",
            metadata={
                "class_name": class_name,
                "test_class_name": test_class_name,
                "java_test_file": str(java_test_file),
                "cobol_test_file": str(cobol_test_file) if cobol_test_file else None,
                "test_file_count": len(metadata['test_files']),
                "total_processing_time": round(total_time, 4),
            },
        )
        
        return metadata
