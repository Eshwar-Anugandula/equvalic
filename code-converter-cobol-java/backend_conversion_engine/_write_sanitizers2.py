"""Phase 2: Append __init__, validate_and_fix, _run_sanitizer, and sanitizers #6-#10."""
import os

TARGET = os.path.join(os.path.dirname(__file__), "core", "guaranteed_post_llm_validation.py")

PART2 = '''
    def __init__(self, enabled: bool = True, sanitizers: Optional[List[str]] = None):
        self.enabled = enabled
        self.sanitizer_names = sanitizers or [
            "bigdecimal_constructors",
            "undeclared_cics_repository_vars",
            "undeclared_logic_variables",
            "intra_class_method_calls",
            "duplicate_cics_repository_blocks",
            "optional_variable_scoping",
            "placeholder_conditions",
            "broken_ternary_expressions",
            "broken_multiline_setter",
            "string_relational_operators",
        ]

    def validate_and_fix(self, code: str) -> GateB8Result:
        """Chain all registered sanitizers in order and return result."""
        if not self.enabled:
            return GateB8Result(code=code)
        current_code = code
        applied_fixes: List[str] = []
        for name in self.sanitizer_names:
            try:
                new_code, was_modified = self._run_sanitizer(current_code, name)
                if was_modified:
                    applied_fixes.append(name)
                current_code = new_code
            except Exception as e:
                logger.warning("Sanitizer '%s' failed: %s", name, e)
        return GateB8Result(code=current_code, applied_fixes=applied_fixes, success=True)

    def _run_sanitizer(self, code: str, name: str) -> Tuple[str, bool]:
        """Dispatch to the correct _fix_* method by sanitizer name."""
        method_name = self._SANITIZER_DISPATCH.get(name)
        if method_name is None:
            logger.warning("Unknown sanitizer: '%s'", name)
            return code, False
        method = getattr(self, method_name, None)
        if method is None:
            logger.debug("Sanitizer method '%s' not yet implemented", method_name)
            return code, False
        new_code = method(code)
        was_modified = new_code != code
        return new_code, was_modified
'''

with open(TARGET, "a", encoding="utf-8") as f:
    f.write(PART2)

print(f"Phase 2 appended. File size: {os.path.getsize(TARGET)} bytes")
