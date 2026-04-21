"""
File Discovery Service

Discovers and classifies COBOL files in a repository.
Includes BMS, CICS .csd, DDL (.sql), and template vs application tagging.
"""
from pathlib import Path
from typing import Dict, Any, List, Tuple
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.batch.services.file_discovery_service")

# Path segment tokens that indicate a program is a template (not production application)
DEFAULT_TEMPLATE_PATH_TOKENS = ('templates', 'template')
# Path segments that indicate a .sql file is DDL (not build script)
DDL_PATH_TOKENS = ('database', 'db2', 'ddl', 'sql', 'vsam')


class FileDiscoveryService:
    """Discovers and classifies COBOL files in repository."""

    # File extensions for classification
    PROGRAM_EXTENSIONS = {'.cob', '.cbl', '.cobol'}
    COPYBOOK_EXTENSIONS = {'.cpy', '.copy'}
    JCL_EXTENSIONS = {'.jcl', '.job'}
    BMS_EXTENSIONS = {'.bms'}
    CSD_EXTENSIONS = {'.csd'}
    DDL_EXTENSIONS = {'.sql'}

    # All recognized mainframe extensions in one set (for quick membership test)
    ALL_RECOGNIZED_EXTENSIONS = (
        PROGRAM_EXTENSIONS | COPYBOOK_EXTENSIONS | JCL_EXTENSIONS
        | BMS_EXTENSIONS | CSD_EXTENSIONS | DDL_EXTENSIONS
    )

    def __init__(
        self,
        template_path_tokens: Tuple[str, ...] = DEFAULT_TEMPLATE_PATH_TOKENS,
        ddl_path_tokens: Tuple[str, ...] = DDL_PATH_TOKENS,
    ):
        self.template_path_tokens = template_path_tokens
        self.ddl_path_tokens = ddl_path_tokens

    # ------------------------------------------------------------------
    # Content validation: reject files that have a mainframe extension
    # but don't actually contain mainframe source code.
    # ------------------------------------------------------------------

    @staticmethod
    def _is_valid_cobol_program(content: str) -> bool:
        """Quick check: does the content look like a COBOL program?"""
        upper = content.upper()
        # A real COBOL program must have at least one of these division markers
        return any(marker in upper for marker in (
            'IDENTIFICATION DIVISION', 'ID DIVISION',
            'PROCEDURE DIVISION', 'PROGRAM-ID',
        ))

    @staticmethod
    def _is_valid_copybook(content: str) -> bool:
        """Quick check: does the content look like a COBOL copybook?"""
        upper = content.upper()
        # Copybooks contain data definitions or COBOL statements
        return any(marker in upper for marker in (
            '01 ', '05 ', '77 ', '88 ',
            'PIC ', 'PICTURE ',
            'COPY ', 'EXEC ',
            'WORKING-STORAGE', 'LINKAGE SECTION',
            'IDENTIFICATION DIVISION', 'ID DIVISION',
            'PROCEDURE DIVISION',
        ))

    @staticmethod
    def _is_valid_jcl(content: str) -> bool:
        """Quick check: does the content look like JCL?"""
        # JCL lines start with // (job control) or /* (delimiter)
        for line in content.split('\n')[:20]:
            stripped = line.strip()
            if stripped.startswith('//') or stripped.startswith('/*'):
                return True
        return False

    @staticmethod
    def _is_valid_bms(content: str) -> bool:
        """Quick check: does the content look like a BMS map?"""
        upper = content.upper()
        return any(marker in upper for marker in (
            'DFHMSD', 'DFHMDI', 'DFHMDF', 'TYPE=MAP',
            'TYPE=DSECT', 'TYPE=SYSPARM',
        ))

    def _is_template_path(self, file_path: Path) -> bool:
        """True if any template token appears in the path parts."""
        parts_lower = [p.lower() for p in file_path.parts]
        return any(tok.lower() in parts_lower for tok in self.template_path_tokens)

    def _is_ddl_path(self, file_path: Path) -> bool:
        """True if path looks like DDL (e.g. database/, db2/, ddl/)."""
        parts_lower = [p.lower() for p in file_path.parts]
        return any(tok.lower() in parts_lower for tok in self.ddl_path_tokens)

    def discover_files(self, source_dir: Path) -> Dict[str, Any]:
        """
        Discover and classify COBOL files.

        Args:
            source_dir: Directory to scan (supports Windows long paths)

        Returns:
            {
                'success': bool,
                'files': {
                    'programs': List[Path],
                    'copybooks': List[Path],
                    'jcl': List[Path],
                    'bms': List[Path],
                    'cics_definitions': List[Path],
                    'ddl': List[Path]
                },
                'program_source_categories': Dict[str, str],  # stem -> 'template' | 'application'
                'empty_files': List[Dict],
                'total_files': int,
                'error': Optional[str]
            }
        """
        try:
            logger.info(f"Discovering files in: {source_dir}")

            if not source_dir.exists():
                return {
                    'success': False,
                    'error': f"Directory not found: {source_dir}"
                }

            programs: List[Path] = []
            copybooks: List[Path] = []
            jcl_files: List[Path] = []
            bms_files: List[Path] = []
            cics_definitions: List[Path] = []
            ddl_files: List[Path] = []
            empty_files: List[Dict[str, Any]] = []
            program_source_categories: Dict[str, str] = {}

            # Windows long-path support: use \\?\ prefix if path > 200 chars
            import sys
            scan_dir = source_dir
            if sys.platform == "win32" and len(str(source_dir)) > 200:
                scan_dir = Path("\\\\?\\" + str(source_dir.resolve()))

            for file_path in scan_dir.rglob('*'):
                if not file_path.is_file():
                    continue

                ext = file_path.suffix.lower()
                file_type = None

                if ext in self.PROGRAM_EXTENSIONS:
                    file_type = 'program'
                elif ext in self.COPYBOOK_EXTENSIONS:
                    file_type = 'copybook'
                elif ext in self.JCL_EXTENSIONS:
                    file_type = 'jcl'
                elif ext in self.BMS_EXTENSIONS:
                    file_type = 'bms'
                elif ext in self.CSD_EXTENSIONS:
                    file_type = 'cics_definitions'
                elif ext in self.DDL_EXTENSIONS and self._is_ddl_path(file_path):
                    file_type = 'ddl'
                elif ext in self.DDL_EXTENSIONS:
                    # .sql in non-DDL path (e.g. build scripts): skip or could add to a separate list
                    continue
                else:
                    continue

                if file_type in ('bms', 'cics_definitions', 'ddl'):
                    # No empty-file tracking for these; just collect
                    if file_type == 'bms':
                        bms_files.append(file_path)
                        logger.debug(f"Found BMS: {file_path.name}")
                    elif file_type == 'cics_definitions':
                        cics_definitions.append(file_path)
                        logger.debug(f"Found CICS definition: {file_path.name}")
                    else:
                        ddl_files.append(file_path)
                        logger.debug(f"Found DDL: {file_path.name}")
                    continue

                # Check if file is empty/placeholder (programs, copybooks, jcl)
                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore')
                    is_empty = len(content.strip()) == 0
                except Exception:
                    is_empty = True
                    content = ''

                if is_empty:
                    empty_files.append({
                        'name': file_path.stem,
                        'file': file_path.name,
                        'path': str(file_path),
                        'type': file_type,
                        'reason': 'empty_file',
                        'message': f'{file_path.name} is an empty or placeholder file (no source code)'
                    })
                    logger.warning(f"Empty {file_type}: {file_path.name}")
                    continue

                # Content validation: reject files that have a mainframe extension
                # but don't actually contain mainframe source code (e.g. README.cbl,
                # data files with .cpy extension, etc.).  This prevents wasting
                # expensive ANTLR parse time on non-COBOL content.
                is_valid_content = True
                if file_type == 'program':
                    is_valid_content = self._is_valid_cobol_program(content)
                elif file_type == 'copybook':
                    is_valid_content = self._is_valid_copybook(content)
                elif file_type == 'jcl':
                    is_valid_content = self._is_valid_jcl(content)

                if not is_valid_content:
                    empty_files.append({
                        'name': file_path.stem,
                        'file': file_path.name,
                        'path': str(file_path),
                        'type': file_type,
                        'reason': 'not_mainframe_source',
                        'message': f'{file_path.name} has a {ext} extension but does not contain valid {file_type} source code — skipped'
                    })
                    logger.warning(f"Skipped non-mainframe content: {file_path.name} (ext={ext}, type={file_type})")
                    continue

                if file_type == 'program':
                    programs.append(file_path)
                    category = 'template' if self._is_template_path(file_path) else 'application'
                    program_source_categories[file_path.stem] = category
                    logger.debug(f"Found program: {file_path.name} ({category})")
                elif file_type == 'copybook':
                    copybooks.append(file_path)
                    logger.debug(f"Found copybook: {file_path.name}")
                elif file_type == 'jcl':
                    jcl_files.append(file_path)
                    logger.debug(f"Found JCL: {file_path.name}")

            total_files = (
                len(programs) + len(copybooks) + len(jcl_files)
                + len(bms_files) + len(cics_definitions) + len(ddl_files)
                + len(empty_files)
            )

            # Separate empty vs skipped-content counts for logging
            empty_count = sum(1 for ef in empty_files if ef.get('reason') == 'empty_file')
            skipped_content_count = sum(1 for ef in empty_files if ef.get('reason') == 'not_mainframe_source')

            logger.info(
                f"Discovery complete: {len(programs)} programs, {len(copybooks)} copybooks, "
                f"{len(jcl_files)} JCL, {len(bms_files)} BMS, {len(cics_definitions)} CICS defs, "
                f"{len(ddl_files)} DDL"
                + (f", {empty_count} empty" if empty_count else "")
                + (f", {skipped_content_count} non-mainframe skipped" if skipped_content_count else "")
            )

            return {
                'success': True,
                'files': {
                    'programs': programs,
                    'copybooks': copybooks,
                    'jcl': jcl_files,
                    'bms': bms_files,
                    'cics_definitions': cics_definitions,
                    'ddl': ddl_files,
                },
                'program_source_categories': program_source_categories,
                'empty_files': empty_files,
                'total_files': total_files,
            }

        except Exception as e:
            logger.error(f"File discovery failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e)
            }
