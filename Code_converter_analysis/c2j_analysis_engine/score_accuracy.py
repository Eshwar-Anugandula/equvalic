#!/usr/bin/env python3
"""
Accuracy Scoring: Compare COBOL source files against IR output.
Scores each program on multiple dimensions.
"""
import json, re, os, sys
from pathlib import Path
from collections import defaultdict

INPUT_BASE = "/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main 2/src"
OUTPUT_BASE = "/Users/raghav/Downloads/code_wiki_artifacts_25eef16e-e83c-4031-8c74-709bc27b6bc0/analysis"

# Build source map: program_name -> source_path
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
    """Extract ground truth metrics from COBOL source."""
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

    info['calls'] = list(set(info['calls']))
    info['copybooks'] = list(set(info['copybooks']))
    info['performs'] = list(set(info['performs']))
    return info


def analyze_ir(output_dir):
    """Extract metrics from IR output for comparison."""
    ir_path = os.path.join(output_dir, 'ir', 'IR.json')
    if not os.path.exists(ir_path):
        return None

    with open(ir_path, encoding='utf-8') as f:
        ir = json.load(f)

    info = {
        'paragraphs': [],
        'records': 0,
        'sql_count': 0,
        'sql_in_cf': 0,
        'calls': [],
        'copybooks': [],
        'classification': ir.get('classification', {}),
        'stypes': set(),
    }

    # Paragraphs from control flow
    cf = ir.get('control_flow', {})
    for p in cf.get('paragraphs', []):
        info['paragraphs'].append(p.get('name', ''))
        for s in p.get('statements', []):
            info['stypes'].add(s.get('stype'))
            if s.get('stype') == 'SQL':
                info['sql_in_cf'] += 1

    # Data model records
    dm = ir.get('data_model', {})
    info['records'] = len(dm.get('records', []))

    # Metadata
    meta = ir.get('metadata', {})
    info['calls'] = meta.get('called_programs', []) or []
    info['copybooks'] = meta.get('copybook_dependencies', []) or []
    sql_meta = meta.get('sql_statements', {})
    if sql_meta:
        info['sql_count'] = sql_meta.get('count', 0)

    info['stypes'] = list(info['stypes'])
    return info


def score_program(src_info, ir_info):
    """Score a single program across dimensions. Returns dict of dimension scores."""
    scores = {}

    # 1. Paragraph coverage
    src_paras = set(src_info['paragraphs'])
    ir_paras = set(ir_info['paragraphs'])
    if src_paras:
        matched = src_paras & ir_paras
        scores['paragraphs'] = (len(matched) / len(src_paras)) * 100
        scores['para_detail'] = f"{len(matched)}/{len(src_paras)}"
    else:
        scores['paragraphs'] = 100.0 if not ir_paras else 50.0
        scores['para_detail'] = f"0/0"

    # 2. Data items (01-level in source vs records in IR)
    src_data = len(src_info['data_items_01'])
    ir_data = ir_info['records']
    if src_data > 0:
        scores['data_items'] = min((ir_data / src_data) * 100, 100)
        scores['data_detail'] = f"{ir_data}/{src_data}"
    else:
        scores['data_items'] = 100.0
        scores['data_detail'] = f"{ir_data}/0"

    # 3. SQL extraction
    src_sql = src_info['exec_sql_count']
    ir_sql = ir_info['sql_count']
    if src_sql > 0:
        scores['sql'] = min((ir_sql / src_sql) * 100, 100)
        scores['sql_detail'] = f"{ir_sql}/{src_sql}"
    else:
        scores['sql'] = 100.0  # no SQL expected, none found = perfect
        scores['sql_detail'] = f"-"

    # 4. CALL targets
    src_calls = set(src_info['calls'])
    ir_calls = set(ir_info['calls'])
    if src_calls:
        matched = src_calls & ir_calls
        scores['calls'] = (len(matched) / len(src_calls)) * 100
        scores['call_detail'] = f"{len(matched)}/{len(src_calls)}"
    else:
        scores['calls'] = 100.0
        scores['call_detail'] = f"-"

    # 5. Statement type richness (does IR capture diverse statement types?)
    expected_types = {'MOVE', 'IF', 'PERFORM'}
    ir_types = set(ir_info['stypes'])
    if ir_types:
        richness = len(ir_types)
        scores['stmt_richness'] = min(richness * 10, 100)  # 10+ types = 100%
        scores['richness_detail'] = f"{richness} types"
    else:
        scores['stmt_richness'] = 0
        scores['richness_detail'] = "0 types"

    # Overall weighted score
    weights = {'paragraphs': 30, 'data_items': 25, 'sql': 20, 'calls': 15, 'stmt_richness': 10}
    total = sum(scores[k] * weights[k] for k in weights) / sum(weights.values())
    scores['overall'] = total

    return scores


def has_full_artifacts(output_dir):
    """Check if program has full artifacts (ast + ir + summary + preprocessed)."""
    required = ['ast', 'ir', 'summary', 'preprocessed']
    for d in required:
        p = os.path.join(output_dir, d)
        if not os.path.isdir(p):
            return False
        if not os.listdir(p):
            return False
    return True


def main():
    sources = find_sources()
    output_dirs = {}
    for d in os.listdir(OUTPUT_BASE):
        full = os.path.join(OUTPUT_BASE, d)
        if os.path.isdir(full) and d.startswith('batch_'):
            prog_name = d.replace('batch_', '')
            output_dirs[prog_name] = full

    results = []
    for prog_name in sorted(set(list(sources.keys()) + list(output_dirs.keys()))):
        src_path = sources.get(prog_name)
        out_dir = output_dirs.get(prog_name)

        if not src_path:
            # Template or generated — skip source analysis
            if out_dir:
                ir_info = analyze_ir(out_dir)
                if ir_info:
                    results.append({
                        'name': prog_name, 'category': 'template',
                        'has_source': False, 'has_output': True,
                        'full_artifacts': has_full_artifacts(out_dir),
                        'scores': None, 'ir_info': ir_info
                    })
            continue

        src_info = analyze_source(src_path)
        file_size = os.path.getsize(src_path)

        if not out_dir:
            results.append({
                'name': prog_name, 'category': src_info['category'],
                'has_source': True, 'has_output': False,
                'full_artifacts': False, 'scores': None,
                'lines': src_info['lines'], 'file_size': file_size
            })
            continue

        full = has_full_artifacts(out_dir)
        ir_info = analyze_ir(out_dir)

        if ir_info and full:
            scores = score_program(src_info, ir_info)
        else:
            scores = None

        results.append({
            'name': prog_name, 'category': src_info['category'],
            'has_source': True, 'has_output': True,
            'full_artifacts': full, 'scores': scores,
            'lines': src_info['lines'], 'file_size': file_size,
            'src_info': src_info, 'ir_info': ir_info
        })

    # Print results
    print("=" * 120)
    print(f"{'PROGRAM':<16} {'CATEGORY':<12} {'ARTIFACTS':<10} {'PARA %':<10} {'DATA %':<10} {'SQL %':<10} {'CALLS %':<10} {'STMTS':<10} {'OVERALL':<10}")
    print("=" * 120)

    category_scores = defaultdict(list)
    full_count = 0
    partial_count = 0
    missing_count = 0

    for r in results:
        name = r['name']
        cat = r['category']
        if not r['has_output']:
            print(f"{name:<16} {cat:<12} {'MISSING':<10} {'-':<10} {'-':<10} {'-':<10} {'-':<10} {'-':<10} {'-':<10}")
            missing_count += 1
            continue
        if not r['full_artifacts']:
            print(f"{name:<16} {cat:<12} {'PARTIAL':<10} {'-':<10} {'-':<10} {'-':<10} {'-':<10} {'-':<10} {'-':<10}")
            partial_count += 1
            continue

        full_count += 1
        s = r.get('scores')
        if not s:
            print(f"{name:<16} {cat:<12} {'FULL':<10} {'N/A':<10} {'N/A':<10} {'N/A':<10} {'N/A':<10} {'N/A':<10} {'N/A':<10}")
            continue

        para = f"{s['para_detail']}"
        data = f"{s['data_detail']}"
        sql = f"{s['sql_detail']}"
        calls = f"{s['call_detail']}"
        rich = f"{s['richness_detail']}"
        overall = f"{s['overall']:.0f}%"

        category_scores[cat].append(s['overall'])

        print(f"{name:<16} {cat:<12} {'FULL':<10} {para:<10} {data:<10} {sql:<10} {calls:<10} {rich:<10} {overall:<10}")

    print("=" * 120)
    print(f"\nSUMMARY:")
    print(f"  Full artifacts: {full_count}")
    print(f"  Partial:        {partial_count}")
    print(f"  Missing output: {missing_count}")
    print(f"  Total programs: {len(results)}")

    all_scores = []
    for cat, scores_list in sorted(category_scores.items()):
        avg = sum(scores_list) / len(scores_list)
        all_scores.extend(scores_list)
        print(f"  Avg score [{cat}]: {avg:.1f}% ({len(scores_list)} programs)")

    if all_scores:
        print(f"  OVERALL AVG:    {sum(all_scores)/len(all_scores):.1f}%")


if __name__ == '__main__':
    main()
