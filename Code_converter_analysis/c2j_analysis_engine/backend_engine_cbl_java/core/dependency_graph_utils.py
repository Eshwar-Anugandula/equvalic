"""
Dependency Graph Utilities
--------------------------

Helpers for loading, pruning, and saving COBOL dependency graphs so that
Stage 3 (blueprint design) can stay within LLM context limits.
Also provides enhance_dependency_graph for rule-based IR enhancement.
"""

from __future__ import annotations

import json
import time
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from utils.system_logging import SystemLogger

logger = SystemLogger("core.dependency_graph_utils")


def load_dependency_graph(path: Path) -> Optional[Dict[str, Any]]:
    """Safely load dependency_graph.json."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        logger.warning(f"Dependency graph not found at {path}")
    except json.JSONDecodeError as exc:
        logger.warning(f"Unable to parse dependency graph {path}: {exc}")
    return None


def save_dependency_graph(graph: Dict[str, Any], path: Path) -> None:
    """Persist a dependency graph to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(graph, f, indent=2)


def prune_dependency_graph(
    graph: Dict[str, Any],
    root_program: Optional[str],
    max_hops: int = 1,
    max_programs: Optional[int] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Return a pruned copy of the dependency graph limited to nearby neighbors.

    Args:
        graph: Original dependency graph dictionary.
        root_program: Program to treat as the starting node.
        max_hops: How many call hops (depth) to retain.
        max_programs: Optional cap on number of programs to include.

    Returns:
        (pruned_graph, summary_dict)
    """
    if not graph:
        return {}, {"kept_nodes": 0, "total_nodes": 0}

    programs = graph.get("programs", [])
    calls = graph.get("calls", {})
    files = graph.get("files", {})

    root = root_program or (programs[0] if programs else None)
    if not root:
        return graph, {"kept_nodes": len(programs), "total_nodes": len(programs), "root_program": None}

    queue = deque([(root, 0)])
    visited_order = []
    visited = set()
    max_programs = int(max_programs) if max_programs not in (None, "") else None
    max_hops = max(0, int(max_hops))

    while queue:
        node, depth = queue.popleft()
        if node in visited:
            continue
        visited.add(node)
        visited_order.append(node)
        if max_programs and len(visited_order) >= max_programs:
            break
        if depth < max_hops:
            for callee in calls.get(node, []):
                if callee not in visited:
                    queue.append((callee, depth + 1))

    if not visited_order:
        visited_order.append(root)

    pruned_programs = [p for p in programs if p in visited or p == root]
    if root not in pruned_programs:
        pruned_programs.insert(0, root)

    pruned_calls = {
        program: [callee for callee in calls.get(program, []) if callee in visited]
        for program in pruned_programs
        if program in calls
    }
    pruned_files = {
        program: files.get(program, [])
        for program in pruned_programs
        if program in files
    }

    metadata = dict(graph.get("metadata", {}))
    metadata.setdefault("pruning", {})
    metadata["pruning"].update(
        {
            "enabled": True,
            "max_hops": max_hops,
            "max_programs": max_programs,
            "root_program": root,
            "kept_nodes": len(pruned_programs),
            "total_nodes": len(programs),
        }
    )

    pruned_graph = {
        "programs": pruned_programs,
        "calls": pruned_calls,
        "files": pruned_files,
        "metadata": metadata,
    }

    return pruned_graph, metadata["pruning"]


# ---------------------------------------------------------------------------
# Dependency Graph Enhancement (rule-based, no LLM)
# Extracted from cobol_program_summarizer to avoid importing java_design_agent.
# ---------------------------------------------------------------------------


def _extract_variables_from_ast(ast_node: Dict[str, Any]) -> List[str]:
    """Recursively extract variable names from AST node"""
    variables = []

    if not isinstance(ast_node, dict):
        return variables

    node_type = ast_node.get("type", "")

    # Look for identifier nodes
    if node_type == "terminal":
        symbol_name = ast_node.get("symbolName", "")
        if symbol_name == "IDENTIFIER":
            text = ast_node.get("text", "").strip()
            if text:
                variables.append(text)

    # Look for dataName nodes
    if node_type in ["dataName", "qualifiedDataName"]:
        children = ast_node.get("children", [])
        for child in children:
            if isinstance(child, dict):
                child_type = child.get("type", "")
                if child_type == "terminal":
                    symbol_name = child.get("symbolName", "")
                    if symbol_name == "IDENTIFIER":
                        text = child.get("text", "").strip()
                        if text:
                            variables.append(text)

    # Recursively search children
    children = ast_node.get("children", [])
    if isinstance(children, list):
        for child in children:
            variables.extend(_extract_variables_from_ast(child))

    return list(set(variables))


def enhance_dependency_graph(
    ir_data: Dict[str, Any],
    dep_graph: Dict[str, Any],
    summary: Dict[str, Any],
    output_dir: Path,
    project_name: str,
) -> Dict[str, Any]:
    """
    Enhance dependency graph with insights from IR and summary.
    Optimized version with reduced nested loops and better data structures.

    Args:
        ir_data: IR.json content
        dep_graph: Current dependency graph
        summary: Generated program summary
        output_dir: Directory to save enhanced graph
        project_name: Project name

    Returns:
        Enhanced dependency graph dictionary
    """
    enhanced_graph = dep_graph.copy()
    program_name = ir_data.get("program_name", "UNKNOWN")

    # Initialize enhanced sections efficiently
    enhanced_graph.setdefault("data_dependencies", {})
    enhanced_graph.setdefault("control_flow_dependencies", {})
    enhanced_graph.setdefault("variable_usage", {})
    enhanced_graph.setdefault("paragraph_dependencies", {})

    # Cache frequently accessed data
    control_flow = ir_data.get("control_flow", {})
    paragraphs = control_flow.get("paragraphs", [])
    data_model = ir_data.get("data_model", {})
    records = data_model.get("records", [])

    # Pre-build record name set for O(1) lookups
    record_names = {r.get("name", "") for r in records if r.get("name")}

    # Map variables to paragraphs where they're used (use sets for faster lookups)
    variable_usage_map: Dict[str, set] = {}
    paragraph_statements: Dict[str, List[Dict[str, Any]]] = {}
    para_deps: Dict[str, set] = {}

    # Single pass through paragraphs to extract all data
    for para in paragraphs:
        para_name = para.get("name", "")
        if not para_name:
            continue

        statements = para.get("statements", [])
        paragraph_statements[para_name] = statements
        para_deps[para_name] = set()

        # Extract variables and dependencies in one pass
        for stmt in statements:
            stype = stmt.get("stype", "")
            data = stmt.get("data", {})

            variables = []

            if stype == "DISPLAY":
                operands = data.get("operands", [])
                variables.extend(
                    op.strip('"\'')
                    for op in operands
                    if op.strip('"\'') and not op.strip('"\'').startswith('"')
                )

            elif stype == "MOVE":
                source = data.get("source")
                target = data.get("target")
                if source:
                    variables.append(source)
                if target:
                    variables.append(target)

            elif stype == "COMPUTE":
                raw = data.get("raw", {})
                variables.extend(_extract_variables_from_ast(raw))

            elif stype == "EVALUATE":
                condition = data.get("condition")
                if condition:
                    variables.append(condition)
                when_clauses = data.get("when_clauses", [])
                variables.extend(
                    clause.get("condition")
                    for clause in when_clauses
                    if clause.get("condition")
                )

            elif stype == "IF":
                raw = data.get("raw", {})
                variables.extend(_extract_variables_from_ast(raw))

            elif stype == "PERFORM":
                target_para = data.get("paragraph")
                if target_para:
                    para_deps[para_name].add(target_para)

            for var in variables:
                if var:
                    variable_usage_map.setdefault(var, set()).add(para_name)

    # Convert sets to lists for JSON serialization
    enhanced_graph["variable_usage"][program_name] = {
        var: list(para_set) for var, para_set in variable_usage_map.items()
    }

    # Build paragraph dependencies structure
    if para_deps:
        para_deps_dict = enhanced_graph["paragraph_dependencies"].setdefault(
            program_name, {}
        )
        for para_name, deps in para_deps.items():
            para_deps_dict[para_name] = list(deps)

    # Extract data dependencies from IR data model
    data_dependencies = {
        record.get("name", ""): {
            "fields": [
                f.get("name", "") for f in record.get("fields", []) if f.get("name")
            ],
            "used_in_paragraphs": set(),
        }
        for record in records
        if record.get("name")
    }

    for para_name, statements in paragraph_statements.items():
        for stmt in statements:
            data = stmt.get("data", {})
            operands = data.get("operands", [])
            source = data.get("source")
            target = data.get("target")

            all_operands = [op.strip('"\'') for op in operands]
            if source:
                all_operands.append(source)
            if target:
                all_operands.append(target)

            for op_clean in all_operands:
                if op_clean in record_names:
                    data_dependencies[op_clean]["used_in_paragraphs"].add(para_name)

    enhanced_graph["data_dependencies"][program_name] = {
        rec_name: {
            "fields": rec_data["fields"],
            "used_in_paragraphs": list(rec_data["used_in_paragraphs"]),
        }
        for rec_name, rec_data in data_dependencies.items()
    }

    # Extract control flow dependencies
    control_flow_deps = {}
    entry_point = control_flow.get("entry_point")

    if entry_point:
        control_flow_deps["entry_point"] = entry_point
        control_flow_deps["paragraphs"] = {
            para_name: {
                "calls": [
                    stmt.get("data", {}).get("paragraph")
                    for stmt in statements
                    if stmt.get("stype") == "PERFORM"
                    and stmt.get("data", {}).get("paragraph")
                ],
                "statement_count": len(statements),
            }
            for para_name, statements in paragraph_statements.items()
            if para_name
        }

    enhanced_graph["control_flow_dependencies"][program_name] = control_flow_deps

    # Enhance with summary insights
    if summary:
        summary_deps = summary.get("dependencies", {})
        summary_io = summary.get("io_operations", {})
        summary_control = summary.get("control_flow", {})

        summary_insights = enhanced_graph.setdefault("summary_insights", {})
        summary_insights[program_name] = {
            "called_programs": summary_deps.get("called_programs", []),
            "file_dependencies": summary_deps.get("file_dependencies", []),
            "external_dependencies": summary_deps.get("external_dependencies", []),
            "io_operations": summary_io.get("operations", []),
            "flow_description": summary_control.get("flow_description", ""),
            "key_business_logic": summary.get("key_business_logic", []),
        }

        summary_called = summary_deps.get("called_programs", [])
        if summary_called:
            calls_dict = enhanced_graph.setdefault("calls", {})
            existing_calls = calls_dict.get(program_name, [])
            calls_set = (
                set(existing_calls)
                if isinstance(existing_calls, list)
                else existing_calls
            )
            calls_set.update(summary_called)
            enhanced_graph["calls"][program_name] = list(calls_set)

        summary_files = summary_deps.get("file_dependencies", [])
        if summary_files:
            files_dict = enhanced_graph.setdefault("files", {})
            existing_files = files_dict.get(program_name, [])
            files_set = (
                set(existing_files)
                if isinstance(existing_files, list)
                else existing_files
            )
            files_set.update(summary_files)
            enhanced_graph["files"][program_name] = list(files_set)

    # Add enhanced metadata
    metadata = enhanced_graph.setdefault("metadata", {})
    metadata["enhanced"] = True
    metadata["enhanced_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    metadata["enhancement_source"] = "IR_and_Summary"

    # Save enhanced dependency graph
    output_dir.mkdir(parents=True, exist_ok=True)
    enhanced_graph_path = output_dir / "dependency_graph.json"

    with open(enhanced_graph_path, "w", encoding="utf-8") as f:
        json.dump(enhanced_graph, f, indent=2, ensure_ascii=False)

    return enhanced_graph

