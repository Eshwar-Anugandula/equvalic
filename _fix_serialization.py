"""Fix serialization methods in models.py for task 1.3"""
import re

with open('ir-schema/ir_schema/models.py', 'r') as f:
    lines = f.readlines()

# Find and fix _create_structure_from_fields - IRFieldGroup creation (around line 1000-1002)
# Looking for the pattern:
#                 children.append(IRFieldGroup(
#                     name=fd.get("name", "UNKNOWN"), level=fd.get("level", 1),
#                     children=cl, metadata=fd.get("metadata", {})))
for i in range(len(lines)):
    if (i + 2 < len(lines) and
        'children.append(IRFieldGroup(' in lines[i] and
        'children=cl, metadata=fd.get("metadata", {})))' in lines[i+2]):
        # Replace the closing line to add new fields
        old_line = lines[i+2]
        indent = '                    '
        lines[i+2] = (
            f'{indent}children=cl, metadata=fd.get("metadata", {{}}),\n'
            f'{indent}redefines_target=fd.get("redefines_target", None),\n'
            f'{indent}redefines_interpretations=fd.get("redefines_interpretations", []),\n'
            f'{indent}occurs_max=fd.get("occurs_max", None),\n'
            f'{indent}occurs_depending_on=fd.get("occurs_depending_on", None)))\n'
        )
        print(f"Fixed IRFieldGroup creation at line {i+3}")
        break

# Find and fix _create_elementary_field - IRField creation (around line 1023-1027)
# Looking for the pattern:
#         return IRField(
#             ...
#             value=fd.get("value"), metadata=fd.get("metadata", {}))
for i in range(len(lines)):
    if (lines[i].strip().startswith('return IRField(') and
        i > 0 and '_create_elementary_field' in ''.join(lines[max(0,i-10):i])):
        # Find the closing line
        for j in range(i, min(i+10, len(lines))):
            if 'value=fd.get("value"), metadata=fd.get("metadata", {}))' in lines[j]:
                indent = '            '
                lines[j] = (
                    f'{indent}value=fd.get("value"), metadata=fd.get("metadata", {{}}),\n'
                    f'{indent}java_type=fd.get("java_type", ""),\n'
                    f'{indent}java_precision=fd.get("java_precision", None),\n'
                    f'{indent}java_scale=fd.get("java_scale", None),\n'
                    f'{indent}rounding_mode=fd.get("rounding_mode", None),\n'
                    f'{indent}resolution_source=fd.get("resolution_source", ""),\n'
                    f'{indent}resolution_confidence=fd.get("resolution_confidence", 0.0),\n'
                    f'{indent}redefines_target=fd.get("redefines_target", None),\n'
                    f'{indent}redefines_interpretations=fd.get("redefines_interpretations", []),\n'
                    f'{indent}occurs_max=fd.get("occurs_max", None),\n'
                    f'{indent}occurs_depending_on=fd.get("occurs_depending_on", None))\n'
                )
                print(f"Fixed IRField creation at line {j+1}")
                break
        break

with open('ir-schema/ir_schema/models.py', 'w') as f:
    f.writelines(lines)

print("Done!")
