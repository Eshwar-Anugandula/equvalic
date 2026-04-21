"""
Java Class Analyzer - Utilities for analyzing Java source files
"""
import re
from pathlib import Path
from typing import List, Dict, Any


def select_testable_classes(java_code_dir: Path) -> List[Path]:
    """
    Select testable Java classes from the generated code directory.
    Excludes Application.java, utility classes, and DAO classes.
    Prioritizes service classes.
    
    Args:
        java_code_dir: Path to the Java code directory
        
    Returns:
        List of Path objects for testable Java files
    """
    if isinstance(java_code_dir, str):
        java_code_dir = Path(java_code_dir)
    
    # Find all Java files
    java_files = list(java_code_dir.rglob("*.java"))
    
    # Filter out non-testable files
    testable_files = []
    for java_file in java_files:
        file_name = java_file.name
        
        # Skip Application.java (main entry point)
        if file_name == "Application.java":
            continue
            
        # Skip utility classes
        if "util" in java_file.parts or "Utils" in file_name or "Helper" in file_name:
            continue
            
        # Skip DAO classes (data access objects)
        if file_name.endswith("Dao.java") or file_name.endswith("DAO.java"):
            continue
            
        # Skip test files
        if "test" in java_file.parts or file_name.endswith("Test.java"):
            continue
            
        testable_files.append(java_file)
    
    # Prioritize service classes
    service_files = [f for f in testable_files if "service" in f.parts or "Service" in f.name]
    domain_files = [f for f in testable_files if "domain" in f.parts or "entity" in f.parts]
    other_files = [f for f in testable_files if f not in service_files and f not in domain_files]
    
    # Return prioritized list: services first, then domain, then others
    return service_files + domain_files + other_files


def extract_class_info(java_code: str) -> Dict[str, Any]:
    """
    Extract information about a Java class from its source code.
    
    Args:
        java_code: Java source code as string
        
    Returns:
        Dictionary containing class information:
        - class_name: Name of the class
        - package: Package name
        - methods: List of method dictionaries with 'name' and 'signature'
        - method_count: Number of methods
        - is_service: Whether it's a service class
        - is_spring_component: Whether it's a Spring component
        - dependencies: List of dependency dictionaries with 'type' and 'name'
        - fields: List of field names
    """
    info = {
        'class_name': '',
        'package': '',
        'methods': [],
        'method_count': 0,
        'is_service': False,
        'is_spring_component': False,
        'dependencies': [],
        'fields': []
    }
    
    # Extract package
    package_match = re.search(r'package\s+([\w.]+)\s*;', java_code)
    if package_match:
        info['package'] = package_match.group(1)
    
    # Extract class name
    class_match = re.search(r'public\s+class\s+(\w+)', java_code)
    if class_match:
        info['class_name'] = class_match.group(1)
    
    # Check if it's a service class or Spring component
    info['is_service'] = '@Service' in java_code or 'Service' in info['class_name']
    info['is_spring_component'] = '@Component' in java_code or '@Service' in java_code or '@Repository' in java_code
    
    # Extract constructor dependencies (parameters from constructor)
    constructor_pattern = re.compile(
        r'public\s+' + re.escape(info['class_name']) + r'\s*\((.*?)\)',
        re.DOTALL
    )
    constructor_match = constructor_pattern.search(java_code)
    if constructor_match:
        params_str = constructor_match.group(1).strip()
        if params_str:
            # Parse parameters: "Type name, Type2 name2"
            param_pattern = re.compile(r'([\w<>\[\]]+)\s+(\w+)')
            for match in param_pattern.finditer(params_str):
                info['dependencies'].append({
                    'type': match.group(1),
                    'name': match.group(2)
                })
    
    # Extract methods (public methods only) with full signatures
    method_pattern = re.compile(
        r'public\s+(?:static\s+)?([\w<>\[\]]+)\s+(\w+)\s*\((.*?)\)',
        re.DOTALL
    )
    for match in method_pattern.finditer(java_code):
        return_type = match.group(1)
        method_name = match.group(2)
        params = match.group(3).strip()
        
        # Filter out constructors
        if method_name != info['class_name']:
            signature = f"{return_type} {method_name}({params})"
            info['methods'].append({
                'name': method_name,
                'signature': signature,
                'return_type': return_type,
                'parameters': params
            })
    
    info['method_count'] = len(info['methods'])
    
    # Extract fields
    field_pattern = re.compile(r'private\s+[\w<>\[\]]+\s+(\w+)\s*[;=]')
    info['fields'] = field_pattern.findall(java_code)
    
    return info


def validate_generated_test(test_code: str, class_info: Dict[str, Any]) -> List[str]:
    """
    Validate generated test code for common issues.
    
    Args:
        test_code: Generated test code
        class_info: Information about the class being tested
        
    Returns:
        List of validation issues (empty if no issues)
    """
    issues = []
    
    # Check if test class exists (with or without public modifier)
    if not re.search(r'(public\s+)?class\s+\w+Test', test_code):
        issues.append("Test class declaration not found")
    
    # Check for @Test annotations
    if '@Test' not in test_code:
        issues.append("No @Test annotations found")
    
    # Check if the class under test is imported
    if class_info['class_name'] and class_info['class_name'] not in test_code:
        issues.append(f"Class under test '{class_info['class_name']}' not referenced in test")
    
    # Check for assertions
    if not any(assertion in test_code for assertion in ['assert', 'Assert', 'Assertions']):
        issues.append("No assertions found in test code")
    
    return issues
