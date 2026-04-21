#!/usr/bin/env python3
"""
Detailed per-file accuracy report comparing source vs IR output.
"""
import json, re, os, sys
from pathlib import Path

INPUT_BASE = "/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main 2/src"
OUTPUT_BASE = "/Users/raghav/Downloads/code_wiki_artifacts_aa53842d-4e4c-46a4-afef-1556323a9c9d/analysis"

def find_sources():
    sources = {}
    for root, dirs, files in os.walk(os.path.join(INPUT_BASE, "programs")):
        for f in files:
            if f.endswith('.cbl'):
                name = f.replace('.cbl', '')
                sources[name] = os.path.join(root, f)
    for root, dirs, files in os.walk(os.path.join(INPUT_BASE, "templates")):
        for f in files:
            if f.endswith('.cbl'):
                name = f.replace('.cbl', '')
                sources[name] = os.path.join(root, f)
    return sources

def analyze_source(src_path):
    with open(src_path, encoding='utf-8', errors='ignore') as f:
        lines = f.read().split('\n')
    
    info = {
        'lines': len(lines),
        'paragraphs': [],
        'data_items_01': [],
        'exec_sql_count': 0,
        'exec_cics_count': 0,
        'calls': [],
        'copybooks': [],
        'has_file_section': False,
        'has_linkage': False,
        'has_working_storage': False,
        'performs': [],
        'category': 'batch',
    }
    
    in_procedure = False
    for line in lines:
        stripped = line.strip().upper()
        if not stripped or (len(line) > 6 and line[6] == '*'):
            continue
        if 'PROCEDURE DIVISION' in stripped:
            in_procedure = True
        if 'FILE SECTION' in stripped:
            info['has_file_section'] = True
        if 'LINKAGE SECTION' in stripped:
            info['has_linkage'] = True
        if 'WORKING-STORAGE SECTION' in stripped:
            info['has_working_storage'] = True
        if 'EXEC SQL' in stripped and 'DECLARE SECTION' not in stripped:
            info['exec_sql_count'] += 1
        if 'EXEC CICS' in stripped:
            info['exec_cics_count'] += 1
        m = re.match(r'^\s*01\s+([A-Z0-9][\w-]*)', stripped)
        if m:
            info['data_items_01'].append(m.group(1))
        m = re.match(r".*CALL\s+['\"]([^'\"]+)['\"]", stripped)
        if m:
            info['calls'].append(m.group(1))
        m = re.match(r'^\s*COPY\s+([A-Z0-9][\w-]*)', stripped)
        if m:
            info['copybooks'].append(m.group(1))
        if in_procedure:
            m = re.match(r'^.{6}\s{1,2}([A-Z0-9][A-Z0-9-]+)\.\s*$', line.upper())
            if m and not any(kw in m.group(1) for kw in ['PIC', 'VALUE', 'COMP', 'SECTION']):
                info['paragraphs'].append(m.group(1))
        m = re.match(r'.*PERFORM\s+([A-Z0-9][A-Z0-9-]+)', stripped)
        if m and m.group(1) not in ['UNTIL', 'VARYING', 'WITH', 'TIMES']:
            info['performs'].append(m.group(1))
    
    if info['exec_cics_count'] > 0:
        info['category'] = 'online-cics'
    elif info['exec_sql_count'] > 0:
        info['category'] = 'batch-db2'
    elif info['has_file_section']:
        info['category'] = 'batch-file'
    else:
        info['category'] = 'batch'
    
    info['calls'] = sorted(list(set(info['calls'])))
    info['copybooks'] = sorted(list(set(info['copybooks'])))
    info['performs'] = sorted(list(set(info['performs'])))
    info['paragraphs'] = sorted(list(set(info['paragraphs'])))
    info['data_items_01'] = sorted(list(set(info['data_items_01'])))
    return info

def analyze_ir(output_dir):
    ir_path = os.path.join(output_dir, 'ir', 'IR.json')
    if not os.path.exists(ir_path):
        return None
    
    with open(ir_path, encoding='utf-8') as f:
        ir = json.load(f)
    
    info = {
        'paragraphs': [],
        'records': [],
        'sql_count': 0,
        'sql_types': [],
        'sql_tables': [],
        'calls': [],
        'copybooks': [],
        'classification': ir.get('classification', {}),
        'stypes': [],
    }
    
    cf = ir.get('control_flow', {})
    for p in cf.get('paragraphs', []):
        info['paragraphs'].append(p.get('name', ''))
        for s in p.get('statements', []):
            stype = s.get('stype')
            if stype and stype not in info['stypes']:
                info['stypes'].append(stype)
    
    dm = ir.get('data_model', {})
    for rec in dm.get('records', []):
        info['records'].append(rec.get('name', ''))
    
    meta = ir.get('metadata', {})
    info['calls'] = meta.get('called_programs', []) or []
    info['copybooks'] = meta.get('copybook_dependencies', []) or []
    sql_meta = meta.get('sql_statements', {})
    if sql_meta:
        info['sql_count'] = sql_meta.get('count', 0)
        info['sql_types'] = sql_meta.get('types', [])
        info['sql_tables'] = sql_meta.get('tables', [])
    
    info['paragraphs'] = sorted(info['paragraphs'])
    info['records'] = sorted(info['records'])
    info['calls'] = sorted(info['calls'])
    info['copybooks'] = sorted(info['copybooks'])
    info['stypes'] = sorted(info['stypes'])
    return info

def has_full_artifacts(output_dir):
    required = ['ast', 'ir', 'summary', 'preprocessed']
    for d in required:
        p = os.path.join(output_dir, d)
        if not os.path.isdir(p):
            return False
        if not os.listdir(p):
            return False
    return True

def print_program_report(prog_name, src_path, out_dir):
    print("\n" + "=" * 100)
    print(f"PROGRAM: {prog_name}")
    print("=" * 100)
    
    if not src_path:
        print("⚠️  NO SOURCE FILE FOUND (template or generated)")
        if out_dir:
            ir_info = analyze_ir(out_dir)
            if ir_info:
                print(f"\n✓ IR Output exists:")
                print(f"  Paragraphs: {len(ir_info['paragraphs'])}")
                print(f"  Records: {len(ir_info['records'])}")
                print(f"  Statement types: {', '.join(ir_info['stypes'][:10])}")
        return
    
    src_info = analyze_source(src_path)
    file_size = os.path.getsize(src_path)
    
    print(f"\n📄 SOURCE: {src_path}")
    print(f"  Lines: {src_info['lines']}")
    print(f"  Size: {file_size} bytes")
    print(f"  Category: {src_info['category']}")
    
    if not out_dir:
        print("\n❌ NO OUTPUT FOUND")
        return
    
    full = has_full_artifacts(out_dir)
    ir_info = analyze_ir(out_dir)
    
    print(f"\n📦 OUTPUT: {out_dir}")
    print(f"  Artifacts: {'FULL (ast+ir+summary+preprocessed)' if full else 'PARTIAL'}")
    
    if not ir_info:
        print("  ❌ No IR.json found")
        return
    
    # Paragraphs comparison
    print(f"\n🔹 PARAGRAPHS:")
    src_paras = set(src_info['paragraphs'])
    ir_paras = set(ir_info['paragraphs'])
    matched = src_paras & ir_paras
    missing = src_paras - ir_paras
    extra = ir_paras - src_paras
    
    print(f"  Source: {len(src_paras)} | IR: {len(ir_paras)} | Matched: {len(matched)}")
    if matched:
        print(f"  ✓ Matched: {', '.join(sorted(matched))}")
    if missing:
        print(f"  ⚠️  Missing in IR: {', '.join(sorted(missing))}")
    if extra:
        print(f"  ℹ️  Extra in IR: {', '.join(sorted(extra))}")
    
    # Data items comparison
    print(f"\n🔹 DATA ITEMS (01-level):")
    src_data = src_info['data_items_01']
    ir_data = ir_info['records']
    print(f"  Source: {len(src_data)} | IR: {len(ir_data)}")
    if src_data:
        print(f"  Source items: {', '.join(src_data[:10])}{' ...' if len(src_data) > 10 else ''}")
    if ir_data:
        print(f"  IR records: {', '.join(ir_data[:10])}{' ...' if len(ir_data) > 10 else ''}")
    
    # SQL comparison
    print(f"\n🔹 SQL/CICS:")
    print(f"  Source EXEC SQL: {src_info['exec_sql_count']}")
    print(f"  Source EXEC CICS: {src_info['exec_cics_count']}")
    print(f"  IR SQL extracted: {ir_info['sql_count']}")
    if ir_info['sql_types']:
        print(f"  IR SQL types: {', '.join(ir_info['sql_types'])}")
    if ir_info['sql_tables']:
        print(f"  IR SQL tables: {', '.join(ir_info['sql_tables'])}")
    
    # CALL comparison
    print(f"\n🔹 CALL TARGETS:")
    src_calls = set(src_info['calls'])
    ir_calls = set(ir_info['calls'])
    matched_calls = src_calls & ir_calls
    missing_calls = src_calls - ir_calls
    
    print(f"  Source: {len(src_calls)} | IR: {len(ir_calls)} | Matched: {len(matched_calls)}")
    if src_calls:
        print(f"  Source calls: {', '.join(sorted(src_calls))}")
    if ir_calls:
        print(f"  IR calls: {', '.join(sorted(ir_calls))}")
    if missing_calls:
        print(f"  ⚠️  Missing in IR: {', '.join(sorted(missing_calls))}")
    
    # Copybooks comparison
    print(f"\n🔹 COPYBOOKS:")
    src_copy = set(src_info['copybooks'])
    ir_copy = set(ir_info['copybooks'])
    print(f"  Source COPY: {len(src_copy)} | IR: {len(ir_copy)}")
    if src_copy:
        print(f"  Source: {', '.join(sorted(src_copy))}")
    if ir_copy:
        print(f"  IR: {', '.join(sorted(ir_copy))}")
    
    # Statement types
    print(f"\n🔹 IR STATEMENT TYPES:")
    print(f"  {', '.join(ir_info['stypes'])}")
    
    # Classification
    print(f"\n🔹 CLASSIFICATION:")
    cls = ir_info['classification']
    print(f"  Execution: {', '.join(cls.get('execution_environment', []))}")
    print(f"  Data access: {', '.join(cls.get('data_access', []))}")
    print(f"  Role: {cls.get('functional_role', 'N/A')}")
    print(f"  Model: {cls.get('programming_model', 'N/A')}")
    if cls.get('hybrid'):
        print(f"  Hybrid: {', '.join(cls['hybrid'])}")

def main():
    sources = find_sources()
    output_dirs = {}
    for d in os.listdir(OUTPUT_BASE):
        full = os.path.join(OUTPUT_BASE, d)
        if os.path.isdir(full) and d.startswith('batch_'):
            prog_name = d.replace('batch_', '')
            output_dirs[prog_name] = full
    
    all_progs = sorted(set(list(sources.keys()) + list(output_dirs.keys())))
    
    print("DETAILED ACCURACY REPORT")
    print(f"Total programs: {len(all_progs)}")
    print(f"Source files: {len(sources)}")
    print(f"Output dirs: {len(output_dirs)}")
    
    for prog_name in all_progs:
        src_path = sources.get(prog_name)
        out_dir = output_dirs.get(prog_name)
        print_program_report(prog_name, src_path, out_dir)
    
    print("\n" + "=" * 100)
    print("END OF REPORT")
    print("=" * 100)

if __name__ == '__main__':
    main()
