"""
IR Builder for Analysis Module

Wraps the existing IR conversion functionality with EXPLICIT ROUTING.
No magic detection - uses parser metadata to explicitly choose IR builder.
"""
import sys
from pathlib import Path
from typing import Dict, Any, Optional
import json

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
from config.config_loader import get_config
from core.antlr_ir_builder import AntlrIrBuilder
from core.ir_conversion import CobolIrBuilder
from core.enhanced_ir_conversion import EnhancedCobolIrBuilder
from ir_schema.version import IR_SCHEMA_VERSION
from core.dependency_graph_utils import (
    load_dependency_graph,
    prune_dependency_graph,
    save_dependency_graph,
)
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.analysis.core.ir_builder")


class IRBuilder:
    """IR Builder for Analysis Module - Uses EXPLICIT routing based on parser metadata"""
    
    def __init__(self):
        """Initialize IR builder"""
        self.logger = logger
    
    def build_from_ast(
        self,
        ast_path: Path,
        conversion_id: str,
        output_dir: Path,
        project_name: str
    ) -> Dict[str, Any]:
        """
        Build IR from AST using EXPLICIT routing.
        
        Args:
            ast_path: Path to AST JSON file
            conversion_id: Conversion ID
            output_dir: Output directory for IR files
            project_name: Project name
            
        Returns:
            {
                'success': bool,
                'output_files': {
                    'ir_path': str,
                    'dependency_graph_path': str
                },
                'error': Optional[str]
            }
        """
        try:
            # Load AST file
            with open(ast_path, 'r', encoding='utf-8') as f:
                ast_data = json.load(f)
            
            # Extract AST and metadata
            if isinstance(ast_data, dict) and 'ast' in ast_data:
                # New format: {'ast': ..., 'metadata': ...}
                ast = ast_data.get('ast', {})
                metadata = ast_data.get('metadata', {})
            else:
                # Old format: just the AST
                ast = ast_data
                metadata = {}
            
            # EXPLICIT ROUTING: Use parser metadata to choose IR builder
            parser_type = metadata.get('parser_type') or metadata.get('ir_builder_type')
            
            # ✅ CICS INTEGRATION: Find preprocessed source path for ANTLR parser
            preprocessed_source_path = None
            if parser_type == 'antlr':
                # Look for preprocessed file in the same directory structure
                # AST path: .../batch_PROGRAM/ast/PROGRAM_ast.json
                # Preprocessed: .../batch_PROGRAM/preprocessed/PROGRAM_preprocessed.cbl
                ast_dir = ast_path.parent.parent  # Go up from ast/ to batch_PROGRAM/
                preprocessed_dir = ast_dir / "preprocessed"
                if preprocessed_dir.exists():
                    # Find the preprocessed file
                    preprocessed_files = list(preprocessed_dir.glob("*_preprocessed.cbl"))
                    if preprocessed_files:
                        preprocessed_source_path = str(preprocessed_files[0])
                        self.logger.debug(f"   Found preprocessed source for CICS extraction: {preprocessed_source_path}")
            
            if parser_type == 'antlr':
                self.logger.info(f"✅ EXPLICIT ROUTING: Using AntlrIrBuilder (parser_type={parser_type})")
                ir_builder = AntlrIrBuilder()
            elif parser_type == 'tree_sitter':
                self.logger.info(f"✅ EXPLICIT ROUTING: Using EnhancedCobolIrBuilder with CICS support (parser_type={parser_type})")
                ir_builder = EnhancedCobolIrBuilder()
            else:
                # No metadata - try to infer from AST structure as fallback
                root_type = ast.get('type', '')
                if '_' in root_type or root_type in ['start_rule', 'compilation_unit', 'program_unit']:
                    self.logger.warning(f"⚠️ No parser metadata, inferring ANTLR from AST structure (root={root_type})")
                    ir_builder = AntlrIrBuilder()
                else:
                    self.logger.warning(f"⚠️ No parser metadata, defaulting to EnhancedCobolIrBuilder (root={root_type})")
                    ir_builder = EnhancedCobolIrBuilder()
            
            # Build IR (pass preprocessed source path for ANTLR CICS extraction)
            if parser_type == 'antlr' and preprocessed_source_path:
                ir, dep_graph = ir_builder.build(ast, preprocessed_source_path=preprocessed_source_path)
            else:
                ir, dep_graph = ir_builder.build(ast)
            
            # Save outputs
            from core.ir_conversion import dataclass_to_dict
            ir_dict = dataclass_to_dict(ir)
            ir_dict['ir_schema_version'] = IR_SCHEMA_VERSION
            dep_dict = dataclass_to_dict(dep_graph)
            
            # Ensure schema-required fields are present as aliases
            # IRProgram dataclass uses program_name/data_model/control_flow,
            # but the validation schema requires program_id/data_division/procedure_division
            if 'program_id' not in ir_dict and 'program_name' in ir_dict:
                ir_dict['program_id'] = ir_dict['program_name']
            if 'data_division' not in ir_dict and 'data_model' in ir_dict:
                ir_dict['data_division'] = ir_dict['data_model']
            if 'procedure_division' not in ir_dict and 'control_flow' in ir_dict:
                ir_dict['procedure_division'] = ir_dict['control_flow']
            
            output_dir.mkdir(parents=True, exist_ok=True)
            
            ir_path = output_dir / "IR.json"
            dep_path = output_dir / "dependency_graph.json"
            
            with open(ir_path, 'w', encoding='utf-8') as f:
                json.dump(ir_dict, f, indent=2)
            with open(dep_path, 'w', encoding='utf-8') as f:
                json.dump(dep_dict, f, indent=2)
            
            pruned_path = None
            if get_config('dependency_graph.prune.enabled', True):
                graph = load_dependency_graph(dep_path)
                if graph:
                    try:
                        root_program = (graph.get('programs') or [project_name])[0]
                        max_hops = get_config('dependency_graph.prune.max_hops', 1)
                        max_programs = get_config('dependency_graph.prune.max_programs', None)
                        pruned_graph, summary = prune_dependency_graph(
                            graph,
                            root_program=root_program,
                            max_hops=max_hops,
                            max_programs=max_programs,
                        )
                        pruned_path = dep_path.parent / "dependency_graph.pruned.json"
                        save_dependency_graph(pruned_graph, pruned_path)
                        self.logger.info(
                            f"Pruned dependency graph (root={root_program}): "
                            f"kept {summary.get('kept_nodes')}/{summary.get('total_nodes')} nodes "
                            f"(max_hops={summary.get('max_hops')}, max_programs={summary.get('max_programs')})"
                        )
                    except Exception as exc:
                        self.logger.warning(f"Failed to prune dependency graph: {exc}", exc_info=True)
                else:
                    self.logger.warning(f"Skipping dependency graph pruning: unable to load {dep_path}")
            
            output_payload = {
                'success': True,
                'output_files': {
                    'ir_path': str(ir_path.resolve()),
                    'dependency_graph_path': str(dep_path.resolve())
                }
            }
            if pruned_path and pruned_path.exists():
                output_payload['output_files']['dependency_graph_pruned_path'] = str(pruned_path.resolve())
            return output_payload
                
        except Exception as e:
            self.logger.error(f"IR builder error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'output_files': {}
            }

