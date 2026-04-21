"""Phase 3: Append sanitizer #6 and #7."""
import os

TARGET = os.path.join(os.path.dirname(__file__), "core", "guaranteed_post_llm_validation.py")

PART3 = r'''
    # ------------------------------------------------------------------
    # Sanitizer #6: Optional Variable Scoping
    # ------------------------------------------------------------------
    def _fix_optional_variable_scoping(self, java_code: str) -> str:
        """Hoist Optional declarations out of try blocks when referenced after catch."""
        if not java_code:
            return java_code

        lines = java_code.split("\n")
        opt_decl_re = re.compile(
            r"^(\s*)Optional<([^>]+)>\s+(\w+)\s*=\s*(.+?)\s*;\s*$"
        )
        try_re = re.compile(r"^(\s*)try\s*\{")

        result_lines: List[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            try_match = try_re.match(line)
            if not try_match:
                result_lines.append(line)
                i += 1
                continue

            try_indent = try_match.group(1)

            # Collect the try block using brace counting
            brace_count = 0
            block_lines: List[str] = []
            j = i
            while j < len(lines):
                for ch in lines[j]:
                    if ch == "{":
                        brace_count += 1
                    elif ch == "}":
                        brace_count -= 1
                block_lines.append(lines[j])
                j += 1
                if brace_count == 0:
                    break

            # Consume catch blocks
            while j < len(lines) and re.match(r"^\s*catch\s*\(", lines[j]):
                cb = 0
                while j < len(lines):
                    for ch in lines[j]:
                        if ch == "{":
                            cb += 1
                        elif ch == "}":
                            cb -= 1
                    block_lines.append(lines[j])
                    j += 1
                    if cb == 0:
                        break

            # Consume optional finally block
            if j < len(lines) and re.match(r"^\s*finally\s*\{", lines[j]):
                fb = 0
                while j < len(lines):
                    for ch in lines[j]:
                        if ch == "{":
                            fb += 1
                        elif ch == "}":
                            fb -= 1
                    block_lines.append(lines[j])
                    j += 1
                    if fb == 0:
                        break

            rest_of_code = "\n".join(lines[j:])

            # Find Optional declarations in the try body (first brace level only)
            try_body_end = 0
            bc = 0
            for bi, bl in enumerate(block_lines):
                for ch in bl:
                    if ch == "{":
                        bc += 1
                    elif ch == "}":
                        bc -= 1
                if bc == 0:
                    try_body_end = bi
                    break

            hoisted: List[Tuple[str, str, str, str, int]] = []
            for bi in range(1, try_body_end):
                m = opt_decl_re.match(block_lines[bi])
                if m:
                    decl_indent, opt_type, var_name, expr = m.groups()
                    if re.search(r"\b" + re.escape(var_name) + r"\b", rest_of_code):
                        hoisted.append((opt_type, var_name, expr, decl_indent, bi))

            if not hoisted:
                result_lines.extend(block_lines)
                i = j
                continue

            # Emit hoisted declarations before the try block
            for opt_type, var_name, expr, decl_indent, _ in hoisted:
                result_lines.append(
                    f"{try_indent}Optional<{opt_type}> {var_name} = Optional.empty();"
                )

            # Rewrite try block: convert declarations to assignments
            hoisted_indices = {h[4] for h in hoisted}
            for bi, bl in enumerate(block_lines):
                if bi in hoisted_indices:
                    m = opt_decl_re.match(bl)
                    if m:
                        decl_indent, opt_type, var_name, expr = m.groups()
                        result_lines.append(f"{decl_indent}{var_name} = {expr};")
                    else:
                        result_lines.append(bl)
                else:
                    result_lines.append(bl)

            i = j

        return "\n".join(result_lines)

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

with open(TARGET, "a", encoding="utf-8") as f:
    f.write(PART3)

print(f"Phase 3 appended. File size: {os.path.getsize(TARGET)} bytes")
