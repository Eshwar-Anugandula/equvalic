"""
Unit Tests for JCL Metadata Extractor - Phase 3 Fixes

Tests for:
- Bug 5: DD * inline data
- Bug 6: IDCAMS commands (DELETE, SET MAXCC, DEFINE CLUSTER)
- Bug 7: VSAM DEFINE CLUSTER metadata
- Bug 9: SYSOUT with DCB parameters

Date: 2026-02-13
"""
import pytest
from pathlib import Path
import sys

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from services.jcl_metadata_extractor import JCLMetadataExtractor


class TestBug5_InlineData:
    """Bug 5: DD * (inline data delimiter)"""
    
    def test_dd_star_detected(self, tmp_path):
        """DD * should be recognized as inline data"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//SYSIN    DD *
  DELETE TEST.FILE CLUSTER
/*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert "inline_dd" in metadata
        assert len(metadata["inline_dd"]) == 1
        assert metadata["inline_dd"][0]["dd_name"] == "SYSIN"
        assert metadata["inline_dd"][0]["type"] == "inline"
        assert metadata["inline_dd"][0]["data_lines"] == 1
    
    def test_dd_star_multiple_lines(self, tmp_path):
        """DD * with multiple data lines"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//SYSIN    DD *
  DELETE TEST.FILE CLUSTER
  SET MAXCC = 0
  DEFINE CLUSTER (NAME(TEST.VSAM))
/*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["inline_dd"][0]["data_lines"] == 3
        assert len(metadata["inline_dd"][0]["data"]) == 3


class TestBug6_IdcamsCommands:
    """Bug 6: IDCAMS control statements"""
    
    def test_delete_command(self, tmp_path):
        """DELETE command should be parsed"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//SYSIN    DD *
  DELETE TEST.FILE CLUSTER
/*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert "idcams_commands" in metadata
        assert len(metadata["idcams_commands"]) == 1
        assert metadata["idcams_commands"][0]["command"] == "DELETE"
        assert metadata["idcams_commands"][0]["target"] == "TEST.FILE"
        assert metadata["idcams_commands"][0]["object_type"] == "CLUSTER"
    
    def test_set_maxcc_command(self, tmp_path):
        """SET MAXCC command should be parsed"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//SYSIN    DD *
  SET MAXCC = 0
/*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert len(metadata["idcams_commands"]) == 1
        assert metadata["idcams_commands"][0]["command"] == "SET MAXCC"
        assert metadata["idcams_commands"][0]["value"] == 0
    
    def test_define_cluster_command(self, tmp_path):
        """DEFINE CLUSTER command should be detected"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//SYSIN    DD *
  DEFINE CLUSTER (NAME(TEST.VSAM.FILE))
/*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert any(cmd["command"] == "DEFINE CLUSTER" for cmd in metadata["idcams_commands"])
    
    def test_multiple_commands(self, tmp_path):
        """Multiple IDCAMS commands should all be parsed"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//SYSIN    DD *
  DELETE PORTFOLIO.MASTER.FILE CLUSTER
  SET MAXCC = 0
  DEFINE CLUSTER (NAME(PORTFOLIO.MASTER.FILE))
/*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert len(metadata["idcams_commands"]) == 3
        assert metadata["idcams_commands"][0]["command"] == "DELETE"
        assert metadata["idcams_commands"][1]["command"] == "SET MAXCC"
        assert metadata["idcams_commands"][2]["command"] == "DEFINE CLUSTER"


class TestBug7_VsamDefine:
    """Bug 7: VSAM DEFINE CLUSTER metadata"""
    
    def test_vsam_basic_definition(self, tmp_path):
        """Basic VSAM DEFINE should extract dataset name and type"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//SYSIN    DD *
  DEFINE CLUSTER (NAME(TEST.VSAM.FILE) -
         INDEXED)
/*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert "vsam_definition" in metadata
        assert metadata["vsam_definition"]["dataset"] == "TEST.VSAM.FILE"
        assert metadata["vsam_definition"]["vsam_type"] == "KSDS"
    
    def test_vsam_full_definition(self, tmp_path):
        """Full VSAM DEFINE with all parameters"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//SYSIN    DD *
  DEFINE CLUSTER (NAME(PORTFOLIO.MASTER.FILE) -
         INDEXED -
         RECORDSIZE(200 200) -
         KEYS(18 0) -
         CYLINDERS(5 1) -
         FREESPACE(10 10) -
         SHAREOPTIONS(2 3))
/*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        vsam = metadata["vsam_definition"]
        assert vsam["dataset"] == "PORTFOLIO.MASTER.FILE"
        assert vsam["vsam_type"] == "KSDS"
        assert vsam["record_size"]["average"] == 200
        assert vsam["record_size"]["maximum"] == 200
        assert vsam["keys"]["length"] == 18
        assert vsam["keys"]["offset"] == 0
        assert vsam["space"]["type"] == "CYLINDERS"
        assert vsam["space"]["primary"] == 5
        assert vsam["space"]["secondary"] == 1
        assert vsam["freespace"]["ci_percent"] == 10
        assert vsam["freespace"]["ca_percent"] == 10
        assert vsam["share_options"]["cross_region"] == 2
        assert vsam["share_options"]["cross_system"] == 3
    
    def test_vsam_esds_type(self, tmp_path):
        """ESDS (Entry-Sequenced) VSAM type"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//SYSIN    DD *
  DEFINE CLUSTER (NAME(TEST.ESDS.FILE) -
         NONINDEXED -
         RECORDSIZE(100 100))
/*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["vsam_definition"]["vsam_type"] == "ESDS"


class TestBug9_SysoutWithDcb:
    """Bug 9: SYSOUT with DCB parameters"""
    
    def test_sysout_basic(self, tmp_path):
        """Basic SYSOUT=* should be captured"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//SYSOUT   DD SYSOUT=*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert "sysout_dds" in metadata
        assert len(metadata["sysout_dds"]) == 1
        assert metadata["sysout_dds"][0]["dd_name"] == "SYSOUT"
        assert metadata["sysout_dds"][0]["sysout_class"] == "*"
    
    def test_sysout_with_dcb(self, tmp_path):
        """SYSOUT with DCB parameters should capture format info"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//RPTFILE  DD SYSOUT=*,
//            DCB=(RECFM=FBA,LRECL=133,BLKSIZE=0)
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        sysout = [dd for dd in metadata["sysout_dds"] if dd["dd_name"] == "RPTFILE"][0]
        assert "dcb" in sysout
        assert sysout["dcb"]["recfm"] == "FBA"
        assert sysout["dcb"]["lrecl"] == 133
        assert sysout["dcb"]["blksize"] == 0
    
    def test_sysout_class_a(self, tmp_path):
        """SYSOUT=A (specific class)"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=TESTPGM
//SYSPRINT DD SYSOUT=A
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        assert metadata["sysout_dds"][0]["sysout_class"] == "A"


class TestIntegration_Phase3_RealJCL:
    """Integration tests using real JCL patterns"""
    
    def test_portdef_pattern(self, tmp_path):
        """Test PORTDEF.jcl pattern - full IDCAMS VSAM definition"""
        jcl_content = """//PORTDEF   JOB (ACCT),'DEFINE PORTFOLIO',
//          CLASS=A,MSGCLASS=X,NOTIFY=&SYSUID
//DEFVSAM   EXEC PGM=IDCAMS
//SYSPRINT  DD SYSOUT=*
//SYSIN     DD *
  DELETE PORTFOLIO.MASTER.FILE CLUSTER
  SET MAXCC = 0
  DEFINE CLUSTER (NAME(PORTFOLIO.MASTER.FILE) -
         INDEXED -
         RECORDSIZE(200 200) -
         KEYS(18 0) -
         CYLINDERS(5 1) -
         FREESPACE(10 10) -
         SHAREOPTIONS(2 3))
/*
"""
        jcl_file = tmp_path / "PORTDEF.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        # Job info
        assert metadata["job_name"] == "PORTDEF"
        assert metadata["job_class"] == "A"
        
        # Program
        assert len(metadata["programs_called"]) == 1
        assert metadata["programs_called"][0]["program"] == "IDCAMS"
        
        # Inline DD
        assert len(metadata["inline_dd"]) == 1
        assert metadata["inline_dd"][0]["dd_name"] == "SYSIN"
        
        # IDCAMS commands
        assert len(metadata["idcams_commands"]) == 3
        assert metadata["idcams_commands"][0]["command"] == "DELETE"
        assert metadata["idcams_commands"][0]["target"] == "PORTFOLIO.MASTER.FILE"
        assert metadata["idcams_commands"][1]["command"] == "SET MAXCC"
        assert metadata["idcams_commands"][1]["value"] == 0
        assert metadata["idcams_commands"][2]["command"] == "DEFINE CLUSTER"
        
        # VSAM definition
        assert metadata["vsam_definition"]["dataset"] == "PORTFOLIO.MASTER.FILE"
        assert metadata["vsam_definition"]["vsam_type"] == "KSDS"
        assert metadata["vsam_definition"]["record_size"]["maximum"] == 200
        assert metadata["vsam_definition"]["keys"]["length"] == 18
        assert metadata["vsam_definition"]["keys"]["offset"] == 0
        assert metadata["vsam_definition"]["space"]["primary"] == 5
        
        # SYSOUT
        assert len(metadata["sysout_dds"]) == 1
        assert metadata["sysout_dds"][0]["dd_name"] == "SYSPRINT"
    
    def test_mixed_dd_types(self, tmp_path):
        """Test JCL with DSN, inline, and SYSOUT DDs"""
        jcl_content = """//TESTJOB  JOB (ACCT),'TEST'
//STEP1    EXEC PGM=IDCAMS
//STEPLIB  DD DSN=PROD.LOAD.LIBRARY,DISP=SHR
//SYSIN    DD *
  DELETE TEST.FILE CLUSTER
/*
//SYSPRINT DD SYSOUT=*
"""
        jcl_file = tmp_path / "test.jcl"
        jcl_file.write_text(jcl_content)
        
        extractor = JCLMetadataExtractor()
        metadata = extractor.extract_metadata(jcl_file)
        
        # Should have all three types
        assert len(metadata["datasets"]) == 1  # STEPLIB
        assert len(metadata["inline_dd"]) == 1  # SYSIN
        assert len(metadata["sysout_dds"]) == 1  # SYSPRINT


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
