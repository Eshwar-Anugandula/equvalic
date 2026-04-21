"""Verify task 1.3: IRField and IRFieldGroup serialization round-trip."""
import sys
sys.path.insert(0, 'ir-schema')
from ir_schema.models import IRField, IRFieldType, IRFieldGroup, IRRecord, IRProgram

# Test 1: IRField serialization via _structure_to_dict
f = IRField(
    name='TEST-FIELD', type=IRFieldType.NUMERIC, level=5,
    java_type='BigDecimal', java_precision=9, java_scale=2,
    rounding_mode='HALF_UP', resolution_source='usage_clause',
    resolution_confidence=1.0,
    redefines_target='OTHER-FIELD',
    redefines_interpretations=[{'interpretation_name': 'AsDate', 'java_type': 'LocalDate', 'field_layout': 'PIC X(8)'}],
    occurs_max=10, occurs_depending_on='WS-COUNT'
)

rec = IRRecord(name='TEST-REC', section='WORKING-STORAGE', structure=f)
d = rec.to_dict()
field_dict = d['structure']

assert field_dict['java_type'] == 'BigDecimal'
assert field_dict['java_precision'] == 9
assert field_dict['java_scale'] == 2
assert field_dict['rounding_mode'] == 'HALF_UP'
assert field_dict['resolution_source'] == 'usage_clause'
assert field_dict['resolution_confidence'] == 1.0
assert field_dict['redefines_target'] == 'OTHER-FIELD'
assert field_dict['redefines_interpretations'] == [{'interpretation_name': 'AsDate', 'java_type': 'LocalDate', 'field_layout': 'PIC X(8)'}]
assert field_dict['occurs_max'] == 10
assert field_dict['occurs_depending_on'] == 'WS-COUNT'
print('PASS: IRField _structure_to_dict includes all 10 new fields')

# Test 2: IRFieldGroup serialization via _structure_to_dict
child = IRField(name='CHILD', type=IRFieldType.STRING, level=10)
g = IRFieldGroup(
    name='TEST-GROUP', level=5, children=[child],
    redefines_target='OTHER-GROUP',
    redefines_interpretations=[{'interpretation_name': 'AsRecord', 'java_type': 'Record', 'field_layout': 'GROUP'}],
    occurs_max=5, occurs_depending_on='WS-LEN'
)
rec2 = IRRecord(name='TEST-REC2', section='WORKING-STORAGE', structure=g)
d2 = rec2.to_dict()
group_dict = d2['structure']

assert group_dict['redefines_target'] == 'OTHER-GROUP'
assert group_dict['redefines_interpretations'] == [{'interpretation_name': 'AsRecord', 'java_type': 'Record', 'field_layout': 'GROUP'}]
assert group_dict['occurs_max'] == 5
assert group_dict['occurs_depending_on'] == 'WS-LEN'
print('PASS: IRFieldGroup _structure_to_dict includes all 4 new fields')

# Test 3: Round-trip via from_dict for IRField
prog_dict = {
    'program_name': 'TEST-PROG',
    'data_model': {
        'records': [{
            'name': 'REC1',
            'fields': [{
                'name': 'FIELD1', 'type': 'NUMERIC', 'level': 5,
                'java_type': 'BigDecimal', 'java_precision': 9, 'java_scale': 2,
                'rounding_mode': 'HALF_UP', 'resolution_source': 'usage_clause',
                'resolution_confidence': 1.0,
                'redefines_target': 'OTHER',
                'redefines_interpretations': [{'interpretation_name': 'X', 'java_type': 'Y', 'field_layout': 'Z'}],
                'occurs_max': 10, 'occurs_depending_on': 'CTL'
            }]
        }]
    }
}
prog = IRProgram.from_dict(prog_dict)
rec_out = prog.data_division.working_storage[0]
f_out = rec_out.structure
assert f_out.java_type == 'BigDecimal'
assert f_out.java_precision == 9
assert f_out.java_scale == 2
assert f_out.rounding_mode == 'HALF_UP'
assert f_out.resolution_source == 'usage_clause'
assert f_out.resolution_confidence == 1.0
assert f_out.redefines_target == 'OTHER'
assert f_out.redefines_interpretations == [{'interpretation_name': 'X', 'java_type': 'Y', 'field_layout': 'Z'}]
assert f_out.occurs_max == 10
assert f_out.occurs_depending_on == 'CTL'
print('PASS: IRField from_dict reads all 10 new fields correctly')

# Test 4: from_dict with missing keys uses defaults
prog_dict2 = {
    'program_name': 'TEST-PROG2',
    'data_model': {
        'records': [{
            'name': 'REC2',
            'fields': [{'name': 'FIELD2', 'type': 'STRING', 'level': 5}]
        }]
    }
}
prog2 = IRProgram.from_dict(prog_dict2)
f2 = prog2.data_division.working_storage[0].structure
assert f2.java_type == ''
assert f2.java_precision is None
assert f2.java_scale is None
assert f2.rounding_mode is None
assert f2.resolution_source == ''
assert f2.resolution_confidence == 0.0
assert f2.redefines_target is None
assert f2.redefines_interpretations == []
assert f2.occurs_max is None
assert f2.occurs_depending_on is None
print('PASS: IRField from_dict uses correct defaults for missing keys')

# Test 5: IRFieldGroup round-trip via from_dict
prog_dict3 = {
    'program_name': 'TEST-PROG3',
    'data_model': {
        'records': [{
            'name': 'REC3',
            'fields': [{
                'name': 'GROUP1', 'type': 'GROUP', 'level': 5,
                'redefines_target': 'GRP-OTHER',
                'redefines_interpretations': [{'interpretation_name': 'A', 'java_type': 'B', 'field_layout': 'C'}],
                'occurs_max': 3, 'occurs_depending_on': 'GRP-CTL',
                'children': [{'name': 'CHILD1', 'type': 'STRING', 'level': 10}]
            }]
        }]
    }
}
prog3 = IRProgram.from_dict(prog_dict3)
g_out = prog3.data_division.working_storage[0].structure
assert g_out.redefines_target == 'GRP-OTHER'
assert g_out.redefines_interpretations == [{'interpretation_name': 'A', 'java_type': 'B', 'field_layout': 'C'}]
assert g_out.occurs_max == 3
assert g_out.occurs_depending_on == 'GRP-CTL'
print('PASS: IRFieldGroup from_dict reads all 4 new fields correctly')

# Test 6: IRFieldGroup from_dict with missing keys uses defaults
prog_dict4 = {
    'program_name': 'TEST-PROG4',
    'data_model': {
        'records': [{
            'name': 'REC4',
            'fields': [{
                'name': 'GROUP2', 'type': 'GROUP', 'level': 5,
                'children': [{'name': 'CHILD2', 'type': 'STRING', 'level': 10}]
            }]
        }]
    }
}
prog4 = IRProgram.from_dict(prog_dict4)
g2 = prog4.data_division.working_storage[0].structure
assert g2.redefines_target is None
assert g2.redefines_interpretations == []
assert g2.occurs_max is None
assert g2.occurs_depending_on is None
print('PASS: IRFieldGroup from_dict uses correct defaults for missing keys')

print()
print('ALL TESTS PASSED - Serialization is complete and correct')
