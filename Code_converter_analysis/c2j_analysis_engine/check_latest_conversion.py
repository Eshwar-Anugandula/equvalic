#!/usr/bin/env python3
import os
import json

output_base = '/Users/raghav/Downloads/code_wiki_artifacts_25eef16e-e83c-4031-8c74-709bc27b6bc0/analysis'

programs = []
for d in sorted(os.listdir(output_base)):
    if not d.startswith('batch_'):
        continue
    
    prog_dir = os.path.join(output_base, d)
    prog_name = d.replace('batch_', '')
    
    # Check for required folders
    has_ast = os.path.isdir(os.path.join(prog_dir, 'ast'))
    has_ir = os.path.isdir(os.path.join(prog_dir, 'ir'))
    has_summary = os.path.isdir(os.path.join(prog_dir, 'summary'))
    has_preprocessed = os.path.isdir(os.path.join(prog_dir, 'preprocessed'))
    
    # Check if IR.json exists and is valid
    ir_path = os.path.join(prog_dir, 'ir', 'IR.json')
    ir_valid = False
    ir_paras = 0
    if os.path.exists(ir_path):
        try:
            with open(ir_path) as f:
                ir = json.load(f)
            ir_valid = True
            ir_paras = len(ir.get('control_flow', {}).get('paragraphs', []))
        except:
            pass
    
    status = 'FULL' if (has_ast and has_ir and has_summary and has_preprocessed and ir_valid) else 'PARTIAL'
    
    programs.append({
        'name': prog_name,
        'status': status,
        'ast': has_ast,
        'ir': has_ir and ir_valid,
        'summary': has_summary,
        'preprocessed': has_preprocessed,
        'paragraphs': ir_paras
    })

# Print summary
full = sum(1 for p in programs if p['status'] == 'FULL')
partial = sum(1 for p in programs if p['status'] == 'PARTIAL')

print(f'ARTIFACT STATUS CHECK - LATEST CONVERSION')
print(f'=' * 80)
print(f'Total programs: {len(programs)}')
print(f'Full artifacts: {full}')
print(f'Partial artifacts: {partial}')
print(f'Coverage: {full}/{len(programs)} = {full/len(programs)*100:.1f}%')
print()

# Show any partial programs
if partial > 0:
    print('PARTIAL PROGRAMS:')
    for p in programs:
        if p['status'] == 'PARTIAL':
            print(f'  {p["name"]:<20} ast={p["ast"]} ir={p["ir"]} summary={p["summary"]} preprocessed={p["preprocessed"]}')
    print()

# Show key programs
print('KEY PROGRAMS (previously problematic):')
for name in ['CKPRST', 'TSTVAL00', 'POSUPDT', 'DB2CONN', 'INQHIST']:
    p = next((x for x in programs if x['name'] == name), None)
    if p:
        print(f'  {p["name"]:<20} {p["status"]:<10} paragraphs={p["paragraphs"]}')

print()
print('ALL PROGRAMS:')
for p in programs:
    print(f'  {p["name"]:<20} {p["status"]:<10} paras={p["paragraphs"]}')
