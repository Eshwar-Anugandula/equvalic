"""Helper script to inject new sanitizer methods into guaranteed_post_llm_validation.py"""
import os

TARGET = os.path.join("core", "guaranteed_post_llm_validation.py")

with open(TARGET, "r") as f:
    content = f.read()

# Check if methods already exist
if "_fix_placeholder_conditions" in content:
    print("Methods already present, skipping.")
    exit(0)

NEW_METHODS = '''
    # ------------------------------------------------------------------
    # Sanitizer #7: Placeholder Conditions
    # ------------------------------------------------------------------
    def _fix_placeholder_conditions(self, java_code: str) -> str:
        """Replace comment-only conditions in if/while/for with safe defaults."""
        if not java_code:
            return java_code

        pattern = re.compile(
            r'(\\b(if|while|for))\\s*\\(\\s*(//[^\\n)]*|/\\*.*?\\*/)\\s*\\)'
        )

        def _replace(m):
            keyword = m.group(2)
            comment = m.group(3).strip()
            if keyword == "for":
                return f"{keyword}(;;) {comment}"
            else:
                return f"{keyword}(true) {comment}"

        return pattern.sub(_replace, java_code)

    # ------------------------------------------------------------------
    # Sanitizer #8: Broken Ternary Expressions
    # ------------------------------------------------------------------
    def _fix_broken_ternary_expressions(self, java_code: str) -> str:
        """Recombine ternary expressions split across lines missing colon."""
        if not java_code:
            return java_code

        lines = java_code.split("\\n")
        result = []
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.rstrip()
            if stripped.endswith("?") and i + 2 < len(lines):
                next1 = lines[i + 1].strip()
                next2 = lines[i + 2].strip()
                if (next1 and next2
                    and not next1.startswith(":")
                    and not next2.startswith(":")
                    and "?" not in next1):
                    indent = line[: len(line) - len(line.lstrip())]
                    condition_part = stripped
                    value1 = next1.rstrip(";").rstrip()
                    value2 = next2
                    result.append(f"{indent}{condition_part} {value1} : {value2}")
                    i += 3
                    continue
            result.append(line)
            i += 1
        return "\\n".join(result)

    # ------------------------------------------------------------------
    # Sanitizer #9: Broken Multiline Setter
    # ------------------------------------------------------------------
    def _fix_broken_multiline_setter(self, java_code: str) -> str:
        """Recombine setter/method calls split across lines."""
        if not java_code:
            return java_code

        lines = java_code.split("\\n")
        result = []
        i = 0
        open_call_re = re.compile(r'^(\\s*)([\\w.]+\\w)\\(\\s*$')

        while i < len(lines):
            line = lines[i]
            m = open_call_re.match(line)
            if m and i + 2 < len(lines):
                indent = m.group(1)
                method = m.group(2)
                value_line = lines[i + 1].strip()
                close_line = lines[i + 2].strip()
                if value_line and (close_line == ");" or close_line == ";"):
                    if close_line == ");":
                        result.append(f"{indent}{method}({value_line});")
                    else:
                        result.append(f"{indent}{method}({value_line};")
                    i += 3
                    continue
            result.append(line)
            i += 1
        return "\\n".join(result)

    # ------------------------------------------------------------------
    # Sanitizer #10: String Relational Operators
    # ------------------------------------------------------------------
    def _fix_string_relational_operators(self, java_code: str) -> str:
        """Rewrite ==/!= String literal comparisons to .equals() form."""
        if not java_code:
            return java_code

        var_pattern = r'([\\w.]+(?:\\(\\))?)'
        str_literal = r'("(?:[^"\\\\]|\\\\.)*")'

        java_code = re.sub(
            var_pattern + r'\\s*==\\s*' + str_literal,
            lambda m: f'{m.group(2)}.equals({m.group(1)})',
            java_code,
        )
        java_code = re.sub(
            var_pattern + r'\\s*!=\\s*' + str_literal,
            lambda m: f'!{m.group(2)}.equals({m.group(1)})',
            java_code,
        )
        java_code = re.sub(
            str_literal + r'\\s*==\\s*' + var_pattern,
            lambda m: f'{m.group(1)}.equals({m.group(2)})',
            java_code,
        )
        java_code = re.sub(
            str_literal + r'\\s*!=\\s*' + var_pattern,
            lambda m: f'!{m.group(1)}.equals({m.group(2)})',
            java_code,
        )

        return java_code
'''

# Insert before the factory function
marker = "\\n\\ndef get_gate_b8_validation("
idx = content.find(marker)
if idx == -1:
    print("ERROR: Could not find insertion marker")
    exit(1)

new_content = content[:idx] + NEW_METHODS + content[idx:]

with open(TARGET, "w") as f:
    f.write(new_content)

print("Successfully injected 4 new sanitizer methods")
