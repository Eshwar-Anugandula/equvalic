#!/usr/bin/env python3
"""
LLM-Driven Field Discovery for Gate D - Healing "Undeclared Intent"

This module implements an intelligent LLM-based field discovery system that handles
scenarios where the LLM writes logic for variables it assumes exist but weren't 
included in the original template generation.

Key Features:
1. LLM-Driven Field Classification (Working-Storage vs Local Variable)
2. Enhanced Variable Registry Lookup
3. Automatic Domain Class Template Updates
4. Automatic DAO Template Updates
5. Re-compilation Workflow Integration

The system resolves "cannot find symbol" errors by intelligently determining if
missing variables are COBOL Working-Storage fields that should be added to the
Domain class, or local temporary variables that should be declared locally.
"""

import re
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from enum import Enum

from utils.path_utils import safe_open

logger = logging.getLogger(__name__)


class FieldType(Enum):
    """Types of fields identified by LLM"""
    WORKING_STORAGE = "working_storage"
    LOCAL_TEMPORARY = "local_temporary"
    UNKNOWN = "unknown"


@dataclass
class FieldDiscoveryContext:
    """Context information for LLM-driven field discovery"""
    variable_name: str
    usage_context: str
    file_path: str
    line_number: int
    method_context: str
    surrounding_code: str
    error_message: str


@dataclass
class FieldClassificationResult:
    """Result of LLM field classification"""
    field_type: FieldType
    confidence_score: float
    reasoning: str
    cobol_field_name: Optional[str] = None
    suggested_java_type: Optional[str] = None
    is_working_storage: bool = False


@dataclass
class FieldDiscoveryResult:
    """Result of complete field discovery process"""
    success: bool
    field_added: bool
    domain_class_updated: bool
    dao_updated: bool
    registry_field_found: bool
    field_classification: Optional[FieldClassificationResult] = None
    registry_field_mapping: Optional[Dict[str, Any]] = None
    updates_applied: List[str] = None
    error_message: str = ""


class LLMFieldDiscovery:
    """
    LLM-Driven Field Discovery System
    
    Handles "Undeclared Intent" scenarios where LLM writes logic for variables
    that weren't included in the original template. Uses LLM to classify missing
    variables and automatically updates Domain classes and DAOs when appropriate.
    
    Process:
    1. Detect "cannot find symbol" for variables in Service methods
    2. Ask LLM: "Is this variable a missing Working-Storage field or local temporary?"
    3. If Working-Storage: Look up in enhanced_variable_registry
    4. If found: Update Domain class template and DAO, then re-run compilation
    """
    
    def __init__(self, enhanced_registry=None, llm_client=None, 
                 java_template_generator=None, java_code_generator=None):
        self.enhanced_registry = enhanced_registry
        self.llm_client = llm_client
        self.java_template_generator = java_template_generator
        self.java_code_generator = java_code_generator
        
        # Field discovery tracking
        self.discovery_attempts = []
        self.successful_discoveries = []
        self.failed_discoveries = []
        
        # Template update tracking
        self.domain_updates = []
        self.dao_updates = []
        
        # LLM classification prompts
        self.classification_prompt_template = self._build_classification_prompt_template()
    
    def should_trigger_field_discovery(self, error_message: str, file_path: str) -> bool:
        """
        Determine if field discovery should be triggered for this error.
        
        Triggers for:
        1. "cannot find symbol: variable" errors in Service methods
        2. Variables that look like COBOL Working-Storage fields
        3. Variables used in business logic context (not simple loops/counters)
        
        Args:
            error_message: Compilation error message
            file_path: Path to file with error
            
        Returns:
            True if field discovery should be triggered
        """
        # Must be a "cannot find symbol: variable" error
        if not re.search(r'cannot find symbol.*variable\s+(\w+)', error_message, re.IGNORECASE):
            return False
        
        # Must be in a Service class (where business logic resides)
        if not self._is_service_class(file_path):
            return False
        
        # Extract variable name
        variable_match = re.search(r'cannot find symbol.*variable\s+(\w+)', error_message, re.IGNORECASE)
        if not variable_match:
            return False
        
        variable_name = variable_match.group(1)
        
        # Check if variable looks like COBOL Working-Storage field
        if self._looks_like_working_storage_field(variable_name):
            return True
        
        # Check if variable is used in business logic context
        if self._is_business_logic_context(file_path, variable_name):
            return True
        
        return False
    
    def discover_and_heal_field(self, error_message: str, file_path: str, 
                               line_number: int, java_project_path: Path) -> FieldDiscoveryResult:
        """
        Complete field discovery and healing process.
        
        Process:
        1. Extract field discovery context
        2. Classify field using LLM (Working-Storage vs Local)
        3. If Working-Storage: Look up in Registry
        4. If found: Update Domain class and DAO templates
        5. Re-run compilation to verify fix
        
        Args:
            error_message: Compilation error message
            file_path: Path to file with error
            line_number: Line number of error
            java_project_path: Path to Java project root
            
        Returns:
            Complete field discovery result
        """
        try:
            logger.info(f"🔍 LLM Field Discovery: Processing undeclared variable at {file_path}:{line_number}")
            
            # Step 1: Extract field discovery context
            discovery_context = self._extract_field_discovery_context(
                error_message, file_path, line_number
            )
            
            if not discovery_context:
                return FieldDiscoveryResult(
                    success=False,
                    field_added=False,
                    domain_class_updated=False,
                    dao_updated=False,
                    registry_field_found=False,
                    error_message="Failed to extract field discovery context"
                )
            
            logger.info(f"📋 Analyzing variable: {discovery_context.variable_name}")
            
            # Step 2: Classify field using LLM
            classification_result = self._classify_field_with_llm(discovery_context)
            
            if not classification_result or classification_result.field_type == FieldType.UNKNOWN:
                return FieldDiscoveryResult(
                    success=False,
                    field_added=False,
                    domain_class_updated=False,
                    dao_updated=False,
                    registry_field_found=False,
                    field_classification=classification_result,
                    error_message="LLM could not classify field type"
                )
            
            logger.info(f"🤖 LLM Classification: {classification_result.field_type.value} (confidence: {classification_result.confidence_score:.2f})")
            
            # Step 3: Handle based on classification
            if classification_result.field_type == FieldType.LOCAL_TEMPORARY:
                # Handle local temporary variable (add local declaration)
                return self._handle_local_temporary_variable(discovery_context, classification_result, java_project_path)
            
            elif classification_result.field_type == FieldType.WORKING_STORAGE:
                # Handle Working-Storage field (Registry lookup and template updates)
                return self._handle_working_storage_field(discovery_context, classification_result, java_project_path)
            
            else:
                return FieldDiscoveryResult(
                    success=False,
                    field_added=False,
                    domain_class_updated=False,
                    dao_updated=False,
                    registry_field_found=False,
                    field_classification=classification_result,
                    error_message=f"Unsupported field type: {classification_result.field_type.value}"
                )
            
        except Exception as e:
            logger.error(f"Field discovery failed: {e}")
            return FieldDiscoveryResult(
                success=False,
                field_added=False,
                domain_class_updated=False,
                dao_updated=False,
                registry_field_found=False,
                error_message=str(e)
            )
    
    def _extract_field_discovery_context(self, error_message: str, file_path: str, 
                                       line_number: int) -> Optional[FieldDiscoveryContext]:
        """
        Extract comprehensive context for field discovery.
        
        Args:
            error_message: Compilation error message
            file_path: Path to file with error
            line_number: Line number of error
            
        Returns:
            Field discovery context or None if extraction fails
        """
        try:
            # Extract variable name from error
            variable_match = re.search(r'cannot find symbol.*variable\s+(\w+)', error_message, re.IGNORECASE)
            if not variable_match:
                return None
            
            variable_name = variable_match.group(1)
            
            # Read file to get context
            with open(file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            if line_number > len(lines):
                return None
            
            # Extract surrounding code (5 lines above and below)
            start_line = max(0, line_number - 6)
            end_line = min(len(lines), line_number + 5)
            surrounding_code = ''.join(lines[start_line:end_line])
            
            # Extract usage context (the specific line with the error)
            usage_context = lines[line_number - 1].strip() if line_number <= len(lines) else ""
            
            # Extract method context
            method_context = self._extract_method_context(lines, line_number)
            
            return FieldDiscoveryContext(
                variable_name=variable_name,
                usage_context=usage_context,
                file_path=file_path,
                line_number=line_number,
                method_context=method_context,
                surrounding_code=surrounding_code,
                error_message=error_message
            )
            
        except Exception as e:
            logger.error(f"Failed to extract field discovery context: {e}")
            return None
    
    def _extract_method_context(self, lines: List[str], line_number: int) -> str:
        """Extract the method containing the error line"""
        method_context = "unknown_method"
        
        # Look backwards to find method signature
        for i in range(line_number - 1, max(0, line_number - 20), -1):
            line = lines[i]
            method_match = re.search(r'(public|private|protected)\s+\w+\s+(\w+)\s*\(', line)
            if method_match:
                method_context = method_match.group(2)
                break
        
        return method_context
    
    def _classify_field_with_llm(self, context: FieldDiscoveryContext) -> Optional[FieldClassificationResult]:
        """
        Use LLM to classify if the missing variable is Working-Storage or local temporary.
        
        Args:
            context: Field discovery context
            
        Returns:
            Field classification result from LLM
        """
        try:
            # Generate classification prompt
            classification_prompt = self._generate_classification_prompt(context)
            
            # Call LLM for classification
            llm_response = self._call_llm_for_classification(classification_prompt)
            
            # Parse LLM response
            classification_result = self._parse_classification_response(llm_response, context)
            
            # Track classification attempt
            self.discovery_attempts.append({
                "variable_name": context.variable_name,
                "context": context,
                "prompt": classification_prompt,
                "response": llm_response,
                "result": classification_result,
                "timestamp": "2025-12-31"
            })
            
            return classification_result
            
        except Exception as e:
            logger.error(f"LLM field classification failed: {e}")
            return FieldClassificationResult(
                field_type=FieldType.UNKNOWN,
                confidence_score=0.0,
                reasoning=f"Classification error: {str(e)}"
            )
    
    def _generate_classification_prompt(self, context: FieldDiscoveryContext) -> str:
        """
        Generate LLM prompt for field classification.
        
        Args:
            context: Field discovery context
            
        Returns:
            Classification prompt for LLM
        """
        prompt = f"""# FIELD DISCOVERY - Working-Storage vs Local Variable Classification

## CONTEXT
You are analyzing a Java compilation error where a variable is used but not declared.
Your task is to determine if this missing variable should be:
1. **Working-Storage Field**: A COBOL data field that should be added to the Domain class
2. **Local Temporary Variable**: A local variable that should be declared within the method

## COMPILATION ERROR
**Variable Name**: {context.variable_name}
**Error Message**: {context.error_message}
**File**: {Path(context.file_path).name}
**Method**: {context.method_context}
**Line**: {context.line_number}

## USAGE CONTEXT
**Specific Usage Line**:
```java
{context.usage_context}
```

**Surrounding Code Context**:
```java
{context.surrounding_code}
```

## CLASSIFICATION CRITERIA

### Working-Storage Field Indicators:
- Variable name follows COBOL naming conventions (ws*, work*, temp* with meaningful business names)
- Used for business data storage or processing
- Accessed across multiple statements or methods
- Represents business domain data (amounts, names, dates, flags)
- Used in data transformation or business logic
- Appears to hold persistent state during processing

### Local Temporary Variable Indicators:
- Simple names like i, j, counter, index, temp, result
- Used only within a single method or loop
- Represents temporary calculation results
- Used for iteration, counting, or short-term storage
- Does not represent business domain data
- Scope is clearly local to the current operation

## COBOL NAMING PATTERN ANALYSIS
Common COBOL Working-Storage patterns:
- WS-* (Working Storage prefix)
- WORK-* (Work area prefix)  
- TEMP-* (Temporary storage prefix)
- Business domain names (CUSTOMER-NAME, ACCOUNT-BALANCE, etc.)

## REQUIRED OUTPUT FORMAT
Provide your response in this exact JSON format:

```json
{{
    "field_type": "working_storage" | "local_temporary",
    "confidence": 0.95,
    "reasoning": "Detailed explanation of why this variable is classified as working_storage or local_temporary",
    "cobol_field_name": "WS-FIELD-NAME or null if local_temporary",
    "suggested_java_type": "String|BigDecimal|Integer|Boolean",
    "business_context": "Description of the business purpose if working_storage"
}}
```

## ANALYSIS INSTRUCTIONS
1. **Examine the variable name** for COBOL naming patterns
2. **Analyze the usage context** to understand the variable's purpose
3. **Consider the scope** - is it used locally or does it represent business data?
4. **Evaluate business significance** - does it represent domain data or temporary calculation?
5. **Provide clear reasoning** for your classification decision

Analyze the variable '{context.variable_name}' and classify it as either Working-Storage field or local temporary variable."""

        return prompt
    
    def _call_llm_for_classification(self, prompt: str) -> Dict[str, Any]:
        """
        Call LLM API for field classification.
        
        Args:
            prompt: Classification prompt
            
        Returns:
            LLM response with field classification
        """
        # FIX 2026-02-03: Use real LLM client instead of mock
        if self.llm_client:
            try:
                # Call actual LLM
                response = self.llm_client.generate(prompt)
                
                # Parse JSON response
                try:
                    return json.loads(response)
                except json.JSONDecodeError:
                    # If response is not JSON, try to extract structured data
                    logger.warning("LLM response is not valid JSON, using heuristic parsing")
                    return self._heuristic_classification_from_text(response)
                    
            except Exception as e:
                logger.error(f"LLM call failed: {e}, falling back to heuristic classification")
                return self._heuristic_classification_fallback(prompt)
        else:
            # Fallback to heuristic classification if no LLM client
            logger.warning("No LLM client available, using heuristic classification")
            return self._heuristic_classification_fallback(prompt)
    
    def _heuristic_classification_fallback(self, prompt: str) -> Dict[str, Any]:
        """
        Heuristic classification when LLM is not available.
        
        Uses naming conventions and context clues to classify fields.
        """
        # Extract variable name from prompt
        var_match = re.search(r'variable[:\s]+["`]?(\w+)["`]?', prompt)
        variable_name = var_match.group(1) if var_match else "unknown"
        
        # Heuristic rules
        is_working_storage = False
        confidence = 0.5
        
        # Check for COBOL Working-Storage naming patterns
        if re.match(r'^(ws|WS)[A-Z]', variable_name):
            is_working_storage = True
            confidence = 0.85
        elif re.match(r'^[a-z]+[A-Z]', variable_name) and len(variable_name) > 5:
            # camelCase with reasonable length suggests domain field
            is_working_storage = True
            confidence = 0.70
        
        return {
            "field_type": "working_storage" if is_working_storage else "local_temporary",
            "confidence": confidence,
            "reasoning": f"Heuristic classification based on naming pattern: {variable_name}",
            "cobol_field_name": variable_name.upper().replace('_', '-'),
            "suggested_java_type": "String",  # Conservative default
            "business_context": "Inferred from variable name"
        }
    
    def _heuristic_classification_from_text(self, text_response: str) -> Dict[str, Any]:
        """Parse LLM text response that's not JSON."""
        # Try to extract key information from text
        is_working_storage = "working" in text_response.lower() and "storage" in text_response.lower()
        
        return {
            "field_type": "working_storage" if is_working_storage else "local_temporary",
            "confidence": 0.75,
            "reasoning": text_response[:200],  # First 200 chars
            "cobol_field_name": None,
            "suggested_java_type": "String",
            "business_context": "Extracted from LLM text response"
        }
    
    def _parse_classification_response(self, llm_response: Dict[str, Any], 
                                    context: FieldDiscoveryContext) -> FieldClassificationResult:
        """
        Parse LLM classification response.
        
        Args:
            llm_response: Raw LLM response
            context: Original field discovery context
            
        Returns:
            Structured classification result
        """
        try:
            field_type_str = llm_response.get("field_type", "unknown")
            
            if field_type_str == "working_storage":
                field_type = FieldType.WORKING_STORAGE
            elif field_type_str == "local_temporary":
                field_type = FieldType.LOCAL_TEMPORARY
            else:
                field_type = FieldType.UNKNOWN
            
            return FieldClassificationResult(
                field_type=field_type,
                confidence_score=llm_response.get("confidence", 0.0),
                reasoning=llm_response.get("reasoning", ""),
                cobol_field_name=llm_response.get("cobol_field_name"),
                suggested_java_type=llm_response.get("suggested_java_type"),
                is_working_storage=(field_type == FieldType.WORKING_STORAGE)
            )
            
        except Exception as e:
            logger.error(f"Failed to parse classification response: {e}")
            return FieldClassificationResult(
                field_type=FieldType.UNKNOWN,
                confidence_score=0.0,
                reasoning=f"Parse error: {str(e)}"
            )
    
    def _handle_local_temporary_variable(self, context: FieldDiscoveryContext, 
                                       classification: FieldClassificationResult,
                                       java_project_path: Path) -> FieldDiscoveryResult:
        """
        Handle local temporary variable by adding local declaration.
        
        Args:
            context: Field discovery context
            classification: LLM classification result
            java_project_path: Path to Java project root
            
        Returns:
            Field discovery result
        """
        try:
            logger.info(f"🔧 Adding local temporary variable: {context.variable_name}")
            
            # Read the file
            with open(context.file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            # Determine appropriate type and initial value
            java_type = classification.suggested_java_type or "String"
            initial_value = self._get_initial_value_for_type(java_type)
            
            # Find appropriate insertion point (beginning of method)
            insertion_line = self._find_method_start(lines, context.line_number)
            
            if insertion_line == -1:
                return FieldDiscoveryResult(
                    success=False,
                    field_added=False,
                    domain_class_updated=False,
                    dao_updated=False,
                    registry_field_found=False,
                    field_classification=classification,
                    error_message="Could not find method start for local variable insertion"
                )
            
            # Insert local variable declaration
            indent = "        "  # Standard method body indentation
            declaration = f"{indent}{java_type} {context.variable_name} = {initial_value};\n"
            lines.insert(insertion_line, declaration)
            
            # Write back the modified file
            with safe_open(context.file_path, 'w') as f:
                f.writelines(lines)
            
            logger.info(f"✅ Added local variable: {java_type} {context.variable_name} = {initial_value}")
            
            return FieldDiscoveryResult(
                success=True,
                field_added=True,
                domain_class_updated=False,
                dao_updated=False,
                registry_field_found=False,
                field_classification=classification,
                updates_applied=[f"Added local variable: {java_type} {context.variable_name}"]
            )
            
        except Exception as e:
            logger.error(f"Failed to handle local temporary variable: {e}")
            return FieldDiscoveryResult(
                success=False,
                field_added=False,
                domain_class_updated=False,
                dao_updated=False,
                registry_field_found=False,
                field_classification=classification,
                error_message=str(e)
            )
    
    def _handle_working_storage_field(self, context: FieldDiscoveryContext, 
                                    classification: FieldClassificationResult,
                                    java_project_path: Path) -> FieldDiscoveryResult:
        """
        Handle Working-Storage field by Registry lookup and template updates.
        
        Args:
            context: Field discovery context
            classification: LLM classification result
            java_project_path: Path to Java project root
            
        Returns:
            Field discovery result
        """
        try:
            logger.info(f"🔍 Processing Working-Storage field: {context.variable_name}")
            
            # Step 1: Look up field in Enhanced Variable Registry
            registry_field_mapping = self._lookup_field_in_registry(context.variable_name, classification.cobol_field_name)
            
            if not registry_field_mapping:
                logger.warning(f"⚠️ Field {context.variable_name} not found in Enhanced Variable Registry")
                return FieldDiscoveryResult(
                    success=False,
                    field_added=False,
                    domain_class_updated=False,
                    dao_updated=False,
                    registry_field_found=False,
                    field_classification=classification,
                    error_message=f"Field {context.variable_name} not found in Registry"
                )
            
            logger.info(f"✅ Found in Registry: {registry_field_mapping.cobol_name} -> {registry_field_mapping.domain_type}")
            
            # Step 2: Update Domain class template
            domain_updated = self._update_domain_class_template(
                context.variable_name, 
                registry_field_mapping, 
                java_project_path
            )
            
            # Step 3: Update DAO template
            dao_updated = self._update_dao_template(
                context.variable_name, 
                registry_field_mapping, 
                java_project_path
            )
            
            updates_applied = []
            if domain_updated:
                updates_applied.append(f"Updated Domain class with field: {context.variable_name}")
            if dao_updated:
                updates_applied.append(f"Updated DAO with field: {context.variable_name}")
            
            success = domain_updated or dao_updated
            
            if success:
                logger.info(f"✅ Working-Storage field discovery successful: {context.variable_name}")
                self.successful_discoveries.append({
                    "variable_name": context.variable_name,
                    "registry_field": registry_field_mapping,
                    "domain_updated": domain_updated,
                    "dao_updated": dao_updated
                })
            else:
                logger.warning(f"⚠️ Working-Storage field discovery failed: {context.variable_name}")
                self.failed_discoveries.append({
                    "variable_name": context.variable_name,
                    "reason": "Template updates failed"
                })
            
            return FieldDiscoveryResult(
                success=success,
                field_added=success,
                domain_class_updated=domain_updated,
                dao_updated=dao_updated,
                registry_field_found=True,
                field_classification=classification,
                registry_field_mapping=registry_field_mapping.to_dict() if hasattr(registry_field_mapping, 'to_dict') else None,
                updates_applied=updates_applied
            )
            
        except Exception as e:
            logger.error(f"Failed to handle Working-Storage field: {e}")
            return FieldDiscoveryResult(
                success=False,
                field_added=False,
                domain_class_updated=False,
                dao_updated=False,
                registry_field_found=False,
                field_classification=classification,
                error_message=str(e)
            )
    
    def _lookup_field_in_registry(self, variable_name: str, cobol_field_name: Optional[str]):
        """
        Look up field in Enhanced Variable Registry.
        
        Args:
            variable_name: Java variable name
            cobol_field_name: COBOL field name from LLM classification
            
        Returns:
            Registry field mapping or None if not found
        """
        if not self.enhanced_registry:
            return None
        
        # Try direct lookup by variable name
        field_mapping = self.enhanced_registry.get_field_mapping_flexible(variable_name)
        if field_mapping:
            return field_mapping
        
        # Try lookup by COBOL field name if provided
        if cobol_field_name:
            field_mapping = self.enhanced_registry.get_field_mapping_by_cobol_name(cobol_field_name)
            if field_mapping:
                return field_mapping
        
        # Try fuzzy matching
        field_mapping = self.enhanced_registry.find_similar_field(variable_name)
        if field_mapping:
            logger.info(f"🔍 Found similar field via fuzzy matching: {field_mapping.cobol_name}")
            return field_mapping
        
        return None
    
    def _update_domain_class_template(self, variable_name: str, registry_field_mapping, 
                                    java_project_path: Path) -> bool:
        """
        Update Domain class template to include the missing field.
        
        Args:
            variable_name: Java variable name
            registry_field_mapping: Registry field mapping
            java_project_path: Path to Java project root
            
        Returns:
            True if Domain class was updated successfully
        """
        try:
            # Find Domain class file
            domain_files = list(java_project_path.rglob("**/domain/*.java"))
            
            if not domain_files:
                logger.warning("No Domain class files found")
                return False
            
            # Use the first domain file (or find the appropriate one)
            domain_file = domain_files[0]
            
            # Read current content
            with open(domain_file, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Check if field already exists
            if re.search(rf'\b{re.escape(variable_name)}\b', content):
                logger.info(f"Field {variable_name} already exists in Domain class")
                return True
            
            # Generate field declaration
            field_type = registry_field_mapping.domain_type
            field_declaration = f"    private {field_type} {variable_name};"
            
            # Generate getter method
            getter_name = f"get{self._to_pascal_case(variable_name)}"
            getter_method = f"""
    public {field_type} {getter_name}() {{
        return {variable_name};
    }}"""
            
            # Generate setter method
            setter_name = f"set{self._to_pascal_case(variable_name)}"
            setter_method = f"""
    public void {setter_name}({field_type} {variable_name}) {{
        this.{variable_name} = {variable_name};
    }}"""
            
            # Find insertion points
            field_insertion_point = self._find_field_insertion_point(content)
            method_insertion_point = self._find_method_insertion_point(content)
            
            if field_insertion_point == -1 or method_insertion_point == -1:
                logger.warning("Could not find insertion points in Domain class")
                return False
            
            # Insert field declaration
            lines = content.split('\n')
            lines.insert(field_insertion_point, field_declaration)
            
            # Adjust method insertion point due to field insertion
            method_insertion_point += 1
            
            # Insert getter and setter methods
            lines.insert(method_insertion_point, getter_method)
            lines.insert(method_insertion_point + 1, setter_method)
            
            # Write back updated content
            updated_content = '\n'.join(lines)
            with safe_open(domain_file, 'w') as f:
                f.write(updated_content)
            
            logger.info(f"✅ Updated Domain class: Added field {variable_name} with getter/setter")
            
            # Track domain update
            self.domain_updates.append({
                "file": str(domain_file),
                "field_name": variable_name,
                "field_type": field_type,
                "registry_source": registry_field_mapping.cobol_name
            })
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to update Domain class: {e}")
            return False
    
    def _update_dao_template(self, variable_name: str, registry_field_mapping, 
                           java_project_path: Path) -> bool:
        """
        Update DAO template to include the missing field.
        
        Args:
            variable_name: Java variable name
            registry_field_mapping: Registry field mapping
            java_project_path: Path to Java project root
            
        Returns:
            True if DAO was updated successfully
        """
        try:
            # Find DAO files
            dao_files = list(java_project_path.rglob("**/*Dao.java"))
            
            if not dao_files:
                logger.warning("No DAO files found")
                return False
            
            # Update all DAO files
            updated_count = 0
            
            for dao_file in dao_files:
                if self._update_single_dao_file(dao_file, variable_name, registry_field_mapping):
                    updated_count += 1
            
            if updated_count > 0:
                logger.info(f"✅ Updated {updated_count} DAO file(s) with field {variable_name}")
                return True
            else:
                logger.warning(f"Failed to update any DAO files with field {variable_name}")
                return False
            
        except Exception as e:
            logger.error(f"Failed to update DAO templates: {e}")
            return False
    
    def _update_single_dao_file(self, dao_file: Path, variable_name: str, registry_field_mapping) -> bool:
        """Update a single DAO file with the missing field"""
        try:
            with open(dao_file, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Check if field is already handled in DAO
            if re.search(rf'\.set{self._to_pascal_case(variable_name)}\(', content):
                logger.info(f"Field {variable_name} already exists in DAO {dao_file.name}")
                return True
            
            # Find appropriate insertion point (usually in a mapping method)
            insertion_point = self._find_dao_insertion_point(content)
            
            if insertion_point == -1:
                logger.warning(f"Could not find insertion point in DAO {dao_file.name}")
                return False
            
            # Generate DAO field mapping code
            field_type = registry_field_mapping.domain_type
            pascal_name = self._to_pascal_case(variable_name)
            
            # Generate appropriate mapping based on field type
            if field_type == "String":
                mapping_code = f"        context.set{pascal_name}(rs.getString(\"{variable_name}\"));"
            elif field_type == "BigDecimal":
                mapping_code = f"        context.set{pascal_name}(rs.getBigDecimal(\"{variable_name}\"));"
            elif field_type == "Integer":
                mapping_code = f"        context.set{pascal_name}(rs.getInt(\"{variable_name}\"));"
            elif field_type == "Boolean":
                mapping_code = f"        context.set{pascal_name}(rs.getBoolean(\"{variable_name}\"));"
            else:
                mapping_code = f"        context.set{pascal_name}(rs.getObject(\"{variable_name}\"));"
            
            # Insert the mapping code
            lines = content.split('\n')
            lines.insert(insertion_point, mapping_code)
            
            # Write back updated content
            updated_content = '\n'.join(lines)
            with safe_open(dao_file, 'w') as f:
                f.write(updated_content)
            
            logger.info(f"✅ Updated DAO {dao_file.name}: Added mapping for {variable_name}")
            
            # Track DAO update
            self.dao_updates.append({
                "file": str(dao_file),
                "field_name": variable_name,
                "field_type": field_type,
                "mapping_code": mapping_code.strip()
            })
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to update DAO file {dao_file}: {e}")
            return False
    
    # Helper methods
    
    def _is_service_class(self, file_path: str) -> bool:
        """Check if file is a Service class"""
        return "service" in file_path.lower() or file_path.endswith("Service.java")
    
    def _looks_like_working_storage_field(self, variable_name: str) -> bool:
        """Check if variable name looks like COBOL Working-Storage field"""
        name_lower = variable_name.lower()
        
        # Exclude obvious local variable names
        local_variable_names = ["i", "j", "k", "counter", "index", "temp", "result", "value", "item"]
        if name_lower in local_variable_names:
            return False
        
        # COBOL Working-Storage naming patterns
        ws_patterns = [
            "ws", "work", "wrk", "tmp", "storage", "store",
            "customer", "account", "balance", "amount", "total", "count",
            "name", "address", "date", "time", "flag", "status", "code"
        ]
        
        return any(pattern in name_lower for pattern in ws_patterns)
    
    def _is_business_logic_context(self, file_path: str, variable_name: str) -> bool:
        """Check if variable is used in business logic context"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Look for business logic indicators around the variable usage
            business_indicators = [
                "calculate", "compute", "process", "validate", "transform",
                "convert", "format", "parse", "business", "logic", "rule"
            ]
            
            # Find lines containing the variable
            lines = content.split('\n')
            for line in lines:
                if variable_name in line:
                    line_lower = line.lower()
                    if any(indicator in line_lower for indicator in business_indicators):
                        return True
            
            return False
            
        except Exception:
            return False
    
    def _get_initial_value_for_type(self, java_type: str) -> str:
        """Get appropriate initial value for Java type"""
        type_defaults = {
            "String": "\"\"",
            "BigDecimal": "BigDecimal.ZERO",
            "Integer": "0",
            "Boolean": "false",
            "Long": "0L",
            "Double": "0.0"
        }
        return type_defaults.get(java_type, "null")
    
    def _find_method_start(self, lines: List[str], error_line: int) -> int:
        """Find the start of the method containing the error"""
        # Look backwards to find method opening brace
        for i in range(error_line - 1, max(0, error_line - 20), -1):
            line = lines[i].strip()
            if '{' in line and ('public' in line or 'private' in line or 'protected' in line):
                return i + 1  # Insert after the opening brace line
        return -1
    
    def _find_field_insertion_point(self, content: str) -> int:
        """Find appropriate insertion point for field in Domain class"""
        lines = content.split('\n')
        
        # Look for existing fields or class opening brace
        for i, line in enumerate(lines):
            if 'private ' in line and ('String ' in line or 'BigDecimal ' in line or 'Integer ' in line):
                # Insert after existing fields
                continue
            elif 'public ' in line and ('get' in line or 'set' in line):
                # Found first method, insert field before it
                return i
        
        # Fallback: insert after class declaration
        for i, line in enumerate(lines):
            if 'public class ' in line:
                # Find opening brace
                for j in range(i, min(i + 5, len(lines))):
                    if '{' in lines[j]:
                        return j + 1
        
        return -1
    
    def _find_method_insertion_point(self, content: str) -> int:
        """Find appropriate insertion point for methods in Domain class"""
        lines = content.split('\n')
        
        # Insert before the closing brace of the class
        for i in range(len(lines) - 1, -1, -1):
            if lines[i].strip() == '}':
                return i
        
        return len(lines)
    
    def _find_dao_insertion_point(self, content: str) -> int:
        """Find appropriate insertion point in DAO file"""
        lines = content.split('\n')
        
        # Look for existing context.set calls
        for i, line in enumerate(lines):
            if 'context.set' in line and '(' in line:
                # Insert after existing set calls
                continue
            elif 'return context' in line:
                # Insert before return statement
                return i
        
        # Fallback: insert before method closing brace
        for i in range(len(lines) - 1, -1, -1):
            if lines[i].strip() == '}' and i > 0:
                return i
        
        return -1
    
    def _to_pascal_case(self, name: str) -> str:
        """Convert name to PascalCase"""
        if not name:
            return ""
        return name[0].upper() + name[1:] if len(name) > 1 else name.upper()
    
    def _build_classification_prompt_template(self) -> str:
        """Build the classification prompt template"""
        return """# FIELD DISCOVERY - Working-Storage vs Local Variable Classification

## CONTEXT
You are analyzing a Java compilation error where a variable is used but not declared.
Your task is to determine if this missing variable should be:
1. **Working-Storage Field**: A COBOL data field that should be added to the Domain class
2. **Local Temporary Variable**: A local variable that should be declared within the method

{context_details}

## CLASSIFICATION CRITERIA

### Working-Storage Field Indicators:
- Variable name follows COBOL naming conventions (ws*, work*, temp* with meaningful business names)
- Used for business data storage or processing
- Accessed across multiple statements or methods
- Represents business domain data (amounts, names, dates, flags)

### Local Temporary Variable Indicators:
- Simple names like i, j, counter, index, temp, result
- Used only within a single method or loop
- Represents temporary calculation results
- Does not represent business domain data

{output_format}"""
    
    # ── Batch API (FIX 2026-02-16: reduce LLM token explosion) ──────────

    def discover_and_heal_fields_batch(
        self,
        errors: List[Dict[str, Any]],
        java_project_path: Path,
    ) -> List["FieldDiscoveryResult"]:
        """Classify and heal multiple undeclared-variable errors in ONE LLM call.

        All *errors* are assumed to belong to the same file.  The method:
        1. Extracts a FieldDiscoveryContext per error.
        2. Builds a single combined prompt listing every variable.
        3. Makes one LLM call that returns a JSON **array** of classifications.
        4. Applies fixes bottom-up (highest line number first) so line-shift
           from earlier insertions does not corrupt later ones.

        Falls back to per-error ``discover_and_heal_field`` if the batch LLM
        call fails or returns an unparseable response.

        Args:
            errors: list of error dicts (must all share the same ``file`` key).
            java_project_path: root of the Java project on disk.

        Returns:
            List of FieldDiscoveryResult (one per error, in input order).
        """
        if not errors:
            return []

        # ── 1. Build contexts ────────────────────────────────────────────
        contexts: List[FieldDiscoveryContext] = []
        for err in errors:
            ctx = self._extract_field_discovery_context(
                err.get("message", ""),
                err.get("file", ""),
                err.get("line", 0),
            )
            if ctx:
                contexts.append(ctx)

        if not contexts:
            return []

        # If only one error, just delegate to the single-error path
        if len(contexts) == 1:
            result = self.discover_and_heal_field(
                error_message=contexts[0].error_message,
                file_path=contexts[0].file_path,
                line_number=contexts[0].line_number,
                java_project_path=java_project_path,
            )
            return [result]

        # ── 2. Build combined prompt ─────────────────────────────────────
        batch_prompt = self._generate_batch_classification_prompt(contexts)

        # ── 3. Single LLM call ───────────────────────────────────────────
        batch_response = self._call_llm_for_classification(batch_prompt)

        # ── 4. Parse array of classifications ────────────────────────────
        classifications_list: List[Optional[FieldClassificationResult]] = (
            self._parse_batch_classification_response(batch_response, contexts)
        )

        # ── 5. Apply fixes bottom-up ────────────────────────────────────
        # Pair (context, classification) and sort by descending line number
        paired = list(zip(contexts, classifications_list))
        paired.sort(key=lambda p: p[0].line_number, reverse=True)

        # Map context -> result for final ordering
        result_map: Dict[int, FieldDiscoveryResult] = {}  # id(context) -> result

        for ctx, classification in paired:
            if classification is None or classification.field_type == FieldType.UNKNOWN:
                result_map[id(ctx)] = FieldDiscoveryResult(
                    success=False, field_added=False,
                    domain_class_updated=False, dao_updated=False,
                    registry_field_found=False,
                    field_classification=classification,
                    error_message="LLM batch could not classify field",
                )
                continue

            if classification.field_type == FieldType.LOCAL_TEMPORARY:
                res = self._handle_local_temporary_variable(ctx, classification, java_project_path)
            elif classification.field_type == FieldType.WORKING_STORAGE:
                res = self._handle_working_storage_field(ctx, classification, java_project_path)
            else:
                res = FieldDiscoveryResult(
                    success=False, field_added=False,
                    domain_class_updated=False, dao_updated=False,
                    registry_field_found=False,
                    field_classification=classification,
                    error_message=f"Unsupported field type: {classification.field_type.value}",
                )
            result_map[id(ctx)] = res

        # Return results in original input order
        return [result_map.get(id(ctx), FieldDiscoveryResult(
            success=False, field_added=False,
            domain_class_updated=False, dao_updated=False,
            registry_field_found=False,
            error_message="Context lost during batch processing",
        )) for ctx in contexts]

    def _generate_batch_classification_prompt(
        self, contexts: List[FieldDiscoveryContext]
    ) -> str:
        """Build a single LLM prompt that classifies N variables at once."""
        variables_section = ""
        for i, ctx in enumerate(contexts, 1):
            variables_section += f"""
### Variable {i}
- **Name**: {ctx.variable_name}
- **Error**: {ctx.error_message}
- **File**: {Path(ctx.file_path).name}
- **Line**: {ctx.line_number}
- **Method**: {ctx.method_context}
- **Usage**:
```java
{ctx.usage_context}
```
- **Surrounding code**:
```java
{ctx.surrounding_code}
```
"""

        return f"""# BATCH FIELD DISCOVERY — Classify {len(contexts)} variables in ONE pass

## TASK
For each variable below, decide whether it is:
1. **working_storage** — a COBOL data field that belongs on the Domain class
2. **local_temporary** — a local variable declared inside the method

## VARIABLES
{variables_section}

## CLASSIFICATION CRITERIA (same for every variable)

### Working-Storage indicators
- COBOL naming (ws*, work*, temp* with business meaning)
- Business data: amounts, names, dates, flags
- Accessed across statements / methods
- Persistent state during processing

### Local-Temporary indicators
- Simple names: i, j, counter, index, temp, result
- Used only inside one method / loop
- Temporary calculation results
- No business-domain meaning

## REQUIRED OUTPUT — JSON **array** with exactly {len(contexts)} elements

```json
[
  {{
    "variable_index": 1,
    "variable_name": "...",
    "field_type": "working_storage" | "local_temporary",
    "confidence": 0.95,
    "reasoning": "...",
    "cobol_field_name": "WS-FIELD-NAME or null",
    "suggested_java_type": "String|BigDecimal|Integer|Boolean"
  }}
]
```

Return ONLY the JSON array, no extra text."""

    def _parse_batch_classification_response(
        self,
        llm_response: Any,
        contexts: List[FieldDiscoveryContext],
    ) -> List[Optional[FieldClassificationResult]]:
        """Parse a batch LLM response into per-variable FieldClassificationResult."""
        results: List[Optional[FieldClassificationResult]] = [None] * len(contexts)

        try:
            # llm_response may already be a list (parsed JSON) or a dict
            items: list
            if isinstance(llm_response, list):
                items = llm_response
            elif isinstance(llm_response, dict) and "classifications" in llm_response:
                items = llm_response["classifications"]
            elif isinstance(llm_response, dict):
                # Single-item response wrapped in dict — treat as list of one
                items = [llm_response]
            else:
                logger.warning("Batch LLM response is not a list; falling back to None results")
                return results

            for item in items:
                idx = item.get("variable_index", 0) - 1  # 1-based -> 0-based
                if idx < 0 or idx >= len(contexts):
                    # Try matching by variable_name
                    vname = item.get("variable_name", "")
                    for j, ctx in enumerate(contexts):
                        if ctx.variable_name == vname and results[j] is None:
                            idx = j
                            break
                    else:
                        continue

                results[idx] = self._parse_classification_response(item, contexts[idx])

        except Exception as e:
            logger.error(f"Failed to parse batch classification response: {e}")

        return results

    def get_field_discovery_statistics(self) -> Dict[str, Any]:
        """Get field discovery statistics"""
        return {
            "total_attempts": len(self.discovery_attempts),
            "successful_discoveries": len(self.successful_discoveries),
            "failed_discoveries": len(self.failed_discoveries),
            "success_rate": len(self.successful_discoveries) / max(1, len(self.discovery_attempts)),
            "domain_updates": len(self.domain_updates),
            "dao_updates": len(self.dao_updates),
            "working_storage_fields_added": sum(1 for d in self.successful_discoveries if d.get("registry_field")),
            "local_variables_added": len(self.discovery_attempts) - len(self.successful_discoveries)
        }


def create_mock_llm_field_discovery():
    """Create a mock LLM Field Discovery for testing"""
    
    class MockRegistry:
        def get_field_mapping_flexible(self, field_name):
            mappings = {
                "wsCustomerBalance": MockFieldMapping("WS-CUSTOMER-BALANCE", "BigDecimal"),
                "wsAccountName": MockFieldMapping("WS-ACCOUNT-NAME", "String"),
                "wsProcessingFlag": MockFieldMapping("WS-PROCESSING-FLAG", "Boolean")
            }
            return mappings.get(field_name)
        
        def get_field_mapping_by_cobol_name(self, cobol_name):
            cobol_mappings = {
                "WS-CUSTOMER-BALANCE": MockFieldMapping("WS-CUSTOMER-BALANCE", "BigDecimal"),
                "WS-ACCOUNT-NAME": MockFieldMapping("WS-ACCOUNT-NAME", "String")
            }
            return cobol_mappings.get(cobol_name)
        
        def find_similar_field(self, field_name):
            # Simple fuzzy matching
            if "balance" in field_name.lower():
                return MockFieldMapping("WS-CUSTOMER-BALANCE", "BigDecimal")
            elif "name" in field_name.lower():
                return MockFieldMapping("WS-ACCOUNT-NAME", "String")
            return None
    
    class MockFieldMapping:
        def __init__(self, cobol_name, domain_type):
            self.cobol_name = cobol_name
            self.domain_type = domain_type
        
        def to_dict(self):
            return {
                "cobol_name": self.cobol_name,
                "domain_type": self.domain_type
            }
    
    return LLMFieldDiscovery(
        enhanced_registry=MockRegistry(),
        llm_client=None,
        java_template_generator=None,
        java_code_generator=None
    )


if __name__ == "__main__":
    # Test the LLM Field Discovery system
    field_discovery = create_mock_llm_field_discovery()
    
    # Test field discovery
    result = field_discovery.discover_and_heal_field(
        error_message="cannot find symbol: variable wsCustomerBalance",
        file_path="CustomerService.java",
        line_number=25,
        java_project_path=Path("test_project")
    )
    
    print("🔍 LLM Field Discovery Test Results:")
    print(f"✅ Success: {result.success}")
    print(f"🏗️ Field Added: {result.field_added}")
    print(f"📝 Domain Updated: {result.domain_class_updated}")
    print(f"🗃️ DAO Updated: {result.dao_updated}")
    print(f"📊 Registry Found: {result.registry_field_found}")
    if result.field_classification:
        print(f"🤖 Classification: {result.field_classification.field_type.value}")
        print(f"🎯 Confidence: {result.field_classification.confidence_score}")
    print(f"📈 Statistics: {field_discovery.get_field_discovery_statistics()}")