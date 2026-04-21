"""
BMS Map Name Resolver

Resolves map name aliases between CICS commands and BMS definitions.
CICS commands may reference maps by different names than defined in BMS files.

Example:
  BMS file: MENMAP
  CICS command: EXEC CICS SEND MAP('INQMAP') MAPSET('INQSET')
  
This module creates bidirectional mappings to resolve such aliases.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional
import json
from utils.system_logging import SystemLogger

logger = SystemLogger("services.bms_map_resolver")


def resolve_map_aliases(
    bms_data: Dict[str, Any],
    program_linkage: Dict[str, Any]
) -> Dict[str, Dict[str, str]]:
    """
    Create map name alias resolution between BMS definitions and CICS references.
    
    Strategy:
    1. Exact match (MENMAP = MENMAP)
    2. Prefix match (MENMAP matches INQMAP if both contain "MAP")
    3. Substring match (MENMAP contains "MEN", INQMNU contains "MNU")
    4. Position-based (first map in BMS = first map in linkage)
    
    Args:
        bms_data: Parsed BMS data with map definitions
        program_linkage: Linkage data with CICS command references
    
    Returns:
        Dictionary mapping mapset -> {cics_map_name: bms_map_name}
        
    Example:
        {
            "INQSET": {
                "INQMAP": "MENMAP",
                "INQMNU": "MENMAP",
                "POSMAP": "POSMAP",
                "HISMAP": "HISMAP"
            }
        }
    """
    mapset_name = bms_data.get('mapset')
    bms_maps = [m.get('name') for m in bms_data.get('maps', [])]
    
    # Get CICS-referenced map names from linkage
    cics_maps = []
    if mapset_name in program_linkage:
        cics_maps = list(program_linkage[mapset_name].keys())
    
    if not bms_maps or not cics_maps:
        return {}
    
    logger.info(f"Resolving map aliases for {mapset_name}")
    logger.info(f"  BMS maps: {bms_maps}")
    logger.info(f"  CICS maps: {cics_maps}")
    
    aliases = {}
    used_bms_maps = set()
    
    # Strategy 1: Exact match
    for cics_map in cics_maps:
        if cics_map in bms_maps:
            aliases[cics_map] = cics_map
            used_bms_maps.add(cics_map)
            logger.debug(f"  Exact match: {cics_map} = {cics_map}")
    
    # Strategy 2: Substring/prefix matching
    remaining_cics = [m for m in cics_maps if m not in aliases]
    remaining_bms = [m for m in bms_maps if m not in used_bms_maps]
    
    for cics_map in remaining_cics:
        best_match = None
        best_score = 0.0
        
        for bms_map in remaining_bms:
            score = _calculate_map_name_similarity(cics_map, bms_map)
            if score > best_score and score > 0.3:  # Minimum 30% similarity
                best_score = score
                best_match = bms_map
        
        if best_match:
            aliases[cics_map] = best_match
            used_bms_maps.add(best_match)
            remaining_bms.remove(best_match)
            logger.info(f"  Matched: {cics_map} → {best_match} (score: {best_score:.2f})")
    
    # Strategy 3: Position-based fallback (if counts match)
    remaining_cics = [m for m in cics_maps if m not in aliases]
    remaining_bms = [m for m in bms_maps if m not in used_bms_maps]
    
    if len(remaining_cics) == len(remaining_bms) and len(remaining_cics) > 0:
        logger.info(f"  Using position-based matching for {len(remaining_cics)} remaining maps")
        for cics_map, bms_map in zip(remaining_cics, remaining_bms):
            aliases[cics_map] = bms_map
            logger.info(f"  Position match: {cics_map} → {bms_map}")
    
    return {mapset_name: aliases}


def _calculate_map_name_similarity(cics_name: str, bms_name: str) -> float:
    """
    Calculate similarity between CICS and BMS map names.
    
    Examples:
        INQMAP vs MENMAP → 0.5 (both end with MAP)
        INQMNU vs MENMAP → 0.4 (both contain MN)
        POSMAP vs POSMAP → 1.0 (exact match)
    """
    cics_upper = cics_name.upper()
    bms_upper = bms_name.upper()
    
    # Exact match
    if cics_upper == bms_upper:
        return 1.0
    
    # Extract meaningful parts (remove common suffixes)
    cics_base = cics_upper.replace('MAP', '').replace('MNU', '').replace('MENU', '')
    bms_base = bms_upper.replace('MAP', '').replace('MNU', '').replace('MENU', '')
    
    # Check if one contains the other
    if cics_base and bms_base:
        if cics_base in bms_base or bms_base in cics_base:
            return 0.7
    
    # Common prefix/suffix
    if cics_upper.endswith('MAP') and bms_upper.endswith('MAP'):
        # Both end with MAP - check prefix similarity
        cics_prefix = cics_upper[:-3]
        bms_prefix = bms_upper[:-3]
        
        if cics_prefix and bms_prefix:
            # Calculate character overlap
            common_chars = set(cics_prefix) & set(bms_prefix)
            all_chars = set(cics_prefix) | set(bms_prefix)
            if all_chars:
                return 0.5 + (len(common_chars) / len(all_chars)) * 0.3
    
    # Character-level similarity (Jaccard)
    common_chars = set(cics_upper) & set(bms_upper)
    all_chars = set(cics_upper) | set(bms_upper)
    
    if all_chars:
        return len(common_chars) / len(all_chars)
    
    return 0.0


def apply_map_aliases(
    bms_data: Dict[str, Any],
    aliases: Dict[str, Dict[str, str]]
) -> Dict[str, Any]:
    """
    Apply map name aliases to BMS data by creating alias entries.
    
    This creates duplicate map entries with CICS-referenced names
    so the conversion engine can find them.
    
    Args:
        bms_data: Original BMS data
        aliases: Map name aliases from resolve_map_aliases()
    
    Returns:
        Enhanced BMS data with alias entries
    """
    mapset_name = bms_data.get('mapset')
    
    if mapset_name not in aliases:
        return bms_data
    
    mapset_aliases = aliases[mapset_name]
    maps = bms_data.get('maps', [])
    
    # Create alias entries
    alias_maps = []
    for cics_name, bms_name in mapset_aliases.items():
        if cics_name == bms_name:
            continue  # Skip exact matches
        
        # Find original BMS map
        original_map = next((m for m in maps if m.get('name') == bms_name), None)
        
        if original_map:
            # Create alias entry
            alias_map = original_map.copy()
            alias_map['name'] = cics_name
            alias_map['alias_for'] = bms_name
            alias_maps.append(alias_map)
            
            logger.info(f"Created alias: {cics_name} → {bms_name}")
    
    # Add alias maps to BMS data
    if alias_maps:
        bms_data['maps'] = maps + alias_maps
        logger.info(f"Added {len(alias_maps)} map aliases to {mapset_name}")
    
    return bms_data
