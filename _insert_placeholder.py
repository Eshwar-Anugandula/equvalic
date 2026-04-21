"""Script to insert _fix_placeholder_conditions method into the validation file."""
import re

filepath = 'code-converter-cobol-java/backend_conversion_engine/core/guaranteed_post_llm_validation.py'

with open(filepath) as f:
    content = f.read()

marker = '        return "\\n".join(result_lines)\n'
insert_after = content.find(marker)
if insert_after == -1:
    print('ERROR: marker not found')
    exit(1)

insert_pos = insert_after + len(marker)

new_method = r'''
    # ------------------------------------------------------------------
    # Sanitizer #7: Placeholder Conditions
    # ------------------------------------------------------------------
    def _fix_placeholder_conditions(self, java_code: str) -> str:
        """Replace comment-only conditions in if/while/for with safe defaults."""
        if not java_code:
            return java_code

        pattern = re.compile(
            r'(\b(if|while|for)\s*)\(\s*(//[^\n)]*|/\*.*?\*/)\s*\)',
            re.DOTALL,
        )

        def _repl(m: re.Match) -> str:
            prefix = m.group(1)
            keyword = m.group(2)
            comment = m.group(3).strip()
            if keyword == "for":
                return f"{prefix.rstrip()}(;;) {comment}"
            return f"{prefix.rstrip()}(true) {comment}"

        return pattern.sub(_repl, java_code)

'''

new_content = content[:insert_pos] + new_method + content[insert_pos:]

with open(filepath, 'w', newline='') as f:
    f.write(new_content)

print('SUCCESS: method inserted')

# Verify
with open(filepath) as f:
    verify = f.read()
count = verify.count('def _fix_placeholder_conditions')
print(f'_fix_placeholder_conditions def count: {count}')
