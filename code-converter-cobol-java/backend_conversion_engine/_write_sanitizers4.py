"""Phase 4: Append sanitizers #8, #9, #10 and factory function."""
import os

TARGET = os.path.join(os.path.dirname(__file__), "core", "guaranteed_post_llm_validation.py")

PART4 = r'''
    # ------------------------------------------------------------------
    # Sanitizer #8: Broken Ternary Expressions
    # ------------------------------------------------------------------
    def _fix_broken_ternary_expressions(self, java_code: str) -> str:
        """Recombine ternary expressions split across three lines."""
        if not java_code:
            return java_code

        lines = java_code.split("\n")
        result_lines: List[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.rstrip()
            # Detect a line ending with '?' (ternary start)
            if stripped.endswith("?") and i + 2 < len(lines):
                val1_line = lines[i + 1].strip()
                val2_line = lines[i + 2].strip()
                # Next two lines should be values; val1 must NOT contain ':'
                if val1_line and val2_line and ":" not in val1_line:
                    # Strip trailing semicolon from val2 for recombination
                    if val2_line.endswith(";"):
                        val2_core = val2_line[:-1].strip()
                        semi = ";"
                    else:
                        val2_core = val2_line
                        semi = ""
                    combined = f"{stripped} {val1_line} : {val2_core}{semi}"
                    result_lines.append(combined)
                    i += 3
                    continue
            result_lines.append(line)
            i += 1

        return "\n".join(result_lines)

    # ------------------------------------------------------------------
    # Sanitizer #9: Broken Multiline Setter
    # ------------------------------------------------------------------
    def _fix_broken_multiline_setter(self, java_code: str) -> str:
        """Recombine setter/method calls split across multiple lines."""
        if not java_code:
            return java_code

        lines = java_code.split("\n")
        result_lines: List[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.rstrip()
            # Detect a line ending with '(' -- method call opening paren not closed
            if stripped.endswith("(") and i + 2 < len(lines):
                val_line = lines[i + 1].strip()
                close_line = lines[i + 2].strip()
                # Next line is a value, line after is ');'
                if val_line and close_line == ");":
                    combined = f"{stripped}{val_line});"
                    result_lines.append(combined)
                    i += 3
                    continue
            result_lines.append(line)
            i += 1

        return "\n".join(result_lines)

    # ------------------------------------------------------------------
    # Sanitizer #10: String Relational Operators
    # ------------------------------------------------------------------
    def _fix_string_relational_operators(self, java_code: str) -> str:
        """Rewrite == / != String literal comparisons to .equals() form."""
        if not java_code:
            return java_code

        # Match: <expr> == "literal"
        java_code = re.sub(
            r'([\w.()]+)\s*==\s*("(?:[^"\\]|\\.)*")',
            lambda m: f'{m.group(2)}.equals({m.group(1)})',
            java_code,
        )
        # Match: "literal" == <expr>
        java_code = re.sub(
            r'("(?:[^"\\]|\\.)*")\s*==\s*([\w.()]+)',
            lambda m: f'{m.group(1)}.equals({m.group(2)})',
            java_code,
        )
        # Match: <expr> != "literal"
        java_code = re.sub(
            r'([\w.()]+)\s*!=\s*("(?:[^"\\]|\\.)*")',
            lambda m: f'!{m.group(2)}.equals({m.group(1)})',
            java_code,
        )
        # Match: "literal" != <expr>
        java_code = re.sub(
            r'("(?:[^"\\]|\\.)*")\s*!=\s*([\w.()]+)',
            lambda m: f'!{m.group(1)}.equals({m.group(2)})',
            java_code,
        )

        return java_code


def get_gate_b8_validation(
    enabled: bool = True, sanitizers: Optional[List[str]] = None
) -> GuaranteedPostLLMValidation:
    """Factory function to create a GuaranteedPostLLMValidation instance."""
    return GuaranteedPostLLMValidation(enabled=enabled, sanitizers=sanitizers)
'''

with open(TARGET, "a", encoding="utf-8") as f:
    f.write(PART4)

print(f"Phase 4 appended. File size: {os.path.getsize(TARGET)} bytes")

# Verify
with open(TARGET, "r", encoding="utf-8") as f:
    content = f.read()
lines = content.split("\n")
print(f"Total lines: {len(lines)}")
for method in ["_fix_broken_ternary_expressions", "_fix_broken_multiline_setter", "_fix_string_relational_operators"]:
    found = any(f"def {method}" in line for line in lines)
    print(f"  {method}: {'FOUND' if found else 'MISSING'}")
