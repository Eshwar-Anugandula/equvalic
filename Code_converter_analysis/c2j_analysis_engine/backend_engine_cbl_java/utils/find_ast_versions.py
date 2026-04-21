#!/usr/bin/env python3
"""
Quick utility to find and analyze AST versions in output directory
"""
import sys
from pathlib import Path
import json


def find_ast_directories(base_dir: Path):
    """Find all directories containing AST files"""
    ast_dirs = []
    
    # Search for analysis/*/ast directories
    for analysis_dir in base_dir.rglob("analysis"):
        for conv_dir in analysis_dir.iterdir():
            if conv_dir.is_dir():
                ast_dir = conv_dir / "ast"
                if ast_dir.exists() and ast_dir.is_dir():
                    # Check if it has any AST files
                    ast_files = list(ast_dir.glob("*.json"))
                    if ast_files:
                        ast_dirs.append(ast_dir)
    
    return ast_dirs


def analyze_ast_directory(ast_dir: Path):
    """Quick analysis of AST directory"""
    original = list(ast_dir.glob("*_original.json"))
    transformed = list(ast_dir.glob("*_transformed.json"))
    cleaned = list(ast_dir.glob("*_cleaned.json"))
    simplified = list(ast_dir.glob("*_simplified.json"))
    
    return {
        'path': ast_dir,
        'original': len(original),
        'transformed': len(transformed),
        'cleaned': len(cleaned),
        'simplified': len(simplified),
        'total': len(list(ast_dir.glob("*.json")))
    }


def main():
    if len(sys.argv) < 2:
        base_dir = Path("output")
    else:
        base_dir = Path(sys.argv[1])
    
    if not base_dir.exists():
        print(f"❌ Directory not found: {base_dir}")
        sys.exit(1)
    
    print(f"🔍 Searching for AST files in: {base_dir}")
    print()
    
    ast_dirs = find_ast_directories(base_dir)
    
    if not ast_dirs:
        print("❌ No AST directories found")
        print()
        print("💡 AST files are saved to: {project}/analysis/{conversion_id}/ast/")
        print("   Run a conversion first to generate AST files")
        sys.exit(0)
    
    print(f"✅ Found {len(ast_dirs)} AST directories:")
    print()
    
    for ast_dir in sorted(ast_dirs):
        stats = analyze_ast_directory(ast_dir)
        
        # Get relative path for cleaner display
        try:
            rel_path = ast_dir.relative_to(base_dir)
        except ValueError:
            rel_path = ast_dir
        
        print(f"📁 {rel_path}")
        print(f"   Original:    {stats['original']} files")
        print(f"   Transformed: {stats['transformed']} files")
        print(f"   Cleaned:     {stats['cleaned']} files")
        print(f"   Simplified:  {stats['simplified']} files")
        print(f"   Total:       {stats['total']} files")
        
        # Check if all versions exist
        if stats['original'] > 0 and stats['transformed'] > 0 and stats['cleaned'] > 0 and stats['simplified'] > 0:
            print(f"   ✅ All 4 versions present!")
        elif stats['original'] > 0 and stats['transformed'] > 0:
            print(f"   ⚠️  Missing cleaned/simplified versions (run conversion again)")
        else:
            print(f"   ⚠️  Incomplete AST set")
        
        print()
    
    print("=" * 80)
    print()
    print("📊 To generate a comparison report, run:")
    print()
    for ast_dir in ast_dirs[:3]:  # Show first 3 as examples
        try:
            rel_path = ast_dir.relative_to(Path.cwd())
        except ValueError:
            rel_path = ast_dir
        print(f"   python backend_engine_cbl_java/utils/ast_comparison_report.py {rel_path}")
    
    if len(ast_dirs) > 3:
        print(f"   ... and {len(ast_dirs) - 3} more")
    
    print()


if __name__ == "__main__":
    main()
