"""
Unit Tests for JCL Metadata Extractor - Phase 1 Fixes

Tests for:
- Bug 1: DISP without parentheses (DISP=SHR, DISP=OLD, DISP=MOD)
- Bug 2: Multi-line continuation handling
- Bug 3: JOB parameter continuation (CLASS, MSGCLASS, NOTIFY, etc.)
- Bug 8: DISP=MOD classification (covered by Bug 1 fix)

Date: 2026-02-13
"""
import pytest
from pathlib import Path
import sys

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from services.jcl_metadata_extractor import JCLMetadataExtractor


class TestBug1_DispWithoutParens:
    """Bug 1: DISP=SHR, DISP=OLD, DISP=MOD without parentheses"""
    
    def test_disp_shr_without_parens(self, tmp_path):
        """DISP=SHR should be recognized as INPUT"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//DD1      DD DSN=TEST.FILE,DISP=SHR
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert len(metadata["datasets"]) == 1
        assert metadata["datasets"][0]["dd_name"] == "DD1"
        assert metadata["datasets"][0]["dataset"] == "TEST.FILE"
        assert metadata["datasets"][0]["disposition"] == "INPUT"
    
    def test_disp_old_without_parens(self, tmp_path):
        """DISP=OLD should be recognized as INPUT"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//DD1      DD DSN=TEST.FILE,DISP=OLD
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["datasets"][0]["disposition"] == "INPUT"
    
    def test_disp_mod_without_parens(self, tmp_path):
        """Bug 8: DISP=MOD should be recognized as OUTPUT (append)"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//DD1      DD DSN=TEST.FILE,DISP=MOD
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["datasets"][0]["disposition"] == "OUTPUT"
    
    def test_disp_with_parens_still_works(self, tmp_path):
        """Ensure parenthesized DISP still works (no regression)"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//DD1      DD DSN=TEST.FILE,DISP=(NEW,CATLG,DELETE)
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["datasets"][0]["disposition"] == "OUTPUT"


class TestBug2_ContinuationLines:
    """Bug 2: Multi-line continuation handling"""
    
    def test_dd_continuation_disp(self, tmp_path):
        """Multi-line DD with DISP on continuation line"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//DD1      DD DSN=TEST.FILE,
//            DISP=(NEW,CATLG,DELETE)
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert len(metadata["datasets"]) == 1
        assert metadata["datasets"][0]["disposition"] == "OUTPUT"
    
    def test_dd_continuation_multiple_lines(self, tmp_path):
        """Multi-line DD with DISP, SPACE, DCB on continuation lines"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//RPTFILE  DD DSN=PROD.AUDIT.REPORT,
//            DISP=(NEW,CATLG,DELETE),
//            SPACE=(CYL,(10,5),RLSE),
//            DCB=(RECFM=FB,LRECL=132,BLKSIZE=0)
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["datasets"][0]["dd_name"] == "RPTFILE"
        assert metadata["datasets"][0]["disposition"] == "OUTPUT"
    
    def test_continuation_preserves_single_line_dds(self, tmp_path):
        """Ensure single-line DDs still work (no regression)"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//DD1      DD DSN=TEST.FILE1,DISP=SHR
//DD2      DD DSN=TEST.FILE2,DISP=OLD
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert len(metadata["datasets"]) == 2
        assert metadata["datasets"][0]["disposition"] == "INPUT"
        assert metadata["datasets"][1]["disposition"] == "INPUT"


class TestBug3_JobParameterContinuation:
    """Bug 3: JOB parameter continuation"""
    
    def test_job_params_on_continuation_line(self, tmp_path):
        """JOB continuation should capture CLASS, MSGCLASS"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST JOB',
//            CLASS=A,MSGCLASS=X,NOTIFY=&SYSUID
//STEP1    EXEC PGM=TESTPGM
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["job_name"] == "TESTJOB"
        assert metadata["job_class"] == "A"
        assert metadata["msg_class"] == "X"
        assert metadata["notify"] == "&SYSUID"
        assert metadata["job_description"] == "TEST JOB"
    
    def test_job_params_with_msglevel(self, tmp_path):
        """JOB params with MSGLEVEL=(1,1)"""
        jcl_content = """//RPTAUD00 JOB (ACCT#),'AUDIT REPORT',
//             CLASS=A,MSGCLASS=X,MSGLEVEL=(1,1)
//STEP01   EXEC PGM=RPTAUD00
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["job_name"] == "RPTAUD00"
        assert metadata["job_class"] == "A"
        assert metadata["msg_class"] == "X"
        assert metadata["msg_level"] == "1,1"
        assert metadata["job_description"] == "AUDIT REPORT"
    
    def test_job_single_line_still_works(self, tmp_path):
        """Single-line JOB statement still works (no regression)"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["job_name"] == "TESTJOB"
        assert metadata["job_description"] == "TEST"


class TestIntegration_RealJCLPatterns:
    """Integration tests using real JCL patterns from benchmark suite"""
    
    def test_rptaud_pattern(self, tmp_path):
        """Test RPTAUD.jcl pattern - lines 7-13"""
        jcl_content = """//RPTAUD00 JOB (ACCT#),'AUDIT REPORT',
//             CLASS=A,MSGCLASS=X,MSGLEVEL=(1,1)
//STEP01   EXEC PGM=RPTAUD00
//STEPLIB  DD   DSN=PROD.LOAD.LIBRARY,DISP=SHR
//AUDITLOG DD   DSN=PROD.AUDIT.LOG,DISP=SHR
//ERRLOG   DD   DSN=PROD.ERROR.LOG,DISP=SHR
//RPTFILE  DD   DSN=PROD.AUDIT.REPORT,
//             DISP=(NEW,CATLG,DELETE),
//             SPACE=(CYL,(10,5),RLSE),
//             DCB=(RECFM=FB,LRECL=132,BLKSIZE=0)
"""
        jcl_file = tmp_path / "RPTAUD.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        # Job info
        assert metadata["job_name"] == "RPTAUD00"
        assert metadata["job_class"] == "A"
        assert metadata["msg_class"] == "X"
        
        # Programs
        assert len(metadata["programs_called"]) == 1
        assert metadata["programs_called"][0]["program"] == "RPTAUD00"
        
        # Datasets - all should have correct disposition
        assert len(metadata["datasets"]) == 4
        assert metadata["datasets"][0]["disposition"] == "INPUT"  # STEPLIB
        assert metadata["datasets"][1]["disposition"] == "INPUT"  # AUDITLOG
        assert metadata["datasets"][2]["disposition"] == "INPUT"  # ERRLOG
        assert metadata["datasets"][3]["disposition"] == "OUTPUT"  # RPTFILE
    
    def test_portdel_pattern(self, tmp_path):
        """Test PORTDEL.jcl pattern - includes DISP=MOD"""
        jcl_content = """//PORTDEL   JOB (ACCT),'DELETE PORTFOLIO',
//          CLASS=A,MSGCLASS=X,NOTIFY=&SYSUID
//STEP1    EXEC PGM=PORTDEL
//STEPLIB   DD DSN=YOUR.LOADLIB,DISP=SHR
//PORTFILE  DD DSN=PORTFOLIO.MASTER.FILE,DISP=SHR
//DELEFILE  DD DSN=PORTFOLIO.DELETE.FILE,DISP=OLD
//AUDFILE   DD DSN=PORTFOLIO.AUDIT.FILE,DISP=MOD
"""
        jcl_file = tmp_path / "PORTDEL.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        # Job info
        assert metadata["job_name"] == "PORTDEL"
        assert metadata["notify"] == "&SYSUID"
        
        # Datasets - verify all dispositions
        assert len(metadata["datasets"]) == 4
        assert metadata["datasets"][0]["disposition"] == "INPUT"  # STEPLIB (SHR)
        assert metadata["datasets"][1]["disposition"] == "INPUT"  # PORTFILE (SHR)
        assert metadata["datasets"][2]["disposition"] == "INPUT"  # DELEFILE (OLD)
        assert metadata["datasets"][3]["disposition"] == "OUTPUT"  # AUDFILE (MOD)
    
    def test_tstgen_pattern(self, tmp_path):
        """Test TSTGEN.jcl pattern - multiple continuation DDs"""
        jcl_content = """//TSTGEN00 JOB (ACCT#),'TEST DATA GEN',
//             CLASS=A,MSGCLASS=X,MSGLEVEL=(1,1)
//STEP01   EXEC PGM=TSTGEN00
//STEPLIB  DD   DSN=TEST.LOAD.LIBRARY,DISP=SHR
//TSTCFG   DD   DSN=TEST.CONFIG.FILE,DISP=SHR
//PORTOUT  DD   DSN=TEST.PORTFOLIO.DATA,
//             DISP=(NEW,CATLG,DELETE),
//             SPACE=(CYL,(100,50),RLSE),
//             DCB=(RECFM=FB,LRECL=100,BLKSIZE=0)
//TRANOUT  DD   DSN=TEST.TRANSACTION.DATA,
//             DISP=(NEW,CATLG,DELETE),
//             SPACE=(CYL,(100,50),RLSE),
//             DCB=(RECFM=FB,LRECL=100,BLKSIZE=0)
"""
        jcl_file = tmp_path / "TSTGEN.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        # Job info
        assert metadata["job_name"] == "TSTGEN00"
        assert metadata["job_description"] == "TEST DATA GEN"
        
        # Datasets - verify continuation lines captured
        assert len(metadata["datasets"]) == 4
        assert metadata["datasets"][0]["disposition"] == "INPUT"  # STEPLIB
        assert metadata["datasets"][1]["disposition"] == "INPUT"  # TSTCFG
        assert metadata["datasets"][2]["disposition"] == "OUTPUT"  # PORTOUT
        assert metadata["datasets"][3]["disposition"] == "OUTPUT"  # TRANOUT


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
