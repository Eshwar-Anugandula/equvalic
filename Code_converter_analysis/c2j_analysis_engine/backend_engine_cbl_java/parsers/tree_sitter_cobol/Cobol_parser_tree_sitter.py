#!/usr/bin/env python3
"""
Tree-sitter COBOL Parser
Python-based parser using tree-sitter library
"""
import json
import sys
import os
import re
from pathlib import Path
from tree_sitter import Language, Parser
from utils.system_logging import SystemLogger

# Import IF block transformation
try:
    from .transform_if_blocks import (
        transform_if_blocks_manual,
        build_nested_ast,
        load_cobol_language
    )
    IF_TRANSFORMATION_AVAILABLE = True
except ImportError:
    IF_TRANSFORMATION_AVAILABLE = False


def node_to_dict(node, source_bytes):
    """
    Convert tree-sitter node to dictionary format.
    Adds text for every node using its byte span so downstream tools
    (IR builder, debuggers) have accurate raw COBOL source slices.
    """
    result = {
        "type": node.type,
        "startLine": node.start_point[0] + 1,  # Convert 0-based to 1-based
        "startColumn": node.start_point[1] + 1,
        "endLine": node.end_point[0] + 1,
        "endColumn": node.end_point[1] + 1,
        "startIndex": node.start_byte,
        "endIndex": node.end_byte,
    }

    # Always attach the raw slice for this node
    try:
        text_bytes = source_bytes[node.start_byte:node.end_byte]
        result["text"] = text_bytes.decode("utf-8", errors="replace")
    except Exception:
        # In case of weird byte ranges, just skip text
        result["text"] = ""

    # Recurse into children
    if node.child_count > 0:
        result["children"] = [node_to_dict(child, source_bytes) for child in node.children]

    return result



def normalize_node_type(node_type):
    """
    Normalize tree-sitter node types to match expected AST format.
    Converts snake_case to camelCase and handles variations.
    """
    if not node_type:
        return node_type
    
    node_type_lower = node_type.lower()
    
    # Map common tree-sitter node types to expected format
    type_mapping = {
        'identification_division': 'identificationDivision',
        'environment_division': 'environmentDivision',
        'data_division': 'dataDivision',
        'procedure_division': 'procedureDivision',
        'working_storage_section': 'workingStorageSection',
        'linkage_section': 'linkageSection',
        'local_storage_section': 'localStorageSection',
        'procedure_division_body': 'procedureDivisionBody',
        'data_description_entry': 'dataDescriptionEntry',
        'data_description_entry_format1': 'dataDescriptionEntryFormat1',
        'data_description_entry_format2': 'dataDescriptionEntryFormat2',
        'data_description_entry_format3': 'dataDescriptionEntryFormat3',
        'data_description': 'dataDescriptionEntry',  # Tree-sitter uses this
        'data_picture_clause': 'dataPictureClause',
        'picture_clause': 'dataPictureClause',  # Tree-sitter uses this
        'data_value_clause': 'dataValueClause',
        'value_clause': 'dataValueClause',  # Tree-sitter uses this
        'program_unit': 'programUnit',
        'compilation_unit': 'compilationUnit',
        'source_unit': 'compilationUnit',  # Alternative name
        'cobol_program': 'programUnit',  # Alternative name
        'level_number': 'levelNumber',  # Tree-sitter uses this
        'entry_name': 'dataName',  # Tree-sitter uses this for field names
        'paragraph_name': 'paragraphName',  # Tree-sitter uses this
        'paragraph': 'paragraph',  # Keep as-is
        'section_name': 'sectionName',  # Tree-sitter uses this
        'section': 'section',  # Keep as-is
        'cobol_word': 'cobolWord',
        'qualified_word': 'qualifiedWord',
        
        # File Section
        'file_section': 'fileSection',
        'file_control': 'fileControl',
        'file_description': 'fileDescription',
        'file_description_entry': 'fileDescriptionEntry',
        'record_description_list': 'recordDescriptionList',
        'input_output_section': 'inputOutputSection',
        'fd_clause': 'fileDescriptionEntry', 
        'select_clause': 'selectClause',
        'assign_clause': 'assignClause',
        'organization_clause': 'organizationClause',
        
        # Data Description Clauses
        'occurs_clause': 'occursClause',
        'occurs_key_spec': 'occursKeySpec',
        'redefines_clause': 'redefinesClause',
        'redefines': 'redefinesClause',
        'filler': 'filler',  # FILLER keyword
        
        # Procedure Statements (Crucial for control flow and actions)
        'open_statement': 'openStatement',
        'close_statement': 'closeStatement',
        'read_statement': 'readStatement',
        'write_statement': 'writeStatement',
        'move_statement': 'moveStatement',
        'add_statement': 'addStatement',
        'subtract_statement': 'subtractStatement',
        'multiply_statement': 'multiplyStatement',
        'divide_statement': 'divideStatement',
        'compute_statement': 'computeStatement',
        'set_statement': 'setStatement',
        'search_statement': 'searchStatement',
        'if_statement': 'ifStatement',
        'evaluate_statement': 'evaluateStatement',
        'display_statement': 'displayStatement',
        'call_statement': 'callStatement',
        'stop_statement': 'stopStatement',
        'perform_statement': 'performStatement',
        'when': 'when',  # For SEARCH statement condition
        'perform_statement_call_proc': 'performStatementCallProc',
        'perform_statement_loop': 'performStatementLoop',
    }
    
    # Check exact match first
    if node_type_lower in type_mapping:
        return type_mapping[node_type_lower]
    
    # Check partial matches
    if 'identification' in node_type_lower and 'division' in node_type_lower:
        return 'identificationDivision'
    if 'environment' in node_type_lower and 'division' in node_type_lower:
        return 'environmentDivision'
    if 'data' in node_type_lower and 'division' in node_type_lower:
        return 'dataDivision'
    if 'procedure' in node_type_lower and 'division' in node_type_lower:
        return 'procedureDivision'
    
    # Return original if no mapping found
    return node_type


def extract_program_name(identification_div):
    """
    Extract program name from identification division.
    Looks for PROGRAM-ID paragraph and program_name node.
    """
    if not isinstance(identification_div, dict):
        return None
    
    def find_program_name_node(node):
        """Recursively find program_name node or PROGRAM-ID text"""
        if not isinstance(node, dict):
            return None
        
        node_type = node.get('type', '').lower()
        text = node.get('text', '').strip()
        
        # Check for program_name node type (tree-sitter specific)
        if node_type == 'program_name':
            return text
        
        # Check for cobol_word or identifier that might be program name
        if node_type in ['cobol_word', 'identifier', 'word'] and text:
            # Verify it's not just "PROGRAM-ID" or other keywords
            text_upper = text.upper()
            if text_upper not in ['PROGRAM-ID', 'PROGRAM', 'ID', 'DIVISION', 'IDENTIFICATION']:
                # Check if parent or sibling mentions PROGRAM-ID
                return text
        
        # Check text content for PROGRAM-ID. pattern
        if text and 'program-id' in text.lower():
            # Try to extract name after PROGRAM-ID
            lines = text.split('\n')
            for line in lines:
                if 'program-id' in line.lower():
                    # Look for pattern: PROGRAM-ID. NAME
                    import re
                    #match = re.search(r'program-id\.\s+(\w+)', line, re.IGNORECASE)
                    match = re.search(r'program-id\.\s+([A-Z0-9\-]+)', line, re.IGNORECASE)

                    if match:
                        return match.group(1)
        
        # Recurse into children
        children = node.get('children', [])
        for child in children:
            result = find_program_name_node(child)
            if result and result.upper() not in ['PROGRAM-ID', 'PROGRAM', 'ID']:
                return result
        
        return None
    
    # First try to find program_name node directly
    result = find_program_name_node(identification_div)
    
    # If found and it's not a keyword, return it
    if result and result.upper() not in ['PROGRAM-ID', 'PROGRAM', 'ID', 'DIVISION', 'IDENTIFICATION']:
        return result
    
    return None


def transform_data_description_to_entry(node, source_code):
    """
    Transform tree-sitter data_description node to dataDescriptionEntry format
    that IR builder expects. Restructures the node to match expected hierarchy.
    """
    if not isinstance(node, dict) or node.get('type', '').lower() != 'data_description':
        return None
    
    # Extract components from tree-sitter structure
    level_number_node = None
    entry_name_node = None
    picture_clause_node = None
    value_clause_node = None
    redefines_clause_node = None
    other_children = []
    
    children = node.get('children', [])
    for child in children:
        if not isinstance(child, dict):
            continue
        
        child_type = child.get('type', '').lower()
        
        if child_type == 'level_number':
            level_number_node = child
        elif child_type in ['entry_name', 'filler']:
            # Capture both named entries and FILLER
            entry_name_node = child
        elif child_type in ['picture_clause', 'pic_clause']:
            picture_clause_node = child
        elif child_type in ['value_clause', 'value']:
            value_clause_node = child
        elif child_type in ['redefines_clause', 'redefines']:
            # Capture REDEFINES clause
            redefines_clause_node = child
        else:
            # Keep other children for recursive processing
            other_children.append(child)
    
    # Build dataDescriptionEntry structure
    entry = {
        'type': 'dataDescriptionEntry',
        'startLine': node.get('startLine', node.get('start_line', 1)),
        'startColumn': node.get('startColumn', node.get('start_column', 1)),
        'endLine': node.get('endLine', node.get('end_line', 1)),
        'endColumn': node.get('endColumn', node.get('end_column', 1)),
        'startIndex': node.get('startIndex', node.get('start_byte', 0)),
        'endIndex': node.get('endIndex', node.get('end_byte', 0)),
    }
    
    # Add text if available
    if 'text' in node:
        entry['text'] = node['text']
    
    # Build children in expected format
    entry_children = []
    
    # Add level number directly (IR builder looks for this in various places)
    # Also create a terminal node so IR builder's extraction logic can find it
    if level_number_node:
        level_normalized = normalize_node(level_number_node, source_code)
        level_normalized['type'] = 'levelNumber'
        entry_children.append(level_normalized)
        
        # Also add as a terminal node for IR builder's extraction logic
        # IR builder looks for terminals with INTEGERLITERAL symbol name
        level_text = level_number_node.get('text', '').strip()
        if level_text and level_text.isdigit():
            level_terminal = {
                'type': 'terminal',
                'startLine': level_number_node.get('startLine', level_number_node.get('start_line', 1)),
                'startColumn': level_number_node.get('startColumn', level_number_node.get('start_column', 1)),
                'endLine': level_number_node.get('endLine', level_number_node.get('end_line', 1)),
                'endColumn': level_number_node.get('endColumn', level_number_node.get('end_column', 1)),
                'startIndex': level_number_node.get('startIndex', level_number_node.get('start_byte', 0)),
                'endIndex': level_number_node.get('endIndex', level_number_node.get('end_byte', 0)),
                'text': level_text,
                'symbolName': 'INTEGERLITERAL'  # IR builder looks for this
            }
            entry_children.insert(0, level_terminal)  # Insert at beginning so it comes before field name
    
    # Add data name (IR builder expects dataName or cobolWord)
    # Handle FILLER specially - preserve it as "FILLER"
    if entry_name_node:
        name_normalized = normalize_node(entry_name_node, source_code)
        child_type_lower = entry_name_node.get('type', '').lower()
        
        # If this is a FILLER keyword, preserve it as dataName with text "FILLER"
        if child_type_lower == 'filler':
            name_normalized['type'] = 'dataName'
            # Ensure text is set to "FILLER" if not already
            if not name_normalized.get('text') or name_normalized.get('text', '').strip() == '':
                name_normalized['text'] = 'FILLER'
        else:
            name_normalized['type'] = 'dataName'
        
        entry_children.append(name_normalized)
    
    # Add REDEFINES clause if present - store in metadata
    if redefines_clause_node:
        redefines_normalized = normalize_node(redefines_clause_node, source_code)
        redefines_normalized['type'] = 'redefinesClause'
        entry_children.append(redefines_normalized)
        
        # Also extract the target field name from REDEFINES clause
        # The REDEFINES clause typically contains: REDEFINES <target-field-name>
        redefines_text = redefines_clause_node.get('text', '').strip()
        if redefines_text:
            # Parse "REDEFINES field-name" to extract field-name
            import re
            match = re.search(r'REDEFINES\s+([A-Z0-9\-]+)', redefines_text, re.IGNORECASE)
            if match:
                target_field = match.group(1)
                # Store in entry metadata for IR builder
                if 'metadata' not in entry:
                    entry['metadata'] = {}
                entry['metadata']['redefines'] = target_field
    
    # Add picture clause if present
    if picture_clause_node:
        pic_normalized = normalize_node(picture_clause_node, source_code)
        pic_normalized['type'] = 'dataPictureClause'
        entry_children.append(pic_normalized)
    
    # Add value clause if present
    if value_clause_node:
        value_normalized = normalize_node(value_clause_node, source_code)
        value_normalized['type'] = 'dataValueClause'
        entry_children.append(value_normalized)
    
    # Add other children (normalized)
    for child in other_children:
        normalized_child = normalize_node(child, source_code)
        if normalized_child:
            entry_children.append(normalized_child)
    
    if entry_children:
        entry['children'] = entry_children
    
    return entry

def flatten_leaves(node):
    """
    Collect all leaf nodes (dicts without children) under this node,
    in source order.
    """
    leaves = []

    def _walk(n):
        if not isinstance(n, dict):
            return
        children = n.get('children', [])
        if not children:
            leaves.append(n)
        else:
            for ch in children:
                _walk(ch)

    _walk(node)
    return leaves


def normalize_move_statement(node, source_code):
    """
    Normalize a tree-sitter move_statement into a ProLeap-like moveStatement:

    moveStatement
      - source (dataName "...")   -- tokens after MOVE and before TO
      - destination (dataName "...") -- tokens after TO and before '.'
    """
    leaves = flatten_leaves(node)
    tokens = [(leaf.get('text', '').strip(), leaf)
              for leaf in leaves if leaf.get('text')]
    if not tokens:
        return None

    upper_tokens = [t[0].upper() for t in tokens]

    # Find MOVE and TO
    try:
        move_idx = upper_tokens.index('MOVE')
    except ValueError:
        move_idx = -1
    try:
        to_idx = upper_tokens.index('TO')
    except ValueError:
        to_idx = -1

    if move_idx == -1:
        # Not the shape we expect; fall back to generic normalization
        return None

    if to_idx != -1 and to_idx > move_idx:
        source_tokens = tokens[move_idx + 1:to_idx]
        dest_tokens = []
        for text, leaf in tokens[to_idx + 1:]:
            if text == '.':
                break
            dest_tokens.append((text, leaf))
    else:
        # No TO found; treat everything after MOVE as source
        source_tokens = tokens[move_idx + 1:]
        dest_tokens = []

    if not source_tokens:
        return None

    start_line = node.get('startLine', 1)
    start_col = node.get('startColumn', 1)
    end_line = node.get('endLine', start_line)
    end_col = node.get('endColumn', start_col)

    # Build source node
    src_texts = [t for t, _ in source_tokens if t]
    if not src_texts:
        return None
    src_leaf = source_tokens[0][1]

    source_node = {
        'type': 'source',
        'startLine': src_leaf.get('startLine', start_line),
        'startColumn': src_leaf.get('startColumn', start_col),
        'endLine': src_leaf.get('endLine', src_leaf.get('startLine', start_line)),
        'endColumn': src_leaf.get('endColumn', src_leaf.get('startColumn', start_col)),
        'children': [{
            'type': 'dataName',
            'text': ' '.join(src_texts),
            'startLine': src_leaf.get('startLine', start_line),
            'startColumn': src_leaf.get('startColumn', start_col),
            'endLine': src_leaf.get('endLine', src_leaf.get('startLine', start_line)),
            'endColumn': src_leaf.get('endColumn', src_leaf.get('startColumn', start_col)),
        }]
    }

    children = [source_node]

    # Build destination (if any)
    if dest_tokens:
        dest_texts = [t for t, _ in dest_tokens if t]
        dest_leaf = dest_tokens[0][1]
        dest_node = {
            'type': 'destination',
            'startLine': dest_leaf.get('startLine', start_line),
            'startColumn': dest_leaf.get('startColumn', start_col),
            'endLine': dest_leaf.get('endLine', dest_leaf.get('startLine', start_line)),
            'endColumn': dest_leaf.get('endColumn', dest_leaf.get('startColumn', start_col)),
            'children': [{
                'type': 'dataName',
                'text': ' '.join(dest_texts),
                'startLine': dest_leaf.get('startLine', start_line),
                'startColumn': dest_leaf.get('startColumn', start_col),
                'endLine': dest_leaf.get('endLine', dest_leaf.get('startLine', start_line)),
                'endColumn': dest_leaf.get('endColumn', dest_leaf.get('startColumn', start_col)),
            }]
        }
        children.append(dest_node)

    normalized = {
        'type': 'moveStatement',
        'startLine': start_line,
        'startColumn': start_col,
        'endLine': end_line,
        'endColumn': end_col,
        'startIndex': node.get('startIndex', 0),
        'endIndex': node.get('endIndex', 0),
        'children': children
    }
    return normalized



def normalize_compute_statement(node, source_code):
    """
    Normalize a tree-sitter compute_statement into:

    computeStatement
      - target (dataName "...")     -- after COMPUTE, before '='
      - expression (text "...")     -- after '=', before '.'
    """
    leaves = flatten_leaves(node)
    tokens = [(leaf.get('text', '').strip(), leaf)
              for leaf in leaves if leaf.get('text')]
    if not tokens:
        return None

    upper_tokens = [t[0].upper() for t in tokens]

    try:
        compute_idx = upper_tokens.index('COMPUTE')
    except ValueError:
        compute_idx = -1

    # Accept '=' or 'EQUAL' as the split between target and expression
    eq_idx = -1
    for i, tok in enumerate(upper_tokens):
        if tok in ('=', 'EQUAL'):
            eq_idx = i
            break

    if compute_idx == -1 or eq_idx == -1 or eq_idx <= compute_idx:
        return None

    target_tokens = tokens[compute_idx + 1:eq_idx]
    expr_tokens = []
    for text, leaf in tokens[eq_idx + 1:]:
        if text == '.':
            break
        expr_tokens.append((text, leaf))

    if not target_tokens or not expr_tokens:
        return None

    start_line = node.get('startLine', 1)
    start_col = node.get('startColumn', 1)
    end_line = node.get('endLine', start_line)
    end_col = node.get('endColumn', start_col)

    tgt_leaf = target_tokens[0][1]
    expr_leaf = expr_tokens[0][1]

    target_node = {
        'type': 'target',
        'startLine': tgt_leaf.get('startLine', start_line),
        'startColumn': tgt_leaf.get('startColumn', start_col),
        'endLine': tgt_leaf.get('endLine', tgt_leaf.get('startLine', start_line)),
        'endColumn': tgt_leaf.get('endColumn', tgt_leaf.get('startColumn', start_col)),
        'children': [{
            'type': 'dataName',
            'text': ' '.join(t for t, _ in target_tokens),
            'startLine': tgt_leaf.get('startLine', start_line),
            'startColumn': tgt_leaf.get('startColumn', start_col),
            'endLine': tgt_leaf.get('endLine', tgt_leaf.get('startLine', start_line)),
            'endColumn': tgt_leaf.get('endColumn', tgt_leaf.get('startColumn', start_col)),
        }]
    }

    expr_node = {
        'type': 'expression',
        'startLine': expr_leaf.get('startLine', start_line),
        'startColumn': expr_leaf.get('startColumn', start_col),
        'endLine': expr_leaf.get('endLine', expr_leaf.get('startLine', start_line)),
        'endColumn': expr_leaf.get('endColumn', expr_leaf.get('startColumn', start_col)),
        'text': ' '.join(t for t, _ in expr_tokens)
    }

    normalized = {
        'type': 'computeStatement',
        'startLine': start_line,
        'startColumn': start_col,
        'endLine': end_line,
        'endColumn': end_col,
        'startIndex': node.get('startIndex', 0),
        'endIndex': node.get('endIndex', 0),
        'children': [target_node, expr_node]
    }
    return normalized


def normalize_add_statement(node, source_code):
    """
    Normalize tree-sitter add_statement into:

    addStatement
      - values: identifiers/literals after ADD and before TO/GIVING
      - to: identifiers after TO (if any)
      - giving: identifiers after GIVING (if any)
      - rounded: True if ROUNDED present
    """
    leaves = flatten_leaves(node)
    tokens = [(leaf.get('text', '').strip(), leaf)
              for leaf in leaves if leaf.get('text')]
    if not tokens:
        return None

    upper_tokens = [t[0].upper() for t in tokens]

    try:
        add_idx = upper_tokens.index('ADD')
    except ValueError:
        return None

    # Find TO, GIVING, ROUNDED
    to_idx = next((i for i, tok in enumerate(upper_tokens) if tok == 'TO'), -1)
    giving_idx = next((i for i, tok in enumerate(upper_tokens) if tok == 'GIVING'), -1)
    rounded_present = any(tok == 'ROUNDED' for tok in upper_tokens)

    def slice_until_period(start, end=None):
        slice_tokens = []
        if end is None:
            end = len(tokens)
        for text, leaf in tokens[start:end]:
            if text == '.':
                break
            slice_tokens.append((text, leaf))
        return slice_tokens

    # values: between ADD and TO/GIVING/period
    stop_idx = len(tokens)
    for candidate in [to_idx, giving_idx]:
        if candidate != -1 and candidate > add_idx and candidate < stop_idx:
            stop_idx = candidate
    value_tokens = slice_until_period(add_idx + 1, stop_idx)
    if not value_tokens:
        return None

    # to: between TO and GIVING/period
    to_tokens = []
    if to_idx != -1:
        stop_idx = len(tokens)
        if giving_idx != -1 and giving_idx > to_idx:
            stop_idx = giving_idx
        to_tokens = slice_until_period(to_idx + 1, stop_idx)

    # giving: between GIVING and period
    giving_tokens = []
    if giving_idx != -1:
        giving_tokens = slice_until_period(giving_idx + 1, None)

    start_line = node.get('startLine', 1)
    start_col = node.get('startColumn', 1)
    end_line = node.get('endLine', start_line)
    end_col = node.get('endColumn', start_col)

    def make_data_list(name, toks):
        if not toks:
            return None
        first_leaf = toks[0][1]
        
        # Join tokens intelligently to preserve subscript syntax
        # Don't add spaces around parentheses for subscripted variables
        text_parts = []
        for i, (text, _) in enumerate(toks):
            text = text.strip()
            if not text:
                continue
            
            # Check if this is a parenthesis
            if text in ['(', ')']:
                # Don't add space before or after parentheses
                text_parts.append(text)
            elif text in [',']:
                # Add space after comma but not before
                text_parts.append(text)
                if i + 1 < len(toks) and toks[i + 1][0].strip() not in [')']:
                    text_parts.append(' ')
            else:
                # Regular token - add space before if not first and previous wasn't '('
                if text_parts and text_parts[-1] not in ['(', ',']:
                    text_parts.append(' ')
                text_parts.append(text)
        
        joined_text = ''.join(text_parts)
        # Clean up any double spaces that might have been created
        joined_text = re.sub(r'\s+', ' ', joined_text)
        # Ensure no space between identifier and opening parenthesis
        joined_text = re.sub(r'(\w)\s*\(', r'\1(', joined_text)
        # Ensure no space between closing parenthesis and next token (if it's not a comma)
        joined_text = re.sub(r'\)\s+([^,\s])', r') \1', joined_text)
        
        return {
            'type': name,
            'startLine': first_leaf.get('startLine', start_line),
            'startColumn': first_leaf.get('startColumn', start_col),
            'endLine': first_leaf.get('endLine', first_leaf.get('startLine', start_line)),
            'endColumn': first_leaf.get('endColumn', first_leaf.get('startColumn', start_col)),
            'children': [{
                'type': 'dataName',
                'text': joined_text,
                'startLine': first_leaf.get('startLine', start_line),
                'startColumn': first_leaf.get('startColumn', start_col),
                'endLine': first_leaf.get('endLine', first_leaf.get('startLine', start_line)),
                'endColumn': first_leaf.get('endColumn', first_leaf.get('startColumn', start_col)),
            }]
        }

    values_node = make_data_list('values', value_tokens)
    to_node = make_data_list('to', to_tokens) if to_tokens else None
    giving_node = make_data_list('giving', giving_tokens) if giving_tokens else None

    children = [values_node]
    if to_node:
        children.append(to_node)
    if giving_node:
        children.append(giving_node)

    normalized = {
        'type': 'addStatement',
        'startLine': start_line,
        'startColumn': start_col,
        'endLine': end_line,
        'endColumn': end_col,
        'startIndex': node.get('startIndex', 0),
        'endIndex': node.get('endIndex', 0),
        'rounded': rounded_present,
        'children': children
    }
    return normalized

def normalize_divide_statement(node, source_code):
    """
    Normalize tree-sitter divide_statement into:

    divideStatement
      - dividend: after DIVIDE
      - divisor: if 'BY' form is used
      - into: identifiers after INTO (if any)
      - giving: identifiers after GIVING (if any)
      - rounded: True if ROUNDED present
    """
    leaves = flatten_leaves(node)
    tokens = [(leaf.get('text', '').strip(), leaf)
              for leaf in leaves if leaf.get('text')]
    if not tokens:
        return None

    upper_tokens = [t[0].upper() for t in tokens]

    try:
        divide_idx = upper_tokens.index('DIVIDE')
    except ValueError:
        return None

    into_idx = next((i for i, tok in enumerate(upper_tokens) if tok == 'INTO'), -1)
    by_idx = next((i for i, tok in enumerate(upper_tokens) if tok == 'BY'), -1)
    giving_idx = next((i for i, tok in enumerate(upper_tokens) if tok == 'GIVING'), -1)
    rounded_present = any(tok == 'ROUNDED' for tok in upper_tokens)

    def slice_until_period(start, end=None):
        slice_tokens = []
        if end is None:
            end = len(tokens)
        for text, leaf in tokens[start:end]:
            if text == '.':
                break
            slice_tokens.append((text, leaf))
        return slice_tokens

    # Determine the pattern
    if into_idx != -1 and (by_idx == -1 or into_idx < by_idx):
        # DIVIDE A INTO B [GIVING C]
        dividend_tokens = slice_until_period(divide_idx + 1, into_idx)
        divisor_tokens = []
        into_tokens = []
        giving_tokens = []

        stop_idx = len(tokens)
        if giving_idx != -1 and giving_idx > into_idx:
            stop_idx = giving_idx
        into_tokens = slice_until_period(into_idx + 1, stop_idx)

        if giving_idx != -1:
            giving_tokens = slice_until_period(giving_idx + 1, None)

    elif by_idx != -1:
        # DIVIDE A BY B [INTO C] [GIVING D]
        dividend_tokens = slice_until_period(divide_idx + 1, by_idx)
        divisor_tokens = []
        into_tokens = []
        giving_tokens = []

        stop_idx = len(tokens)
        for candidate in [into_idx, giving_idx]:
            if candidate != -1 and candidate > by_idx and candidate < stop_idx:
                stop_idx = candidate
        divisor_tokens = slice_until_period(by_idx + 1, stop_idx)

        if into_idx != -1 and into_idx > by_idx:
            stop_idx = len(tokens)
            if giving_idx != -1 and giving_idx > into_idx:
                stop_idx = giving_idx
            into_tokens = slice_until_period(into_idx + 1, stop_idx)

        if giving_idx != -1:
            giving_tokens = slice_until_period(giving_idx + 1, None)

    else:
        return None

    if not dividend_tokens:
        return None

    start_line = node.get('startLine', 1)
    start_col = node.get('startColumn', 1)
    end_line = node.get('endLine', start_line)
    end_col = node.get('endColumn', start_col)

    def make_single(name, toks):
        if not toks:
            return None
        first_leaf = toks[0][1]
        return {
            'type': name,
            'startLine': first_leaf.get('startLine', start_line),
            'startColumn': first_leaf.get('startColumn', start_col),
            'endLine': first_leaf.get('endLine', first_leaf.get('startLine', start_line)),
            'endColumn': first_leaf.get('endColumn', first_leaf.get('startColumn', start_col)),
            'children': [{
                'type': 'dataName',
                'text': ' '.join(t for t, _ in toks),
                'startLine': first_leaf.get('startLine', start_line),
                'startColumn': first_leaf.get('startColumn', start_col),
                'endLine': first_leaf.get('endLine', first_leaf.get('startLine', start_line)),
                'endColumn': first_leaf.get('endColumn', first_leaf.get('startColumn', start_col)),
            }]
        }

    dividend_node = make_single('dividend', dividend_tokens)
    divisor_node = make_single('divisor', divisor_tokens) if divisor_tokens else None
    into_node = make_single('into', into_tokens) if into_tokens else None
    giving_node = make_single('giving', giving_tokens) if giving_tokens else None

    children = [dividend_node]
    if divisor_node:
        children.append(divisor_node)
    if into_node:
        children.append(into_node)
    if giving_node:
        children.append(giving_node)

    normalized = {
        'type': 'divideStatement',
        'startLine': start_line,
        'startColumn': start_col,
        'endLine': end_line,
        'endColumn': end_col,
        'startIndex': node.get('startIndex', 0),
        'endIndex': node.get('endIndex', 0),
        'rounded': rounded_present,
        'children': children
    }
    return normalized



def normalize_statement_node(node, source_code):
    """
    Dispatch for statement-specific normalization.
    """
    node_type = node.get('type', '').lower()

    if node_type == 'move_statement':
        return normalize_move_statement(node, source_code)
    if node_type == 'compute_statement':
        return normalize_compute_statement(node, source_code)
    if node_type == 'add_statement':
        return normalize_add_statement(node, source_code)
    if node_type == 'divide_statement':
        return normalize_divide_statement(node, source_code)

    return None


def normalize_node(node, source_code):
    """
    Normalize a tree-sitter node to match expected AST format.
    Converts node types and preserves structure.
    Also handles special transformations for data_description nodes.
    """
    if not isinstance(node, dict):
        return node

    # 1) Statement-specific normalization (MOVE, COMPUTE, etc.)
    specialized = normalize_statement_node(node, source_code)
    if specialized is not None:
        return specialized    
    
    node_type = node.get('type', '')
    node_type_lower = node_type.lower()
    
    # If already in correct format (already transformed), preserve it
    if node_type in ['dataDescriptionEntry', 'paragraph', 'procedureDivision', 
                     'dataDivision', 'identificationDivision', 'environmentDivision',
                     'workingStorageSection', 'dataPictureClause', 'dataValueClause',
                     'dataName', 'levelNumber', 'paragraphName', 'compilationUnit',
                     'programUnit', 'startRule', 'moveStatement', 'computeStatement',
                     'addStatement', 'subtractStatement', 'multiplyStatement', 'divideStatement',
                     'openStatement', 'closeStatement', 'readStatement', 'writeStatement',
                     'searchStatement', 'setStatement', 'ifStatement', 'evaluateStatement',
                     'displayStatement', 'callStatement', 'stopStatement', 'performStatement',
                     'performStatementCallProc', 'performStatementLoop']:
        # Already in correct format - just normalize children, don't change type
        normalized = dict(node)
        children = node.get('children', [])
        if children:
            normalized['children'] = []
            for child in children:
                normalized_child = normalize_node(child, source_code)
                if normalized_child:
                    normalized['children'].append(normalized_child)
        return normalized
    
    # Special handling for data_description nodes - transform to dataDescriptionEntry
    if node_type_lower == 'data_description':
        transformed = transform_data_description_to_entry(node, source_code)
        if transformed:
            # Ensure type is preserved (PascalCase)
            transformed['type'] = 'dataDescriptionEntry'
            return transformed
    
    normalized_type = normalize_node_type(node_type_lower)
    
    # Create normalized node
    normalized = {
        'type': normalized_type,
        'startLine': node.get('startLine', node.get('start_line', 1)),
        'startColumn': node.get('startColumn', node.get('start_column', 1)),
        'endLine': node.get('endLine', node.get('end_line', 1)),
        'endColumn': node.get('endColumn', node.get('end_column', 1)),
        'startIndex': node.get('startIndex', node.get('start_byte', 0)),
        'endIndex': node.get('endIndex', node.get('end_byte', 0)),
    }
    
    # Add text for leaf nodes
    if 'text' in node:
        normalized['text'] = node['text']
    elif not node.get('children'):   # <-- use children presence, not child_count
        # Leaf node - extract text from source
        start_idx = normalized['startIndex']
        end_idx = normalized['endIndex']
        if 0 <= start_idx < end_idx <= len(source_code):
            # source_code is bytes → decode
            slice_bytes = source_code[start_idx:end_idx]
            normalized['text'] = slice_bytes.decode('utf-8', errors='replace')
    
    # Normalize children recursively
    children = node.get('children', [])
    if children:
        normalized['children'] = []
        for child in children:
            normalized_child = normalize_node(child, source_code)
            if normalized_child:
                normalized['children'].append(normalized_child)
    
    return normalized




def transform_procedure_division(proc_div_node, source_code):
    """
    Transform procedure division to ensure it has paragraph nodes.
    Prefer real COBOL paragraph names if they exist.
    """
    if not isinstance(proc_div_node, dict):
        return proc_div_node

    # Normalize first
    normalized = normalize_node(proc_div_node, source_code)
    children = normalized.get('children', []) or []

    # 1) If there are already paragraph nodes, just return normalized
    has_paragraph = any(
        isinstance(ch, dict) and ch.get('type', '').lower() == 'paragraph'
        for ch in children
    )
    if has_paragraph:
        return normalized

    # 2) Look for paragraphName nodes among children to split into paragraphs
    header_indices = []
    for idx, ch in enumerate(children):
        if not isinstance(ch, dict):
            continue
        if ch.get('type') == 'paragraphName':
            header_indices.append(idx)

    paragraphs = []

    if header_indices:
        for i, header_idx in enumerate(header_indices):
            start_idx = header_idx
            end_idx = header_indices[i + 1] if i + 1 < len(header_indices) else len(children)
            para_children = children[start_idx:end_idx]

            header_node = children[header_idx]
            para_name_text = None
            for sub in header_node.get('children', []):
                if isinstance(sub, dict) and sub.get('type') in ['cobolWord', 'dataName', 'identifier', 'word']:
                    if sub.get('text'):
                        para_name_text = sub['text'].strip().rstrip('.')
                        break

            first = para_children[0]
            last = para_children[-1]
            paragraph_node = {
                'type': 'paragraph',
                'startLine': first.get('startLine', normalized.get('startLine', 1)),
                'startColumn': first.get('startColumn', normalized.get('startColumn', 1)),
                'endLine': last.get('endLine', normalized.get('endLine', 1)),
                'endColumn': last.get('endColumn', normalized.get('endColumn', 1)),
                'children': para_children,
            }

            if para_name_text:
                paragraph_node['name'] = para_name_text

            paragraphs.append(paragraph_node)

        normalized['children'] = paragraphs
        return normalized

    # 3) Fallback: no paragraphName → create single MAIN paragraph (old behaviour)
    statements = []
    for ch in children:
        if not isinstance(ch, dict):
            continue
        t = ch.get('type', '').lower()
        if t not in ['.', 'period', 'comment', 'comment_entry', 'paragraphName']:
            statements.append(ch)

    if not statements:
        return normalized

    default_paragraph = {
        'type': 'paragraph',
        'startLine': normalized.get('startLine', 1),
        'startColumn': normalized.get('startColumn', 1),
        'endLine': normalized.get('endLine', 1),
        'endColumn': normalized.get('endColumn', 1),
        'children': [],
    }

    paragraph_name_node = {
        'type': 'paragraphName',
        'startLine': default_paragraph['startLine'],
        'startColumn': default_paragraph['startColumn'],
        'endLine': default_paragraph['startLine'],
        'endColumn': default_paragraph['startColumn'],
        'children': [{
            'type': 'cobolWord',
            'text': 'MAIN',
            'startLine': default_paragraph['startLine'],
            'startColumn': default_paragraph['startColumn'],
            'endLine': default_paragraph['startLine'],
            'endColumn': default_paragraph['startColumn'],
        }],
    }

    default_paragraph['children'].append(paragraph_name_node)
    default_paragraph['children'].extend(statements)

    normalized['children'] = [default_paragraph]
    return normalized



def convert_to_cobol_ast_format(tree_dict, source_code):
    """
    Convert tree-sitter AST to our COBOL AST format.
    
    Expected format:
    {
      "type": "startRule",
      "children": [
        {
          "type": "compilationUnit",
          "children": [
            {
              "type": "programUnit",
              "children": [
                {
                  "type": "identificationDivision",
                  ...
                },
                {
                  "type": "dataDivision",
                  ...
                },
                {
                  "type": "procedureDivision",
                  ...
                }
              ]
            }
          ]
        }
      ]
    }
    """
    # Normalize the entire tree
    normalized_tree = normalize_node(tree_dict, source_code)
    
    
    
    # Extract divisions and sections
    divisions = []
    program_name_container = {'name': None}
    
    def extract_divisions(node, parent_type=None):
        """Extract divisions from the tree"""
        if not isinstance(node, dict):
            return
        
        node_type = node.get('type', '').lower()
        
        # Check for divisions
        if 'identification' in node_type and 'division' in node_type:
            div = normalize_node(node, source_code)
            div['type'] = 'identificationDivision'
            divisions.append(div)
            # Extract program name
            program_name_val = extract_program_name(node)
            if program_name_val:
                program_name_container['name'] = program_name_val
            return
        elif 'environment' in node_type and 'division' in node_type:
            div = normalize_node(node, source_code)
            div['type'] = 'environmentDivision'
            divisions.append(div)
            return
        elif 'data' in node_type and 'division' in node_type:
            div = normalize_node(node, source_code)
            div['type'] = 'dataDivision'
            # Transform data_description nodes within data division
            #div = transform_data_division(div, source_code)
            divisions.append(div)
            return
        elif 'procedure' in node_type and 'division' in node_type:
            div = normalize_node(node, source_code)
            div['type'] = 'procedureDivision'
            # Transform to ensure paragraphs exist
            div = transform_procedure_division(div, source_code)
            divisions.append(div)
            return
        
        # Recurse into children
        children = node.get('children', [])
        for child in children:
            extract_divisions(child, node_type)
    
    # Extract divisions from normalized tree
    # Also search the original tree_dict in case normalized_tree doesn't have them
    extract_divisions(normalized_tree)
    
    # If no divisions found, try searching the original tree_dict more thoroughly
    if not divisions:
        # More aggressive search - look through all nodes
        def deep_find_divisions(node, depth=0, max_depth=20):
            """Deep search for division-like nodes"""
            if depth > max_depth or not isinstance(node, dict):
                return
            
            node_type = node.get('type', '').lower()
            
            # Look for division keywords in node type or text
            text = node.get('text', '')
            text_lower = text.lower() if text else ''
            
            # Check node type
            if ('identification' in node_type or 'identification' in text_lower) and 'division' in (node_type + text_lower):
                div = normalize_node(node, source_code)
                div['type'] = 'identificationDivision'
                if div not in divisions:
                    divisions.append(div)
            elif ('environment' in node_type or 'environment' in text_lower) and 'division' in (node_type + text_lower):
                div = normalize_node(node, source_code)
                div['type'] = 'environmentDivision'
                if div not in divisions:
                    divisions.append(div)
            elif ('data' in node_type or 'data' in text_lower) and 'division' in (node_type + text_lower):
                div = normalize_node(node, source_code)
                div['type'] = 'dataDivision'
                if div not in divisions:
                    divisions.append(div)
            elif ('procedure' in node_type or 'procedure' in text_lower) and 'division' in (node_type + text_lower):
                div = normalize_node(node, source_code)
                div['type'] = 'procedureDivision'
                if div not in divisions:
                    divisions.append(div)
            
            # Recurse into children
            children = node.get('children', [])
            for child in children:
                deep_find_divisions(child, depth+1, max_depth)
        
        # Search both trees
        deep_find_divisions(tree_dict, max_depth=30)
        if not divisions:
            deep_find_divisions(normalized_tree, max_depth=30)
    
    # Build program unit with divisions as children
    program_unit = {
        'type': 'programUnit',
        'startLine': normalized_tree.get('startLine', 1),
        'startColumn': normalized_tree.get('startColumn', 1),
        'endLine': normalized_tree.get('endLine', len(source_code.splitlines())),
        'endColumn': normalized_tree.get('endColumn', 1),
        'children': divisions
    }
    
    # Add program name if found
    if program_name_container['name']:
        program_unit['name'] = program_name_container['name']
    
    # Build compilation unit
    compilation_unit = {
        'type': 'compilationUnit',
        'startLine': program_unit['startLine'],
        'startColumn': program_unit['startColumn'],
        'endLine': program_unit['endLine'],
        'endColumn': program_unit['endColumn'],
        'children': [program_unit]
    }
    
    # Build root startRule
    start_rule = {
        'type': 'startRule',
        'children': [compilation_unit]
    }
    
    return start_rule


def parse_cobol_file(input_file, output_file=None):
    """
    Parse COBOL file and return AST
    """
    try:
        # --------- Language library resolution (IMPROVED) ----------
        # 1. Allow override via environment variable
        lib_candidates = []
        env_lib = os.getenv("COBOL_TS_LIB")
        if env_lib:
            lib_candidates.append(Path(env_lib))

        # 2. Common default locations
        here = Path(__file__).parent
        lib_candidates.extend([
            Path("build/cobol.so"),
            here / "build" / "cobol.so",
            here / "tree-sitter-cobol.so",
        ])

        lib_path = None
        for cand in lib_candidates:
            if cand.exists():
                lib_path = cand
                break

        if lib_path is None:
            raise FileNotFoundError(
                f"Language library not found. Tried: {[str(p) for p in lib_candidates]}"
            )

        # The language name might vary - try env override first, then common defaults
        env_lang = os.getenv("COBOL_TS_LANG")
        lang_candidates = []
        if env_lang:
            lang_candidates.append(env_lang)
        lang_candidates.extend(['COBOL', 'cobol', 'tree_sitter_cobol', 'tree-sitter-cobol'])

        COBOL = None
        last_err = None
        for lang_name in lang_candidates:
            try:
                COBOL = Language(str(lib_path), lang_name)
                break
            except Exception as e:
                last_err = e
                continue

        if COBOL is None:
            raise RuntimeError(
                f"Unable to load COBOL language from {lib_path} "
                f"using names {lang_candidates}. Last error: {last_err}"
            )
        
        # Create parser
        parser = Parser()
        parser.set_language(COBOL)
        
        # Read COBOL source
        input_path = Path(input_file)
        if not input_path.exists():
            return {
                'success': False,
                'error': f'Input file not found: {input_file}',
                'ast': None
            }
        
        with open(input_path, 'rb') as f:
            source_bytes  = f.read()
        
        # Calculate source line count (needed for coverage check later)
        source_text = source_bytes.decode('utf-8', errors='replace')
        source_lines = source_text.splitlines()
        source_line_count = len(source_lines)
        
        # Parse with error recovery - try to parse the entire file
        tree = parser.parse(source_bytes )
        
        # Check for parsing errors
        has_errors = tree.root_node.has_error
        
        # If errors detected, try chunk-based parsing to recover remaining lines
        if has_errors:
            # First, find where parsing stopped
            tree_dict_temp = node_to_dict(tree.root_node, source_bytes)
            
            def find_max_parsed_line(node, max_line=0):
                """Find the maximum line number successfully parsed"""
                if not isinstance(node, dict):
                    return max_line
                if 'endLine' in node:
                    max_line = max(max_line, node.get('endLine', 0))
                for child in node.get('children', []):
                    max_line = find_max_parsed_line(child, max_line)
                return max_line
            
            max_parsed_line = find_max_parsed_line(tree_dict_temp)
            
            # If we haven't parsed the full file, try to parse the remaining portion
            if max_parsed_line < source_line_count - 2:  # Allow 2 line margin
                # Try to parse remaining lines as a separate chunk
                # Start from a few lines before the error to get context
                recovery_start_line = max(0, max_parsed_line - 2)
                recovery_start_byte = len('\n'.join(source_lines[:recovery_start_line]).encode('utf-8'))
                if recovery_start_line > 0:
                    recovery_start_byte += len('\n'.encode('utf-8'))  # Add newline after previous line
                
                remaining_bytes = source_bytes[recovery_start_byte:]
                
                if len(remaining_bytes) > 0:
                    # Try parsing the remaining portion
                    try:
                        recovery_tree = parser.parse(remaining_bytes)
                        
                        # If recovery parsing succeeded, merge the trees
                        if recovery_tree and recovery_tree.root_node:
                            # Convert recovery tree to dict
                            recovery_dict = node_to_dict(recovery_tree.root_node, remaining_bytes)
                            
                            # Adjust line numbers in recovery tree to match original source
                            def adjust_line_numbers(node, line_offset):
                                """Adjust line numbers in the recovery tree"""
                                if not isinstance(node, dict):
                                    return node
                                
                                adjusted = dict(node)
                                if 'startLine' in adjusted:
                                    adjusted['startLine'] = adjusted['startLine'] + line_offset
                                if 'endLine' in adjusted:
                                    adjusted['endLine'] = adjusted['endLine'] + line_offset
                                
                                if 'children' in adjusted:
                                    adjusted['children'] = [
                                        adjust_line_numbers(child, line_offset)
                                        for child in adjusted['children']
                                    ]
                                
                                return adjusted
                            
                            # Adjust line numbers for recovery tree
                            recovery_dict_adjusted = adjust_line_numbers(recovery_dict, recovery_start_line)
                            
                            # Merge trees by combining their children
                            # Create a new root that contains both parsed portions
                            original_dict = tree_dict_temp
                            
                            # Find the root's children in both trees
                            original_children = original_dict.get('children', [])
                            recovery_children = recovery_dict_adjusted.get('children', [])
                            
                            # Merge children - append recovery children to original
                            merged_children = original_children + recovery_children
                            
                            # Create merged root
                            merged_root = {
                                'type': original_dict.get('type', 'source_file'),
                                'startLine': original_dict.get('startLine', 1),
                                'endLine': max(
                                    original_dict.get('endLine', 0),
                                    recovery_dict_adjusted.get('endLine', 0)
                                ),
                                'startColumn': original_dict.get('startColumn', 1),
                                'endColumn': original_dict.get('endColumn', 1),
                                'startIndex': original_dict.get('startIndex', 0),
                                'endIndex': recovery_dict_adjusted.get('endIndex', len(source_bytes)),
                                'children': merged_children
                            }
                            
                            # Use merged tree
                            tree_dict = merged_root
                            tree = type('obj', (object,), {
                                'root_node': type('obj', (object,), {
                                    'has_error': recovery_tree.root_node.has_error
                                })()
                            })()
                            has_errors = tree.root_node.has_error  # Update error status
                            
                    except Exception as recovery_error:
                        # Recovery parsing failed - use original tree
                        pass
        
        # Find where parsing stopped (if there are errors)
        parse_error_line = None
        parse_error_message = None
        if has_errors:
            # Try to find the error node - tree-sitter marks error nodes with type "ERROR"
            def find_error_node(node, depth=0, max_depth=20):
                """Find the first ERROR node in the tree"""
                if depth > max_depth:
                    return None
                if not isinstance(node, dict):
                    return None
                if node.get('type') == 'ERROR':
                    return node
                children = node.get('children', [])
                for child in children:
                    error_node = find_error_node(child, depth + 1, max_depth)
                    if error_node:
                        return error_node
                return None
            
            # Use tree_dict if it was created during recovery, otherwise create it
            if 'tree_dict' not in locals():
                tree_dict_temp = node_to_dict(tree.root_node, source_bytes)
            else:
                tree_dict_temp = tree_dict
            
            error_node = find_error_node(tree_dict_temp)
            
            if error_node:
                parse_error_line = error_node.get('startLine', error_node.get('endLine'))
                # Try to extract the problematic text
                error_text = error_node.get('text', '')
                if error_text:
                    # Get first 50 chars of error text
                    error_preview = error_text[:50].replace('\n', ' ').replace('\r', ' ')
                    parse_error_message = f"Parse error at line {parse_error_line}: {error_preview}..."
                else:
                    parse_error_message = f"Parse error detected at line {parse_error_line}"
            else:
                # No explicit ERROR node, but has_error is true - parsing may have stopped early
                # Find the last successfully parsed line
                def find_max_line(node, max_line=0):
                    if not isinstance(node, dict):
                        return max_line
                    if 'endLine' in node:
                        max_line = max(max_line, node.get('endLine', 0))
                    for child in node.get('children', []):
                        max_line = find_max_line(child, max_line)
                    return max_line
                
                max_parsed_line = find_max_line(tree_dict_temp)
                parse_error_line = max_parsed_line + 1 if max_parsed_line > 0 else None
                
                parse_error_message = f"Parsing stopped early (last parsed line: {max_parsed_line})"
                
                # Check if recovery was already attempted in the first block
                if 'tree_dict' not in locals() or (tree_dict_temp == tree_dict if 'tree_dict' in locals() else True):
                    # Recovery not attempted yet, try it now
                    if max_parsed_line > 0 and max_parsed_line < source_line_count - 2:
                        recovery_attempted = True
                        # Calculate byte offset for remaining content
                        # Find the byte position after the last successfully parsed line
                        lines_before_error = source_lines[:max_parsed_line]
                        if lines_before_error:
                            # Calculate bytes up to and including the newline after last parsed line
                            text_before = '\n'.join(lines_before_error)
                            if max_parsed_line < len(source_lines):
                                # Include the newline after the last parsed line
                                recovery_start_byte = len((text_before + '\n').encode('utf-8'))
                            else:
                                recovery_start_byte = len(text_before.encode('utf-8'))
                        else:
                            recovery_start_byte = 0
                        
                        remaining_bytes = source_bytes[recovery_start_byte:]
                        
                        if len(remaining_bytes) > 10:  # Only try if there's substantial content
                            try:
                                # Try parsing the remaining portion
                                recovery_tree = parser.parse(remaining_bytes)
                                
                                if recovery_tree and recovery_tree.root_node:
                                    # Convert both trees to dicts
                                    original_dict = tree_dict_temp
                                    recovery_dict = node_to_dict(recovery_tree.root_node, remaining_bytes)
                                    
                                    # Adjust line numbers in recovery tree
                                    def adjust_line_numbers(node, line_offset):
                                        """Adjust line numbers in the recovery tree"""
                                        if not isinstance(node, dict):
                                            return node
                                        
                                        adjusted = dict(node)
                                        if 'startLine' in adjusted:
                                            adjusted['startLine'] = adjusted['startLine'] + line_offset
                                        if 'endLine' in adjusted:
                                            adjusted['endLine'] = adjusted['endLine'] + line_offset
                                        
                                        if 'children' in adjusted:
                                            adjusted['children'] = [
                                                adjust_line_numbers(child, line_offset)
                                                for child in adjusted['children']
                                            ]
                                        
                                        return adjusted
                                    
                                    # Adjust recovery tree line numbers
                                    recovery_dict_adjusted = adjust_line_numbers(recovery_dict, max_parsed_line)
                                    
                                    # Merge the trees by combining children at root level
                                    original_children = original_dict.get('children', [])
                                    recovery_children = recovery_dict_adjusted.get('children', [])
                                    
                                    # Create merged root with combined children
                                    merged_children = original_children + recovery_children
                                    
                                    merged_root = {
                                        'type': original_dict.get('type', 'source_file'),
                                        'startLine': original_dict.get('startLine', 1),
                                        'endLine': max(
                                            original_dict.get('endLine', 0),
                                            recovery_dict_adjusted.get('endLine', 0)
                                        ),
                                        'startColumn': original_dict.get('startColumn', 1),
                                        'endColumn': original_dict.get('endColumn', 1),
                                        'startIndex': original_dict.get('startIndex', 0),
                                        'endIndex': len(source_bytes),
                                        'children': merged_children
                                    }
                                    
                                    # Use merged tree instead of original
                                    tree_dict = merged_root
                                    
                                    # Update error status - still has errors but recovered more content
                                    has_errors = recovery_tree.root_node.has_error
                                    parse_error_message = f"Parsing recovered: original stopped at line {max_parsed_line}, recovered up to line {recovery_dict_adjusted.get('endLine', max_parsed_line)}"
                                    
                            except Exception as recovery_error:
                                # Recovery failed - use original tree
                                recovery_attempted = False
                                pass
        
        # Convert to dict using bytes (if not already done during recovery)
        if 'tree_dict' not in locals():
            tree_dict = node_to_dict(tree.root_node, source_bytes)
        
        # Apply IF block transformation if available
        if_blocks_transformed = 0
        if IF_TRANSFORMATION_AVAILABLE:
            try:
                # Transform flat IF blocks to nested structure
                if_blocks = transform_if_blocks_manual(tree.root_node, source_bytes)
                if if_blocks:
                    # Build nested AST with transformed IF blocks
                    tree_dict = build_nested_ast(tree.root_node, source_bytes, if_blocks)
                    if_blocks_transformed = len(if_blocks)
            except Exception as transform_error:
                # Log but don't fail - continue with original tree_dict
                import logging
                logger = SystemLogger("parsers.tree_sitter_cobol.Cobol_parser_tree_sitter")
                logger.warning(f"IF block transformation failed: {transform_error}. Continuing with flat structure.")
        
        # Check if AST coverage is incomplete
        def find_ast_end_line(node, max_line=0):
            """Find the maximum endLine in the AST"""
            if not isinstance(node, dict):
                return max_line
            if 'endLine' in node:
                max_line = max(max_line, node.get('endLine', 0))
            for child in node.get('children', []):
                max_line = find_ast_end_line(child, max_line)
            return max_line
        
        ast_end_line = find_ast_end_line(tree_dict)
        coverage_incomplete = source_line_count > 0 and ast_end_line < source_line_count - 5  # Allow 5 lines margin
        
        # Convert to our AST format
        ast_json = convert_to_cobol_ast_format(tree_dict, source_bytes)
        
        # Build result
        result = {
            'success': True,
            'ast': ast_json,
            'metadata': {
                'parser': 'tree-sitter-cobol-python',
                'source_file': str(input_file),
                'ast_file': str(output_file) if output_file else None,
                'lines_parsed': source_line_count,
                'has_errors': has_errors,
                'ast_end_line': ast_end_line,
                'source_line_count': source_line_count,
                'coverage_incomplete': coverage_incomplete,
                'if_blocks_transformed': if_blocks_transformed if IF_TRANSFORMATION_AVAILABLE else 0
            }
        }
        
        # Add error details if parsing had errors
        if has_errors:
            result['metadata']['parse_error_line'] = parse_error_line
            result['metadata']['parse_error_message'] = parse_error_message
            if coverage_incomplete:
                missing_lines = source_line_count - ast_end_line
                result['metadata']['parse_warning'] = (
                    f"Parser encountered errors and stopped at line {ast_end_line} "
                    f"(missing {missing_lines} lines, {((missing_lines/source_line_count)*100):.1f}% of file). "
                    f"Error: {parse_error_message}"
                )
        
        # Save to output file if specified
        if output_file:
            output_path = Path(output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(result, f, indent=2)
        
        return result
        
    except Exception as e:
        import traceback
        error_result = {
            'success': False,
            'error': str(e),
            'traceback': traceback.format_exc(),
            'ast': None
        }
        return error_result


def main():
    """
    Main entry point
    """
    import argparse
    
    parser = argparse.ArgumentParser(description='Parse COBOL code using tree-sitter')
    parser.add_argument('input', nargs='?', help='Input COBOL file path',
                        default=os.environ.get('COBOL_SOURCE', '/data/input.cob'))
    parser.add_argument('-o', '--output', help='Output AST JSON file path')
    
    args = parser.parse_args()
    
    result = parse_cobol_file(args.input, args.output)
    
    # Always write result to output file if specified, even on error
    if args.output:
        try:
            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(result, f, indent=2)
        except Exception as write_error:
            # If we can't write to file, log to stderr
            print(f"Warning: Could not write to output file: {write_error}", file=sys.stderr)
    
    if result['success']:
        # Output result to stdout
        print(json.dumps(result, indent=2))
        sys.exit(0)
    else:
        # Output error to stderr
        print(json.dumps(result, indent=2), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()

