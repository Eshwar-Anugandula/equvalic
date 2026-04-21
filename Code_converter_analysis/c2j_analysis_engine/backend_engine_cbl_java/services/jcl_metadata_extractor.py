"""
JCL Metadata Extractor

Extracts metadata from JCL files using regex patterns.
No parsing required - simple pattern matching.
"""
from pathlib import Path
from typing import Dict, List, Any
import re
from utils.system_logging import SystemLogger

logger = SystemLogger("services.jcl_metadata_extractor")


class JCLMetadataExtractor:
    """Extract metadata from JCL files"""
    
    def __init__(self):
        self.logger = logger
    
    def extract_metadata(self, jcl_file: Path) -> Dict[str, Any]:
        """
        Extract metadata from JCL file.
        
        Args:
            jcl_file: Path to JCL file
            
        Returns:
            Dictionary with extracted metadata
        """
        try:
            self.logger.info(f"Extracting metadata from {jcl_file.name}")
            
            # Read JCL content
            content = jcl_file.read_text(encoding='utf-8', errors='ignore')
            
            # PHASE 1 FIX - Bug 2: Join continuation lines FIRST before all extraction
            content = self._join_continuations(content)
            
            # Extract components
            job_info = self._extract_job_info(content)
            programs = self._extract_program_calls(content)
            datasets = self._extract_datasets(content)
            procedures = self._extract_procedure_calls(content)
            data_flow = self._detect_data_flow(programs, datasets)
            
            # PHASE 3 FIX - Extract inline DDs, SYSOUT DDs, and utility commands
            inline_dds = self._extract_inline_dds(content)
            sysout_dds = self._extract_sysout_dds(content)
            
            # Parse IDCAMS commands if present
            idcams_commands = []
            vsam_definition = None
            tso_programs: List[tuple] = []  # (program_name, step_name)
            for inline_dd in inline_dds:
                dd_name = inline_dd.get("dd_name", "")
                if dd_name == "SYSIN" and inline_dd.get("data"):
                    idcams_commands = self._parse_idcams_commands(inline_dd["data"])
                    # Check if this is a VSAM DEFINE
                    if any(cmd.get("command") == "DEFINE CLUSTER" for cmd in idcams_commands):
                        vsam_definition = self._parse_vsam_define(inline_dd["data"])
                # Issue 9: TSO steps (IKJEFT01, IKJEFT1A) - parse SYSIN/SYSTSIN for DSN RUN PROGRAM
                if dd_name in ("SYSIN", "SYSTSIN") and inline_dd.get("data"):
                    has_tso = any(
                        p.get("program", "").upper() in ("IKJEFT01", "IKJEFT1A")
                        for p in programs
                    )
                    if has_tso:
                        step_name = inline_dd.get("step") or "TSO_DSN"  # RCA #4: use actual step
                        for prog in self._parse_tso_dsn_programs(inline_dd["data"]):
                            tso_programs.append((prog, step_name))
            
            # Issue 9: Add TSO-resolved programs to programs_called
            if tso_programs:
                order_offset = len(programs) + 1
                seen = set()
                for i, (prog, step_name) in enumerate(tso_programs):
                    if prog not in seen:
                        seen.add(prog)
                        programs.append({
                            "step": step_name,  # RCA #4: STEP010, STEP020, etc.
                            "program": prog,
                            "order": order_offset + len(seen) - 1,
                            "source": "TSO_SYSIN",
                        })
            
            metadata = {
                "jcl_name": jcl_file.stem,
                "file_name": jcl_file.name,
                "file_type": "jcl",
                **job_info,  # Merge job info (job_name, job_class, msg_class, etc.)
                "programs_called": programs,
                "datasets": datasets,
                "procedures": procedures,
                "data_flow": data_flow,
                # RCA-3: step_count = program invocations (PGM= + TSO DSN RUN PROGRAM). May exceed EXEC step count.
                "step_count": len(programs),
                "dataset_count": len(datasets)
            }
            
            # Add Phase 3 metadata if present
            if inline_dds:
                metadata["inline_dd"] = inline_dds
            if sysout_dds:
                metadata["sysout_dds"] = sysout_dds
            if idcams_commands:
                metadata["idcams_commands"] = idcams_commands
            if vsam_definition:
                metadata["vsam_definition"] = vsam_definition
            
            self.logger.info(f"Extracted metadata: {len(programs)} programs, "
                           f"{len(datasets)} datasets")
            
            return metadata
            
        except Exception as e:
            self.logger.error(f"Error extracting metadata from {jcl_file}: {e}")
            return {
                "jcl_name": jcl_file.stem,
                "file_type": "jcl",
                "error": str(e)
            }
    
    def _join_continuations(self, content: str) -> str:
        """
        Join JCL continuation lines into single logical statements.
        
        JCL continuation rules:
        - Line starting with // followed by spaces (col 3+) continues previous
        - Continues until next line starting with // + non-space
        
        PHASE 1 FIX - Bug 2: Multi-line continuation handling
        """
        lines = content.split('\n')
        joined = []
        
        for line in lines:
            # Check if this is a continuation line
            # Pattern: //       (// followed by spaces, not a new statement)
            if (line.startswith('//') and 
                len(line) > 2 and 
                line[2] == ' ' and 
                joined and
                not line.strip().startswith('//*')):  # Not a comment
                # Append to previous line (strip leading // and spaces)
                joined[-1] += ' ' + line[2:].strip()
            else:
                # New statement or comment
                joined.append(line)
        
        return '\n'.join(joined)
    
    def _extract_job_info(self, content: str) -> Dict[str, str]:
        """
        Extract job name and parameters from JOB statement.
        
        PHASE 1 FIX - Bug 3: JOB parameter continuation
        After continuation joining, JOB statement is on one line.
        """
        # After continuation joining, JOB statement is on one line
        job_pattern = r'^//(\w+)\s+JOB\s+(.+?)(?=\n//|\Z)'
        match = re.search(job_pattern, content, re.IGNORECASE | re.MULTILINE | re.DOTALL)
        
        if not match:
            return {"job_name": "UNKNOWN"}
        
        job_name = match.group(1)
        job_params = match.group(2)
        
        # Parse parameters
        result = {"job_name": job_name}
        
        # Extract CLASS
        class_match = re.search(r'CLASS=(\w+)', job_params, re.IGNORECASE)
        if class_match:
            result["job_class"] = class_match.group(1)
        
        # Extract MSGCLASS
        msgclass_match = re.search(r'MSGCLASS=(\w+)', job_params, re.IGNORECASE)
        if msgclass_match:
            result["msg_class"] = msgclass_match.group(1)
        
        # Extract MSGLEVEL
        msglevel_match = re.search(r'MSGLEVEL=\(([^)]+)\)', job_params, re.IGNORECASE)
        if msglevel_match:
            result["msg_level"] = msglevel_match.group(1)
        
        # Extract NOTIFY
        notify_match = re.search(r'NOTIFY=([^\s,]+)', job_params, re.IGNORECASE)
        if notify_match:
            result["notify"] = notify_match.group(1)
        
        # Extract job description (text in quotes)
        desc_match = re.search(r"'([^']+)'", job_params)
        if desc_match:
            result["job_description"] = desc_match.group(1)
        
        return result
    
    def _extract_program_calls(self, content: str) -> List[Dict[str, str]]:
        """
        Extract EXEC PGM= statements.
        
        Pattern: //STEPNAME  EXEC PGM=PROGRAMNAME
        """
        programs = []
        
        # Pattern: //STEP  EXEC PGM=PROGRAM
        pattern = r'//(\w+)\s+EXEC\s+PGM=(\w+)'
        matches = re.findall(pattern, content, re.IGNORECASE)
        
        for step_name, program_name in matches:
            programs.append({
                "step": step_name,
                "program": program_name,
                "order": len(programs) + 1
            })
        
        return programs
    
    def _extract_datasets(self, content: str) -> List[Dict[str, Any]]:
        """
        Extract DD DSN= statements.
        
        Pattern: //DDNAME  DD DSN=DATASET.NAME
        
        PHASE 1 FIX - Bug 1: Handle DISP with and without parentheses
        """
        datasets = []
        
        # Pattern: //DD  DD DSN=DATASET
        pattern = r'//(\w+)\s+DD\s+DSN=([^,\s]+)'
        matches = re.findall(pattern, content, re.IGNORECASE)
        
        for dd_name, dsn in matches:
            # Determine disposition using improved method
            disposition = self._extract_disposition(content, dd_name)
            
            datasets.append({
                "dd_name": dd_name,
                "dataset": dsn,
                "disposition": disposition
            })
        
        return datasets
    
    def _extract_disposition(self, content: str, dd_name: str) -> str:
        """
        Extract disposition - handles both DISP=SHR and DISP=(NEW,CATLG).
        
        PHASE 1 FIX - Bug 1: Non-parenthesized DISP
        PHASE 1 FIX - Bug 8: DISP=MOD classification
        """
        # Try parenthesized first: DISP=(NEW,CATLG,DELETE)
        paren_pattern = rf'//{dd_name}\s+DD\s+.*DISP=\(([^)]+)\)'
        match = re.search(paren_pattern, content, re.IGNORECASE)
        
        if match:
            disp_value = match.group(1)
        else:
            # Try non-parenthesized: DISP=SHR or DISP=OLD or DISP=MOD
            simple_pattern = rf'//{dd_name}\s+DD\s+.*DISP=(\w+)'
            match = re.search(simple_pattern, content, re.IGNORECASE)
            if match:
                disp_value = match.group(1)
            else:
                return "UNKNOWN"
        
        # Classify disposition
        disp_upper = disp_value.upper()
        
        # NEW or MOD → OUTPUT
        if "NEW" in disp_upper or "MOD" in disp_upper:
            return "OUTPUT"
        # SHR or OLD → INPUT
        elif "SHR" in disp_upper or "OLD" in disp_upper:
            return "INPUT"
        else:
            return "UNKNOWN"
    
    def _extract_procedure_calls(self, content: str) -> List[Dict[str, str]]:
        """
        Extract EXEC PROC= statements.
        
        Pattern: //STEP  EXEC PROC=PROCNAME
        """
        procedures = []
        
        # Pattern: //STEP  EXEC PROC=PROCEDURE
        pattern = r'//(\w+)\s+EXEC\s+(?:PROC=)?(\w+)(?:\s|,|$)'
        matches = re.findall(pattern, content, re.IGNORECASE)
        
        for step_name, proc_name in matches:
            # Skip if it's a PGM= (already captured)
            if proc_name.upper() != "PGM":
                procedures.append({
                    "step": step_name,
                    "procedure": proc_name
                })
        
        return procedures
    
    def _detect_data_flow(self, programs: List[Dict], 
                         datasets: List[Dict]) -> List[Dict[str, str]]:
        """
        Detect data flow between steps.
        
        Logic: If a dataset is OUTPUT in one step and INPUT in another,
               then data flows between those steps.
        """
        data_flow = []
        
        # Build dataset usage map by dataset name
        dataset_usage = {}
        for ds in datasets:
            dsn = ds['dataset']
            if dsn not in dataset_usage:
                dataset_usage[dsn] = {'producers': [], 'consumers': []}
            
            if ds['disposition'] == 'OUTPUT':
                dataset_usage[dsn]['producers'].append(ds['dd_name'])
            elif ds['disposition'] == 'INPUT':
                dataset_usage[dsn]['consumers'].append(ds['dd_name'])
        
        # Detect flow: producer → consumer for same dataset
        for dsn, usage in dataset_usage.items():
            if usage['producers'] and usage['consumers']:
                # Data flows from producer to consumer
                data_flow.append({
                    "dataset": dsn,
                    "flow_type": "DATA",
                    "producers": usage['producers'],
                    "consumers": usage['consumers']
                })
        
        return data_flow

    
    # ========================================================================
    # PHASE 3 METHODS: Utility JCL Support (Bugs 5, 6, 7, 9)
    # ========================================================================
    
    def _extract_inline_dds(self, content: str) -> List[Dict[str, Any]]:
        """
        Extract DD * (inline data) statements with parent EXEC step (RCA #4).
        Tracks current step so SYSTSIN/SYSIN can be associated with STEP010, STEP020, etc.
        """
        inline_dds = []
        lines = content.split('\n')
        current_step = None

        for i, line in enumerate(lines):
            stripped = line.strip()
            if not line.startswith('//') or line.startswith('//*'):
                continue
            # //STEP  EXEC PGM=...
            exec_match = re.match(r'^//(\w+)\s+EXEC\s+', line, re.IGNORECASE)
            if exec_match:
                current_step = exec_match.group(1)
                continue
            # //DDNAME   DD *
            dd_match = re.match(r'^//(\w+)\s+DD\s+\*', line, re.IGNORECASE)
            if dd_match:
                dd_name = dd_match.group(1)
                inline_data = []
                for j in range(i + 1, len(lines)):
                    ln = lines[j]
                    st = ln.strip()
                    if st == '/*':
                        break
                    if ln.startswith('//') and not ln.startswith('//*'):
                        break
                    if st and not st.startswith('//*'):
                        inline_data.append(st)
                inline_dds.append({
                    "dd_name": dd_name,
                    "type": "inline",
                    "data_lines": len(inline_data),
                    "data": inline_data,
                    "step": current_step,  # RCA #4: parent EXEC step
                })
        return inline_dds
    
    def _parse_tso_dsn_programs(self, inline_data: List[str]) -> List[str]:
        """
        Issue 9: Parse SYSIN/SYSTSIN for TSO DSN commands.
        Extracts program names from "RUN PROGRAM (name)" or "RUN PROGRAM(name)".
        Used when step uses IKJEFT01 or IKJEFT1A.
        """
        programs = []
        for line in inline_data:
            line_upper = line.upper().strip()
            # RUN PROGRAM (progname) or RUN PROGRAM(progname) or RUN PROGRAM progname
            match = re.search(
                r'RUN\s+PROGRAM\s*\(\s*([^)]+)\s*\)',
                line_upper,
                re.IGNORECASE
            )
            if match:
                prog = match.group(1).strip().strip("'\"").strip()
                if prog:
                    programs.append(prog)
        return programs

    def _parse_idcams_commands(self, inline_data: List[str]) -> List[Dict[str, Any]]:
        """
        Parse IDCAMS control statements.
        
        PHASE 3 FIX - Bug 6: IDCAMS commands
        """
        commands = []
        
        for line in inline_data:
            line_upper = line.upper().strip()
            
            # DELETE command
            if line_upper.startswith('DELETE'):
                match = re.search(r'DELETE\s+(\S+)', line_upper)
                if match:
                    commands.append({
                        "command": "DELETE",
                        "target": match.group(1),
                        "object_type": "CLUSTER" if "CLUSTER" in line_upper else "DATASET"
                    })
            
            # SET MAXCC
            elif line_upper.startswith('SET') and 'MAXCC' in line_upper:
                match = re.search(r'SET\s+MAXCC\s*=\s*(\d+)', line_upper)
                if match:
                    commands.append({
                        "command": "SET MAXCC",
                        "value": int(match.group(1))
                    })
            
            # DEFINE CLUSTER
            elif line_upper.startswith('DEFINE') and 'CLUSTER' in line_upper:
                commands.append({
                    "command": "DEFINE CLUSTER",
                    "type": "VSAM"
                })
            
            # REPRO (data copy)
            elif line_upper.startswith('REPRO'):
                commands.append({
                    "command": "REPRO",
                    "type": "DATA_COPY"
                })
            
            # LISTCAT (catalog listing)
            elif line_upper.startswith('LISTCAT'):
                commands.append({
                    "command": "LISTCAT",
                    "type": "CATALOG_LIST"
                })
        
        return commands
    
    def _parse_vsam_define(self, inline_data: List[str]) -> Dict[str, Any]:
        """
        Parse DEFINE CLUSTER parameters for VSAM metadata.
        
        PHASE 3 FIX - Bug 7: VSAM DEFINE CLUSTER metadata
        """
        # Join all lines (VSAM definitions span multiple lines with continuations)
        full_text = ' '.join(inline_data)
        
        vsam_metadata = {}
        
        # Extract NAME
        name_match = re.search(r'NAME\(([^)]+)\)', full_text, re.IGNORECASE)
        if name_match:
            vsam_metadata["dataset"] = name_match.group(1)
        
        # Extract VSAM type (check NONINDEXED before INDEXED to avoid false match)
        if 'NONINDEXED' in full_text.upper():
            vsam_metadata["vsam_type"] = "ESDS"  # Entry-Sequenced Data Set
        elif 'INDEXED' in full_text.upper():
            vsam_metadata["vsam_type"] = "KSDS"  # Key-Sequenced Data Set
        elif 'NUMBERED' in full_text.upper():
            vsam_metadata["vsam_type"] = "RRDS"  # Relative-Record Data Set
        
        # Extract RECORDSIZE
        recsize_match = re.search(r'RECORDSIZE\((\d+)\s+(\d+)\)', full_text, re.IGNORECASE)
        if recsize_match:
            vsam_metadata["record_size"] = {
                "average": int(recsize_match.group(1)),
                "maximum": int(recsize_match.group(2))
            }
        
        # Extract KEYS (for KSDS)
        keys_match = re.search(r'KEYS\((\d+)\s+(\d+)\)', full_text, re.IGNORECASE)
        if keys_match:
            vsam_metadata["keys"] = {
                "length": int(keys_match.group(1)),
                "offset": int(keys_match.group(2))
            }
        
        # Extract CYLINDERS
        cyl_match = re.search(r'CYLINDERS\((\d+)\s+(\d+)\)', full_text, re.IGNORECASE)
        if cyl_match:
            vsam_metadata["space"] = {
                "type": "CYLINDERS",
                "primary": int(cyl_match.group(1)),
                "secondary": int(cyl_match.group(2))
            }
        
        # Extract TRACKS (alternative to CYLINDERS)
        trk_match = re.search(r'TRACKS\((\d+)\s+(\d+)\)', full_text, re.IGNORECASE)
        if trk_match:
            vsam_metadata["space"] = {
                "type": "TRACKS",
                "primary": int(trk_match.group(1)),
                "secondary": int(trk_match.group(2))
            }
        
        # Extract FREESPACE
        free_match = re.search(r'FREESPACE\((\d+)\s+(\d+)\)', full_text, re.IGNORECASE)
        if free_match:
            vsam_metadata["freespace"] = {
                "ci_percent": int(free_match.group(1)),
                "ca_percent": int(free_match.group(2))
            }
        
        # Extract SHAREOPTIONS
        share_match = re.search(r'SHAREOPTIONS\((\d+)\s+(\d+)\)', full_text, re.IGNORECASE)
        if share_match:
            vsam_metadata["share_options"] = {
                "cross_region": int(share_match.group(1)),
                "cross_system": int(share_match.group(2))
            }
        
        return vsam_metadata
    
    def _extract_sysout_dds(self, content: str) -> List[Dict[str, Any]]:
        """
        Extract SYSOUT DDs (including those with DCB parameters).
        
        PHASE 3 FIX - Bug 9: SYSOUT with DCB
        """
        sysout_dds = []
        
        # Pattern: //DDNAME   DD SYSOUT=*
        # After continuation joining, DCB will be on same line
        pattern = r'//(\w+)\s+DD\s+SYSOUT=([^,\s]+)(.*)'
        
        for match in re.finditer(pattern, content, re.IGNORECASE):
            dd_name = match.group(1)
            sysout_class = match.group(2)
            rest = match.group(3)
            
            sysout_dd = {
                "dd_name": dd_name,
                "sysout_class": sysout_class
            }
            
            # Check for DCB parameters
            dcb_match = re.search(r'DCB=\(([^)]+)\)', rest, re.IGNORECASE)
            if dcb_match:
                dcb_params = dcb_match.group(1)
                sysout_dd["dcb"] = self._parse_dcb(dcb_params)
            
            sysout_dds.append(sysout_dd)
        
        return sysout_dds
    
    def _parse_dcb(self, dcb_params: str) -> Dict[str, Any]:
        """Parse DCB (Data Control Block) parameters"""
        dcb = {}
        
        # RECFM (Record Format)
        recfm_match = re.search(r'RECFM=(\w+)', dcb_params, re.IGNORECASE)
        if recfm_match:
            dcb["recfm"] = recfm_match.group(1)
        
        # LRECL (Logical Record Length)
        lrecl_match = re.search(r'LRECL=(\d+)', dcb_params, re.IGNORECASE)
        if lrecl_match:
            dcb["lrecl"] = int(lrecl_match.group(1))
        
        # BLKSIZE (Block Size)
        blksize_match = re.search(r'BLKSIZE=(\d+)', dcb_params, re.IGNORECASE)
        if blksize_match:
            dcb["blksize"] = int(blksize_match.group(1))
        
        return dcb
