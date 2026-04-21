"""
Symbol Registry
Builds and maintains a registry of known symbols from blueprint, templates, and architecture.
Used for semantic validation and preventing false positives.
"""

import re
from typing import Dict, Any, Set, List, Optional
from pathlib import Path


class SymbolRegistry:
    """Registry of known symbols for validation"""
    
    def __init__(self):
        self.entities: Set[str] = set()
        self.classes: Set[str] = set()
        self.packages: Set[str] = set()
        self.java_stdlib: Set[str] = self._get_java_stdlib()
        self.spring_framework: Set[str] = self._get_spring_framework()
        
    def build_from_blueprint(self, blueprint: Dict[str, Any]):
        """Extract entity names from blueprint"""
        entities = blueprint.get("entities", [])
        for entity in entities:
            entity_name = entity.get("name")
            if entity_name:
                self.entities.add(entity_name)
                self.classes.add(entity_name)
        
        # Also extract service names
        services = blueprint.get("services", [])
        for service in services:
            service_name = service.get("name")
            if service_name:
                self.classes.add(service_name)
    
    def build_from_templates(self, templates: Dict[str, str]):
        """Extract class names from generated templates"""
        for file_path, code in templates.items():
            # Extract class name from code
            class_match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
            if class_match:
                class_name = class_match.group(1)
                self.classes.add(class_name)
            
            # Extract package name
            package_match = re.search(r'package\s+([\w.]+)\s*;', code)
            if package_match:
                package_name = package_match.group(1)
                self.packages.add(package_name)
    
    def build_from_architecture(self, architecture: Optional[Dict[str, Any]] = None):
        """Extract package names from architecture"""
        if not architecture:
            return
        
        packages = architecture.get("packages", {})
        for package_name in packages.values():
            if package_name:
                self.packages.add(package_name)
    
    def contains_symbol(self, symbol: str) -> bool:
        """Check if symbol exists in registry"""
        return (
            symbol in self.entities or
            symbol in self.classes or
            symbol in self.java_stdlib or
            symbol in self.spring_framework
        )
    
    def contains_package(self, package: str) -> bool:
        """Check if package exists in registry"""
        return package in self.packages
    
    def get_all_symbols(self) -> Set[str]:
        """Get all known symbols"""
        return (
            self.entities | 
            self.classes | 
            self.java_stdlib | 
            self.spring_framework
        )
    
    def _get_java_stdlib(self) -> Set[str]:
        """Common Java standard library types"""
        return {
            # Primitives and wrappers
            "String", "Integer", "Long", "Double", "Float", 
            "Boolean", "Character", "Byte", "Short",
            
            # Common types
            "BigDecimal", "BigInteger", "Date", "LocalDate", 
            "LocalDateTime", "LocalTime", "Instant",
            
            # Collections
            "List", "ArrayList", "LinkedList", "Set", "HashSet", 
            "TreeSet", "Map", "HashMap", "TreeMap", "LinkedHashMap",
            "Queue", "Deque", "Stack", "Vector",
            
            # Utilities
            "Optional", "Objects", "Arrays", "Collections",
            "UUID", "Pattern", "Matcher",
            
            # IO
            "File", "Path", "InputStream", "OutputStream",
            "Reader", "Writer", "BufferedReader", "BufferedWriter",
            
            # Exceptions
            "Exception", "RuntimeException", "IOException",
            "IllegalArgumentException", "IllegalStateException",
            "NullPointerException", "IndexOutOfBoundsException"
        }
    
    def _get_spring_framework(self) -> Set[str]:
        """Common Spring Framework types"""
        return {
            # Annotations
            "Service", "Repository", "Controller", "RestController",
            "Component", "Configuration", "Bean", "Autowired",
            "Value", "Qualifier", "Primary", "Lazy",
            
            # Spring Boot
            "SpringApplication", "SpringBootApplication",
            "EnableAutoConfiguration", "ComponentScan",
            
            # Spring Data
            "JpaRepository", "CrudRepository", "PagingAndSortingRepository",
            "Entity", "Table", "Column", "Id", "GeneratedValue",
            
            # Spring Web
            "RequestMapping", "GetMapping", "PostMapping",
            "PutMapping", "DeleteMapping", "RequestBody",
            "ResponseBody", "PathVariable", "RequestParam",
            
            # Spring Batch
            "EnableBatchProcessing", "Job", "Step", "ItemReader",
            "ItemProcessor", "ItemWriter", "JobBuilderFactory",
            "StepBuilderFactory"
        }
    
    def get_stats(self) -> Dict[str, int]:
        """Get registry statistics"""
        return {
            "entities": len(self.entities),
            "classes": len(self.classes),
            "packages": len(self.packages),
            "java_stdlib": len(self.java_stdlib),
            "spring_framework": len(self.spring_framework),
            "total_symbols": len(self.get_all_symbols())
        }
