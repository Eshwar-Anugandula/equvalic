"""
COBOL Program Summarizer using LangGraph
Uses Orchestrator and Summarizer agents to generate comprehensive program summaries
"""

from __future__ import annotations

import json
import re
import time
from typing import TypedDict, Annotated, Dict, Any, List, Optional, Tuple
from pathlib import Path
from datetime import datetime
import sys

from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from langchain_core.language_models.chat_models import BaseChatModel

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from utils.llm_observability import (
    generate_prompt_id, log_llm_call, log_llm_response, get_model_name
)
from core.ir_conversion import IRProgram, DependencyGraph
from core.ir_schemas import validate_program_summary, validate_blueprint
from core.java_design_agent import JavaDesignAgent
from core.java_code_generator import JavaCodeGenerator


# ============================================================================
# State Definition
# ============================================================================

class SummarizerState(TypedDict):
    """State for the summarizer workflow"""
    # Inputs
    ir_data: Dict[str, Any]  # IR.json content
    dependency_graph: Dict[str, Any]  # dependency_graph.json content
    ir_quality_report: Optional[Dict[str, Any]]  # ir_quality_report.json content (optional)
    cobol_code: str  # Original COBOL source code (minimal usage)
    conversion_id: Optional[str]  # Conversion ID for traceability
    
    # Intermediate state
    analysis_plan: Optional[str]  # Orchestrator's analysis plan
    program_name: str  # Extracted program name
    key_findings: List[str]  # Key findings from orchestrator
    complexity_level: Optional[str]  # Complexity assessment
    focus_areas: List[str]  # Focus areas for summarization
    
    # Outputs
    summary: Optional[Dict[str, Any]]  # Final summary
    blueprint: Optional[Dict[str, Any]]  # Java blueprint
    java_source_files: Optional[Dict[str, str]]  # Generated Java source files (path -> code)
    error: Optional[str]  # Error message if any


# ============================================================================
# Orchestrator Agent
# ============================================================================

class OrchestratorAgent:
    """Orchestrator agent that analyzes IR, dependency graph, and code structure"""
    
    def __init__(self, llm: BaseChatModel):
        self.llm = llm
    
    def analyze(self, state: SummarizerState) -> SummarizerState:
        """
        Analyze the program structure and create an analysis plan.
        
        Args:
            state: Current workflow state
            
        Returns:
            Updated state with analysis_plan and key_findings
        """
        ir_data = state.get("ir_data", {})
        dep_graph = state.get("dependency_graph", {})
        cobol_code = state.get("cobol_code", "")
        
        # Extract program name
        program_name = ir_data.get("program_name", "UNKNOWN")
        
        # Build orchestrator prompt
        system_prompt = """You are an expert COBOL program analyst and orchestrator. 
Your role is to analyze the Intermediate Representation (IR), dependency graph, and COBOL code 
to identify key aspects that should be summarized.

Analyze the provided data and create a structured analysis plan focusing on:
1. Program purpose and functionality
2. Data structures and their relationships
3. Control flow and program logic
4. I/O operations and file dependencies
5. Program dependencies (calls, files)
6. Key business logic patterns

Return a JSON object with:
{
    "analysis_plan": "<structured plan for summarization>",
    "key_findings": ["finding1", "finding2", ...],
    "complexity_level": "Low|Medium|High",
    "focus_areas": ["area1", "area2", ...]
}"""

        # Prepare context for orchestrator
        ir_summary = self._summarize_ir(ir_data)
        dep_summary = self._summarize_dependency_graph(dep_graph)
        
        # Conditional COBOL inclusion: only when IR is incomplete
        from core.ir_pruner import ir_confidence_score
        confidence = ir_confidence_score(ir_data)
        
        if confidence < 0.6:
            code_summary = self._summarize_code(cobol_code)
            cobol_section = f"\nCOBOL CODE (IR confidence low — {confidence:.0%}, including source for context):\n{code_summary[:2000]}"
        else:
            cobol_section = f"\n(IR confidence {confidence:.0%} — COBOL source omitted to save tokens)"
        
        user_prompt = f"""Analyze the following COBOL program information:

PROGRAM NAME: {program_name}

INTERMEDIATE REPRESENTATION (IR):
{ir_summary}

DEPENDENCY GRAPH:
{dep_summary}
{cobol_section}

Create an analysis plan and identify key findings for summarization.
Return only valid JSON."""

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        try:
            response = self.llm.invoke(messages)
            raw = response.content if hasattr(response, 'content') else str(response)
            raw = raw.strip()
            
            # Parse JSON response
            if raw.startswith("```json"):
                raw = raw.split("```json", 1)[1].split("```", 1)[0].strip()
            elif raw.startswith("```"):
                raw = raw.split("```", 1)[1].rsplit("```", 1)[0].strip()
            
            analysis_result = json.loads(raw)
            
            state["analysis_plan"] = analysis_result.get("analysis_plan", "")
            state["key_findings"] = analysis_result.get("key_findings", [])
            state["program_name"] = program_name
            state["complexity_level"] = analysis_result.get("complexity_level", "Unknown")
            state["focus_areas"] = analysis_result.get("focus_areas", [])
            
        except Exception as e:
            state["error"] = f"Orchestrator analysis failed: {str(e)}"
            state["analysis_plan"] = "Basic analysis plan"
            state["key_findings"] = []
        
        return state
    
    def _summarize_ir(self, ir_data: Dict[str, Any]) -> str:
        """Create a comprehensive summary of IR data using enhanced service with intelligent truncation"""
        # Use enhanced IR summary service V2 with intelligent truncation for large IRs
        try:
            from services.enhanced_ir_summary_service_v2 import convert_ir_to_text_v2
            # Use 15K chars limit (≈3750 tokens), leaving plenty of room for LLM response
            return convert_ir_to_text_v2(ir_data, max_chars=15000)
        except Exception as e:
            # Fallback to V1 (no truncation)
            try:
                from services.enhanced_ir_summary_service import convert_ir_to_text
                return convert_ir_to_text(ir_data)
            except Exception as e2:
                # Final fallback to basic summary
                program_name = ir_data.get("program_name", "UNKNOWN")
                
                # Data model summary
                records = ir_data.get("data_model", {}).get("records", [])
                data_summary = f"Data Records: {len(records)}"
                if records:
                    data_summary += "\n  - " + "\n  - ".join([r.get("name", "unnamed") for r in records[:5]])
                
                # I/O summary
                files = ir_data.get("io", {}).get("files", [])
                io_summary = f"Files: {len(files)}"
                if files:
                    io_summary += "\n  - " + "\n  - ".join([f.get("name", "unnamed") for f in files[:5]])
                
                # Control flow summary
                control_flow = ir_data.get("control_flow", {})
                entry_point = control_flow.get("entry_point", "N/A")
                paragraphs = control_flow.get("paragraphs", [])
                cf_summary = f"Entry Point: {entry_point}\nParagraphs: {len(paragraphs)}"
                if paragraphs:
                    cf_summary += "\n  - " + "\n  - ".join([p.get("name", "unnamed") for p in paragraphs[:5]])
                
                return f"""Program: {program_name}
{data_summary}
{io_summary}
{cf_summary}"""
    
    def _summarize_dependency_graph(self, dep_graph: Dict[str, Any]) -> str:
        """Create a concise summary of dependency graph"""
        programs = dep_graph.get("programs", [])
        calls = dep_graph.get("calls", {})
        files = dep_graph.get("files", {})
        
        summary = f"Programs: {', '.join(programs)}"
        
        if calls:
            summary += f"\nProgram Calls: {len(calls)} program(s) make calls"
            for prog, called in calls.items():
                summary += f"\n  - {prog} calls: {', '.join(called)}"
        
        if files:
            summary += f"\nFile Dependencies: {len(files)} program(s) use files"
            for prog, file_list in files.items():
                summary += f"\n  - {prog} uses: {', '.join(file_list)}"
        
        return summary
    
    def _summarize_code(self, code: str) -> str:
        """Create a concise summary of COBOL code"""
        lines = code.split('\n')
        line_count = len([l for l in lines if l.strip()])
        
        # Count key COBOL constructs
        divisions = []
        if "IDENTIFICATION DIVISION" in code:
            divisions.append("IDENTIFICATION")
        if "ENVIRONMENT DIVISION" in code:
            divisions.append("ENVIRONMENT")
        if "DATA DIVISION" in code:
            divisions.append("DATA")
        if "PROCEDURE DIVISION" in code:
            divisions.append("PROCEDURE")
        
        return f"""Lines: {line_count}
Divisions: {', '.join(divisions)}
First 500 chars:
{code[:500]}"""


# ============================================================================
# Summarizer Agent
# ============================================================================

class SummarizerAgent:
    """Summarizer agent that generates comprehensive program summaries"""
    
    def __init__(self, llm: BaseChatModel):
        self.llm = llm
    
    def summarize(self, state: SummarizerState) -> SummarizerState:
        """
        Generate comprehensive program summary from IR (primary input).
        
        Args:
            state: Current workflow state with analysis_plan
            
        Returns:
            Updated state with summary
        """
        if state.get("error"):
            return state
        
        ir_data = state.get("ir_data", {})
        dep_graph = state.get("dependency_graph", {})
        ir_quality_report = state.get("ir_quality_report")
        conversion_id = state.get("conversion_id")
        analysis_plan = state.get("analysis_plan", "")
        key_findings = state.get("key_findings", [])
        program_name = state.get("program_name", "UNKNOWN")
        
        # Generate prompt ID and get model name for observability
        prompt_id = generate_prompt_id("summarizer", "stage_3")
        model_name = get_model_name(self.llm)
        
        # Build IR schema description
        ir_schema_desc = """IR Schema Overview:
- program_name: String identifier
- data_model.records: Array of data records with fields (name, type, level, pic, usage, occurs, redefines)
- control_flow.entry_point: Entry point paragraph name
- control_flow.paragraphs: Array of paragraphs with statements
- io.files: Array of file definitions with name, role, organization
- metadata: Conversion metadata including conversion_id"""
        
        # Extract quality hints from IR quality report
        quality_hints = ""
        if ir_quality_report:
            issues = ir_quality_report.get("issues", [])
            if issues:
                error_issues = [i for i in issues if i.get("severity") == "ERROR"]
                warning_issues = [i for i in issues if i.get("severity") == "WARNING"]
                if error_issues or warning_issues:
                    quality_hints = "\n\nIR Quality Hints:\n"
                    if error_issues:
                        quality_hints += f"- {len(error_issues)} ERROR(s) found in IR (proceed with caution):\n"
                        for issue in error_issues[:3]:  # Limit to first 3
                            quality_hints += f"  * {issue.get('message', 'Unknown issue')}\n"
                    if warning_issues:
                        quality_hints += f"- {len(warning_issues)} WARNING(s) found in IR:\n"
                        for issue in warning_issues[:3]:  # Limit to first 3
                            quality_hints += f"  * {issue.get('message', 'Unknown issue')}\n"
        
        system_prompt = f"""You are an expert COBOL program summarizer. 
Your task is to generate a comprehensive, structured summary of a COBOL program based PRIMARILY on the Intermediate Representation (IR).

CRITICAL RULES:
1. Use IR as the PRIMARY and AUTHORITATIVE source - it contains complete structured information
2. Be CONSERVATIVE and FAITHFUL to the IR - do NOT add new features, fields, or data structures not present in IR
3. Do NOT invent or assume functionality not explicitly represented in IR
4. If information is missing from IR, note it in conversion_notes rather than inventing it
5. Map all data structures, paragraphs, and files directly from IR fields

{ir_schema_desc}

Generate a detailed summary that would be useful for:
- Code conversion projects
- Documentation generation
- Program understanding
- Maintenance tasks

Return STRICT JSON only with the following schema:
{{
    "program_name": "<program name from IR>",
    "purpose": "<brief description derived from IR>",
    "overview": "<detailed overview based on IR data structures and control flow>",
    "data_structures": {{
        "records": [{{"name": "...", "description": "...", "fields": [...]}}],
        "variables": [{{"name": "...", "type": "...", "description": "..."}}]
    }},
    "control_flow": {{
        "entry_point": "<from IR control_flow.entry_point>",
        "paragraphs": [{{"name": "...", "description": "...", "statements": [...]}}],
        "flow_description": "<description based on IR paragraphs>"
    }},
    "io_operations": {{
        "files": [{{"name": "...", "role": "...", "description": "..."}}],
        "operations": ["operation1", "operation2", ...]
    }},
    "dependencies": {{
        "called_programs": ["program1", "program2", ...],
        "file_dependencies": ["file1", "file2", ...],
        "external_dependencies": ["dep1", "dep2", ...]
    }},
    "key_business_logic": ["logic1", "logic2", ...],
    "complexity": {{
        "level": "Low|Medium|High",
        "factors": ["factor1", "factor2", ...]
    }},
    "conversion_notes": ["note1", "note2", ...]
}}"""

        # Serialize IR (primary input) - use PRUNED IR to reduce tokens
        from core.ir_pruner import prune_ir_for_llm
        ir_json = prune_ir_for_llm(ir_data, max_chars=8000)
        
        # Serialize dependency graph
        dep_graph_str = json.dumps(dep_graph, indent=2)
        max_dep_size = 3000
        if len(dep_graph_str) > max_dep_size:
            dep_graph_str = dep_graph_str[:max_dep_size] + "\n... [truncated]"
        
        key_findings_str = "\n".join(f"- {f}" for f in key_findings) if key_findings else "None"
        
        user_prompt = f"""Generate a comprehensive summary for the COBOL program '{program_name}' based PRIMARILY on the IR.

ANALYSIS PLAN:
{analysis_plan}

KEY FINDINGS:
{key_findings_str}

INTERMEDIATE REPRESENTATION (IR) - PRIMARY SOURCE:
{ir_json}

DEPENDENCY GRAPH:
{dep_graph_str}
{quality_hints}

IMPORTANT: 
- Extract ALL information from the IR above
- Do NOT add fields, records, or paragraphs not present in IR
- Be faithful to the IR structure and data
- If IR has quality issues (see hints above), note them in conversion_notes

Generate a detailed, structured summary following the schema above.
Return only valid JSON."""

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        # Log LLM call for observability
        prompt_text = system_prompt + "\n\n" + user_prompt
        log_llm_call(
            prompt_id=prompt_id,
            component="summarizer",
            model_name=model_name,
            prompt_size=len(prompt_text),
            stage="stage_3",
            conversion_id=conversion_id,
            parameters={"max_ir_size": 8000, "max_dep_size": max_dep_size}
        )
        
        start_time = time.time()
        try:
            response = self.llm.invoke(messages)
            processing_time = time.time() - start_time
            
            raw = response.content if hasattr(response, 'content') else str(response)
            raw = raw.strip()
            
            # Parse JSON response
            if raw.startswith("```json"):
                raw = raw.split("```json", 1)[1].split("```", 1)[0].strip()
            elif raw.startswith("```"):
                raw = raw.split("```", 1)[1].rsplit("```", 1)[0].strip()
            
            # Attempt to fix common JSON issues before parsing
            original_raw = raw
            try:
                # Try parsing as-is first
                summary = json.loads(raw)
            except json.JSONDecodeError as parse_error:
                # Attempt to fix common JSON issues
                # Fix 1: Trailing commas before closing braces/brackets
                raw = re.sub(r',(\s*[}\]])', r'\1', raw)
                
                # Fix 2: Missing commas between object properties (simple cases)
                # This is a heuristic - look for } followed by " (likely missing comma)
                raw = re.sub(r'}\s*"', r'}, "', raw)
                raw = re.sub(r']\s*"', r'], "', raw)
                
                # Fix 3: Unescaped quotes in strings (very basic)
                # Look for patterns like "text"more" and try to escape
                # Note: This is risky, so we'll be conservative
                
                # Try parsing again
                try:
                    summary = json.loads(raw)
                except json.JSONDecodeError:
                    # If still fails, provide detailed error info
                    error_line = getattr(parse_error, 'lineno', 'unknown')
                    error_col = getattr(parse_error, 'colno', 'unknown')
                    error_pos = getattr(parse_error, 'pos', 'unknown')
                    
                    # Extract context around error
                    lines = original_raw.split('\n')
                    error_context = ""
                    if isinstance(error_line, int) and 0 <= error_line - 1 < len(lines):
                        start_line = max(0, error_line - 2)
                        end_line = min(len(lines), error_line + 1)
                        context_lines = lines[start_line:end_line]
                        error_context = f"\nContext around line {error_line}:\n" + "\n".join(
                            f"{start_line + i + 1:4d}: {line}" 
                            for i, line in enumerate(context_lines)
                        )
                    
                    # Re-raise with better context
                    raise json.JSONDecodeError(
                        f"JSON parse error at line {error_line}, column {error_col}: {parse_error.msg}{error_context}",
                        original_raw,
                        parse_error.pos
                    )
            
            # Validate against schema
            is_valid, validation_errors = validate_program_summary(summary)
            if not is_valid:
                error_msg = f"Schema validation failed: {', '.join(validation_errors)}"
                state["error"] = error_msg
                state["summary"] = {
                    "program_name": program_name,
                    "error": error_msg,
                    "validation_errors": validation_errors
                }
                log_llm_response(
                    prompt_id=prompt_id,
                    component="summarizer",
                    model_name=model_name,
                    response_size=len(raw),
                    processing_time=processing_time,
                    stage="stage_3",
                    conversion_id=conversion_id,
                    success=False,
                    error=error_msg,
                    metadata={"validation_errors": validation_errors}
                )
                return state
            
            # Add metadata
            summary["metadata"] = {
                "conversion_id": conversion_id,
                "generated_at": datetime.now().isoformat(),
                "prompt_id": prompt_id,
                "model_name": model_name,
                "analysis_plan_used": bool(analysis_plan),
                "key_findings_count": len(key_findings),
                "processing_time": processing_time
            }
            
            state["summary"] = summary
            
            # Log successful response
            log_llm_response(
                prompt_id=prompt_id,
                component="summarizer",
                model_name=model_name,
                response_size=len(raw),
                processing_time=processing_time,
                stage="stage_3",
                conversion_id=conversion_id,
                success=True,
                metadata={"summary_keys": list(summary.keys())}
            )
            
        except json.JSONDecodeError as e:
            processing_time = time.time() - start_time
            error_line = getattr(e, 'lineno', 'unknown')
            error_msg = f"JSON parse failure: {str(e)}"
            
            # Extract problematic JSON section for debugging
            raw_preview = ""
            if 'raw' in locals() and raw:
                lines = raw.split('\n')
                if isinstance(error_line, int) and 0 <= error_line - 1 < len(lines):
                    # Show 5 lines around error
                    start_idx = max(0, error_line - 3)
                    end_idx = min(len(lines), error_line + 2)
                    raw_preview = "\n".join(lines[start_idx:end_idx])
                else:
                    raw_preview = raw[:500]  # Fallback: first 500 chars
            
            state["error"] = error_msg
            state["summary"] = {
                "program_name": program_name,
                "error": error_msg,
                "error_line": error_line,
                "raw_response_preview": raw_preview
            }
            log_llm_response(
                prompt_id=prompt_id,
                component="summarizer",
                model_name=model_name,
                response_size=len(raw) if 'raw' in locals() else 0,
                processing_time=processing_time,
                stage="stage_3",
                conversion_id=conversion_id,
                success=False,
                error=error_msg
            )
        except Exception as e:
            processing_time = time.time() - start_time
            error_msg = f"Summarization failed: {str(e)}"
            state["error"] = error_msg
            state["summary"] = {
                "program_name": program_name,
                "error": error_msg
            }
            log_llm_response(
                prompt_id=prompt_id,
                component="summarizer",
                model_name=model_name,
                response_size=0,
                processing_time=processing_time,
                stage="stage_3",
                conversion_id=conversion_id,
                success=False,
                error=error_msg
            )
        
        return state


# ============================================================================
# Java Design Agent Node
# ============================================================================

class JavaDesignAgentNode:
    """Java Design Agent as a LangGraph node"""
    
    def __init__(self, llm: BaseChatModel):
        self.agent = JavaDesignAgent(llm)
    
    def design(self, state: SummarizerState) -> SummarizerState:
        """
        Design Java blueprint from IR, summary, and dependency graph.
        
        Args:
            state: Current workflow state with summary
            
        Returns:
            Updated state with blueprint
        """
        if state.get("error"):
            return state
        
        ir_data = state.get("ir_data", {})
        program_summary = state.get("summary", {})
        dep_graph = state.get("dependency_graph", {})
        ir_quality_report = state.get("ir_quality_report")
        conversion_id = state.get("conversion_id")
        
        if not program_summary:
            error_msg = "Cannot design blueprint without program summary"
            state["error"] = error_msg
            return state
        
        # FIX: Validate program_summary type (must be dict, not string)
        if isinstance(program_summary, str):
            print(f"[FIX] program_summary is string, expected dict. Attempting to parse...")
            print(f"[FIX] Content preview: {program_summary[:200]}")
            
            try:
                # Try to parse as JSON
                import json
                program_summary = json.loads(program_summary)
                print(f"[FIX] Successfully parsed program_summary as JSON")
            except json.JSONDecodeError as json_err:
                print(f"[FIX] Failed to parse as JSON: {json_err}")
                # Create minimal valid summary from string
                program_name = state.get("program_name", ir_data.get("program_name", "Unknown"))
                program_summary = {
                    "program_name": program_name,
                    "description": program_summary if len(program_summary) < 500 else "Summary unavailable",
                    "type": "BATCH",
                    "complexity": "MEDIUM",
                    "paragraphs": [],
                    "data_structures": [],
                    "file_operations": [],
                    "business_rules": []
                }
                print(f"[FIX] Created minimal summary for program: {program_name}")
                # Update state with fixed summary
                state["summary"] = program_summary
        
        try:
            blueprint = self.agent.design(
                ir_data, 
                program_summary, 
                dep_graph,
                ir_quality_report=ir_quality_report,
                conversion_id=conversion_id
            )
            state["blueprint"] = blueprint
            
            # Check for validation errors
            if blueprint.get("error"):
                state["error"] = blueprint.get("error")
        except Exception as e:
            error_msg = f"Java design failed: {str(e)}"
            print(f"[ERROR] Blueprint generation failed: {error_msg}")
            import traceback
            print(f"[ERROR] Traceback: {traceback.format_exc()}")
            state["error"] = error_msg
            state["blueprint"] = {
                "artifact_type": "SPRING_BOOT_APP",
                "error": error_msg
            }
        
        return state


class JavaCodeGeneratorNode:
    """Java Code Generator as a LangGraph node"""
    
    def __init__(self, llm: BaseChatModel):
        self.generator = JavaCodeGenerator(llm)
    
    def generate(self, state: SummarizerState) -> SummarizerState:
        """
        Generate Java source files from IR, blueprint, and summary.
        
        Args:
            state: Current workflow state with blueprint and summary
            
        Returns:
            Updated state with java_source_files
        """
        if state.get("error"):
            print(f"DEBUG: JavaCodeGeneratorNode - State has error, skipping: {state.get('error')}")
            return state
        
        ir_data = state.get("ir_data", {})
        blueprint = state.get("blueprint")
        program_summary = state.get("summary", {})
        
        if not blueprint:
            error_msg = "Cannot generate Java code without blueprint"
            print(f"DEBUG: JavaCodeGeneratorNode - {error_msg}")
            state["error"] = error_msg
            return state
        
        if not program_summary:
            error_msg = "Cannot generate Java code without program summary"
            print(f"DEBUG: JavaCodeGeneratorNode - {error_msg}")
            state["error"] = error_msg
            return state
        
        print(f"DEBUG: JavaCodeGeneratorNode - Starting Java code generation...")
        print(f"DEBUG: JavaCodeGeneratorNode - Artifact type: {blueprint.get('artifact_type', 'UNKNOWN')}")
        
        try:
            conversion_id = state.get("conversion_id")
            java_files = self.generator.generate(ir_data, blueprint, program_summary, conversion_id=conversion_id)
            state["java_source_files"] = java_files
        except Exception as e:
            error_msg = f"Java code generation failed: {str(e)}"
            print(f"DEBUG: JavaCodeGeneratorNode - Exception: {error_msg}")
            import traceback
            traceback.print_exc()
            state["error"] = error_msg
            state["java_source_files"] = {}
        
        return state


# ============================================================================
# LangGraph Workflow
# ============================================================================

def create_summarizer_workflow(llm: Optional[BaseChatModel] = None, generate_code: bool = False) -> StateGraph:
    """
    Create the LangGraph workflow for COBOL program summarization and Java design.
    
    Args:
        llm: Optional LLM client (primary model). If None, uses default from config.
        generate_code: If True, include Java code generation step
        
    Returns:
        Compiled StateGraph workflow
    """
    if llm is None:
        llm = get_llm(fast=True)  # Structured extraction — fast model is sufficient
    
    # Use fast model for orchestrator (analysis planning — doesn't need full model)
    fast_llm = get_llm(fast=True)
    
    print(f"Creating agents — Orchestrator: {getattr(fast_llm, '_model', 'fast')}, "
          f"Summarizer/Designer: {getattr(llm, '_model', 'primary')}")
    orchestrator = OrchestratorAgent(fast_llm)
    summarizer = SummarizerAgent(llm)
    java_designer = JavaDesignAgentNode(llm)
    print(f"[OK] All agents initialized")
    
    # Create workflow graph
    workflow = StateGraph(SummarizerState)
    
    # Add nodes
    workflow.add_node("orchestrator", orchestrator.analyze)
    workflow.add_node("summarizer", summarizer.summarize)
    workflow.add_node("java_design", java_designer.design)
    
    # Define edges
    workflow.set_entry_point("orchestrator")
    workflow.add_edge("orchestrator", "summarizer")
    
    if generate_code:
        # Add Java code generation node
        java_generator = JavaCodeGeneratorNode(llm)
        workflow.add_node("java_code_generation", java_generator.generate)
        workflow.add_edge("summarizer", "java_design")
        workflow.add_edge("java_design", "java_code_generation")
        workflow.add_edge("java_code_generation", END)
    else:
        workflow.add_edge("summarizer", "java_design")
        workflow.add_edge("java_design", END)
    
    return workflow.compile()


# ============================================================================
# Dependency Graph Enhancement (imported from dependency_graph_utils)
# ============================================================================
from core.dependency_graph_utils import enhance_dependency_graph


# ============================================================================
# Main Entry Point
# ============================================================================

# Cache for loaded IR and dependency graphs to avoid re-reading
_file_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_cache_ttl = 300  # 5 minutes TTL

def _get_cached_or_load(file_path: Path) -> Optional[Dict[str, Any]]:
    """Load file with caching to avoid repeated I/O"""
    cache_key = str(file_path)
    mtime = file_path.stat().st_mtime if file_path.exists() else 0
    
    if cache_key in _file_cache:
        cached_mtime, cached_data = _file_cache[cache_key]
        if cached_mtime == mtime:
            return cached_data
    
    if not file_path.exists():
        return None
    
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        _file_cache[cache_key] = (mtime, data)
        return data
    except Exception:
        return None


def summarize_cobol_program(
    ir_file_path: Path,
    dependency_graph_file_path: Path,
    cobol_code: str,
    output_dir: Path,
    project_name: str,
    llm: Optional[BaseChatModel] = None,
    generate_code: bool = False,
    conversion_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Main function to summarize a COBOL program using the LangGraph workflow.
    
    Args:
        ir_file_path: Path to IR.json
        dependency_graph_file_path: Path to dependency_graph.json
        cobol_code: Original COBOL source code
        output_dir: Directory to save the summary
        project_name: Project name for metadata
        llm: Optional LLM client
        generate_code: Whether to generate Java code
        conversion_id: Unique conversion ID for traceability
        
    Returns:
        Dictionary containing the summary and metadata
    """
    start_time = time.time()
    
    # Load IR and dependency graph (with caching)
    ir_data = _get_cached_or_load(ir_file_path)
    if ir_data is None:
        try:
            with open(ir_file_path, 'r', encoding='utf-8') as f:
                ir_data = json.load(f)
            # Cache it
            if ir_file_path.exists():
                _file_cache[str(ir_file_path)] = (ir_file_path.stat().st_mtime, ir_data)
        except Exception as e:
            return {
                "success": False,
                "error": f"Failed to load IR: {str(e)}"
            }
    
    dep_graph = _get_cached_or_load(dependency_graph_file_path)
    if dep_graph is None:
        try:
            with open(dependency_graph_file_path, 'r', encoding='utf-8') as f:
                dep_graph = json.load(f)
            # Cache it
            if dependency_graph_file_path.exists():
                _file_cache[str(dependency_graph_file_path)] = (
                    dependency_graph_file_path.stat().st_mtime, dep_graph
                )
        except Exception as e:
            return {
                "success": False,
                "error": f"Failed to load dependency graph: {str(e)}"
            }
    
    # Load IR quality report if available
    ir_quality_report = None
    quality_report_path = output_dir / "ir_quality_report.json"
    if quality_report_path.exists():
        try:
            with open(quality_report_path, 'r', encoding='utf-8') as f:
                ir_quality_report = json.load(f)
            print(f"[OK] Loaded IR quality report: {len(ir_quality_report.get('issues', []))} issues")
        except Exception as e:
            print(f"[WARN] Warning: Failed to load IR quality report: {e}")
    
    # Initialize state
    initial_state: SummarizerState = {
        "ir_data": ir_data,
        "dependency_graph": dep_graph,
        "ir_quality_report": ir_quality_report,
        "cobol_code": cobol_code,
        "conversion_id": conversion_id,
        "analysis_plan": None,
        "program_name": "",
        "key_findings": [],
        "complexity_level": None,
        "focus_areas": [],
        "summary": None,
        "blueprint": None,
        "java_source_files": None,
        "error": None
    }
    
    # Create and run workflow
    try:
        print(f"=== Starting Agentic Workflow ===")
        print(f"Project: {project_name}")
        print(f"Generate Code: {generate_code}")
        print(f"LLM Client: {'Provided' if llm is not None else 'Will load from config'}")
        
        # Check LLM client
        if llm is None:
            print("[INFO] No LLM client passed, loading from configuration...")
            try:
                llm = get_llm(fast=True)  # Structured extraction — fast model is sufficient
                # Extract model info from wrapper
                model_name = getattr(llm, '_model', 'unknown')
                provider = getattr(llm, '_provider', 'unknown')
                print(f"[OK] LLM client initialized from config")
                print(f"     Provider: {provider}")
                print(f"     Model: {model_name}")
            except Exception as llm_error:
                error_msg = f"Failed to initialize LLM client: {str(llm_error)}"
                print(f"[FAIL] {error_msg}")
                return {
                    "success": False,
                    "error": error_msg,
                    "processing_time": time.time() - start_time
                }
        else:
            # Extract model info from provided client
            model_name = getattr(llm, '_model', 'unknown')
            provider = getattr(llm, '_provider', 'unknown')
            print(f"[OK] Using provided LLM client")
            print(f"     Provider: {provider}")
            print(f"     Model: {model_name}")
        
        print(f"\n--- Creating Workflow ---")
        workflow = create_summarizer_workflow(llm, generate_code=generate_code)
        print(f"[OK] Workflow created successfully")
        
        print(f"\n--- Invoking Workflow ---")
        print(f"Workflow nodes: orchestrator -> summarizer -> java_design" + (" -> java_code_generation" if generate_code else ""))
        final_state = workflow.invoke(initial_state)
        print(f"[OK] Workflow execution completed")
        
        print(f"\n--- Checking Workflow Results ---")
        if final_state.get("error"):
            error_msg = final_state["error"]
            print(f"[FAIL] Workflow error: {error_msg}")
            return {
                "success": False,
                "error": error_msg,
                "processing_time": time.time() - start_time,
                "workflow_state": {
                    "analysis_plan": final_state.get("analysis_plan"),
                    "key_findings": final_state.get("key_findings"),
                    "complexity_level": final_state.get("complexity_level"),
                }
            }
        
        summary = final_state.get("summary")
        if not summary:
            print(f"[FAIL] No summary generated in workflow")
            print(f"Workflow state keys: {list(final_state.keys())}")
            return {
                "success": False,
                "error": "No summary generated by workflow",
                "processing_time": time.time() - start_time,
                "workflow_state_keys": list(final_state.keys())
            }
        
        print(f"[OK] Summary generated successfully")
        print(f"Summary keys: {list(summary.keys()) if isinstance(summary, dict) else 'Not a dict'}")
        
        # Save summary to file (use program name from IR so wiki API finds it as {program_name}_program_summary.json)
        output_dir.mkdir(parents=True, exist_ok=True)
        program_name_for_file = (ir_data.get("program_name") or project_name or "program").strip().upper() or project_name
        summary_path = output_dir / f"{program_name_for_file}_program_summary.json"
        
        summary["metadata"]["project_name"] = project_name
        summary["metadata"]["processing_time"] = round(time.time() - start_time, 4)
        if conversion_id:
            summary["metadata"]["conversion_id"] = conversion_id
            summary["metadata"]["stage"] = 3
            summary["metadata"]["timestamp"] = datetime.now().isoformat()
        
        print(f"\n--- Saving Program Summary ---")
        try:
            with open(summary_path, 'w', encoding='utf-8') as f:
                json.dump(summary, f, indent=2, ensure_ascii=False)
            print(f"[OK] Program summary saved to: {summary_path}")
            print(f"  File size: {summary_path.stat().st_size} bytes")
            
            # Verify file was created
            if not summary_path.exists():
                raise RuntimeError(f"Program summary file was not created at {summary_path}")
        except Exception as save_error:
            print(f"[FAIL] Failed to save program summary: {save_error}")
            raise
        
        # Get blueprint from final state
        blueprint = final_state.get("blueprint")
        
        # Debug logging
        print(f"DEBUG: Blueprint from final state: {blueprint is not None}")
        if blueprint:
            print(f"DEBUG: Blueprint keys: {list(blueprint.keys())}")
            print(f"DEBUG: Blueprint has error: {blueprint.get('error') is not None}")
            if blueprint.get("error"):
                print(f"DEBUG: Blueprint error: {blueprint.get('error')}")
        else:
            print(f"[WARN] Warning: No blueprint in final state. Creating minimal blueprint.")
            # Create minimal blueprint if none was generated
            program_name = ir_data.get("program_name", project_name)
            base_package = f"com.company.{program_name.lower().replace('-', '').replace('_', '')}"
            blueprint = {
                "artifact_type": "SPRING_BOOT_APP",
                "base_package": base_package,
                "packages": {
                    "domain": f"{base_package}.domain",
                    "batch": f"{base_package}.batch",
                    "config": f"{base_package}.config",
                    "service": f"{base_package}.service",
                    "controller": f"{base_package}.controller"
                },
                "entities": [],
                "services": [],
                "batch_jobs": [],
                "rest_endpoints": [],
                "error": "Blueprint was not generated by workflow"
            }
        
        # Enhance dependency graph with IR and summary insights
        try:
            enhanced_graph = enhance_dependency_graph(
                ir_data=ir_data,
                dep_graph=dep_graph,
                summary=summary,
                output_dir=output_dir,
                project_name=project_name
            )
            
            # Always save blueprint (even if it has an error for debugging)
            blueprint_path = output_dir / "blueprint.json"
            try:
                with open(blueprint_path, 'w', encoding='utf-8') as f:
                    json.dump(blueprint, f, indent=2, ensure_ascii=False)
                print(f"[OK] Blueprint saved to: {blueprint_path}")
                if blueprint.get("error"):
                    print(f"[WARN] Warning: Blueprint contains an error: {blueprint.get('error')}")
            except Exception as save_error:
                print(f"[FAIL] Failed to save blueprint: {save_error}")
                blueprint_path = None
            
            # Save Java source files if generated
            java_files = final_state.get("java_source_files")
            saved_java_files = []
            if java_files:
                print(f"Saving {len(java_files)} Java source files...")
                java_output_dir = output_dir / "src" / "main" / "java"
                for file_path, source_code in java_files.items():
                    # Create full path
                    full_path = output_dir / file_path
                    full_path.parent.mkdir(parents=True, exist_ok=True)
                    
                    # Write file
                    try:
                        with open(full_path, 'w', encoding='utf-8') as f:
                            f.write(source_code)
                        saved_java_files.append(str(full_path))
                        print(f"[OK] Saved: {full_path}")
                    except Exception as save_error:
                        print(f"[FAIL] Failed to save {full_path}: {save_error}")
            
            return {
                "success": True,
                "summary": summary,
                "summary_path": str(summary_path),
                "blueprint": blueprint,
                "blueprint_path": str(blueprint_path) if blueprint_path else None,
                "java_source_files": java_files,
                "saved_java_files": saved_java_files,
                "enhanced_dependency_graph": enhanced_graph,
                "enhanced_graph_path": str(output_dir / "dependency_graph.json"),
                "processing_time": time.time() - start_time
            }
        except Exception as e:
            # Log enhancement error but don't fail
            import traceback
            traceback.print_exc()
            
            # Still try to save blueprint even if enhancement fails
            blueprint_path = output_dir / "blueprint.json"
            try:
                with open(blueprint_path, 'w', encoding='utf-8') as f:
                    json.dump(blueprint, f, indent=2, ensure_ascii=False)
                print(f"[OK] Blueprint saved to: {blueprint_path} (despite enhancement error)")
            except Exception as save_error:
                print(f"[FAIL] Failed to save blueprint: {save_error}")
                blueprint_path = None
            
            # Save Java source files if generated
            java_files = final_state.get("java_source_files")
            saved_java_files = []
            if java_files:
                print(f"Saving {len(java_files)} Java source files...")
                for file_path, source_code in java_files.items():
                    full_path = output_dir / file_path
                    full_path.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        with open(full_path, 'w', encoding='utf-8') as f:
                            f.write(source_code)
                        saved_java_files.append(str(full_path))
                        print(f"[OK] Saved: {full_path}")
                    except Exception as save_error:
                        print(f"[FAIL] Failed to save {full_path}: {save_error}")
            
            return {
                "success": True,
                "summary": summary,
                "summary_path": str(summary_path),
                "blueprint": blueprint,
                "blueprint_path": str(blueprint_path) if blueprint_path else None,
                "java_source_files": java_files,
                "saved_java_files": saved_java_files,
                "enhancement_error": str(e),
                "processing_time": time.time() - start_time
            }
        
    except Exception as e:
        return {
            "success": False,
            "error": f"Workflow execution failed: {str(e)}",
            "processing_time": time.time() - start_time
        }


# ============================================================================
# CLI Entry Point
# ============================================================================

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Summarize COBOL program using LangGraph")
    parser.add_argument("--ir", required=True, type=Path, help="Path to IR.json")
    parser.add_argument("--dep-graph", required=True, type=Path, help="Path to dependency_graph.json")
    parser.add_argument("--cobol", required=True, type=Path, help="Path to COBOL source file")
    parser.add_argument("--output-dir", required=True, type=Path, help="Output directory")
    parser.add_argument("--project-name", required=True, help="Project name")
    
    args = parser.parse_args()
    
    # Read COBOL code
    with open(args.cobol, 'r', encoding='utf-8') as f:
        cobol_code = f.read()
    
    # Run summarization
    result = summarize_cobol_program(
        ir_file_path=args.ir,
        dependency_graph_file_path=args.dep_graph,
        cobol_code=cobol_code,
        output_dir=args.output_dir,
        project_name=args.project_name
    )
    
    if result["success"]:
        print(f"[OK] Summary generated successfully!")
        print(f"  Path: {result['summary_path']}")
        print(f"  Processing time: {result['processing_time']:.2f}s")
    else:
        print(f"[FAIL] Summarization failed: {result.get('error', 'Unknown error')}")
        sys.exit(1)
