"""
Compliant Service Template

Template for creating services that follow the DAO/Domain separation pattern.
This template demonstrates the correct implementation of all service layer rules:

1. Services must inject all required DAOs
2. Services must retrieve domain objects via getContext()
3. Services must NEVER return DAOs
4. Services must NEVER call flag methods on non-flag domain objects
5. Services must NEVER assume implicit global state
"""

from typing import Optional, List, Dict, Any
import logging
from pathlib import Path
from utils.system_logging import SystemLogger


class CompliantServiceTemplate:
    """
    Template service that demonstrates proper DAO/Domain separation.
    
    This service shows the correct patterns for:
    - DAO injection via constructor
    - Domain object retrieval via getContext()
    - Returning domain objects, never DAOs
    - Proper flag object handling
    - Explicit dependency injection (no global state)
    """
    
    def __init__(self, working_storage_dao, convert_flag_dao, logger: Optional[logging.Logger] = None):
        """
        Initialize service with required DAOs.
        
        RULE 1: Services must inject ALL required DAOs via constructor.
        
        Args:
            working_storage_dao: DAO for working storage data
            convert_flag_dao: DAO for conversion flags
            logger: Optional logger (injected, not global)
        """
        # ✅ CORRECT: Inject all required DAOs
        self.working_storage_dao = working_storage_dao
        self.convert_flag_dao = convert_flag_dao
        
        # ✅ CORRECT: Inject logger instead of using global
        self.logger = logger or SystemLogger("services.compliant_service_template")
    
    def load_working_storage(self, cobol_bytes: bytes):
        """
        Load working storage data from COBOL bytes.
        
        RULE 2: Services must retrieve domain objects via getContext()
        RULE 3: Services must NEVER return DAOs
        
        Returns:
            Domain object (WorkingStorage), NOT DAO
        """
        # ✅ CORRECT: Load data into DAO
        self.working_storage_dao.loadFromBytes(cobol_bytes)
        
        # ✅ CORRECT: Return domain object via getContext(), NOT the DAO
        return self.working_storage_dao.getContext()
    
    def process_record(self, cobol_bytes: bytes):
        """
        Process a COBOL record with proper domain object handling.
        
        Demonstrates correct usage of multiple DAOs and domain objects.
        """
        # ✅ CORRECT: Load data and get domain objects
        working_storage = self.load_working_storage(cobol_bytes)
        
        # Load conversion flags
        self.convert_flag_dao.loadFromBytes(cobol_bytes)
        convert_flags = self.convert_flag_dao.getContext()
        
        # ✅ CORRECT: Work with domain objects, not DAOs
        total_amount = working_storage.getWsTotalAmount()
        customer_name = working_storage.getWsCustomerName()
        
        # ✅ CORRECT: Call flag methods only on flag domain objects
        if convert_flags.isConvertActiveFlag():
            self.logger.info(f"Processing active conversion for {customer_name}")
            
        # ✅ CORRECT: Return domain object
        return working_storage
    
    def get_customer_summary(self, cobol_bytes: bytes) -> Dict[str, Any]:
        """
        Get customer summary data.
        
        RULE 3: Services must NEVER return DAOs - always return domain objects or primitives
        """
        # ✅ CORRECT: Get domain object via getContext()
        working_storage = self.load_working_storage(cobol_bytes)
        
        # ✅ CORRECT: Extract data from domain object and return primitives/dict
        return {
            "customer_name": working_storage.getWsCustomerName(),
            "total_amount": working_storage.getWsTotalAmount(),
            "account_number": working_storage.getWsAccountNumber()
        }
    
    def update_customer_data(self, customer_name: str, amount: float):
        """
        Update customer data in working storage.
        
        Demonstrates proper domain object manipulation.
        """
        # ✅ CORRECT: Get domain object for manipulation
        working_storage = self.working_storage_dao.getContext()
        
        # ✅ CORRECT: Update domain object fields
        working_storage.setWsCustomerName(customer_name)
        working_storage.setWsTotalAmount(amount)
        
        # Note: DAO automatically reflects changes since it owns the domain object
        
        return working_storage
    
    def validate_conversion_flags(self, cobol_bytes: bytes) -> bool:
        """
        Validate conversion flags.
        
        RULE 4: Services must NEVER call flag methods on non-flag domain objects
        """
        # ✅ CORRECT: Load flag DAO and get flag domain object
        self.convert_flag_dao.loadFromBytes(cobol_bytes)
        convert_flags = self.convert_flag_dao.getContext()
        
        # ✅ CORRECT: Call flag methods ONLY on flag domain objects
        is_active = convert_flags.isConvertActiveFlag()
        is_complete = convert_flags.isConvertCompleteFlag()
        
        # ❌ WRONG: Don't call flag methods on non-flag objects
        # working_storage = self.working_storage_dao.getContext()
        # is_processed = working_storage.isProcessedFlag()  # VIOLATION!
        
        return is_active and not is_complete
    
    def process_with_external_service(self, cobol_bytes: bytes, external_service):
        """
        Process data with external service dependency.
        
        RULE 5: Services must NEVER assume implicit global state
        """
        # ✅ CORRECT: External service is injected as parameter, not accessed globally
        working_storage = self.load_working_storage(cobol_bytes)
        
        # ✅ CORRECT: Use injected dependency
        result = external_service.process(working_storage)
        
        # ❌ WRONG: Don't access global singletons
        # result = GlobalProcessor.getInstance().process(working_storage)  # VIOLATION!
        
        return result


# Example of INCORRECT service (violations marked)
class NonCompliantServiceExample:
    """
    Example of service with violations - DO NOT USE THIS PATTERN
    """
    
    def __init__(self):
        # ❌ VIOLATION: No DAO injection
        pass
    
    def load_data(self, cobol_bytes: bytes):
        # ❌ VIOLATION: Accessing DAO without injection
        dao = SomeDao()  # Should be injected
        dao.loadFromBytes(cobol_bytes)
        
        # ❌ VIOLATION: Returning DAO instead of domain object
        return dao  # Should return dao.getContext()
    
    def process_data(self, dao):
        # ❌ VIOLATION: Service method receives DAO instead of domain object
        # ❌ VIOLATION: Direct DAO field access
        total = dao.totalAmount  # Should use dao.getContext().getTotalAmount()
        
        # ❌ VIOLATION: Flag method on non-flag object
        if dao.isProcessedFlag():  # Should only call on flag objects
            pass
        
        # ❌ VIOLATION: Global state access
        global processor
        result = processor.process(dao)  # Should inject processor
        
        return result


def _camel_to_snake(name: str) -> str:
    """Convert CamelCase to snake_case"""
    result = ""
    for i, char in enumerate(name):
        if char.isupper() and i > 0:
            result += "_"
        result += char.lower()
    return result


def create_compliant_service_template(
    service_name: str,
    dao_dependencies: List[str],
    base_package: str = "com.company.cobol"
) -> str:
    """
    Generate a compliant service template with proper DAO/Domain separation.
    
    Args:
        service_name: Name of the service class
        dao_dependencies: List of DAO class names this service depends on
        base_package: Base package for imports
        
    Returns:
        Generated service code following the compliant pattern
    """
    # Generate imports
    imports = [
        "from typing import Optional, List, Dict, Any",
        "import logging"
    ]
    
    # Add DAO imports
    for dao in dao_dependencies:
        domain_name = dao.replace("Dao", "").replace("DAO", "")
        imports.append(f"from {base_package}.dao import {dao}")
        imports.append(f"from {base_package}.domain import {domain_name}")
    
    # Generate constructor parameters
    dao_params = []
    dao_assignments = []
    dao_field_names = []
    
    for dao in dao_dependencies:
        # Convert CamelCase to snake_case for parameter names
        param_name = _camel_to_snake(dao)
        dao_field_names.append(param_name)
        
        dao_params.append(f"{param_name}: {dao}")
        dao_assignments.append(f"        self.{param_name} = {param_name}")
    
    constructor_params = ", ".join(dao_params)
    if constructor_params:
        constructor_params = constructor_params + ", logger: Optional[logging.Logger] = None"
    else:
        constructor_params = "logger: Optional[logging.Logger] = None"
    
    dao_assignments_str = "\n".join(dao_assignments)
    
    # Generate example code using first DAO
    first_dao_field = dao_field_names[0] if dao_field_names else "data_dao"
    
    template = f'''"""
{service_name}

Service following DAO/Domain separation pattern.
Generated template - implement business logic while maintaining architectural compliance.
"""

{chr(10).join(imports)}


class {service_name}:
    """
    Service for handling business logic with proper DAO/Domain separation.
    
    ARCHITECTURAL RULES ENFORCED:
    1. Services must inject all required DAOs
    2. Services must retrieve domain objects via getContext()
    3. Services must NEVER return DAOs
    4. Services must NEVER call flag methods on non-flag domain objects
    5. Services must NEVER assume implicit global state
    """
    
    def __init__(self, {constructor_params}):
        """
        Initialize service with required DAOs.
        
        RULE 1: Services must inject ALL required DAOs via constructor.
        """
{dao_assignments_str}
        self.logger = logger or SystemLogger("services.compliant_service_template")
    
    def load_record(self, cobol_bytes: bytes):
        """
        Load record from COBOL bytes.
        
        RULE 2: Services must retrieve domain objects via getContext()
        RULE 3: Services must NEVER return DAOs
        
        Returns:
            Domain object, NOT DAO
        """
        # TODO: Implement data loading logic
        # Example for first DAO:
        # self.{first_dao_field}.loadFromBytes(cobol_bytes)
        # return self.{first_dao_field}.getContext()
        
        raise NotImplementedError("Implement data loading logic")
    
    def process_business_logic(self, domain_object):
        """
        Process business logic using domain objects.
        
        Args:
            domain_object: Domain object (NOT DAO)
            
        Returns:
            Processed domain object or result
        """
        # TODO: Implement business logic
        # ✅ CORRECT: Work with domain object methods
        # result = domain_object.getSomeField()
        
        # ✅ CORRECT: Return domain objects or primitives, never DAOs
        return domain_object
    
    # TODO: Add more business methods following the same pattern
'''
    
    return template


if __name__ == "__main__":
    # Example usage
    template = create_compliant_service_template(
        "CustomerProcessingService",
        ["WorkingStorageDao", "ConvertFlagDao"],
        "com.company.cobol"
    )
    
    print("Generated Compliant Service Template:")
    print("=" * 50)
    print(template)