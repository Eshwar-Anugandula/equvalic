#!/usr/bin/env python3
"""
Generate cleaned and simplified AST versions from existing AST files

This utility processes existing AST files and generates:
- *_original.json (copy of existing AST)
- *_transformed.json (copy of existing AST, assuming it's already transformed)
- *_cleaned.json (location/comments removed)
- *_simplified.json (LLM-ready)
"""
import sys
import json
from pathlib import Path


def remove_location_recursively(obj):
    """Recursively remove location and redundant keys from AST"""
    if isinstance(obj, dict):
        cleaned = {}
        skip_keys = [
            'location', 'comment',
            'compilationUnit',
            'line', 'column',
            'symbol', 'symbolName',
        ]
        for key, value in obj.items():
            if key not in skip_keys:
                cleaned[key] = remove_location_recursively(value)
        return cleaned
    elif isinstance(obj, list):
        return [remove_location_recursively(item) for item in obj]
    else:
        return obj


def simplify_ast_for_llm(ast_node, max_depth=6, current_depth=0):
    """
    Simplify AST by removing terminal nodes and keeping only essential structure.
    """
    if current_depth >= max_depth:
        if isinstance(ast_node, dict):
            return {"type": ast_node.get("type", "unknown"), "...": "truncated"}
        return "..."
    
    if isinstance(ast_node, dict):
        node_type = ast_node.get("type", "")
        
        # Skip terminal nodes entirely
        if node_type == "terminal":
            return {
                "type": "terminal",
                "text": ast_node.get("text", "")[:50]
            }
        
        # For non-terminal nodes, keep type and children
        simplified = {
            "type": node_type
        }
        
        # Process children
        children = ast_node.get("children", [])
        if children:
            simplified_children = []
            for child in children:
                simplified_child = simplify_ast_for_llm(child, max_depth, current_depth + 1)
                if simplified_child:
                    simplified_children.append(simplified_child)
            if simplified_children:
                simplified["children"] = simplified_children
        
        # Keep only essential non-child fields
        essential_fields = ["name", "value", "programName", "dataName"]
        for field in essential_fields:
            if field in ast_node:
                simplified[field] = ast_node[field]
        
        return simplified
        
    elif isinstance(ast_node, list):
        simplified_list = []
        for item in ast_node:
            simplified_item = simplify_ast_for_llm(item, max_depth, current_depth)
            if simplified_item:
                simplified_list.append(simplified_item)
        return simplified_list if simplified_list else None
    else:
        return ast_node


def process_ast_file(ast_file: Path, max_depth: int = 6):
    """Process a single AST file and generate all versions"""
    print(f"\n📄 Processing: {ast_file.name}")
    
    # Load existing AST
    try:
        with open(ast_file, 'r', encoding='utf-8') as f:
            ast_data = json.load(f)
    except Exception as e:
        print(f"   ❌ Failed to load AST: {e}")
        return False
    
    base_name = ast_file.stem.replace("_ast", "")
    ast_dir = ast_file.parent
    
    # 1. Save as "original" (copy of existing)
    original_path = ast_dir / f"{base_name}_original.json"
    if not original_path.exists():
        try:
            with open(original_path, 'w', encoding='utf-8') as f:
                json.dump(ast_data, f, indent=2)
            print(f"   ✅ Created: {original_path.name}")
        except Exception as e:
            print(f"   ❌ Failed to save original: {e}")
    else:
        print(f"   ⏭️  Skipped: {original_path.name} (already exists)")
    
    # 2. Save as "transformed" (copy of existing, assuming it's already transformed)
    transformed_path = ast_dir / f"{base_name}_transformed.json"
    if not transformed_path.exists():
        try:
            with open(transformed_path, 'w', encoding='utf-8') as f:
                json.dump(ast_data, f, indent=2)
            print(f"   ✅ Created: {transformed_path.name}")
        except Exception as e:
            print(f"   ❌ Failed to save transformed: {e}")
    else:
        print(f"   ⏭️  Skipped: {transformed_path.name} (already exists)")
    
    # 3. Generate cleaned version
    cleaned_path = ast_dir / f"{base_name}_cleaned.json"
    if not cleaned_path.exists():
        try:
            cleaned_ast = remove_location_recursively(ast_data)
            with open(cleaned_path, 'w', encoding='utf-8') as f:
                json.dump(cleaned_ast, f, indent=2)
            
            # Calculate reduction
            original_size = ast_file.stat().st_size
            cleaned_size = cleaned_path.stat().st_size
            reduction = ((original_size - cleaned_size) / original_size) * 100
            
            print(f"   ✅ Created: {cleaned_path.name} ({reduction:.1f}% smaller)")
        except Exception as e:
            print(f"   ❌ Failed to save cleaned: {e}")
    else:
        print(f"   ⏭️  Skipped: {cleaned_path.name} (already exists)")
    
    # 4. Generate simplified version
    simplified_path = ast_dir / f"{base_name}_simplified.json"
    if not simplified_path.exists():
        try:
            cleaned_ast = remove_location_recursively(ast_data)
            simplified_ast = simplify_ast_for_llm(cleaned_ast, max_depth=max_depth)
            with open(simplified_path, 'w', encoding='utf-8') as f:
                json.dump(simplified_ast, f, indent=2)
            
            # Calculate reduction
            original_size = ast_file.stat().st_size
            simplified_size = simplified_path.stat().st_size
            reduction = ((original_size - simplified_size) / original_size) * 100
            
            print(f"   ✅ Created: {simplified_path.name} ({reduction:.1f}% smaller)")
        except Exception as e:
            print(f"   ❌ Failed to save simplified: {e}")
    else:
        print(f"   ⏭️  Skipped: {simplified_path.name} (already exists)")
    
    return True


def main():
    if len(sys.argv) < 2:
        print("Usage: python generate_ast_versions.py <ast_file_or_directory> [max_depth]")
        print()
        print("Examples:")
        print("  # Process single file")
        print("  python generate_ast_versions.py output/project/analysis/conv_123/ast/file_ast.json")
        print()
        print("  # Process all AST files in directory")
        print("  python generate_ast_versions.py output/project/analysis/conv_123/ast")
        print()
        print("  # Process with custom max_depth")
        print("  python generate_ast_versions.py output/project/analysis/conv_123/ast 8")
        sys.exit(1)
    
    path = Path(sys.argv[1])
    max_depth = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    
    if not path.exists():
        print(f"❌ Path not found: {path}")
        sys.exit(1)
    
    print(f"🔧 Generating AST versions (max_depth={max_depth})")
    
    # Collect AST files to process
    ast_files = []
    if path.is_file():
        ast_files = [path]
    else:
        # Find all *_ast.json files (but not *_original, *_transformed, etc.)
        for ast_file in path.rglob("*_ast.json"):
            if not any(suffix in ast_file.stem for suffix in ['_original', '_transformed', '_cleaned', '_simplified']):
                ast_files.append(ast_file)
    
    if not ast_files:
        print(f"❌ No AST files found in: {path}")
        sys.exit(1)
    
    print(f"📁 Found {len(ast_files)} AST file(s) to process")
    
    # Process each file
    success_count = 0
    for ast_file in ast_files:
        if process_ast_file(ast_file, max_depth):
            success_count += 1
    
    print()
    print("=" * 80)
    print(f"✅ Successfully processed {success_count}/{len(ast_files)} files")
    print()
    print("📊 To generate a comparison report, run:")
    for ast_file in ast_files[:3]:
        print(f"   python backend_engine_cbl_java/utils/ast_comparison_report.py {ast_file.parent}")
    if len(ast_files) > 3:
        print(f"   ... and {len(ast_files) - 3} more")


if __name__ == "__main__":
    main()
