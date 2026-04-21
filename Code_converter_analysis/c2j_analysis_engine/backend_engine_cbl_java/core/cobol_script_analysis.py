"""
COBOL Script Analysis - Analyze COBOL script structure
Similar to sas_script_analysis.py
"""
from typing import Dict, Any, List, Set
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from helpers.extract_top_level_blocks_cobol import extract_top_level_blocks_cobol


class CobolScriptAnalyzer:
    """Analyze COBOL script structure and dependencies"""

    def __init__(self):
        """Initialize COBOL script analyzer"""
        pass

    def analyze_script_level(self, top_level_blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Analyze COBOL script at script level
        
        Args:
            top_level_blocks: Top-level blocks from extract_top_level_blocks_cobol()
            
        Returns:
            Script-level analysis dictionary
        """
        analysis = {
            'program_structure': {},
            'dependencies': {},
            'data_divisions': {},
            'procedure_divisions': {},
            'file_definitions': {},
            'global_symbols': {},
            'execution_order': []
        }
        
        # Analyze each program
        for block in top_level_blocks:
            block_id = block.get('block_id')
            block_type = block.get('type')
            block_name = block.get('name')
            
            # Analyze program structure
            program_analysis = self._analyze_program_structure(block)
            analysis['program_structure'][block_id] = program_analysis
            
            # Extract data division information
            data_division = self._extract_data_division(block)
            if data_division:
                analysis['data_divisions'][block_id] = data_division
            
            # Extract procedure division information
            procedure_division = self._extract_procedure_division(block)
            if procedure_division:
                analysis['procedure_divisions'][block_id] = procedure_division
            
            # Extract file definitions
            file_defs = self._extract_file_definitions(block)
            if file_defs:
                analysis['file_definitions'][block_id] = file_defs
            
            # Extract global symbols
            global_symbols = self._extract_global_symbols(block)
            if global_symbols:
                analysis['global_symbols'][block_id] = global_symbols
            
            # Determine execution order
            analysis['execution_order'].append({
                'block_id': block_id,
                'name': block_name,
                'type': block_type
            })
        
        # Analyze dependencies
        analysis['dependencies'] = self._analyze_dependencies(top_level_blocks)
        
        return analysis

    def _analyze_program_structure(self, block: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze structure of a COBOL program"""
        structure = {
            'program_name': block.get('name', 'UNNAMED'),
            'has_identification': False,
            'has_environment': False,
            'has_data': False,
            'has_procedure': False,
            'divisions': []
        }
        
        body = block.get('body', {})
        if isinstance(body, dict):
            children = body.get('children', [])
            for child in children:
                if isinstance(child, dict):
                    child_type = child.get('type', '')
                    
                    if child_type == 'identificationDivision':
                        structure['has_identification'] = True
                        structure['divisions'].append('IDENTIFICATION')
                    
                    elif child_type == 'environmentDivision':
                        structure['has_environment'] = True
                        structure['divisions'].append('ENVIRONMENT')
                    
                    elif child_type == 'dataDivision':
                        structure['has_data'] = True
                        structure['divisions'].append('DATA')
                    
                    elif child_type == 'procedureDivision':
                        structure['has_procedure'] = True
                        structure['divisions'].append('PROCEDURE')
        
        return structure

    def _extract_data_division(self, block: Dict[str, Any]) -> Dict[str, Any]:
        """Extract DATA DIVISION information"""
        data_division = {
            'working_storage': [],
            'file_section': [],
            'linkage_section': []
        }
        
        body = block.get('body', {})
        if isinstance(body, dict):
            children = body.get('children', [])
            for child in children:
                if isinstance(child, dict) and child.get('type') == 'dataDivision':
                    # Extract sections
                    div_children = child.get('children', [])
                    for div_child in div_children:
                        if isinstance(div_child, dict):
                            div_child_type = div_child.get('type', '')
                            
                            if div_child_type == 'workingStorageSection':
                                data_division['working_storage'] = self._extract_section_variables(div_child)
                            
                            elif div_child_type == 'fileSection':
                                data_division['file_section'] = self._extract_file_section(div_child)
                            
                            elif div_child_type == 'linkageSection':
                                data_division['linkage_section'] = self._extract_section_variables(div_child)
        
        return data_division if any(data_division.values()) else None

    def _extract_section_variables(self, section_node: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract variables from a section"""
        variables = []
        
        def traverse(node):
            if isinstance(node, dict):
                node_type = node.get('type', '')
                if node_type in ['dataDescriptionEntry', 'dataItem']:
                    var_name = self._extract_variable_name(node)
                    var_type = self._extract_pic_clause(node)
                    if var_name:
                        variables.append({
                            'name': var_name,
                            'type': var_type,
                            'level': self._extract_level_number(node)
                        })
                
                children = node.get('children', [])
                if isinstance(children, list):
                    for child in children:
                        traverse(child)
        
        traverse(section_node)
        return variables

    def _extract_file_section(self, file_section_node: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract file definitions from FILE SECTION"""
        files = []
        
        def traverse(node):
            if isinstance(node, dict):
                node_type = node.get('type', '')
                if node_type == 'fileDescriptionEntry':
                    file_name = self._extract_file_name_from_fd(node)
                    if file_name:
                        files.append({
                            'name': file_name,
                            'type': 'FD'
                        })
                
                children = node.get('children', [])
                if isinstance(children, list):
                    for child in children:
                        traverse(child)
        
        traverse(file_section_node)
        return files

    def _extract_procedure_division(self, block: Dict[str, Any]) -> Dict[str, Any]:
        """Extract PROCEDURE DIVISION information"""
        procedure_division = {
            'paragraphs': [],
            'sections': [],
            'statements': []
        }
        
        body = block.get('body', {})
        if isinstance(body, dict):
            children = body.get('children', [])
            for child in children:
                if isinstance(child, dict) and child.get('type') == 'procedureDivision':
                    # Extract paragraphs and sections
                    proc_children = child.get('children', [])
                    for proc_child in proc_children:
                        if isinstance(proc_child, dict):
                            proc_child_type = proc_child.get('type', '')
                            
                            if proc_child_type == 'paragraph':
                                para_name = self._extract_paragraph_name(proc_child)
                                if para_name:
                                    procedure_division['paragraphs'].append(para_name)
                            
                            elif proc_child_type == 'section':
                                section_name = self._extract_section_name(proc_child)
                                if section_name:
                                    procedure_division['sections'].append(section_name)
        
        return procedure_division if any(procedure_division.values()) else None

    def _extract_file_definitions(self, block: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract file definitions from ENVIRONMENT DIVISION"""
        files = []
        
        body = block.get('body', {})
        if isinstance(body, dict):
            children = body.get('children', [])
            for child in children:
                if isinstance(child, dict) and child.get('type') == 'environmentDivision':
                    # Look for FILE-CONTROL
                    env_children = child.get('children', [])
                    for env_child in env_children:
                        if isinstance(env_child, dict) and env_child.get('type') == 'fileControlParagraph':
                            # Extract SELECT statements
                            select_files = self._extract_select_statements(env_child)
                            files.extend(select_files)
        
        return files if files else None

    def _extract_global_symbols(self, block: Dict[str, Any]) -> Dict[str, Any]:
        """Extract global symbols (variables, files, etc.)"""
        symbols = {
            'variables': [],
            'files': [],
            'programs': []
        }
        
        # Extract from DATA DIVISION
        data_division = self._extract_data_division(block)
        if data_division:
            if data_division.get('working_storage'):
                for var in data_division['working_storage']:
                    symbols['variables'].append(var['name'])
        
        # Extract from FILE SECTION
        if data_division and data_division.get('file_section'):
            for file_def in data_division['file_section']:
                symbols['files'].append(file_def['name'])
        
        return symbols if any(symbols.values()) else None

    def _analyze_dependencies(self, blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Analyze dependencies between programs"""
        dependencies = {
            'program_calls': [],
            'copy_dependencies': [],
            'file_dependencies': []
        }
        
        for block in blocks:
            block_id = block.get('block_id')
            body = block.get('body', {})
            
            # Look for CALL statements
            call_statements = self._find_call_statements(body)
            for call in call_statements:
                dependencies['program_calls'].append({
                    'from_block': block_id,
                    'to_program': call
                })
            
            # Look for COPY statements
            copy_statements = self._find_copy_statements(body)
            for copy_stmt in copy_statements:
                dependencies['copy_dependencies'].append({
                    'from_block': block_id,
                    'copy_name': copy_stmt
                })
        
        return dependencies

    def _find_call_statements(self, node: Dict[str, Any]) -> List[str]:
        """Find CALL statements in AST"""
        calls = []
        
        def traverse(node):
            if isinstance(node, dict):
                node_type = node.get('type', '')
                if node_type == 'callStatement':
                    # Extract called program name
                    program_name = self._extract_called_program(node)
                    if program_name:
                        calls.append(program_name)
                
                children = node.get('children', [])
                if isinstance(children, list):
                    for child in children:
                        traverse(child)
        
        traverse(node)
        return calls

    def _find_copy_statements(self, node: Dict[str, Any]) -> List[str]:
        """Find COPY statements in AST"""
        copies = []
        
        def traverse(node):
            if isinstance(node, dict):
                node_type = node.get('type', '')
                if node_type == 'copyStatement':
                    # Extract copy name
                    copy_name = self._extract_copy_name(node)
                    if copy_name:
                        copies.append(copy_name)
                
                children = node.get('children', [])
                if isinstance(children, list):
                    for child in children:
                        traverse(child)
        
        traverse(node)
        return copies

    # Helper methods for extraction
    def _extract_variable_name(self, node: Dict[str, Any]) -> str:
        """Extract variable name from node"""
        children = node.get('children', [])
        for child in children:
            if isinstance(child, dict) and child.get('type') == 'terminal':
                text = child.get('text', '').strip()
                if text and not text.isdigit() and text not in ['01', '05', 'PIC', '.', 'VALUE']:
                    if text.replace('-', '').replace('_', '').isalnum():
                        return text
        return None

    def _extract_pic_clause(self, node: Dict[str, Any]) -> str:
        """Extract PIC clause"""
        children = node.get('children', [])
        for i, child in enumerate(children):
            if isinstance(child, dict) and child.get('type') == 'terminal':
                text = child.get('text', '').strip()
                if text == 'PIC' and i + 1 < len(children):
                    next_child = children[i + 1]
                    if isinstance(next_child, dict):
                        return next_child.get('text', '').strip()
        return None

    def _extract_level_number(self, node: Dict[str, Any]) -> str:
        """Extract level number"""
        children = node.get('children', [])
        for child in children:
            if isinstance(child, dict) and child.get('type') == 'terminal':
                text = child.get('text', '').strip()
                if text.isdigit():
                    return text
        return None

    def _extract_file_name_from_fd(self, node: Dict[str, Any]) -> str:
        """Extract file name from FD entry"""
        children = node.get('children', [])
        for child in children:
            if isinstance(child, dict) and child.get('type') == 'terminal':
                text = child.get('text', '').strip()
                if text and text != 'FD' and text != '.':
                    return text
        return None

    def _extract_paragraph_name(self, node: Dict[str, Any]) -> str:
        """Extract paragraph name"""
        children = node.get('children', [])
        for child in children:
            if isinstance(child, dict) and child.get('type') == 'paragraphName':
                para_children = child.get('children', [])
                for para_child in para_children:
                    if isinstance(para_child, dict) and para_child.get('type') == 'terminal':
                        text = para_child.get('text', '').strip()
                        if text and text != '.':
                            return text
        return None

    def _extract_section_name(self, node: Dict[str, Any]) -> str:
        """Extract section name"""
        return self._extract_paragraph_name(node)  # Same structure

    def _extract_select_statements(self, node: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract SELECT statements from FILE-CONTROL"""
        selects = []
        
        def traverse(node):
            if isinstance(node, dict):
                node_type = node.get('type', '')
                if node_type == 'selectStatement':
                    file_name = self._extract_file_name_from_select(node)
                    if file_name:
                        selects.append({
                            'name': file_name,
                            'type': 'SELECT'
                        })
                
                children = node.get('children', [])
                if isinstance(children, list):
                    for child in children:
                        traverse(child)
        
        traverse(node)
        return selects

    def _extract_file_name_from_select(self, node: Dict[str, Any]) -> str:
        """Extract file name from SELECT statement"""
        children = node.get('children', [])
        for child in children:
            if isinstance(child, dict) and child.get('type') == 'terminal':
                text = child.get('text', '').strip()
                if text and text != 'SELECT' and text != '.':
                    return text
        return None

    def _extract_called_program(self, node: Dict[str, Any]) -> str:
        """Extract called program name from CALL statement"""
        children = node.get('children', [])
        for child in children:
            if isinstance(child, dict) and child.get('type') == 'terminal':
                text = child.get('text', '').strip()
                if text and text != 'CALL' and text != '.':
                    return text
        return None

    def _extract_copy_name(self, node: Dict[str, Any]) -> str:
        """Extract copy name from COPY statement"""
        children = node.get('children', [])
        for child in children:
            if isinstance(child, dict) and child.get('type') == 'terminal':
                text = child.get('text', '').strip()
                if text and text != 'COPY' and text != '.':
                    return text
        return None

