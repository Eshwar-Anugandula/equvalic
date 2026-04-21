"""
Configuration file generator
Generates Spring Boot application class and configuration files
"""

from typing import List, Optional

from utils.naming_utils import NamingUtils


class ConfigGenerator:
    """Generates Spring Boot configuration"""
    
    def __init__(self, template_renderer, config: dict):
        """
        Initialize config generator
        
        Args:
            template_renderer: Template renderer instance
            config: Generation configuration
        """
        self.template = template_renderer
        self.config = config
        self.naming = NamingUtils()

    def _dto_package(self) -> str:
        """Package where ProgramContext DTOs are written (must match FileWriter / config)."""
        try:
            from utils.config_loader import get_config

            return get_config().dto_package
        except Exception:
            pkgs = self.config.get("packages") or {}
            sp = pkgs.get("shared_package")
            if sp:
                return f"{sp}.dto"
            gid = self.config.get("project", {}).get("group_id", "com.company")
            return f"{gid}.cobolconversion.shared.dto"
    
    def generate_main_application(
        self,
        package: str,
        *,
        scan_base_packages: Optional[List[str]] = None,
        entity_scan_packages: Optional[List[str]] = None,
        repository_scan_packages: Optional[List[str]] = None,
    ) -> str:
        """
        Generate Spring Boot main application class.

        When scan_* lists are None, uses default roots under ``base_package`` (legacy).
        When provided, roots are derived from enriched_manifest + group_id.
        """
        base_package = self.config.get('project', {}).get('group_id', 'com.company.cobol')
        context = {
            'package': package,
            'base_package': base_package,
            'class_name': 'MainApplication',
            'scan_base_packages': scan_base_packages,
            'entity_scan_packages': entity_scan_packages,
            'repository_scan_packages': repository_scan_packages,
        }

        return self.template.render('config/application.java.j2', context)
    
    def generate_application_yml(self) -> str:
        """
        Generate application.yml configuration
        
        Returns:
            YAML content
        """
        base_package = self.config.get('project', {}).get('group_id', 'com.company.cobol')
        context = {
            'project_name': self.config['project']['name'],
            'base_package': base_package  # DYNAMIC - from config
        }
        
        return self.template.render('config/application.yml.j2', context)
    
    def detect_program_type(self, ir_data: dict, program_summary: dict) -> str:
        """
        CRITICAL FIX #4: Detect if program is BATCH, ONLINE, or SERVICE
        
        Analyzes IR data and program summary to determine the appropriate
        execution model for the converted Java application.
        
        Args:
            ir_data: IR.json data for program
            program_summary: Program summary with purpose and overview
            
        Returns:
            'BATCH' | 'ONLINE' | 'SERVICE'
        """
        # Check for CICS/IMS commands (online transaction processing)
        if self._has_cics_commands(ir_data):
            return 'ONLINE'
        
        # Check for file I/O without user interaction (batch processing)
        has_file_io = self._has_file_io(ir_data)
        has_user_interaction = self._has_accept_display(ir_data)
        
        if has_file_io and not has_user_interaction:
            return 'BATCH'
        
        # Check program summary for keywords
        purpose = program_summary.get('purpose', '').lower()
        overview = program_summary.get('overview', '').lower()
        combined_text = f"{purpose} {overview}"
        
        # Batch indicators
        batch_keywords = ['batch', 'job', 'nightly', 'daily', 'weekly', 'monthly', 
                         'scheduled', 'etl', 'extract', 'load', 'process records']
        if any(kw in combined_text for kw in batch_keywords):
            return 'BATCH'
        
        # Online indicators
        online_keywords = ['online', 'transaction', 'cics', 'screen', 'terminal',
                          'interactive', 'user input', 'menu']
        if any(kw in combined_text for kw in online_keywords):
            return 'ONLINE'
        
        # Check for SQL operations (likely service)
        if self._has_sql_operations(ir_data):
            return 'BATCH'  # Default SQL programs to batch
        
        # Default to batch for safety
        return 'BATCH'
    
    def generate_batch_runner(
        self,
        program_name: str,
        service_class: str,
        service_package: str,
        package: str,
        *,
        context_class: Optional[str] = None,
    ) -> str:
        """
        CRITICAL FIX #4: Generate CommandLineRunner for batch programs
        
        Creates a Spring Boot CommandLineRunner that executes the service
        when the application starts.
        
        Args:
            program_name: COBOL program name
            service_class: Service class name (e.g., DiscountFinalService)
            service_package: Package where service is located
            package: Package for the runner class
            
        Returns:
            Java class content
        """
        resolved_ctx = context_class or f"{self.naming.to_pascal_case(program_name)}ProgramContext"
        service_variable = self.naming.to_camel_case(service_class)
        
        context = {
            'package': package,
            'program_name': program_name,
            'service_class': service_class,
            'service_package': service_package,
            'service_variable': service_variable,
            'context_class': resolved_ctx,
            'context_package': self._dto_package(),
        }
        
        return self.template.render('config/batch_runner.java.j2', context)
    
    def generate_rest_controller(self, program_name: str, service_class: str,
                                 service_package: str, package: str) -> str:
        """
        CRITICAL FIX #4: Generate REST controller for online programs
        
        Creates a Spring REST controller that exposes the service as an API endpoint.
        
        Args:
            program_name: COBOL program name
            service_class: Service class name
            service_package: Package where service is located
            package: Package for the controller class
            
        Returns:
            Java class content
        """
        context_class = f"{self.naming.to_pascal_case(program_name)}ProgramContext"
        service_variable = self.naming.to_camel_case(service_class)
        controller_class = f"{self.naming.to_pascal_case(program_name)}Controller"
        
        context = {
            'package': package,
            'program_name': program_name,
            'controller_class': controller_class,
            'service_class': service_class,
            'service_package': service_package,
            'service_variable': service_variable,
            'context_class': context_class,
            'context_package': self._dto_package(),
        }
        
        return self.template.render('config/rest_controller.java.j2', context)
    
    def generate_rest_controller_with_bms(
        self,
        program_name: str,
        service_class: str,
        service_package: str,
        package: str,
        bms_dto_class: str,
        context_class: str,
        context_package: str,
        bms_fields: list,
    ) -> str:
        """
        Generate REST controller for online programs using BMS map DTO as request/response.
        Request body is validated BMS DTO; controller maps to ProgramContext, calls service, maps back to BMS DTO.
        """
        service_variable = self.naming.to_camel_case(service_class)
        controller_class = f"{self.naming.to_pascal_case(program_name)}Controller"
        dto_package = self._dto_package()
        context = {
            "package": package,
            "program_name": program_name,
            "controller_class": controller_class,
            "service_class": service_class,
            "service_package": service_package,
            "service_variable": service_variable,
            "context_class": context_class,
            "context_package": context_package,
            "bms_dto_class": bms_dto_class,
            "dto_package": dto_package,
            "bms_fields": bms_fields,
        }
        return self.template.render("config/rest_controller_bms.java.j2", context)
    
    def generate_cics_transaction_controller(
        self,
        entries: list,
        package: str,
        context_package: str,
    ) -> str:
        """
        Generate a single REST controller that routes CICS transaction IDs to program services.
        Each transaction gets an endpoint e.g. POST /api/cics/PINQ that delegates to the mapped program's service.
        
        Args:
            entries: List of dicts with transaction_id, program_name, service_class, service_package, service_variable, context_class
            package: Package for the controller class
            context_package: Package for program context DTOs
            
        Returns:
            Java class content
        """
        # Unique (service_package, service_class, service_variable) for imports and @Autowired
        seen_svc = set()
        unique_services = []
        for e in entries:
            key = (e.get("service_package"), e.get("service_class"))
            if key not in seen_svc and key[0] and key[1]:
                seen_svc.add(key)
                unique_services.append({
                    "service_package": e["service_package"],
                    "service_class": e["service_class"],
                    "service_variable": e.get("service_variable", self.naming.to_camel_case(e["service_class"])),
                })
        seen_ctx = set()
        unique_contexts = []
        for e in entries:
            cls = e.get("context_class")
            if cls and cls not in seen_ctx:
                seen_ctx.add(cls)
                unique_contexts.append({"context_class": cls})
        context = {
            "package": package,
            "context_package": context_package,
            "entries": entries,
            "unique_services": unique_services,
            "unique_contexts": unique_contexts,
        }
        return self.template.render("config/cics_transaction_controller.java.j2", context)
    
    def generate_jcl_batch_runner(
        self,
        steps: list,
        package: str,
        context_package: str,
    ) -> str:
        """
        Generate a single CommandLineRunner that runs batch programs in JCL order.
        Uses batch_schedule.sequence and jcl_metadata for step names.
        
        Args:
            steps: List of dicts with step_name, program_name, service_class, service_package, service_variable, context_class
            package: Package for the runner class
            context_package: Package for program context DTOs
            
        Returns:
            Java class content
        """
        unique_services = []
        seen_svc = set()
        for s in steps:
            key = (s.get("service_package"), s.get("service_class"))
            if key not in seen_svc and key[0] and key[1]:
                seen_svc.add(key)
                unique_services.append({
                    "service_package": s["service_package"],
                    "service_class": s["service_class"],
                    "service_variable": s.get("service_variable", self.naming.to_camel_case(s["service_class"])),
                })
        seen_ctx = set()
        unique_contexts = []
        for s in steps:
            cls = s.get("context_class")
            if cls and cls not in seen_ctx:
                seen_ctx.add(cls)
                unique_contexts.append({"context_class": cls})
        context = {
            "package": package,
            "context_package": context_package,
            "steps": steps,
            "unique_services": unique_services,
            "unique_contexts": unique_contexts,
        }
        return self.template.render("config/jcl_batch_runner.java.j2", context)
    
    def _has_cics_commands(self, ir_data: dict) -> bool:
        """Check if IR contains CICS commands"""
        def find_cics(obj):
            if isinstance(obj, dict):
                stype = obj.get('stype', '')
                if stype in ['EXEC_CICS', 'CICS']:
                    return True
                # Check for CICS keywords in statements
                data = obj.get('data', {})
                if isinstance(data, dict):
                    for value in data.values():
                        if isinstance(value, str) and 'CICS' in value.upper():
                            return True
                for value in obj.values():
                    if find_cics(value):
                        return True
            elif isinstance(obj, list):
                for item in obj:
                    if find_cics(item):
                        return True
            return False
        
        return find_cics(ir_data)
    
    def _has_file_io(self, ir_data: dict) -> bool:
        """Check if IR contains file I/O operations"""
        def find_file_io(obj):
            if isinstance(obj, dict):
                stype = obj.get('stype', '')
                if stype in ['OPEN', 'READ', 'WRITE', 'CLOSE']:
                    return True
                for value in obj.values():
                    if find_file_io(value):
                        return True
            elif isinstance(obj, list):
                for item in obj:
                    if find_file_io(item):
                        return True
            return False
        
        return find_file_io(ir_data)
    
    def _has_accept_display(self, ir_data: dict) -> bool:
        """Check if IR contains ACCEPT/DISPLAY statements (user interaction)"""
        def find_accept_display(obj):
            if isinstance(obj, dict):
                stype = obj.get('stype', '')
                if stype in ['ACCEPT', 'DISPLAY']:
                    return True
                for value in obj.values():
                    if find_accept_display(value):
                        return True
            elif isinstance(obj, list):
                for item in obj:
                    if find_accept_display(item):
                        return True
            return False
        
        return find_accept_display(ir_data)
    
    def _has_sql_operations(self, ir_data: dict) -> bool:
        """Check if IR contains SQL operations"""
        def find_sql(obj):
            if isinstance(obj, dict):
                if obj.get('stype') == 'SQL':
                    return True
                for value in obj.values():
                    if find_sql(value):
                        return True
            elif isinstance(obj, list):
                for item in obj:
                    if find_sql(item):
                        return True
            return False
        
        return find_sql(ir_data)
