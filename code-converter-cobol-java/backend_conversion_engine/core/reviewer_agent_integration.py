from __future__ import annotations

"""
Reviewer Agent Integration Module (Gate B.2)

Integrates the Stage 5 Reviewer Agent Python implementation with the conversion engine.
This module sits between Phase 2 (JavaCodeGenerator) and Gate C (Compilation).

Architecture:
- Gate A: Pre-LLM validation (framework & boilerplate)
- Gate B.1: LLM method generation
- Gate B.2: Reviewer Agent validation (THIS MODULE) ← NEW
- Gate C: Compilation validation

The Reviewer Agent validates:
1. Intent-implementation consistency (COBOL IR vs Java)
2. Compilation readiness (syntax, imports, constructors)
3. Registry validation (field naming, types)
4. Import management (framework knowledge, shadowing prevention)
"""

import sys
import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List
import json
import threading
import concurrent.futures
import atexit

# The reviewer_agent package lives as a sibling directory — add to path if needed
_REVIEWER_AGENT_PATH = Path(__file__).parent.parent / "reviewer_agent"
if _REVIEWER_AGENT_PATH.is_dir() and str(_REVIEWER_AGENT_PATH) not in sys.path:
    sys.path.insert(0, str(_REVIEWER_AGENT_PATH))

try:
    from reviewer_agent.core.reviewer_agent import ReviewerAgent
    from reviewer_agent.models import MethodValidationRequest, ValidationResult
    from reviewer_agent.core.correction_cycle_manager import JavaCodeGeneratorInterface
    from reviewer_agent.validation import (
        IntentValidator,
        CompilationValidator,
        RegistryValidator,
        ImportManager,
    )
    REVIEWER_AGENT_AVAILABLE = True
except ImportError as e:
    print(f"[WARN] Reviewer Agent not available: {e}")
    REVIEWER_AGENT_AVAILABLE = False
    ReviewerAgent = Any
    MethodValidationRequest = Any
    ValidationResult = Any
    JavaCodeGeneratorInterface = Any
    IntentValidator = Any
    CompilationValidator = Any
    RegistryValidator = Any
    ImportManager = Any


def _build_java_code_generator_adapter():
    """Build a JavaCodeGeneratorInterface adapter that wraps the LLMClient
    for use in Reviewer Agent correction cycles.

    The adapter sends validation feedback to the LLM and gets back a
    corrected method body.

    Returns:
        JavaCodeGeneratorInterface or None if LLM is not available.
    """
    if not REVIEWER_AGENT_AVAILABLE:
        return None

    try:
        from core.llm_client import LLMClient
        llm = LLMClient()
    except Exception as e:
        print(f"[WARN] LLM not available for correction adapter: {e}")
        return None

    def _apply_corrections(method_body: str, feedback) -> str:
        """Apply corrections to a method body using the LLM."""
        issue_lines = []
        issues = feedback.issues if hasattr(feedback, "issues") else []
        for issue in issues:
            desc = getattr(issue, "description", str(issue))
            fix = getattr(issue, "suggested_fix", "")
            line = f"- {desc}"
            if fix:
                line += f" (fix: {fix})"
            issue_lines.append(line)

        issues_text = "\n".join(issue_lines) if issue_lines else "No specific issues."

        prompt = (
            f"## Current method body:\n```java\n{method_body}\n```\n\n"
            f"## Validation issues to fix:\n{issues_text}\n\n"
            "Return the corrected method body only. No markdown fences."
        )

        system_prompt = (
            "You are a Senior Java Spring Boot Architect. "
            "You will receive a Java method body and a list of validation issues. "
            "Return ONLY the corrected method body (the code inside the braces). "
            "Do NOT include the method signature, class definition, or markdown fences. "
            "Fix every listed issue while preserving the original business logic."
        )

        try:
            raw = llm.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=4000,
            )
            # Strip markdown fences if the LLM wrapped the output
            if "```java" in raw:
                raw = raw.split("```java", 1)[1].split("```", 1)[0].strip()
            elif "```" in raw:
                raw = raw.split("```", 1)[1].split("```", 1)[0].strip()
            return raw if raw.strip() else method_body
        except Exception as e:
            print(f"[ERROR] LLM correction failed: {e}")
            return method_body

    def _is_available() -> bool:
        return True

    def _get_status() -> str:
        return "available"

    adapter = JavaCodeGeneratorInterface(
        apply_corrections=_apply_corrections,
        is_available=_is_available,
        get_status=_get_status,
    )
    print("[INFO] JavaCodeGenerator LLM adapter built successfully")
    return adapter


class PersistentEventLoopManager:
    """
    Singleton manager for a persistent background event loop.
    
    This ensures that all async validations run on a single persistent
    background thread with a long-lived event loop, avoiding the overhead
    of creating/destroying loops for each validation.
    """
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        
        self._initialized = True
        self._loop = None
        self._thread = None
        self._shutdown_event = threading.Event()
        self._running = False
        
        # Register cleanup on exit
        atexit.register(self.shutdown)
    
    def start(self):
        """Start the persistent background event loop."""
        with self._lock:
            if self._running:
                return
            
            self._running = True
            self._shutdown_event.clear()
            self._thread = threading.Thread(
                target=self._run_event_loop,
                daemon=True,
                name="ReviewerAgentEventLoop"
            )
            self._thread.start()
            
            # Wait for loop to be ready
            import time
            timeout = 5.0
            start_time = time.time()
            while self._loop is None and (time.time() - start_time) < timeout:
                time.sleep(0.01)
            
            if self._loop is None:
                raise RuntimeError("Failed to start persistent event loop")
            
            print("[INFO] Persistent event loop started")
    
    def _run_event_loop(self):
        """Run the event loop in the background thread."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        
        try:
            # Run the event loop forever (until stopped)
            # This keeps the loop alive for run_coroutine_threadsafe calls
            self._loop.run_forever()
        
        finally:
            # Cleanup
            try:
                # Cancel all pending tasks
                pending = asyncio.all_tasks(self._loop)
                for task in pending:
                    task.cancel()
                
                # Run the loop one more time to process cancellations
                if pending:
                    self._loop.run_until_complete(
                        asyncio.gather(*pending, return_exceptions=True)
                    )
                
                self._loop.close()
            except Exception as e:
                print(f"[WARN] Error during event loop cleanup: {e}")
            
            self._loop = None
    
    def run_coroutine(self, coro, timeout: float = 30.0):
        """
        Run a coroutine on the persistent event loop using run_coroutine_threadsafe.
        
        This is the recommended pattern for submitting coroutines to a running
        event loop from another thread.
        
        Args:
            coro: Coroutine to run
            timeout: Timeout in seconds
        
        Returns:
            Result of the coroutine
        
        Raises:
            TimeoutError: If the coroutine times out
            Exception: If the coroutine raises an exception
        """
        if not self._running or self._loop is None:
            self.start()
        
        # Use asyncio.run_coroutine_threadsafe for thread-safe submission
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        
        try:
            # Wait for result with timeout
            result = future.result(timeout=timeout)
            return result
        
        except concurrent.futures.TimeoutError:
            # Cancel the future on timeout
            future.cancel()
            raise TimeoutError(f"Coroutine timed out after {timeout}s")
        
        except Exception as e:
            # Propagate any exception from the coroutine
            raise e
    
    def shutdown(self):
        """Shutdown the persistent event loop."""
        with self._lock:
            if not self._running:
                return
            
            self._running = False
            self._shutdown_event.set()
            
            # Stop the event loop
            if self._loop and not self._loop.is_closed():
                self._loop.call_soon_threadsafe(self._loop.stop)
            
            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=5.0)
            
            print("[INFO] Persistent event loop shutdown")
    
    def is_running(self) -> bool:
        """Check if the event loop is running."""
        return self._running and self._loop is not None


class ReviewerAgentIntegration:
    """
    Integration layer for the Reviewer Agent in the conversion pipeline.
    
    This class provides a bridge between the conversion engine and the
    standalone Reviewer Agent Python implementation.
    """
    
    def __init__(
        self,
        enable_validation: bool = True,
        enable_correction_cycles: bool = True,
        max_concurrent_validations: int = 4,
        validation_timeout_seconds: int = 30,
        max_correction_iterations: int = 5,      # ← NEW: Up to 5 iterations
        correction_timeout_seconds: int = 120    # ← NEW: 2 minutes for corrections
    ):
        """
        Initialize the Reviewer Agent integration.
        
        Args:
            enable_validation: Whether to enable reviewer agent validation
            enable_correction_cycles: Whether to enable multi-pass correction
            max_concurrent_validations: Maximum concurrent method validations
            validation_timeout_seconds: Timeout for each validation
            max_correction_iterations: Maximum correction iterations (default: 5)
            correction_timeout_seconds: Timeout for entire correction cycle (default: 120s)
        """
        self.enable_validation = enable_validation and REVIEWER_AGENT_AVAILABLE
        self.enable_correction_cycles = enable_correction_cycles
        self.reviewer_agent: Optional[ReviewerAgent] = None
        self.max_concurrent_validations = max_concurrent_validations
        self.validation_timeout_seconds = validation_timeout_seconds
        self.max_correction_iterations = max_correction_iterations
        self.correction_timeout_seconds = correction_timeout_seconds
        
        # Initialize persistent event loop manager
        self._loop_manager = PersistentEventLoopManager()
        
        if self.enable_validation:
            self._initialize_reviewer_agent()
        else:
            if not REVIEWER_AGENT_AVAILABLE:
                print("[INFO] Reviewer Agent disabled - module not available")
            else:
                print("[INFO] Reviewer Agent disabled by configuration")
    
    def _initialize_reviewer_agent(self):
        """Initialize the Reviewer Agent instance with all validation engines."""
        try:
            # Start the persistent event loop
            self._loop_manager.start()
            
            # Create the ReviewerAgent
            self.reviewer_agent = ReviewerAgent(
                max_concurrent_validations=self.max_concurrent_validations,
                validation_timeout_seconds=self.validation_timeout_seconds,
                enable_performance_monitoring=True,
                enable_correction_cycles=self.enable_correction_cycles,
                max_correction_iterations=self.max_correction_iterations,
                correction_timeout_seconds=self.correction_timeout_seconds
            )
            
            # Initialize and inject validation engines
            self._initialize_validation_engines()
            
            # Wire the LLM-based JavaCodeGenerator adapter for correction cycles
            self._wire_java_code_generator()
            
            print("[INFO] Reviewer Agent initialized successfully")
        except Exception as e:
            print(f"[ERROR] Failed to initialize Reviewer Agent: {e}")
            import traceback
            traceback.print_exc()
            self.enable_validation = False
            self.reviewer_agent = None
    
    def _initialize_validation_engines(self):
        """
        Initialize and inject all validation engines into the ValidationManager.
        
        This ensures that the ReviewerAgent has access to all validation capabilities:
        - IntentValidator: Validates COBOL intent vs Java implementation
        - CompilationValidator: Validates syntax, patterns, and shadowing
        - RegistryValidator: Validates field usage against Variable Registry
        - ImportManager: Manages imports and framework knowledge
        """
        if not self.reviewer_agent:
            return
        
        validation_manager = self.reviewer_agent.validation_manager
        
        try:
            # 1. Initialize IntentValidator
            intent_validator = IntentValidator()
            validation_manager.set_intent_validator(intent_validator)
            print("[INFO] IntentValidator initialized and registered")
        except Exception as e:
            print(f"[WARN] Failed to initialize IntentValidator: {e}")
        
        try:
            # 2. Initialize CompilationValidator
            compilation_validator = CompilationValidator()
            validation_manager.set_compilation_validator(compilation_validator)
            print("[INFO] CompilationValidator initialized and registered")
        except Exception as e:
            print(f"[WARN] Failed to initialize CompilationValidator: {e}")
        
        try:
            # 3. Initialize RegistryValidator
            registry_validator = RegistryValidator()
            validation_manager.set_registry_validator(registry_validator)
            print("[INFO] RegistryValidator initialized and registered")
        except Exception as e:
            print(f"[WARN] Failed to initialize RegistryValidator: {e}")
        
        try:
            # 4. Initialize ImportManager
            import_manager = ImportManager()
            validation_manager.set_import_manager(import_manager)
            print("[INFO] ImportManager initialized and registered")
        except Exception as e:
            print(f"[WARN] Failed to initialize ImportManager: {e}")
    
    def _wire_java_code_generator(self):
        """Wire the LLM-based JavaCodeGenerator adapter into the ReviewerAgent."""
        if not self.reviewer_agent or not self.enable_correction_cycles:
            return
        try:
            adapter = _build_java_code_generator_adapter()
            if adapter:
                self.reviewer_agent.set_java_code_generator(adapter)
                print("[INFO] JavaCodeGenerator adapter wired into correction cycles")
            else:
                print("[WARN] JavaCodeGenerator adapter not available — correction cycles will escalate")
        except Exception as e:
            print(f"[WARN] Failed to wire JavaCodeGenerator adapter: {e}")
    
    async def start(self):
        """Start the Reviewer Agent (async initialization)."""
        if self.reviewer_agent:
            # Ensure persistent loop is running
            if not self._loop_manager.is_running():
                self._loop_manager.start()
            
            await self.reviewer_agent.start()
            print("[INFO] Reviewer Agent started")
    
    async def stop(self):
        """Stop the Reviewer Agent (cleanup)."""
        if self.reviewer_agent:
            await self.reviewer_agent.stop()
            print("[INFO] Reviewer Agent stopped")
        
        # Shutdown persistent loop
        self._loop_manager.shutdown()
    
    def validate_method(
        self,
        method_signature: str,
        method_body: str,
        class_name: str,
        cobol_ir_paragraph: Dict[str, Any],
        variable_registry: Dict[str, Any],
        class_level_imports: List[str],
        iteration_count: int = 0,
        full_class_code: str = None
    ) -> Optional[ValidationResult]:
        """
        Validate a single method using the Reviewer Agent.
        
        Args:
            method_signature: Java method signature
            method_body: Java method implementation
            class_name: Name of the containing class
            cobol_ir_paragraph: COBOL IR for this method's logic
            variable_registry: Variable registry for field validation
            class_level_imports: Existing imports in the class
            iteration_count: Current correction iteration (for multi-pass)
            full_class_code: Full Java class code for class-level validations (optional)
        
        Returns:
            ValidationResult if validation enabled, None otherwise
        """
        if not self.enable_validation or not self.reviewer_agent:
            return None
        
        try:
            # Create validation request
            request = MethodValidationRequest(
                method_signature=method_signature,
                method_body=method_body,
                class_name=class_name,
                cobol_ir_paragraph=cobol_ir_paragraph,
                variable_registry=variable_registry,
                class_level_imports=class_level_imports,
                iteration_count=iteration_count,
                pipeline_context={"full_class_code": full_class_code} if full_class_code else {}
            )
            
            # Run validation with proper event loop management
            return self._run_async_validation(request)
            
        except Exception as e:
            print(f"[ERROR] Validation failed for {method_signature}: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _run_async_validation(self, request: MethodValidationRequest) -> Optional[ValidationResult]:
        """
        Run async validation using the persistent event loop.
        
        This method uses a singleton background thread with a persistent event loop
        to handle all validations, avoiding the overhead of creating/destroying
        loops for each validation call.
        
        Strategy:
        1. Use the persistent event loop manager (singleton)
        2. Submit the validation coroutine to the background thread
        3. Wait for the result with timeout
        4. The loop stays alive for subsequent validations
        """
        try:
            # Ensure the persistent loop is running
            if not self._loop_manager.is_running():
                self._loop_manager.start()
            
            # Run validation on the persistent event loop
            result = self._loop_manager.run_coroutine(
                self.reviewer_agent.validate_method(request),
                timeout=self.validation_timeout_seconds
            )
            
            return result
        
        except TimeoutError:
            print(f"[WARN] Validation timed out after {self.validation_timeout_seconds}s for {request.method_signature}")
            return None
        
        except Exception as e:
            print(f"[ERROR] Validation exception: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def validate_file(
        self,
        file_path: str,
        java_code: str,
        ir_program: Dict[str, Any],
        blueprint: Dict[str, Any],
        variable_registry: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Validate an entire Java file (all methods).
        
        Args:
            file_path: Path to the Java file
            java_code: Complete Java source code
            ir_program: COBOL IR program data
            blueprint: Blueprint containing entity definitions
            variable_registry: Variable registry for field validation
        
        Returns:
            Dictionary with validation results:
            {
                "is_valid": bool,
                "issues": List[Dict],
                "validated_code": str,
                "metrics": Dict
            }
        """
        if not self.enable_validation:
            return {
                "is_valid": True,
                "issues": [],
                "validated_code": java_code,
                "metrics": {}
            }
        
        try:
            # Extract class name from file path
            class_name = Path(file_path).stem
            
            # Extract methods from Java code
            methods = self._extract_methods_from_code(java_code)
            
            if not methods:
                return {
                    "is_valid": True,
                    "issues": [],
                    "validated_code": java_code,
                    "metrics": {"method_count": 0}
                }
            
            # Extract class-level imports
            class_level_imports = self._extract_imports(java_code)
            
            # Validate each method
            all_issues = []
            validated_methods = {}
            
            for method_sig, method_body in methods.items():
                # Find corresponding COBOL IR paragraph
                cobol_ir_paragraph = self._find_cobol_paragraph(
                    method_sig, ir_program
                )
                
                # Validate method with full class code for logger validation
                result = self.validate_method(
                    method_signature=method_sig,
                    method_body=method_body,
                    class_name=class_name,
                    cobol_ir_paragraph=cobol_ir_paragraph or {},
                    variable_registry=variable_registry,
                    class_level_imports=class_level_imports,
                    full_class_code=java_code  # Pass full class code for logger validation
                )
                
                if result:
                    if not result.is_valid:
                        all_issues.extend(result.issues)
                    validated_methods[method_sig] = result
            
            # Determine overall validity
            is_valid = len(all_issues) == 0
            
            return {
                "is_valid": is_valid,
                "issues": all_issues,
                "validated_code": java_code,  # Could apply corrections here
                "metrics": {
                    "method_count": len(methods),
                    "issues_found": len(all_issues),
                    "validation_results": validated_methods
                }
            }
            
        except Exception as e:
            print(f"[ERROR] File validation failed for {file_path}: {e}")
            import traceback
            traceback.print_exc()
            return {
                "is_valid": False,
                "issues": [{"type": "validation_error", "message": str(e)}],
                "validated_code": java_code,
                "metrics": {}
            }
    
    def _extract_methods_from_code(self, java_code: str) -> Dict[str, str]:
        """
        Extract method signatures and bodies from Java code.
        
        Returns:
            Dictionary mapping method signatures to method bodies
        """
        import re
        
        methods = {}
        
        # Pattern to match method declarations
        # Matches: public/private/protected [static] ReturnType methodName(params) {
        method_pattern = r'((?:public|private|protected)\s+(?:static\s+)?[\w<>,\s]+\s+\w+\s*\([^)]*\))\s*\{'
        
        matches = list(re.finditer(method_pattern, java_code))
        
        for i, match in enumerate(matches):
            method_sig = match.group(1).strip()
            start_pos = match.end()
            
            # Find matching closing brace
            brace_count = 1
            pos = start_pos
            while pos < len(java_code) and brace_count > 0:
                if java_code[pos] == '{':
                    brace_count += 1
                elif java_code[pos] == '}':
                    brace_count -= 1
                pos += 1
            
            if brace_count == 0:
                method_body = java_code[start_pos:pos-1].strip()
                methods[method_sig] = method_body
        
        return methods
    
    def _extract_imports(self, java_code: str) -> List[str]:
        """Extract import statements from Java code."""
        import re
        
        imports = []
        for line in java_code.split('\n'):
            line = line.strip()
            if line.startswith('import ') and line.endswith(';'):
                # Extract the import path
                import_path = line[7:-1].strip()  # Remove 'import ' and ';'
                imports.append(import_path)
        
        return imports
    
    def _find_cobol_paragraph(
        self,
        method_signature: str,
        ir_program: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """
        Find the COBOL IR paragraph corresponding to a Java method.
        
        Args:
            method_signature: Java method signature
            ir_program: COBOL IR program data
        
        Returns:
            COBOL IR paragraph dict or None
        """
        # Extract method name from signature
        import re
        match = re.search(r'\w+\s*\(', method_signature)
        if not match:
            return None
        
        method_name = match.group(0)[:-1].strip()
        
        # Search for corresponding paragraph in IR
        paragraphs = ir_program.get("paragraphs", [])
        for paragraph in paragraphs:
            para_name = paragraph.get("name", "")
            # Match by name similarity (COBOL paragraph name -> Java method name)
            if self._names_match(para_name, method_name):
                return paragraph
        
        return None
    
    def _names_match(self, cobol_name: str, java_name: str) -> bool:
        """
        Check if COBOL paragraph name matches Java method name.
        
        Handles naming conventions:
        - COBOL: PROCESS-RECORD -> Java: processRecord
        - COBOL: READ-FILE -> Java: readFile
        """
        # Convert COBOL name to Java naming convention
        cobol_parts = cobol_name.lower().replace('-', '_').split('_')
        expected_java = cobol_parts[0] + ''.join(p.capitalize() for p in cobol_parts[1:])
        
        return expected_java.lower() == java_name.lower()
    
    def validate_method_with_correction(
        self,
        file_path: str,
        java_code: str,
        ir_program: Dict[str, Any],
        blueprint: Dict[str, Any],
        variable_registry: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Validate a Java file with correction cycles enabled.
        
        This method performs validation and, if issues are found, initiates
        correction cycles with the JavaCodeGenerator until the code is valid
        or maximum iterations are reached.
        
        Args:
            file_path: Path to the Java file
            java_code: Complete Java source code
            ir_program: COBOL IR program data
            blueprint: Blueprint containing entity definitions
            variable_registry: Variable registry for field validation
        
        Returns:
            Dictionary with correction cycle results:
            {
                "status": "completed|escalated|failed",
                "is_valid": bool,
                "issues": List[Dict],
                "corrected_method_body": str,
                "iteration_count": int,
                "escalation_reason": str (if escalated)
            }
        """
        if not self.enable_validation or not self.enable_correction_cycles:
            # Fall back to standard validation
            validation_result = self.validate_file(
                file_path, java_code, ir_program, blueprint, variable_registry
            )
            return {
                "status": "completed" if validation_result["is_valid"] else "failed",
                "is_valid": validation_result["is_valid"],
                "issues": validation_result["issues"],
                "corrected_method_body": java_code,
                "iteration_count": 0,
                "escalation_reason": None if validation_result["is_valid"] else "Correction cycles disabled"
            }
        
        try:
            # Extract class name from file path
            class_name = Path(file_path).stem
            
            # Extract methods from Java code
            methods = self._extract_methods_from_code(java_code)
            
            if not methods:
                return {
                    "status": "completed",
                    "is_valid": True,
                    "issues": [],
                    "corrected_method_body": java_code,
                    "iteration_count": 0,
                    "escalation_reason": None
                }
            
            # Extract class-level imports
            class_level_imports = self._extract_imports(java_code)
            
            # Process each method with correction cycles
            all_corrected = True
            all_issues = []
            corrected_code = java_code
            max_iterations_reached = 0
            
            for method_sig, method_body in methods.items():
                # Find corresponding COBOL IR paragraph
                cobol_ir_paragraph = self._find_cobol_paragraph(
                    method_sig, ir_program
                )
                
                # Create method validation request
                request = MethodValidationRequest(
                    method_signature=method_sig,
                    method_body=method_body,
                    cobol_ir_paragraph=cobol_ir_paragraph or {},
                    variable_registry=variable_registry,
                    class_level_imports=class_level_imports,
                    class_name=class_name,
                    iteration_count=0
                )
                
                # Run correction cycle for this method
                correction_result = self._run_method_correction_cycle(request)
                
                if correction_result["status"] != "completed":
                    all_corrected = False
                    if correction_result.get("escalation_reason"):
                        all_issues.append({
                            "method": method_sig,
                            "status": correction_result["status"],
                            "reason": correction_result["escalation_reason"]
                        })
                
                # Track maximum iterations used
                max_iterations_reached = max(
                    max_iterations_reached, 
                    correction_result.get("iteration_count", 0)
                )
                
                # Update corrected code if available
                if correction_result.get("corrected_method_body"):
                    # Replace method body in the full code
                    corrected_code = self._replace_method_in_code(
                        corrected_code, method_sig, correction_result["corrected_method_body"]
                    )
            
            # Determine overall status
            if all_corrected:
                status = "completed"
                escalation_reason = None
            elif len(all_issues) > 0:
                status = "escalated"
                escalation_reason = f"Failed to correct {len(all_issues)} methods after {self.max_correction_iterations} iterations"
            else:
                status = "failed"
                escalation_reason = "Unknown correction failure"
            
            return {
                "status": status,
                "is_valid": all_corrected,
                "issues": all_issues,
                "corrected_method_body": corrected_code,
                "iteration_count": max_iterations_reached,
                "escalation_reason": escalation_reason
            }
            
        except Exception as e:
            print(f"[ERROR] Correction cycle failed for {file_path}: {e}")
            import traceback
            traceback.print_exc()
            return {
                "status": "failed",
                "is_valid": False,
                "issues": [{"type": "correction_error", "message": str(e)}],
                "corrected_method_body": java_code,
                "iteration_count": 0,
                "escalation_reason": f"Correction cycle error: {str(e)}"
            }
    
    def _run_method_correction_cycle(self, request: MethodValidationRequest) -> Dict[str, Any]:
        """
        Run correction cycle for a single method.
        
        Args:
            request: Method validation request
        
        Returns:
            Correction cycle result
        """
        if not self.reviewer_agent:
            return {
                "status": "failed",
                "escalation_reason": "Reviewer Agent not available"
            }
        
        try:
            # Run the correction cycle using the ReviewerAgent
            correction_result = self._loop_manager.run_coroutine(
                self.reviewer_agent.validate_method_with_correction(request),
                timeout=self.correction_timeout_seconds
            )
            
            return {
                "status": correction_result.status.value,
                "is_valid": correction_result.final_validation_result.is_valid,
                "issues": correction_result.final_validation_result.issues,
                "corrected_method_body": correction_result.corrected_method_body,
                "iteration_count": correction_result.iteration_count,
                "escalation_reason": correction_result.escalation_reason
            }
            
        except Exception as e:
            return {
                "status": "failed",
                "escalation_reason": f"Correction cycle error: {str(e)}"
            }
    
    def _replace_method_in_code(self, java_code: str, method_signature: str, new_method_body: str) -> str:
        """
        Replace a method body in Java code.
        
        Args:
            java_code: Complete Java source code
            method_signature: Method signature to replace
            new_method_body: New method body
        
        Returns:
            Updated Java code
        """
        import re
        
        # Escape special regex characters in method signature
        escaped_sig = re.escape(method_signature)
        
        # Pattern to match the method and its body
        pattern = f'({escaped_sig})\\s*\\{{[^{{}}]*(?:\\{{[^{{}}]*\\}}[^{{}}]*)*\\}}'
        
        # Replacement with new body
        replacement = f'{method_signature} {{\n{new_method_body}\n    }}'
        
        # Replace the method
        updated_code = re.sub(pattern, replacement, java_code, flags=re.DOTALL)
        
        return updated_code
    
    def get_performance_metrics(self) -> Optional[Dict[str, Any]]:
        """Get performance metrics from the Reviewer Agent."""
        if self.reviewer_agent:
            return self.reviewer_agent.get_performance_metrics()
        return None


# Singleton instance for global access
_reviewer_agent_integration: Optional[ReviewerAgentIntegration] = None


def get_reviewer_agent_integration(
    enable_validation: bool = True,
    enable_correction_cycles: bool = True,   # ← ENABLED BY DEFAULT
    max_concurrent_validations: int = 4,
    validation_timeout_seconds: int = 30,
    max_correction_iterations: int = 5,      # ← NEW: Up to 5 iterations
    correction_timeout_seconds: int = 120    # ← NEW: 2 minutes for corrections
) -> ReviewerAgentIntegration:
    """
    Get or create the global Reviewer Agent integration instance.
    
    Args:
        enable_validation: Whether to enable reviewer agent validation
        enable_correction_cycles: Whether to enable multi-pass correction
        max_concurrent_validations: Maximum concurrent method validations
        validation_timeout_seconds: Timeout for each validation
        max_correction_iterations: Maximum correction iterations (default: 5)
        correction_timeout_seconds: Timeout for entire correction cycle (default: 120s)
    
    Returns:
        ReviewerAgentIntegration instance
    """
    global _reviewer_agent_integration
    
    if _reviewer_agent_integration is None:
        _reviewer_agent_integration = ReviewerAgentIntegration(
            enable_validation=enable_validation,
            enable_correction_cycles=enable_correction_cycles,
            max_concurrent_validations=max_concurrent_validations,
            validation_timeout_seconds=validation_timeout_seconds,
            max_correction_iterations=max_correction_iterations,
            correction_timeout_seconds=correction_timeout_seconds
        )
    
    return _reviewer_agent_integration


async def initialize_reviewer_agent():
    """Initialize the global Reviewer Agent instance (async)."""
    integration = get_reviewer_agent_integration()
    await integration.start()


async def shutdown_reviewer_agent():
    """Shutdown the global Reviewer Agent instance (async)."""
    global _reviewer_agent_integration
    if _reviewer_agent_integration:
        await _reviewer_agent_integration.stop()
        _reviewer_agent_integration = None
