"""
Test CICS Integration into Main Analysis Pipeline

Tests that CICS commands are properly extracted and included in IR.json
"""
import pytest
import json
from pathlib import Path
import sys

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.enhanced_ir_conversion import EnhancedCobolIrBuilder
from core.advanced_processors import CicsProcessor


class TestCICSIntegration:
    """Test CICS command extraction and integration"""
    
    def test_cics_processor_extracts_commands(self):
        """Test that CicsProcessor can extract CICS commands"""
        processor = CicsProcessor()
        
        # Mock EXEC CICS node
        mock_node = {
            "type": "execStatement",
            "text": "EXEC CICS SEND MAP('INQMAP') MAPSET('INQSET') END-EXEC",
            "startLine": 100
        }
        
        assert processor.can_process(mock_node)
        
        command = processor.process(mock_node)
        assert command is not None
        assert command.command_type.value == "SEND"
        assert len(command.parameters) >= 2
        
        # Check parameters
        param_dict = {p.name: p.value for p in command.parameters}
        assert "MAP" in param_dict
        assert param_dict["MAP"] == "INQMAP"
        assert "MAPSET" in param_dict
        assert param_dict["MAPSET"] == "INQSET"
    
    def test_handle_condition_extraction(self):
        """Test HANDLE CONDITION extraction for control flow"""
        processor = CicsProcessor()
        
        mock_node = {
            "type": "execStatement",
            "text": "EXEC CICS HANDLE CONDITION ERROR(ERR-RTN) MAPFAIL(MAP-FAIL-RTN) END-EXEC",
            "startLine": 50
        }
        
        command = processor.process(mock_node)
        assert command is not None
        
        # Check handle_conditions
        assert "ERROR" in command.handle_conditions
        assert command.handle_conditions["ERROR"] == "ERR-RTN"
        assert "MAPFAIL" in command.handle_conditions
        assert command.handle_conditions["MAPFAIL"] == "MAP-FAIL-RTN"
    
    def test_cics_link_extraction(self):
        """Test CICS LINK command extraction"""
        processor = CicsProcessor()
        
        mock_node = {
            "type": "execStatement",
            "text": "EXEC CICS LINK PROGRAM('INQPORT') COMMAREA(WS-COMM) LENGTH(100) END-EXEC",
            "startLine": 200
        }
        
        command = processor.process(mock_node)
        assert command is not None
        assert command.command_type.value == "LINK"
        assert command.resource_name == "INQPORT"
        
        param_dict = {p.name: p.value for p in command.parameters}
        assert param_dict["PROGRAM"] == "INQPORT"
        assert param_dict["COMMAREA"] == "WS-COMM"
        assert param_dict["LENGTH"] == "100"
    
    def test_enhanced_ir_builder_includes_cics(self):
        """Test that EnhancedCobolIrBuilder includes CICS metadata"""
        builder = EnhancedCobolIrBuilder()
        
        # Create minimal AST with CICS command
        mock_ast = {
            "type": "program",
            "programName": "TESTPROG",
            "children": [
                {
                    "type": "procedureDivision",
                    "children": [
                        {
                            "type": "execStatement",
                            "text": "EXEC CICS SEND MAP('TESTMAP') MAPSET('TESTSET') END-EXEC",
                            "startLine": 100
                        }
                    ]
                }
            ]
        }
        
        # Build IR
        enhanced_ir, dep_graph = builder.build(mock_ast)
        
        # Check that CICS IR is present
        assert enhanced_ir.cics_ir is not None
        assert len(enhanced_ir.cics_ir.commands) > 0
        assert enhanced_ir.uses_cics is True
        assert "CICS" in enhanced_ir.enterprise_patterns


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
