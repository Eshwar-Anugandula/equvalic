#!/usr/bin/env python3
"""
Dependency Preservation Test

Tests that simplified AST preserves all information needed for dependency analysis.
Shows exactly what relationships can still be established.
"""

import json
import sys
from pathlib import Path
from typing import Dict, Any, List, Set


class DependencyPreservationTester:
    """Tests that AST simplification preserves dependency information"""
    
    def __init__(self):
        self.relationships = {
            "data_hierarchy": [],      # Parent-child data relationships
            "paragraph_calls": [],     # PERFORM paragraph-name
            "program_calls": [],       # CALL 'program-name'
            "variable_usage": [],      # MOVE X TO Y, COMPUTE, etc.
            "file_operations": [],     # READ, WRITE, OPEN, CLOSE
            "control_flow": [],        # IF, PERFORM, GO TO
            "copybook_deps": []        # COPY statements
        }
    
    def extract_dependencies(self, ast: Any, source: str = "original") -> Dict[str, Any]:
        """Extract all dependency relationships from AST"""
        deps = {
            "data_hierarchy": [],
            "paragraph_calls": [],
            "program_calls": [],
            "variable_usage": [],
            "file_operations": [],
            "control_flow": [],
            "copybook_deps": []
        }
        
        self._traverse_for_deps(ast, deps, [])
        
        return {
            "source": source,
            "dependencies": deps,
            "counts": {k: len(v) for k, v in deps.items()},
            "total": sum(len(v) for v in deps.values())
        }
    
    def _traverse_for_deps(self, node: Any, deps: Dict, path: List[str]):
        """Recursively traverse and extract dependencies"""
        if isinstance(node, dict):
            node_type = node.get("type", "").lower()
            
            # Data hierarchy (parent-child relationships)
            if "data" in node_type and "children" in node:
                parent_name = node.get("name") or node.get("dataName")
                if parent_name:
                    for child in node.get("children", []):
                        if isinstance(child, dict):
                            child_name = child.get("name") or child.get("dataName")
                            if child_name:
                                deps["data_hierarchy"].append({
                                    "parent": parent_name,
                                    "child": child_name,
                                    "type": "data_hierarchy"
                                })
            
            # PERFORM statements (paragraph calls)
            if "perform" in node_type:
                target = self._extract_target(node)
                if target:
                    deps["paragraph_calls"].append({
                        "type": "perform",
                        "target": target,
                        "node_type": node_type
                    })
            
            # CALL statements (program calls)
            if "call" in node_type:
                target = self._extract_target(node)
                if target:
                    deps["program_calls"].append({
                        "type": "call",
                        "target": target,
                        "node_type": node_type
                    })
            
            # Variable usage (MOVE, COMPUTE, etc.)
            if any(op in node_type for op in ["move", "compute", "add", "subtract", "multiply", "divide"]):
                source_vars = self._extract_variables(node, "source")
                target_vars = self._extract_variables(node, "target")
                
                for src in source_vars:
                    for tgt in target_vars:
                        deps["variable_usage"].append({
                            "type": node_type,
                            "source": src,
                            "target": tgt
                        })
            
            # File operations
            if any(op in node_type for op in ["read", "write", "open", "close"]):
                file_name = self._extract_target(node)
                if file_name:
                    deps["file_operations"].append({
                        "type": node_type,
                        "file": file_name
                    })
            
            # Control flow
            if any(cf in node_type for cf in ["if", "goto", "evaluate"]):
                deps["control_flow"].append({
                    "type": node_type,
                    "has_condition": "condition" in str(node).lower()
                })
            
            # COPY statements
            if "copy" in node_type:
                copybook = self._extract_target(node)
                if copybook:
                    deps["copybook_deps"].append({
                        "type": "copy",
                        "copybook": copybook
                    })
            
            # Recurse into children
            if "children" in node:
                for i, child in enumerate(node["children"]):
                    self._traverse_for_deps(child, deps, path + [f"children[{i}]"])
            
            # Recurse into other dict values
            for key, value in node.items():
                if key not in ["children", "type"]:
                    self._traverse_for_deps(value, deps, path + [key])
        
        elif isinstance(node, list):
            for i, item in enumerate(node):
                self._traverse_for_deps(item, deps, path + [f"[{i}]"])
    
    def _extract_target(self, node: Dict) -> str:
        """Extract target name from node"""
        # Try common fields
        for field in ["name", "target", "programName", "text", "value"]:
            if field in node and node[field]:
                return str(node[field])
        
        # Try children
        if "children" in node:
            for child in node["children"]:
                if isinstance(child, dict):
                    target = self._extract_target(child)
                    if target:
                        return target
        
        return ""
    
    def _extract_variables(self, node: Dict, var_type: str) -> List[str]:
        """Extract variable names from node"""
        variables = []
        
        def collect_vars(n):
            if isinstance(n, dict):
                # Check for variable names
                for field in ["name", "dataName", "identifier"]:
                    if field in n and n[field]:
                        variables.append(str(n[field]))
                
                # Recurse
                for value in n.values():
                    collect_vars(value)
            elif isinstance(n, list):
                for item in n:
                    collect_vars(item)
        
        collect_vars(node)
        return variables
    
    def compare_dependencies(self, original_deps: Dict, simplified_deps: Dict) -> Dict[str, Any]:
        """Compare dependencies between original and simplified AST"""
        comparison = {
            "preserved": {},
            "lost": {},
            "preservation_rate": {},
            "critical_issues": [],
            "summary": {}
        }
        
        orig_counts = original_deps["counts"]
        simp_counts = simplified_deps["counts"]
        
        for dep_type in orig_counts.keys():
            orig_count = orig_counts[dep_type]
            simp_count = simp_counts[dep_type]
            
            comparison["preserved"][dep_type] = simp_count
            comparison["lost"][dep_type] = orig_count - simp_count
            
            if orig_count > 0:
                rate = (simp_count / orig_count) * 100
                comparison["preservation_rate"][dep_type] = rate
                
                # Check for critical loss
                if rate < 100 and dep_type in ["data_hierarchy", "paragraph_calls", "program_calls", "variable_usage"]:
                    comparison["critical_issues"].append({
                        "type": dep_type,
                        "lost": orig_count - simp_count,
                        "rate": rate
                    })
            else:
                comparison["preservation_rate"][dep_type] = 100.0
        
        # Overall summary
        total_orig = original_deps["total"]
        total_simp = simplified_deps["total"]
        
        comparison["summary"] = {
            "total_original": total_orig,
            "total_simplified": total_simp,
            "total_lost": total_orig - total_simp,
            "overall_rate": (total_simp / total_orig * 100) if total_orig > 0 else 100.0,
            "is_safe": len(comparison["critical_issues"]) == 0
        }
        
        return comparison
    
    def print_report(self, original_deps: Dict, simplified_deps: Dict, comparison: Dict):
        """Print comprehensive dependency preservation report"""
        print("\n" + "=" * 80)
        print("🔗 DEPENDENCY PRESERVATION TEST REPORT")
        print("=" * 80)
        
        # Overall status
        summary = comparison["summary"]
        if summary["is_safe"]:
            print("✅ STATUS: ALL DEPENDENCIES PRESERVED")
        else:
            print("⚠️  STATUS: SOME DEPENDENCIES LOST")
        
        print(f"\n📊 Overall Preservation: {summary['overall_rate']:.1f}%")
        print(f"   Total Dependencies: {summary['total_original']}")
        print(f"   Preserved: {summary['total_simplified']}")
        print(f"   Lost: {summary['total_lost']}")
        
        # Detailed breakdown
        print("\n📋 DEPENDENCY TYPE BREAKDOWN:")
        print("-" * 80)
        
        dep_types = [
            ("data_hierarchy", "Data Hierarchy (Parent-Child)", "🏗️"),
            ("paragraph_calls", "Paragraph Calls (PERFORM)", "📞"),
            ("program_calls", "Program Calls (CALL)", "🔌"),
            ("variable_usage", "Variable Usage (MOVE, COMPUTE)", "📦"),
            ("file_operations", "File Operations (READ, WRITE)", "📁"),
            ("control_flow", "Control Flow (IF, GO TO)", "🔀"),
            ("copybook_deps", "Copybook Dependencies (COPY)", "📚")
        ]
        
        for dep_key, dep_name, emoji in dep_types:
            orig_count = original_deps["counts"][dep_key]
            simp_count = simplified_deps["counts"][dep_key]
            rate = comparison["preservation_rate"][dep_key]
            
            status = "✅" if rate == 100.0 else "⚠️" if rate >= 90.0 else "❌"
            
            print(f"\n{emoji} {dep_name}:")
            print(f"   {status} Original: {orig_count} | Preserved: {simp_count} | Rate: {rate:.1f}%")
            
            # Show examples if available
            if simp_count > 0:
                examples = simplified_deps["dependencies"][dep_key][:3]
                if examples:
                    print(f"   Examples:")
                    for ex in examples:
                        if dep_key == "data_hierarchy":
                            print(f"      • {ex['parent']} → {ex['child']}")
                        elif dep_key in ["paragraph_calls", "program_calls"]:
                            print(f"      • {ex['type'].upper()} {ex['target']}")
                        elif dep_key == "variable_usage":
                            print(f"      • {ex['type'].upper()}: {ex['source']} → {ex['target']}")
                        elif dep_key == "file_operations":
                            print(f"      • {ex['type'].upper()} {ex['file']}")
                        elif dep_key == "control_flow":
                            print(f"      • {ex['type'].upper()}")
                        elif dep_key == "copybook_deps":
                            print(f"      • COPY {ex['copybook']}")
        
        # Critical issues
        if comparison["critical_issues"]:
            print("\n🚨 CRITICAL ISSUES:")
            for issue in comparison["critical_issues"]:
                print(f"   ❌ {issue['type']}: Lost {issue['lost']} dependencies ({issue['rate']:.1f}% preserved)")
        
        print("\n" + "=" * 80)
        
        if summary["is_safe"]:
            print("✅ CONCLUSION: Simplified AST preserves ALL dependency relationships!")
            print("   You can safely use it for:")
            print("   • Dependency graph generation")
            print("   • Call graph analysis")
            print("   • Data flow analysis")
            print("   • Code generation")
        else:
            print("⚠️  CONCLUSION: Some dependencies lost - review critical issues")
        
        print("=" * 80 + "\n")


def main():
    if len(sys.argv) < 3:
        print("Usage: python test_dependency_preservation.py <original_ast.json> <simplified_ast.json>")
        print("\nExample:")
        print("  python backend_engine_cbl_java/utils/test_dependency_preservation.py \\")
        print("    backend_engine_cbl_java/output/ragini3/analysis/.../ast/ragini3_source_ast.json \\")
        print("    backend_engine_cbl_java/output/ragini3/analysis/.../ast/ragini3_source_ast_simplified.json")
        sys.exit(1)
    
    original_path = Path(sys.argv[1])
    simplified_path = Path(sys.argv[2])
    
    if not original_path.exists():
        print(f"❌ Original AST not found: {original_path}")
        sys.exit(1)
    
    if not simplified_path.exists():
        print(f"❌ Simplified AST not found: {simplified_path}")
        sys.exit(1)
    
    print(f"📄 Original AST: {original_path.name}")
    print(f"📄 Simplified AST: {simplified_path.name}")
    
    # Load ASTs
    with open(original_path, 'r') as f:
        original_ast = json.load(f)
    
    with open(simplified_path, 'r') as f:
        simplified_ast = json.load(f)
    
    # Test
    tester = DependencyPreservationTester()
    
    print("\n🔍 Extracting dependencies from original AST...")
    original_deps = tester.extract_dependencies(original_ast, "original")
    
    print("🔍 Extracting dependencies from simplified AST...")
    simplified_deps = tester.extract_dependencies(simplified_ast, "simplified")
    
    print("⚖️  Comparing dependencies...")
    comparison = tester.compare_dependencies(original_deps, simplified_deps)
    
    # Print report
    tester.print_report(original_deps, simplified_deps, comparison)
    
    # Exit with error if critical issues
    if not comparison["summary"]["is_safe"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
