"""
Cobol Code Refiner Service
Iteratively reviews and refines converted Java code that originated from COBOL.
Mirrors the architecture of backend_engine/services/code_refinement_service.py but tailored for Java.
"""
from __future__ import annotations
import logging

import json
import time
import sys
import re
from pathlib import Path
from typing import Dict, Any, Optional, List

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from config.config_loader import get_config
from utils.system_logging import SystemLogger


class CobolCodeRefinerService:
    """Service for analyzing and refining converted Java code through iterative improvements."""

    def __init__(self, llm_client=None, enable_quality_evaluation=True):
        self.llm = get_llm(llm_client=llm_client)
        self.alt_llm = get_llm(fast=True)  # Fast client for quick analysis
        self.iteration_history: List[Dict[str, Any]] = []
        self.logger = SystemLogger("services.cobol_code_refinement_service")
        
        # Initialize quality evaluator if enabled
        self.quality_evaluator = None
        if enable_quality_evaluation:
            try:
                from .conversion_quality_evaluator import ConversionQualityEvaluator
                self.quality_evaluator = ConversionQualityEvaluator()
                self.logger.info("Quality evaluator initialized")
            except Exception as e:
                self.logger.warning(f"Failed to initialize quality evaluator: {e}")
                self.quality_evaluator = None

    def analyze_java_code_with_gpt4(self, code: str, extra_context: str = "") -> Dict[str, Any]:
        """Fast analysis using GPT-4 (optimized for speed and cost)."""
        # Use shorter, more focused prompt for GPT-4
        numbered_code = "\n".join(f"{idx+1:04d}: {line}" for idx, line in enumerate(code.splitlines()))
        system_prompt = "You are a Java code reviewer. Return STRICT JSON only. Focus on critical issues."
        user_prompt = f"""
Analyze this Java code for CRITICAL issues only. Return JSON:
{{
  "issues": [
    {{
      "lines": [<int>],
      "category": "runtime_error|logic_bug",
      "severity": "error|warning", 
      "problem": "<brief description>",
      "fix": "<brief fix>"
    }}
  ],
  "summary": {{"issue_count": <int>}}
}}

{extra_context}

CODE:
{numbered_code}
"""
        
        from langchain_core.messages import HumanMessage, SystemMessage
        messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
        
        try:
            # Use GPT-4 (alt_llm) for faster analysis
            response = self.alt_llm.invoke(messages)
            raw = response.content if hasattr(response, 'content') else str(response)
            
            # Parse JSON response
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0]
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0]
            
            try:
                result = json.loads(raw.strip())
                return result
            except json.JSONDecodeError:
                self.logger.warning("Failed to parse GPT-4 analysis JSON, returning empty result")
                return {"issues": [], "summary": {"issue_count": 0}}
                
        except Exception as e:
            self.logger.error(f"GPT-4 analysis failed: {e}")
            return {"issues": [], "summary": {"issue_count": 0}}

    def analyze_java_code_with_llm(self, code: str, extra_context: str = "") -> Dict[str, Any]:
        """Ask the LLM to review Java code and return JSON issues summary."""
        numbered_code = "\n".join(f"{idx+1:04d}: {line}" for idx, line in enumerate(code.splitlines()))
        system_prompt = (
            "You are a senior Java reviewer. Return STRICT JSON only. "
            "No prose, no markdown."
        )
        user_prompt = f"""
Analyze the following Java code that was generated from COBOL.
Return JSON with the schema:
{{
  "issues": [
    {{
      "lines": [<int>, ...],
      "category": "runtime_error|logic_bug|maintainability|style",
      "severity": "error|warning|info",
      "problem": "<ONE sentence>",
      "fix": "<ONE sentence>",
      "code_snippet": "<short snippet>"
    }}
  ],
  "summary": {{"issue_count": <int>}}
}}

Guidelines:
- Flag COBOL-specific anti-patterns that were carried into Java (e.g., GO TO style control flow, global mutable state).
- Detect missing resource management (IO streams, files).
- Highlight improper data type translations (PIC clauses -> wrong Java types).
- Prefer Java best practices (logging, exceptions, immutability, naming conventions).
- If no issues, return {{"issues": [], "summary": {{"issue_count": 0}}}} exactly.

CODE (numbered):
{numbered_code}

EXTRA CONTEXT:
{extra_context}
"""
        from langchain_core.messages import HumanMessage, SystemMessage
        from utils.system_logging import log_system_event
        from utils.detailed_trace_logging import add_file_to_details
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        # Save prompt for logging (if project_name available)
        prompt_path = None
        response_path = None
        if hasattr(self, '_current_project_name') and self._current_project_name:
            project_path = Path(self._current_project_dir) if hasattr(self, '_current_project_dir') else None
            if project_path:
                debug_dir = project_path / "debug"
                debug_dir.mkdir(parents=True, exist_ok=True)
                prompt_path = debug_dir / f"{self._current_project_name}_refinement_analysis_prompt.txt"
                prompt_path.write_text(f"SYSTEM:\n{system_prompt}\n\nUSER:\n{user_prompt}", encoding="utf-8")
        
        # Log LLM call
        log_system_event(
            component="services.refinement",
            event_type="LLM_CALL_STARTED",
            message="LLM call for code analysis (refinement)",
            metadata={
                "prompt_size_chars": len(user_prompt),
                "code_size": len(code),
                "prompt_path": str(prompt_path) if prompt_path else None,
            },
            file_details=[
                add_file_to_details(str(prompt_path), role="llm_prompt", include_content=True),
            ] if prompt_path else None,
        )
        
        llm_start_time = time.time()
        response = self.llm.invoke(messages)
        llm_time = time.time() - llm_start_time
        
        raw = response.content if hasattr(response, 'content') else str(response)
        raw = raw.strip()
        
        # Save response for logging
        if prompt_path:
            response_path = prompt_path.parent / f"{self._current_project_name}_refinement_analysis_response.txt"
            response_path.write_text(raw, encoding="utf-8")
        
        # Log LLM response
        log_system_event(
            component="services.refinement",
            event_type="LLM_CALL_COMPLETED",
            message="LLM call completed for code analysis (refinement)",
            metadata={
                "llm_time": round(llm_time, 4),
                "response_size_chars": len(raw),
                "response_path": str(response_path) if response_path else None,
            },
            file_details=[
                add_file_to_details(str(response_path), role="llm_response", include_content=True),
            ] if response_path else None,
        )
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            # fallback: try removing code fences if any
            cleaned = raw
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1]
            if cleaned.endswith("```"):
                cleaned = cleaned.rsplit("\n", 1)[0]
            try:
                return json.loads(cleaned)
            except Exception:
                return {"issues": [], "summary": {"issue_count": 0}, "raw": raw}

    def refine_java_code_iteration(
        self,
        java_code: str,
        analysis: Dict[str, Any],
        iteration: int,
        project_name: Optional[str] = None,
        extra_context: str = "",
    ) -> Dict[str, Any]:
        """Run a single refinement iteration based on issue analysis."""
        issues_json = json.dumps(analysis.get("issues", []), indent=2)
        system_prompt = (
            "You are an expert Java engineer. Improve the given class while preserving behaviour. "
            "Always return the full updated Java code, no explanations."
        )
        user_prompt = f"""
We are refining Java code that was converted from COBOL.
Address the issues listed below. Keep structure modular and idiomatic.

ISSUES JSON:
{issues_json}

EXTRA CONTEXT:
{extra_context}

CODE:
{java_code}
"""
        from langchain_core.messages import HumanMessage, SystemMessage
        from utils.system_logging import log_system_event
        from utils.detailed_trace_logging import add_file_to_details
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        # Save prompt for logging
        prompt_path = None
        response_path = None
        if hasattr(self, '_current_project_name') and self._current_project_name:
            project_path = Path(self._current_project_dir) if hasattr(self, '_current_project_dir') else None
            if project_path:
                debug_dir = project_path / "debug"
                debug_dir.mkdir(parents=True, exist_ok=True)
                prompt_path = debug_dir / f"{self._current_project_name}_refinement_iteration_{iteration}_prompt.txt"
                prompt_path.write_text(f"SYSTEM:\n{system_prompt}\n\nUSER:\n{user_prompt}", encoding="utf-8")
        
        # Log LLM call
        log_system_event(
            component="services.refinement",
            event_type="LLM_CALL_STARTED",
            message=f"LLM call for code refinement iteration {iteration}",
            metadata={
                "iteration": iteration,
                "project_name": getattr(self, '_current_project_name', None),
                "prompt_size_chars": len(user_prompt),
                "java_code_size": len(java_code),
                "prompt_path": str(prompt_path) if prompt_path else None,
            },
            file_details=[
                add_file_to_details(str(prompt_path), role="llm_prompt", include_content=True),
            ] if prompt_path else None,
        )
        
        llm_start_time = time.time()
        response = self.alt_llm.invoke(messages)
        llm_time = time.time() - llm_start_time
        
        refined_code = response.content if hasattr(response, 'content') else str(response)
        refined_code_raw = refined_code.strip()
        
        if refined_code_raw.startswith("```java"):
            refined_code_raw = refined_code_raw[7:]
        if refined_code_raw.endswith("```"):
            refined_code_raw = refined_code_raw[:-3]
        refined_code = refined_code_raw.strip()
        
        # Save response for logging
        if prompt_path:
            response_path = prompt_path.parent / f"{self._current_project_name}_refinement_iteration_{iteration}_response.txt"
            response_path.write_text(refined_code_raw, encoding="utf-8")
        
        # Log LLM response
        log_system_event(
            component="services.refinement",
            event_type="LLM_CALL_COMPLETED",
            message=f"LLM call completed for code refinement iteration {iteration}",
            metadata={
                "iteration": iteration,
                "project_name": getattr(self, '_current_project_name', None),
                "llm_time": round(llm_time, 4),
                "response_size_chars": len(refined_code),
                "response_path": str(response_path) if response_path else None,
            },
            file_details=[
                add_file_to_details(str(response_path), role="llm_response", include_content=True),
            ] if response_path else None,
        )

        iteration_record = {
            "iteration": iteration,
            "issues": analysis,
            "refined_code": refined_code,
            "timestamp": time.time(),
        }
        self.iteration_history.append(iteration_record)
        return iteration_record

    def analyze_java_code_comprehensive(self, code: str, extra_context: str = "") -> Dict[str, Any]:
        """Comprehensive analysis using GPT-5 (use sparingly for complex cases)."""
        return self.analyze_java_code_with_llm(code, extra_context)

    def _batch_analyze_small_files(self, small_files: Dict[str, str], extra_context: str = "") -> Dict[str, Dict[str, Any]]:
        """Batch analyze multiple small files in a single LLM call."""
        if len(small_files) <= 1:
            return {}
        
        # Combine files into single analysis request
        combined_prompt = "Analyze these Java files for critical issues. Return JSON with file-specific results:\n\n"
        
        for file_path, code in small_files.items():
            numbered_code = "\n".join(f"{idx+1:04d}: {line}" for idx, line in enumerate(code.splitlines()))
            combined_prompt += f"FILE: {file_path}\n{numbered_code}\n\n"
        
        combined_prompt += """
Return JSON format:
{
  "files": {
    "file_path_1": {
      "issues": [...],
      "summary": {"issue_count": <int>}
    },
    "file_path_2": {
      "issues": [...], 
      "summary": {"issue_count": <int>}
    }
  }
}
"""
        
        from langchain_core.messages import HumanMessage, SystemMessage
        messages = [
            SystemMessage(content="You are a Java code reviewer. Return STRICT JSON only."),
            HumanMessage(content=combined_prompt)
        ]
        
        try:
            response = self.alt_llm.invoke(messages)
            raw = response.content if hasattr(response, 'content') else str(response)
            
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0]
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0]
            
            result = json.loads(raw.strip())
            return result.get("files", {})
            
        except Exception as e:
            self.logger.warning(f"Batch analysis failed: {e}, falling back to individual analysis")
            return {}

    def run_refinement_pipeline(
        self,
        java_code: Optional[str] = None,
        java_files: Optional[Dict[str, str]] = None,
        project_dir: str = None,
        project_name: str = None,
        iterations: int = None,
        extra_context: str = "",
        blueprint: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Run iterative refinement and persist artefacts.
        
        Args:
            java_code: Single Java code string (legacy support)
            java_files: Dictionary mapping file paths to Java source code (preferred)
            project_dir: Project directory path
            project_name: Project name
            iterations: Number of refinement iterations
            extra_context: Additional context for refinement
            blueprint: Optional blueprint for pom.xml generation
            
        Returns:
            Dictionary with refinement results
        """
        iterations = iterations or get_config('refinement.defaults.iterations', 2)
        project_path = Path(project_dir)
        refinement_root = project_path / "refinement"
        refinement_root.mkdir(parents=True, exist_ok=True)
        java_code_root = refinement_root / "java_code"
        artefact_dir = refinement_root
        
        # Store project info for logging
        self._current_project_name = project_name
        self._current_project_dir = project_dir

        # Always use Maven structure for refined code
        # Convert single file to dict format if needed
        if java_files is None:
            if java_code is None:
                raise ValueError("Either java_code or java_files must be provided")
            # Convert single file to Maven structure: use project name as class name
            # Default package: com.company.cobol
            default_package = "com.company.cobol"
            class_name = project_name.replace(" ", "").replace("-", "").replace("_", "") if project_name else "RefinedCode"
            # Capitalize first letter for class name
            class_name = class_name[0].upper() + class_name[1:] if class_name else "RefinedCode"
            file_path = f"{default_package.replace('.', '/')}/{class_name}.java"
            java_files = {file_path: java_code}
            self.logger.info(f"Refinement: Converted single file to Maven structure: {file_path}")
        else:
            self.logger.info(f"Refinement: Using Maven structure mode ({len(java_files)} files)")
            sample_paths = list(java_files.keys())[:3]
            self.logger.debug(f"Sample file paths: {sample_paths}")

        # OPTIMIZATION 4: Batch analysis for multiple small files
        refined_files: Dict[str, str] = {}
        all_iteration_history: List[Dict[str, Any]] = []
        
        # Check if we can batch analyze small files
        small_files = {path: code for path, code in java_files.items() if len(code.splitlines()) < 100}
        large_files = {path: code for path, code in java_files.items() if len(code.splitlines()) >= 100}
        
        if len(small_files) > 1:
            self.logger.info(f"Batch analyzing {len(small_files)} small files for efficiency")
            batch_analysis = self._batch_analyze_small_files(small_files, extra_context)
        else:
            batch_analysis = {}
        
        # Process all files (small and large)
        all_files_to_process = {**small_files, **large_files}
        
        for file_path, code in all_files_to_process.items():
            self.iteration_history = []  # Reset for each file
            current_code = code
            
            # OPTIMIZATION 1: Use batch analysis result if available
            if file_path in batch_analysis:
                analysis = batch_analysis[file_path]
                self.logger.info(f"Using batch analysis result for {file_path}")
            else:
                # Smart initial analysis for individual files
                # Use GPT-4 for initial scan, GPT-5 only if complex issues found
                analysis = self.analyze_java_code_with_gpt4(current_code, extra_context)
                
                # If many critical issues found, use comprehensive GPT-5 analysis
                issue_count = analysis.get("summary", {}).get("issue_count", 0)
                critical_issues = len([i for i in analysis.get("issues", []) if i.get("severity") == "error"])
                
                if critical_issues > 3 or issue_count > 8:
                    self.logger.info(f"Complex issues detected ({critical_issues} critical, {issue_count} total), using GPT-5 analysis")
                    analysis = self.analyze_java_code_comprehensive(current_code, extra_context)
            
            # OPTIMIZATION 2: Track if code actually changed to avoid unnecessary re-analysis
            code_changed = True
            
            for iteration in range(1, iterations + 1):
                if analysis.get("summary", {}).get("issue_count", 0) == 0:
                    self.logger.info(f"No issues found for {file_path}, stopping refinement")
                    break
                
                # Store previous code to detect changes
                previous_code = current_code
                
                result = self.refine_java_code_iteration(
                    current_code,
                    analysis,
                    iteration,
                    project_name,
                    extra_context,
                )
                current_code = result["refined_code"]
                
                # OPTIMIZATION 3: Only re-analyze if code actually changed and not on final iteration
                code_changed = current_code.strip() != previous_code.strip()
                is_final_iteration = iteration == iterations
                
                if code_changed and not is_final_iteration:
                    # Use GPT-4 for intermediate analysis (faster)
                    analysis = self.analyze_java_code_with_gpt4(current_code, extra_context)
                elif not code_changed:
                    self.logger.info(f"Code unchanged in iteration {iteration} for {file_path}, stopping refinement")
                    break
                else:
                    # Final iteration - skip analysis since we're done
                    analysis = {"issues": [], "summary": {"issue_count": 0}}
            
            refined_files[file_path] = current_code
            all_iteration_history.extend(self.iteration_history)

        # Post-refinement sanitization: Preserve our code generator fixes
        refined_files = self._sanitize_refined_code(refined_files, java_files)
        
        # Post-refinement field discovery: Ensure domain classes have all referenced fields
        if blueprint:
            refined_files = self._ensure_domain_fields_after_refinement(refined_files, blueprint)

        # Always save files in Maven structure: refinement/java_code/src/main/java/...
        saved_files = []
        java_code_dir = java_code_root / "src" / "main" / "java"
        java_code_dir.mkdir(parents=True, exist_ok=True)
        self.logger.info(f"Saving {len(refined_files)} refined Java files to Maven structure: {java_code_dir}")
        
        for file_path, code in refined_files.items():
            # Normalize file path: remove src/main/java prefix if present
            file_path_str = str(file_path) if isinstance(file_path, Path) else file_path
            normalized_path = file_path_str.replace("\\", "/")
            
            # Remove src/main/java prefix if present
            patterns_to_remove = [
                r"^src/main/java/",
                r"^src\\main\\java\\",
                r"^src/main/java$",
                r"^src\\main\\java$"
            ]
            for pattern in patterns_to_remove:
                normalized_path = re.sub(pattern, "", normalized_path, flags=re.IGNORECASE)
            
            normalized_path = normalized_path.lstrip("/\\")
            
            if not normalized_path:
                self.logger.warning(f"Skipping file with empty normalized path: {file_path_str}")
                continue
            
            full_path = java_code_dir / normalized_path
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(code, encoding="utf-8")
            saved_files.append(str(full_path))
            self.logger.debug(f"Saved refined file: {full_path} (original path: {file_path_str})")
        
        self.logger.info(f"Successfully saved {len(saved_files)} refined Java files in Maven structure")
        
        # Always generate pom.xml if blueprint is provided
        if blueprint:
            try:
                from modules.generation.services.code_generator_service import CodeGeneratorService
                generator_service = CodeGeneratorService()
                pom_path = generator_service._generate_and_save_pom_xml(
                    output_dir=java_code_root,
                    project_name=project_name,
                    blueprint=blueprint
                )
                if pom_path:
                    saved_files.append(str(pom_path))
                    self.logger.info(f"Generated pom.xml at: {pom_path}")
            except Exception as e:
                self.logger.warning(f"Failed to generate pom.xml: {e}", exc_info=True)
        else:
            self.logger.info("No blueprint provided, skipping pom.xml generation")

        # Save metadata files
        artefacts = {
            "final_files": refined_files,
            "iteration_history": all_iteration_history,
            "iterations": len(all_iteration_history),
            "saved_files": saved_files,
            "use_maven_structure": True,  # Always using Maven structure now
            "java_code_dir": str(java_code_dir),
        }

        (refinement_root / f"{project_name}_refinement_history.json").write_text(
            json.dumps(all_iteration_history, indent=2),
            encoding="utf-8",
        )
        (refinement_root / f"{project_name}_refinement_summary.json").write_text(
            json.dumps(artefacts, indent=2),
            encoding="utf-8",
        )
        
        # NEW: Generate quality evaluation report
        if self.quality_evaluator:
            try:
                self.logger.info("Generating quality evaluation report...")
                
                # Get original COBOL source
                cobol_source = self._get_original_cobol_source(project_dir)
                
                # Get analytics results if available
                analytics_results = self._get_analytics_results(project_dir)
                
                # Run quality evaluation
                evaluation_results = self.quality_evaluator.evaluate_conversion(
                    project_name=project_name,
                    project_dir=project_dir,
                    cobol_source=cobol_source,
                    java_files=refined_files,
                    refinement_history=all_iteration_history,
                    analytics_results=analytics_results
                )
                
                # Generate and save report
                report_path = refinement_root / f"{project_name}_quality_evaluation_report.md"
                self.quality_evaluator.generate_report(evaluation_results, str(report_path))
                
                # Add quality evaluation to artifacts
                artefacts["quality_evaluation"] = {
                    "report_path": str(report_path),
                    "json_path": str(report_path.with_suffix('.json')),
                    "overall_score": evaluation_results["overall_score"],
                    "overall_grade": evaluation_results["overall_grade"],
                    "critical_issues": evaluation_results["summary"]["critical_issues"],
                    "total_issues": evaluation_results["summary"]["total_issues"],
                    "evaluation_date": evaluation_results["evaluation_date"],
                    "scores": evaluation_results["scores"],
                    "deployment_ready": evaluation_results["summary"]["critical_issues"] == 0
                }
                
                self.logger.info(f"Quality evaluation completed: {evaluation_results['overall_score']:.1f}/100 (Grade: {evaluation_results['overall_grade']})")
                self.logger.info(f"Critical Issues: {evaluation_results['summary']['critical_issues']}, Total Issues: {evaluation_results['summary']['total_issues']}")
                
            except Exception as e:
                self.logger.warning(f"Quality evaluation failed: {e}")
                # Add error info to artifacts but don't fail the pipeline
                artefacts["quality_evaluation"] = {
                    "error": str(e),
                    "report_generated": False
                }
        else:
            self.logger.info("Quality evaluator not available, skipping quality evaluation")
        
        return artefacts

    def chat_modify_code(
        self,
        java_code: str,
        user_message: str,
        code_context: Optional[Dict[str, Any]] = None,
        project_name: Optional[str] = None,
        project_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Modify Java code based on user's chat message.
        Supports fixing, enhancing, or modifying code based on natural language instructions.
        """
        from langchain_core.messages import HumanMessage, SystemMessage
        from utils.system_logging import log_system_event
        from utils.detailed_trace_logging import add_file_to_details
        
        # Build full code with line numbers for better context
        code_lines = java_code.split('\n')
        numbered_code_lines = [f"{i+1:4d}: {line}" for i, line in enumerate(code_lines)]
        numbered_code = '\n'.join(numbered_code_lines)
        
        # Build context information with highlighted selected lines
        context_info = ""
        selected_lines_set = set()
        if code_context:
            selected_lines = code_context.get("lines", [])
            selected_code = code_context.get("code", "")
            line_range = code_context.get("lineRange", "")
            selected_lines_set = set(selected_lines)
            
            if selected_lines:
                # Create highlighted version of full code with selected lines marked
                highlighted_code_lines = []
                for i, line in enumerate(code_lines, start=1):
                    marker = ">>> " if i in selected_lines_set else "    "
                    highlighted_code_lines.append(f"{marker}{i:4d}: {line}")
                highlighted_code = '\n'.join(highlighted_code_lines)
                
                context_info = f"""
SELECTED CODE CONTEXT:
The user has selected {line_range}. The lines marked with ">>>" below are the selected lines:

{highlighted_code}

Please focus your modifications on the marked lines (>>>), but ensure the entire code remains consistent and functional.
"""
        
        system_prompt = (
            "You are an expert Java engineer helping to improve code converted from COBOL. "
            "When the user asks you to fix, enhance, or modify code, provide: "
            "1. A clear explanation of what you changed and why"
            "2. The complete updated Java code (return the FULL code, not just changes)"
            "3. If no code changes are needed, explain why"
            "\n"
            "Always return your response in this format:\n"
            "EXPLANATION:\n"
            "[Your explanation here]\n"
            "\n"
            "CODE:\n"
            "[Complete updated Java code here]\n"
            "\n"
            "If you cannot make the requested changes or need clarification, explain why in the EXPLANATION section "
            "and return the original code in the CODE section."
        )
        
        # Build user prompt with full numbered code
        if context_info:
            # If there's selected context, show both the highlighted version and full code
            user_prompt = f"""
The user has requested the following modification to the Java code:

USER REQUEST: {user_message}
{context_info}

FULL JAVA CODE (with line numbers for reference):
{numbered_code}

Please analyze the request and provide the updated code if applicable.
"""
        else:
            # No selection, just show full code
            user_prompt = f"""
The user has requested the following modification to the Java code:

USER REQUEST: {user_message}

CURRENT JAVA CODE (with line numbers):
{numbered_code}

Please analyze the request and provide the updated code if applicable.
"""
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        # Store project info for logging
        if project_name:
            self._current_project_name = project_name
        if project_dir:
            self._current_project_dir = project_dir
        
        # Save prompt for logging
        prompt_path = None
        response_path = None
        if project_name and project_dir:
            project_path = Path(project_dir)
            debug_dir = project_path / "debug"
            debug_dir.mkdir(parents=True, exist_ok=True)
            timestamp = int(time.time())
            prompt_path = debug_dir / f"{project_name}_chat_{timestamp}_prompt.txt"
            prompt_path.write_text(f"SYSTEM:\n{system_prompt}\n\nUSER:\n{user_prompt}", encoding="utf-8")
        
        # Log LLM call
        log_system_event(
            component="service.refinement",
            event_type="CHAT_MODIFY_CODE",
            message="Chat-based code modification initiated",
            metadata={
                "project_name": project_name,
                "has_code_context": code_context is not None,
                "selected_lines": code_context.get("lines", []) if code_context else [],
                "prompt_path": str(prompt_path) if prompt_path else None,
            },
            file_details=[
                add_file_to_details(str(prompt_path), role="llm_prompt", include_content=True),
            ] if prompt_path else None,
        )
        
        try:
            start_time = time.time()
            response = self.llm.invoke(messages)
            processing_time = time.time() - start_time
            
            response_text = response.content if hasattr(response, 'content') else str(response)
            
            # Save response for logging
            if prompt_path:
                response_path = prompt_path.parent / f"{project_name}_chat_{timestamp}_response.txt"
                response_path.write_text(response_text, encoding="utf-8")
            
            # Parse response
            explanation = ""
            updated_code = java_code  # Default to original code
            
            if "EXPLANATION:" in response_text and "CODE:" in response_text:
                parts = response_text.split("CODE:")
                if len(parts) == 2:
                    explanation = parts[0].replace("EXPLANATION:", "").strip()
                    code_part = parts[1].strip()
                    # Extract code (remove markdown code blocks if present)
                    if code_part.startswith("```"):
                        # Remove markdown code block markers
                        lines = code_part.split("\n")
                        if lines[0].startswith("```"):
                            lines = lines[1:]
                        if lines[-1].strip() == "```":
                            lines = lines[:-1]
                        updated_code = "\n".join(lines)
                    else:
                        updated_code = code_part
            elif "CODE:" in response_text:
                # Just code provided
                code_part = response_text.split("CODE:")[1].strip()
                if code_part.startswith("```"):
                    lines = code_part.split("\n")[1:]
                    if lines[-1].strip() == "```":
                        lines = lines[:-1]
                    updated_code = "\n".join(lines)
                else:
                    updated_code = code_part
                explanation = "Code updated as requested."
            else:
                # No code block found, treat entire response as explanation
                explanation = response_text
                updated_code = java_code  # Keep original code
            
            log_system_event(
                component="service.refinement",
                event_type="CHAT_MODIFY_CODE_COMPLETED",
                message="Chat-based code modification completed",
                metadata={
                    "project_name": project_name,
                    "processing_time": round(processing_time, 4),
                    "code_updated": updated_code != java_code,
                    "response_path": str(response_path) if response_path else None,
                },
                file_details=[
                    add_file_to_details(str(response_path), role="llm_response", include_content=True),
                ] if response_path else None,
            )
            
            return {
                "success": True,
                "response": explanation,
                "updated_code": updated_code,
                "code_changed": updated_code != java_code,
                "processing_time": processing_time,
            }
            
        except Exception as e:
            log_system_event(
                component="service.refinement",
                event_type="CHAT_MODIFY_CODE_FAILED",
                message="Chat-based code modification failed",
                metadata={
                    "project_name": project_name,
                    "error": str(e),
                },
                level=logging.ERROR,
            )
            return {
                "success": False,
                "response": f"Error processing your request: {str(e)}",
                "updated_code": java_code,
                "code_changed": False,
                "error": str(e),
            }
    
    def _sanitize_refined_code(
        self, 
        refined_files: Dict[str, str], 
        original_files: Dict[str, str]
    ) -> Dict[str, str]:
        """
        Post-refinement sanitization to preserve code generator fixes.
        
        The LLM refinement may change class names, method signatures, and types.
        This method restores them to match the original generated code.
        """
        sanitized = {}
        
        for file_path, refined_code in refined_files.items():
            original_code = original_files.get(file_path, "")
            sanitized_code = refined_code
            
            # Fix 1: Preserve DAO class names (WorkingStorageDAO -> WorkingStorageDao)
            # Extract expected class name from file path (e.g., .../dao/WorkingStorageDao.java -> WorkingStorageDao)
            file_path_str = str(file_path).replace("\\", "/")
            if "/dao/" in file_path_str.lower():
                file_name = Path(file_path_str).stem  # e.g., "WorkingStorageDao"
                expected_class_name = file_name
                
                # Fix if refinement changed class name
                sanitized_code = re.sub(
                    r'public\s+class\s+(\w+DAO)\s*{',
                    f'public class {expected_class_name} {{',
                    sanitized_code,
                    flags=re.IGNORECASE
                )
                # Also fix references in imports and variable declarations
                sanitized_code = re.sub(
                    rf'\b{re.escape(file_name.replace("Dao", "DAO"))}\b',
                    expected_class_name,
                    sanitized_code,
                    flags=re.IGNORECASE
                )
            
            # Fix 2: Preserve domain class names (WorkingStorageData -> WorkingStorage)
            # Extract expected class name from file path
            if "/domain/" in file_path_str.lower():
                file_name = Path(file_path_str).stem  # e.g., "WorkingStorage" or "WorkingStorageData"
                # Remove "Data" suffix if present
                expected_domain_name = re.sub(r'Data$', '', file_name)
                
                # Fix if refinement added "Data" suffix
                sanitized_code = re.sub(
                    rf'public\s+class\s+{re.escape(expected_domain_name)}Data\s+implements',
                    f'public class {expected_domain_name} implements',
                    sanitized_code
                )
                # Fix references in imports and method signatures
                sanitized_code = re.sub(
                    rf'\b{re.escape(expected_domain_name)}Data\b',
                    expected_domain_name,
                    sanitized_code
                )
            
            # Fix 3: Preserve DAO method signatures (hasNext/next without parameters)
            # For DAO files, ensure hasNext/next use instance variables
            if "/dao/" in file_path_str.lower():
                # Ensure instance variables exist
                if 'private' not in sanitized_code or 'recordIterator' not in sanitized_code:
                    # Add instance variables before first method
                    first_method = re.search(r'(\s+public\s+\w+.*?\{)', sanitized_code)
                    if first_method:
                        instance_vars = """
    // File Reading Support Methods (for sequential record processing)
    private java.util.Iterator<byte[]> recordIterator = null;
    private java.util.List<byte[]> recordBuffer = new java.util.ArrayList<>();
"""
                        sanitized_code = sanitized_code[:first_method.start()] + instance_vars + sanitized_code[first_method.start():]
                
                # Fix hasNext() signature and body
                sanitized_code = re.sub(
                    r'public\s+boolean\s+hasNext\s*\([^)]*\)\s*{',
                    'public boolean hasNext() {',
                    sanitized_code
                )
                # Ensure method body uses instance variable
                if 'public boolean hasNext()' in sanitized_code:
                    sanitized_code = re.sub(
                        r'(public\s+boolean\s+hasNext\(\)\s*\{[^}]*?)return\s+recordIterator\s*!=\s*null',
                        r'\1return this.recordIterator != null',
                        sanitized_code,
                        flags=re.DOTALL
                    )
                    sanitized_code = re.sub(
                        r'(public\s+boolean\s+hasNext\(\)\s*\{[^}]*?)recordIterator\.hasNext\(\)',
                        r'\1this.recordIterator.hasNext()',
                        sanitized_code,
                        flags=re.DOTALL
                    )
                
                # Fix next() signature and body
                sanitized_code = re.sub(
                    r'public\s+byte\[\]\s+next\s*\([^)]*\)\s*{',
                    'public byte[] next() {',
                    sanitized_code
                )
                # Ensure method body uses instance variable
                if 'public byte[] next()' in sanitized_code:
                    sanitized_code = re.sub(
                        r'(public\s+byte\[\]\s+next\(\)\s*\{[^}]*?)if\s*\(\s*recordIterator\s*==\s*null',
                        r'\1if (this.recordIterator == null',
                        sanitized_code,
                        flags=re.DOTALL
                    )
                    sanitized_code = re.sub(
                        r'(public\s+byte\[\]\s+next\(\)\s*\{[^}]*?)recordIterator\.hasNext\(\)',
                        r'\1this.recordIterator.hasNext()',
                        sanitized_code,
                        flags=re.DOTALL
                    )
                    sanitized_code = re.sub(
                        r'(public\s+byte\[\]\s+next\(\)\s*\{[^}]*?)byte\[\]\s+nextRecord\s*=\s*recordIterator\.next\(\)',
                        r'\1byte[] nextRecord = this.recordIterator.next()',
                        sanitized_code,
                        flags=re.DOTALL
                    )
            
            # Fix 4: Preserve COBOL flag types (String, not boolean)
            # COBOL flags are typically used with "Y"/"N" patterns, so they should be String
            # Check if service code uses String patterns with these fields
            service_files = {k: v for k, v in refined_files.items() if '/service/' in k.lower()}
            flag_fields = set()
            
            # Find flag fields by checking service code for "Y"/"N" patterns
            for service_code in service_files.values():
                # Pattern: context.setXxx("Y") or "Y".equals(context.getXxx())
                flag_matches = re.findall(r'set(\w+Flag|\w+Eof)\("Y"|"N"\)|"Y"\.equals\(context\.get(\w+Flag|\w+Eof)\(\)\)', service_code)
                for match in flag_matches:
                    field_name = match[0] or match[1]
                    if field_name:
                        flag_fields.add(field_name[0].lower() + field_name[1:])  # Convert to camelCase
            
            # Fix boolean flags that should be String
            for flag_field in flag_fields:
                camel_flag = flag_field
                pascal_flag = flag_field[0].upper() + flag_field[1:] if flag_field else ""
                
                # Fix field declaration
                sanitized_code = re.sub(
                    rf'private\s+boolean\s+{re.escape(camel_flag)}\s*;',
                    f'private String {camel_flag};',
                    sanitized_code
                )
                
                # Fix getter (isXxx -> getXxx for String)
                sanitized_code = re.sub(
                    rf'public\s+boolean\s+is{re.escape(pascal_flag)}\s*\(\s*\)\s*{{',
                    f'public String get{pascal_flag}() {{',
                    sanitized_code
                )
                
                # Fix setter signature
                def fix_flag_setter(match):
                    return f'public void set{pascal_flag}(String {camel_flag})'
                
                sanitized_code = re.sub(
                    rf'public\s+void\s+set{re.escape(pascal_flag)}\s*\(\s*boolean\s+\w+\s*\)\s*{{',
                    fix_flag_setter,
                    sanitized_code
                )
            
            sanitized[file_path] = sanitized_code
        
        return sanitized
    
    def _ensure_domain_fields_after_refinement(
        self,
        refined_files: Dict[str, str],
        blueprint: Dict[str, Any]
    ) -> Dict[str, str]:
        """
        Re-run field discovery after refinement to ensure domain classes have all fields
        referenced by service methods.
        """
        try:
            from core.java_code_generator import JavaCodeGenerator
            from llm_config import get_llm
            
            # Create a temporary JavaCodeGenerator instance for field discovery
            generator = JavaCodeGenerator(get_llm())
            
            # Load IR if available (we'll need to find it)
            ir_program = {}  # Will be populated if IR path is available
            
            # Use the same field discovery logic from JavaCodeGenerator
            refined_files = generator._ensure_domain_fields_exist(
                refined_files,
                ir_program,
                blueprint
            )
            
            self.logger.info("Field discovery completed after refinement")
        except Exception as e:
            self.logger.warning(f"Field discovery after refinement failed: {e}. Continuing without it.")
        
        return refined_files
    
    def _get_original_cobol_source(self, project_dir: str) -> str:
        """Get the original COBOL source code for quality evaluation"""
        try:
            project_path = Path(project_dir)
            
            # Look for COBOL source in common locations
            cobol_paths = [
                project_path / "cobol_source.cbl",
                project_path / "source.cbl",
                project_path / "input.cbl",
                project_path / "original.cbl"
            ]
            
            # Also check for any .cbl files in the project directory
            for cbl_file in project_path.glob("*.cbl"):
                cobol_paths.append(cbl_file)
            
            # Also check for any .cob files
            for cob_file in project_path.glob("*.cob"):
                cobol_paths.append(cob_file)
            
            for cobol_path in cobol_paths:
                if cobol_path.exists():
                    self.logger.info(f"Found COBOL source: {cobol_path}")
                    return cobol_path.read_text(encoding="utf-8")
            
            # If no COBOL file found, check if there's COBOL content in conversion artifacts
            conversion_dir = project_path / "conversion"
            if conversion_dir.exists():
                for cobol_file in conversion_dir.glob("**/*.cbl"):
                    self.logger.info(f"Found COBOL source in conversion dir: {cobol_file}")
                    return cobol_file.read_text(encoding="utf-8")
            
            self.logger.warning(f"No COBOL source found in {project_dir}")
            return ""
            
        except Exception as e:
            self.logger.warning(f"Failed to read COBOL source: {e}")
            return ""
    
    def _get_analytics_results(self, project_dir: str) -> Optional[Dict[str, Any]]:
        """Get analytics results if available for enhanced quality evaluation"""
        try:
            project_path = Path(project_dir)
            
            # Look for analytics results in common locations
            analytics_paths = [
                project_path / "analytics" / "analytics_results.json",
                project_path / "output" / "analytics_results.json",
                project_path / "analytics_results.json",
                project_path / "conversion" / "analytics_results.json"
            ]
            
            for analytics_path in analytics_paths:
                if analytics_path.exists():
                    self.logger.info(f"Found analytics results: {analytics_path}")
                    return json.loads(analytics_path.read_text(encoding="utf-8"))
            
            self.logger.debug(f"No analytics results found in {project_dir}")
            return None
            
        except Exception as e:
            self.logger.warning(f"Failed to read analytics results: {e}")
            return None
