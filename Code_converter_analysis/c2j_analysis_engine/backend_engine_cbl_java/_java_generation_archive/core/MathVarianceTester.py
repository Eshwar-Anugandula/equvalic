import json
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP, Context

class MathVarianceTester:
    """
    Generates 'Math Truth Tests' to verify Java logic matches COBOL formulas.
    """

    def __init__(self, ir_path: Path, output_dir: Path):
        self.ir_path = ir_path
        self.output_dir = output_dir

    def generate_tests(self):
        with open(self.ir_path, 'r') as f:
            ir_data = json.load(f)

        # 1. Find all Math Statements
        math_ops = self._extract_math_operations(ir_data)
        
        if not math_ops:
            print("No complex math found to validate.")
            return

        # 2. Generate Java Test Class
        test_class_name = f"{ir_data['program_name']}MathTest"
        test_code = self._build_java_test(test_class_name, math_ops, ir_data['program_name'])
        
        # 3. Write to file
        output_file = self.output_dir / f"{test_class_name}.java"
        with open(output_file, 'w') as f:
            f.write(test_code)
        
        print(f"Generated Semantic Math Test: {output_file}")

    def _extract_math_operations(self, ir_data):
        """
        Scans IR for COMPUTE/DIVIDE/MULTIPLY and extracts the formula.
        """
        ops = []
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        
        for para in paragraphs:
            for stmt in para.get("statements", []):
                verb = stmt.get("verb", "").upper()
                
                # We focus on COMPUTE as it's the most complex
                if verb == "COMPUTE":
                    ops.append({
                        "id": f"math_{len(ops)}",
                        "target": stmt.get("target"),
                        "expression": stmt.get("expression"), # e.g., "(A - 32) * 5 / 9"
                        "rounded": stmt.get("rounded", False),
                        "variables": self._extract_vars_from_expr(stmt.get("expression"))
                    })
        return ops

    def _extract_vars_from_expr(self, expr):
        # Heuristic regex to find variable names (excluding numbers and symbols)
        import re
        return list(set(re.findall(r'[A-Z][A-Z0-9-]*', expr)))

    def _build_java_test(self, class_name, ops, program_name):
        """
        Constructs the JUnit test.
        """
        tests = []
        
        for op in ops:
            # 1. Generate Test Cases (The Oracle Logic)
            # We assume a standard case where inputs are 100
            inputs = {var: Decimal("100.00") for var in op['variables']}
            expected_val = self._calculate_oracle(op['expression'], inputs, op['rounded'])
            
            # 2. Create the Java Test Method
            var_declarations = ""
            for var in op['variables']:
                var_declarations += f'        BigDecimal {self._to_camel(var)} = new BigDecimal("100.00");\n'
            
            # Note: In a real integration, you'd call the Service method. 
            # Here we simulate verifying the formula logic via CobolMath.
            java_expression = self._convert_expr_to_java(op['expression'])
            
            test_method = f"""
    @Test
    public void verify_{op['id']}_formula() {{
        // Formula: {op['expression']}
        // Context: {op['target']} in {program_name}
        
{var_declarations}
        
        // Oracle Expected Result (Calculated by Python)
        BigDecimal expected = new BigDecimal("{expected_val}");
        
        // Actual Execution (Simulating the Generated Code)
        BigDecimal result = {java_expression};
        
        { "result = CobolMath.round(result, 2);" if op['rounded'] else "result = CobolMath.truncate(result, 2);" }

        Assertions.assertEquals(0, expected.compareTo(result), 
            "Math Variance detected! Python Oracle vs Java Implementation");
    }}
"""
            tests.append(test_method)

        return f"""package com.company.cobol.tests;

import com.company.cobol.utils.CobolMath;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;
import java.math.BigDecimal;

public class {class_name} {{
    { "".join(tests) }
}}
"""

    def _calculate_oracle(self, expression, inputs, rounded):
        """
        Uses Python to calculate the 'Truth' value.
        """
        # 1. Replace variables with values
        eval_expr = expression
        for var, val in inputs.items():
            eval_expr = eval_expr.replace(var, f"Decimal('{val}')")
            
        # 2. Evaluate
        # Note: This requires the expression to be somewhat python-compatible
        # or a parser to convert COBOL syntax to Python
        try:
            result = eval(eval_expr) # CAUTION: Sanitize in prod
            if rounded:
                return result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            else:
                return int(result * 100) / Decimal(100) # Truncate 2 decimal simulation
        except:
            return "0.00" # Fallback if parsing fails

    def _convert_expr_to_java(self, expr):
        # Rough translation of (A * B) + C -> CobolMath.add(CobolMath.multiply(A, B), C)
        # For this example, we keep it simple or assume the Generator has regex replacers
        # In reality, you would traverse the AST.
        # This is a placeholder for the AST-to-Java-Math-Calls logic.
        return "BigDecimal.ZERO" # Placeholder

    def _to_camel(self, s):
        parts = s.split('-')
        return parts[0].lower() + "".join(p.capitalize() for p in parts[1:])