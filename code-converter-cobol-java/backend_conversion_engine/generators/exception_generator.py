"""
Exception class generator
Generates exception hierarchy from manifest
"""


class ExceptionGenerator:
    """Generates exception classes"""
    
    def __init__(self, template_renderer, config: dict):
        """
        Initialize exception generator
        
        Args:
            template_renderer: Template renderer instance
            config: Generation configuration
        """
        self.template = template_renderer
        self.config = config
    
    def generate_base_exception(self, package: str) -> str:
        """
        Generate base BusinessException class
        
        Args:
            package: Java package for exception
        
        Returns:
            Java class content
        """
        context = {
            'package': package,
            'class_name': 'BusinessException'
        }
        
        return self.template.render('exception/base_exception.java.j2', context)
    
    def generate_specific_exception(self, exception_def: dict, package: str) -> str:
        """
        Generate specific exception class
        
        Args:
            exception_def: Exception definition
            package: Java package
        
        Returns:
            Java class content
        """
        context = {
            'package': package,
            'class_name': exception_def['name'],
            'parent_class': exception_def.get('parent', 'BusinessException'),
            'description': exception_def.get('description', '')
        }
        
        return self.template.render('exception/specific_exception.java.j2', context)
    
    def extract_exceptions_from_manifest(self, manifest: dict) -> list:
        """
        Extract exception definitions from manifest DYNAMICALLY.
        
        Base exceptions are always included. Additional exceptions are
        extracted from manifest's error_patterns or exceptions sections.
        
        NOTE: BusinessException is generated separately via generate_base_exception(),
        so it MUST be excluded from this list to avoid cyclic inheritance.
        
        Args:
            manifest: Enriched manifest
        
        Returns:
            List of exception definitions
        """
        # Base exceptions - always needed (NOT including BusinessException - it's generated separately!)
        exceptions = [
            {'name': 'ValidationException', 'parent': 'BusinessException'},
            {'name': 'RecordNotFoundException', 'parent': 'BusinessException'}
        ]
        
        # IMPORTANT: BusinessException is already generated, don't re-generate it!
        seen_names = {e['name'] for e in exceptions}
        seen_names.add('BusinessException')  # Prevent cyclic inheritance!
        
        # DYNAMIC: Extract from manifest 'exceptions' section if present
        manifest_exceptions = manifest.get('exceptions', [])
        for exc in manifest_exceptions:
            exc_name = exc.get('name', '')
            if exc_name and exc_name not in seen_names:
                # Check both 'parent' and 'extends' fields
                parent = exc.get('parent') or exc.get('extends', 'BusinessException')
                exceptions.append({
                    'name': exc_name,
                    'parent': parent,
                    'description': exc.get('description', '')
                })
                seen_names.add(exc_name)
        
        # DYNAMIC: Extract from manifest 'error_patterns' section if present
        error_patterns = manifest.get('error_patterns', [])
        for pattern in error_patterns:
            exc_name = pattern.get('exception_class', '')
            if exc_name and exc_name not in seen_names:
                parent = pattern.get('parent') or pattern.get('extends', 'BusinessException')
                exceptions.append({
                    'name': exc_name,
                    'parent': parent,
                    'description': pattern.get('description', f"Exception for {pattern.get('error_code', 'unknown error')}")
                })
                seen_names.add(exc_name)
        
        # DYNAMIC: Extract from classes with type='EXCEPTION'
        for cls in manifest.get('classes', []):
            if cls.get('type') == 'EXCEPTION':
                exc_name = cls.get('name', '')
                if exc_name and exc_name not in seen_names:
                    # Manifest uses 'extends' not 'parent'!
                    parent = cls.get('parent') or cls.get('extends', 'BusinessException')
                    exceptions.append({
                        'name': exc_name,
                        'parent': parent,
                        'description': cls.get('description', '')
                    })
                    seen_names.add(exc_name)
        
        return exceptions
