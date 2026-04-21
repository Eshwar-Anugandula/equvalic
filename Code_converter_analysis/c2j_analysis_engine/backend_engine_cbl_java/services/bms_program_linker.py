"""
BMS-Program Linkage Extractor

Extracts relationships between BMS maps and COBOL programs by analyzing
CICS SEND/RECEIVE MAP commands in program IRs.

This is Phase 1 of the BMS field alignment solution.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional
import json
from utils.system_logging import SystemLogger

logger = SystemLogger("services.bms_program_linker")


def extract_bms_program_linkage(ir_files: List[Path]) -> Dict[str, Any]:
    """
    Extract BMS map to program linkage by analyzing CICS commands.
    
    Args:
        ir_files: List of paths to IR JSON files
    
    Returns:
        Dictionary mapping mapsets -> maps -> program usage info
        
    Example output:
        {
            "INQSET": {
                "MENMAP": {
                    "programs": ["INQONLN"],
                    "commarea_fields": ["INQCOM-AREA"],
                    "operations": [
                        {
                            "program": "INQONLN",
                            "operation": "SEND",
                            "from_field": "INQCOM-AREA",
                            "line_number": 150
                        }
                    ]
                }
            }
        }
    """
    linkage = {}
    
    for ir_path in ir_files:
        try:
            if not ir_path or not Path(ir_path).exists():
                continue
            
            with open(ir_path, 'r', encoding='utf-8') as f:
                ir_data = json.load(f)
            
            program_name = ir_data.get('program_name', Path(ir_path).stem)
            
            # Try two locations for CICS commands:
            # 1. New format: cics_ir.terminal_io (if available)
            # 2. Legacy format: metadata.cics_commands
            
            terminal_io_ops = []
            
            # Check new format first
            cics_ir = ir_data.get('cics_ir')
            if cics_ir and 'terminal_io' in cics_ir:
                terminal_io_ops = cics_ir.get('terminal_io', [])
            
            # Check legacy format in metadata
            elif 'metadata' in ir_data and 'cics_commands' in ir_data['metadata']:
                cics_commands = ir_data['metadata']['cics_commands']
                
                # Convert legacy format to terminal_io format
                for cmd in cics_commands:
                    if cmd.get('command_type') in ['SEND', 'RECEIVE']:
                        params = cmd.get('parameters', {})
                        
                        # Parameters can be dict or list
                        if isinstance(params, dict):
                            map_name = params.get('MAP')
                            mapset_name = params.get('MAPSET')
                            from_field = params.get('FROM')
                            into_field = params.get('INTO')
                        elif isinstance(params, list):
                            # List of parameter objects
                            map_name = next((p.get('value') for p in params if p.get('name') == 'MAP'), None)
                            mapset_name = next((p.get('value') for p in params if p.get('name') == 'MAPSET'), None)
                            from_field = next((p.get('value') for p in params if p.get('name') == 'FROM'), None)
                            into_field = next((p.get('value') for p in params if p.get('name') == 'INTO'), None)
                        else:
                            continue
                        
                        if map_name and mapset_name:
                            terminal_io_ops.append({
                                'operation_type': cmd.get('command_type'),
                                'map_name': map_name,
                                'mapset_name': mapset_name,
                                'from_field': from_field,
                                'into_field': into_field,
                                'line_number': cmd.get('line_number')
                            })
            
            if not terminal_io_ops:
                continue
            
            # Process terminal I/O operations
            for io_op in terminal_io_ops:
                mapset_name = io_op.get('mapset_name')
                map_name = io_op.get('map_name')
                operation_type = io_op.get('operation_type')
                
                if not mapset_name or not map_name:
                    continue
                
                # Initialize nested structure
                if mapset_name not in linkage:
                    linkage[mapset_name] = {}
                
                if map_name not in linkage[mapset_name]:
                    linkage[mapset_name][map_name] = {
                        'programs': [],
                        'commarea_fields': [],
                        'operations': []
                    }
                
                map_info = linkage[mapset_name][map_name]
                
                # Add program if not already listed
                if program_name not in map_info['programs']:
                    map_info['programs'].append(program_name)
                
                # Extract commarea field (FROM or INTO)
                commarea_field = io_op.get('from_field') or io_op.get('into_field')
                if commarea_field and commarea_field not in map_info['commarea_fields']:
                    map_info['commarea_fields'].append(commarea_field)
                
                # Record operation details
                operation = {
                    'program': program_name,
                    'operation': operation_type,
                    'line_number': io_op.get('line_number')
                }
                
                if io_op.get('from_field'):
                    operation['from_field'] = io_op['from_field']
                if io_op.get('into_field'):
                    operation['into_field'] = io_op['into_field']
                
                map_info['operations'].append(operation)
        
        except Exception as e:
            logger.warning(f"Failed to extract BMS linkage from {ir_path}: {e}")
            continue
    
    # Log summary
    total_mapsets = len(linkage)
    total_maps = sum(len(maps) for maps in linkage.values())
    logger.info(f"Extracted BMS linkage: {total_mapsets} mapsets, {total_maps} maps")
    
    for mapset_name, maps in linkage.items():
        for map_name, info in maps.items():
            logger.info(f"  {mapset_name}.{map_name}: {len(info['programs'])} programs, "
                       f"{len(info['commarea_fields'])} commarea fields")
    
    return linkage


def get_commarea_structure(ir_data: Dict[str, Any], commarea_name: str) -> Optional[Dict[str, Any]]:
    """
    Extract commarea structure from IR data model.
    
    Args:
        ir_data: Parsed IR JSON
        commarea_name: Name of commarea record (e.g., "INQCOM-AREA")
    
    Returns:
        Dictionary with commarea structure or None if not found
        
    Example output:
        {
            "name": "INQCOM-AREA",
            "fields": [
                {"name": "INQCOM-FUNCTION", "pic": "X(4)", "level": 5},
                {"name": "INQCOM-ERROR-MSG", "pic": "X(80)", "level": 5}
            ]
        }
    """
    data_model = ir_data.get('data_model', {})
    records = data_model.get('records', [])
    
    # Search for commarea record
    for record in records:
        if record.get('name') == commarea_name:
            return {
                'name': record['name'],
                'fields': record.get('fields', []),
                'level': record.get('level', 1),
                'section': record.get('metadata', {}).get('section', 'WORKING-STORAGE')
            }
    
    return None


def save_linkage_to_file(linkage: Dict[str, Any], output_path: Path) -> Dict[str, Any]:
    """
    Save BMS-program linkage to JSON file.
    
    Args:
        linkage: Linkage dictionary from extract_bms_program_linkage()
        output_path: Path to output JSON file
    
    Returns:
        Result dictionary with success status
    """
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(linkage, f, indent=2)
        
        logger.info(f"Saved BMS-program linkage to {output_path}")
        
        return {
            'success': True,
            'path': str(output_path),
            'mapsets': len(linkage),
            'maps': sum(len(maps) for maps in linkage.values())
        }
    
    except Exception as e:
        logger.error(f"Failed to save BMS linkage: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e)
        }
