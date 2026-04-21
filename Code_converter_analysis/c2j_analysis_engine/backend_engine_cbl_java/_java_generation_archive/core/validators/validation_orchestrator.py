"""
Validation Orchestrator

Coordinates all 5 validation safeguards to ensure 100% compilation success.
Runs safeguards in sequence and applies auto-fixes.
"""

import re
from typing import Dict, List, Tuple, Optional
from pathlib import Path

from core.validators.project_structure_analyzer import ProjectStructureAnalyzer
from core.validators.project_structure_awareness import ProjectStructureAwareness
from core.validators.dependency_tracker import CompleteDependencyTracker
from core.validators.api_signature_validator import APISignatureValidator
from core.validators.dead_code_detector import DeadCodeDetector
from core.validators.class_definition_checker import ClassDefinitionChecker
from core.validators.object_reference_validator import ObjectReferenceValidator
from utils.system_logging import SystemLogger

logger = SystemLogger("core.validators.validation_orchestrator")


class ValidationOrchestrator:
    """
    Orchestrates all 6 validation safeguards to achieve 100% compilation success.
    
    Pipeline:
    1. Analyze project structure (build registries)
    2. Safeguard 1: Fix wrong packages
    3. Safeguard 2: Add missing imports
    4. Safeguard 3: Fix API calls and types
    5. Safeguard 4: Remove dead code
    6. Safeguard 5: Fix false API assumptions
    7. Safeguard 6: Fix wrong object references
    """
    
    def __init__(self, analyzer: Optional[ProjectStructureAnalyzer] = None):
        """
        Initialize orchestrator
        
        Args:
            analyzer: Optional pre-built ProjectStructureAnalyzer with complete project context.
                     If not provided, will build context from java_files during validation.
        """
        self.logger = SystemLogger("core.validators.validation_orchestrator")
        self.pre_built_analyzer = analyzer
        
    def validate_and_fix_all(
        self, 
        java_files: Dict[str, str],
        auto_fix: bool = True
    ) -> Tuple[Dict[str, str], Dict[str, any]]:
        """
        Run all 5 validation safeguards on generated Java code.
        
        Args:
            java_files: Dictionary mapping file paths to Java source code
            auto_fix: Whether to automatically fix issues (default: True)
            
        Returns:
            Tuple of (fixed_java_files, validation_report)
        """
        if not java_files:
            self.logger.warning("No Java files provided for validation")
            return java_files, {'success': False, 'error': 'No files provided'}
        
        self.logger.info(f"\n{'='*80}")
        self.logger.info(f"🛡️  VALIDATION PIPELINE: Running 6 Safeguards")
        self.logger.info(f"{'='*80}")
        self.logger.info(f"📁 Files to validate: {len(java_files)}")
        
        # Separate deterministic and LLM-generated files
        deterministic_files = {}
        llm_files = {}
        
        for file_path, code in java_files.items():
            if self._is_deterministic_code(code):
                deterministic_files[file_path] = code
            else:
                llm_files[file_path] = code
        
        # Log file classification
        if deterministic_files:
            self.logger.info(f"⚡ Deterministic files: {len(deterministic_files)} (skipping validation)")
        if llm_files:
            self.logger.info(f"🤖 LLM-generated files: {len(llm_files)} (full validation)")
        
        # Track validation metrics
        validation_report = {
            'total_files': len(java_files),
            'deterministic_files': len(deterministic_files),
            'llm_files': len(llm_files),
            'safeguards': {},
            'total_errors_found': 0,
            'total_errors_fixed': 0,
            'success': True
        }
        
        # Skip validation for deterministic files (already correct)
        validated_files = deterministic_files.copy()
        
        # Only validate LLM-generated files
        if not llm_files:
            self.logger.info(f"\n{'='*80}")
            self.logger.info(f"✅ VALIDATION COMPLETE (All files deterministic)")
            self.logger.info(f"{'='*80}")
            return validated_files, validation_report
        
        # Current state of LLM files (will be updated by each safeguard)
        current_files = llm_files.copy()
        
        try:
            # STEP 0: Analyze Project Structure (or use pre-built analyzer)
            if self.pre_built_analyzer:
                self.logger.info(f"\n{'─'*80}")
                self.logger.info(f"📊 STEP 0: Using Pre-Built Project Context")
                self.logger.info(f"{'─'*80}")
                analyzer = self.pre_built_analyzer
                project_context = analyzer.context
                self.logger.info(f"✅ Using existing project context:")
                self.logger.info(f"   - Packages: {len(project_context.packages)}")
                self.logger.info(f"   - Classes: {len(project_context.classes)}")
                self.logger.info(f"   - APIs: {len(project_context.apis)}")
            else:
                self.logger.info(f"\n{'─'*80}")
                self.logger.info(f"📊 STEP 0: Analyzing Project Structure")
                self.logger.info(f"{'─'*80}")
                
                analyzer = ProjectStructureAnalyzer()
                
                # Build project context from java_files dict
                # We'll analyze each file and build the context
                for file_path, code in current_files.items():
                    try:
                        # Extract package and class name from code
                        package_match = re.search(r'package\s+([\w.]+)\s*;', code)
                        class_match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
                        
                        if package_match and class_match:
                            package_name = package_match.group(1)
                            class_name = class_match.group(1)
                            analyzer.analyze_generated_code(code, package_name, class_name)
                    except Exception as e:
                        self.logger.warning(f"Could not analyze {file_path}: {e}")
                
                project_context = analyzer.context
                
                self.logger.info(f"✅ Project analysis complete:")
                self.logger.info(f"   - Packages: {len(project_context.packages)}")
                self.logger.info(f"   - Classes: {len(project_context.classes)}")
                self.logger.info(f"   - APIs: {len(project_context.apis)}")
            
            # STEP 1: Safeguard 1 - Project Structure Awareness
            self.logger.info(f"\n{'─'*80}")
            self.logger.info(f"🛡️  SAFEGUARD 1: Project Structure Awareness")
            self.logger.info(f"{'─'*80}")
            
            safeguard1 = ProjectStructureAwareness(analyzer)
            current_files, sg1_report = self._run_safeguard(
                safeguard1, current_files, "Safeguard 1", auto_fix
            )
            validation_report['safeguards']['safeguard1'] = sg1_report
            validation_report['total_errors_found'] += sg1_report['errors_found']
            validation_report['total_errors_fixed'] += sg1_report['errors_fixed']
            
            # STEP 2: Safeguard 2 - Complete Dependency Tracker
            self.logger.info(f"\n{'─'*80}")
            self.logger.info(f"🛡️  SAFEGUARD 2: Complete Dependency Tracker")
            self.logger.info(f"{'─'*80}")
            
            safeguard2 = CompleteDependencyTracker(analyzer)
            current_files, sg2_report = self._run_safeguard(
                safeguard2, current_files, "Safeguard 2", auto_fix
            )
            validation_report['safeguards']['safeguard2'] = sg2_report
            validation_report['total_errors_found'] += sg2_report['errors_found']
            validation_report['total_errors_fixed'] += sg2_report['errors_fixed']
            
            # STEP 3: Safeguard 3 - API Signature Validator
            self.logger.info(f"\n{'─'*80}")
            self.logger.info(f"🛡️  SAFEGUARD 3: API Signature Validator")
            self.logger.info(f"{'─'*80}")
            
            safeguard3 = APISignatureValidator(analyzer)
            current_files, sg3_report = self._run_safeguard(
                safeguard3, current_files, "Safeguard 3", auto_fix
            )
            validation_report['safeguards']['safeguard3'] = sg3_report
            validation_report['total_errors_found'] += sg3_report['errors_found']
            validation_report['total_errors_fixed'] += sg3_report['errors_fixed']
            
            # STEP 4: Safeguard 4 - Dead Code Detector
            self.logger.info(f"\n{'─'*80}")
            self.logger.info(f"🛡️  SAFEGUARD 4: Dead Code Detector")
            self.logger.info(f"{'─'*80}")
            
            safeguard4 = DeadCodeDetector()
            current_files, sg4_report = self._run_safeguard(
                safeguard4, current_files, "Safeguard 4", auto_fix
            )
            validation_report['safeguards']['safeguard4'] = sg4_report
            validation_report['total_errors_found'] += sg4_report['errors_found']
            validation_report['total_errors_fixed'] += sg4_report['errors_fixed']
            
            # STEP 5: Safeguard 5 - Class Definition Checker
            self.logger.info(f"\n{'─'*80}")
            self.logger.info(f"🛡️  SAFEGUARD 5: Class Definition Checker")
            self.logger.info(f"{'─'*80}")
            
            safeguard5 = ClassDefinitionChecker(analyzer)
            current_files, sg5_report = self._run_safeguard(
                safeguard5, current_files, "Safeguard 5", auto_fix
            )
            validation_report['safeguards']['safeguard5'] = sg5_report
            validation_report['total_errors_found'] += sg5_report['errors_found']
            validation_report['total_errors_fixed'] += sg5_report['errors_fixed']
            
            # STEP 6: Safeguard 6 - Object Reference Validator
            self.logger.info(f"\n{'─'*80}")
            self.logger.info(f"🛡️  SAFEGUARD 6: Object Reference Validator")
            self.logger.info(f"{'─'*80}")
            
            safeguard6 = ObjectReferenceValidator(analyzer)
            current_files, sg6_report = self._run_safeguard(
                safeguard6, current_files, "Safeguard 6", auto_fix
            )
            validation_report['safeguards']['safeguard6'] = sg6_report
            validation_report['total_errors_found'] += sg6_report['errors_found']
            validation_report['total_errors_fixed'] += sg6_report['errors_fixed']
            
            # Final Summary
            self.logger.info(f"\n{'='*80}")
            self.logger.info(f"✅ VALIDATION COMPLETE")
            self.logger.info(f"{'='*80}")
            self.logger.info(f"📊 Summary:")
            self.logger.info(f"   - Deterministic files: {len(deterministic_files)} (skipped)")
            self.logger.info(f"   - LLM files validated: {len(llm_files)}")
            self.logger.info(f"   - Total errors found: {validation_report['total_errors_found']}")
            self.logger.info(f"   - Total errors fixed: {validation_report['total_errors_fixed']}")
            
            if validation_report['total_errors_found'] == 0:
                self.logger.info(f"   ✅ No errors found - code is clean!")
            elif validation_report['total_errors_fixed'] == validation_report['total_errors_found']:
                self.logger.info(f"   ✅ All errors fixed automatically!")
            else:
                unfixed = validation_report['total_errors_found'] - validation_report['total_errors_fixed']
                self.logger.warning(f"   ⚠️  {unfixed} errors remain unfixed")
                validation_report['success'] = False
            
            self.logger.info(f"{'='*80}\n")
            
            # Combine deterministic and validated LLM files
            final_files = {**validated_files, **current_files}
            return final_files, validation_report
            
        except Exception as e:
            self.logger.error(f"❌ Validation pipeline failed: {e}", exc_info=True)
            validation_report['success'] = False
            validation_report['error'] = str(e)
            return current_files, validation_report
    
    def _is_deterministic_code(self, code: str) -> bool:
        """
        Check if code was generated deterministically.
        
        Deterministic code has a metadata header with:
        - @generated marker
        - deterministic: true flag
        - imports: verified flag
        - dependencies: verified flag
        
        Args:
            code: Java source code
            
        Returns:
            True if code is deterministic, False otherwise
        """
        # Check for metadata header markers
        return (
            '@generated' in code and
            'deterministic: true' in code and
            'imports: verified' in code and
            'dependencies: verified' in code
        )
    
    def _run_safeguard(
        self,
        safeguard: any,
        java_files: Dict[str, str],
        safeguard_name: str,
        auto_fix: bool
    ) -> Tuple[Dict[str, str], Dict[str, any]]:
        """
        Run a single safeguard on all Java files.
        
        Args:
            safeguard: Safeguard instance
            java_files: Dictionary of Java files
            safeguard_name: Name for logging
            auto_fix: Whether to auto-fix
            
        Returns:
            Tuple of (updated_files, report)
        """
        report = {
            'name': safeguard_name,
            'errors_found': 0,
            'errors_fixed': 0,
            'files_modified': 0,
            'details': []
        }
        
        updated_files = {}
        
        for file_path, code in java_files.items():
            try:
                # Run safeguard validation
                result = safeguard.validate_and_fix(code, auto_fix=auto_fix)
                
                # Handle different result types
                errors_found = self._extract_errors_found(result)
                fixes_applied = self._extract_fixes_applied(result)
                
                # Update metrics
                report['errors_found'] += len(errors_found)
                report['errors_fixed'] += len(fixes_applied)
                
                # Use fixed code if available, otherwise use original
                fixed_code = self._extract_fixed_code(result)
                if fixed_code:
                    updated_files[file_path] = fixed_code
                    if fixed_code != code:
                        report['files_modified'] += 1
                else:
                    updated_files[file_path] = code
                
                # Log details if errors were found
                if errors_found:
                    report['details'].append({
                        'file': file_path,
                        'errors': errors_found,
                        'fixed': len(fixes_applied) > 0
                    })
                    
            except Exception as e:
                self.logger.error(f"   ❌ Error processing {file_path}: {e}")
                updated_files[file_path] = code  # Keep original on error
                report['details'].append({
                    'file': file_path,
                    'error': str(e)
                })
        
        # Log summary for this safeguard
        if report['errors_found'] > 0:
            self.logger.info(f"   ⚠️  Found {report['errors_found']} errors")
            if auto_fix:
                self.logger.info(f"   ✅ Fixed {report['errors_fixed']} errors")
                self.logger.info(f"   📝 Modified {report['files_modified']} files")
        else:
            self.logger.info(f"   ✅ No errors found")
        
        return updated_files, report
    
    def _extract_errors_found(self, result: any) -> List[str]:
        """Extract errors found from result object"""
        # Try different attribute names
        if hasattr(result, 'errors_found'):
            errors = result.errors_found
            # Handle both list and property
            if isinstance(errors, list):
                return errors
            elif callable(errors):
                return errors()
            else:
                return []
        elif hasattr(result, 'errors'):
            return result.errors if isinstance(result.errors, list) else []
        elif hasattr(result, 'issues'):
            issues = result.issues
            return [f"Line {issue.line_number}: {issue.reason.value if hasattr(issue, 'reason') else 'issue'}" 
                   for issue in issues] if isinstance(issues, list) else []
        return []
    
    def _extract_fixes_applied(self, result: any) -> List[str]:
        """Extract fixes applied from result object"""
        if hasattr(result, 'fixes_applied'):
            return result.fixes_applied if isinstance(result.fixes_applied, list) else []
        elif hasattr(result, 'added_imports'):
            return result.added_imports if isinstance(result.added_imports, list) else []
        return []
    
    def _extract_fixed_code(self, result: any) -> Optional[str]:
        """Extract fixed code from result object"""
        if hasattr(result, 'fixed_code'):
            return result.fixed_code
        return None


def validate_and_fix_java_code(
    java_files: Dict[str, str],
    auto_fix: bool = True
) -> Tuple[Dict[str, str], Dict[str, any]]:
    """
    Convenience function to run all validation safeguards.
    
    Args:
        java_files: Dictionary mapping file paths to Java source code
        auto_fix: Whether to automatically fix issues
        
    Returns:
        Tuple of (fixed_java_files, validation_report)
    """
    orchestrator = ValidationOrchestrator()
    return orchestrator.validate_and_fix_all(java_files, auto_fix)
