"""
Semantic validation for generated code
Validates that generated Java code matches COBOL business logic from IR.json
"""


class SemanticValidator:
    """Validates generated code against IR ground truth"""
    
    def validate_method(self, java_code: str, ir_statements: list) -> list:
        """
        Validate generated code against IR - business events only
        
        Args:
            java_code: Generated Java method code
            ir_statements: IR statements from COBOL
        
        Returns:
            List of validation issues (empty if valid)
        """
        issues = []
        
        # Check 1: Database Writes (CRITICAL)
        ir_writes = len([s for s in ir_statements if s.get('type') == 'WRITE'])
        java_saves = java_code.count('repository.save(')
        
        if ir_writes != java_saves:
            issues.append(
                f"ERROR: Write count mismatch (IR: {ir_writes}, Java: {java_saves})"
            )
        
        # Check 2: Database Reads
        ir_reads = len([s for s in ir_statements if s.get('type') == 'READ'])
        java_finds = java_code.count('repository.find')
        
        if ir_reads != java_finds:
            issues.append(
                f"WARNING: Read count mismatch (IR: {ir_reads}, Java: {java_finds})"
            )
        
        # Check 3: External Calls (CRITICAL)
        ir_calls = len([s for s in ir_statements if s.get('type') == 'CALL'])
        java_calls = java_code.count('service.')
        
        if ir_calls != java_calls:
            issues.append(
                f"ERROR: External call count mismatch (IR: {ir_calls}, Java: {java_calls})"
            )
        
        # Check 4: Exception Handling
        ir_errors = len([s for s in ir_statements if self._is_error_handling(s)])
        java_throws = java_code.count('throw ')
        
        if ir_errors > 0 and java_throws == 0:
            issues.append(
                "WARNING: COBOL had error handling but Java has no exceptions"
            )
        
        # Check 5: State Management (CRITICAL)
        if self._has_state_in_fields(java_code):
            issues.append(
                "ERROR: Found WORKING-STORAGE variable as class field "
                "(should be in ProgramContext)"
            )
        
        # Check 6: Numeric Precision
        for stmt in ir_statements:
            if stmt.get('type') == 'IF' and self._is_numeric_comparison(stmt):
                if 'BigDecimal' not in java_code:
                    issues.append(
                        "WARNING: Numeric comparison should use BigDecimal"
                    )
                    break
        
        return issues
    
    def _is_error_handling(self, stmt: dict) -> bool:
        """Check if statement is error handling"""
        condition = stmt.get('condition', '').lower()
        return any(
            keyword in condition 
            for keyword in ['error', 'invalid', 'not-found', 'file-status']
        )
    
    def _has_state_in_fields(self, java_code: str) -> bool:
        """Check if code has WORKING-STORAGE variables as class fields"""
        patterns = [
            'private String ws',
            'private BigDecimal ws',
            'private Integer ws',
            'private Long ws',
            'private Boolean ws'
        ]
        return any(pattern in java_code for pattern in patterns)
    
    def _is_numeric_comparison(self, stmt: dict) -> bool:
        """Check if statement is numeric comparison"""
        condition = stmt.get('condition', '')
        return any(op in condition for op in ['>', '<', '>=', '<=', '='])
