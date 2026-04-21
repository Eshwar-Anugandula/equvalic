with open("ir-schema/ir_schema/models.py", "r") as f:
    content = f.read()

target = 'UNKNOWN = "UNKNOWN"'
idx1 = content.find(target)
idx2 = content.find(target, idx1 + 1)
print(f"First UNKNOWN at char {idx1}, line {content[:idx1].count(chr(10)) + 1}")
print(f"Second UNKNOWN at char {idx2}, line {content[:idx2].count(chr(10)) + 1}")

# Show context around first
start = max(0, idx1 - 100)
print("--- First context ---")
print(content[start:idx1+80])
print("--- Second context ---")
start2 = max(0, idx2 - 100)
print(content[start2:idx2+80])
