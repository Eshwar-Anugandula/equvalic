"""
Project Structure Analyzer
Week 1 Day 3-5: Analyzes generated Java project structure to build context database

This analyzer scans generated Java code to build a comprehensive understanding of:
- Package structure
- Class definitions and locations
- Method signatures (API registry)
- Dependencies between classes
- Import requirements

This context is used by validation safeguards to prevent production errors.
"""

import re
import logging
from typing import Dict, List, Set, Optional, Any
from dataclasses import dataclass, field
from pathlib import Path
from collections import defaultdict
from utils.system_logging import SystemLogger

logger = SystemLogger("core.validators.project_structure_analyzer")


@dataclass
class MethodInfo:
    """Information about a method in a class"""
    name: str
    return_type: str
    parameters: List[Dict[str, str]]  # [{"type": "String", "name": "param1"}, ...]
    is_static: bool = False
    is_public: bool = True
    is_constructor: bool = False
    
    def signature(self) -> str:
        """Get method signature for matching"""
        params = ", ".join(p["type"] for p in self.parameters)
        return f"{self.name}({params})"


@dataclass
class ClassInfo:
    """Information about a class in the project"""
    name: str
    package: str
    full_name: str  # package.ClassName
    file_path: Optional[str] = None
    is_interface: bool = False
    is_abstract: bool = False
    is_enum: bool = False
    extends: Optional[str] = None
    implements: List[str] = field(default_factory=list)
    methods: Dict[str, MethodInfo] = field(default_factory=dict)
    fields: Dict[str, str] = field(default_factory=dict)  # {field_name: type}
    imports: Set[str] = field(default_factory=set)
    
    def get_method(self, method_name: str) -> Optional[MethodInfo]:
        """Get method by name"""
        return self.methods.get(method_name)
    
    def has_method(self, method_name: str) -> bool:
        """Check if class has method"""
        return method_name in self.methods
    
    def get_field_type(self, field_name: str) -> Optional[str]:
        """Get field type by name"""
        return self.fields.get(field_name)


@dataclass
class PackageInfo:
    """Information about a package in the project"""
    name: str
    classes: List[str] = field(default_factory=list)  # List of class names
    sub_packages: List[str] = field(default_factory=list)
    
    def add_class(self, class_name: str):
        """Add class to package"""
        if class_name not in self.classes:
            self.classes.append(class_name)
    
    def add_sub_package(self, sub_package: str):
        """Add sub-package"""
        if sub_package not in self.sub_packages:
            self.sub_packages.append(sub_package)


@dataclass
class ProjectContext:
    """
    Complete project context database
    Contains all information about the generated Java project
    """
    # Package structure
    packages: Dict[str, PackageInfo] = field(default_factory=dict)
    
    # Class registry: {full_class_name: ClassInfo}
    classes: Dict[str, ClassInfo] = field(default_factory=dict)
    
    # API registry: {class_name: {method_name: MethodInfo}}
    apis: Dict[str, Dict[str, MethodInfo]] = field(default_factory=dict)
    
    # Reverse lookup: {simple_class_name: [full_class_names]}
    class_name_index: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    
    # Dependencies: {class_name: [imported_classes]}
    dependencies: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    
    # Import map: {class_name: import_path}
    import_map: Dict[str, str] = field(default_factory=dict)
    
    def get_package(self, package_name: str) -> Optional[PackageInfo]:
        """Get package by name"""
        return self.packages.get(package_name)
    
    def get_class(self, class_name: str) -> Optional[ClassInfo]:
        """Get class by full name or simple name"""
        # Try full name first
        if class_name in self.classes:
            return self.classes[class_name]
        
        # Try simple name lookup
        if class_name in self.class_name_index:
            full_names = self.class_name_index[class_name]
            if len(full_names) == 1:
                return self.classes[full_names[0]]
            elif len(full_names) > 1:
                logger.warning(f"Ambiguous class name: {class_name}. Found {len(full_names)} matches.")
                return self.classes[full_names[0]]  # Return first match
        
        return None
    
    def find_class_by_simple_name(self, simple_name: str) -> List[ClassInfo]:
        """Find all classes with given simple name"""
        full_names = self.class_name_index.get(simple_name, [])
        return [self.classes[fn] for fn in full_names if fn in self.classes]
    
    def get_import_path(self, class_name: str) -> Optional[str]:
        """Get import path for a class"""
        return self.import_map.get(class_name)
    
    def package_exists(self, package_name: str) -> bool:
        """Check if package exists"""
        return package_name in self.packages
    
    def class_exists(self, class_name: str) -> bool:
        """Check if class exists (by full or simple name)"""
        return class_name in self.classes or class_name in self.class_name_index


class ProjectStructureAnalyzer:
    """
    Analyzes generated Java project structure
    Builds comprehensive context database for validation safeguards
    """
    
    def __init__(self):
        """Initialize analyzer"""
        self.context = ProjectContext()
        self.java_file_pattern = re.compile(r'\.java$', re.IGNORECASE)
    
    def analyze_project(self, project_root: Path) -> ProjectContext:
        """
        Analyze entire Java project
        
        Args:
            project_root: Root directory of Java project
            
        Returns:
            ProjectContext with complete project information
        """
        logger.info(f"🔍 Analyzing project structure: {project_root}")
        
        # Reset context
        self.context = ProjectContext()
        
        # Find all Java files
        java_files = self._find_java_files(project_root)
        logger.info(f"   Found {len(java_files)} Java files")
        
        # Analyze each file
        for java_file in java_files:
            try:
                self._analyze_java_file(java_file)
            except Exception as e:
                logger.warning(f"   ⚠️  Failed to analyze {java_file}: {e}")
        
        # Build indexes
        self._build_indexes()
        
        # Log summary
        logger.info(f"✅ Project analysis complete:")
        logger.info(f"   Packages: {len(self.context.packages)}")
        logger.info(f"   Classes: {len(self.context.classes)}")
        logger.info(f"   APIs: {sum(len(methods) for methods in self.context.apis.values())}")
        
        return self.context
    
    def analyze_generated_code(self, code: str, package_name: str, class_name: str) -> ClassInfo:
        """
        Analyze a single generated Java class
        
        Args:
            code: Java source code
            package_name: Package name
            class_name: Class name
            
        Returns:
            ClassInfo for the analyzed class
        """
        logger.debug(f"   Analyzing class: {package_name}.{class_name}")
        
        class_info = ClassInfo(
            name=class_name,
            package=package_name,
            full_name=f"{package_name}.{class_name}"
        )
        
        # Extract class details
        self._extract_class_type(code, class_info)
        self._extract_extends_implements(code, class_info)
        self._extract_imports(code, class_info)
        self._extract_fields(code, class_info)
        self._extract_methods(code, class_info)
        
        # Add to context
        self._add_class_to_context(class_info)
        
        return class_info
    
    def _find_java_files(self, root: Path) -> List[Path]:
        """Find all Java files in directory tree"""
        java_files = []
        
        if root.is_file() and self.java_file_pattern.search(str(root)):
            return [root]
        
        if root.is_dir():
            for item in root.rglob("*.java"):
                if item.is_file():
                    java_files.append(item)
        
        return java_files
    
    def _analyze_java_file(self, file_path: Path):
        """Analyze a single Java file"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                code = f.read()
            
            # Extract package and class name
            package_name = self._extract_package_name(code)
            class_name = self._extract_class_name_from_code(code)
            
            if not package_name or not class_name:
                logger.warning(f"   ⚠️  Could not extract package/class from {file_path}")
                return
            
            # Analyze class
            class_info = self.analyze_generated_code(code, package_name, class_name)
            class_info.file_path = str(file_path)
            
        except Exception as e:
            logger.warning(f"   ⚠️  Error analyzing {file_path}: {e}")
    
    def _extract_package_name(self, code: str) -> Optional[str]:
        """Extract package name from Java code"""
        match = re.search(r'package\s+([\w.]+)\s*;', code)
        return match.group(1) if match else None
    
    def _extract_class_name_from_code(self, code: str) -> Optional[str]:
        """Extract class name from Java code"""
        # Match: public class ClassName, class ClassName, public interface ClassName, etc.
        match = re.search(r'(?:public\s+)?(?:abstract\s+)?(?:class|interface|enum)\s+(\w+)', code)
        return match.group(1) if match else None
    
    def _extract_class_type(self, code: str, class_info: ClassInfo):
        """Extract class type (class, interface, enum, abstract)"""
        # Check for interface
        if re.search(r'\binterface\s+' + class_info.name, code):
            class_info.is_interface = True
        
        # Check for enum
        if re.search(r'\benum\s+' + class_info.name, code):
            class_info.is_enum = True
        
        # Check for abstract
        if re.search(r'\babstract\s+class\s+' + class_info.name, code):
            class_info.is_abstract = True
    
    def _extract_extends_implements(self, code: str, class_info: ClassInfo):
        """Extract extends and implements clauses"""
        # Extract extends
        extends_match = re.search(r'extends\s+([\w.]+)', code)
        if extends_match:
            class_info.extends = extends_match.group(1)
        
        # Extract implements
        implements_match = re.search(r'implements\s+([\w.,\s]+)', code)
        if implements_match:
            interfaces = implements_match.group(1)
            class_info.implements = [i.strip() for i in interfaces.split(',')]
    
    def _extract_imports(self, code: str, class_info: ClassInfo):
        """Extract import statements"""
        import_pattern = re.compile(r'import\s+([\w.]+)\s*;')
        for match in import_pattern.finditer(code):
            import_path = match.group(1)
            class_info.imports.add(import_path)
    
    def _extract_fields(self, code: str, class_info: ClassInfo):
        """Extract field declarations"""
        # Match: private Type fieldName;
        field_pattern = re.compile(
            r'(?:private|protected|public)\s+(?:static\s+)?(?:final\s+)?'
            r'([\w<>,\[\]\s]+)\s+(\w+)\s*(?:=|;)'
        )
        
        for match in field_pattern.finditer(code):
            field_type = match.group(1).strip()
            field_name = match.group(2).strip()
            
            # Skip methods (have parentheses)
            if '(' not in field_type:
                class_info.fields[field_name] = field_type
    
    def _extract_methods(self, code: str, class_info: ClassInfo):
        """Extract method signatures"""
        # Match method declarations
        # public ReturnType methodName(Type param1, Type param2)
        method_pattern = re.compile(
            r'(?:public|protected|private)\s+'
            r'(?:static\s+)?(?:final\s+)?'
            r'([\w<>,\[\]\s]+)\s+'  # Return type
            r'(\w+)\s*'  # Method name
            r'\((.*?)\)',  # Parameters
            re.MULTILINE
        )
        
        for match in method_pattern.finditer(code):
            return_type = match.group(1).strip()
            method_name = match.group(2).strip()
            params_str = match.group(3).strip()
            
            # Skip if this looks like a class declaration
            if method_name == class_info.name:
                # This is a constructor
                is_constructor = True
                return_type = class_info.name
            else:
                is_constructor = False
            
            # Parse parameters
            parameters = []
            if params_str:
                for param in params_str.split(','):
                    param = param.strip()
                    if param:
                        # Split type and name
                        parts = param.rsplit(None, 1)
                        if len(parts) == 2:
                            param_type, param_name = parts
                            parameters.append({
                                "type": param_type.strip(),
                                "name": param_name.strip()
                            })
            
            # Create MethodInfo
            method_info = MethodInfo(
                name=method_name,
                return_type=return_type,
                parameters=parameters,
                is_constructor=is_constructor,
                is_public=True  # Simplified - could parse modifiers
            )
            
            class_info.methods[method_name] = method_info
    
    def _add_class_to_context(self, class_info: ClassInfo):
        """Add class to project context"""
        # Add to classes registry
        self.context.classes[class_info.full_name] = class_info
        
        # Add to class name index
        self.context.class_name_index[class_info.name].append(class_info.full_name)
        
        # Add to API registry
        if class_info.methods:
            self.context.apis[class_info.name] = class_info.methods
            self.context.apis[class_info.full_name] = class_info.methods
        
        # Add to import map
        self.context.import_map[class_info.name] = class_info.full_name
        self.context.import_map[class_info.full_name] = class_info.full_name
        
        # Add to package
        if class_info.package not in self.context.packages:
            self.context.packages[class_info.package] = PackageInfo(name=class_info.package)
        
        self.context.packages[class_info.package].add_class(class_info.name)
        
        # Track dependencies
        for import_path in class_info.imports:
            self.context.dependencies[class_info.full_name].append(import_path)
    
    def _build_indexes(self):
        """Build additional indexes after all classes are loaded"""
        # Build package hierarchy
        for package_name in list(self.context.packages.keys()):
            parts = package_name.split('.')
            for i in range(len(parts) - 1):
                parent_package = '.'.join(parts[:i+1])
                if parent_package in self.context.packages:
                    child_package = '.'.join(parts[:i+2])
                    if child_package != parent_package:
                        self.context.packages[parent_package].add_sub_package(child_package)
    
    def get_context(self) -> ProjectContext:
        """Get current project context"""
        return self.context
    
    def find_correct_package(self, class_name: str) -> Optional[str]:
        """
        Find correct package for a class name
        Used by validation safeguards to fix wrong package references
        """
        classes = self.context.find_class_by_simple_name(class_name)
        if classes:
            return classes[0].package
        return None
    
    def get_class_methods(self, class_name: str) -> Dict[str, MethodInfo]:
        """Get all methods for a class"""
        class_info = self.context.get_class(class_name)
        return class_info.methods if class_info else {}
    
    def validate_method_exists(self, class_name: str, method_name: str) -> bool:
        """Check if a method exists in a class"""
        methods = self.get_class_methods(class_name)
        return method_name in methods
    
    def get_method_return_type(self, class_name: str, method_name: str) -> Optional[str]:
        """Get return type of a method"""
        methods = self.get_class_methods(class_name)
        if method_name in methods:
            return methods[method_name].return_type
        return None


# Example usage
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    # Example: Analyze a project
    analyzer = ProjectStructureAnalyzer()
    
    # Analyze generated code
    sample_code = """
from utils.system_logging import SystemLogger
    
    public void setNum2(BigDecimal num2) {
        this.num2 = num2;
    }
}
"""
    
    class_info = analyzer.analyze_generated_code(
        sample_code,
        "com.company.shared.model",
        "SampleRequest"
    )
    
    print(f"\nAnalyzed class: {class_info.full_name}")
    print(f"Fields: {list(class_info.fields.keys())}")
    print(f"Methods: {list(class_info.methods.keys())}")
    print(f"Package: {class_info.package}")
    
    # Get context
    context = analyzer.get_context()
    print(f"\nProject context:")
    print(f"  Packages: {len(context.packages)}")
    print(f"  Classes: {len(context.classes)}")
    print(f"  APIs: {len(context.apis)}")
