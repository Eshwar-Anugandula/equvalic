with open('ir-schema/ir_schema/models.py', 'r') as f:
    content = f.read()

# Count occurrences
count = content.count("\\'")
print(f"Found {count} escaped quotes")

# Fix all escaped quotes
content = content.replace("\\'", "'")

with open('ir-schema/ir_schema/models.py', 'w') as f:
    f.write(content)
print("Fixed all escaped quotes")
