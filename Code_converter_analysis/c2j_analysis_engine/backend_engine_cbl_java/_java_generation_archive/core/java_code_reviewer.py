"""
Java Code Reviewer - Structural Filter and LLM-based Review

This module provides:
1. Structural filter (deterministic, no LLM) - removes obvious hallucinations
2. LLM reviewer/critic - flags suspicious code patterns
3. Fixer agent (optional) - edits/removes hallucinated parts
"""
from __future__ import annotations

from typing import Dict, Any, List, Set, Optional, TypedDict
import re
import json
from pathlib import Path

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage

from llm_config import get_llm
from utils.system_logging import SystemLogger

logger = SystemLogger("core.java_code_reviewer")


class StructuralState(TypedDict, total=False):
    """State for structural filtering"""
    java_source_files: Dict[str, str]
    java_design_blueprint: Dict[str, Any]
    ir_program: Dict[str, Any]
    
    # Outputs
    java_source_files_structural_filtered: Dict[str, str]
    structural_issues: List[Dict[str, Any]]


# ============================================================================
# Structural Filter (Deterministic, No LLM)
# ============================================================================

# Regex patterns for Java parsing
#CLASS_PATTERN = re.compile(r"\bclass\s+([A-Za-z_]\w*)")
TYPE_PATTERN = re.compile(r"\b(class|interface|enum|record)\s+([A-Za-z_]\w*)")
STRING_LITERAL_PATTERN = re.compile(r"\"([^\"\\]*(?:\\.[^\"\\]*)*)\"")
COBOL_PARSER_IMPORT = "com.codeconversion.cobol.util.CobolParser"





def _collect_expected_class_names(blueprint: Dict[str, Any]) -> Set[str]:
    """
    Collect class names we EXPECT to see based on the design blueprint.
    """
    expected: Set[str] = set()
    
    # Base package & app class (optional guess)
    base_pkg = blueprint.get("base_package", "")
    if base_pkg:
        # Heuristic: program name from last segment
        prog_name = base_pkg.split(".")[-1]
        expected.add(prog_name.capitalize())
        expected.add(prog_name.capitalize() + "Application")
    
    # Entities
    for ent in blueprint.get("entities", []):
        name = ent.get("name")
        if name:
            expected.add(name)
    
    # Services
    for svc in blueprint.get("services", []):
        name = svc.get("name")
        if name:
            expected.add(name)
    
    # REST controllers
    for ep in blueprint.get("rest_endpoints", []):
        ctrl = ep.get("controller_name")
        if ctrl:
            expected.add(ctrl)
    
    # Batch jobs/configs
    for job in blueprint.get("batch_jobs", []):
        cfg = job.get("config_class_name")
        if cfg:
            expected.add(cfg)
        job_cls = job.get("job_class_name")
        if job_cls:
            expected.add(job_cls)
    
    return expected


def _collect_allowed_resource_names(ir_program: Dict[str, Any],
                                    blueprint: Dict[str, Any]) -> Set[str]:
    """
    Collect allowed resource names (e.g., file names) from IR & blueprint.
    """
    allowed: Set[str] = set()
    
    # From IR files
    io = ir_program.get("io", {})
    for f in io.get("files", []):
        name = f.get("name")
        if name:
            allowed.add(name)
            # Also add common variations
            allowed.add(name.upper())
            allowed.add(name.lower())
    
    # From metadata
    meta = ir_program.get("metadata", {})
    for key, value in meta.items():
        if isinstance(value, str) and ("." in value or "/" in value):
            allowed.add(value)
    
    # From blueprint resources
    for res in blueprint.get("resources", []):
        if isinstance(res, str):
            allowed.add(res)
    
    return allowed


def _extract_type_names(java_code: str) -> List[str]:
    """Extract top-level type names (class/interface/enum/record) from Java code."""
    return [match[1] for match in TYPE_PATTERN.findall(java_code)]



def _extract_string_literals(java_code: str) -> List[str]:
    """Extract double-quoted string literals."""
    return STRING_LITERAL_PATTERN.findall(java_code)


def _looks_like_resource_name(s: str) -> bool:
    """
    Heuristic: looks like a file/resource if:
    - contains a path separator OR
    - ends with a typical file extension
    """
    if len(s) > 200:  # ignore very long strings
        return False
    
    if any(sep in s for sep in ("/", "\\")):
        return True
    
    # crude but useful extension check
    if re.search(r"\.[A-Za-z0-9]{2,4}$", s):
        return True
    
    return False



def _detect_structural_antipatterns(java_code: str) -> List[Dict[str, Any]]:
    """
    Detects both COBOL-parsing errors AND 'Jobol' (Procedural Java) anti-patterns.
    """
    issues = []
    lines = java_code.split('\n')

    # --- Patterns ---
    # 1. Data Type Risks
    substring_pattern = re.compile(r'\.substring\s*\([^)]+\)')
    double_parse_pattern = re.compile(r'Double\.parseDouble\s*\([^)]*\.substring')
    manual_decimal_pattern = re.compile(r'/\s*(100\.0|1000\.0|\d+\.0)')
    
    # 2. Anti-Jobol (Procedural) Patterns
    # Detects: public static int variableName; (Global Mutable State)
    global_state_pattern = re.compile(r'public\s+static\s+(?!final\b)[a-zA-Z0-9_<>[\],\s]+;')
    # Detects: break labelName; (GOTO logic)
    labeled_break_pattern = re.compile(r'\b(break|continue)\s+[a-zA-Z0-9_]+;')
    # Detects: SCREAMING_SNAKE_CASE in non-final variables
    screaming_snake_pattern = re.compile(r'\b[A-Z][A-Z0-9_]{3,}\s+[a-z]') 

    has_cobol_parser_import = "com.codeconversion.cobol.util.CobolParser" in java_code

    for i, line in enumerate(lines, 1):
        # --- Existing Checks ---
        if substring_pattern.search(line) and 'CobolParser' not in line:
            issues.append({
                "line": i,
                "type": "MANUAL_SUBSTRING",
                "description": "Manual substring detected. Use CobolParser.parseString().",
                "code_snippet": line.strip()[:100],
                "severity": "HIGH"
            })
            
        # --- New Anti-Jobol Checks ---
        if global_state_pattern.search(line):
            issues.append({
                "line": i,
                "type": "GLOBAL_MUTABLE_STATE",
                "description": "Detected 'public static' variable. This mimics COBOL WORKING-STORAGE. Use Instance variables or DTOs.",
                "code_snippet": line.strip()[:100],
                "severity": "CRITICAL"
            })

        if labeled_break_pattern.search(line):
             issues.append({
                "line": i,
                "type": "GOTO_LOGIC",
                "description": "Detected labeled break/continue. This mimics COBOL GOTO. Refactor to proper loops/methods.",
                "code_snippet": line.strip()[:100],
                "severity": "HIGH"
            })

    return issues




def _is_boilerplate_class(class_name: str, expected: Set[str]) -> bool:
    """
    Some 'extra' classes are OK (e.g., Application, Config).
    We whitelist a few patterns here.
    """
    if class_name in expected:
        return True
    
    lower = class_name.lower()
    if lower.endswith("application"):
        return True
    if lower.endswith("config") or lower.endswith("configuration"):
        return True
    if lower.endswith("exception"):
        return True
    if lower.endswith("constants"):
        return True
    
    return False


def structural_filter_java(state: StructuralState,drop_unexpected_classes: bool = True
) -> StructuralState:

    """
    Deterministic structural filter (no LLM).
    
    Inputs:
        - java_source_files
        - java_design_blueprint
        - ir_program
    
    Outputs:
        - java_source_files_structural_filtered
        - structural_issues
    """
    java_files = state.get("java_source_files", {})
    blueprint = state.get("java_design_blueprint", {})
    ir_program = state.get("ir_program", {})
    
    if not java_files:
        logger.warning("No Java source files provided for structural filtering")
        state["java_source_files_structural_filtered"] = {}
        state["structural_issues"] = []
        return state
    
    expected_classes = _collect_expected_class_names(blueprint)
    allowed_resources = _collect_allowed_resource_names(ir_program, blueprint)
    
    logger.info(f"Structural filter: Expected {len(expected_classes)} classes, "
                f"{len(allowed_resources)} allowed resources")
    logger.debug(f"Expected classes: {sorted(expected_classes)}")
    
    filtered_files: Dict[str, str] = {}
    issues: List[Dict[str, Any]] = []
    
    
    for path, code in java_files.items():
        type_names = _extract_type_names(code)
        literals = _extract_string_literals(code)
        
        # --- 1. Type/class name check ---
        unexpected_types = [
            tn for tn in type_names
            if not _is_boilerplate_class(tn, expected_classes)
        ]
        
        if unexpected_types:
            action = "DROP_FILE" if drop_unexpected_classes else "KEEP_BUT_FLAG"
            issue = {
                "file": path,
                "type": "EXTRA_CLASS",
                "class_names": type_names,
                "unexpected_classes": unexpected_types,
                "expected_classes": sorted(expected_classes),
                "description": (
                    "File contains type(s) not present in blueprint and not recognized "
                    "as boilerplate."
                ),
                "action": action
            }
            issues.append(issue)
            logger.warning(
                f"Structural filter: {('Dropping' if drop_unexpected_classes else 'Flagging')} "
                f"{path} - unexpected types: {unexpected_types}"
            )
            if drop_unexpected_classes:
                continue



        
        # --- 2. Resource / file name check ---
        suspicious_resources: List[str] = []
        for lit in literals:
            try:
                lit_unescaped = lit.encode("utf-8").decode("unicode_escape")
            except:
                lit_unescaped = lit
            
            if _looks_like_resource_name(lit_unescaped):
                if lit_unescaped not in allowed_resources:
                    suspicious_resources.append(lit_unescaped)
        
        if suspicious_resources:
            issue = {
                "file": path,
                "type": "SUSPICIOUS_RESOURCE",
                "resources": suspicious_resources,
                "allowed_resources": sorted(allowed_resources),
                "description": (
                    "File uses resource/file names that are not known from IR/blueprint. "
                    "Keep file but mark for reviewer attention."
                ),
                "action": "KEEP_BUT_FLAG"
            }
            issues.append(issue)
            logger.warning(f"Structural filter: Flagging {path} - suspicious resources: {suspicious_resources}")
        
        # --- 3. COBOL parsing pattern check ---
        cobol_parsing_issues = _detect_incorrect_cobol_parsing(code)
        if cobol_parsing_issues:
            issue = {
                "file": path,
                "type": "INCORRECT_COBOL_PARSING",
                "parsing_issues": cobol_parsing_issues,
                "description": (
                    "File contains incorrect COBOL field parsing patterns. "
                    "Should use CobolParser utility class for type-safe parsing."
                ),
                "action": "KEEP_BUT_FLAG",
                "severity": "HIGH"
            }
            issues.append(issue)
            logger.warning(f"Structural filter: Flagging {path} - {len(cobol_parsing_issues)} COBOL parsing issues found")
        
        # If we reach here, file passes structural filter
        filtered_files[path] = code
    
    logger.info(f"Structural filter: {len(filtered_files)}/{len(java_files)} files passed, "
                f"{len(issues)} issues found")
    
    state["java_source_files_structural_filtered"] = filtered_files
    state["structural_issues"] = issues
    return state


# ============================================================================
# LLM Reviewer/Critic
# ============================================================================

class JavaCodeReviewer:
    """LLM-based reviewer that compares Java code against blueprint and program summary"""
    
    def __init__(self, llm: Optional[BaseChatModel] = None):
        self.llm = get_llm(llm_client=llm)
    
    def review_all_files(
        self,
        java_source_files: Dict[str, str],
        blueprint: Dict[str, Any],
        program_summary: Dict[str, Any],
        ir_program: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Review all Java files together for better context awareness.
        
        Args:
            java_source_files: Dict of file path -> Java code
            blueprint: Design blueprint
            program_summary: Program summary (can be dict or str)
            ir_program: IR program data
        
        Returns:
            Dictionary with:
            - clean_files: Dict of path -> cleaned code
            - issues: List of issues found
        """
        # Convert program_summary to string if it's a dict
        if isinstance(program_summary, dict):
            summary_text = self._format_program_summary(program_summary)
        else:
            summary_text = str(program_summary)
        
        # Truncate very long files to avoid token limits
        files_snippet = self._prepare_files_snippet(java_source_files)
        
        system_prompt = (
            "You are a strict modernization reviewer specializing in COBOL to Java conversions. "
            "Your job is to detect and remove hallucinated Java code and flag incorrect COBOL data type handling.\n\n"
            "Definition of hallucination:\n"
            "- Any class, method, field, or external resource that is not justified by the "
            "  COBOL program's IR, the program summary, or the provided design blueprint.\n"
            "- Any extra behavior (I/O, DB calls, endpoints, files) that doesn't correspond "
            "  to the COBOL behavior.\n"
            "- New file names not in IR/blueprint\n"
            "- New network calls (HTTP clients, DB connections) not mentioned in IR/summary\n"
            "- New business computations (unrelated arithmetic, new conditions)\n\n"
            "Allowed extras:\n"
            "- Boilerplate needed to run the application (imports, @SpringBootApplication, logging).\n"
            "- Minor refactoring helpers that are clearly in service of the mapped logic.\n"
            "- Standard Spring Boot annotations and configuration.\n\n"
            "CRITICAL RULES:\n"
            "- Do NOT allow new file names not in IR/blueprint\n"
            "- Do NOT allow new network calls (HTTP clients, DB connections) not mentioned in IR/summary\n"
            "- Do NOT allow new business computations unrelated to COBOL logic\n"
            "- Prefer REMOVING suspicious code rather than keeping it\n"
            "- When in doubt, REMOVE the code\n"
            "- You must NOT invent new behavior or keep code that is not traceable to the source\n\n"
            "COBOL DATA TYPE HANDLING (CRITICAL - Flag as HIGH severity issues):\n"
            "- **MUST use CobolParser utility** for parsing fixed-format COBOL records\n"
            "- Flag any manual substring() usage for parsing COBOL fields - should use CobolParser.parseString()\n"
            "- Flag any manual Integer.parseInt() on COBOL fields - should use CobolParser.parseInt()\n"
            "- Flag any use of double for PIC 9(n)V9(m) fields - MUST use BigDecimal with CobolParser.parseDecimal()\n"
            "- Flag any manual decimal point insertion (e.g., dividing by 100) - should use CobolParser.parseDecimal() with movePointLeft()\n"
            "- Flag missing import: 'import com.codeconversion.cobol.util.CobolParser;' when parsing COBOL records\n"
            "- For PIC 9(n)V9(m) fields, verify correct usage: CobolParser.parseDecimal(record, start, totalLength, decimalPlaces)\n"
            "- Example of WRONG: double price = Double.parseDouble(line.substring(40, 47)) / 100.0;\n"
            "- Example of CORRECT: BigDecimal price = CobolParser.parseDecimal(line, 40, 7, 2);\n\n"
            "CODE QUALITY & ANTI-JOBOL RULES (CRITICAL):\n"
            "1. NO Global State: Reject 'public static' variables mimicking WORKING-STORAGE. \n"
            "2. NO God Methods: Flag methods that look like entire paragraphs dumped into one function (e.g. > 50 lines). Suggest splitting.\n"
            "3. NO Procedural Control Flow: Reject labeled breaks/continues (mimicking GOTO).\n"
            "4. Naming: Reject SCREAMING_SNAKE_CASE for non-final variables.\n"
            "5. Data Types: REJECT 'double/float' for financial data. REQUIRE 'BigDecimal'.\n\n"
            
            "Return STRICT JSON only with this structure:\n"
            "{\n"
            '  "clean_files": { "path": "cleaned_code", ... },\n'
            '  "issues": [\n'
            "    {\n"
            '      "file": "path/to/file.java",\n'
            '      "type": "HALLUCINATION|SUSPICIOUS|OK",\n'
            '      "severity": "CRITICAL|HIGH|MEDIUM|LOW",\n'
            '      "description": "detailed description",\n'
            '      "suggested_fix": "what to do"\n'
            "    }\n"
            "  ]\n"
            "}"
        )
        
        # Truncate IR and blueprint if too long
        ir_json = json.dumps(ir_program, indent=2)
        if len(ir_json) > 10000:
            ir_json = ir_json[:10000] + "\n... [truncated]"
        
        blueprint_json = json.dumps(blueprint, indent=2)
        if len(blueprint_json) > 5000:
            blueprint_json = blueprint_json[:5000] + "\n... [truncated]"
        
        user_prompt = f"""COBOL PROGRAM SUMMARY:

{summary_text}

COBOL IR (JSON, authoritative source):

{ir_json}

JAVA DESIGN BLUEPRINT (JSON):

{blueprint_json}

GENERATED JAVA SOURCE FILES (JSON: path -> code):

{files_snippet}

TASK:

1. For each Java file, decide if it is:
   - 'aligned': all classes/methods/fields correspond to the blueprint or obvious boilerplate, OR
   - 'hallucinated': mostly or entirely unrelated to the COBOL behavior and blueprint.

2. For aligned files:
   - Optionally mark specific methods/blocks that look suspicious (e.g., new file names, new external dependencies).
   - Remove or comment out suspicious code blocks.

3. Produce:
   - 'clean_files': a mapping path -> code with:
     * Hallucinated files entirely REMOVED
     * Suspicious blocks REMOVED or commented with TODO
   - 'issues': a list of issues found

Return only valid JSON. Be strict - when in doubt, REMOVE code."""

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
            
            result = json.loads(raw)
            
            # Validate result structure
            if "clean_files" not in result:
                result["clean_files"] = java_source_files
            if "issues" not in result:
                result["issues"] = []
            
            return {
                "success": True,
                "clean_files": result.get("clean_files", java_source_files),
                "issues": result.get("issues", []),
                "raw_response": raw
            }
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse reviewer JSON response: {e}")
            logger.error(f"Raw response: {raw[:500]}")
            return {
                "success": False,
                "clean_files": java_source_files,  # Keep original on error
                "issues": [{
                    "file": "*",
                    "type": "REVIEW_FAILED",
                    "severity": "HIGH",
                    "description": f"Reviewer response was not valid JSON: {str(e)}",
                    "suggested_fix": "Inspect raw reviewer output manually."
                }],
                "raw_response": raw
            }
        except Exception as e:
            logger.error(f"Error in LLM review: {e}", exc_info=True)
            return {
                "success": False,
                "clean_files": java_source_files,  # Keep original on error
                "issues": [{
                    "file": "*",
                    "type": "REVIEW_ERROR",
                    "severity": "HIGH",
                    "description": f"Review failed due to error: {str(e)}",
                    "suggested_fix": "Check logs for details"
                }],
                "error": str(e)
            }
    
    def _prepare_files_snippet(self, java_files: Dict[str, str], max_chars_per_file: int = 3000) -> str:
        """Prepare files snippet, truncating very long files"""
        files_data = {}
        for path, code in java_files.items():
            if len(code) > max_chars_per_file:
                files_data[path] = code[:max_chars_per_file] + f"\n\n... [truncated, original length: {len(code)} chars]"
            else:
                files_data[path] = code
        return json.dumps(files_data, indent=2)
    
    def _format_program_summary(self, summary: Any) -> str:
        """Format program summary dict to readable text"""
        if isinstance(summary, dict):
            purpose = summary.get("purpose", "Unknown")
            key_findings = summary.get("key_findings", [])
            complexity = summary.get("complexity_level") or summary.get("complexity") or "Unknown"
            
            text = f"Purpose: {purpose}\n"
            text += f"Complexity: {complexity}\n"
            text += f"Key Findings:\n"
            for finding in key_findings[:10]:  # Limit to first 10
                text += f"  - {finding}\n"
            
            return text
        
        # Fallback for plain strings or other types
        return f"Purpose/Notes: {str(summary)[:300]}"
    
    def review(
        self,
        java_code: str,
        file_path: str,
        blueprint: Dict[str, Any],
        program_summary: Any,
        ir_program: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Review Java code against blueprint and program summary.
        
        Returns:
            Dictionary with review results including:
            - is_valid: bool
            - issues: List of issues found
            - confidence: float (0-1)
            - recommendations: List of recommendations
        """
        system_prompt = """You are an expert code reviewer specializing in COBOL to Java modernization.
Your task is to review Java code generated from COBOL and identify:
1. Hallucinations (code not present in original COBOL)
2. Logic drift (code that doesn't match COBOL semantics)
3. Missing mappings (COBOL features not properly converted)
4. Structural mismatches (code doesn't match the design blueprint)
5. Incorrect COBOL data type handling (CRITICAL - flag as HIGH severity)

COBOL DATA TYPE HANDLING RULES (Flag as HIGH severity):
- Code parsing fixed-format COBOL records MUST use CobolParser utility class
- Flag manual substring() for COBOL fields -> should use CobolParser.parseString()
- Flag manual Integer.parseInt() on COBOL fields -> should use CobolParser.parseInt()
- Flag use of double for PIC 9(n)V9(m) fields -> MUST use BigDecimal with CobolParser.parseDecimal()
- Flag manual decimal insertion (dividing by 100, etc.) -> use CobolParser.parseDecimal() with movePointLeft()
- Flag missing import: 'import com.codeconversion.cobol.util.CobolParser;'
- Example WRONG: double price = Double.parseDouble(line.substring(40, 47)) / 100.0;
- Example CORRECT: BigDecimal price = CobolParser.parseDecimal(line, 40, 7, 2);

Return STRICT JSON only with this structure:
{
    "is_valid": true/false,
    "confidence": 0.0-1.0,
    "issues": [
        {
            "type": "HALLUCINATION|LOGIC_DRIFT|MISSING_MAPPING|STRUCTURAL_MISMATCH|DATA_TYPE_ERROR",
            "severity": "CRITICAL|HIGH|MEDIUM|LOW",
            "line_numbers": [int, ...],
            "description": "detailed description",
            "evidence": "code snippet or explanation",
            "recommendation": "how to fix"
        }
    ],
    "summary": "overall assessment"
}"""

        # Prepare context
        blueprint_summary = self._summarize_blueprint(blueprint)
        summary_text = self._summarize_program_summary(program_summary)
        ir_summary = self._summarize_ir(ir_program)
        
        user_prompt = f"""Review the following Java code against the design blueprint and program summary.

JAVA FILE: {file_path}
```java
{java_code[:5000]}  // Truncated for review
```

DESIGN BLUEPRINT SUMMARY:
{blueprint_summary}

PROGRAM SUMMARY:
{summary_text}

IR SUMMARY:
{ir_summary}

Analyze the code and identify any issues. Return only valid JSON."""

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
            
            import json
            review_result = json.loads(raw)
            
            return {
                "success": True,
                "file_path": file_path,
                "review": review_result
            }
        except Exception as e:
            logger.error(f"Error in LLM review for {file_path}: {e}", exc_info=True)
            return {
                "success": False,
                "file_path": file_path,
                "error": str(e),
                "review": {
                    "is_valid": False,
                    "confidence": 0.0,
                    "issues": [{
                        "type": "REVIEW_ERROR",
                        "severity": "HIGH",
                        "description": f"Failed to review code: {str(e)}"
                    }],
                    "summary": "Review failed due to error"
                }
            }
    
    def _summarize_blueprint(self, blueprint: Dict[str, Any]) -> str:
        """Create a concise summary of the blueprint"""
        artifact_type = blueprint.get("artifact_type", "UNKNOWN")
        base_package = blueprint.get("base_package", "")
        entities = blueprint.get("entities", [])
        services = blueprint.get("services", [])
        endpoints = blueprint.get("rest_endpoints", [])
        batch_jobs = blueprint.get("batch_jobs", [])
        
        summary = f"Artifact Type: {artifact_type}\n"
        summary += f"Base Package: {base_package}\n"
        summary += f"Entities: {len(entities)}\n"
        for ent in entities[:5]:
            summary += f"  - {ent.get('name', 'Unknown')}\n"
        summary += f"Services: {len(services)}\n"
        for svc in services[:5]:
            summary += f"  - {svc.get('name', 'Unknown')}\n"
        summary += f"REST Endpoints: {len(endpoints)}\n"
        summary += f"Batch Jobs: {len(batch_jobs)}\n"
        
        return summary
    
    def _summarize_program_summary(self, summary: Any) -> str:
        """Create a concise summary of the program summary (dict or str)."""
        if isinstance(summary, dict):
            purpose = summary.get("purpose", "Unknown")
            key_findings = summary.get("key_findings", [])
            complexity = summary.get("complexity_level") or summary.get("complexity") or "Unknown"
            
            summary_text = f"Purpose: {purpose}\n"
            summary_text += f"Complexity: {complexity}\n"
            summary_text += f"Key Findings: {len(key_findings)}\n"
            for finding in key_findings[:5]:
                summary_text += f"  - {finding}\n"
            return summary_text
        
        # Fallback for plain strings or other types
        return f"Purpose/Notes: {str(summary)[:300]}"

    
    def _summarize_ir(self, ir_program: Dict[str, Any]) -> str:
        """Create a concise summary of the IR"""
        program_name = ir_program.get("program_name", "UNKNOWN")
        records = ir_program.get("data_model", {}).get("records", [])
        files = ir_program.get("io", {}).get("files", [])
        paragraphs = ir_program.get("control_flow", {}).get("paragraphs", [])
        
        summary = f"Program: {program_name}\n"
        summary += f"Records: {len(records)}\n"
        summary += f"Files: {len(files)}\n"
        for f in files[:5]:
            summary += f"  - {f.get('name', 'Unknown')} ({f.get('role', 'Unknown')})\n"
        summary += f"Paragraphs: {len(paragraphs)}\n"
        
        return summary


# ============================================================================
# Fixer Agent
# ============================================================================

class JavaCodeFixer:
    """Agent that fixes hallucinated or problematic code"""
    
    def __init__(self, llm: Optional[BaseChatModel] = None):
        self.llm = get_llm(llm_client=llm)
    
    def fix(
        self,
        java_code: str,
        file_path: str,
        issues: List[Dict[str, Any]],
        blueprint: Dict[str, Any],
        program_summary: Any,
        ir_program: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:

        """
        Fix issues in Java code based on review findings.
        
        Returns:
            Dictionary with:
            - success: bool
            - fixed_code: str (or original if no fixes needed)
            - fixes_applied: List of fixes
        """
        if not issues:
            return {
                "success": True,
                "fixed_code": java_code,
                "fixes_applied": []
            }
        
        system_prompt = """You are an expert Java code fixer specializing in COBOL modernization.
Your task is to fix hallucinated or problematic code by:
1. Removing code that doesn't match the blueprint or COBOL intent
2. Fixing logic drift to match COBOL semantics
3. Adding missing mappings ONLY when clearly implied by IR/blueprint
4. Correcting structural mismatches

STRICT CONSTRAINTS (do NOT violate these):
- Do NOT introduce new file names not present in IR or blueprint
- Do NOT introduce new network calls (HTTP clients, DB connections) not mentioned in IR/summary
- Do NOT introduce new business computations unrelated to COBOL logic
- When in doubt, REMOVE suspicious code rather than keeping it
- You must NOT invent new behaviour

Return STRICT JSON only with this structure:
{
    "fixed_code": "the corrected Java code",
    "fixes_applied": [
        {
            "issue_type": "type of issue fixed",
            "description": "what was fixed",
            "line_numbers": [int, ...]
        }
    ],
    "notes": "any additional notes"

}"""

        issues_text = "\n".join([
            f"- {issue.get('type', 'UNKNOWN')}: {issue.get('description', '')}"
            for issue in issues[:10]  # Limit to first 10 issues
        ])

        ir_summary = ""
        if ir_program is not None:
            # reuse reviewer-style IR summary
            program_name = ir_program.get("program_name", "UNKNOWN")
            records = ir_program.get("data_model", {}).get("records", [])
            files = ir_program.get("io", {}).get("files", [])
            paragraphs = ir_program.get("control_flow", {}).get("paragraphs", [])
            ir_summary = (
                f"Program: {program_name}\n"
                f"Records: {len(records)}\n"
                f"Files: {len(files)}\n"
                f"Paragraphs: {len(paragraphs)}\n"
            )

        
        user_prompt = f"""Fix the following Java code based on the identified issues.

JAVA FILE: {file_path}
```java
{java_code[:8000]}  // Truncated for fixing
```

ISSUES TO FIX:
{issues_text}

DESIGN BLUEPRINT:
{self._summarize_blueprint(blueprint)}

PROGRAM SUMMARY:
{self._summarize_program_summary(program_summary)}

IR SUMMARY:
{ir_summary or 'Not provided'}

Fix the code and return only valid JSON with the fixed code."""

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
            
            import json
            fix_result = json.loads(raw)
            
            return {
                "success": True,
                "file_path": file_path,
                "fixed_code": fix_result.get("fixed_code", java_code),
                "fixes_applied": fix_result.get("fixes_applied", []),
                "notes": fix_result.get("notes", "")
            }
        except Exception as e:
            logger.error(f"Error fixing code for {file_path}: {e}", exc_info=True)
            return {
                "success": False,
                "file_path": file_path,
                "error": str(e),
                "fixed_code": java_code,  # Return original on error
                "fixes_applied": []
            }
    
    def _summarize_blueprint(self, blueprint: Dict[str, Any]) -> str:
        """Create a concise summary of the blueprint"""
        artifact_type = blueprint.get("artifact_type", "UNKNOWN")
        base_package = blueprint.get("base_package", "")
        services = blueprint.get("services", [])
        
        summary = f"Artifact Type: {artifact_type}\n"
        summary += f"Base Package: {base_package}\n"
        summary += f"Services: {len(services)}\n"
        
        return summary
    
    def _summarize_program_summary(self, summary: Dict[str, Any]) -> str:
        if isinstance(summary, dict):
            purpose = summary.get("purpose", "Unknown")
            return f"Purpose: {purpose}"
        return f"Purpose: {str(summary)[:200]}"



# ============================================================================
# Main Review Pipeline
# ============================================================================

def review_java_code(
    java_source_files: Dict[str, str],
    blueprint: Dict[str, Any],
    program_summary: Any,
    ir_program: Dict[str, Any],
    llm: Optional[BaseChatModel] = None,
    apply_fixes: bool = False
) -> Dict[str, Any]:
    """
    Complete review pipeline: structural filter + LLM review + optional fixes.
    
    Args:
        java_source_files: Dict of file path -> Java code
        blueprint: Design blueprint
        program_summary: Program summary
        ir_program: IR program data
        llm: Optional LLM client
        apply_fixes: Whether to apply fixes automatically
    
    Returns:
        Dictionary with review results
    """
    # Step 1: Structural filter
    logger.info("Starting Java code review pipeline")
    logger.info(f"Input: {len(java_source_files)} Java files")
    
    state: StructuralState = {
        "java_source_files": java_source_files,
        "java_design_blueprint": blueprint,
        "ir_program": ir_program
    }
    
    state = structural_filter_java(state)
    filtered_files = state["java_source_files_structural_filtered"]
    structural_issues = state["structural_issues"]
    
    logger.info(f"Structural filter: {len(filtered_files)} files passed, "
                f"{len(structural_issues)} issues found")
    
    # Step 2: LLM review for remaining files
    reviewer = JavaCodeReviewer(llm)
    review_results = []
    
    for file_path, code in filtered_files.items():
        logger.info(f"Reviewing {file_path}...")
        review_result = reviewer.review(
            java_code=code,
            file_path=file_path,
            blueprint=blueprint,
            program_summary=program_summary,
            ir_program=ir_program
        )
        review_results.append(review_result)
    
    # Step 3: Optional fixes
    fixed_files = {}
    if apply_fixes:
        fixer = JavaCodeFixer(llm)
        for review_result in review_results:
            if not review_result.get("success"):
                continue
            
            review = review_result.get("review", {})
            issues = review.get("issues", [])
            
            if issues:
                file_path = review_result["file_path"]
                original_code = filtered_files.get(file_path, "")
                
                logger.info(f"Fixing {file_path}...")
                fix_result = fixer.fix(
                    java_code=original_code,
                    file_path=file_path,
                    issues=issues,
                    blueprint=blueprint,
                    program_summary=program_summary,
                    ir_program=ir_program

                )
                
                if fix_result.get("success"):
                    fixed_files[file_path] = fix_result["fixed_code"]
    
    return {
        "success": True,
        "structural_filter": {
            "files_before": len(java_source_files),
            "files_after": len(filtered_files),
            "issues": structural_issues
        },
        "llm_reviews": review_results,
        "fixed_files": fixed_files if apply_fixes else {},
        "summary": {
            "total_files": len(java_source_files),
            "filtered_files": len(filtered_files),
            "dropped_files": len(java_source_files) - len(filtered_files),
            "reviewed_files": len(review_results),
            "files_with_issues": sum(1 for r in review_results 
                                    if r.get("review", {}).get("issues"))
        }
    }

