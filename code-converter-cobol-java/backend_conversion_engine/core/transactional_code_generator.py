"""
Transactional Code Generation
Provides atomic code generation with rollback on failure.

GAP #26 FIX: Implement transactional code generation to prevent partial output.
"""

from __future__ import annotations

import shutil
import tempfile
from typing import Dict, Any, Optional, List
from pathlib import Path
import logging
import time
from utils.path_utils import safe_mkdir, safe_open

logger = logging.getLogger(__name__)


class TransactionError(Exception):
    """Raised when a transaction fails"""
    pass


class CodeGenerationTransaction:
    """
    Manages transactional code generation.
    
    Workflow:
    1. Create temp directory
    2. Generate all files to temp directory
    3. Validate all files
    4. Atomic move to output directory
    5. Rollback on failure
    """
    
    def __init__(self, output_dir: Path, program_name: str):
        """
        Initialize transaction.
        
        Args:
            output_dir: Final output directory
            program_name: COBOL program name (for logging)
        """
        self.output_dir = Path(output_dir)
        self.program_name = program_name
        self.temp_dir: Optional[Path] = None
        self.committed = False
        self.start_time = time.time()
        
        # Transaction state
        self.files_generated: List[Path] = []
        self.validation_errors: List[str] = []
    
    def __enter__(self) -> 'CodeGenerationTransaction':
        """Enter transaction context"""
        # Create temp directory
        self.temp_dir = Path(tempfile.mkdtemp(prefix=f"codegen_{self.program_name}_"))
        logger.info(f"[TRANSACTION] Started for {self.program_name} in {self.temp_dir}")
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Exit transaction context with automatic rollback on error"""
        if exc_type is not None:
            # Exception occurred - rollback
            logger.error(f"[TRANSACTION] Exception occurred: {exc_val}")
            self.rollback()
            return False  # Re-raise exception
        
        if not self.committed:
            # Transaction not committed - rollback
            logger.warning(f"[TRANSACTION] Not committed - rolling back")
            self.rollback()
        
        return True
    
    def write_file(self, relative_path: str, content: str):
        """
        Write file to temp directory.
        
        Args:
            relative_path: Relative path from output root (e.g., "src/main/java/com/example/Service.java")
            content: File content
        """
        if not self.temp_dir:
            raise TransactionError("Transaction not started")
        
        # Create full path in temp directory
        file_path = self.temp_dir / relative_path
        
        # Create parent directories
        safe_mkdir(file_path.parent)
        
        # Write file
        try:
            with safe_open(file_path, 'w') as f:
                f.write(content)
            
            self.files_generated.append(file_path)
            logger.debug(f"[TRANSACTION] Wrote {relative_path}")
        
        except Exception as e:
            raise TransactionError(f"Failed to write {relative_path}: {e}") from e
    
    def validate_files(self) -> bool:
        """
        Validate all generated files.
        
        Returns:
            True if all files are valid
        """
        if not self.temp_dir:
            raise TransactionError("Transaction not started")
        
        logger.info(f"[TRANSACTION] Validating {len(self.files_generated)} files...")
        
        self.validation_errors = []
        
        for file_path in self.files_generated:
            # Check 1: File exists
            if not file_path.exists():
                self.validation_errors.append(f"File does not exist: {file_path}")
                continue
            
            # Check 2: File is not empty
            if file_path.stat().st_size == 0:
                self.validation_errors.append(f"File is empty: {file_path}")
                continue
            
            # Check 3: File is readable
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                # Check 4: Java files have basic structure
                if file_path.suffix == '.java':
                    if 'package ' not in content:
                        self.validation_errors.append(f"Java file missing package declaration: {file_path}")
                    
                    if 'class ' not in content and 'interface ' not in content and 'enum ' not in content:
                        self.validation_errors.append(f"Java file missing class/interface/enum: {file_path}")
            
            except Exception as e:
                self.validation_errors.append(f"Failed to read {file_path}: {e}")
        
        if self.validation_errors:
            logger.error(f"[TRANSACTION] Validation failed with {len(self.validation_errors)} error(s):")
            for error in self.validation_errors[:10]:  # Show first 10 errors
                logger.error(f"  - {error}")
            if len(self.validation_errors) > 10:
                logger.error(f"  ... and {len(self.validation_errors) - 10} more errors")
            return False
        
        logger.info(f"[TRANSACTION] Validation passed for all {len(self.files_generated)} files")
        return True
    
    def commit(self):
        """
        Commit transaction - atomically move files to output directory.
        
        Raises:
            TransactionError: If commit fails
        """
        if not self.temp_dir:
            raise TransactionError("Transaction not started")
        
        if self.committed:
            raise TransactionError("Transaction already committed")
        
        # Validate before commit
        if not self.validate_files():
            raise TransactionError(f"Validation failed with {len(self.validation_errors)} error(s)")
        
        logger.info(f"[TRANSACTION] Committing {len(self.files_generated)} files to {self.output_dir}...")
        
        try:
            # Create output directory if it doesn't exist
            safe_mkdir(self.output_dir)
            
            # Move files from temp to output
            for temp_file in self.files_generated:
                # Calculate relative path
                relative_path = temp_file.relative_to(self.temp_dir)
                output_file = self.output_dir / relative_path
                
                # Create parent directories
                safe_mkdir(output_file.parent)
                
                # Move file (atomic on same filesystem)
                shutil.move(str(temp_file), str(output_file))
                logger.debug(f"[TRANSACTION] Moved {relative_path}")
            
            self.committed = True
            elapsed = time.time() - self.start_time
            logger.info(
                f"[TRANSACTION] ✅ Committed successfully for {self.program_name} "
                f"({len(self.files_generated)} files in {elapsed:.2f}s)"
            )
        
        except Exception as e:
            logger.error(f"[TRANSACTION] Commit failed: {e}")
            raise TransactionError(f"Commit failed: {e}") from e
        
        finally:
            # Clean up temp directory
            self._cleanup_temp()
    
    def rollback(self):
        """Rollback transaction - delete temp directory"""
        if not self.temp_dir:
            return
        
        logger.warning(f"[TRANSACTION] Rolling back for {self.program_name}...")
        
        try:
            self._cleanup_temp()
            logger.warning(f"[TRANSACTION] ❌ Rolled back - no files written to {self.output_dir}")
        
        except Exception as e:
            logger.error(f"[TRANSACTION] Rollback cleanup failed: {e}")
    
    def _cleanup_temp(self):
        """Clean up temp directory"""
        if self.temp_dir and self.temp_dir.exists():
            try:
                shutil.rmtree(self.temp_dir)
                logger.debug(f"[TRANSACTION] Cleaned up temp directory: {self.temp_dir}")
            except Exception as e:
                logger.warning(f"[TRANSACTION] Failed to clean up temp directory: {e}")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get transaction statistics"""
        return {
            "program_name": self.program_name,
            "files_generated": len(self.files_generated),
            "committed": self.committed,
            "validation_errors": len(self.validation_errors),
            "elapsed_time": time.time() - self.start_time,
            "temp_dir": str(self.temp_dir) if self.temp_dir else None,
            "output_dir": str(self.output_dir)
        }


def generate_code_transactionally(
    output_dir: Path,
    program_name: str,
    files_to_generate: Dict[str, str]
) -> bool:
    """
    Generate code files transactionally.
    
    Args:
        output_dir: Final output directory
        program_name: COBOL program name
        files_to_generate: Dict of relative_path -> content
        
    Returns:
        True if generation succeeded, False otherwise
    """
    try:
        with CodeGenerationTransaction(output_dir, program_name) as txn:
            # Write all files to temp directory
            for relative_path, content in files_to_generate.items():
                txn.write_file(relative_path, content)
            
            # Commit transaction (validates and moves files)
            txn.commit()
            
            return True
    
    except TransactionError as e:
        logger.error(f"[TRANSACTION] Code generation failed: {e}")
        return False
    
    except Exception as e:
        logger.error(f"[TRANSACTION] Unexpected error: {e}")
        return False


class TransactionalCodeGenerator:
    """
    Wrapper for existing code generator to add transactional behavior.
    
    Usage:
        generator = TransactionalCodeGenerator(original_generator)
        success = generator.generate_with_transaction(...)
    """
    
    def __init__(self, wrapped_generator: Any):
        """
        Initialize transactional wrapper.
        
        Args:
            wrapped_generator: Original code generator instance
        """
        self.wrapped_generator = wrapped_generator
    
    def generate_with_transaction(
        self,
        ir_program: Dict[str, Any],
        blueprint: Dict[str, Any],
        program_summary: Dict[str, Any],
        output_dir: Path,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Generate code with transactional guarantees.
        
        Args:
            ir_program: IR program data
            blueprint: Blueprint data
            program_summary: Program summary
            output_dir: Output directory
            **kwargs: Additional arguments for generator
            
        Returns:
            Result dictionary with success status and file paths
        """
        program_name = ir_program.get("program_name", "UNKNOWN")
        
        try:
            with CodeGenerationTransaction(output_dir, program_name) as txn:
                # Call original generator
                generated_files = self.wrapped_generator.generate(
                    ir_program=ir_program,
                    blueprint=blueprint,
                    program_summary=program_summary,
                    **kwargs
                )
                
                # Write files to transaction
                for file_path, content in generated_files.items():
                    # Convert absolute path to relative if needed
                    if Path(file_path).is_absolute():
                        relative_path = Path(file_path).relative_to(output_dir)
                    else:
                        relative_path = file_path
                    
                    txn.write_file(str(relative_path), content)
                
                # Commit transaction
                txn.commit()
                
                # Return success result
                return {
                    "success": True,
                    "files": list(generated_files.keys()),
                    "stats": txn.get_stats()
                }
        
        except Exception as e:
            logger.error(f"[TRANSACTIONAL GENERATOR] Failed: {e}")
            return {
                "success": False,
                "error": str(e),
                "files": []
            }
