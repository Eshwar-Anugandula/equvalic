"""
Java Code Generator
Generates Spring Boot Java source files. 
Refactored for Hybrid Determinism, Scope Injection, Safe Prompting, AND Syntax Validation.
"""

from __future__ import annotations

import json
import time
import re
from typing import Dict, Any, Optional, List
from pathlib import Path
import sys

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.language_models.chat_models import BaseChatModel

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from utils.llm_observability import (
    generate_prompt_id, log_llm_call, log_llm_response, get_model_name
)
from core.java_template_generator import JavaTemplateGenerator
# --- PATCH 1: IMPORT VALIDATOR ---
from core.java_syntax_validator import validate_java_file
# --- TASK 5: IMPORT PARENT FIELD VALIDATOR ---
from core.parent_field_validator import ParentFieldValidator
from core.blueprint_models import normalize_blueprint_entities
from utils.system_logging import SystemLogger 
# --- PRODUCTION-GRADE SANITIZATION: IMPORT GUARDRAILS ---
from core.symbol_registry import SymbolRegistry
from core.semantic_validator import SemanticValidator
from core.confidence_scorer import ConfidenceScorer, ConfidenceScore, AggregatedScore
from core.sanitization_config import get_config

logger = SystemLogger("core.java_code_generator")

class JavaCodeGenerator:
    
    def __init__(self, llm: BaseChatModel):
        self.llm = llm
        # Production-grade sanitization components
        self.symbol_registry = SymbolRegistry()
        self.semantic_validator = None  # Initialized per generation
        self.confidence_scorer = ConfidenceScorer()
        self.aggregated_score = None  # Initialized per generation
        self.config = get_config()
    
    def generate(
        self, 
        ir_program: Dict[str, Any], 
        blueprint: Dict[str, Any], 
        program_summary: Dict[str, Any],
        dependency_graph: Optional[Dict[str, Any]] = None,
        conversion_id: Optional[str] = None
    ) -> Dict[str, str]:
        """
        Generate Java source files using deterministic templates from blueprint.
        NOW WITH PRODUCTION-GRADE SANITIZATION (Guardrails 1 & 2 + Confidence Scoring)
        """
        print("\n" + "="*80)
        print("[PRODUCTION SANITIZATION] Starting code generation with guardrails")
        print("="*80)
        
        # Normalize entity fields/boolean_methods before processing
        normalize_blueprint_entities(blueprint)
        
        # Initialize confidence scoring for this conversion
        self.aggregated_score = self.confidence_scorer.create_aggregated_score(
            conversion_id or "unknown"
        )
        
        # Step 1: Generate deterministic templates
        template_generator = JavaTemplateGenerator(
            blueprint, 
            ir_program,
            program_summary,
            dependency_graph
        )
        templates = template_generator.generate_all_templates()
        
        if not templates:
            return {}
        
        # GUARDRAIL SETUP: Build symbol registry from blueprint and templates
        print("\n[GUARDRAIL SETUP] Building symbol registry...")
        self.symbol_registry.build_from_blueprint(blueprint)
        self.symbol_registry.build_from_templates(templates)
        self.symbol_registry.build_from_architecture(None)  # Could pass architecture if available
        
        stats = self.symbol_registry.get_stats()
        print(f"[GUARDRAIL SETUP] ✅ Symbol registry built:")
        print(f"[GUARDRAIL SETUP]    - Entities: {stats['entities']}")
        print(f"[GUARDRAIL SETUP]    - Classes: {stats['classes']}")
        print(f"[GUARDRAIL SETUP]    - Total symbols: {stats['total_symbols']}")
        
        # Initialize semantic validator with registry
        self.semantic_validator = SemanticValidator(self.symbol_registry)
        
        # Step 1.5: Spring Batch Integration - Generate batch-specific components
        artifact_type = blueprint.get("artifact_type")
        if artifact_type == "SPRING_BATCH_JOB":
            print(f"[INFO] Detected SPRING_BATCH_JOB, generating Spring Batch components...")
            try:
                from core.SpringBatchGenerator import SpringBatchGenerator
                batch_gen = SpringBatchGenerator()
                
                # Generate enhanced batch config (replaces basic template from JavaTemplateGenerator)
                batch_configs = batch_gen.generate_batch_config(blueprint, blueprint.get('base_package', 'com.company.cobol'))
                for class_name, code in batch_configs.items():
                    config_path = self._get_batch_config_path(blueprint, class_name)
                    templates[config_path] = code
                    print(f"[INFO] Generated Spring Batch config: {config_path}")
                
                # Generate ItemProcessor that wraps generated services
                processors = batch_gen.generate_item_processor(blueprint, blueprint.get('base_package', 'com.company.cobol'))
                for class_name, code in processors.items():
                    processor_path = self._get_processor_path(blueprint, class_name)
                    templates[processor_path] = code
                    print(f"[INFO] Generated Spring Batch ItemProcessor: {processor_path}")
                    
            except Exception as e:
                print(f"[WARN] Spring Batch generation failed: {e}. Falling back to standard templates.")
                import traceback
                traceback.print_exc()
        
        # Step 2: Fill method bodies
        filled_files = {}
        for file_path, template_code in templates.items():
            if self._has_methods_to_implement(template_code):
                filled_code = self._fill_method_bodies(
                    template_code, 
                    file_path,
                    ir_program,
                    blueprint,
                    program_summary,
                    conversion_id,
                    templates  # FIX #9: Pass all templates for class registry
                )
                filled_files[file_path] = filled_code
            else:
                filled_files[file_path] = template_code
        
        # --- STEP 3: APPLY ADDITIONAL VALIDATIONS FIRST ---
        print("\n" + "="*80)
        print("[VALIDATION PIPELINE] Applying additional validations")
        print("="*80)
        
        validated_files = self._apply_additional_validations(
            filled_files,
            blueprint,
            ir_program
        )
        
        # --- STEP 4: PRODUCTION-GRADE SANITIZATION LAST (FINAL MUTATION) ---
        print("\n" + "="*80)
        print("[PRODUCTION SANITIZATION] Applying guardrails (FINAL STEP)")
        print("="*80)
        
        validated_files = self._apply_production_sanitization_final(
            validated_files, 
            blueprint, 
            ir_program,
            templates
        )
        
        # --- STEP 5: ATOMIC VERIFICATION BEFORE DISK WRITE ---
        validated_files = self._verify_class_file_name_sync(validated_files)
        
        # Print aggregated confidence score
        self._print_aggregated_score()
        
        print("="*80 + "\n")

        return validated_files

    def _sanitize_generated_code(self, code: str) -> str:
        """
        Sanitize common LLM-generated code issues:
        1. Fix missing 'import' keyword in import statements
        2. Ensure semicolons on import statements
        3. Fix inconsistent class names (e.g., Workingstorage -> WorkingStorage)
        4. Fix malformed class declarations (e.g., "public class Clients.multiplicationserviceclient")
        5. Fix wrong import packages (e.g., utilmodule.domain -> shared.model)
        6. Remove duplicate imports
        """
        lines = code.split('\n')
        sanitized_lines = []
        in_imports_section = False
        past_package = False
        seen_imports = set()  # Track imports to remove duplicates
        
        for i, line in enumerate(lines):
            stripped = line.strip()
            
            # Track if we've passed the package declaration
            if stripped.startswith('package '):
                past_package = True
                sanitized_lines.append(line)
                continue
            
            # FIX: Wrong import packages - fix common LLM mistakes
            if stripped.startswith('import '):
                # Fix wrong package paths for domain classes
                # Pattern: import com.company.cobol.utilmodule.domain.AccountRecord;
                # Should be: import com.company.shared.model.AccountRecord;
                fixed_line = line
                
                # Fix: utilmodule.domain -> shared.model
                if '.utilmodule.domain.' in fixed_line:
                    fixed_line = fixed_line.replace('.utilmodule.domain.', '.shared.model.')
                    print(f"[SANITIZE] Fixed import package: utilmodule.domain -> shared.model")
                
                # Fix: cobol.model -> shared.model
                if '.cobol.model.' in fixed_line:
                    fixed_line = fixed_line.replace('.cobol.model.', '.shared.model.')
                    print(f"[SANITIZE] Fixed import package: cobol.model -> shared.model")
                
                # Fix: sharedmodule.model -> shared.model
                if '.sharedmodule.model.' in fixed_line:
                    fixed_line = fixed_line.replace('.sharedmodule.model.', '.shared.model.')
                    print(f"[SANITIZE] Fixed import package: sharedmodule.model -> shared.model")
                
                # Fix: Wrong class name case in imports (e.g., Accountrecord -> AccountRecord)
                import_match = re.match(r'(import\s+[\w.]+\.)(\w+)\s*;', fixed_line.strip())
                if import_match:
                    package_path = import_match.group(1)
                    class_name = import_match.group(2)
                    
                    # Fix improper PascalCase in import
                    if not self._is_proper_pascal_case(class_name):
                        fixed_class_name = self._fix_pascal_case(class_name)
                        if fixed_class_name != class_name:
                            fixed_line = fixed_line.replace(f'{package_path}{class_name}', f'{package_path}{fixed_class_name}')
                            print(f"[SANITIZE] Fixed import class name: {class_name} -> {fixed_class_name}")
                
                # Remove duplicate imports
                import_statement = fixed_line.strip()
                if import_statement in seen_imports:
                    print(f"[SANITIZE] Removed duplicate import: {import_statement}")
                    continue  # Skip this duplicate import
                seen_imports.add(import_statement)
                
                sanitized_lines.append(fixed_line)
                continue
            
            # FIX: Malformed class declarations with dots in class name
            # Pattern: "public class Clients.multiplicationserviceclient {" -> "public class MultiplicationServiceClient {"
            if stripped.startswith('public class ') or stripped.startswith('class '):
                # Check for dots in class name (invalid Java syntax)
                class_match = re.match(r'(public\s+)?class\s+([\w.]+)\s*(\{|extends|implements)', stripped)
                if class_match:
                    class_name = class_match.group(2)
                    if '.' in class_name:
                        # Malformed class name with dots - fix it
                        # Take the last part after the dot and convert to PascalCase
                        parts = class_name.split('.')
                        fixed_name = ''.join(word.capitalize() for word in parts)
                        fixed_line = line.replace(class_name, fixed_name)
                        print(f"[SANITIZE] Fixed malformed class name: {class_name} -> {fixed_name}")
                        sanitized_lines.append(fixed_line)
                        continue
                    elif class_name.islower() or '_' in class_name:
                        # Class name is all lowercase or has underscores - convert to PascalCase
                        fixed_name = ''.join(word.capitalize() for word in re.split(r'[_\s]+', class_name))
                        fixed_line = line.replace(class_name, fixed_name)
                        print(f"[SANITIZE] Fixed class name case: {class_name} -> {fixed_name}")
                        sanitized_lines.append(fixed_line)
                        continue
                    elif not class_name[0].isupper() or not self._is_proper_pascal_case(class_name):
                        # FIX: Class name has improper casing (e.g., Bankingservice -> BankingService)
                        # Split by capital letters and recombine properly
                        fixed_name = self._fix_pascal_case(class_name)
                        if fixed_name != class_name:
                            fixed_line = line.replace(class_name, fixed_name)
                            print(f"[SANITIZE] Fixed class name PascalCase: {class_name} -> {fixed_name}")
                            sanitized_lines.append(fixed_line)
                            continue
            
            # FIX: Unescaped quotes in string literals (common in enum descriptions)
            # Pattern: "text with "quotes" inside" -> "text with 'quotes' inside"
            if '("' in stripped and '")' in stripped:
                # Simple fix: Replace internal double quotes with single quotes
                # This handles enum constants like: SUCCESS("", "text with "quotes" inside")
                parts = stripped.split('"')
                if len(parts) > 4:  # Has quotes inside string literals
                    # Replace quotes in the middle parts (not the outer quotes)
                    for i in range(2, len(parts) - 1, 2):
                        if parts[i]:  # Non-empty content between quotes
                            parts[i] = parts[i].replace('"', "'")
                    fixed_line = line.replace(stripped, '"'.join(parts))
                    if fixed_line != line:
                        print(f"[SANITIZE] Fixed unescaped quotes in string literal")
                        sanitized_lines.append(fixed_line)
                        continue
            
            # Detect import section (after package, before class/interface/enum)
            if past_package and not stripped.startswith(('@', 'public ', 'class ', 'interface ', 'enum ', '//', '/*', '*')):
                # Check if this looks like a malformed import (package-like name without 'import')
                if stripped and not stripped.startswith('import ') and '.' in stripped and not stripped.endswith(';'):
                    # Likely a malformed import like "java.math.BigDecimal"
                    if re.match(r'^[a-zA-Z][\w.]*[A-Za-z]$', stripped):
                        sanitized_lines.append(f"import {stripped};")
                        continue
                elif stripped and not stripped.startswith('import ') and '.' in stripped and stripped.endswith(';'):
                    # Has semicolon but missing import keyword
                    if re.match(r'^[a-zA-Z][\w.]*[A-Za-z];$', stripped):
                        sanitized_lines.append(f"import {stripped[:-1]};")
                        continue
            
            # Fix class name inconsistencies in variable declarations and method signatures
            # Pattern: common COBOL-derived names that should be PascalCase
            fixed_line = line
            # Fix common naming issues (e.g., Workingstorage -> WorkingStorage)
            fixed_line = re.sub(r'\bWorkingstorage\b', 'WorkingStorage', fixed_line)
            fixed_line = re.sub(r'\bFdsalesInput\b', 'FdSalesInput', fixed_line)
            fixed_line = re.sub(r'\bFdsalesReport\b', 'FdSalesReport', fixed_line)
            fixed_line = re.sub(r'\bFdauditFile\b', 'FdAuditFile', fixed_line)
            
            # Fix 1: DAO Class Name Consistency - ensure DAO class names match file names
            # Pattern: WorkingstorageDao -> WorkingStorageDao, WorkingStorageDataAccessObject -> WorkingStorageDao
            fixed_line = re.sub(r'\b(\w+)DataAccessObject\b', r'\1Dao', fixed_line)
            fixed_line = re.sub(r'\b(\w+storage)Dao\b', lambda m: m.group(1)[0].upper() + m.group(1)[1:].replace('storage', 'Storage') + 'Dao', fixed_line, flags=re.IGNORECASE)
            
            # DAO DOMAIN SEPARATION FIX: Fix forbidden DAO returns
            # Pattern: return this.dataDao; -> return this.dataDao.getContext();
            if 'return' in fixed_line and 'dataDao' in fixed_line and not 'getContext()' in fixed_line:
                # Fix direct DAO returns
                fixed_line = re.sub(r'return\s+(this\.)?dataDao\s*;', r'return \1dataDao.getContext();', fixed_line)
                fixed_line = re.sub(r'return\s+(\w+Dao)\s*;', r'return \1.getContext();', fixed_line)
            
            # Fix method return types: SomeDao -> SomeDomain (remove Dao suffix)
            if 'public' in fixed_line and 'Dao ' in fixed_line and '(' in fixed_line:
                # Pattern: public SomeDao methodName( -> public SomeDomain methodName(
                fixed_line = re.sub(r'public\s+(\w+)Dao\s+(\w+)\s*\(', r'public \1 \2(', fixed_line)
            
            sanitized_lines.append(fixed_line)
        
        return '\n'.join(sanitized_lines)
    
    def _apply_production_sanitization_final(
        self,
        validated_files: Dict[str, str],  # Already validated by other stages
        blueprint: Dict[str, Any],
        ir_program: Dict[str, Any],
        templates: Dict[str, str]
    ) -> Dict[str, str]:
        """
        Apply production-grade sanitization as FINAL MUTATION before disk write.
        
        CRITICAL: This must be the LAST modification to code before files are written.
        No other validation or modification should happen after this point.
        
        PHASE 1: Semantic Validation (Guardrail 1)
        PHASE 2: Syntactic Sanitization (with Guardrail 2)
        PHASE 3: Confidence Scoring
        """
        final_files = {}
        
        for file_path, code in validated_files.items():
            # Create confidence score for this file
            file_score = self.confidence_scorer.create_file_score(file_path)
            
            # ===================================================================
            # PHASE 1: SEMANTIC VALIDATION (Guardrail 1)
            # ===================================================================
            if self.config.get("semantic_validation_enabled", True):
                print(f"\n[PHASE 1: SEMANTIC VALIDATION] {file_path}")
                validation_result = self.semantic_validator.validate_code(code, file_path)
                
                # Log validation results
                if validation_result.is_valid:
                    print(f"[PHASE 1] ✅ Semantic validation passed")
                else:
                    print(f"[PHASE 1] ⚠️  Semantic validation warnings:")
                    for warning in validation_result.warnings:
                        print(f"[PHASE 1]    - {warning}")
                    for error in validation_result.errors:
                        print(f"[PHASE 1]    - ERROR: {error}")
                
                # Record semantic inventions in confidence score
                for symbol in validation_result.invented_symbols:
                    self.confidence_scorer.record_fix(
                        file_score,
                        "semantic_invention",
                        f"Symbol '{symbol}' not in registry but fixable",
                        old_value=symbol,
                        new_value="(to be fixed in Phase 2)"
                    )
                
                # Check if should fail fast
                if self.semantic_validator.should_fail_fast(validation_result):
                    print(f"[PHASE 1] ❌ FAIL FAST: Semantic validation failed")
                    print(f"[PHASE 1] Invented symbols: {validation_result.invented_symbols}")
                    print(f"[PHASE 1] Hallucinated symbols: {validation_result.hallucinated_symbols}")
                    print(f"[PHASE 1] Recommendation: Fix blueprint generation first")
                    # In fail mode, skip this file or raise exception
                    if self.config.get("fail_fast_mode") == "fail":
                        raise ValueError(f"Semantic validation failed for {file_path}")
            
            # ===================================================================
            # PHASE 2: SYNTACTIC SANITIZATION (with Guardrail 2) - FINAL FIXES
            # ===================================================================
            print(f"\n[PHASE 2: SYNTACTIC SANITIZATION] {file_path}")
            sanitized_code = self._sanitize_generated_code_with_guardrails(
                code,
                file_score,
                templates
            )
            
            # Additional validations
            is_valid, errors, warnings = validate_java_file(sanitized_code, file_path)
            
            if not is_valid:
                print(f"[PHASE 2] ⚠️  Syntax errors detected, attempting auto-fix...")
                fixed_code = self._auto_fix_java_code(sanitized_code, errors)
                is_valid_2, errors_2, _ = validate_java_file(fixed_code, file_path)
                if is_valid_2:
                    sanitized_code = fixed_code
                    print(f"[PHASE 2] ✅ Auto-fix succeeded")
                else:
                    print(f"[PHASE 2] ❌ Auto-fix failed: {errors_2}")
            
            # CRITICAL: Apply Phase 0 final sanitization (LAST MUTATION)
            # This includes: package normalization, hallucinated utility removal, class/file sync
            sanitized_code = self._final_sanitize_before_write(sanitized_code, file_path)
            
            final_files[file_path] = sanitized_code
            
            # ===================================================================
            # PHASE 3: CONFIDENCE SCORING
            # ===================================================================
            if self.config.get("confidence_scoring_enabled", True):
                print(f"\n[PHASE 3: CONFIDENCE SCORING] {file_path}")
                print(f"[PHASE 3] Score: {file_score.score} ({file_score.level.value})")
                print(f"[PHASE 3] Fixes applied: {len(file_score.fixes)}")
                if self.config.get("log_all_fixes", False) and file_score.fixes:
                    for fix in file_score.fixes:
                        print(f"[PHASE 3]    - {fix.description} (+{fix.weight})")
                print(f"[PHASE 3] Recommendation: {file_score.recommendation}")
                
                # Add to aggregated score
                self.aggregated_score.add_file_score(file_score)
                
                # Check alert threshold
                alert_threshold = self.config.get("alert_threshold", 15)
                if file_score.score > alert_threshold:
                    print(f"[PHASE 3] 🚨 ALERT: Score {file_score.score} exceeds threshold {alert_threshold}")
                    print(f"[PHASE 3] Action: Review LLM prompts and blueprint quality")
        
        return final_files
    
    def _sanitize_generated_code_with_guardrails(
        self,
        code: str,
        file_score: ConfidenceScore,
        templates: Dict[str, str]
    ) -> str:
        """
        Enhanced sanitization with Guardrail 2 (Symbol Registry Check).
        Only fixes symbols that are NOT in the known registry.
        """
        lines = code.split('\n')
        sanitized_lines = []
        past_package = False
        seen_imports = set()
        
        for i, line in enumerate(lines):
            stripped = line.strip()
            
            # Track if we've passed the package declaration
            if stripped.startswith('package '):
                past_package = True
                sanitized_lines.append(line)
                continue
            
            # FIX: Wrong import packages - fix common LLM mistakes
            if stripped.startswith('import '):
                fixed_line = line
                original_line = line
                
                # Fix: utilmodule.domain -> shared.model
                if '.utilmodule.domain.' in fixed_line:
                    fixed_line = fixed_line.replace('.utilmodule.domain.', '.shared.model.')
                    self.confidence_scorer.record_fix(
                        file_score,
                        "import_package_fix",
                        "Fixed import package: utilmodule.domain → shared.model"
                    )
                
                # Fix: cobol.model -> shared.model
                if '.cobol.model.' in fixed_line:
                    fixed_line = fixed_line.replace('.cobol.model.', '.shared.model.')
                    self.confidence_scorer.record_fix(
                        file_score,
                        "import_package_fix",
                        "Fixed import package: cobol.model → shared.model"
                    )
                
                # Fix: sharedmodule.model -> shared.model
                if '.sharedmodule.model.' in fixed_line:
                    fixed_line = fixed_line.replace('.sharedmodule.model.', '.shared.model.')
                    self.confidence_scorer.record_fix(
                        file_score,
                        "import_package_fix",
                        "Fixed import package: sharedmodule.model → shared.model"
                    )
                
                # GUARDRAIL 2: Fix class name case in imports (with registry check)
                import_match = re.match(r'(import\s+[\w.]+\.)(\w+)\s*;', fixed_line.strip())
                if import_match:
                    package_path = import_match.group(1)
                    class_name = import_match.group(2)
                    
                    # Check if symbol exists in registry
                    if self.symbol_registry.contains_symbol(class_name):
                        # Symbol exists, preserve it
                        print(f"[GUARDRAIL 2] Preserving import class name: {class_name} (found in registry)")
                    elif not self._is_proper_pascal_case(class_name):
                        # Symbol not in registry and improper casing - fix it
                        fixed_class_name = self._fix_pascal_case(class_name)
                        if fixed_class_name != class_name:
                            fixed_line = fixed_line.replace(f'{package_path}{class_name}', f'{package_path}{fixed_class_name}')
                            self.confidence_scorer.record_fix(
                                file_score,
                                "import_class_name_fix",
                                f"Fixed import class name: {class_name} → {fixed_class_name}",
                                old_value=class_name,
                                new_value=fixed_class_name
                            )
                
                # Remove duplicate imports
                import_statement = fixed_line.strip()
                if import_statement in seen_imports:
                    self.confidence_scorer.record_fix(
                        file_score,
                        "duplicate_removal",
                        f"Removed duplicate import"
                    )
                    continue  # Skip this duplicate import
                seen_imports.add(import_statement)
                
                sanitized_lines.append(fixed_line)
                continue
            
            # GUARDRAIL 2: Fix class name PascalCase (with registry check)
            if stripped.startswith('public class ') or stripped.startswith('class '):
                class_match = re.match(r'(public\s+)?class\s+([\w.]+)\s*(\{|extends|implements)', stripped)
                if class_match:
                    class_name = class_match.group(2)
                    
                    # Check if symbol exists in registry
                    if self.symbol_registry.contains_symbol(class_name):
                        # Symbol exists, preserve it
                        print(f"[GUARDRAIL 2] Preserving class name: {class_name} (found in registry)")
                        sanitized_lines.append(line)
                        continue
                    
                    # Symbol not in registry - check if needs fixing
                    if '.' in class_name:
                        # Malformed class name with dots
                        parts = class_name.split('.')
                        fixed_name = ''.join(word.capitalize() for word in parts)
                        fixed_line = line.replace(class_name, fixed_name)
                        self.confidence_scorer.record_fix(
                            file_score,
                            "class_name_fix",
                            f"Fixed malformed class name: {class_name} → {fixed_name}",
                            old_value=class_name,
                            new_value=fixed_name
                        )
                        sanitized_lines.append(fixed_line)
                        continue
                    elif class_name.islower() or '_' in class_name:
                        # All lowercase or has underscores
                        fixed_name = ''.join(word.capitalize() for word in re.split(r'[_\s]+', class_name))
                        fixed_line = line.replace(class_name, fixed_name)
                        self.confidence_scorer.record_fix(
                            file_score,
                            "class_name_fix",
                            f"Fixed class name case: {class_name} → {fixed_name}",
                            old_value=class_name,
                            new_value=fixed_name
                        )
                        sanitized_lines.append(fixed_line)
                        continue
                    elif not self._is_proper_pascal_case(class_name):
                        # Improper PascalCase
                        fixed_name = self._fix_pascal_case(class_name)
                        if fixed_name != class_name:
                            fixed_line = line.replace(class_name, fixed_name)
                            self.confidence_scorer.record_fix(
                                file_score,
                                "class_name_fix",
                                f"Fixed class name PascalCase: {class_name} → {fixed_name}",
                                old_value=class_name,
                                new_value=fixed_name
                            )
                            sanitized_lines.append(fixed_line)
                            continue
            
            # Default: keep line as-is
            sanitized_lines.append(line)
        
        return '\n'.join(sanitized_lines)
    
    def _normalize_package_imports(self, code: str) -> str:
        """
        PHASE 0: Normalize package imports to prevent hybrid paths.
        
        Fixes:
        - com.company.cobol.shared.model → com.company.shared.model
        - com.company.utilmodule.shared.model → com.company.shared.model
        - com.company.cobol.utilmodule.shared.model → com.company.shared.model
        
        Manager's exact regex for maximum compatibility.
        """
        # Fix import statements
        code = re.sub(
            r"com\.company\.(cobol\.)?(utilmodule\.)?shared\.",
            "com.company.shared.",
            code
        )
        
        # Also fix in package declarations
        code = re.sub(
            r"package\s+com\.company\.(cobol\.)?(utilmodule\.)?shared\.",
            "package com.company.shared.",
            code
        )
        
        logger.info("[PHASE 0] Package imports normalized")
        return code
    
    def _remove_hallucinated_utilities(self, code: str) -> str:
        """
        PHASE 0: Remove imports to utilities that don't exist.
        
        Only removes if:
        1. Utility class doesn't exist in project
        2. No IR context was provided (hallucinated)
        """
        # Check for CobolMath import
        if "import com.company.shared.utils.CobolMath" in code:
            # Check if CobolMath exists (look in multiple possible locations)
            possible_paths = [
                Path("backend_engine_cbl_java/shared-module/src/main/java/com/company/shared/utils/CobolMath.java"),
                Path("shared-module/src/main/java/com/company/shared/utils/CobolMath.java"),
                Path("backend_engine_cbl_java/output/shared-module/src/main/java/com/company/shared/utils/CobolMath.java")
            ]
            
            cobol_math_exists = any(p.exists() for p in possible_paths)
            
            if not cobol_math_exists:
                logger.info("[PHASE 0] Removing hallucinated CobolMath utility")
                # Remove import
                code = re.sub(r'import\s+com\.company\.shared\.utils\.CobolMath\s*;\s*\n', '', code)
                # Remove usage (replace with BigDecimal methods)
                code = re.sub(r'CobolMath\.add\(([^,]+),\s*([^)]+)\)', r'\1.add(\2)', code)
                code = re.sub(r'CobolMath\.subtract\(([^,]+),\s*([^)]+)\)', r'\1.subtract(\2)', code)
                code = re.sub(r'CobolMath\.multiply\(([^,]+),\s*([^)]+)\)', r'\1.multiply(\2)', code)
                code = re.sub(r'CobolMath\.divide\(([^,]+),\s*([^)]+)\)', 
                             r'\1.divide(\2, 2, RoundingMode.HALF_UP)', code)
                
                # Ensure RoundingMode import if we added divide
                if 'RoundingMode.HALF_UP' in code and 'import java.math.RoundingMode' not in code:
                    # Add import after BigDecimal import
                    code = re.sub(
                        r'(import java\.math\.BigDecimal;)',
                        r'\1\nimport java.math.RoundingMode;',
                        code
                    )
        
        return code
    
    def _extract_public_class_name(self, code: str) -> Optional[str]:
        """
        PHASE 0: Extract the public class/interface/enum name from code.
        
        Returns:
            Class name or None if not found
        """
        match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
        return match.group(1) if match else None
    
    def _final_sanitize_before_write(self, code: str, file_path: str) -> str:
        """
        PHASE 0: CRITICAL - Final sanitization before disk write.
        This is the LAST mutation before file output.
        
        Enforces:
        1. Package normalization (remove hybrid paths)
        2. Remove hallucinated utilities
        3. Resolve import conflicts (MAVEN FIX)
        4. Class name == file name
        5. Final validation
        
        This method MUST be called immediately before writing any Java file.
        """
        logger.info(f"[PHASE 0] Final sanitization for: {Path(file_path).name}")
        
        # Rule 1: Normalize package imports
        code = self._normalize_package_imports(code)
        
        # Rule 2: Remove hallucinated utilities (if no IR)
        code = self._remove_hallucinated_utilities(code)
        
        # Rule 3: MAVEN FIX - Resolve import conflicts
        code = self._resolve_import_conflicts(code, file_path)
        
        # Rule 4: Enforce class/file name consistency
        code = self._enforce_class_file_name_sync(code, file_path)
        
        # Rule 5: Final validation (logs only, doesn't block)
        self._validate_final_code(code, file_path)
        
        return code
    
    def _validate_final_code(self, code: str, file_path: str):
        """
        PHASE 0: Final validation before write.
        Logs warnings but doesn't block write.
        """
        file_name = Path(file_path).name
        expected_class_name = file_name[:-5] if file_name.endswith('.java') else None
        
        if expected_class_name:
            actual_class_name = self._extract_public_class_name(code)
            if actual_class_name:
                if actual_class_name != expected_class_name:
                    logger.error(f"[PHASE 0 VALIDATION] ❌ Class name mismatch: {actual_class_name} != {expected_class_name}")
                else:
                    logger.info(f"[PHASE 0 VALIDATION] ✅ Class name matches: {actual_class_name}")
    
    def _resolve_import_conflicts(self, code: str, file_path: str) -> str:
        """
        MAVEN FIX: Resolve import conflicts where class imports itself or conflicts with same-named classes.
        This prevents Maven compilation errors from duplicate class definitions.
        """
        lines = code.split('\n')
        resolved_lines = []
        current_package = None
        imports_seen = set()
        
        # Extract class name from file path
        class_name = Path(file_path).stem
        
        for line in lines:
            stripped = line.strip()
            
            # Track current package
            if stripped.startswith('package '):
                current_package = stripped.replace('package ', '').replace(';', '').strip()
                resolved_lines.append(line)
                continue
            
            # Handle import statements
            if stripped.startswith('import '):
                import_class = self._extract_import_class(stripped)
                import_package = self._extract_import_package(stripped)
                
                # Rule 1: Don't import yourself
                if import_class == class_name and import_package == current_package:
                    print(f"[IMPORT FIX] Removing self-import: {stripped}")
                    continue
                
                # Rule 2: Don't import classes with same name from different packages
                if import_class == class_name and import_package != current_package:
                    print(f"[IMPORT FIX] Removing conflicting import: {stripped}")
                    continue
                
                # Rule 3: Remove duplicate imports
                if stripped in imports_seen:
                    print(f"[IMPORT FIX] Removing duplicate import: {stripped}")
                    continue
                
                imports_seen.add(stripped)
            
            resolved_lines.append(line)
        
        return '\n'.join(resolved_lines)
    
    def _extract_import_class(self, import_statement: str) -> str:
        """Extract class name from import statement."""
        # import com.company.shared.model.ErrorType; → ErrorType
        parts = import_statement.replace('import ', '').replace(';', '').strip().split('.')
        return parts[-1] if parts else ''
    
    def _extract_import_package(self, import_statement: str) -> str:
        """Extract package name from import statement."""
        # import com.company.shared.model.ErrorType; → com.company.shared.model
        full_import = import_statement.replace('import ', '').replace(';', '').strip()
        parts = full_import.split('.')
        return '.'.join(parts[:-1]) if len(parts) > 1 else ''
    
    def _enforce_class_file_name_sync(self, code: str, file_path: str) -> str:
        """
        CRITICAL: Enforce that class name matches file name atomically.
        This is the final check before disk write.
        
        PHASE 1 ENHANCEMENT: Also fixes PascalCase issues (e.g., Bankingservice → BankingService)
        """
        # Extract expected class name from file path
        file_name = file_path.split('/')[-1].split('\\')[-1]
        if not file_name.endswith('.java'):
            return code
        
        expected_class_name = file_name[:-5]  # Remove .java
        
        # MAVEN FIX: Ensure expected class name is proper PascalCase
        expected_class_name = self._to_pascal_case(expected_class_name)
        
        # Extract actual class name from code
        class_match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
        if not class_match:
            return code
        
        actual_class_name = class_match.group(1)
        
        # Check for mismatch (case-sensitive)
        if actual_class_name != expected_class_name:
            # Check if it's just a casing issue
            if actual_class_name.lower() == expected_class_name.lower():
                print(f"[ATOMIC SYNC] Fixing class name casing: {actual_class_name} → {expected_class_name}")
            else:
                print(f"[ATOMIC SYNC] Fixing class name: {actual_class_name} → {expected_class_name}")
            
            # Replace class declaration (case-sensitive)
            code = re.sub(
                rf'(public\s+(?:class|interface|enum)\s+){re.escape(actual_class_name)}\b',
                rf'\1{expected_class_name}',
                code
            )
            
            # Also replace constructor names if it's a class
            if 'public class' in code or 'class ' in code:
                # Replace constructor declarations: public Bankingservice( → public BankingService(
                code = re.sub(
                    rf'\bpublic\s+{re.escape(actual_class_name)}\s*\(',
                    f'public {expected_class_name}(',
                    code
                )
                # Replace constructor calls in same file (rare but possible)
                code = re.sub(
                    rf'\bnew\s+{re.escape(actual_class_name)}\s*\(',
                    f'new {expected_class_name}(',
                    code
                )
        
        # Debug log before write
        final_class_match = re.search(r'(public\s+(?:class|interface|enum)\s+\w+)', code)
        if final_class_match:
            print(f"[ATOMIC SYNC] ✅ Verified: {file_path} contains '{final_class_match.group(1)}'")
        
        return code
    
    def _verify_class_file_name_sync(self, validated_files: Dict[str, str]) -> Dict[str, str]:
        """
        Final verification that all class names match file names.
        This runs after all mutations are complete.
        """
        print("\n" + "="*80)
        print("[FINAL VERIFICATION] Checking class/file name synchronization")
        print("="*80)
        
        verified_files = {}
        mismatches = []
        
        for file_path, code in validated_files.items():
            if not file_path.endswith('.java'):
                verified_files[file_path] = code
                continue
            
            # Extract expected class name from file path
            file_name = file_path.split('/')[-1].split('\\')[-1]
            expected_class_name = file_name[:-5]  # Remove .java
            
            # Extract actual class name from code
            class_match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
            if class_match:
                actual_class_name = class_match.group(1)
                
                if actual_class_name != expected_class_name:
                    mismatches.append(f"{file_path}: {actual_class_name} != {expected_class_name}")
                    # Fix it atomically
                    code = re.sub(
                        rf'(public\s+(?:class|interface|enum)\s+){re.escape(actual_class_name)}\b',
                        rf'\1{expected_class_name}',
                        code
                    )
                    print(f"[FINAL VERIFICATION] Fixed: {actual_class_name} → {expected_class_name}")
            
            verified_files[file_path] = code
        
        if mismatches:
            print(f"[FINAL VERIFICATION] ⚠️  Fixed {len(mismatches)} class/file name mismatches")
        else:
            print(f"[FINAL VERIFICATION] ✅ All class names match file names")
        
        print("="*80 + "\n")
        
        return verified_files
    
    def _apply_additional_validations(
        self,
        validated_files: Dict[str, str],
        blueprint: Dict[str, Any],
        ir_program: Dict[str, Any]
    ) -> Dict[str, str]:
        """Apply additional validations (parent fields, field types, etc.)"""
        
        # Parent field validation
        validated_files = self._validate_parent_fields(validated_files, blueprint, ir_program)
        
        # Field type validation
        for file_path, code in validated_files.items():
            if file_path and '/domain/' in file_path.replace('\\', '/'):
                validated_files[file_path] = self._validate_and_fix_field_types(code, blueprint)
        
        # Field discovery
        validated_files = self._ensure_domain_fields_exist(validated_files, ir_program, blueprint)
        
        # Compilation readiness
        validation_issues = self._validate_compilation_readiness(validated_files, blueprint)
        if validation_issues:
            validated_files = self._auto_fix_validation_issues(validated_files, validation_issues, blueprint)
        
        validated_files = self._ensure_compilation_readiness(validated_files, ir_program.get("program_name", "TestProject"))
        
        # Spring annotations
        try:
            from core.spring_annotation_validator import SpringAnnotationValidator
            spring_validator = SpringAnnotationValidator()
            validated_files = spring_validator.validate_and_fix(validated_files)
        except ImportError:
            pass
        
        # Test imports
        try:
            from core.test_import_validator import TestImportValidator
            test_validator = TestImportValidator()
            validated_files = test_validator.validate_and_fix(validated_files)
        except ImportError:
            pass
        
        # 6 validation safeguards
        try:
            from core.validators.project_structure_analyzer import ProjectStructureAnalyzer
            from core.validators import ValidationOrchestrator
            
            analyzer = ProjectStructureAnalyzer()
            for file_path, code in validated_files.items():
                try:
                    package_match = re.search(r'package\s+([\w.]+)\s*;', code)
                    class_match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
                    if package_match and class_match:
                        package_name = package_match.group(1)
                        class_name = class_match.group(1)
                        analyzer.analyze_generated_code(code, package_name, class_name)
                except Exception:
                    pass
            
            orchestrator = ValidationOrchestrator(analyzer=analyzer)
            validated_files, _ = orchestrator.validate_and_fix_all(validated_files, auto_fix=True)
        except ImportError:
            pass
        
        return validated_files
    
    def _print_aggregated_score(self):
        """Print aggregated confidence score report"""
        if not self.aggregated_score:
            return
        
        print("\n" + "="*80)
        print("[CONFIDENCE SCORE REPORT] Aggregated Metrics")
        print("="*80)
        
        score_dict = self.aggregated_score.to_dict()
        
        print(f"Conversion ID: {score_dict['conversion_id']}")
        print(f"Files Processed: {score_dict['files_processed']}")
        print(f"Files Fixed: {score_dict['files_fixed']} ({score_dict['fix_rate']})")
        print(f"Average Score: {score_dict['average_score']} ({score_dict['overall_level']})")
        
        print("\nScore Distribution:")
        for level, count in score_dict['distribution'].items():
            percentage = (count / score_dict['files_processed'] * 100) if score_dict['files_processed'] > 0 else 0
            print(f"  • {level}: {count} files ({percentage:.1f}%)")
        
        # Check if alert threshold exceeded
        alert_threshold = self.config.get("alert_threshold", 15)
        avg_score = float(score_dict['average_score'])
        if avg_score > alert_threshold:
            print(f"\n🚨 ALERT: Average score {avg_score:.1f} exceeds threshold {alert_threshold}")
            print("Action: Review LLM prompts and blueprint quality")
        else:
            print(f"\n✅ Quality Check: Average score {avg_score:.1f} within acceptable range")
        
        print("="*80)
    
    def _is_proper_pascal_case(self, name: str) -> bool:
        """
        Check if a name follows proper PascalCase convention.
        Proper PascalCase: BankingService, AccountRecord, WorkingStorage
        Improper: Bankingservice, accountRecord, workingstorage
        """
        if not name or not name[0].isupper():
            return False
        
        # Check if there are any capital letters after the first one
        # If not, it's likely improper (e.g., "Bankingservice")
        has_internal_caps = any(c.isupper() for c in name[1:])
        
        # If it's a short name (< 8 chars), it might be OK without internal caps
        if len(name) < 8:
            return True
        
        return has_internal_caps
    
    def _fix_pascal_case(self, name: str) -> str:
        """
        Fix improper PascalCase by detecting word boundaries.
        Examples:
        - Bankingservice -> BankingService
        - Accountrecord -> AccountRecord
        - Workingstorage -> WorkingStorage
        """
        # Common patterns to fix
        patterns = {
            'service': 'Service',
            'record': 'Record',
            'storage': 'Storage',
            'repository': 'Repository',
            'controller': 'Controller',
            'request': 'Request',
            'response': 'Response',
            'config': 'Config',
            'util': 'Util',
            'helper': 'Helper',
            'manager': 'Manager',
            'handler': 'Handler',
            'processor': 'Processor',
            'validator': 'Validator',
            'converter': 'Converter',
            'mapper': 'Mapper',
            'factory': 'Factory',
            'builder': 'Builder',
            'provider': 'Provider',
            'adapter': 'Adapter',
            'decorator': 'Decorator',
            'strategy': 'Strategy',
            'template': 'Template',
            'proxy': 'Proxy',
            'facade': 'Facade',
            'bridge': 'Bridge',
            'composite': 'Composite',
            'flyweight': 'Flyweight',
            'observer': 'Observer',
            'mediator': 'Mediator',
            'memento': 'Memento',
            'state': 'State',
            'visitor': 'Visitor',
            'command': 'Command',
            'iterator': 'Iterator',
            'interpreter': 'Interpreter',
            'chain': 'Chain',
        }
        
        # Try to fix by replacing known suffixes
        for lowercase_suffix, proper_suffix in patterns.items():
            if name.lower().endswith(lowercase_suffix):
                # Extract the prefix and fix it
                prefix_len = len(name) - len(lowercase_suffix)
                prefix = name[:prefix_len]
                
                # Capitalize first letter of prefix if needed
                if prefix and not prefix[0].isupper():
                    prefix = prefix[0].upper() + prefix[1:]
                
                return prefix + proper_suffix
        
        # If no pattern matched, try to split by common word boundaries
        # This is a heuristic approach
        return name
    
    def _auto_fix_java_code(self, code: str, errors: List[str]) -> str:
        """
        Attempt to automatically fix common Java syntax errors.
        """
        fixed_code = code
        
        for error in errors:
            error_lower = error.lower()
            
            # Fix missing semicolons
            if 'expected' in error_lower and ';' in error:
                # Try adding semicolons after common patterns
                fixed_code = re.sub(r'(\w+)\s*\n\s*(public|private|protected|@)', r'\1;\n\2', fixed_code)
            
            # Fix unclosed strings
            if 'unclosed string' in error_lower:
                # Try to close unclosed strings at end of line
                lines = fixed_code.split('\n')
                for i, line in enumerate(lines):
                    quote_count = line.count('"') - line.count('\\"')
                    if quote_count % 2 != 0:  # Odd number of quotes
                        lines[i] = line + '"'
                fixed_code = '\n'.join(lines)
            
            # Fix missing braces
            if 'expected' in error_lower and '{' in error:
                # Add opening brace after method signatures without one
                fixed_code = re.sub(
                    r'(public|private|protected)\s+\w+\s+\w+\s*\([^)]*\)\s*\n',
                    r'\1 \2 \3(\4) {\n',
                    fixed_code
                )
        
        return fixed_code

    def _validate_and_fix_field_types(
        self, 
        domain_code: str, 
        blueprint: Dict[str, Any]
    ) -> str:
        """
        FIX 1.1: Validate that COBOL flags are String, not boolean.
        Fix any boolean declarations to String (GENERIC for all programs).
        """
        entities = blueprint.get("entities", [])
        
        for entity in entities:
            for field in entity.get("fields", []):
                if not isinstance(field, dict):
                    continue
                # Check if this is a COBOL flag
                field_name = field.get("name", "")
                is_cobol_flag = (
                    field.get("cobol_flag") or
                    field.get("never_boolean") or
                    "FLAG" in field_name.upper() or
                    "EOF" in field_name.upper() or
                    "ERROR" in field_name.upper()
                )
                
                if is_cobol_flag:
                    # Convert field name to camelCase for Java
                    camel_name = self._to_camel_case(field_name)
                    pascal_name = camel_name[0].upper() + camel_name[1:] if camel_name else ""
                    
                    # Fix field declaration: boolean -> String
                    domain_code = re.sub(
                        rf'private\s+boolean\s+{re.escape(camel_name)}\s*;',
                        f'private String {camel_name};',
                        domain_code
                    )
                    
                    # Fix getter: boolean isXxx() -> String getXxx()
                    # More comprehensive regex to handle all variations
                    domain_code = re.sub(
                        rf'public\s+boolean\s+is{re.escape(pascal_name)}\s*\([^)]*\)\s*{{[^}}]*}}',
                        f'public String get{pascal_name}() {{ return {camel_name}; }}',
                        domain_code,
                        flags=re.MULTILINE | re.DOTALL
                    )
                    # Also handle single-line version
                    domain_code = re.sub(
                        rf'public\s+boolean\s+is{re.escape(pascal_name)}\s*\([^)]*\)',
                        f'public String get{pascal_name}()',
                        domain_code
                    )
                    
                    # Fix setter parameter: (boolean x) -> (String x)
                    domain_code = re.sub(
                        rf'public\s+void\s+set{re.escape(pascal_name)}\s*\(\s*boolean\s+{re.escape(camel_name)}\s*\)',
                        f'public void set{pascal_name}(String {camel_name})',
                        domain_code
                    )
                    # Also fix setter body if needed
                    domain_code = re.sub(
                        rf'public\s+void\s+set{re.escape(pascal_name)}\s*\(\s*String\s+{re.escape(camel_name)}\s*\)\s*{{\s*this\.{re.escape(camel_name)}\s*=\s*{re.escape(camel_name)};\s*}}',
                        f'public void set{pascal_name}(String {camel_name}) {{ this.{camel_name} = {camel_name}; }}',
                        domain_code,
                        flags=re.MULTILINE | re.DOTALL
                    )
        
        return domain_code
    
    def _validate_parent_fields(
        self, 
        validated_files: Dict[str, str], 
        blueprint: Dict[str, Any], 
        ir_program: Dict[str, Any]
    ) -> Dict[str, str]:
        """
        TASK 5: Validate parent fields for 88-level conditions.
        
        Ensures:
        1. Parent fields remain String type (never boolean) - Requirements 1.3, 3.4
        2. Parent fields exist in the domain class - Requirements 3.4, 4.4
        3. Missing parent fields are handled appropriately - Requirements 4.4
        
        Args:
            validated_files: Dictionary of file paths to Java code
            blueprint: Blueprint containing entity definitions
            ir_program: IR program data for additional context
            
        Returns:
            Updated validated_files with parent field validation applied
        """
        validator = ParentFieldValidator()
        
        # First, validate and fix parent field types in the blueprint
        entities = blueprint.get("entities", [])
        validation_results = {}
        
        for entity in entities:
            entity_name = entity.get("name", "unknown")
            
            # Validate parent fields for this entity
            validation_result = validator.validate_entity_parent_fields(entity, ir_program)
            validation_results[entity_name] = validation_result
            
            if not validation_result.is_valid:
                print(f"[WARN] Parent field validation failed for entity '{entity_name}':")
                for error in validation_result.errors:
                    print(f"  - {error}")
                
                # Try to fix missing parent fields
                if validation_result.missing_parent_fields:
                    print(f"[INFO] Attempting to add missing parent fields for entity '{entity_name}': {validation_result.missing_parent_fields}")
                    validator.add_missing_parent_fields(entity, ir_program)
                    
                    # Re-validate after adding missing fields
                    revalidation_result = validator.validate_entity_parent_fields(entity, ir_program)
                    if revalidation_result.is_valid:
                        print(f"[INFO] Successfully fixed parent field issues for entity '{entity_name}'")
                    else:
                        print(f"[WARN] Some parent field issues remain for entity '{entity_name}': {revalidation_result.errors}")
            
            # Always fix parent field types (ensure String, never boolean)
            validator.fix_parent_field_types(entity)
            
            if validation_result.warnings:
                for warning in validation_result.warnings:
                    print(f"[WARN] {warning}")
        
        # Update the Java code to reflect any blueprint changes
        # This is handled by the template generator, so we don't need to modify the code directly
        # The blueprint changes will be reflected when the templates are regenerated
        
        return validated_files
    
    def _to_camel_case(self, name: str) -> str:
        """Convert COBOL name to camelCase"""
        # Remove hyphens and underscores, capitalize next letter
        parts = re.split(r'[-_]', name)
        if not parts:
            return name
        # First part lowercase, rest capitalized
        return parts[0].lower() + ''.join(word.capitalize() for word in parts[1:])

    def _ensure_domain_fields_exist(
        self, 
        validated_files: Dict[str, str], 
        ir_program: Dict[str, Any],
        blueprint: Dict[str, Any]
    ) -> Dict[str, str]:
        """
        FIX 2: Field Discovery & Auto-Addition (GENERIC for all programs)
        
        Scans all service method bodies to find referenced fields (getXxx/setXxx),
        then ensures the domain class has those fields. Auto-adds missing fields.
        
        FIXES APPLIED:
        1. Deduplicate Fields: Use Set to prevent duplicate field addition
        2. Verify Types: Ensure field types match COBOL DATA DIVISION
        4. Strict Strictness: Only add fields that exist in COBOL IR
        """
        # Find service files and domain files
        service_files = {k: v for k, v in validated_files.items() if '/service/' in k and k.endswith('.java')}
        domain_files = {k: v for k, v in validated_files.items() if '/domain/' in k and k.endswith('.java')}
        
        if not service_files or not domain_files:
            return validated_files
        
        # Extract all field references from service methods
        referenced_fields = set()  # FIX 1: Use Set for deduplication
        for service_code in service_files.values():
            # Find all context.getXxx() and context.setXxx() calls
            getter_pattern = r'context\.get([A-Z]\w+)\(\)'
            setter_pattern = r'context\.set([A-Z]\w+)\([^)]+\)'
            
            for match in re.finditer(getter_pattern, service_code):
                field_name = self._camel_to_field_name(match.group(1))
                referenced_fields.add(field_name)
            
            for match in re.finditer(setter_pattern, service_code):
                field_name = self._camel_to_field_name(match.group(1))
                referenced_fields.add(field_name)
        
        if not referenced_fields:
            return validated_files
        
        # FIX 4: Strict Strictness - Only allow fields that exist in COBOL DATA DIVISION
        cobol_fields = self._extract_cobol_fields_from_ir(ir_program)
        # Filter referenced fields to only include those found in COBOL
        valid_referenced_fields = {field for field in referenced_fields if field in cobol_fields}
        
        if not valid_referenced_fields:
            return validated_files
        
        # Find the context POJO (usually WorkingStorage or similar)
        context_pojo_name = self._find_context_pojo_name(blueprint)
        if not context_pojo_name:
            return validated_files
        
        # Find the domain file for the context POJO
        domain_file_path = None
        domain_code = None
        for file_path, code in domain_files.items():
            if context_pojo_name in code and f"class {context_pojo_name}" in code:
                domain_file_path = file_path
                domain_code = code
                break
        
        if not domain_file_path or not domain_code:
            return validated_files
        
        # Extract existing fields from domain class (FIX 1: Use Set for deduplication)
        existing_fields = self._extract_existing_fields(domain_code)
        
        # Find missing fields
        missing_fields = valid_referenced_fields - existing_fields
        
        if not missing_fields:
            return validated_files
        
        # FIX 2: Infer types from COBOL IR instead of just service usage
        field_types = self._infer_field_types_from_cobol_ir(ir_program, missing_fields, service_files)
        
        # Add missing fields to domain class
        updated_domain_code = self._add_fields_to_domain_class(
            domain_code, 
            missing_fields, 
            field_types
        )
        
        validated_files[domain_file_path] = updated_domain_code
        print(f"[INFO] Auto-added {len(missing_fields)} missing field(s) to {context_pojo_name}: {missing_fields}")
        
        return validated_files
    
    def _extract_cobol_fields_from_ir(self, ir_program: Dict[str, Any]) -> set:
        """
        FIX 4: Extract all field names from COBOL DATA DIVISION in IR.
        Only fields that exist in COBOL should be allowed in Java.
        """
        cobol_fields = set()
        
        records = ir_program.get("data_model", {}).get("records", [])
        for record in records:
            # Process all fields recursively
            def extract_fields_recursive(fields):
                for field in fields:
                    field_name = field.get("name")
                    if field_name:
                        # Convert to camelCase for comparison with Java field names
                        camel_name = self._to_camel_case(field_name)
                        cobol_fields.add(camel_name)
                    
                    # Process nested fields
                    if field.get("fields"):
                        extract_fields_recursive(field.get("fields", []))
            
            extract_fields_recursive(record.get("fields", []))
        
        return cobol_fields
    
    def _infer_field_types_from_cobol_ir(
        self, 
        ir_program: Dict[str, Any],
        missing_fields: set,
        service_files: Dict[str, str]
    ) -> Dict[str, str]:
        """
        FIX 2: Enhanced type inference that prioritizes COBOL IR over service usage.
        """
        field_types = {}
        
        # Build mapping from camelCase field names to COBOL field definitions
        cobol_field_map = {}
        records = ir_program.get("data_model", {}).get("records", [])
        
        def map_fields_recursive(fields):
            for field in fields:
                field_name = field.get("name")
                if field_name:
                    camel_name = self._to_camel_case(field_name)
                    cobol_field_map[camel_name] = field
                
                if field.get("fields"):
                    map_fields_recursive(field.get("fields", []))
        
        for record in records:
            map_fields_recursive(record.get("fields", []))
        
        # Infer types for missing fields
        for field_name in missing_fields:
            inferred_type = "String"  # Default
            
            # Priority 1: Use COBOL IR field definition
            if field_name in cobol_field_map:
                cobol_field = cobol_field_map[field_name]
                inferred_type = self._map_cobol_type_to_java(cobol_field)
                
                # Check for COBOL flags (88-level conditions)
                field_name_upper = field_name.upper()
                is_cobol_flag = (
                    "FLAG" in field_name_upper or
                    "EOF" in field_name_upper or
                    "ERROR" in field_name_upper or
                    "VALID" in field_name_upper or
                    "STATUS" in field_name_upper
                )
                
                if is_cobol_flag:
                    inferred_type = "String"  # Force String for COBOL flags
            else:
                # Priority 2: Fallback to service usage analysis
                inferred_type = self._infer_field_types(service_files, {field_name}).get(field_name, "String")
            
            field_types[field_name] = inferred_type
        
        return field_types
    
    def _map_cobol_type_to_java(self, field: Dict[str, Any]) -> str:
        """Map COBOL PIC clause to appropriate Java type"""
        pic = (field.get("pic") or "").upper()
        usage = (field.get("usage") or "").upper()
        
        if "COMP-3" in usage or "PACKED-DECIMAL" in usage:
            return "BigDecimal"
            
        if "V" in pic:  # Implies decimal (e.g., 9(5)V99)
            return "BigDecimal"
            
        if "9" in pic:  # Numeric
            # Check length to decide int vs Long vs BigDecimal
            length = sum(int(c) for c in re.findall(r'9\((\d+)\)', pic)) + pic.count('9')
            if length > 18: return "BigDecimal"
            if length > 9: return "Long"
            return "Integer"  # Default to wrapper Integer for nullability
            
        return "String"  # Default
    
    def _camel_to_field_name(self, camel_case: str) -> str:
        """Convert getXxx/setXxx to field name (e.g., 'WsTotalSales' -> 'wsTotalSales')"""
        if not camel_case:
            return ""
        return camel_case[0].lower() + camel_case[1:] if len(camel_case) > 1 else camel_case.lower()
    
    def _find_context_pojo_name(self, blueprint: Dict[str, Any]) -> Optional[str]:
        """Find the context POJO name from blueprint entities"""
        entities = blueprint.get("entities", [])
        for entity in entities:
            name = entity.get("name", "")
            if "STORAGE" in name.upper() or "RECORD" in name.upper() or "CONTEXT" in name.upper():
                return name
        return entities[0].get("name") if entities else None
    
    def _extract_existing_fields(self, domain_code: str) -> set:
        """Extract existing field names from domain class"""
        fields = set()
        # Pattern: private Type fieldName;
        pattern = r'private\s+\w+(?:<[^>]+>)?\s+(\w+);'
        for match in re.finditer(pattern, domain_code):
            fields.add(match.group(1))
        return fields
    
    def _infer_field_types(
        self, 
        service_files: Dict[str, str], 
        missing_fields: set
    ) -> Dict[str, str]:
        """
        FIX 2.1: Enhanced type inference from service code usage.
        Handles BigDecimal, List, String flags, etc.
        """
        field_types = {}
        
        for field_name in missing_fields:
            pascal_name = field_name[0].upper() + field_name[1:] if field_name else ""
            inferred_type = "String"  # Default
            
            # Check service code for type hints
            for service_code in service_files.values():
                getter_call = f"get{pascal_name}()"
                
                # Priority 1: CobolMath usage (indicates BigDecimal)
                if f"CobolMath" in service_code and getter_call in service_code:
                    # Find lines with CobolMath operations
                    for line in service_code.split('\n'):
                        if getter_call in line and any(op in line for op in ['multiply', 'divide', 'add', 'subtract', 'round']):
                            inferred_type = "BigDecimal"
                            break
                
                # Priority 2: Collection usage (.size(), .get(), for loop)
                if f"{getter_call}.size()" in service_code or \
                   f"{getter_call}.get(" in service_code or \
                   f"for (int i = 0; i < context.{getter_call}.size()" in service_code:
                    # Try to infer generic type from usage
                    # Pattern: for (...lineItem : context.getLineItems())
                    list_pattern = rf'for\s*\(\s*\w+\s+(\w+)\s*:\s*context\.{getter_call}\s*\)'
                    match = re.search(list_pattern, service_code)
                    if match:
                        item_var = match.group(1)
                        # Look for type declaration of this variable
                        type_pattern = rf'var\s+{item_var}\s*=|(\w+)\s+{item_var}\s*='
                        type_match = re.search(type_pattern, service_code)
                        if type_match and type_match.group(1):
                            inferred_type = f"List<{type_match.group(1)}>"
                        else:
                            inferred_type = "List<Object>"
                    else:
                        inferred_type = "List<Object>"
                
                # Priority 3: String comparison (COBOL flags)
                if f'"Y".equals(context.{getter_call})' in service_code or \
                   f'"N".equals(context.{getter_call})' in service_code or \
                   f'"Y".equals({getter_call})' in service_code:
                    inferred_type = "String"
                
                # Priority 4: BigDecimal keyword in same context
                if f"BigDecimal" in service_code and getter_call in service_code:
                    # Look for BigDecimal variable assignment
                    pattern = rf'BigDecimal\s+\w+\s*=\s*context\.{getter_call}'
                    if re.search(pattern, service_code):
                        inferred_type = "BigDecimal"
                
                # Priority 5: Integer patterns
                if re.search(rf'int\s+\w+\s*=\s*context\.{getter_call}', service_code):
                    inferred_type = "Integer"
                
                # Override: Check field name patterns
                field_upper = field_name.upper()
                if any(keyword in field_upper for keyword in ['FLAG', 'EOF', 'ERROR', 'VALID', 'STATUS']):
                    inferred_type = "String"
                elif any(keyword in field_upper for keyword in ['TOTAL', 'AMOUNT', 'PRICE', 'RATE', 'TAX', 'DISCOUNT']):
                    inferred_type = "BigDecimal"
                elif any(keyword in field_upper for keyword in ['COUNT', 'INDEX', 'MAX', 'MIN']):
                    inferred_type = "Integer"
                elif 'ITEMS' in field_upper or 'LIST' in field_upper or 'ARRAY' in field_upper:
                    inferred_type = "List<Object>"
                
                if inferred_type != "String":  # Found specific type
                    break
            
            field_types[field_name] = inferred_type
        
        return field_types
    
    def _add_fields_to_domain_class(
        self, 
        domain_code: str, 
        missing_fields: set, 
        field_types: Dict[str, str]
    ) -> str:
        """
        Add missing fields and their getters/setters to domain class.
        FIX 1: Ensures no duplicate fields are added.
        """
        lines = domain_code.split('\n')
        new_lines = []
        in_class = False
        fields_added = False
        
        # FIX 1: Track existing fields to prevent duplicates
        existing_field_names = set()
        for line in lines:
            field_match = re.match(r'\s*private\s+\w+(?:<[^>]+>)?\s+(\w+);', line)
            if field_match:
                existing_field_names.add(field_match.group(1))
        
        for i, line in enumerate(lines):
            new_lines.append(line)
            
            # Find the class declaration
            if 'public class' in line and not in_class:
                in_class = True
                continue
            
            # Find where fields end (before first method or before closing brace)
            if in_class and not fields_added:
                # Look for first method or closing brace
                if (line.strip().startswith('public ') and '(' in line) or \
                   (line.strip() == '}' and i > 10):
                    # Insert fields before this line
                    for field_name in sorted(missing_fields):
                        # FIX 1: Skip if field already exists
                        if field_name in existing_field_names:
                            continue
                            
                        field_type = field_types.get(field_name, "String")
                        camel_name = field_name
                        pascal_name = field_name[0].upper() + field_name[1:] if field_name else ""
                        
                        # Add field
                        new_lines.append(f"    private {field_type} {camel_name};")
                        existing_field_names.add(camel_name)  # Track added field
                        
                        # Add getter/setter (FIX 1: Never use boolean for COBOL flags)
                        if field_type == "boolean":
                            new_lines.append(f"    public {field_type} is{pascal_name}() {{ return {camel_name}; }}")
                        else:
                            new_lines.append(f"    public {field_type} get{pascal_name}() {{ return {camel_name}; }}")
                        new_lines.append(f"    public void set{pascal_name}({field_type} {camel_name}) {{ this.{camel_name} = {camel_name}; }}")
                        new_lines.append("")
                    
                    fields_added = True
        
        return '\n'.join(new_lines)

    def _validate_compilation_readiness(
        self, 
        generated_files: Dict[str, str],
        blueprint: Dict[str, Any]
    ) -> Dict[str, List[str]]:
        """
        FIX 5: Pre-validate generated code for common compilation issues.
        Returns dict of file -> list of issues (GENERIC for all programs).
        
        FIXES APPLIED:
        1. Deduplicate Fields: Check for duplicate field declarations
        2. Verify Types: Ensure class names match file names exactly
        3. Link 88-Levels: Validate boolean methods exist for 88-level conditions
        """
        issues = {}
        
        # Find all context.getXxx() calls in service files
        service_field_refs = set()
        for file_path, code in generated_files.items():
            if '/service/' in file_path.replace('\\', '/'):
                # Extract all getter calls
                getter_pattern = r'context\.get([A-Z]\w+)\(\)'
                for match in re.finditer(getter_pattern, code):
                    service_field_refs.add(match.group(1))
        
        for file_path, code in generated_files.items():
            file_issues = []
            
            # FIX 1: Check for duplicate field declarations
            field_names = re.findall(r'private\s+\w+(?:<[^>]+>)?\s+(\w+);', code)
            duplicate_fields = [name for name in set(field_names) if field_names.count(name) > 1]
            if duplicate_fields:
                file_issues.append(f"Duplicate field declarations: {', '.join(duplicate_fields)}")
            
            # Check 1: Boolean flags should be String (domain classes)
            if '/domain/' in file_path.replace('\\', '/'):
                boolean_flags = re.findall(
                    r'private\s+boolean\s+(\w*(?:Flag|EOF|Eof|Error|Valid|Status)[A-Za-z0-9]*)\s*;',
                    code
                )
                if boolean_flags:
                    file_issues.append(
                        f"COBOL flags should be String, not boolean: {', '.join(boolean_flags)}"
                    )
                
                # FIX 3: Check for missing 88-level boolean methods
                # Look for fields that should have boolean methods but don't
                string_flag_fields = re.findall(
                    r'private\s+String\s+(\w*(?:Flag|Mode|Status|Type)[A-Za-z0-9]*)\s*;',
                    code
                )
                for flag_field in string_flag_fields:
                    # Check if corresponding boolean method exists
                    pascal_name = flag_field[0].upper() + flag_field[1:] if flag_field else ""
                    boolean_method_pattern = rf'public\s+boolean\s+is\w*{re.escape(pascal_name[:-4] if pascal_name.endswith("Flag") else pascal_name)}\w*\(\)'
                    if not re.search(boolean_method_pattern, code, re.IGNORECASE):
                        file_issues.append(f"Missing 88-level boolean method for field: {flag_field}")
            
            # Check 2: Missing imports
            if 'BigDecimal' in code and 'import java.math.BigDecimal' not in code:
                file_issues.append("Missing import: java.math.BigDecimal")
            
            if 'List<' in code and 'import java.util.List' not in code:
                file_issues.append("Missing import: java.util.List")
            
            if 'ArrayList<' in code and 'import java.util.ArrayList' not in code:
                file_issues.append("Missing import: java.util.ArrayList")
            
            # FIX 2: Check 3: Class name matches file name exactly
            class_match = re.search(r'public\s+class\s+(\w+)', code)
            if class_match:
                class_name = class_match.group(1)
                expected_file_name = f"{class_name}.java"
                actual_file_name = file_path.split('/')[-1].split('\\')[-1]
                if actual_file_name != expected_file_name:
                    file_issues.append(
                        f"File name '{actual_file_name}' doesn't match class name '{class_name}' "
                        f"(expected: {expected_file_name})"
                    )
                
                # Check for duplicate class name patterns (e.g., ApplicationApplication)
                if self._has_duplicate_words(class_name):
                    file_issues.append(f"Class name has duplicate words: {class_name}")
            
            # DAO DOMAIN SEPARATION VALIDATION: Check architectural violations
            if '/service/' in file_path.replace('\\', '/'):
                # Check for forbidden DAO returns in service methods
                dao_return_pattern = r'return\s+.*Dao\s*;'
                if re.search(dao_return_pattern, code):
                    file_issues.append("Service method returns DAO object - must return Domain object via dao.getContext()")
                
                # Check for DAO return types in method signatures
                dao_method_pattern = r'public\s+\w*Dao\s+\w+\s*\('
                if re.search(dao_method_pattern, code):
                    file_issues.append("Service method has DAO return type - must return Domain type")
            
            elif '/dao/' in file_path.replace('\\', '/'):
                # Check DAO classes have required pattern
                if 'private final' not in code or 'context =' not in code:
                    file_issues.append("DAO class missing required 'private final Domain context' field")
                
                if 'getContext()' not in code:
                    file_issues.append("DAO class missing required 'getContext()' method")
                
                # Check DAO has exactly one context field (not multiple)
                context_fields = re.findall(r'private\s+final\s+\w+\s+context\d*\s*=', code)
                if len(context_fields) > 1:
                    file_issues.append("DAO class has multiple context fields - must have exactly ONE context field")
                
                # Check DAO doesn't have direct field getters (should use context)
                if re.search(r'public\s+\w+\s+get\w+\(\)\s*{\s*return\s+\w+\s*;\s*}', code):
                    # Only flag if it's not the getContext method
                    if not re.search(r'public\s+\w+\s+getContext\(\)', code):
                        file_issues.append("DAO class has direct field getters - should only have getContext() method")
            
            if file_issues:
                issues[file_path] = file_issues
        
        return issues
    
    def _has_duplicate_words(self, class_name: str) -> bool:
        """Check if class name has duplicate consecutive words (e.g., ApplicationApplication)"""
        # Split camelCase into words
        words = re.findall(r'[A-Z][a-z]*', class_name)
        for i in range(len(words) - 1):
            if words[i] == words[i + 1]:
                return True
        return False
    
    def _ensure_compilation_readiness(self, validated_files: Dict[str, str], project_name: str) -> Dict[str, str]:
        """
        COMPREHENSIVE COMPILATION VALIDATION
        
        Ensures all generated Java code is actually compilable by running comprehensive
        validation including syntax, dependencies, method signatures, and actual compilation.
        """
        try:
            from .java_compilation_validator import validate_project_compilation
            
            print(f"[INFO] Running comprehensive compilation validation for {len(validated_files)} files...")
            
            # Run comprehensive compilation validation
            is_compilable, errors, warnings = validate_project_compilation(validated_files, project_name)
            
            # Log warnings
            if warnings:
                print(f"[WARN] Compilation validation warnings:")
                for warning in warnings:
                    print(f"  - {warning}")
            
            # Handle errors
            if not is_compilable:
                print(f"[ERROR] Compilation validation failed with {len(errors)} errors:")
                for error in errors:
                    print(f"  - {error}")
                
                # Attempt to auto-fix compilation errors
                print("[INFO] Attempting to auto-fix compilation errors...")
                validated_files = self._auto_fix_compilation_errors(validated_files, errors)
                
                # Re-validate after fixes
                print("[INFO] Re-validating after auto-fixes...")
                is_compilable_2, errors_2, warnings_2 = validate_project_compilation(validated_files, project_name)
                
                if is_compilable_2:
                    print("✅ Auto-fix successful - code is now compilable!")
                else:
                    print(f"⚠️ Auto-fix partially successful - {len(errors_2)} errors remain:")
                    for error in errors_2[:5]:  # Show first 5 errors
                        print(f"  - {error}")
                    if len(errors_2) > 5:
                        print(f"  ... and {len(errors_2) - 5} more errors")
            else:
                print("✅ Comprehensive compilation validation passed!")
            
            return validated_files
            
        except ImportError:
            print("[WARN] Compilation validator not available - skipping comprehensive validation")
            return validated_files
        except Exception as e:
            print(f"[WARN] Compilation validation failed: {e}")
            return validated_files
    
    def _auto_fix_compilation_errors(self, validated_files: Dict[str, str], errors: List[str]) -> Dict[str, str]:
        """
        Auto-fix common compilation errors in generated Java code.
        """
        fixed_files = dict(validated_files)
        
        for error in errors:
            error_lower = error.lower()
            
            # Extract file path from error message
            file_path = None
            if ':' in error:
                potential_path = error.split(':')[0]
                if potential_path in fixed_files:
                    file_path = potential_path
            
            if not file_path:
                continue
            
            code = fixed_files[file_path]
            
            # Fix 1: Missing imports
            if 'references undefined class' in error_lower:
                class_name = self._extract_class_name_from_error(error)
                if class_name:
                    # Extract base package from code
                    base_package = self._extract_base_package_from_code(code)
                    import_statement = self._get_import_for_class(class_name, base_package)
                    if import_statement:
                        code = self._add_import_to_code(code, import_statement)
            
            # Fix 2: Class name mismatch
            elif "class name" in error_lower and "doesn't match file name" in error_lower:
                # Extract expected class name from file path
                expected_class = Path(file_path).stem
                # Replace class declaration
                code = re.sub(
                    r'public\s+(?:class|interface|enum)\s+\w+',
                    f'public class {expected_class}',
                    code
                )
            
            # Fix 3: Method signature issues
            elif 'method' in error_lower and 'not found' in error_lower:
                # Try to add missing method stub
                method_name = self._extract_method_name_from_error(error)
                if method_name:
                    method_stub = f"""
    /**
     * Auto-generated method stub
     */
    public void {method_name}() {{
        // TODO: Implement method
        throw new UnsupportedOperationException("Method not implemented");
    }}"""
                    # Insert before last closing brace
                    last_brace = code.rfind('}')
                    if last_brace > 0:
                        code = code[:last_brace] + method_stub + '\n' + code[last_brace:]
            
            # Fix 4: Missing semicolons
            elif 'expected' in error_lower and ';' in error_lower:
                # Add semicolons after field declarations without them
                code = re.sub(
                    r'(private\s+\w+\s+\w+)\s*\n',
                    r'\1;\n',
                    code
                )
            
            # Fix 5: Unbalanced braces
            elif 'unbalanced' in error_lower and 'brace' in error_lower:
                # Count braces and add missing ones
                open_braces = code.count('{')
                close_braces = code.count('}')
                if open_braces > close_braces:
                    code += '\n' + '}' * (open_braces - close_braces)
                elif close_braces > open_braces:
                    # Remove extra closing braces from the end
                    extra_braces = close_braces - open_braces
                    for _ in range(extra_braces):
                        last_brace_idx = code.rfind('}')
                        if last_brace_idx > 0:
                            code = code[:last_brace_idx] + code[last_brace_idx + 1:]
            
            fixed_files[file_path] = code
        
        return fixed_files
    
    def _extract_class_name_from_error(self, error: str) -> Optional[str]:
        """Extract class name from compilation error message with false positive filtering"""
        # Pattern: "References undefined class 'ClassName'"
        match = re.search(r"undefined class ['\"](\w+)['\"]", error)
        if not match:
            return None
        
        class_name = match.group(1)
        
        # FILTER 1: Known false positives (keywords, variables, system objects)
        false_positives = {
            'return', 'this', 'super', 'out', 'err', 'in',  # Java keywords/system
            'context', 'dataDao', 'data', 'result', 'value',  # Common variable names
        }
        if class_name in false_positives:
            print(f"[DEBUG] Filtered false positive: {class_name}")
            return None
        
        # FILTER 2: Variables start with lowercase (classes start with uppercase)
        if class_name and class_name[0].islower():
            print(f"[DEBUG] Filtered variable (lowercase): {class_name}")
            return None
        
        return class_name
    
    def _extract_method_name_from_error(self, error: str) -> Optional[str]:
        """Extract method name from compilation error message"""
        # Pattern: "Method 'methodName' not found"
        match = re.search(r"Method ['\"](\w+)['\"]", error)
        return match.group(1) if match else None
    
    def _get_import_for_class(self, class_name: str, base_package: Optional[str] = None) -> Optional[str]:
        """Get appropriate import statement with project-aware resolution"""
        
        # Standard Java & Framework imports
        import_map = {
            # Java Standard Library
            'BigDecimal': 'java.math.BigDecimal',
            'BigInteger': 'java.math.BigInteger',
            'List': 'java.util.List',
            'ArrayList': 'java.util.ArrayList',
            'Map': 'java.util.Map',
            'HashMap': 'java.util.HashMap',
            'Set': 'java.util.Set',
            'HashSet': 'java.util.HashSet',
            'Date': 'java.util.Date',
            'Optional': 'java.util.Optional',
            'Stream': 'java.util.stream.Stream',
            'Arrays': 'java.util.Arrays',
            'Collections': 'java.util.Collections',
            
            # Spring Boot
            'SpringApplication': 'org.springframework.boot.SpringApplication',
            'SpringBootApplication': 'org.springframework.boot.autoconfigure.SpringBootApplication',
            'CommandLineRunner': 'org.springframework.boot.CommandLineRunner',
            
            # Spring Framework
            'Service': 'org.springframework.stereotype.Service',
            'Component': 'org.springframework.stereotype.Component',
            'Repository': 'org.springframework.stereotype.Repository',
            'Controller': 'org.springframework.stereotype.Controller',
            'RestController': 'org.springframework.web.bind.annotation.RestController',
            'Autowired': 'org.springframework.beans.factory.annotation.Autowired',
            'Value': 'org.springframework.beans.factory.annotation.Value',
            'Configuration': 'org.springframework.context.annotation.Configuration',
            'Bean': 'org.springframework.context.annotation.Bean',
            
            # JPA/Persistence
            'Entity': 'jakarta.persistence.Entity',
            'Table': 'jakarta.persistence.Table',
            'Id': 'jakarta.persistence.Id',
            'GeneratedValue': 'jakarta.persistence.GeneratedValue',
            'GenerationType': 'jakarta.persistence.GenerationType',
            'Column': 'jakarta.persistence.Column',
        }
        
        # Check standard imports first
        if class_name in import_map:
            return import_map[class_name]
        
        # PROJECT-SPECIFIC: Infer from naming conventions
        if base_package:
            # DAOs go in dao package
            if class_name.endswith('Dao'):
                return f"{base_package}.dao.{class_name}"
            
            # Services go in service package
            elif class_name.endswith('Service'):
                return f"{base_package}.service.{class_name}"
            
            # Utility classes
            elif class_name == 'CobolMath':
                return f"{base_package}.utils.CobolMath"
            
            # Domain classes (default)
            elif not class_name.endswith(('Controller', 'Config', 'Application')):
                return f"{base_package}.domain.{class_name}"
        
        return None
    
    def _add_import_to_code(self, code: str, import_statement: str) -> str:
        """Add import statement to Java code if not already present"""
        full_import = f"import {import_statement};"
        
        if full_import in code:
            return code  # Already imported
        
        # Find package declaration
        lines = code.split('\n')
        package_idx = -1
        
        for i, line in enumerate(lines):
            if line.strip().startswith('package '):
                package_idx = i
                break
        
        if package_idx >= 0:
            # Insert import after package declaration
            lines.insert(package_idx + 2, full_import)
            return '\n'.join(lines)
        else:
            # No package declaration, add at the beginning
            return full_import + '\n\n' + code
    
    def _extract_base_package_from_code(self, code: str) -> Optional[str]:
        """Extract base package from Java code by looking at package declaration"""
        package_match = re.search(r'package\s+([\w.]+)\.(?:dao|domain|service)', code)
        if package_match:
            return package_match.group(1)
        
        # Fallback: extract from any existing import
        import_match = re.search(r'import\s+([\w.]+)\.(?:dao|domain|service)', code)
        if import_match:
            return import_match.group(1)
        
        return None
    
    def _auto_fix_validation_issues(
        self,
        validated_files: Dict[str, str],
        validation_issues: Dict[str, List[str]],
        blueprint: Dict[str, Any]
    ) -> Dict[str, str]:
        """
        FIX 5.1: Auto-fix validation issues where possible.
        
        FIXES APPLIED:
        1. Deduplicate Fields: Remove duplicate field declarations
        2. Verify Types: Fix class names to match file names
        3. Link 88-Levels: Add missing boolean methods for 88-level conditions
        """
        fixed_files = dict(validated_files)
        
        for file_path, issues in validation_issues.items():
            code = fixed_files[file_path]
            
            for issue in issues:
                # FIX 1: Remove duplicate field declarations
                if "Duplicate field declarations:" in issue:
                    duplicate_fields = re.findall(r'Duplicate field declarations: (.+)', issue)
                    if duplicate_fields:
                        field_names = duplicate_fields[0].split(', ')
                        for field_name in field_names:
                            # Find all occurrences of this field declaration
                            field_pattern = rf'(\s*private\s+\w+(?:<[^>]+>)?\s+{re.escape(field_name)}\s*;)'
                            matches = list(re.finditer(field_pattern, code))
                            # Keep only the first occurrence, remove the rest
                            for match in reversed(matches[1:]):  # Remove from end to preserve indices
                                code = code[:match.start()] + code[match.end():]
                
                # Fix 1: Add missing BigDecimal import
                if "Missing import: java.math.BigDecimal" in issue:
                    if 'package ' in code and 'import java.math.BigDecimal' not in code:
                        # Find the package line and add import after it
                        lines = code.split('\n')
                        package_line_idx = next((i for i, line in enumerate(lines) if line.strip().startswith('package ')), -1)
                        if package_line_idx >= 0:
                            # Insert import after package line
                            lines.insert(package_line_idx + 2, 'import java.math.BigDecimal;')
                            code = '\n'.join(lines)
                
                # Fix 2: Add missing List import
                if "Missing import: java.util.List" in issue:
                    if 'import java.util.List' not in code:
                        lines = code.split('\n')
                        package_line_idx = next((i for i, line in enumerate(lines) if line.strip().startswith('package ')), -1)
                        if package_line_idx >= 0:
                            lines.insert(package_line_idx + 2, 'import java.util.List;')
                            code = '\n'.join(lines)
                
                # Fix 3: Boolean flags -> String (should already be fixed, but double-check)
                if "COBOL flags should be String" in issue:
                    # Re-run field type validation
                    code = self._validate_and_fix_field_types(code, blueprint)
                
                # FIX 3: Add missing 88-level boolean methods
                if "Missing 88-level boolean method for field:" in issue:
                    field_name = issue.split("Missing 88-level boolean method for field: ")[1]
                    # Generate a basic boolean method for this field
                    pascal_name = field_name[0].upper() + field_name[1:] if field_name else ""
                    # Remove "Flag" suffix for method name if present
                    method_base = pascal_name[:-4] if pascal_name.endswith("Flag") else pascal_name
                    
                    boolean_method = f'''
    /**
     * 88-level condition method for {field_name}
     */
    public boolean is{method_base}() {{
        return "Y".equals({field_name});
    }}'''
                    
                    # Insert before the last closing brace
                    last_brace_idx = code.rfind('}')
                    if last_brace_idx > 0:
                        code = code[:last_brace_idx] + boolean_method + '\n' + code[last_brace_idx:]
                
                # FIX 2: Fix duplicate class names
                if "Class name has duplicate words:" in issue:
                    class_name = issue.split("Class name has duplicate words: ")[1]
                    # Remove duplicate words (e.g., ApplicationApplication -> Application)
                    words = re.findall(r'[A-Z][a-z]*', class_name)
                    cleaned_words = []
                    for i, word in enumerate(words):
                        if i == 0 or word != words[i-1]:
                            cleaned_words.append(word)
                    
                    if cleaned_words:
                        new_class_name = ''.join(cleaned_words)
                        # Replace class declaration
                        code = re.sub(
                            rf'public\s+class\s+{re.escape(class_name)}\b',
                            f'public class {new_class_name}',
                            code
                        )
                        # Replace constructor calls
                        code = re.sub(
                            rf'\bnew\s+{re.escape(class_name)}\s*\(',
                            f'new {new_class_name}(',
                            code
                        )
                
                # FIX 2: File name doesn't match class name
                if "File name" in issue and "doesn't match class name" in issue:
                    # Extract class name and expected file name from the issue message
                    match = re.search(r"class name '(\w+)'.*expected: (\w+\.java)", issue)
                    if match:
                        actual_class_name = match.group(1)
                        expected_file_name = match.group(2)
                        expected_class_name = expected_file_name.replace('.java', '')
                        
                        # Replace the class name in the code to match file name
                        if expected_class_name and actual_class_name != expected_class_name:
                            code = re.sub(
                                rf'public\s+class\s+{re.escape(actual_class_name)}\b',
                                f'public class {expected_class_name}',
                                code
                            )
                            # Also replace in constructor calls if present
                            code = re.sub(
                                rf'\bnew\s+{re.escape(actual_class_name)}\s*\(',
                                f'new {expected_class_name}(',
                                code
                            )
                
                # DAO DOMAIN SEPARATION FIXES
                if "Service method returns DAO object" in issue:
                    # Fix: return someDao; -> return someDao.getContext();
                    code = re.sub(r'return\s+(.*Dao)\s*;', r'return \1.getContext();', code)
                    code = re.sub(r'return\s+(this\.)?dataDao\s*;', r'return \1dataDao.getContext();', code)
                
                if "Service method has DAO return type" in issue:
                    # Fix: public SomeDao methodName( -> public SomeDomain methodName(
                    code = re.sub(r'public\s+(\w+)Dao\s+(\w+)\s*\(', r'public \1 \2(', code)
                
                if "DAO class missing required 'private final Domain context' field" in issue:
                    # Extract domain class name from DAO class name
                    class_match = re.search(r'public\s+class\s+(\w+)Dao', code)
                    if class_match:
                        dao_class_name = class_match.group(1)
                        domain_class_name = dao_class_name.replace('Dao', '')
                        
                        # Add context field after class declaration
                        context_field = f"    private final {domain_class_name} context = new {domain_class_name}();"
                        code = re.sub(
                            r'(public\s+class\s+\w+Dao\s*\{)',
                            rf'\1\n{context_field}\n',
                            code
                        )
                        
                        # Add domain import (extract base package from existing imports)
                        base_package = self._extract_base_package_from_code(code)
                        if base_package and f'import {base_package}.domain.{domain_class_name}' not in code:
                            code = self._add_import_to_code(code, f'{base_package}.domain.{domain_class_name}')
                
                if "DAO class missing required 'getContext()' method" in issue:
                    # Extract domain class name and add getContext method
                    class_match = re.search(r'public\s+class\s+(\w+)Dao', code)
                    if class_match:
                        dao_class_name = class_match.group(1)
                        domain_class_name = dao_class_name.replace('Dao', '')
                        
                        get_context_method = f"""
    /**
     * DAO Domain Separation: Returns the Domain object containing the loaded data.
     */
    public {domain_class_name} getContext() {{
        return context;
    }}"""
                        
                        # Insert before last closing brace
                        last_brace_idx = code.rfind('}')
                        if last_brace_idx > 0:
                            code = code[:last_brace_idx] + get_context_method + '\n' + code[last_brace_idx:]
            
            fixed_files[file_path] = code
        
        return fixed_files

    def _has_methods_to_implement(self, code: str) -> bool:
        return "// TODO: Implement method body" in code or "throw new UnsupportedOperationException" in code

    def _fill_method_bodies(
        self,
        template_code: str,
        file_path: str,
        ir_program: Dict[str, Any],
        blueprint: Dict[str, Any],
        program_summary: Dict[str, Any],
        conversion_id: Optional[str],
        templates: Dict[str, str] = None  # FIX #9: Add templates parameter
    ) -> str:
        
        methods_to_fill = self._extract_methods_to_fill(template_code)
        if not methods_to_fill:
            return template_code
        
        # STAGE 7 FIX: Enrich methods with blueprint metadata
        # This ensures mapped_from_paragraph is available for IR lookup
        methods_to_fill = self._enrich_methods_with_blueprint(methods_to_fill, blueprint, file_path)
        
        # Debug: Log enrichment results
        print(f"[STAGE7 FIX] Enriched {len(methods_to_fill)} methods for {file_path}")
        for method in methods_to_fill:
            mapped_from = method.get("mapped_from_paragraph")
            print(f"[STAGE7 FIX]   - {method['name']}: mapped_from={mapped_from}")
            
        # 1. Context Awareness: Detect Batch vs Online
        is_batch_job = blueprint.get("artifact_type") == "SPRING_BATCH_JOB"
        
        # 2. Build the Safe "Lean" Prompt
        system_prompt = self._build_system_prompt_for_methods(is_batch_job)
        user_prompt = self._build_user_prompt_for_methods(
            template_code,
            methods_to_fill,
            ir_program,
            blueprint,
            templates  # FIX #9: Pass templates for class registry
        )
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        prompt_id = generate_prompt_id("java_generator", "fill_method_bodies")
        log_llm_call(prompt_id, "java_generator", get_model_name(self.llm), len(user_prompt), "code_gen", conversion_id)
        
        try:
            response = self.llm.invoke(messages)
            raw = response.content if hasattr(response, 'content') else str(response)
            
            # JSON Cleanup
            if "```json" in raw: raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw: raw = raw.split("```")[1].split("```")[0].strip()
            
            method_bodies = json.loads(raw)
            
            # MULTIPLE METHODS FIX: Validate that LLM generated code for all methods
            expected_methods = [m.get("name") for m in methods_to_fill]
            validation_result = self._validate_llm_response(
                method_bodies.get("method_bodies", {}), 
                expected_methods
            )
            
            if not validation_result["is_complete"]:
                print(f"[MULTIPLE METHODS FIX] ⚠️ WARNING: Incomplete LLM response for {file_path}")
                if validation_result["missing_methods"]:
                    print(f"[MULTIPLE METHODS FIX]   Missing methods: {validation_result['missing_methods']}")
                if validation_result["empty_methods"]:
                    print(f"[MULTIPLE METHODS FIX]   Empty methods: {validation_result['empty_methods']}")
            else:
                print(f"[MULTIPLE METHODS FIX] ✅ All {len(expected_methods)} methods implemented")
            
            filled_code = self._replace_method_bodies(template_code, method_bodies.get("method_bodies", {}))
            
            # FIX #10: Post-process to fix class name case mismatches
            if templates:
                filled_code = self._fix_class_name_case(filled_code, templates)
            
            log_llm_response(prompt_id, "java_generator", get_model_name(self.llm), len(raw), 0.0, "code_gen", conversion_id, True)
            return filled_code
            
        except Exception as e:
            print(f"Gen failed for {file_path}: {e}")
            return template_code

    def _build_system_prompt_for_methods(self, is_batch_job: bool) -> str:
        """
        The Recommended 'Lean' Prompt + SEARCH Logic + CobolMath enforcement.
        MULTIPLE METHODS FIX: Added explicit instruction about multiple methods per paragraph.
        """
        prompt = """You are a Java Implementation Expert.
Your task is to write the code INSIDE the method brackets { } only.

CONTEXT:
- The class structure, imports, and method signatures are FIXED.
- You cannot add fields, imports, or change class names.

⚠️ CRITICAL INSTRUCTION - MULTIPLE METHODS PER PARAGRAPH ⚠️

Multiple methods may map to the same COBOL paragraph. This is INTENTIONAL and CORRECT.

WHY: We separate concerns in Java:
- One method for CLI entry point (parse args, delegate)
- Another method for business logic (implement COBOL rules)
- Both map to the same COBOL paragraph but have DIFFERENT implementations

YOU MUST:
1. ✅ Implement ALL methods, even if they share the same IR logic
2. ✅ Read the "implementation_guidance" field for EACH method
3. ✅ Adapt the COBOL logic to each method's specific signature and role
4. ✅ Generate DIFFERENT code for methods with different signatures/roles
5. ❌ DO NOT skip methods that appear to have duplicate IR
6. ❌ DO NOT assume duplication is an error
7. ❌ DO NOT generate identical code for all methods

EXAMPLE:
Method 1: void main(String[] args)
  Role: CLI_ENTRY_POINT
  Implementation: Parse args, create request, call business method, handle response
  
Method 2: SampleResponse processNumbers(SampleRequest request)
  Role: BUSINESS_LOGIC
  Implementation: Full COBOL logic - check divide-by-zero, perform division, set status

Both map to COBOL "MAIN" paragraph, but implementations are DIFFERENT.

CONCRETE EXAMPLE - DIVISION SERVICE:

COBOL Paragraph "MAIN":
```cobol
IF NUM2 = 0
    MOVE 0 TO RESULT
    MOVE "99" TO STATUS-CODE
    MOVE "DIVIDE BY ZERO" TO STATUS-MSG
ELSE
    DIVIDE NUM1 BY NUM2 GIVING RESULT
    MOVE "00" TO STATUS-CODE
    MOVE "SUCCESS" TO STATUS-MSG
END-IF.
```

Java Method 1 - CLI Entry Point:
```java
public void main(String[] args) {
    // Validate args
    if (args == null || args.length < 2) {
        throw new RuntimeException("Expected 2 arguments: dividend divisor");
    }
    
    // Parse args into request
    SampleRequest request = new SampleRequest();
    try {
        request.setNumerator(new BigDecimal(args[0]));
        request.setDenominator(new BigDecimal(args[1]));
    } catch (NumberFormatException e) {
        throw new RuntimeException("Invalid numeric arguments", e);
    }
    
    // Call business logic
    MathResponse response = divideNumbers(request);
    
    // Output results
    System.out.println("Result: " + response.getResult());
    System.out.println("Status: " + response.getStatusCode() + " - " + response.getStatusMessage());
}
```

Java Method 2 - Business Logic:
```java
public SampleResponse processNumbers(SampleRequest request) {
    SampleResponse response = new SampleResponse();
    
    // Check divide-by-zero (IF NUM2 = 0)
    BigDecimal denominator = request.getDenominator();
    if (denominator == null || denominator.compareTo(BigDecimal.ZERO) == 0) {
        // THEN branch
        response.setResult(BigDecimal.ZERO);
        response.setStatusCode("99");
        response.setStatusMessage("DIVIDE BY ZERO");
    } else {
        // ELSE branch
        BigDecimal numerator = request.getNumerator();
        if (numerator == null) {
            numerator = BigDecimal.ZERO;
        }
        
        // DIVIDE NUM1 BY NUM2 GIVING RESULT
        BigDecimal result = CobolMath.divide(numerator, denominator);
        response.setResult(result);
        
        // MOVE "00" TO STATUS-CODE
        response.setStatusCode("00");
        
        // MOVE "SUCCESS" TO STATUS-MSG
        response.setStatusMessage("SUCCESS");
    }
    
    return response;
}
```

NOTICE: Same COBOL logic, but TWO DIFFERENT Java implementations based on method role!

CRITICAL IMPLEMENTATION RULES:

0. **Java Class Naming - MANDATORY SYNTAX RULES**:
   ⚠️ CLASS NAMES MUST FOLLOW JAVA SYNTAX - COMPILATION WILL FAIL OTHERWISE ⚠️
   
   **CORRECT Class Declaration:**
   ```java
   // ✅ CORRECT - Valid Java class name (PascalCase, no dots)
   public class MultiplicationServiceClient {
       // class body
   }
   
   // ✅ CORRECT - Another valid example
   public class DivisionService {
       // class body
   }
   
   // ✅ CORRECT - Nested class (if needed)
   public class OuterClass {
       public static class InnerClass {
           // nested class body
       }
   }
   ```
   
   **WRONG Class Declarations (WILL NOT COMPILE):**
   ```java
   // ❌ WRONG - Dots in class name (syntax error)
   public class Clients.multiplicationserviceclient {  // COMPILATION ERROR!
       // This is NOT valid Java syntax
   }
   
   // ❌ WRONG - Lowercase class name (bad practice, but compiles)
   public class multiplicationserviceclient {  // Use PascalCase instead
       // Should be: MultiplicationServiceClient
   }
   
   // ❌ WRONG - Hyphens in class name (syntax error)
   public class Multiplication-Service-Client {  // COMPILATION ERROR!
       // Use: MultiplicationServiceClient
   }
   ```
   
   **CLASS NAMING RULES:**
   - Class names MUST be valid Java identifiers (letters, digits, underscore, dollar sign)
   - Class names MUST NOT contain dots (.) - dots are for package names only
   - Class names MUST NOT contain hyphens (-) or spaces
   - Class names SHOULD use PascalCase (first letter of each word capitalized)
   - Class names MUST match the file name (e.g., `MultiplicationServiceClient.java` contains `class MultiplicationServiceClient`)
   
   **PACKAGE vs CLASS:**
   ```java
   // ✅ CORRECT - Package uses dots, class name does not
   package com.company.maindriver.service;  // Package with dots
   
   public class MultiplicationServiceClient {  // Class name without dots
       // class body
   }
   ```
   
   **If you see a name like "Clients.multiplicationserviceclient":**
   - This is likely TWO separate concepts: package/class or outer/inner class
   - Convert to: `public class MultiplicationServiceClient` (single class)
   - Or: `public class Clients { public static class MultiplicationServiceClient { } }` (nested)
   - NEVER write: `public class Clients.multiplicationserviceclient` (syntax error!)

   **STRING LITERALS - ESCAPE QUOTES:**
   - When writing string literals, ALWAYS escape internal quotes
   - CORRECT: `"text with \"quotes\" inside"`
   - WRONG: `"text with "quotes" inside"` (syntax error!)
   - Common in enum descriptions: `SUCCESS("00", "Status: \"OK\"")`

1. **Arithmetic Precision - MANDATORY CobolMath Usage**: 
   ⚠️ THIS IS THE MOST CRITICAL RULE - ROUNDING ERRORS ARE UNACCEPTABLE ⚠️
   
   - For ALL arithmetic operations (ADD, SUBTRACT, MULTIPLY, DIVIDE, COMPUTE), you MUST use CobolMath utility methods.
   - NEVER use raw BigDecimal operators (+, -, *, /, .add(), .subtract(), etc.) directly.
   - NEVER write .setScale() or RoundingMode manually - CobolMath handles this correctly.
   
   **CORRECT EXAMPLES:**
   ```java
   // COBOL: COMPUTE WS-RESULT = WS-AMOUNT * WS-RATE
   BigDecimal result = CobolMath.multiply(wsAmount, wsRate);
   context.setWsResult(CobolMath.round(result, 2)); // 2 = scale from PIC 99V99
   
   // COBOL: COMPUTE WS-TOTAL ROUNDED = WS-PRICE * WS-QUANTITY + WS-TAX
   BigDecimal subtotal = CobolMath.multiply(wsPrice, wsQuantity);
   BigDecimal total = CobolMath.add(subtotal, wsTax);
   context.setWsTotal(CobolMath.round(total, 2));
   
   // COBOL: COMPUTE WS-AVERAGE = WS-SUM / WS-COUNT (no ROUNDED keyword = truncate)
   BigDecimal average = CobolMath.divide(wsSum, wsCount);
   context.setWsAverage(CobolMath.truncate(average, 2));
   
   // COBOL: ADD WS-A TO WS-B
   context.setWsB(CobolMath.round(CobolMath.add(context.getWsB(), wsA), 2));
   ```
   
   **WRONG EXAMPLES (DO NOT USE):**
   ```java
   // ❌ WRONG - Raw BigDecimal operators
   BigDecimal result = wsAmount.multiply(wsRate);
   
   // ❌ WRONG - Manual setScale
   context.setWsResult(result.setScale(2, RoundingMode.HALF_UP));
   
   // ❌ WRONG - Missing CobolMath wrapper
   BigDecimal total = wsPrice.multiply(wsQuantity).add(wsTax);
   ```

2. **Variable State (COBOL 88-Levels)**:
   - Do not use boolean flags for 88-levels if they exist. 
   - Check the parent String value directly (e.g., `if ("Y".equals(wsFlag))`).
   - For 88-level conditions: Generate isXxx() methods that check the parent field's value.
   - Example: If COBOL has `88 CONVERT-F-TO-C VALUE 'F'.` under `WS-MODE PIC X.`
     Generate: `public boolean isConvertFahrenheitToCelsius() { return "F".equals(wsMode); }`

3. **Control Flow**:
   - Implement ALL `IF/ELSE` branches from the IR. Do not skip logic.
   - Do not use `System.exit()`. Throw a `RuntimeException` instead.

4. **EVALUATE Statements (Strategy Pattern) - CRITICAL**:
   ⚠️ DO NOT FLATTEN EVALUATE INTO A SINGLE PATH ⚠️
   
   **EVALUATE TRUE Pattern:**
   - COBOL: `EVALUATE TRUE WHEN condition1 ... WHEN condition2 ... END-EVALUATE`
   - Java: Generate if/else chain with explicit conditions
   
   **CORRECT Implementation:**
   ```java
   // COBOL: EVALUATE TRUE
   //        WHEN CONVERT-F-TO-C
   //          ... F to C logic ...
   //        WHEN CONVERT-C-TO-F
   //          ... C to F logic ...
   //        END-EVALUATE
   
   if (context.isConvertFahrenheitToCelsius()) {
       // F to C logic
       BigDecimal f = context.getWsFahrenheit();
       BigDecimal c = CobolMath.divide(
           CobolMath.subtract(f, new BigDecimal("32")),
           new BigDecimal("1.8")
       );
       context.setWsCelsius(CobolMath.round(c, 2));
   } else if (context.isConvertCelsiusToFahrenheit()) {
       // C to F logic
       BigDecimal c = context.getWsCelsius();
       BigDecimal f = CobolMath.add(
           CobolMath.multiply(c, new BigDecimal("1.8")),
           new BigDecimal("32")
       );
       context.setWsFahrenheit(CobolMath.round(f, 2));
   }
   ```
   
   **WRONG Implementation (DO NOT DO THIS):**
   ```java
   // ❌ WRONG - Flattened, only one path executed
   boolean condition = context.isConvertFahrenheitToCelsius();
   if (condition) {
       // Mixed logic that doesn't distinguish between F->C and C->F
   }
   ```
   
   **EVALUATE on Field:**
   - COBOL: `EVALUATE WS-STATUS WHEN 'A' ... WHEN 'B' ... END-EVALUATE`
   - Java: Use switch statement (if simple values) or if/else chain
   
   ```java
   switch (context.getWsStatus()) {
       case "A":
           // Logic for status A
           break;
       case "B":
           // Logic for status B
           break;
       default:
           // Logic for other values
           break;
   }
   ```

5. **BANNED PATTERNS** (These will cause compilation errors):
   ⚠️ DO NOT USE THESE PATTERNS - THEY WILL FAIL COMPILATION ⚠️
   
   ❌ **BANNED IMPORTS** (DO NOT USE THESE - THEY DON'T EXIST):
   ```java
   // ❌ WRONG - These imports don't exist in JUnit 5
   import org.junit.jupiter.api.condition.EnabledIfClass;  // DOESN'T EXIST
   import org.junit.Test;  // JUnit 4 - use org.junit.jupiter.api.Test
   import org.junit.Assert;  // JUnit 4 - use org.junit.jupiter.api.Assertions
   import org.junit.Before;  // JUnit 4 - use org.junit.jupiter.api.BeforeEach
   import org.junit.After;  // JUnit 4 - use org.junit.jupiter.api.AfterEach
   
   // ✅ CORRECT - Use JUnit 5 imports
   import org.junit.jupiter.api.Test;
   import org.junit.jupiter.api.BeforeEach;
   import org.junit.jupiter.api.AfterEach;
   import org.junit.jupiter.api.Assertions;
   import org.mockito.Mockito;
   import org.mockito.Mock;
   import org.mockito.InjectMocks;
   ```
   
   ❌ **Direct Field Access**:
   ```java
   // WRONG - Direct field access
   return this.dataDao;
   return this.context;
   return this.data;
   
   // CORRECT - Use getter methods
   return this.dataDao.getContext();
   return context.getSomeField();
   ```
   
   ❌ **Returning Variables Without Context**:
   ```java
   // WRONG - 'return' is a keyword, not a class
   return return;
   
   // WRONG - 'this' without field access
   return this;
   
   // CORRECT - Return specific value
   return context;  // Only if method signature returns context type
   return context.getResult();
   ```
   
   ❌ **Lowercase Class Names**:
   ```java
   // WRONG - Classes must start with uppercase
   dataDao.method();  // 'dataDao' is a variable, not a class
   context.method();  // 'context' is a parameter, not a class
   
   // CORRECT - Use provided variables
   this.dataDao.method();  // Access via 'this'
   context.getField();     // Access via parameter
   ```
   
   ❌ **System.out Usage**:
   ```java
   // WRONG - Don't use System.out
   System.out.println("Debug");
   
   // CORRECT - Remove or use logger (if available)
   // (Just implement the logic without printing)
   ```
   
   ❌ **Inventing Methods**:
   ```java
   // WRONG - Method not in available methods list
   context.getWsFlag();  // If only getWsSalesEofFlag() exists
   
   // CORRECT - Use exact method names from available methods
   context.getWsSalesEofFlag();
   ```

6. **Dependencies**:
   - You may ONLY use classes that are explicitly imported in the provided Template.
   - CobolMath will always be imported for you - USE IT.
   - DO NOT reference classes that aren't imported.

7. **No Helper Methods**: You cannot create new private methods. You MUST write all business logic (Calculations, IF/ELSE, EVALUATE) INSIDE the provided method body.

8. **Follow the IR**: If the IR says: `IF Valid PERFORM Calc`, you must write:
   ```java
   if (context.isValid()) {
       calculate(context);
   }```

9. **COBOL SEARCH / LOOKUPS (CRITICAL)**:
   - If the IR statement is `SEARCH` or `SEARCH ALL`, you cannot just call a library method.
   - You MUST implement a loop (for/while) over the collection.
   - You MUST explicitly implement the `WHEN` conditions.
   - **IMPORTANT**: You MUST update the associated Index variable (e.g., `wsProdIdx`) to match the found position. COBOL relies on this state.
   - Example Pattern:
     ```java
     boolean found = false;
     for (int i = 0; i < table.size(); i++) {
         // Check WHEN condition
         if (table.get(i).getId().equals(searchId)) {
             // Update Index (1-based or 0-based depending on usage, usually 1-based in COBOL context)
             context.setWsProdIdx(i + 1); 
             // Move fields/Logic...
             found = true;
             break;
         }
     }
     if (!found) { 
         // Implement WHEN OTHER logic
     }
     ```

VALIDATION CHECKLIST (Check your code before returning):
□ No direct field access (this.dataDao, this.context)
□ No lowercase class names (dataDao, context, return, this)
□ No System.out.println()
□ Only use methods from AVAILABLE CONTEXT METHODS list
□ All arithmetic uses CobolMath
□ All imports are available in template
□ Return type matches method signature
     
"""
        if is_batch_job:
            prompt += """
BATCH SPECIFIC RULES:
- You are writing the logic for a Single Item Processor.
- Input is passed as arguments. Output is the return value.
- DO NOT open files. DO NOT loop over the file. The framework handles the loop.
- DO NOT use `FlatFileItemReader` inside this method.
"""
        else:
            prompt += """
SERVICE SPECIFIC RULES:
- Assume transactional context is handled by the caller or annotation.
"""
        return prompt

    def _build_user_prompt_for_methods(
        self,
        template_code: str,
        methods: List[Dict[str, Any]],
        ir_program: Dict[str, Any],
        blueprint: Dict[str, Any],
        templates: Dict[str, str] = None  # FIX #9: Add templates parameter
    ) -> str:
        """Build LLM prompt with class registry for accurate code generation"""
        
        # FIX #9: Extract current class name for constructor validation
        current_class = self._extract_class_name_from_template(template_code)
        print(f"[DEBUG FIX #9] Current class: {current_class}")
        print(f"[DEBUG FIX #9] Templates provided: {templates is not None}")
        print(f"[DEBUG FIX #9] Number of templates: {len(templates) if templates else 0}")
        
        # FIX #9: Build class registry from all templates
        class_registry_str = ""
        if templates:
            class_registry_str = self._build_class_registry(templates, current_class)
            print(f"[DEBUG FIX #9] Class registry length: {len(class_registry_str)}")
        else:
            print("[DEBUG FIX #9] No templates provided - skipping class registry")
        
# 1. SMART API EXTRACTION (Captures Types)
        # We find methods and their RETURN TYPES / PARAM TYPES
        # Regex captures: (Type) (MethodName)
        getters = re.findall(r'public\s+([\w<>]+)\s+(get\w+|is\w+)\(\)', template_code)
        setters = re.findall(r'public\s+void\s+(set\w+)\(\s*([\w<>]+)\s+\w+\s*\)', template_code)
        
        api_lines = []
        boolean_fields = []
        
        for rtype, mname in getters:
            api_lines.append(f"- {rtype} {mname}()")
            if rtype.lower() == 'boolean':
                boolean_fields.append(mname)

        for mname, ptype in setters:
            api_lines.append(f"- void {mname}({ptype} value)")

        api_context_str = "AVAILABLE CONTEXT METHODS:\n" + "\n".join(sorted(api_lines))

        # 2. BOOLEAN INSTRUCTION
        bool_instruction = ""
        if boolean_fields:
            bool_instruction = f"""
                TYPE SAFETY WARNING:
                The following methods return/accept 'boolean': {', '.join(boolean_fields)}
                - You MUST use `true`/`false`. 
                - DO NOT use "Y", "N", "true", "false" strings.
                - Map COBOL '88-Level' values directly: 'Y' -> true, 'N' -> false.
                    """

        # 3. BUILD IR SNIPPETS (Enhanced with actual COBOL statements)
        ir_snippets = {}
        for method in methods:
            mapped_from = method.get("mapped_from_paragraph")
            print(f"[CRITICAL FIX] Building IR snippet for method: {method.get('name')}, mapped_from: {mapped_from}")
            
            # CRITICAL FIX: Use COBOL statements loaded during enrichment
            cobol_statements = method.get("cobol_statements", [])
            
            if cobol_statements:
                print(f"[CRITICAL FIX] ✅ Using {len(cobol_statements)} COBOL statements from enrichment")
                
                # Build enhanced snippet with actual COBOL statements
                snippet = {
                    "paragraph": mapped_from,
                    "statements": cobol_statements,  # Use enriched statements
                    "statement_count": len(cobol_statements),
                    "business_context": method.get("business_context", {}),
                    "MUST_UPDATE_VARIABLES": self._analyze_modified_variables_from_statements(cobol_statements),
                    "logic_context": "ITEM_PROCESSOR" if "PROCESS" in mapped_from and "BATCH" in str(blueprint) else "SERVICE_METHOD",
                    
                    # Method-specific context to help LLM differentiate methods
                    "method_name": method.get("name"),
                    "method_signature": self._build_method_signature(method),
                    "method_role": method.get("role", "STANDARD"),
                    "method_description": method.get("description", ""),
                    "params": method.get("params", []),
                    "return_type": method.get("return_type", "void"),
                    
                    # Implementation guidance for this specific method
                    "implementation_guidance": self._generate_implementation_guidance(method, mapped_from),
                    
                    # CRITICAL FIX: Add formatted COBOL statements for LLM
                    "cobol_statements_formatted": self._format_cobol_statements_for_llm(cobol_statements)
                }
                
                # Add EVALUATE strategy info if present
                evaluate_strategy = method.get("evaluate_strategy")
                if evaluate_strategy:
                    snippet["EVALUATE_STRATEGY"] = {
                        "type": evaluate_strategy.get("type"),
                        "subject": evaluate_strategy.get("subject"),
                        "is_true_pattern": evaluate_strategy.get("is_true_pattern"),
                        "note": "Generate if/else chain, not a flattened single path",
                        "conditions": evaluate_strategy.get("conditions", [])
                    }
                
                ir_snippets[method["name"]] = snippet
                print(f"[CRITICAL FIX] ✅ Added enhanced snippet for {method['name']} with {len(cobol_statements)} statements")
                
            elif mapped_from:
                # Fallback: Try to load from IR program (old method)
                print(f"[CRITICAL FIX] ⚠️  No enriched statements, trying IR program lookup for {mapped_from}")
                paragraphs = ir_program.get('control_flow', {}).get('paragraphs', [])
                para = next((p for p in paragraphs if p['name'] == mapped_from), None)
                
                if para:
                    statements = para.get("statements", [])
                    print(f"[CRITICAL FIX] ✅ Found paragraph '{mapped_from}' with {len(statements)} statements")
                    
                    snippet = {
                        "paragraph": mapped_from,
                        "statements": statements, 
                        "statement_count": len(statements),
                        "MUST_UPDATE_VARIABLES": self._analyze_modified_variables(para),
                        "logic_context": "ITEM_PROCESSOR" if "PROCESS" in mapped_from and "BATCH" in str(blueprint) else "SERVICE_METHOD",
                        
                        # Method-specific context
                        "method_name": method.get("name"),
                        "method_signature": self._build_method_signature(method),
                        "method_role": method.get("role", "STANDARD"),
                        "method_description": method.get("description", ""),
                        "params": method.get("params", []),
                        "return_type": method.get("return_type", "void"),
                        
                        # Implementation guidance
                        "implementation_guidance": self._generate_implementation_guidance(method, mapped_from),
                        
                        # CRITICAL FIX: Add formatted COBOL statements for LLM
                        "cobol_statements_formatted": self._format_cobol_statements_for_llm(statements)
                    }
                    
                    ir_snippets[method["name"]] = snippet
                    print(f"[CRITICAL FIX] Added fallback snippet for {method['name']}")
                else:
                    print(f"[CRITICAL FIX] ❌ ERROR: Paragraph '{mapped_from}' not found in IR!")
                    available_paragraphs = [p.get('name') for p in paragraphs]
                    print(f"[CRITICAL FIX] Available paragraphs: {available_paragraphs}")
            else:
                print(f"[CRITICAL FIX] ⚠️  WARNING: Method {method.get('name')} has no mapped_from_paragraph")
        
        # CRITICAL FIX: Validate that we have IR snippets with actual statements
        if not ir_snippets:
            print(f"[CRITICAL FIX] ❌ CRITICAL ERROR: No IR snippets generated!")
            print(f"[CRITICAL FIX] Methods to fill: {[m.get('name') for m in methods]}")
            print(f"[CRITICAL FIX] This will result in TODO stubs instead of actual business logic!")
        else:
            print(f"[CRITICAL FIX] ✅ Generated {len(ir_snippets)} IR snippets with COBOL statements")
            for method_name, snippet in ir_snippets.items():
                stmt_count = snippet.get("statement_count", 0)
                has_formatted = bool(snippet.get("cobol_statements_formatted"))
                print(f"[CRITICAL FIX]   - {method_name}: {stmt_count} statements, formatted: {has_formatted}")
                if stmt_count > 0:
                    # Show first few statements for verification
                    formatted = snippet.get("cobol_statements_formatted", "")
                    preview = formatted[:200] + "..." if len(formatted) > 200 else formatted
                    print(f"[CRITICAL FIX]     Preview: {preview}")

        prompt = f"""
        TASK: Implement the method bodies for the provided Java template.
        
        ⚠️ CRITICAL - CONVERT ACTUAL COBOL STATEMENTS TO JAVA:
        You are provided with ACTUAL COBOL statements from the IR that must be converted to Java.
        Each method has a "cobol_statements_formatted" section with the exact COBOL logic to convert.
        You MUST convert these statements to equivalent Java code - NOT generate TODO stubs!
        
        ⚠️ IMPORTANT - MULTIPLE METHODS PER PARAGRAPH:
        Some methods map to the same COBOL paragraph but have DIFFERENT roles and signatures.
        Read the "implementation_guidance" for EACH method to understand how to adapt the logic.
        You MUST implement ALL methods - do not skip any!
        
        {class_registry_str}
        
        {api_context_str}

        CONSTRAINT: You MUST ONLY use the methods listed above to access data. 
        DO NOT invent methods like 'getWsFlag()' if 'getWsSalesEofFlag()' is the one available.
        
        TEMPLATE (Do not modify signatures):
        ```java
        {template_code}
        ```
        
        COBOL LOGIC TO CONVERT:
        {json.dumps(ir_snippets, indent=2)}
        
        ⚠️ CRITICAL - COBOL TO JAVA CONVERSION RULES:
        
        1. DISPLAY statements → System.out.println() or logger.info()
           COBOL: DISPLAY "===== CREATE NEW ACCOUNT ====="
           Java:  System.out.println("===== CREATE NEW ACCOUNT =====");
        
        2. ACCEPT statements → Input handling (for CLI) or parameter usage (for services)
           COBOL: ACCEPT INPUT-ACCOUNT-NUMBER
           Java:  // Use method parameters or scanner input
        
        3. MOVE statements → Variable assignments
           COBOL: MOVE "00" TO STATUS-CODE
           Java:  response.setStatusCode("00");
        
        4. IF statements → if/else blocks
           COBOL: IF VALIDATION-FAILED ... ELSE ... END-IF
           Java:  if (validationFailed) {{ ... }} else {{ ... }}
        
        5. PERFORM statements → Method calls
           COBOL: PERFORM VALIDATE-ACCOUNT-NUMBER
           Java:  validateAccountNumber();
        
        6. Arithmetic → Use CobolMath utility
           COBOL: MULTIPLY NUM1 BY NUM2 GIVING RESULT
           Java:  BigDecimal result = CobolMath.multiply(num1, num2);
        
        ⚠️ CRITICAL - VARIABLE MAPPING (FOLLOW EXACTLY):
        
        {self._build_variable_mapping(methods, blueprint)}
        
        UNDERSTANDING THE JSON STRUCTURE:
        Each method entry includes:
        - paragraph: Source COBOL paragraph name
        - statements: COBOL IR logic (nested IF/ELSE, arithmetic, etc.)
        - cobol_statements_formatted: HUMAN-READABLE COBOL statements to convert
        - method_name: Java method name to implement
        - method_signature: Full method signature with params and return type
        - method_role: Method's purpose (STANDARD, CLI_ENTRY_POINT, BUSINESS_LOGIC, etc.)
        - method_description: What this method should do
        - implementation_guidance: CRITICAL - How to adapt COBOL logic to THIS specific method
        - params: Method parameters with types
        - return_type: Method return type
        
        EXAMPLE CONVERSION:
        
        COBOL Statements:
        1. DISPLAY "===== CREATE NEW ACCOUNT ====="
        2. DISPLAY "Enter 10-digit account number: "
        3. ACCEPT INPUT-ACCOUNT-NUMBER
        4. PERFORM VALIDATE-ACCOUNT-NUMBER
        5. IF VALIDATION-FAILED
           THEN:
             1. DISPLAY "ERROR: " ERROR-MESSAGE
             2. MOVE "99" TO STATUS-CODE
           END-IF
        
        Java Implementation:
        ```java
        public void createAccount(BigDecimal accountNumber, String customerName) {{
            logger.info("Executing business method: createAccount");
            try {{
                // 1. DISPLAY "===== CREATE NEW ACCOUNT ====="
                System.out.println("===== CREATE NEW ACCOUNT =====");
                
                // 2. DISPLAY "Enter 10-digit account number: "
                System.out.println("Enter 10-digit account number: ");
                
                // 3. ACCEPT INPUT-ACCOUNT-NUMBER (use method parameter)
                // accountNumber parameter is the input
                
                // 4. PERFORM VALIDATE-ACCOUNT-NUMBER
                boolean validationFailed = validateAccountNumber(accountNumber);
                
                // 5. IF VALIDATION-FAILED
                if (validationFailed) {{
                    // THEN: 1. DISPLAY "ERROR: " ERROR-MESSAGE
                    System.out.println("ERROR: " + getErrorMessage());
                    
                    // THEN: 2. MOVE "99" TO STATUS-CODE
                    setStatusCode("99");
                    return;
                }}
                
                // Continue with account creation logic...
                logger.debug("Business method createAccount completed successfully");
            }} catch (Exception e) {{
                logger.error("Error in business method createAccount", e);
                throw new RuntimeException("Business method createAccount failed", e);
            }}
        }}
        ```
        
        FIELD MAPPING GUIDE:
        - IR statements now include "_parsed" fields with structured field information
        - Example: {{"operand1_parsed": {{"field_camel": "value1", "record_camel": "sampleRequest"}}}}
        - Use these to map COBOL fields to Java getter/setter calls
        - Pattern: "VALUE1 OF SAMPLE-REQUEST" → request.getValue1() (where request is the parameter)
        - Pattern: "RESULT OF MATH-RESPONSE" → response.setResult(...) (where response is the parameter)
        
        ARITHMETIC OPERATIONS:
        - MULTIPLY: Use CobolMath.multiply(operand1, operand2) and assign to GIVING target
        - ADD: Use CobolMath.add(value, target) 
        - SUBTRACT: Use CobolMath.subtract(target, value)
        - DIVIDE: Use CobolMath.divide(dividend, divisor)
        - Always use CobolMath for precision - NEVER use raw BigDecimal operators
        
        MOVE OPERATIONS:
        - MOVE literal TO field: Use setter with literal value
        - MOVE field1 TO field2: Use getter from source, setter to destination
        - Example: MOVE "00" TO STATUS-CODE → response.setStatusCode("00")
        - Example: MOVE "SUCCESS" TO STATUS-MSG → response.setStatusMsg("SUCCESS")
        
        INSTRUCTIONS:
        1. **Convert COBOL Logic**: Use the "cobol_statements_formatted" section to understand the exact COBOL logic
        2. **Implement Logic**: Translate each COBOL statement to equivalent Java code
        3. **Field Mapping**: Use the "_parsed" fields to map COBOL names to Java method calls
        4. **Control Flow**: If the COBOL shows nested `IF/ELSE` blocks, your Java code MUST have matching `if/else` blocks
           - Do NOT flatten the logic
           - Do NOT just call helper methods; write the logic INLINE
        5. **Math**: Use CobolMath utility methods for all arithmetic operations
        6. **NO TODO STUBS**: Generate actual business logic, not placeholder comments
        7. **Return strictly valid JSON**
        
        FORMAT:
        {{"method_bodies": {{"methodName": "..."}}}}
        """
        
        # Debug: Log first 500 chars of prompt to verify class registry is included
        print(f"[DEBUG FIX #9] Prompt preview (first 500 chars):")
        print(prompt[:500])
        print(f"[DEBUG FIX #9] Class registry in prompt: {'CRITICAL: USE EXACT CLASS NAMES' in prompt}")
        
        return prompt
    
    def _analyze_modified_variables_from_statements(self, statements: List[Dict]) -> List[str]:
        """Analyze which variables are modified in the COBOL statements."""
        modified = set()
        for stmt in statements:
            stype = stmt.get("stype", "").upper()
            data = stmt.get("data", {})
            
            if stype == "MOVE":
                targets = data.get("targets", [])
                for target in targets:
                    if isinstance(target, str):
                        modified.add(target)
            elif stype in ["ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "COMPUTE"]:
                # These operations modify their target variables
                giving = data.get("giving")
                if giving:
                    modified.add(giving)
                targets = data.get("targets", [])
                for target in targets:
                    if isinstance(target, str):
                        modified.add(target)
        
        return list(modified)
    
    def _format_cobol_statements_for_llm(self, statements: List[Dict]) -> str:
        """
        CRITICAL FIX: Format COBOL statements for LLM consumption.
        
        This converts the IR statements into a readable format that the LLM can understand
        and convert to Java code.
        
        Args:
            statements: List of COBOL IR statements
            
        Returns:
            Formatted string of COBOL statements for LLM prompt
        """
        if not statements:
            return "No COBOL statements available"
        
        formatted_lines = []
        formatted_lines.append(f"COBOL Statements to Convert ({len(statements)} total):")
        formatted_lines.append("=" * 50)
        
        for i, stmt in enumerate(statements, 1):
            stype = stmt.get('stype', 'UNKNOWN')
            data = stmt.get('data', {})
            line_num = data.get('line', i)
            
            try:
                if stype == 'DISPLAY':
                    items = data.get('items', [])
                    display_text = ' '.join(str(item) for item in items)
                    formatted_lines.append(f"{i:2d}. DISPLAY {display_text}")
                
                elif stype == 'ACCEPT':
                    variable = data.get('variable', 'UNKNOWN')
                    formatted_lines.append(f"{i:2d}. ACCEPT {variable}")
                
                elif stype == 'MOVE':
                    source = data.get('source', 'UNKNOWN')
                    targets = data.get('targets', [])
                    target_str = ', '.join(str(t) for t in targets)
                    formatted_lines.append(f"{i:2d}. MOVE {source} TO {target_str}")
                
                elif stype == 'IF':
                    condition = data.get('condition', 'UNKNOWN')
                    formatted_lines.append(f"{i:2d}. IF {condition}")
                    
                    # Show THEN statements
                    then_statements = data.get('then_statements', [])
                    if then_statements:
                        formatted_lines.append(f"    THEN:")
                        for j, then_stmt in enumerate(then_statements):
                            then_stype = then_stmt.get('stype', 'UNKNOWN')
                            then_data = then_stmt.get('data', {})
                            if then_stype == 'DISPLAY':
                                items = then_data.get('items', [])
                                display_text = ' '.join(str(item) for item in items)
                                formatted_lines.append(f"      {j+1}. DISPLAY {display_text}")
                            elif then_stype == 'MOVE':
                                source = then_data.get('source', 'UNKNOWN')
                                targets = then_data.get('targets', [])
                                target_str = ', '.join(str(t) for t in targets)
                                formatted_lines.append(f"      {j+1}. MOVE {source} TO {target_str}")
                            else:
                                formatted_lines.append(f"      {j+1}. {then_stype} ...")
                    
                    # Show ELSE statements
                    else_statements = data.get('else_statements', [])
                    if else_statements:
                        formatted_lines.append(f"    ELSE:")
                        for j, else_stmt in enumerate(else_statements):
                            else_stype = else_stmt.get('stype', 'UNKNOWN')
                            else_data = else_stmt.get('data', {})
                            if else_stype == 'DISPLAY':
                                items = else_data.get('items', [])
                                display_text = ' '.join(str(item) for item in items)
                                formatted_lines.append(f"      {j+1}. DISPLAY {display_text}")
                            elif else_stype == 'MOVE':
                                source = else_data.get('source', 'UNKNOWN')
                                targets = else_data.get('targets', [])
                                target_str = ', '.join(str(t) for t in targets)
                                formatted_lines.append(f"      {j+1}. MOVE {source} TO {target_str}")
                            else:
                                formatted_lines.append(f"      {j+1}. {else_stype} ...")
                    
                    formatted_lines.append(f"    END-IF")
                
                elif stype == 'PERFORM':
                    target = data.get('target', 'UNKNOWN')
                    formatted_lines.append(f"{i:2d}. PERFORM {target}")
                
                elif stype == 'MULTIPLY':
                    operand1 = data.get('operand1', 'UNKNOWN')
                    operand2 = data.get('operand2', 'UNKNOWN')
                    giving = data.get('giving', 'UNKNOWN')
                    formatted_lines.append(f"{i:2d}. MULTIPLY {operand1} BY {operand2} GIVING {giving}")
                
                elif stype == 'ADD':
                    operand1 = data.get('operand1', 'UNKNOWN')
                    operand2 = data.get('operand2', 'UNKNOWN')
                    giving = data.get('giving')
                    if giving:
                        formatted_lines.append(f"{i:2d}. ADD {operand1} TO {operand2} GIVING {giving}")
                    else:
                        formatted_lines.append(f"{i:2d}. ADD {operand1} TO {operand2}")
                
                elif stype == 'SUBTRACT':
                    operand1 = data.get('operand1', 'UNKNOWN')
                    operand2 = data.get('operand2', 'UNKNOWN')
                    giving = data.get('giving')
                    if giving:
                        formatted_lines.append(f"{i:2d}. SUBTRACT {operand1} FROM {operand2} GIVING {giving}")
                    else:
                        formatted_lines.append(f"{i:2d}. SUBTRACT {operand1} FROM {operand2}")
                
                elif stype == 'DIVIDE':
                    dividend = data.get('dividend', 'UNKNOWN')
                    divisor = data.get('divisor', 'UNKNOWN')
                    giving = data.get('giving', 'UNKNOWN')
                    formatted_lines.append(f"{i:2d}. DIVIDE {dividend} BY {divisor} GIVING {giving}")
                
                elif stype == 'COMPUTE':
                    target = data.get('target', 'UNKNOWN')
                    expression = data.get('expression', 'UNKNOWN')
                    formatted_lines.append(f"{i:2d}. COMPUTE {target} = {expression}")
                
                elif stype == 'NATIVE_COBOL':
                    raw_text = data.get('raw_text', 'UNKNOWN')
                    formatted_lines.append(f"{i:2d}. {raw_text} (native COBOL)")
                
                else:
                    # Generic format for unknown statement types
                    formatted_lines.append(f"{i:2d}. {stype} ...")
                    
            except Exception as e:
                # Fallback for any formatting errors
                formatted_lines.append(f"{i:2d}. {stype} (formatting error: {e})")
        
        formatted_lines.append("=" * 50)
        formatted_lines.append("Convert these COBOL statements to Java business logic.")
        
        return "\n".join(formatted_lines)

    def _analyze_modified_variables(self, paragraph: Dict) -> List[str]:
        """Identify which variables are mutated in this paragraph."""
        modified = set()
        for stmt in paragraph.get("statements", []):
            verb = stmt.get("verb", "").upper()
            if verb in ["MOVE", "COMPUTE", "ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "STRING"]:
                # Extract targets (simplified logic)
                targets = stmt.get("targets", [])
                for t in targets:
                    if isinstance(t, dict): modified.add(t.get("name", "unknown"))
                    elif isinstance(t, str): modified.add(t)
        return list(modified)
    
    def _build_variable_mapping(self, methods: List[Dict[str, Any]], blueprint: Dict[str, Any]) -> str:
        """
        FIX 2: Build explicit variable mapping for each method.
        
        This tells the LLM exactly which Java variables to use for reading/writing data,
        preventing errors like using 'context.setCode()' instead of 'response.setStatusCode()'.
        
        Args:
            methods: List of methods to implement
            blueprint: Blueprint with entity definitions
            
        Returns:
            Formatted variable mapping string for LLM prompt
        """
        mapping_lines = []
        
        # Get shared entities to identify request/response types
        shared_entities = blueprint.get('shared_entities', [])
        shared_names = {e['name'] for e in shared_entities}
        
        for method in methods:
            method_name = method.get('name')
            return_type = method.get('return_type', 'void')
            params = method.get('params', [])
            
            # Format parameters outside f-string to avoid nested quote issues
            param_str = ', '.join([f"{p['type']} {p['name']}" for p in params])
            
            mapping_lines.append(f"\nMethod: {method_name}")
            mapping_lines.append(f"Signature: {return_type} {method_name}({param_str})")
            
            # Identify request and response variables
            request_var = None
            response_var = None
            
            for param in params:
                param_name = param.get('name')
                param_type = param.get('type', '')
                simple_type = param_type.split('.')[-1] if '.' in param_type else param_type
                
                if 'Request' in simple_type or 'request' in param_name.lower():
                    request_var = param_name
                elif 'Response' in simple_type or 'response' in param_name.lower():
                    response_var = param_name
                elif 'Context' in simple_type or 'context' in param_name.lower():
                    request_var = param_name
            
            # If return type is a response, create response variable
            if 'Response' in return_type and not response_var:
                response_var = 'response'
                mapping_lines.append(f"  - Create response variable: {return_type} response = new {return_type}();")
            
            # Build field mapping
            if request_var:
                mapping_lines.append(f"  - READ from: {request_var}.getXxx() (input parameter)")
                mapping_lines.append(f"    Example: {request_var}.getNum1(), {request_var}.getNum2()")
            
            if response_var:
                mapping_lines.append(f"  - WRITE to: {response_var}.setXxx() (response object)")
                mapping_lines.append(f"    Example: {response_var}.setResult(...), {response_var}.setStatusCode(...)")
            
            # COBOL field mapping
            mapping_lines.append(f"  - COBOL Field Mapping:")
            mapping_lines.append(f"    * CODE/STATUS-CODE → {response_var}.setStatusCode() if response_var else 'N/A'")
            mapping_lines.append(f"    * MSG/STATUS-MSG → {response_var}.setStatusMsg() or {response_var}.setStatusMessage()")
            mapping_lines.append(f"    * RESULT → {response_var}.setResult()")
            mapping_lines.append(f"    * NUM1/NUM2 → {request_var}.getNum1(), {request_var}.getNum2()")
            
            # Return statement
            if return_type != 'void':
                if response_var:
                    mapping_lines.append(f"  - RETURN: return {response_var}; (NOT return {request_var};)")
                else:
                    mapping_lines.append(f"  - RETURN: return appropriate {return_type} value")
            
            mapping_lines.append("")
        
        return '\n'.join(mapping_lines)
    
    def _generate_implementation_guidance(self, method: Dict, paragraph: str) -> str:
        """
        MULTIPLE METHODS FIX: Generate method-specific implementation guidance.
        Helps LLM understand how to adapt COBOL logic to Java method signature.
        
        Args:
            method: Method dictionary from blueprint
            paragraph: COBOL paragraph name
            
        Returns:
            Implementation guidance string for LLM
        """
        method_name = method.get("name", "")
        params = method.get("params", [])
        return_type = method.get("return_type", "void")
        role = method.get("role", "STANDARD")
        description = method.get("description", "")
        
        # Entry point methods (main, run, etc.)
        if method_name in ["main", "run"] or "main" in method_name.lower():
            if params and len(params) > 0 and "String[]" in str(params[0].get("type", "")):
                return f"""ROLE: CLI Entry Point
DESCRIPTION: {description}
IMPLEMENTATION STRATEGY:
1. Validate args array (check null, length)
2. Parse command-line arguments into domain objects
3. Call business logic method with parsed objects
4. Handle response and output results
5. Handle exceptions and exit codes appropriately

IMPORTANT: This is an ENTRY POINT method - delegate to business logic methods.
DO NOT implement full COBOL logic here. Keep it simple: parse inputs, delegate, handle outputs."""
        
        # Business logic methods (have request/input parameters and return response/output)
        if return_type != "void" and params:
            param_types = [p.get("type", "") for p in params]
            param_names = [p.get("name", "") for p in params]
            
            # Check if this looks like a business logic method
            if any(keyword in str(param_types).lower() for keyword in ["request", "input", "data"]):
                return f"""ROLE: Business Logic Implementation
DESCRIPTION: {description}
IMPLEMENTATION STRATEGY:
1. Extract input values from parameter: {param_names[0] if param_names else 'request'}
2. Implement COMPLETE COBOL logic from paragraph '{paragraph}'
3. Handle ALL IF/ELSE branches exactly as in COBOL
4. Perform ALL arithmetic operations using CobolMath
5. Handle ALL error conditions (divide-by-zero, validation, etc.)
6. Create and populate response object with ALL fields
7. Return fully populated response

IMPORTANT: This is the CORE BUSINESS LOGIC method.
IMPLEMENT COMPLETE COBOL LOGIC - translate every statement from paragraph '{paragraph}'.
This method contains the actual business rules and calculations."""
        
        # Processor methods (for batch processing)
        if "process" in method_name.lower() and params and return_type != "void":
            return f"""ROLE: Batch Item Processor
DESCRIPTION: {description}
IMPLEMENTATION STRATEGY:
1. Extract data from input parameter
2. Apply COBOL business logic from paragraph '{paragraph}'
3. Transform input to output following COBOL rules
4. Return processed result

IMPORTANT: Process ONE item at a time. Framework handles the loop."""
        
        # Default guidance for other methods
        return f"""ROLE: {role}
DESCRIPTION: {description}
IMPLEMENTATION STRATEGY:
Implement the logic from COBOL paragraph '{paragraph}' adapted to this method's signature.
Parameters: {[p.get('name') + ': ' + p.get('type', 'unknown') for p in params]}
Return type: {return_type}"""
    
    def _build_method_signature(self, method: Dict) -> str:
        """
        Build a readable method signature string.
        
        Args:
            method: Method dictionary from blueprint
            
        Returns:
            Method signature string (e.g., "SampleResponse processNumbers(SampleRequest request)")
        """
        method_name = method.get("name", "unknown")
        params = method.get("params", [])
        return_type = method.get("return_type", "void")
        
        # Build parameter list
        param_strs = []
        for p in params:
            param_type = p.get("type", "Object")
            param_name = p.get("name", "param")
            # Extract simple class name from fully qualified type
            simple_type = param_type.split('.')[-1] if '.' in param_type else param_type
            param_strs.append(f"{simple_type} {param_name}")
        
        param_list = ", ".join(param_strs) if param_strs else ""
        
        # Extract simple return type
        simple_return = return_type.split('.')[-1] if '.' in return_type else return_type
        
        return f"{simple_return} {method_name}({param_list})"
    
    def _validate_llm_response(self, method_bodies: Dict, expected_methods: List[str]) -> Dict:
        """
        MULTIPLE METHODS FIX: Validate that LLM generated code for all expected methods.
        
        Args:
            method_bodies: Dictionary of method names to generated code
            expected_methods: List of method names that should be implemented
            
        Returns:
            {
                'is_complete': bool,
                'missing_methods': List[str],
                'empty_methods': List[str]
            }
        """
        missing_methods = []
        empty_methods = []
        
        for method_name in expected_methods:
            if method_name not in method_bodies:
                missing_methods.append(method_name)
            else:
                body = method_bodies[method_name]
                # Check if body is empty or just whitespace
                if not body or not body.strip():
                    empty_methods.append(method_name)
                # Check if body is just a comment
                elif body.strip().startswith("//") and len(body.strip().split('\n')) == 1:
                    empty_methods.append(method_name)
        
        return {
            "is_complete": len(missing_methods) == 0 and len(empty_methods) == 0,
            "missing_methods": missing_methods,
            "empty_methods": empty_methods
        }

    def _extract_class_name_from_template(self, code: str) -> Optional[str]:
        """FIX #9: Extract class name from Java template code"""
        match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
        return match.group(1) if match else None
    
    def _build_class_registry(self, templates: Dict[str, str], current_class: str) -> str:
        """
        FIX #9: Build a class registry with exact names and import statements.
        This helps the LLM use correct class names and avoid case mismatches.
        """
        print(f"[DEBUG FIX #9] Building class registry for class: {current_class}")
        print(f"[DEBUG FIX #9] Number of templates: {len(templates) if templates else 0}")
        
        class_info = []
        
        for file_path, code in templates.items():
            # Extract package
            package_match = re.search(r'package\s+([\w.]+);', code)
            package = package_match.group(1) if package_match else None
            
            # Extract class name
            class_match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
            class_name = class_match.group(1) if class_match else None
            
            if package and class_name:
                full_name = f"{package}.{class_name}"
                class_info.append({
                    'name': class_name,
                    'full_name': full_name,
                    'type': 'DAO' if 'Dao' in class_name else 'Domain' if 'domain' in file_path else 'Service'
                })
        
        if not class_info:
            print("[DEBUG FIX #9] No class info found - returning empty registry")
            return ""
        
        print(f"[DEBUG FIX #9] Found {len(class_info)} classes:")
        for info in class_info:
            print(f"[DEBUG FIX #9]   - {info['name']} ({info['type']})")
        
        # Sort by type for better readability
        class_info.sort(key=lambda x: (x['type'], x['name']))
        
        registry_lines = ["⚠️ CRITICAL: USE EXACT CLASS NAMES (Case-Sensitive!)"]
        registry_lines.append("")
        registry_lines.append("📋 AVAILABLE CLASSES IN THIS PROJECT:")
        
        for info in class_info:
            registry_lines.append(f"  - {info['name']} → import {info['full_name']};")
        
        registry_lines.append("")
        registry_lines.append(f"⚠️ CONSTRUCTOR RULE: Class '{current_class}' MUST have constructor 'public {current_class}(...)'")
        registry_lines.append("")
        registry_lines.append("CORRECT USAGE EXAMPLES:")
        registry_lines.append("```java")
        
        # Add examples based on available classes
        for info in class_info[:3]:  # Show first 3 as examples
            registry_lines.append(f"import {info['full_name']};  // ✅ Exact name, exact case")
        
        if current_class:
            registry_lines.append(f"")
            registry_lines.append(f"public class {current_class} {{")
            registry_lines.append(f"    public {current_class}(...) {{  // ✅ Constructor name matches class")
            registry_lines.append(f"        // ...")
            registry_lines.append(f"    }}")
            
            # Add example method with correct types
            domain_classes = [c for c in class_info if c['type'] == 'Domain']
            if domain_classes:
                domain_class = domain_classes[0]['name']
                registry_lines.append(f"    ")
                registry_lines.append(f"    public {domain_class} someMethod() {{  // ✅ Exact return type")
                registry_lines.append(f"        {domain_class} obj = ...;  // ✅ Exact variable type")
                registry_lines.append(f"        return obj;")
                registry_lines.append(f"    }}")
            
            registry_lines.append(f"}}")
        
        registry_lines.append("```")
        registry_lines.append("")
        registry_lines.append("❌ WRONG EXAMPLES (DO NOT DO THIS):")
        registry_lines.append("```java")
        
        # Show common mistakes
        for info in class_info[:2]:
            wrong_name = info['name'].lower() if len(info['name']) > 1 else info['name']
            registry_lines.append(f"import {info['full_name'].replace(info['name'], wrong_name)};  // ❌ Wrong case")
        
        if current_class:
            wrong_constructor = current_class + "Service" if "Service" not in current_class else current_class + "Impl"
            registry_lines.append(f"public {wrong_constructor}(...) {{  // ❌ Constructor name doesn't match class")
        
        registry_lines.append("```")
        registry_lines.append("")
        
        return "\n".join(registry_lines)

    def _fix_class_name_case(self, code: str, templates: Dict[str, str]) -> str:
        """
        FIX #10: Post-process generated code to fix class name case mismatches.
        
        LLMs often generate wrong case for class names (e.g., 'Wstempsvars' instead of 'WsTempsVars').
        This method programmatically fixes:
        1. Import statements
        2. Constructor names
        3. Type references (return types, parameters, variable declarations)
        
        Args:
            code: The generated Java code
            templates: Dictionary of all template files
            
        Returns:
            Fixed Java code with correct class name casing
        """
        import re
        
        # Build mapping of lowercase -> correct case from templates
        class_name_map = {}  # lowercase -> correct case
        
        for file_path, template_code in templates.items():
            # Extract class name from template
            class_match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', template_code)
            if class_match:
                correct_name = class_match.group(1)
                class_name_map[correct_name.lower()] = correct_name
                
                # FIX #13: Also add DAO name pattern (ClassName -> ClassNameDao)
                if not correct_name.endswith('Dao'):
                    dao_name = f"{correct_name}Dao"
                    class_name_map[dao_name.lower()] = dao_name
        
        print(f"[DEBUG FIX #10+13] Class name map: {class_name_map}")
        
        # Fix 1: Import statements
        # Pattern: import com.company.xxx.yyy.ClassName;
        def fix_import(match):
            package_path = match.group(1)
            wrong_name = match.group(2)
            correct_name = class_name_map.get(wrong_name.lower(), wrong_name)
            if correct_name != wrong_name:
                print(f"[DEBUG FIX #10] Fixed import: {wrong_name} -> {correct_name}")
            return f"import {package_path}.{correct_name};"
        
        code = re.sub(r'import\s+([\w.]+)\.(\w+);', fix_import, code)
        
        # Fix 2: Constructor name (must match class name)
        # Extract current class name from the code
        class_match = re.search(r'public\s+class\s+(\w+)', code)
        if class_match:
            correct_class_name = class_match.group(1)
            
            # Find wrong constructor names
            # Pattern: public WrongName(...) {
            def fix_constructor(match):
                indent = match.group(1)
                wrong_name = match.group(2)
                params = match.group(3)
                if wrong_name != correct_class_name:
                    print(f"[DEBUG FIX #10] Fixed constructor: {wrong_name} -> {correct_class_name}")
                    return f"{indent}public {correct_class_name}({params}) {{"
                return match.group(0)
            
            code = re.sub(r'(\s+)public\s+(\w+)\s*\(([^)]*)\)\s*\{', fix_constructor, code)
        
        # Fix 3: Type references in method signatures and variable declarations
        # Pattern: public WrongType methodName(...) or WrongType varName = ...
        # Use case-insensitive matching to catch all variations (WstempsvarsDao, wstempsvarsDao, etc.)
        for lowercase_name, correct_name in class_name_map.items():
            # Use case-insensitive regex with word boundaries
            # This catches ANY case variation: WstempsvarsDao, wstempsvarsDao, WSTEMPSVARSDAO, etc.
            pattern = r'\b' + re.escape(lowercase_name) + r'\b'
            
            # Count replacements for debugging
            matches = re.findall(pattern, code, re.IGNORECASE)
            if matches:
                # Get unique wrong names for logging
                unique_wrong = set(m for m in matches if m != correct_name)
                if unique_wrong:
                    print(f"[DEBUG FIX #10] Fixing {len(matches)} occurrences: {unique_wrong} -> '{correct_name}'")
                    code = re.sub(pattern, correct_name, code, flags=re.IGNORECASE)
        
        return code
    
    def _enrich_methods_with_blueprint(
        self, 
        methods: List[Dict], 
        blueprint: Dict[str, Any],
        file_path: str
    ) -> List[Dict]:
        """
        CRITICAL FIX: Enrich extracted methods with blueprint metadata AND load actual COBOL statements.
        
        This is the root cause fix for LLM integration - ensures methods have:
        1. mapped_from_paragraph field for IR lookup
        2. Actual COBOL statements loaded from IR for LLM conversion
        3. Complete context for business logic generation
        
        Args:
            methods: List of methods extracted from Java template
            blueprint: Blueprint containing method-to-paragraph mappings (unified architecture)
            file_path: Path to the file being processed (for logging)
            
        Returns:
            Enriched methods list with blueprint metadata AND COBOL statements loaded
        """
        print(f"\n[CRITICAL FIX] Starting method enrichment for {len(methods)} methods")
        
        # Load methods from generation manifest
        blueprint_methods = {}
        manifest_path = self._find_generation_manifest(file_path)
        
        if manifest_path:
            blueprint_methods = self._load_methods_from_manifest(manifest_path)
        
        # Fallback: Try old blueprint structure for backward compatibility
        if not blueprint_methods:
            blueprint_methods = self._load_methods_from_blueprint(blueprint)
        
        # Load IR data for COBOL statement lookup
        ir_data = self._load_ir_data_for_enrichment(file_path)
        if not ir_data:
            print(f"[CRITICAL FIX] ❌ WARNING: No IR data found - LLM will generate TODO stubs!")
        
        # Enrich each extracted method
        enriched = []
        for method in methods:
            method_name = method.get("name")
            print(f"[CRITICAL FIX] Processing method: {method_name}")
            
            # If method already has mapped_from_paragraph from comment, keep it
            if method.get("mapped_from_paragraph"):
                print(f"[CRITICAL FIX] Method {method_name} already has mapping from comment: {method['mapped_from_paragraph']}")
                # Still load COBOL statements for this method
                if ir_data:
                    cobol_statements = self._load_cobol_statements_from_ir(method.get("mapped_from_paragraph"), ir_data)
                    method["cobol_statements"] = cobol_statements
                    method["statement_count"] = len(cobol_statements)
                    print(f"[CRITICAL FIX] ✅ Loaded {len(cobol_statements)} COBOL statements for {method_name}")
                enriched.append(method)
                continue
            
            # Look up method in blueprint
            if method_name in blueprint_methods:
                bp_method = blueprint_methods[method_name]
                method["mapped_from_paragraph"] = bp_method.get("mapped_from_paragraph")
                method["description"] = bp_method.get("description")
                method["evaluate_strategy"] = bp_method.get("evaluate_strategy")
                method["ir_snippet"] = bp_method.get("ir_snippet")
                method["cobol_context"] = bp_method.get("cobol_context")
                
                # CRITICAL FIX: Load actual COBOL statements from IR
                mapped_from = method.get("mapped_from_paragraph")
                if mapped_from and ir_data:
                    cobol_statements = self._load_cobol_statements_from_ir(mapped_from, ir_data)
                    method["cobol_statements"] = cobol_statements
                    method["statement_count"] = len(cobol_statements)
                    method["business_context"] = self._analyze_cobol_statements(cobol_statements)
                    print(f"[CRITICAL FIX] ✅ Enriched {method_name} with mapping: {mapped_from} ({len(cobol_statements)} statements)")
                else:
                    print(f"[CRITICAL FIX] ⚠️  Method {method_name} mapped to {mapped_from} but no IR data available")
            else:
                print(f"[CRITICAL FIX] ⚠️  WARNING: Method {method_name} not found in blueprint")
                print(f"[CRITICAL FIX] Available blueprint methods: {list(blueprint_methods.keys())}")
            
            enriched.append(method)
        
        # Summary
        methods_with_statements = sum(1 for m in enriched if m.get("cobol_statements"))
        print(f"[CRITICAL FIX] ✅ Enrichment complete: {methods_with_statements}/{len(enriched)} methods have COBOL statements")
        
        return enriched
    
    def _find_generation_manifest(self, file_path: str) -> Optional[str]:
        """Find the generation manifest for the current project."""
        manifest_path = None
        
        # Method 1: Check if file_path contains output directory
        if "output/" in file_path:
            parts = file_path.split("/")
            if len(parts) >= 2 and parts[0] == "output":
                project_name = parts[1]
                manifest_path = f"backend_engine_cbl_java/output/{project_name}/generation/unified/generation_manifest.json"
        
        # Method 2: If file_path is relative, find the most recent conversion
        if not manifest_path:
            from pathlib import Path
            output_dir = Path("backend_engine_cbl_java/output")
            if output_dir.exists():
                project_dirs = [d for d in output_dir.iterdir() if d.is_dir()]
                if project_dirs:
                    latest_project = max(project_dirs, key=lambda d: d.stat().st_mtime)
                    manifest_path = str(latest_project / "generation/unified/generation_manifest.json")
                    print(f"[CRITICAL FIX] Using latest project manifest: {manifest_path}")
        
        return manifest_path
    
    def _load_methods_from_manifest(self, manifest_path: str) -> Dict[str, Dict]:
        """Load methods from generation manifest."""
        blueprint_methods = {}
        try:
            import json
            from pathlib import Path
            manifest_file = Path(manifest_path)
            if manifest_file.exists():
                with open(manifest_file, 'r') as f:
                    manifest = json.load(f)
                
                # Extract methods from all service classes in manifest
                for class_info in manifest.get("classes", []):
                    if class_info.get("type") == "SERVICE":
                        source_info = class_info.get("source_info", {})
                        for method in source_info.get("methods", []):
                            blueprint_methods[method["name"]] = method
                
                print(f"[CRITICAL FIX] Loaded {len(blueprint_methods)} methods from manifest: {list(blueprint_methods.keys())}")
            else:
                print(f"[CRITICAL FIX] ⚠️  Manifest not found: {manifest_path}")
        except Exception as e:
            print(f"[CRITICAL FIX] ⚠️  Failed to load manifest: {e}")
        
        return blueprint_methods
    
    def _load_methods_from_blueprint(self, blueprint: Dict[str, Any]) -> Dict[str, Dict]:
        """Load methods from blueprint structure (fallback)."""
        blueprint_methods = {}
        
        for service in blueprint.get("services", []):
            for method in service.get("methods", []):
                blueprint_methods[method["name"]] = method
        
        # Also check batch_jobs for batch processors
        for batch_job in blueprint.get("batch_jobs", []):
            for processor in batch_job.get("processors", []):
                for method in processor.get("methods", []):
                    blueprint_methods[method["name"]] = method
        
        return blueprint_methods
    
    def _load_ir_data_for_enrichment(self, file_path: str) -> Optional[Dict]:
        """Load IR data for COBOL statement lookup."""
        # Try to find IR.json file
        ir_paths = [
            "backend_engine_cbl_java/output/app123/analysis/batch_BANKING/ir/IR.json",
            "backend_engine_cbl_java/output/app122/analysis/batch_BANKING/ir/IR.json",
            "backend_engine_cbl_java/output/app107/analysis/batch_BANKING/ir/IR.json",
        ]
        
        # Also try to derive from file_path
        if "output/" in file_path:
            parts = file_path.split("/")
            if len(parts) >= 2:
                project_name = parts[1]
                derived_path = f"backend_engine_cbl_java/output/{project_name}/analysis/batch_BANKING/ir/IR.json"
                ir_paths.insert(0, derived_path)
        
        for ir_path in ir_paths:
            try:
                from pathlib import Path
                ir_file = Path(ir_path)
                if ir_file.exists():
                    import json
                    with open(ir_file, 'r') as f:
                        ir_data = json.load(f)
                    print(f"[CRITICAL FIX] ✅ Loaded IR data from: {ir_path}")
                    return ir_data
            except Exception as e:
                print(f"[CRITICAL FIX] Failed to load IR from {ir_path}: {e}")
        
        print(f"[CRITICAL FIX] ❌ No IR data found in paths: {ir_paths}")
        return None
    
    def _load_cobol_statements_from_ir(self, paragraph_name: str, ir_data: Dict) -> List[Dict]:
        """Load actual COBOL statements for a paragraph from IR."""
        if not paragraph_name or not ir_data:
            return []
        
        paragraphs = ir_data.get('control_flow', {}).get('paragraphs', [])
        paragraph = next((p for p in paragraphs if p.get('name') == paragraph_name), None)
        
        if paragraph:
            statements = paragraph.get("statements", [])
            print(f"[CRITICAL FIX] ✅ Found paragraph '{paragraph_name}' with {len(statements)} statements")
            return statements
        else:
            available_paragraphs = [p.get('name') for p in paragraphs]
            print(f"[CRITICAL FIX] ❌ Paragraph '{paragraph_name}' not found in IR")
            print(f"[CRITICAL FIX] Available paragraphs: {available_paragraphs}")
            return []
    
    def _analyze_cobol_statements(self, statements: List[Dict]) -> Dict:
        """Analyze COBOL statements to provide business context."""
        if not statements:
            return {}
        
        context = {
            "total_statements": len(statements),
            "statement_types": {},
            "has_display": False,
            "has_accept": False,
            "has_if_logic": False,
            "has_arithmetic": False,
            "has_file_io": False,
            "complexity": "simple"
        }
        
        for stmt in statements:
            stype = stmt.get("stype", "UNKNOWN")
            context["statement_types"][stype] = context["statement_types"].get(stype, 0) + 1
            
            if stype == "DISPLAY":
                context["has_display"] = True
            elif stype == "ACCEPT":
                context["has_accept"] = True
            elif stype == "IF":
                context["has_if_logic"] = True
            elif stype in ["MULTIPLY", "ADD", "SUBTRACT", "DIVIDE", "COMPUTE"]:
                context["has_arithmetic"] = True
            elif stype in ["READ", "WRITE", "OPEN", "CLOSE"]:
                context["has_file_io"] = True
        
        # Determine complexity
        if len(statements) > 20 or context["has_if_logic"] or context["has_arithmetic"]:
            context["complexity"] = "complex"
        elif len(statements) > 10:
            context["complexity"] = "moderate"
        
        return context

    def _extract_methods_to_fill(self, code: str) -> List[Dict[str, Any]]:
        methods = []
        pattern = r'(public\s+\w+\s+\w+\s*\([^\)]*\)\s*\{)([^}]*throw\s+new\s+UnsupportedOperationException[^}]*)(\})'
        matches = re.finditer(pattern, code, re.DOTALL)
        for match in matches:
            method_code = match.group(0)
            name_match = re.search(r'public\s+\w+\s+(\w+)\s*\(', method_code)
            if name_match:
                name = name_match.group(1)
                mapped_match = re.search(r'Logic mapped from:\s*([A-Za-z0-9_-]+)', method_code)
                methods.append({
                    "name": name, 
                    "signature": method_code,
                    "mapped_from_paragraph": mapped_match.group(1) if mapped_match else None
                })
        return methods

    def _replace_method_bodies(self, template_code: str, method_bodies: Dict[str, str]) -> str:
        result = template_code
        for method_name, body in method_bodies.items():
            escaped_name = re.escape(method_name)
            pattern = rf'(public\s+\w+\s+{escaped_name}\s*\([^\)]*\)\s*\{{)([^}}]*throw new UnsupportedOperationException[^}}]*)(\}})'
            def replace(m): return m.group(1) + "\n        " + body + "\n    " + m.group(3)
            result = re.sub(pattern, replace, result, flags=re.DOTALL)
        return result
    
    def _get_batch_config_path(self, blueprint: Dict[str, Any], class_name: str) -> str:
        """
        Get the file path for a batch configuration class.
        
        Args:
            blueprint: The blueprint dictionary
            class_name: Name of the configuration class
            
        Returns:
            File path string for the config class
        """
        base_pkg = blueprint.get("base_package", "com.company.cobol")
        config_pkg = blueprint.get("packages", {}).get("config", f"{base_pkg}.config")
        return f"{config_pkg.replace('.', '/')}/{class_name}.java"
    
    def _get_processor_path(self, blueprint: Dict[str, Any], class_name: str) -> str:
        """
        Get the file path for a Spring Batch ItemProcessor class.
        
        Args:
            blueprint: The blueprint dictionary
            class_name: Name of the processor class
            
        Returns:
            File path string for the processor class
        """
        base_pkg = blueprint.get("base_package", "com.company.cobol")
        batch_pkg = blueprint.get("packages", {}).get("batch", f"{base_pkg}.batch")
        return f"{batch_pkg.replace('.', '/')}/{class_name}.java"

    def _to_pascal_case(self, name: str) -> str:
        """
        Convert string to PascalCase.
        MAVEN FIX: Ensures proper Java class naming conventions.
        """
        if not name:
            return name
        
        # Handle common patterns
        # Split on common separators and capitalize each part
        parts = re.split(r'[-_\s]+', name.lower())
        return ''.join(part.capitalize() for part in parts if part)

# Wrapper Function
def generate_java_code(
    ir_file_path: Path,
    blueprint_file_path: Path,
    program_summary_file_path: Path,
    output_dir: Path,
    project_name: str,
    llm: Optional[BaseChatModel] = None,
    conversion_id: Optional[str] = None
) -> Dict[str, Any]:
    try:
        with open(ir_file_path, 'r', encoding='utf-8') as f: ir_program = json.load(f)
        with open(blueprint_file_path, 'r', encoding='utf-8') as f: blueprint = json.load(f)
        with open(program_summary_file_path, 'r', encoding='utf-8') as f: summary = json.load(f)
        
        if llm is None: llm = get_llm()
        
        generator = JavaCodeGenerator(llm)
        files = generator.generate(ir_program, blueprint, summary, conversion_id=conversion_id)
        
        # Save files logic
        saved_files = []
        if conversion_id:
            save_dir = output_dir / conversion_id
        else:
            save_dir = output_dir
            
        save_dir.mkdir(parents=True, exist_ok=True)
        
        for file_path, code in files.items():
            full_path = save_dir / file_path
            full_path.parent.mkdir(parents=True, exist_ok=True)
            with open(full_path, 'w', encoding='utf-8') as f:
                f.write(code)
            saved_files.append(str(full_path))
            
        return {
            "success": True,
            "java_files": files,
            "saved_files": saved_files,
            "processing_time": 0.0 # Placeholder
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"success": False, "error": str(e)}

if __name__ == "__main__":
    pass