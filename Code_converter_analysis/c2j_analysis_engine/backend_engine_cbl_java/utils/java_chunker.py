"""
Java Code Chunking Utility
Similar to spark_chunker.py for PySpark
Splits Java code into independently deployable modules/classes
"""
import sys
from pathlib import Path
import re
from typing import List, Dict, Any

sys.path.insert(0, str(Path(__file__).parent.parent))
from config.config_loader import get_config


def chunk_java_code(java_code: str, chunk: bool = True, max_chunk_size: int = None) -> List[Dict[str, Any]]:
    """
    Chunk Java code into independently deployable units
    
    Args:
        java_code: The Java code to chunk
        chunk: Whether to chunk the code or return as single piece
        max_chunk_size: Maximum characters per chunk
        
    Returns:
        List of chunk dictionaries with content and metadata
    """
    if max_chunk_size is None:
        max_chunk_size = get_config('thresholds.chunking.max_chunk_size_chars', 2000)
    
    if not chunk:
        # Return entire code as single chunk
        return [{
            "content": java_code,
            "metadata": {
                "start_line_no": 1,
                "end_line_no": len(java_code.splitlines()),
                "chunk_id": 0,
                "class_name": _extract_class_name(java_code),
                "type": "single_class"
            }
        }]
    
    # Split Java code by class definitions
    chunks = _split_by_classes(java_code, max_chunk_size)
    
    return chunks


def _split_by_classes(java_code: str, max_chunk_size: int) -> List[Dict[str, Any]]:
    """
    Split Java code by class definitions
    
    Args:
        java_code: Java source code
        max_chunk_size: Maximum size per chunk
        
    Returns:
        List of chunk dictionaries
    """
    chunks = []
    lines = java_code.splitlines()
    
    # Find all class definitions
    class_pattern = re.compile(r'^\s*(public\s+)?(abstract\s+)?(final\s+)?class\s+(\w+)')
    class_positions = []
    
    for i, line in enumerate(lines):
        match = class_pattern.match(line)
        if match:
            class_name = match.group(4)
            class_positions.append({
                'line': i + 1,
                'name': class_name,
                'start': i
            })
    
    if not class_positions:
        # No class definitions found, return as single chunk
        return [{
            "content": java_code,
            "metadata": {
                "start_line_no": 1,
                "end_line_no": len(lines),
                "chunk_id": 0,
                "class_name": "Unknown",
                "type": "single_chunk"
            }
        }]
    
    # Split by classes
    for idx, class_info in enumerate(class_positions):
        start_line = class_info['start']
        end_line = class_positions[idx + 1]['start'] if idx + 1 < len(class_positions) else len(lines)
        
        class_code = '\n'.join(lines[start_line:end_line])
        
        # If class is too large, try to split by methods
        if len(class_code) > max_chunk_size:
            method_chunks = _split_by_methods(class_code, class_info['name'], start_line + 1)
            chunks.extend(method_chunks)
        else:
            chunks.append({
                "content": class_code,
                "metadata": {
                    "start_line_no": start_line + 1,
                    "end_line_no": end_line,
                    "chunk_id": idx,
                    "class_name": class_info['name'],
                    "type": "class"
                }
            })
    
    return chunks


def _split_by_methods(class_code: str, class_name: str, start_line: int) -> List[Dict[str, Any]]:
    """
    Split large class by methods
    
    Args:
        class_code: Class source code
        class_name: Name of the class
        start_line: Starting line number
        
    Returns:
        List of method-based chunks
    """
    chunks = []
    lines = class_code.splitlines()
    
    # Find method definitions
    method_pattern = re.compile(r'^\s*(public|private|protected)?\s*(static)?\s*\w+\s+(\w+)\s*\(')
    method_positions = []
    
    # Find class declaration
    class_declaration = None
    for i, line in enumerate(lines):
        if re.match(r'^\s*(public\s+)?(abstract\s+)?(final\s+)?class\s+', line):
            class_declaration = line
            break
    
    # Find methods
    brace_count = 0
    in_class = False
    method_start = None
    method_name = None
    
    for i, line in enumerate(lines):
        if class_declaration and line.strip() == class_declaration.strip():
            in_class = True
            continue
        
        if in_class:
            # Count braces to find method boundaries
            brace_count += line.count('{') - line.count('}')
            
            # Check for method declaration
            match = method_pattern.match(line)
            if match and brace_count == 0:
                if method_start is not None:
                    # Save previous method
                    method_positions.append({
                        'start': method_start,
                        'end': i,
                        'name': method_name
                    })
                method_start = i
                method_name = match.group(3)
            
            # End of class
            if brace_count < 0:
                if method_start is not None:
                    method_positions.append({
                        'start': method_start,
                        'end': i,
                        'name': method_name
                    })
                break
    
    if not method_positions:
        # Couldn't split by methods, return as single chunk
        return [{
            "content": class_code,
            "metadata": {
                "start_line_no": start_line,
                "end_line_no": start_line + len(lines) - 1,
                "chunk_id": 0,
                "class_name": class_name,
                "type": "class"
            }
        }]
    
    # Create chunks for each method
    for idx, method_info in enumerate(method_positions):
        method_code = '\n'.join(lines[method_info['start']:method_info['end'] + 1])
        chunks.append({
            "content": method_code,
            "metadata": {
                "start_line_no": start_line + method_info['start'],
                "end_line_no": start_line + method_info['end'],
                "chunk_id": idx,
                "class_name": class_name,
                "method_name": method_info['name'],
                "type": "method"
            }
        })
    
    return chunks


def _extract_class_name(java_code: str) -> str:
    """
    Extract class name from Java code
    
    Args:
        java_code: Java source code
        
    Returns:
        Class name or "Unknown"
    """
    match = re.search(r'class\s+(\w+)', java_code)
    if match:
        return match.group(1)
    return "Unknown"


def create_java_package_structure(chunks: List[Dict[str, Any]], package_name: str = "com.company.cobol") -> Dict[str, Any]:
    """
    Create Java package structure from chunks
    
    Args:
        chunks: List of code chunks
        package_name: Base package name
        
    Returns:
        Dictionary with package structure and files
    """
    package_structure = {
        "package_name": package_name,
        "classes": [],
        "files": []
    }
    
    for chunk in chunks:
        metadata = chunk.get("metadata", {})
        class_name = metadata.get("class_name", "Unknown")
        chunk_type = metadata.get("type", "class")
        
        if chunk_type == "class":
            # Create full class with package declaration
            full_class = f"package {package_name};\n\n{chunk['content']}"
            
            package_structure["classes"].append({
                "name": class_name,
                "content": full_class,
                "file_path": f"{package_name.replace('.', '/')}/{class_name}.java"
            })
            
            package_structure["files"].append({
                "path": f"{package_name.replace('.', '/')}/{class_name}.java",
                "content": full_class
            })
    
    return package_structure

