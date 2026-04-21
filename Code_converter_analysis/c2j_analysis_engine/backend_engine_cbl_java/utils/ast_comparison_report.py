"""
AST Comparison Report Generator

Compares different AST versions to show cleaning effectiveness:
1. Original AST (raw from Docker)
2. Transformed AST (IF/Data nesting applied)
3. Cleaned AST (location/comments removed)
4. Simplified AST (LLM-ready)
"""
import json
import sys
from pathlib import Path
from typing import Dict, Any, Tuple


def count_nodes(obj: Any, depth: int = 0) -> Tuple[int, int, int]:
    """
    Count nodes, max depth, and total keys in AST
    
    Returns:
        (node_count, max_depth, total_keys)
    """
    if isinstance(obj, dict):
        node_count = 1
        max_depth = depth
        total_keys = len(obj.keys())
        
        for value in obj.values():
            child_nodes, child_depth, child_keys = count_nodes(value, depth + 1)
            node_count += child_nodes
            max_depth = max(max_depth, child_depth)
            total_keys += child_keys
        
        return node_count, max_depth, total_keys
    
    elif isinstance(obj, list):
        node_count = 0
        max_depth = depth
        total_keys = 0
        
        for item in obj:
            child_nodes, child_depth, child_keys = count_nodes(item, depth)
            node_count += child_nodes
            max_depth = max(max_depth, child_depth)
            total_keys += child_keys
        
        return node_count, max_depth, total_keys
    
    else:
        return 0, depth, 0


def count_specific_keys(obj: Any, target_keys: set) -> Dict[str, int]:
    """Count occurrences of specific keys in AST"""
    counts = {key: 0 for key in target_keys}
    
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in target_keys:
                counts[key] += 1
            child_counts = count_specific_keys(value, target_keys)
            for k in target_keys:
                counts[k] += child_counts[k]
    
    elif isinstance(obj, list):
        for item in obj:
            child_counts = count_specific_keys(item, target_keys)
            for k in target_keys:
                counts[k] += child_counts[k]
    
    return counts


def analyze_ast_file(file_path: Path) -> Dict[str, Any]:
    """Analyze a single AST file"""
    if not file_path.exists():
        return None
    
    with open(file_path, 'r', encoding='utf-8') as f:
        ast_data = json.load(f)
    
    file_size = file_path.stat().st_size
    node_count, max_depth, total_keys = count_nodes(ast_data)
    
    # Count specific keys that should be removed during cleaning
    verbose_keys = {'location', 'comment', 'line', 'column', 'symbol', 'symbolName', 'compilationUnit'}
    key_counts = count_specific_keys(ast_data, verbose_keys)
    
    # Count terminal nodes
    terminal_count = 0
    if isinstance(ast_data, dict):
        def count_terminals(node):
            count = 0
            if isinstance(node, dict):
                if node.get('type') == 'terminal':
                    count += 1
                for child in node.get('children', []):
                    count += count_terminals(child)
            return count
        terminal_count = count_terminals(ast_data)
    
    return {
        'file_size': file_size,
        'node_count': node_count,
        'max_depth': max_depth,
        'total_keys': total_keys,
        'terminal_count': terminal_count,
        'verbose_key_counts': key_counts,
        'total_verbose_keys': sum(key_counts.values())
    }


def format_size(size_bytes: int) -> str:
    """Format file size in human-readable format"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.2f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.2f} MB"


def calculate_reduction(original: int, current: int) -> str:
    """Calculate percentage reduction"""
    if original == 0:
        return "N/A"
    reduction = ((original - current) / original) * 100
    return f"{reduction:.1f}%"


def generate_comparison_report(ast_dir: Path, output_file: Path = None):
    """
    Generate comparison report for all AST versions in a directory
    
    Args:
        ast_dir: Directory containing AST files
        output_file: Optional output file for report (default: print to console)
    """
    # Find AST files
    original_files = list(ast_dir.glob("*_original.json"))
    transformed_files = list(ast_dir.glob("*_transformed.json"))
    cleaned_files = list(ast_dir.glob("*_cleaned.json"))
    simplified_files = list(ast_dir.glob("*_simplified.json"))
    
    if not original_files:
        print(f"❌ No original AST files found in {ast_dir}")
        return
    
    report_lines = []
    report_lines.append("=" * 100)
    report_lines.append("AST CLEANING EFFECTIVENESS REPORT")
    report_lines.append("=" * 100)
    report_lines.append("")
    
    for original_file in original_files:
        base_name = original_file.stem.replace("_original", "")
        
        # Find corresponding files
        transformed_file = ast_dir / f"{base_name}_transformed.json"
        cleaned_file = ast_dir / f"{base_name}_cleaned.json"
        simplified_file = ast_dir / f"{base_name}_simplified.json"
        
        report_lines.append(f"📄 File: {base_name}")
        report_lines.append("-" * 100)
        
        # Analyze each version
        original_stats = analyze_ast_file(original_file)
        transformed_stats = analyze_ast_file(transformed_file) if transformed_file.exists() else None
        cleaned_stats = analyze_ast_file(cleaned_file) if cleaned_file.exists() else None
        simplified_stats = analyze_ast_file(simplified_file) if simplified_file.exists() else None
        
        if not original_stats:
            report_lines.append("❌ Could not analyze original file")
            report_lines.append("")
            continue
        
        # Original AST
        report_lines.append(f"1️⃣  ORIGINAL AST (raw from Docker)")
        report_lines.append(f"   File Size:      {format_size(original_stats['file_size'])}")
        report_lines.append(f"   Nodes:          {original_stats['node_count']:,}")
        report_lines.append(f"   Max Depth:      {original_stats['max_depth']}")
        report_lines.append(f"   Total Keys:     {original_stats['total_keys']:,}")
        report_lines.append(f"   Terminal Nodes: {original_stats['terminal_count']:,}")
        report_lines.append(f"   Verbose Keys:   {original_stats['total_verbose_keys']:,} (location, comment, etc.)")
        report_lines.append("")
        
        # Transformed AST
        if transformed_stats:
            report_lines.append(f"2️⃣  TRANSFORMED AST (IF/Data nesting applied)")
            report_lines.append(f"   File Size:      {format_size(transformed_stats['file_size'])} "
                              f"({calculate_reduction(original_stats['file_size'], transformed_stats['file_size'])} reduction)")
            report_lines.append(f"   Nodes:          {transformed_stats['node_count']:,} "
                              f"({calculate_reduction(original_stats['node_count'], transformed_stats['node_count'])} reduction)")
            report_lines.append(f"   Max Depth:      {transformed_stats['max_depth']} "
                              f"(depth change: {transformed_stats['max_depth'] - original_stats['max_depth']:+d})")
            report_lines.append("")
        
        # Cleaned AST
        if cleaned_stats:
            report_lines.append(f"3️⃣  CLEANED AST (location/comments removed)")
            report_lines.append(f"   File Size:      {format_size(cleaned_stats['file_size'])} "
                              f"({calculate_reduction(original_stats['file_size'], cleaned_stats['file_size'])} reduction)")
            report_lines.append(f"   Nodes:          {cleaned_stats['node_count']:,} "
                              f"({calculate_reduction(original_stats['node_count'], cleaned_stats['node_count'])} reduction)")
            report_lines.append(f"   Total Keys:     {cleaned_stats['total_keys']:,} "
                              f"({calculate_reduction(original_stats['total_keys'], cleaned_stats['total_keys'])} reduction)")
            report_lines.append(f"   Verbose Keys:   {cleaned_stats['total_verbose_keys']:,} "
                              f"(removed {original_stats['total_verbose_keys'] - cleaned_stats['total_verbose_keys']:,})")
            report_lines.append("")
        
        # Simplified AST
        if simplified_stats:
            report_lines.append(f"4️⃣  SIMPLIFIED AST (LLM-ready)")
            report_lines.append(f"   File Size:      {format_size(simplified_stats['file_size'])} "
                              f"({calculate_reduction(original_stats['file_size'], simplified_stats['file_size'])} reduction)")
            report_lines.append(f"   Nodes:          {simplified_stats['node_count']:,} "
                              f"({calculate_reduction(original_stats['node_count'], simplified_stats['node_count'])} reduction)")
            report_lines.append(f"   Max Depth:      {simplified_stats['max_depth']} "
                              f"(capped at max_depth parameter)")
            report_lines.append(f"   Terminal Nodes: {simplified_stats['terminal_count']:,} "
                              f"({calculate_reduction(original_stats['terminal_count'], simplified_stats['terminal_count'])} reduction)")
            report_lines.append("")
        
        # Summary
        if simplified_stats:
            report_lines.append(f"📊 OVERALL CLEANING EFFECTIVENESS:")
            report_lines.append(f"   Original → Simplified:")
            report_lines.append(f"   • File Size:  {format_size(original_stats['file_size'])} → {format_size(simplified_stats['file_size'])} "
                              f"({calculate_reduction(original_stats['file_size'], simplified_stats['file_size'])} smaller)")
            report_lines.append(f"   • Nodes:      {original_stats['node_count']:,} → {simplified_stats['node_count']:,} "
                              f"({calculate_reduction(original_stats['node_count'], simplified_stats['node_count'])} fewer)")
            report_lines.append(f"   • Terminals:  {original_stats['terminal_count']:,} → {simplified_stats['terminal_count']:,} "
                              f"({calculate_reduction(original_stats['terminal_count'], simplified_stats['terminal_count'])} fewer)")
        
        report_lines.append("")
        report_lines.append("=" * 100)
        report_lines.append("")
    
    # Output report
    report_text = "\n".join(report_lines)
    
    if output_file:
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(report_text)
        print(f"✅ Report saved to: {output_file}")
    else:
        print(report_text)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python ast_comparison_report.py <ast_directory> [output_file]")
        print("Example: python ast_comparison_report.py output/project_123/analysis/conv_456/ast")
        sys.exit(1)
    
    ast_dir = Path(sys.argv[1])
    output_file = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    
    if not ast_dir.exists():
        print(f"❌ Directory not found: {ast_dir}")
        sys.exit(1)
    
    generate_comparison_report(ast_dir, output_file)
