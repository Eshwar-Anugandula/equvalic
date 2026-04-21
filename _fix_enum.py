"""Fix: remove EXEC_SQL/EXEC_CICS from IRFieldType, add to IRStatementType."""

with open("ir-schema/ir_schema/models.py", "r") as f:
    content = f.read()

# 1. Remove from IRFieldType (first UNKNOWN)
old_field_type = '    UNKNOWN = "UNKNOWN"\n    EXEC_SQL = "EXEC_SQL"\n    EXEC_CICS = "EXEC_CICS"'
new_field_type = '    UNKNOWN = "UNKNOWN"'
# Only replace the first occurrence (in IRFieldType)
idx = content.find(old_field_type)
if idx >= 0 and idx < 5000:  # Should be early in file (IRFieldType)
    content = content[:idx] + new_field_type + content[idx + len(old_field_type):]
    print("Removed EXEC_SQL/EXEC_CICS from IRFieldType")

# 2. Add to IRStatementType (second UNKNOWN, which is now the only one without EXEC_SQL)
# Find the UNKNOWN in IRStatementType context
stmt_type_idx = content.find('class IRStatementType')
if stmt_type_idx >= 0:
    unknown_in_stmt = content.find('    UNKNOWN = "UNKNOWN"', stmt_type_idx)
    if unknown_in_stmt >= 0:
        # Check if EXEC_SQL already follows
        after = content[unknown_in_stmt:unknown_in_stmt + 100]
        if "EXEC_SQL" not in after:
            old = '    UNKNOWN = "UNKNOWN"'
            new = '    UNKNOWN = "UNKNOWN"\n    EXEC_SQL = "EXEC_SQL"\n    EXEC_CICS = "EXEC_CICS"'
            content = content[:unknown_in_stmt] + new + content[unknown_in_stmt + len(old):]
            print("Added EXEC_SQL/EXEC_CICS to IRStatementType")

with open("ir-schema/ir_schema/models.py", "w") as f:
    f.write(content)

# Verify
with open("ir-schema/ir_schema/models.py", "r") as f:
    content = f.read()

# Check IRFieldType doesn't have EXEC_SQL
ft_idx = content.find("class IRFieldType")
ft_end = content.find("\n\n", ft_idx)
ft_block = content[ft_idx:ft_end]
assert "EXEC_SQL" not in ft_block, f"IRFieldType still has EXEC_SQL: {ft_block[-100:]}"

# Check IRStatementType has EXEC_SQL
st_idx = content.find("class IRStatementType")
st_end = content.find("\n\n", st_idx)
st_block = content[st_idx:st_end]
assert "EXEC_SQL" in st_block, f"IRStatementType missing EXEC_SQL"
assert "EXEC_CICS" in st_block, f"IRStatementType missing EXEC_CICS"

print("Verification passed!")
