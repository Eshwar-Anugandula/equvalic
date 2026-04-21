#!/usr/bin/env python3
"""
AST Preservation Validator

Validates that simplified AST preserves all essential semantic information
by comparing original vs simplified AST and checking for critical data loss.
"""

import json
import sys
from pathlib import Path
from typing import Dict, Any, Set, List, Tuple


class ASTPreservationValidator:
    """Validates that AST simplification preserves semantic information"""
    
    def __init__(self):
        self.critical_types = {
            # Program structure
            "program", "programUnit", "identificationDivision",
            "dataDivision", "procedureDivision", "environmentDivision",
            
            # Data definitions
            "dataDescriptionEntry", "dataItem", "workingStorageSection",
            "fileSection", "linkageSection",
            
            # Control flow
            "ifStatement", "performStatement", "goToStatement",
            "callStatement", "evaluateStatement",
            
            # Operations
            "moveStatement", "computeStatement", "addStatement",
            "subtractStatement", "multiplyStatement", "divideStatement",
            "acceptStatement", "displayStatement",
            
            # Paragraphs and sections
            "paragraph", "section", "procedureName",
            
            # Conditions
            "condition", "conditionName"
        }
        
        self.critical_fields = {
            "name", "value", "programName", "dataName",
            "level", "picture", "occurs", "redefines"
        }
    
    def extract_semantic_info(self, ast: Any, path: str = "root") -> Dict[str, Any]:
        """Extract all semantic information from AST"""
        info = {
            "node_types": set(),
            "critical_nodes": [],
            "data_items": [],
            "paragraphs": [],
            "operations": [],
            "control_flow": [],
            "field_values": {}
        }
        
        self._traverse(ast, info, path)
        return info
    
    def _traverse(self, node: Any, info: Dict, path: str):
        """Recursively traverse AST and collect semantic info"""
        if isinstance(node, dict):
            node_type = node.get("type", "")
            
            # Track all node types
            if node_type:
                info["node_types"].add(node_type)
            
            # Track critical nodes
            if node_type in self.critical_types:
                node_info = {
                    "type": node_type,
                    "path": path
                }
                
                # Extract critical fields
                for field in self.critical_fields:
                    if field in node:
                        node_info[field] = node[field]
                
                info["critical_nodes"].append(node_info)
                
                # Categorize by type
                if "data" in node_type.lower() or node_type == "dataDescriptionEntry":
                    info["data_items"].append(node_info)
                elif "paragraph" in node_type.lower() or "section" in node_type.lower():
                    info["paragraphs"].append(node_info)
                elif any(op in node_type.lower() for op in ["move", "compute", "add", "subtract", "multiply", "divide", "accept", "display"]):
                    info["operations"].append(node_info)
                elif any(cf in node_type.lower() for cf in ["if", "perform", "goto", "call", "evaluate"]):
                    info["control_flow"].append(node_info)
            
            # Track field values
            for field in self.critical_fields:
                if field in node:
                    if field not in info["field_values"]:
                        info["field_values"][field] = []
                    info["field_values"][field].append({
                        "value": node[field],
                        "path": path,
                        "type": node_type
                    })
            
            # Recurse into children
            if "children" in node:
                for i, child in enumerate(node["children"]):
                    self._traverse(child, info, f"{path}.children[{i}]")
            
            # Recurse into other dict values
            for key, value in node.items():
                if key not in ["children", "type"]:
                    self._traverse(value, info, f"{path}.{key}")
        
        elif isinstance(node, list):
            for i, item in enumerate(node):
                self._traverse(item, info, f"{path}[{i}]")
    
    def compare_asts(self, original_info: Dict, simplified_info: Dict) -> Dict[str, Any]:
        """Compare original vs simplified AST semantic information"""
        comparison = {
            "preserved": {},
            "lost": {},
            "warnings": [],
            "critical_issues": [],
            "summary": {}
        }
        
        # Compare node types
        original_types = original_info["node_types"]
        simplified_types = simplified_info["node_types"]
        lost_types = original_types - simplified_types
        
        # Check if critical types are lost
        lost_critical = lost_types & self.critical_types
        if lost_critical:
            comparison["critical_issues"].append({
                "issue": "Critical node types lost",
                "types": list(lost_critical)
            })
        
        comparison["preserved"]["node_types"] = len(simplified_types)
        comparison["lost"]["node_types"] = len(lost_types)
        
        # Compare critical nodes
        original_critical = len(original_info["critical_nodes"])
        simplified_critical = len(simplified_info["critical_nodes"])
        
        comparison["preserved"]["critical_nodes"] = simplified_critical
        comparison["lost"]["critical_nodes"] = original_critical - simplified_critical
        
        if simplified_critical < original_critical * 0.9:  # Lost more than 10%
            comparison["warnings"].append(
                f"Lost {original_critical - simplified_critical} critical nodes "
                f"({(1 - simplified_critical/original_critical)*100:.1f}%)"
            )
        
        # Compare data items
        original_data = len(original_info["data_items"])
        simplified_data = len(simplified_info["data_items"])
        
        comparison["preserved"]["data_items"] = simplified_data
        comparison["lost"]["data_items"] = original_data - simplified_data
        
        if simplified_data < original_data:
            comparison["critical_issues"].append({
                "issue": "Data items lost",
                "count": original_data - simplified_data
            })
        
        # Compare paragraphs
        original_para = len(original_info["paragraphs"])
        simplified_para = len(simplified_info["paragraphs"])
        
        comparison["preserved"]["paragraphs"] = simplified_para
        comparison["lost"]["paragraphs"] = original_para - simplified_para
        
        if simplified_para < original_para:
            comparison["critical_issues"].append({
                "issue": "Paragraphs/sections lost",
                "count": original_para - simplified_para
            })
        
        # Compare operations
        original_ops = len(original_info["operations"])
        simplified_ops = len(simplified_info["operations"])
        
        comparison["preserved"]["operations"] = simplified_ops
        comparison["lost"]["operations"] = original_ops - simplified_ops
        
        if simplified_ops < original_ops:
            comparison["critical_issues"].append({
                "issue": "Operations lost",
                "count": original_ops - simplified_ops
            })
        
        # Compare control flow
        original_cf = len(original_info["control_flow"])
        simplified_cf = len(simplified_info["control_flow"])
        
        comparison["preserved"]["control_flow"] = simplified_cf
        comparison["lost"]["control_flow"] = original_cf - simplified_cf
        
        if simplified_cf < original_cf:
            comparison["critical_issues"].append({
                "issue": "Control flow statements lost",
                "count": original_cf - simplified_cf
            })
        
        # Compare field values
        for field in self.critical_fields:
            original_values = len(original_info["field_values"].get(field, []))
            simplified_values = len(simplified_info["field_values"].get(field, []))
            
            if field not in comparison["preserved"]:
                comparison["preserved"][field] = simplified_values
                comparison["lost"][field] = original_values - simplified_values
            
            if simplified_values < original_values:
                comparison["warnings"].append(
                    f"Lost {original_values - simplified_values} '{field}' field values"
                )
        
        # Generate summary
        total_preserved = sum(comparison["preserved"].values())
        total_lost = sum(comparison["lost"].values())
        total = total_preserved + total_lost
        
        comparison["summary"] = {
            "total_semantic_elements": total,
            "preserved": total_preserved,
            "lost": total_lost,
            "preservation_rate": (total_preserved / total * 100) if total > 0 else 0,
            "is_safe": len(comparison["critical_issues"]) == 0,
            "has_warnings": len(comparison["warnings"]) > 0
        }
        
        return comparison
    
    def validate_files(self, original_path: Path, simplified_path: Path) -> Dict[str, Any]:
        """Validate preservation between two AST files"""
        # Load ASTs
        with open(original_path, 'r') as f:
            original_ast = json.load(f)
        
        with open(simplified_path, 'r') as f:
            simplified_ast = json.load(f)
        
        # Extract semantic info
        print("🔍 Analyzing original AST...")
        original_info = self.extract_semantic_info(original_ast)
        
        print("🔍 Analyzing simplified AST...")
        simplified_info = self.extract_semantic_info(simplified_ast)
        
        # Compare
        print("⚖️  Comparing ASTs...")
        comparison = self.compare_asts(original_info, simplified_info)
        
        return comparison
    
    def print_report(self, comparison: Dict[str, Any]):
        """Print validation report"""
        print("\n" + "=" * 80)
        print("📊 AST PRESERVATION VALIDATION REPORT")
        print("=" * 80)
        
        summary = comparison["summary"]
        
        # Overall status
        if summary["is_safe"]:
            print("✅ STATUS: SAFE - All critical semantic information preserved")
        else:
            print("⚠️  STATUS: ISSUES DETECTED - Review critical issues below")
        
        print(f"\n📈 Preservation Rate: {summary['preservation_rate']:.1f}%")
        print(f"   Total Elements: {summary['total_semantic_elements']}")
        print(f"   Preserved: {summary['preserved']}")
        print(f"   Lost: {summary['lost']}")
        
        # Critical issues
        if comparison["critical_issues"]:
            print("\n🚨 CRITICAL ISSUES:")
            for issue in comparison["critical_issues"]:
                print(f"   ❌ {issue['issue']}")
                if 'types' in issue:
                    print(f"      Types: {', '.join(issue['types'])}")
                if 'count' in issue:
                    print(f"      Count: {issue['count']}")
        
        # Warnings
        if comparison["warnings"]:
            print("\n⚠️  WARNINGS:")
            for warning in comparison["warnings"]:
                print(f"   • {warning}")
        
        # Detailed breakdown
        print("\n📋 DETAILED BREAKDOWN:")
        print(f"   Node Types: {comparison['preserved']['node_types']} preserved, {comparison['lost']['node_types']} lost")
        print(f"   Critical Nodes: {comparison['preserved']['critical_nodes']} preserved, {comparison['lost']['critical_nodes']} lost")
        print(f"   Data Items: {comparison['preserved']['data_items']} preserved, {comparison['lost']['data_items']} lost")
        print(f"   Paragraphs: {comparison['preserved']['paragraphs']} preserved, {comparison['lost']['paragraphs']} lost")
        print(f"   Operations: {comparison['preserved']['operations']} preserved, {comparison['lost']['operations']} lost")
        print(f"   Control Flow: {comparison['preserved']['control_flow']} preserved, {comparison['lost']['control_flow']} lost")
        
        print("\n" + "=" * 80)
        
        if summary["is_safe"]:
            print("✅ CONCLUSION: Simplified AST is safe to use for code generation")
        else:
            print("⚠️  CONCLUSION: Review issues before using simplified AST")
        
        print("=" * 80 + "\n")


def main():
    if len(sys.argv) < 3:
        print("Usage: python validate_ast_preservation.py <original_ast.json> <simplified_ast.json>")
        print("\nExample:")
        print("  python backend_engine_cbl_java/utils/validate_ast_preservation.py \\")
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
    
    validator = ASTPreservationValidator()
    comparison = validator.validate_files(original_path, simplified_path)
    validator.print_report(comparison)
    
    # Exit with error code if critical issues found
    if not comparison["summary"]["is_safe"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
