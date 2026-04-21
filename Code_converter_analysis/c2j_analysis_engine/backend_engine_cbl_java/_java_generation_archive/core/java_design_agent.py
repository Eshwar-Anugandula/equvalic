"""
Java Design Agent (Enhanced with Pattern Recognition)
Designs Java/Spring Boot/Spring Batch blueprints from COBOL IR using Hybrid Determinism.

⚠️ DEPRECATION NOTICE ⚠️
This module is deprecated and will be removed in version 3.0.
Use BlueprintGenerator from modules.generation.services.blueprint_generator instead.

Migration:
    OLD:
        from core.java_design_agent import JavaDesignAgent
        agent = JavaDesignAgent(llm)
        blueprint = agent.design(ir_data, program_summary, dep_graph)
    
    NEW:
        from modules.generation.services.blueprint_generator import BlueprintGenerator
        generator = BlueprintGenerator()
        result = generator.generate_unified_blueprint(irs, project_dep_graph, output_dir)

Reasons for deprecation:
- Redundant dependency extraction (already in project_dependency_graph.json)
- Doesn't use semantic validation results
- Doesn't use canonical copybook registry
- Missing cross-program context
- 60% more code than needed

The new BlueprintGenerator is 2-3x faster and uses validated data from Gaps 1, 3, 4.
"""

from __future__ import annotations
import warnings

# Issue deprecation warning
warnings.warn(
    "JavaDesignAgent is deprecated and will be removed in version 3.0. "
    "Use BlueprintGenerator from modules.generation.services.blueprint_generator instead.",
    DeprecationWarning,
    stacklevel=2
)

import json
import time
import re
from typing import Dict, Any, Optional, List, Set
from pathlib import Path
import sys

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.language_models.chat_models import BaseChatModel

# [Imports remain the same...]
sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from utils.llm_observability import (
    generate_prompt_id, log_llm_call, log_llm_response, get_model_name
)
from config.config_loader import get_config
from core.blueprint_enrichment import BlueprintEnricher
from core.blueprint_enhancer import BlueprintEnhancer

class JavaDesignAgent:
    """
    Agent that designs Java blueprints using a 'Skeleton-First' approach.
    Now enhanced with PATTERN RECOGNITION to detect Lookups, Enums, and Batch Steps.
    """
    
    def __init__(self, llm: BaseChatModel):
        self.llm = llm
        self.default_package = get_config('java.package.name', 'com.company.cobol')
    
    def design(
        self, 
        ir_data: Dict[str, Any], 
        program_summary: Optional[Dict[str, Any]], 
        dep_graph: Dict[str, Any],
        ir_quality_report: Optional[Dict[str, Any]] = None,
        conversion_id: Optional[str] = None
    ) -> Dict[str, Any]:
        
        program_name = ir_data.get("program_name", "UNKNOWN")
        base_package = self._generate_package_name(program_name)
        
        # Step 1: Deterministic Analysis (The "Anti-Jobol" Phase)
        artifact_type = self._detect_artifact_type(ir_data)
        
        # New: Run Pattern Recognition
        patterns = self._analyze_patterns(ir_data)
        
        # NEW: Extract Enhanced Dependencies (Phase 3)
        enhanced_deps = self._extract_enhanced_dependencies(dep_graph, program_name)
        
        # Build Skeleton using detected patterns and enhanced dependencies
        skeleton = self._create_deterministic_skeleton(
            ir_data, artifact_type, base_package, patterns, enhanced_deps
        )
        
        # Step 2: LLM Refinement (with enhanced dependency context)
        refined_blueprint = self._refine_skeleton_with_llm(
            skeleton, 
            ir_data, 
            program_summary, 
            dep_graph,
            enhanced_deps,
            conversion_id
        )
        
        # Step 3: Enrich with 88-level conditions
        enricher = BlueprintEnricher()
        enriched_blueprint = enricher.enrich_blueprint(refined_blueprint, ir_data)
        
        # Step 4: Enhance with explicit module, package, and file path assignments
        enhancer = BlueprintEnhancer(base_package=base_package)
        enhanced_blueprint = enhancer.enhance(enriched_blueprint)
        
        return enhanced_blueprint
    
    def _extract_enhanced_dependencies(
        self, 
        dep_graph: Dict[str, Any], 
        program_name: str
    ) -> Dict[str, Any]:
        """
        Extract enhanced dependency information from the dependency graph.
        
        Returns:
            {
                'call_frequency': Dict[program, count],
                'file_access_patterns': Dict[file, List[operations]],
                'copybook_dependencies': List[copybooks],
                'data_item_dependencies': Dict[program, List[params]],
                'paragraph_dependencies': Dict[paragraph, List[called_paragraphs]]
            }
        """
        return {
            'call_frequency': dep_graph.get('call_frequency', {}).get(program_name, {}),
            'file_access_patterns': dep_graph.get('file_access_patterns', {}).get(program_name, {}),
            'copybook_dependencies': dep_graph.get('copybook_dependencies', {}).get(program_name, []),
            'data_item_dependencies': dep_graph.get('data_item_dependencies', {}).get(program_name, {}),
            'paragraph_dependencies': dep_graph.get('paragraph_dependencies', {}).get(program_name, {})
        }

    # =========================================================================
    # PHASE 1.5: PATTERN RECOGNITION ENGINE
    # =========================================================================
    
    def _analyze_patterns(self, ir_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Scans COBOL IR for architectural patterns before we design the blueprint.
        """
        patterns = {
            "lookups": set(),      # Tables used in SEARCH verbs
            "enums": set(),        # Variables with multiple 88 levels
            "static_data": set(),  # Group items with REDEFINES + VALUE
            "batch_loops": {},     # Map of Driver Para -> Process Para
            "evaluate_strategies": []  # List of EVALUATE statements with strategy info
        }
        
        # 1. Detect Level-88 Conditions (now stored separately in IR)
        records = ir_data.get("data_model", {}).get("records", [])
        condition_names = {}  # Map field name -> list of condition names
        
        for rec in records:
            # Use the new conditions structure from enhanced IR
            conditions = rec.get("conditions", [])
            for condition in conditions:
                parent_field = condition.get("parent_field")
                condition_name = condition.get("name")
                
                if parent_field and condition_name:
                    if parent_field not in condition_names:
                        condition_names[parent_field] = []
                    condition_names[parent_field].append(condition_name)
                    
                    # Mark parent field as having conditions (for boolean method generation)
                    patterns["enums"].add(parent_field)

            # 2. Detect Static Reference Data (REDEFINES + VALUE)
            if rec.get("redefines") and rec.get("value"):
                patterns["static_data"].add(rec.get("redefines")) # The parent being redefined

        # 3. Detect Control Flow Patterns
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        for para in paragraphs:
            para_name = para.get("name")
            statements = para.get("statements", [])
            
            for stmt_idx, stmt in enumerate(statements):
                # Handle both dict and object access
                stype = None
                if isinstance(stmt, dict):
                    stype = stmt.get("stype", "").upper()
                elif hasattr(stmt, 'stype'):
                    stype = str(stmt.stype).upper()
                
                # Detect EVALUATE statements
                if stype == "EVALUATE":
                    evaluate_info = self._analyze_evaluate_statement(
                        stmt, statements[stmt_idx:], condition_names
                    )
                    if evaluate_info:
                        evaluate_info["paragraph"] = para_name
                        patterns["evaluate_strategies"].append(evaluate_info)
                
                # Detect Lookups (SEARCH)
                verb = None
                if isinstance(stmt, dict):
                    verb = stmt.get("verb", "").upper()
                    
                if verb == "SEARCH" or verb == "SEARCH ALL":
                    table_name = self._extract_table_from_search(stmt)
                    if table_name:
                        patterns["lookups"].add(table_name)
                
                # Detect Batch Loops (PERFORM ... UNTIL)
                if verb == "PERFORM" and "UNTIL" in str(stmt):
                    target_para = stmt.get("target") # Assuming IR links target
                    if target_para:
                        patterns["batch_loops"][para_name] = target_para

        return patterns

    def _extract_table_from_search(self, stmt: Dict) -> Optional[str]:
        """Helper to extract table name from a SEARCH statement object."""
        # Implementation depends on exact IR structure. 
        # Placeholder logic:
        tokens = stmt.get("tokens", [])
        if len(tokens) > 1:
            return tokens[1] # usually "SEARCH TABLE-NAME"
        return None
    
    def _analyze_evaluate_statement(
        self, 
        evaluate_stmt: Dict[str, Any], 
        following_stmts: List[Dict[str, Any]],
        condition_names: Dict[str, List[str]]
    ) -> Optional[Dict[str, Any]]:
        """
        Analyze an EVALUATE statement to determine if it follows a strategy pattern.
        
        Detects:
        - EVALUATE TRUE with 88-level condition testing
        - EVALUATE on field with 88-level values
        
        Returns info dict with:
        - subject: What is being evaluated
        - is_true_pattern: Whether it's EVALUATE TRUE
        - conditions: List of 88-level conditions tested
        - strategy_type: "if_else_chain" or "switch"
        """
        # Extract subject
        subject = None
        if isinstance(evaluate_stmt, dict):
            subject = evaluate_stmt.get("data", {}).get("subject")
        elif hasattr(evaluate_stmt, 'data'):
            subject = evaluate_stmt.data.get("subject")
        
        if not subject:
            return None
        
        subject = subject.strip().upper()
        
        # Check if it's EVALUATE TRUE pattern
        is_true_pattern = subject == "TRUE"
        
        # Collect WHEN clauses
        when_clauses = []
        for stmt in following_stmts:
            stype = None
            if isinstance(stmt, dict):
                stype = stmt.get("stype", "").upper()
            elif hasattr(stmt, 'stype'):
                stype = str(stmt.stype).upper()
            
            if stype == "WHEN":
                condition = None
                if isinstance(stmt, dict):
                    condition = stmt.get("data", {}).get("condition")
                elif hasattr(stmt, 'data'):
                    condition = stmt.data.get("condition")
                
                if condition:
                    when_clauses.append(condition.strip())
            
            # Stop at END-EVALUATE
            if stype == "END-EVALUATE":
                break
        
        if not when_clauses:
            return None
        
        # Check if WHEN clauses use 88-level conditions
        uses_88_conditions = []
        for when_cond in when_clauses:
            # Check if any condition name is referenced
            for field, cond_list in condition_names.items():
                for cond_name in cond_list:
                    if cond_name.upper() in when_cond.upper():
                        uses_88_conditions.append({
                            "condition_name": cond_name,
                            "parent_field": field,
                            "when_clause": when_cond
                        })
        
        # Determine strategy type
        strategy_type = "if_else_chain"  # Default for EVALUATE TRUE
        if not is_true_pattern and subject in condition_names:
            # EVALUATE on a field with 88-levels could be a switch
            strategy_type = "switch_or_if_else"
        
        return {
            "subject": subject,
            "is_true_pattern": is_true_pattern,
            "when_clauses": when_clauses,
            "uses_88_conditions": uses_88_conditions,
            "strategy_type": strategy_type,
            "condition_count": len(when_clauses)
        }

    # =========================================================================
    # PHASE 2: SKELETON BUILDER
    # =========================================================================

    def _create_deterministic_skeleton(
        self, 
        ir_data: Dict[str, Any], 
        artifact_type: str, 
        base_package: str,
        patterns: Dict[str, Any],
        enhanced_deps: Dict[str, Any]
    ) -> Dict[str, Any]:
        
        # 1. Map Entities (excluding Enums and Static Data Configs)
        entities = []
        enums = []
        config_classes = []
        
        # NEW: Extract copybook-based DTOs
        copybook_dtos = []
        for copybook in enhanced_deps.get('copybook_dependencies', []):
            copybook_dtos.append({
                "name": f"{self._to_pascal_case(copybook)}DTO",
                "type": "SHARED_DTO",
                "source_copybook": copybook,
                "description": f"Shared data structure from {copybook} copybook"
            })
        
        for record in ir_data.get("data_model", {}).get("records", []):
            rec_name = record.get("name")
            
            # Pattern: Has Level-88 Conditions? Add boolean methods to entity instead of creating enum
            if rec_name in patterns["enums"]:
                # Don't create a separate enum - add boolean methods to the entity
                entity = {
                    "name": self._to_pascal_case(rec_name),
                    "mapped_from_record": rec_name,
                    "fields": [],
                    "boolean_methods": []  # New: Level-88 condition methods
                }
                
                # Add boolean methods for each Level-88 condition
                conditions = record.get("conditions", [])
                for condition in conditions:
                    if condition.get("parent_field") == rec_name:
                        method_name = f"is{self._to_pascal_case(condition.get('name'))}"
                        entity["boolean_methods"].append({
                            "name": method_name,
                            "condition_name": condition.get("name"),
                            "condition_values": condition.get("condition_values", []),
                            "parent_field": condition.get("parent_field")
                        })
                
                # Add virtual view methods for each Level-66 RENAMES
                renames = record.get("renames", [])
                if renames:
                    if "virtual_views" not in entity:
                        entity["virtual_views"] = []
                    
                    for rename in renames:
                        getter_name = f"get{self._to_pascal_case(rename.get('name'))}"
                        setter_name = f"set{self._to_pascal_case(rename.get('name'))}"
                        
                        entity["virtual_views"].append({
                            "getter_name": getter_name,
                            "setter_name": setter_name,
                            "rename_name": rename.get("name"),
                            "start_field": rename.get("start_field"),
                            "end_field": rename.get("end_field"),
                            "renamed_fields": rename.get("renamed_fields", [])
                        })
                
                entities.append(entity)
                continue # Don't add to enums
                
            # Pattern: Is this a Lookup Table?
            if rec_name in patterns["lookups"] or rec_name in patterns["static_data"]:
                config_classes.append({
                    "name": f"{self._to_pascal_case(rec_name)}ReferenceData",
                    "type": "REFERENCE_LOADER",
                    "mapped_from": rec_name
                })
                continue # Skip adding to entities

            if record.get("level") == 1: 
                entities.append({
                    "name": self._to_pascal_case(rec_name),
                    "mapped_from_record": rec_name,
                    "fields": [] 
                })

        # 2. Map Services (with Pattern awareness and Enhanced Dependencies)
        # ✅ FIX: Avoid double "Service" suffix (SumServiceService → SumService)
        program_name_pascal = self._to_pascal_case(ir_data.get('program_name', 'Main'))
        service_name = program_name_pascal if program_name_pascal.endswith('Service') else f"{program_name_pascal}Service"
        
        default_service = {
            "name": service_name,
            "methods": [],
            "dependencies": []  # NEW: Track service dependencies
        }
        
        # NEW: Add service dependencies based on call frequency
        call_freq = enhanced_deps.get('call_frequency', {})
        data_item_deps = enhanced_deps.get('data_item_dependencies', {})
        
        for called_program, count in call_freq.items():
            # ✅ FIX: Avoid double "Service" suffix for called services too
            called_program_pascal = self._to_pascal_case(called_program)
            service_name_dep = called_program_pascal if called_program_pascal.endswith('Service') else f"{called_program_pascal}Service"
            scope = "singleton" if count > 1 else "prototype"  # Optimize based on frequency
            
            # Get parameters passed to this service
            params = data_item_deps.get(called_program, [])
            
            default_service["dependencies"].append({
                "service_name": service_name_dep,
                "called_program": called_program,
                "call_count": count,
                "scope": scope,
                "parameters": params,
                "description": f"Called {count} time(s) with params: {', '.join(params) if params else 'none'}"
            })
        
        batch_processor_methods = []
        
        # NEW: Use paragraph dependencies to organize methods
        para_deps = enhanced_deps.get('paragraph_dependencies', {})
        
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        for p in paragraphs:
            para_name = p.get("name")
            
            # Check if this paragraph is a "Batch Processor" target
            is_processor = False
            for driver, target in patterns["batch_loops"].items():
                if target == para_name:
                    is_processor = True
                    break
            
            # Check if this paragraph contains EVALUATE strategies
            evaluate_info = None
            for eval_pattern in patterns["evaluate_strategies"]:
                if eval_pattern.get("paragraph") == para_name:
                    evaluate_info = eval_pattern
                    break
            
            # NEW: Get called paragraphs for this paragraph
            called_paragraphs = para_deps.get(para_name, [])
            
            method_stub = {
                "name": self._to_camel_case(para_name),
                "mapped_from_paragraph": para_name,
                "description": f"Logic mapped from {para_name}",
                "params": [],
                "return_type": "void",
                "role": "ITEM_PROCESSOR" if is_processor else "STANDARD",
                "calls_methods": [self._to_camel_case(cp) for cp in called_paragraphs]  # NEW
            }
            
            # Add EVALUATE strategy info to method metadata
            if evaluate_info:
                method_stub["evaluate_strategy"] = {
                    "type": evaluate_info.get("strategy_type"),
                    "subject": evaluate_info.get("subject"),
                    "is_true_pattern": evaluate_info.get("is_true_pattern"),
                    "condition_count": evaluate_info.get("condition_count"),
                    "conditions": evaluate_info.get("uses_88_conditions", [])
                }
            
            if is_processor:
                batch_processor_methods.append(method_stub)
            else:
                default_service["methods"].append(method_stub)

        # 3. Map Repositories (NEW: Based on file access patterns)
        repositories = []
        file_patterns = enhanced_deps.get('file_access_patterns', {})
        
        for file_name, operations in file_patterns.items():
            # Determine repository type based on operations
            has_read = any(op in ["READ", "OPEN-INPUT"] for op in operations)
            has_write = any(op in ["WRITE", "OPEN-OUTPUT"] for op in operations)
            has_io = "OPEN-I-O" in operations
            
            if has_io or (has_read and has_write):
                repo_type = "FULL_CRUD"
            elif has_read and not has_write:
                repo_type = "READ_ONLY"
            elif has_write and not has_read:
                repo_type = "WRITE_ONLY"
            else:
                repo_type = "FULL_CRUD"  # Default
            
            repositories.append({
                "name": f"{self._to_pascal_case(file_name)}Repository",
                "entity_name": self._to_pascal_case(file_name.replace('-FILE', '')),
                "type": repo_type,
                "operations": operations,
                "mapped_from_file": file_name,
                "description": f"{repo_type} repository for {file_name}"
            })

        skeleton = {
            "artifact_type": artifact_type,
            "base_package": base_package,
            "entities": entities,
            "enums": enums,
            "config_classes": config_classes,
            "copybook_dtos": copybook_dtos,  # NEW
            "services": [default_service],
            "repositories": repositories,  # NEW
            "batch_jobs": [],
            "rest_endpoints": [],
            "control_flow_patterns": {
                "evaluate_strategies": patterns["evaluate_strategies"],
                "batch_loops": patterns["batch_loops"]
            },
            "enhanced_dependencies": enhanced_deps  # NEW: Include for reference
        }

        # 3. Special handling for Batch
        if artifact_type == "SPRING_BATCH_JOB":
             # Create a dedicated Processor class if we found a loop pattern
             if batch_processor_methods:
                 skeleton["services"].append({
                     "name": f"{self._to_pascal_case(ir_data.get('program_name'))}ItemProcessor",
                     "methods": batch_processor_methods,
                     "stereotype": "COMPONENT"
                 })
             
             # Mark the main processing service/method for batch delegation
             # This helps SpringBatchGenerator identify which service to wrap
             if skeleton["services"]:
                 # Mark first method of first service as ITEM_PROCESSOR
                 first_service = skeleton["services"][0]
                 if first_service.get("methods"):
                     first_service["methods"][0]["role"] = "ITEM_PROCESSOR"
                     processor_service_name = first_service.get("name", "ProcessingService")
                 else:
                     processor_service_name = None
             else:
                 processor_service_name = None
             
             skeleton["batch_jobs"].append({
                 "job_name": f"{ir_data.get('program_name', 'Batch')}Job",
                 "steps": ["step1_process"],
                 "processor_service": processor_service_name
             })

        return skeleton

    # =========================================================================
    # PHASE 3: LLM REFINEMENT (WITH PHASE 1 OPTIMIZATIONS)
    # =========================================================================
    
    def _create_smart_context(
        self, 
        ir_data: Dict[str, Any], 
        enhanced_deps: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Create minimal, focused context for LLM refinement.
        
        PHASE 1 OPTIMIZATION: Reduce context from ~15KB to ~3KB while preserving
        all crucial information for quality blueprint generation.
        
        What we KEEP (crucial for quality):
        - Program name and purpose
        - Key paragraph operations (READ, WRITE, CALL, COMPUTE, EVALUATE)
        - Entity names and key fields (first 3 fields per entity)
        - All enhanced dependencies (already concise)
        - Business logic patterns
        
        What we REMOVE (redundant/not needed):
        - Full AST details
        - All fields beyond first 3 per entity
        - Low-level statement details
        - Duplicate information
        - Metadata fields
        """
        
        def extract_key_operations(paragraph: Dict[str, Any]) -> List[str]:
            """Extract only the key operations from a paragraph"""
            key_ops = []
            statements = paragraph.get("statements", [])
            
            for stmt in statements:
                # Handle both dict and object access
                verb = None
                if isinstance(stmt, dict):
                    verb = stmt.get("verb", "").upper()
                elif hasattr(stmt, 'verb'):
                    verb = str(stmt.verb).upper()
                
                # Only include key operations
                if verb in ["READ", "WRITE", "CALL", "COMPUTE", "EVALUATE", 
                           "PERFORM", "SEARCH", "OPEN", "CLOSE"]:
                    # Extract target/subject for context
                    target = None
                    if isinstance(stmt, dict):
                        target = stmt.get("target") or stmt.get("data", {}).get("subject")
                    elif hasattr(stmt, 'target'):
                        target = stmt.target
                    elif hasattr(stmt, 'data'):
                        target = stmt.data.get("subject")
                    
                    if target:
                        key_ops.append(f"{verb} {target}")
                    else:
                        key_ops.append(verb)
            
            return key_ops
        
        # Build minimal context - only essential information
        paragraphs = []
        for p in ir_data.get("control_flow", {}).get("paragraphs", []):
            ops = extract_key_operations(p)
            if ops:  # Only include paragraphs with key operations
                paragraphs.append({
                    "name": p.get("name"),
                    "ops": ops  # Shortened key name
                })
        
        entities = []
        for r in ir_data.get("data_model", {}).get("records", []):
            if r.get("level") == 1:  # Only top-level records
                # Only include first 3 fields
                fields = [f.get("name") for f in r.get("fields", [])[:3]]
                entities.append({
                    "name": r.get("name"),
                    "fields": fields  # Just field names, not full details
                })
        
        # Minimal context structure
        context = {
            "program": ir_data.get("program_name", "UNKNOWN"),
            "paragraphs": paragraphs,
            "entities": entities,
            "deps": enhanced_deps  # Already concise
        }
        
        return context
    
    def _apply_deterministic_naming(
        self, 
        skeleton: Dict[str, Any], 
        ir_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Apply deterministic naming rules to methods before LLM refinement.
        
        PHASE 1 OPTIMIZATION: Handle 60% of method naming without LLM using
        pattern-based rules.
        
        Naming Rules:
        1. CRUD Operations: read*, save*, update*, delete*
        2. Validation: validate*
        3. Calculation: calculate*
        4. Business Keywords: process*, generate*, check*
        """
        
        # Build paragraph -> statements map for quick lookup
        para_statements = {}
        for para in ir_data.get("control_flow", {}).get("paragraphs", []):
            para_statements[para.get("name")] = para.get("statements", [])
        
        # Apply naming rules to service methods
        for service in skeleton.get("services", []):
            for method in service.get("methods", []):
                para_name = method.get("mapped_from_paragraph")
                if not para_name:
                    continue
                
                statements = para_statements.get(para_name, [])
                
                # Extract verbs from statements
                verbs = []
                targets = []
                for stmt in statements:
                    verb = None
                    target = None
                    
                    if isinstance(stmt, dict):
                        verb = stmt.get("verb", "").upper()
                        target = stmt.get("target") or stmt.get("data", {}).get("subject")
                    elif hasattr(stmt, 'verb'):
                        verb = str(stmt.verb).upper()
                        if hasattr(stmt, 'target'):
                            target = stmt.target
                        elif hasattr(stmt, 'data'):
                            target = stmt.data.get("subject")
                    
                    if verb:
                        verbs.append(verb)
                    if target:
                        targets.append(target)
                
                # Apply naming rules
                new_name = None
                
                # Rule 1: CRUD Operations
                if "READ" in verbs and targets:
                    entity = self._extract_entity_name(targets[0])
                    new_name = f"read{self._to_pascal_case(entity)}"
                elif "WRITE" in verbs and targets:
                    entity = self._extract_entity_name(targets[0])
                    new_name = f"save{self._to_pascal_case(entity)}"
                
                # Rule 2: Validation (CALL to validation program or IF with validation logic)
                elif "CALL" in verbs and any("VALID" in str(t).upper() for t in targets):
                    entity = self._extract_entity_name(para_name)
                    # Avoid duplicate "validate" prefix
                    if "VALIDATE" in para_name.upper():
                        entity = para_name.upper().replace("VALIDATE-", "").replace("VALIDATE", "")
                    new_name = f"validate{self._to_pascal_case(entity)}"
                
                # Rule 3: Calculation (COMPUTE statements)
                elif "COMPUTE" in verbs:
                    # Try to extract what's being calculated
                    entity = self._extract_entity_name(para_name)
                    # Avoid duplicate "calculate" prefix
                    if "CALCULATE" in para_name.upper():
                        entity = para_name.upper().replace("CALCULATE-", "").replace("CALCULATE", "")
                    new_name = f"calculate{self._to_pascal_case(entity)}"
                
                # Rule 4: Business Keywords in paragraph name
                elif any(keyword in para_name.upper() for keyword in ["PROCESS", "GENERATE", "CHECK", "VALIDATE"]):
                    # Keep the business keyword
                    for keyword in ["PROCESS", "GENERATE", "CHECK", "VALIDATE"]:
                        if keyword in para_name.upper():
                            entity = para_name.upper().replace(keyword, "").strip("-_")
                            new_name = f"{keyword.lower()}{self._to_pascal_case(entity)}"
                            break
                
                # Apply new name if determined
                if new_name:
                    method["name"] = new_name
                    method["deterministic_naming"] = True  # Mark as deterministically named
        
        return skeleton
    
    def _extract_entity_name(self, text: str) -> str:
        """Extract entity name from file/record name"""
        if not text:
            return "Entity"
        
        # Remove common suffixes
        text = text.upper()
        for suffix in ["-FILE", "-RECORD", "-REC", "-TBL", "-TABLE"]:
            text = text.replace(suffix, "")
        
        return text.strip("-_")
    
    def _calculate_confidence_score(
        self, 
        skeleton: Dict[str, Any], 
        ir_data: Dict[str, Any]
    ) -> float:
        """
        Calculate confidence score for the skeleton to determine if LLM refinement is needed.
        
        PHASE 1 OPTIMIZATION: Skip LLM refinement for simple cases with high confidence.
        
        Confidence Factors:
        - High: All methods have deterministic names (0.9)
        - High: Simple CRUD operations only (0.8)
        - Medium: Some complex logic (0.5)
        - Low: Complex business logic, EVALUATE statements (0.3)
        
        Returns:
            float: Confidence score 0.0-1.0
        """
        
        score = 1.0  # Start with perfect confidence
        
        # Factor 1: Method naming confidence
        total_methods = 0
        deterministic_methods = 0
        
        for service in skeleton.get("services", []):
            for method in service.get("methods", []):
                total_methods += 1
                if method.get("deterministic_naming"):
                    deterministic_methods += 1
        
        if total_methods > 0:
            naming_confidence = deterministic_methods / total_methods
            score *= naming_confidence
        
        # Factor 2: Complexity of control flow
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        complex_statements = 0
        total_statements = 0
        
        for para in paragraphs:
            statements = para.get("statements", [])
            total_statements += len(statements)
            
            for stmt in statements:
                stype = None
                if isinstance(stmt, dict):
                    stype = stmt.get("stype", "").upper()
                elif hasattr(stmt, 'stype'):
                    stype = str(stmt.stype).upper()
                
                # Complex statements reduce confidence
                if stype in ["EVALUATE", "SEARCH", "PERFORM VARYING"]:
                    complex_statements += 1
        
        if total_statements > 0:
            complexity_factor = 1.0 - (complex_statements / total_statements)
            score *= complexity_factor
        
        # Factor 3: Enhanced dependencies complexity
        enhanced_deps = skeleton.get("enhanced_dependencies", {})
        
        # Many service dependencies reduce confidence (need LLM for proper naming)
        call_freq = enhanced_deps.get("call_frequency", {})
        if len(call_freq) > 5:
            score *= 0.8
        
        # Factor 4: Pattern recognition results
        patterns = skeleton.get("control_flow_patterns", {})
        evaluate_strategies = patterns.get("evaluate_strategies", [])
        
        # EVALUATE strategies need LLM refinement
        if len(evaluate_strategies) > 0:
            score *= 0.7
        
        return max(0.0, min(1.0, score))  # Clamp to [0.0, 1.0]

    def _refine_skeleton_with_llm(
        self, 
        skeleton: Dict[str, Any],
        ir_data: Dict[str, Any], 
        program_summary: Any, 
        dep_graph: Any,
        enhanced_deps: Dict[str, Any],
        conversion_id: str
    ) -> Dict[str, Any]:
        """
        Refine skeleton with LLM using Phase 1 optimizations.
        
        PHASE 1 OPTIMIZATIONS APPLIED:
        1. Apply deterministic naming first (60% of methods)
        2. Calculate confidence score
        3. Skip LLM if confidence > 0.8 (40% of programs)
        4. Use smart context pruning (reduce from 15KB to 3KB)
        """
        
        # PHASE 1 OPTIMIZATION 1: Apply deterministic naming
        skeleton = self._apply_deterministic_naming(skeleton, ir_data)
        
        # PHASE 1 OPTIMIZATION 2: Calculate confidence score
        confidence = self._calculate_confidence_score(skeleton, ir_data)
        
        print(f"[PHASE1] Confidence score: {confidence:.2f}")
        
        # PHASE 1 OPTIMIZATION 3: Skip LLM for high-confidence cases
        if confidence >= 0.8:
            print(f"[PHASE1] High confidence ({confidence:.2f}) - skipping LLM refinement")
            return skeleton
        
        print(f"[PHASE1] Low confidence ({confidence:.2f}) - proceeding with LLM refinement")
        
        # PHASE 1 OPTIMIZATION 4: Use smart context pruning
        smart_context = self._create_smart_context(ir_data, enhanced_deps)
        
        # Calculate context size reduction
        original_size = len(str(ir_data))
        smart_size = len(json.dumps(smart_context))
        reduction = ((original_size - smart_size) / original_size) * 100
        
        print(f"[PHASE1] Context size: {original_size} → {smart_size} bytes ({reduction:.1f}% reduction)")
        
        prompt_id = generate_prompt_id("design_agent", "refine_skeleton")
        model_name = get_model_name(self.llm)
        
        # Updated Prompt with Enhanced Dependencies Context
        system_prompt = """You are a Principal Java Architect. 
        You are refining a deterministic skeleton generated from legacy COBOL with enhanced dependency analysis.
        
        ARCHITECTURAL GOALS:
        1. **Enums:** If the skeleton contains 'enums', ensure the Java names are semantic (e.g., convert 'SW-EOF-Y' to 'STATUS_COMPLETE').
        2. **Reference Data:** If 'config_classes' are present, treat them as Singleton Beans that load data from JSON/CSV, not hardcoded arrays.
        3. **Batch Processing:** If methods are marked 'role: ITEM_PROCESSOR', ensure they accept a single 'Item' object and return a result, adhering to Spring Batch patterns.
        4. **Service Dependencies:** Use call_frequency to determine @Scope (singleton for frequently called, prototype for rare).
        5. **Repository Types:** Use file_access_patterns to generate appropriate repository methods (read-only, write-only, or full CRUD).
        6. **Method Organization:** Use paragraph_dependencies to organize method calls and create proper method hierarchy.
        7. **DTOs:** Generate shared DTOs from copybook_dependencies for data transfer between services.
        
        YOUR TASKS:
        1. Refine method names that are NOT marked with 'deterministic_naming: true' (those are already optimized).
        2. Assign correct data types to method parameters based on data_item_dependencies.
        3. Configure service scopes based on call_frequency (>1 calls = singleton, <=1 = prototype).
        4. Generate repository methods based on file_access_patterns (READ operations = findBy methods, WRITE = save methods).
        5. Organize method calls based on paragraph_dependencies.
        6. **DO NOT** remove the 'mapped_from_paragraph' keys.
        7. **DO NOT** flatten the structure. Keep the Enums, Config Classes, Repositories, and DTOs separate.
        8. **PRESERVE** methods with 'deterministic_naming: true' - their names are already correct.
        
        Return STRICT JSON only.
        """
        
        # Build enhanced dependency context (already concise)
        dep_context = f"""
        
        ENHANCED DEPENDENCIES:
        
        Call Frequency (optimize service scope):
        {json.dumps(enhanced_deps.get('call_frequency', {}), indent=2)}
        
        File Access Patterns (determine repository methods):
        {json.dumps(enhanced_deps.get('file_access_patterns', {}), indent=2)}
        
        Data Item Dependencies (method parameters):
        {json.dumps(enhanced_deps.get('data_item_dependencies', {}), indent=2)}
        
        Paragraph Dependencies (method call hierarchy):
        {json.dumps(enhanced_deps.get('paragraph_dependencies', {}), indent=2)}
        
        Copybook Dependencies (shared DTOs):
        {json.dumps(enhanced_deps.get('copybook_dependencies', []), indent=2)}
        """
        
        # Use smart context instead of full IR
        user_prompt = f"""Refine this Skeleton JSON using the enhanced dependency analysis.
        
        SKELETON:
        {json.dumps(skeleton, indent=2)}
        {dep_context}
        
        SMART CONTEXT (pruned for efficiency):
        {json.dumps(smart_context, indent=2)}
        """

        messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
        
        # Log LLM call
        start_time = time.time()
        
        try:
            log_llm_call(
                prompt_id=prompt_id,
                component="design_agent",
                model_name=model_name,
                prompt_size=len(user_prompt),
                stage="blueprint_refinement",
                conversion_id=conversion_id
            )
            
            response = self.llm.invoke(messages)
            
            elapsed_time = time.time() - start_time
            
            raw = response.content if hasattr(response, 'content') else str(response)
            
            log_llm_response(
                prompt_id=prompt_id,
                component="design_agent",
                model_name=model_name,
                response_size=len(raw),
                processing_time=elapsed_time,
                stage="blueprint_refinement",
                conversion_id=conversion_id
            )
            
            # Parse JSON response
            if "```json" in raw: 
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw: 
                raw = raw.split("```")[1].split("```")[0].strip()
            
            refined = json.loads(raw)
            
            print(f"[PHASE1] LLM refinement completed in {elapsed_time:.2f}s")
            
            return refined
            
        except Exception as e:
            print(f"[PHASE1] Refinement failed: {e}")
            print(f"[PHASE1] Falling back to deterministic skeleton")
            return skeleton

    # [Helper methods _detect_artifact_type, _to_pascal_case, etc. remain the same]
    def _detect_artifact_type(self, ir_data: Dict[str, Any]) -> str:
        """
        Detect artifact type based on I/O patterns and statement analysis.
        
        Improved logic:
        - CLI_APP: Programs with DISPLAY/ACCEPT and no/minimal file I/O
        - SPRING_BATCH_JOB: Programs with INPUT + OUTPUT files and batch processing
        - REST_SERVICE: CICS programs
        """
        io_files = ir_data.get("io", {}).get("files", [])
        source_code = str(ir_data).upper()
        
        # Check for DISPLAY/ACCEPT statements in procedure division
        has_display_or_accept = self._has_display_or_accept_statements(ir_data)
        
        # Check I/O file operations
        has_input = any(f.get("role") == "INPUT" for f in io_files)
        has_output = any(f.get("role") == "OUTPUT" for f in io_files)
        has_file_io = len(io_files) > 0
        
        # NEW LOGIC: If INPUT-OUTPUT SECTION is missing/empty
        # AND PROCEDURE DIVISION contains DISPLAY or ACCEPT
        # THEN classify as CLI_APP (Command Line App) or TASKLET
        if has_display_or_accept and not has_file_io:
            return "CLI_APP"  # Interactive CLI or simple tasklet
        
        # If has DISPLAY/ACCEPT but minimal file I/O (e.g., only 1 file for config/log)
        # Still treat as CLI_APP rather than full batch job
        if has_display_or_accept and len(io_files) <= 1:
            return "CLI_APP"
        
        # Traditional batch: has both input and output files (chunk-based processing)
        if has_input and has_output:
            return "SPRING_BATCH_JOB"
        
        # CICS online programs -> REST services
        if "CICS" in source_code or "DFHCOMMAREA" in source_code:
            return "REST_SERVICE"
        
        # Default: CLI application
        return "CLI_APP"
    
    def _has_display_or_accept_statements(self, ir_data: Dict[str, Any]) -> bool:
        """
        Check if the procedure division contains DISPLAY or ACCEPT statements.
        These indicate interactive/CLI behavior rather than batch processing.
        """
        control_flow = ir_data.get("control_flow", {})
        paragraphs = control_flow.get("paragraphs", [])
        
        for paragraph in paragraphs:
            statements = paragraph.get("statements", [])
            for stmt in statements:
                # Check statement type (handle both dict and object access)
                stmt_type = None
                if isinstance(stmt, dict):
                    stmt_type = stmt.get("stype", "").upper()
                elif hasattr(stmt, 'stype'):
                    stmt_type = str(stmt.stype).upper()
                
                if stmt_type in ["DISPLAY", "ACCEPT"]:
                    return True
        
        return False

    def _to_pascal_case(self, s):
        if not s: return ""
        return "".join(word.capitalize() for word in re.split(r'[-_]', s))

    def _to_camel_case(self, s):
        pascal = self._to_pascal_case(s)
        return pascal[0].lower() + pascal[1:] if pascal else ""
    
    def _generate_package_name(self, program_name: str) -> str:
        package_name = program_name.lower().replace('-', '').replace('_', '')
        base = self.default_package.rsplit('.', 1)[0] if '.' in self.default_package else "com.company"
        return f"{base}.{package_name}"


# =============================================================================
# Backward-Compatible Wrapper Function (for blueprint_service.py)
# =============================================================================

def design_java_blueprint(
    ir_file_path: Path,
    program_summary_file_path: Optional[Path],
    dependency_graph_file_path: Path,
    output_dir: Path,
    project_name: Optional[str] = None,
    conversion_id: Optional[str] = None,
    llm: Optional[Any] = None
) -> Dict[str, Any]:
    """
    Backward-compatible wrapper function for blueprint design.
    
    This function maintains compatibility with existing code that imports
    design_java_blueprint directly (e.g., blueprint_service.py).
    
    Args:
        ir_file_path: Path to IR.json
        program_summary_file_path: Optional path to program_summary.json
        dependency_graph_file_path: Path to dependency_graph.json (or pruned version)
        output_dir: Directory to save blueprint
        conversion_id: Conversion ID for logging
        project_name: Optional project name (for naming conventions)
        llm: Optional LLM client (if None, creates default)
        
    Returns:
        {
            'success': bool,
            'blueprint_path': str,
            'blueprint': dict,
            'error': Optional[str]
        }
    """
    import json
    from llm_config import get_llm
    
    try:
        # Load IR
        with open(ir_file_path, 'r', encoding='utf-8') as f:
            ir_data = json.load(f)
        
        # Load program summary (optional)
        program_summary = None
        if program_summary_file_path and program_summary_file_path.exists():
            with open(program_summary_file_path, 'r', encoding='utf-8') as f:
                program_summary = json.load(f)
        
        # Load dependency graph
        dependency_graph = None
        if dependency_graph_file_path and dependency_graph_file_path.exists():
            with open(dependency_graph_file_path, 'r', encoding='utf-8') as f:
                dependency_graph = json.load(f)
        
        # Get LLM client
        if llm is None:
            llm = get_llm()
        
        # Initialize agent
        agent = JavaDesignAgent(llm=llm)
        
        # Design blueprint
        blueprint = agent.design(
            ir_data=ir_data,
            program_summary=program_summary,
            dep_graph=dependency_graph
        )
        
        # Save blueprint
        output_dir.mkdir(parents=True, exist_ok=True)
        blueprint_path = output_dir / "blueprint.json"
        
        with open(blueprint_path, 'w', encoding='utf-8') as f:
            json.dump(blueprint, f, indent=2)
        
        return {
            'success': True,
            'blueprint_path': str(blueprint_path),
            'blueprint': blueprint
        }
        
    except Exception as e:
        import traceback
        return {
            'success': False,
            'blueprint_path': None,
            'blueprint': None,
            'error': f"{str(e)}\n{traceback.format_exc()}"
        }