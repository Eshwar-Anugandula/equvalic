"""
BMS Field Resolver

Resolves BMS field names to program commarea field names by analyzing
field positions, lengths, and data types.

This is Phase 2 of the BMS field alignment solution.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import json
from utils.system_logging import SystemLogger

logger = SystemLogger("services.bms_field_resolver")


def resolve_bms_fields(
    bms_data: Dict[str, Any],
    program_linkage: Dict[str, Any],
    ir_files: Dict[str, Path]
) -> Dict[str, Any]:
    """
    Resolve BMS field names to program commarea field names.
    
    Args:
        bms_data: Parsed BMS data from bms_parser.parse_bms_file()
        program_linkage: Linkage data from bms_program_linker.extract_bms_program_linkage()
        ir_files: Dictionary mapping program names to IR file paths
    
    Returns:
        Enhanced BMS data with resolved field names
    """
    from .bms_map_resolver import resolve_map_aliases, apply_map_aliases
    
    mapset_name = bms_data.get('mapset')
    
    # First, resolve map name aliases (INQMAP → MENMAP)
    aliases = resolve_map_aliases(bms_data, program_linkage)
    
    # Apply aliases to create duplicate entries with CICS names
    bms_data = apply_map_aliases(bms_data, aliases)
    
    # Process each map in the mapset
    for map_entry in bms_data.get('maps', []):
        map_name = map_entry.get('name')
        
        # Get linkage info for this map (now includes aliases)
        linkage_info = program_linkage.get(mapset_name, {}).get(map_name)
        
        if not linkage_info:
            logger.warning(f"No linkage info for {mapset_name}.{map_name}")
            continue
        
        # Get primary program and commarea
        programs = linkage_info.get('programs', [])
        commarea_fields = linkage_info.get('commarea_fields', [])
        
        if not programs or not commarea_fields:
            logger.warning(f"No programs or commarea for {mapset_name}.{map_name}")
            continue
        
        # Use first program as primary (most maps are used by one program)
        primary_program = programs[0]
        primary_commarea = commarea_fields[0]
        
        # Load IR for primary program
        ir_path = ir_files.get(primary_program)
        if not ir_path or not Path(ir_path).exists():
            logger.warning(f"IR not found for program {primary_program}")
            continue
        
        try:
            with open(ir_path, 'r', encoding='utf-8') as f:
                ir_data = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load IR for {primary_program}: {e}")
            continue
        
        # Get commarea structure
        commarea_structure = _get_commarea_structure(ir_data, primary_commarea)
        
        if not commarea_structure:
            logger.warning(f"Commarea {primary_commarea} not found in {primary_program}")
            continue
        
        # Resolve field names
        resolved_fields = _resolve_field_mapping(
            map_entry.get('fields', []),
            commarea_structure,
            mapset_name,
            map_name
        )
        
        # Update map entry with resolved fields
        map_entry['fields'] = resolved_fields
        map_entry['commarea'] = primary_commarea
        map_entry['programs'] = programs
    
    return bms_data


def _get_commarea_structure(ir_data: Dict[str, Any], commarea_name: str) -> Optional[Dict[str, Any]]:
    """
    Extract commarea structure from IR, resolving wrappers to actual structures.
    
    Many COBOL programs use wrapper variables (e.g., WS-COMMAREA) that point to
    actual structures (e.g., INQCOM-AREA). This function resolves such wrappers.
    
    Args:
        ir_data: Parsed IR JSON
        commarea_name: Name of commarea record (e.g., "WS-COMMAREA")
    
    Returns:
        Dictionary with commarea structure or None if not found
    """
    data_model = ir_data.get('data_model', {})
    records = data_model.get('records', [])
    
    # First, try direct match
    direct_match = None
    for record in records:
        if record.get('name') == commarea_name:
            direct_match = record
            # Check if it has fields
            if len(record.get('fields', [])) > 0:
                logger.debug(f"Found commarea {commarea_name} with {len(record['fields'])} fields")
                return record
            # If no fields, it's a wrapper - continue searching
            logger.debug(f"Commarea {commarea_name} has no fields (wrapper), searching for actual structure")
            break
    
    # If commarea has no fields, search for actual structure
    # Strategy 1: Look for records with similar names
    commarea_base = commarea_name.replace('WS-', '').replace('DFHCOMMAREA', 'COM').replace('-', '').upper()
    
    candidates = []
    for record in records:
        record_name = record.get('name', '')
        record_base = record_name.replace('WS-', '').replace('-', '').upper()
        
        # Check if names are similar (e.g., WS-COMMAREA → INQCOM-AREA)
        if len(record.get('fields', [])) > 0:
            # Calculate name similarity
            if 'COM' in commarea_base and 'COM' in record_base:
                similarity = len(set(commarea_base) & set(record_base)) / len(set(commarea_base) | set(record_base))
                if similarity > 0.3:  # At least 30% similarity
                    candidates.append((record, similarity, 'name_similarity'))
    
    # Strategy 2: Look for LINKAGE SECTION records (common for commareas)
    linkage_records = [
        r for r in records
        if r.get('metadata', {}).get('section') == 'LINKAGE'
        and len(r.get('fields', [])) > 0
    ]
    
    for linkage_rec in linkage_records:
        # LINKAGE records are high priority
        candidates.append((linkage_rec, 0.8, 'linkage_section'))
    
    # Strategy 3: Look for records with "COM" in name (communication area)
    for record in records:
        record_name = record.get('name', '').upper()
        if 'COM' in record_name and len(record.get('fields', [])) > 0:
            # Check if not already in candidates
            if not any(c[0].get('name') == record.get('name') for c in candidates):
                candidates.append((record, 0.6, 'contains_com'))
    
    # Select best candidate
    if candidates:
        # Sort by similarity score (descending)
        candidates.sort(key=lambda x: x[1], reverse=True)
        best_record, score, method = candidates[0]
        
        logger.info(f"Resolved {commarea_name} → {best_record['name']} "
                   f"({len(best_record['fields'])} fields, method: {method}, score: {score:.2f})")
        return best_record
    
    logger.warning(f"Could not resolve commarea structure for {commarea_name}")
    return None


def _resolve_field_mapping(
    bms_fields: List[str],
    commarea_structure: Dict[str, Any],
    mapset_name: str,
    map_name: str
) -> List[Dict[str, Any]]:
    """
    Resolve BMS field names to commarea field names.
    
    Strategy:
    1. Match by position and length (most reliable)
    2. Match by data type (X vs 9)
    3. Use naming heuristics as fallback
    
    Args:
        bms_fields: List of BMS field names (strings)
        commarea_structure: Commarea record structure from IR
        mapset_name: Mapset name for logging
        map_name: Map name for logging
    
    Returns:
        List of resolved field objects
    """
    resolved_fields = []
    commarea_fields = commarea_structure.get('fields', [])
    
    # Build list of candidate commarea fields (level > 1, not groups)
    candidate_fields = [
        f for f in commarea_fields
        if f.get('level', 1) > 1 and f.get('type') != 'GROUP'
    ]
    
    logger.info(f"Resolving {len(bms_fields)} BMS fields to {len(candidate_fields)} commarea fields "
               f"for {mapset_name}.{map_name}")
    
    # Track which commarea fields have been matched
    used_commarea_indices = set()
    
    for i, bms_field in enumerate(bms_fields):
        bms_field_name = bms_field.get("name", bms_field) if isinstance(bms_field, dict) else bms_field
        # Try to find matching commarea field
        match_result = _find_matching_commarea_field(
            bms_field_name,
            candidate_fields,
            used_commarea_indices,
            i
        )
        
        if match_result:
            commarea_field, match_index, confidence, match_method = match_result
            used_commarea_indices.add(match_index)
            
            resolved_fields.append({
                'name': commarea_field['name'],  # Use commarea name (INQCOM-FUNCTION)
                'bms_symbol': bms_field_name,  # Keep original BMS name (OPTION)
                'pic': commarea_field.get('pic'),
                'level': commarea_field.get('level'),
                'java_name': commarea_field.get('java_name'),
                'match_confidence': confidence,
                'match_method': match_method
            })
            
            logger.debug(f"  {bms_field} → {commarea_field['name']} (confidence: {confidence})")
        else:
            # No match found - keep BMS name as fallback
            logger.warning(f"  {bms_field} → NO MATCH (keeping BMS name)")
            resolved_fields.append({
                'name': bms_field_name,  # Keep BMS name
                'bms_symbol': bms_field_name,
                'match_confidence': 0.0,
                'match_method': 'no_match'
            })
    
    return resolved_fields


def _find_matching_commarea_field(
    bms_field: str,
    commarea_fields: List[Dict[str, Any]],
    used_indices: set,
    bms_field_index: int
) -> Optional[Tuple[Dict[str, Any], int, float, str]]:
    """
    Find matching commarea field for a BMS field.
    
    Returns:
        Tuple of (commarea_field, index, confidence, method) or None
    """
    best_match = None
    best_confidence = 0.0
    best_index = -1
    best_method = 'unknown'
    
    for i, commarea_field in enumerate(commarea_fields):
        if i in used_indices:
            continue
        
        # Strategy 1: Position-based matching (most reliable)
        # Assume BMS fields appear in same order as commarea fields
        position_confidence = _calculate_position_confidence(bms_field_index, i, len(commarea_fields))
        
        # Strategy 2: Name similarity
        name_confidence = _calculate_name_similarity(bms_field, commarea_field['name'])
        
        # Strategy 3: Data type matching
        type_confidence = _calculate_type_confidence(bms_field, commarea_field)
        
        # Combined confidence score
        confidence = (
            position_confidence * 0.5 +  # Position is most important
            name_confidence * 0.3 +       # Name similarity helps
            type_confidence * 0.2         # Type matching is secondary
        )
        
        if confidence > best_confidence:
            best_confidence = confidence
            best_match = commarea_field
            best_index = i
            
            # Determine primary match method
            if position_confidence > 0.7:
                best_method = 'position'
            elif name_confidence > 0.7:
                best_method = 'name_similarity'
            else:
                best_method = 'combined'
    
    # Only return match if confidence is above threshold
    if best_confidence > 0.3:
        return (best_match, best_index, best_confidence, best_method)
    
    return None


def _calculate_position_confidence(bms_index: int, commarea_index: int, total_fields: int) -> float:
    """
    Calculate confidence based on field position.
    
    Assumes fields appear in similar order in BMS and commarea.
    """
    if total_fields == 0:
        return 0.0
    
    # Calculate relative positions (0.0 to 1.0)
    bms_relative = bms_index / max(1, total_fields - 1)
    commarea_relative = commarea_index / max(1, total_fields - 1)
    
    # Distance between positions
    distance = abs(bms_relative - commarea_relative)
    
    # Convert distance to confidence (closer = higher confidence)
    confidence = 1.0 - distance
    
    return max(0.0, confidence)


def _calculate_name_similarity(bms_name: str, commarea_name: str) -> float:
    """
    Calculate name similarity between BMS and commarea field names.
    
    Examples:
        OPTION vs INQCOM-FUNCTION → Low similarity
        ERRMSG vs INQCOM-ERROR-MSG → Medium similarity (contains "ERR" and "MSG")
        ACCTIN vs INQCOM-ACCOUNT-NO → Medium similarity (contains "ACCT")
    """
    bms_upper = bms_name.upper()
    commarea_upper = commarea_name.upper()
    
    # Exact match
    if bms_upper == commarea_upper:
        return 1.0
    
    # Check if BMS name is contained in commarea name
    if bms_upper in commarea_upper:
        return 0.8
    
    # Check for common substrings (3+ characters)
    bms_parts = _extract_name_parts(bms_upper)
    commarea_parts = _extract_name_parts(commarea_upper)
    
    common_parts = set(bms_parts) & set(commarea_parts)
    
    if common_parts:
        # Calculate Jaccard similarity
        all_parts = set(bms_parts) | set(commarea_parts)
        similarity = len(common_parts) / len(all_parts)
        return similarity * 0.7  # Scale down
    
    return 0.0


def _extract_name_parts(name: str) -> List[str]:
    """Extract meaningful parts from a field name."""
    # Split on hyphens and underscores
    parts = name.replace('_', '-').split('-')
    
    # Filter out short parts (< 3 chars) and common prefixes
    filtered = [
        p for p in parts
        if len(p) >= 3 and p not in ['WS', 'INQCOM', 'COM', 'FLD']
    ]
    
    return filtered


def _calculate_type_confidence(bms_field: str, commarea_field: Dict[str, Any]) -> float:
    """
    Calculate confidence based on data type matching.
    
    BMS field names often have type hints:
    - *IN, *OUT → Input/output fields (usually X)
    - *LBL → Labels (usually X)
    - *CODE, *NO → Numeric or alphanumeric
    """
    pic = commarea_field.get('pic', '')
    if not pic:
        return 0.5  # Neutral if no PIC
    
    pic_upper = pic.upper()
    bms_upper = bms_field.upper()
    
    # Check if field is alphanumeric (X) or numeric (9)
    is_alpha = 'X' in pic_upper or 'A' in pic_upper
    is_numeric = '9' in pic_upper
    
    # BMS naming conventions
    if bms_upper.endswith('IN') or bms_upper.endswith('OUT'):
        # Input/output fields are usually alphanumeric
        return 0.7 if is_alpha else 0.3
    
    if bms_upper.endswith('LBL'):
        # Labels are always alphanumeric
        return 0.9 if is_alpha else 0.1
    
    if 'CODE' in bms_upper or 'NO' in bms_upper:
        # Could be either, slight preference for alphanumeric
        return 0.6 if is_alpha else 0.5
    
    # Default: neutral
    return 0.5
