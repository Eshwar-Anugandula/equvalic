"""
Project Classifier Service

Classifies COBOL programs into architectural categories based on their IR.
"""
from typing import Dict, Any, List, Set, Optional
import re
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.batch.services.project_classifier")

class ProjectClassifier:
    """Classifies COBOL programs based on architectural characteristics."""
    
    # Classification Constants
    EXECUTION_ENVIRONMENTS = [
        "CICS", "Batch", "IMS DC", "IMS DB", "IMS BMP", "TSO", "Stored Procedures"
    ]
    
    DATA_ACCESS_METHODS = [
        "DB2", "VSAM", "QSAM", "IMS DB", "MQ"
    ]
    
    FUNCTIONAL_ROLES = [
        "Main Programs", "Subprograms", "Static Subprograms", "Dynamic Subprograms",
        "Table Access Programs", "Input/Output Programs", "Processing/Calculation Programs",
        "Report Programs", "Utility Programs", "Copy Members"
    ]
    
    PROGRAMMING_MODELS = [
        "Structured COBOL", "Legacy/Unstructured COBOL", "Object-Oriented COBOL"
    ]
    
    def classify_program(self, ir_data: Dict[str, Any], file_path: Optional[str] = None) -> Dict[str, Any]:
        """
        Classify a single program based on its IR.
        
        Args:
            ir_data: The Intermediate Representation of the program.
            file_path: Optional file path for additional context (e.g., extensions).
            
        Returns:
            Dictionary containing classification results.
        """
        program_name = ir_data.get('program_name', 'UNKNOWN')
        
        # 1. Determine Execution Environment
        execution_envs = self._determine_execution_environment(ir_data)
        
        # 2. Determine Data Access Types
        data_access = self._determine_data_access(ir_data)
        
        # 3. Determine Functional Role
        functional_role = self._determine_functional_role(ir_data, file_path)
        
        # 4. Determine Programming Model
        programming_model = self._determine_programming_model(ir_data)
        
        # 5. Determine Hybrids
        hybrids = self._determine_hybrids(execution_envs, data_access)
        
        return {
            "execution_environment": execution_envs,
            "data_access": data_access,
            "functional_role": functional_role,
            "programming_model": programming_model,
            "hybrid": hybrids
        }
        
    def _determine_execution_environment(self, ir_data: Dict[str, Any]) -> List[str]:
        envs = set()
        
        # Check for CICS
        if self._has_cics_usage(ir_data):
            envs.add("CICS")
            
        # Check for IMS
        ims_type = self._check_ims_usage(ir_data)
        if ims_type:
            envs.add(ims_type)
            
        # Check for Stored Procedures (Heuristic: LINKAGE SECTION + SQL types often implies this, 
        # but for now, we'll look for specific patterns if possible. 
        # Falling back to explicit checks or SQL usage in Linkage)
        if self._is_stored_procedure(ir_data):
            envs.add("Stored Procedures")
            
        # Default to Batch if no online/interactive environment detected
        if not envs:
            envs.add("Batch")
            
        return list(envs)
        
    def _determine_data_access(self, ir_data: Dict[str, Any]) -> List[str]:
        access_methods = set()
        
        # Check for DB2 (actual SQL only; exclude CICS commands)
        if self._has_db2_sql_usage(ir_data):
            access_methods.add("DB2")
        
        # Check for CICS file ops (READ/WRITE) - treat as VSAM
        if self._has_cics_file_usage(ir_data):
            access_methods.add("VSAM")
            
        # Check for MQ
        if self._has_mq_usage(ir_data):
            access_methods.add("MQ")
            
        # Check for VSAM/QSAM based on File Control
        io_files = ir_data.get('io', {}).get('files', [])
        for file_def in io_files:
            organization = file_def.get('organization', '').upper()
            if 'INDEXED' in organization or 'RELATIVE' in organization:
                access_methods.add("VSAM")
            elif 'SEQUENTIAL' in organization:
                # Could be QSAM or VSAM ESDS, typically treated as QSAM for sequential flat files
                access_methods.add("QSAM")
        
        # Check for IMS DB (DLI calls)
        if self._has_ims_db_usage(ir_data):
            access_methods.add("IMS DB")
            
        return list(access_methods)
        
    def _determine_functional_role(self, ir_data: Dict[str, Any], file_path: Optional[str]) -> str:
        # Check for Copy Members (based on IR structure or lack of Division headers usually)
        # However, the IR usually represents a compiled program unit. 
        # If it's pure data with no procedure, it might be a copybook.
        control_flow = ir_data.get('control_flow', {})
        paragraphs = control_flow.get('paragraphs', [])
        
        if not paragraphs:
            return "Copy Members"

        # RCA #7: CICS programs (DFHCOMMAREA etc.) are entry points, not Subprograms
        if self._has_cics_usage(ir_data):
            return "Main Programs"

        # Check if Subprogram (Has LINKAGE SECTION + PROCEDURE DIVISION USING)
        linkage_params = self._get_linkage_section_params(ir_data)
        if linkage_params:
            # Further refinement: Static vs Dynamic is hard to tell from the *callee* alone,
            # usually determined by the *caller*. But we can classify the program itself as a Subprogram.
            # We will default to "Subprograms" if it takes parameters.
            return "Subprograms"
        
        # Check for Report Programs (Report Section)
        for record in ir_data.get('data_model', {}).get('records', []):
            if record.get('section') == 'REPORT_SECTION':
                return "Report Programs"
                
        # Main Program is the default for a runnable program with no parameters
        return "Main Programs"
        
    def _determine_programming_model(self, ir_data: Dict[str, Any]) -> str:
        # Check for Object Oriented features
        # (This would need specific IR support for CLASS-ID, which standard COBOL IR might not have explicitly if not parsed)
        # Assuming standard COBOL for now. 
        
        # Check usage of GO TO (Unstructured/Legacy)
        if self._has_goto_usage(ir_data):
            return "Legacy/Unstructured COBOL"
            
        return "Structured COBOL"
        
    def _determine_hybrids(self, envs: List[str], data_access: List[str]) -> List[str]:
        hybrids = []
        
        if "CICS" in envs and "DB2" in data_access:
            hybrids.append("CICS-DB2")
        if "Batch" in envs and "DB2" in data_access:
            hybrids.append("Batch-DB2")
        if "CICS" in envs and "MQ" in data_access:
            hybrids.append("CICS-MQ")
        if any("IMS" in e for e in envs) or "IMS DB" in data_access:
             if "DB2" in data_access:
                 hybrids.append("IMS-DB2")
        if "CICS" in envs and "VSAM" in data_access:
            hybrids.append("CICS-VSAM")
        if "Batch" in envs and "VSAM" in data_access:
            hybrids.append("Batch-VSAM")
            
        return hybrids

    # --- Helpers ---

    def _has_cics_usage(self, ir_data: Dict[str, Any]) -> bool:
        # Check authoritative sources first (set by ir_enricher after SQL/CICS enrichment)
        if ir_data.get('uses_cics'):
            return True
        dialects = ir_data.get('metadata', {}).get('dialects', {})
        cics = dialects.get('cics', {})
        if cics and (cics.get('commands') or cics.get('link_programs')):
            return True
        # Check external references
        for ref in ir_data.get('external_references', []):
            if ref.get('type') == 'CICS_COMMAND':
                return True
        # Scan statements for 'EXEC CICS' (raw_text or original_sql for enriched SQL stype)
        if self._scan_statements_for_pattern(ir_data, r'EXEC\s+CICS'):
            return True
        return False

    def _check_ims_usage(self, ir_data: Dict[str, Any]) -> Optional[str]:
        # Check for CBLTDLI or PLITDLI calls
        if self._has_call_target(ir_data, ['CBLTDLI', 'PLITDLI', 'ASMTDLI']):
            # Is it DB or DC? Hard to tell without analyzing the call arguments (PCB).
            # For now, return Generic IMS, or heuristic check for IO PCB.
            return "IMS BMP" # Common hybrid
            
        return None

    def _has_ims_db_usage(self, ir_data: Dict[str, Any]) -> bool:
        # Check for EXEC DLI
        if self._scan_statements_for_pattern(ir_data, r'EXEC\s+DLI'):
            return True
        # Check for CBLTDLI calls (implies DB or DC, often DB)
        if self._has_call_target(ir_data, ['CBLTDLI', 'PLITDLI']):
            return True
        return False

    def _is_stored_procedure(self, ir_data: Dict[str, Any]) -> bool:
        # Check for detecting Stored Procedures
        # Often contain EXEC SQL and Linkage Section, but no specific keyword in code
        # unless identifying SQL stored procedure syntax.
        return False

    def _is_cics_only(self, sql_statements: Dict[str, Any]) -> bool:
        """True if sql_statements contains only CICS command types (no actual DB2 SQL)."""
        if not sql_statements or sql_statements.get('count', 0) == 0:
            return False
        types = sql_statements.get('types', [])
        if isinstance(types, dict):
            types = list(types.keys()) if types else []
        if not types:
            return False
        sql_types = {'SELECT', 'INSERT', 'UPDATE', 'DELETE', 'CONNECT', 'DISCONNECT',
                     'COMMIT', 'ROLLBACK', 'EXECUTE', 'DECLARE', 'OPEN', 'FETCH', 'CLOSE'}
        for t in types:
            tstr = (t or '').upper()
            if tstr.startswith('CICS_'):
                continue
            if tstr in sql_types or 'SQL' in tstr:
                return False
        return True

    def _has_db2_sql_usage(self, ir_data: Dict[str, Any]) -> bool:
        """True if program uses actual DB2 SQL (EXEC SQL). Excludes CICS-only programs."""
        metadata = ir_data.get('metadata', {})
        sql_statements = metadata.get('sql_statements', {})
        if sql_statements and sql_statements.get('count', 0) > 0:
            if self._is_cics_only(sql_statements):
                logger.debug("CICS-only: excluding from DB2")
                return False
            logger.debug(f"DB2 SQL detected: count={sql_statements.get('count')}")
            return True
        if self._scan_statements_for_pattern(ir_data, r'EXEC\s+SQL'):
            return True
        for ref in ir_data.get('external_references', []):
            if ref.get('type') == 'SQL_COMMAND':
                return True
        return False

    def _has_cics_file_usage(self, ir_data: Dict[str, Any]) -> bool:
        """True if program uses CICS file ops (READ, WRITE) - implies VSAM via CICS."""
        dialects = ir_data.get('metadata', {}).get('dialects', {})
        cics = dialects.get('cics', {})
        commands = cics.get('commands', [])
        file_ops = {'CICS_READ', 'CICS_WRITE', 'CICS_REWRITE', 'CICS_DELETE'}
        for cmd in commands:
            ctype = (cmd.get('type') or cmd.get('sql_type') or '').upper()
            if ctype in file_ops:
                return True
        return False

    def _has_sql_usage(self, ir_data: Dict[str, Any]) -> bool:
        """Legacy alias; prefer _has_db2_sql_usage for DB2 classification."""
        return self._has_db2_sql_usage(ir_data)

    def _has_mq_usage(self, ir_data: Dict[str, Any]) -> bool:
        # Check for calls starting with MQ
        return self._has_call_target_pattern(ir_data, r'^MQ[A-Z0-9]+$')

    def _has_goto_usage(self, ir_data: Dict[str, Any]) -> bool:
        return self._scan_statements_for_type(ir_data, 'GOTO')

    def _get_linkage_section_params(self, ir_data: Dict[str, Any]) -> List[Any]:
        # Check procedure interface
        procedure_div = ir_data.get('metadata', {}).get('procedure_interface')
        if procedure_div and 'using' in procedure_div:
            return procedure_div['using']
            
        # Fallback: Check records marked as LINKAGE (metadata.section or section)
        linkage_records = []
        for record in ir_data.get('data_model', {}).get('records', []):
            section = record.get('metadata', {}).get('section', '') or record.get('section', '')
            if section and 'LINKAGE' in str(section).upper():
                rec_name = record.get('name')
                if rec_name:
                    linkage_records.append(rec_name)
        return linkage_records

    def _scan_statements_for_pattern(self, ir_data: Dict[str, Any], pattern: str) -> bool:
        regex = re.compile(pattern, re.IGNORECASE)
        paragraphs = ir_data.get('control_flow', {}).get('paragraphs', [])
        for para in paragraphs:
            for stmt in para.get('statements', []):
                data = stmt.get('data', {})
                raw_text = data.get('raw_text', '')
                if raw_text and regex.search(raw_text):
                    return True
                # Enriched CICS/SQL: check original_sql when raw_text empty (stype=SQL)
                if stmt.get('stype') == 'SQL':
                    original_sql = data.get('original_sql', '')
                    if original_sql and regex.search(original_sql):
                        return True
        return False

    def _scan_statements_for_type(self, ir_data: Dict[str, Any], stype: str) -> bool:
        paragraphs = ir_data.get('control_flow', {}).get('paragraphs', [])
        for para in paragraphs:
            for stmt in para.get('statements', []):
                if stmt.get('stype') == stype:
                    return True
                
                # Check nested
                data = stmt.get('data', {})
                if 'then_statements' in data:
                     if self._scan_statement_list_for_type(data['then_statements'], stype): return True
                if 'else_statements' in data:
                     if self._scan_statement_list_for_type(data['else_statements'], stype): return True
        return False

    def _scan_statement_list_for_type(self, stmts: List[Dict], stype: str) -> bool:
        for stmt in stmts:
            if stmt.get('stype') == stype:
                return True
            # Recurse if needed (simplified here)
        return False

    def _has_call_target(self, ir_data: Dict[str, Any], target_names: List[str]) -> bool:
        targets = set(t.upper() for t in target_names)
        paragraphs = ir_data.get('control_flow', {}).get('paragraphs', [])
        for para in paragraphs:
            for stmt in para.get('statements', []):
                if stmt.get('stype') == 'CALL':
                    prog = stmt.get('data', {}).get('program', '').replace("'", "").replace('"', '').upper()
                    if prog in targets:
                        return True
        return False

    def _has_call_target_pattern(self, ir_data: Dict[str, Any], pattern: str) -> bool:
        regex = re.compile(pattern, re.IGNORECASE)
        paragraphs = ir_data.get('control_flow', {}).get('paragraphs', [])
        for para in paragraphs:
            for stmt in para.get('statements', []):
                if stmt.get('stype') == 'CALL':
                    prog = stmt.get('data', {}).get('program', '').replace("'", "").replace('"', '')
                    if regex.match(prog):
                        return True
        return False
