"""Fix _structure_to_dict in models.py for task 1.3"""

with open('ir-schema/ir_schema/models.py', 'r') as f:
    lines = f.readlines()

# Fix IRField serialization in _structure_to_dict
# Find the line: "metadata": structure.metadata inside the IRField branch
# which is followed by }
for i in range(len(lines)):
    if ('"metadata": structure.metadata' in lines[i] and
        i > 0 and '"occurs": structure.occurs' in lines[i-1] and
        i + 1 < len(lines) and '}' in lines[i+1]):
        # Check if this is the IRField branch (has "type": "field" above)
        context = ''.join(lines[max(0,i-15):i])
        if '"type": "field"' in context:
            indent = '                '
            # Replace the metadata line and closing brace
            lines[i] = (
                f'{indent}"metadata": structure.metadata,\n'
                f'{indent}"java_type": structure.java_type,\n'
                f'{indent}"java_precision": structure.java_precision,\n'
                f'{indent}"java_scale": structure.java_scale,\n'
                f'{indent}"rounding_mode": structure.rounding_mode,\n'
                f'{indent}"resolution_source": structure.resolution_source,\n'
                f'{indent}"resolution_confidence": structure.resolution_confidence,\n'
                f'{indent}"redefines_target": structure.redefines_target,\n'
                f'{indent}"redefines_interpretations": structure.redefines_interpretations,\n'
                f'{indent}"occurs_max": structure.occurs_max,\n'
                f'{indent}"occurs_depending_on": structure.occurs_depending_on,\n'
            )
            print(f"Fixed IRField serialization at line {i+1}")
            break

# Fix IRFieldGroup serialization in _structure_to_dict
# Find the second "metadata": structure.metadata inside the IRFieldGroup branch
found_first = False
for i in range(len(lines)):
    if ('"metadata": structure.metadata' in lines[i] and
        i > 0 and '"occurs": structure.occurs' in lines[i-1]):
        if found_first:
            # This is the IRFieldGroup branch
            context = ''.join(lines[max(0,i-15):i])
            if '"type": "group"' in context:
                indent = '                '
                lines[i] = (
                    f'{indent}"metadata": structure.metadata,\n'
                    f'{indent}"redefines_target": structure.redefines_target,\n'
                    f'{indent}"redefines_interpretations": structure.redefines_interpretations,\n'
                    f'{indent}"occurs_max": structure.occurs_max,\n'
                    f'{indent}"occurs_depending_on": structure.occurs_depending_on,\n'
                )
                print(f"Fixed IRFieldGroup serialization at line {i+1}")
                break
        else:
            found_first = True

with open('ir-schema/ir_schema/models.py', 'w') as f:
    f.writelines(lines)

print("Done!")
