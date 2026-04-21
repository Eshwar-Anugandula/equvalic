"""
Test Manifest Enhancements
Validates that all Phase 1 critical fixes are working correctly

Tests:
1. 88-level condition name extraction
2. Working storage variable extraction
3. INSPECT statement parsing
4. STRING statement parsing
5. ACCEPT statement enhancement
6. EVALUATE statement enhancement
7. Arithmetic operation enhancement
8. Program classification
9. Spring Boot annotations
10. Method signature enhancement
"""

import sys
import json
from pathlib import Path
from typing import Dict, Any

sys.path.insert(0, str(Path(__file__).parent))

from apply_manifest_enhancements import ManifestEnhancementPipeline
from utils.system_logging import SystemLogger

logger = SystemLogger("test_manifest_enhancements")


class ManifestEnhancementTests:
    """Test suite for manifest enhancements"""
    
    def __init__(self):
        self.pipeline = ManifestEnhancementPipeline()
        self.passed = 0
        self.failed = 0
    
    def run_all_tests(self):
        """Run all test cases"""
        logger.info("🧪 Running Manifest Enhancement Tests...")
        logger.info("=" * 80)
        
        # Phase 1-2 Tests
        self.test_condition_name_extraction()
        self.test_working_storage_extraction()
        self.test_program_classification()
        self.test_spring_annotations()
        self.test_statement_enhancements()
        
        # Phase 3 Tests (NEW!)
        self.test_repository_generation()
        self.test_required_imports()
        self.test_exception_generation()
        self.test_class_naming_fix()
        self.test_utility_generation()
        
        logger.info("=" * 80)
        logger.info(f"✅ Tests Passed: {self.passed}")
        logger.info(f"❌ Tests Failed: {self.failed}")
        
        return self.failed == 0
    
    def test_condition_name_extraction(self):
        """Test 88-level condition name extraction"""
        logger.info("\n📋 Test 1: 88-Level Condition Name Extraction")
        
        # Create mock IR with 88-level conditions
        ir_data = {
            "program_name": "TEST",
            "data_model": {
                "records": [
                    {
                        "name": "WS-CALC-RECORD",
                        "level": 1,
                        "fields": [
                            {
                                "name": "WS-OPERATION",
                                "level": 5,
                                "pic": "X(10)",
                                "type": "STRING"
                            },
                            {
                                "name": "WS-RETURN-CODE",
                                "level": 5,
                                "pic": "9(2)",
                                "type": "INTEGER"
                            }
                        ],
                        "conditions": [
                            {
                                "name": "WS-OP-ADD",
                                "parent_field": "WS-OPERATION",
                                "condition_values": ["ADD"]
                            },
                            {
                                "name": "WS-OP-SUBTRACT",
                                "parent_field": "WS-OPERATION",
                                "condition_values": ["SUBTRACT"]
                            },
                            {
                                "name": "WS-SUCCESS",
                                "parent_field": "WS-RETURN-CODE",
                                "condition_values": ["00"]
                            }
                        ]
                    }
                ]
            }
        }
        
        # Apply enhancement
        enhanced_ir = self.pipeline.enhance_ir_with_conditions(ir_data)
        
        # Validate
        record = enhanced_ir["data_model"]["records"][0]
        
        # Find WS-OPERATION field
        ws_operation = None
        ws_return_code = None
        for field in record["fields"]:
            if field["name"] == "WS-OPERATION":
                ws_operation = field
            elif field["name"] == "WS-RETURN-CODE":
                ws_return_code = field
        
        # Check WS-OPERATION has condition names
        if ws_operation and "condition_names" in ws_operation:
            cond_names = ws_operation["condition_names"]
            if len(cond_names) == 2:
                # Find WS-OP-ADD condition (order may vary)
                ws_op_add = None
                for cond in cond_names:
                    if cond["name"] == "WS-OP-ADD":
                        ws_op_add = cond
                        break
                
                if ws_op_add:
                    if ws_op_add["java_name"] == "isOpAdd":
                        if "java_implementation" in ws_op_add:
                            logger.info("   ✅ WS-OPERATION condition names extracted correctly")
                            self.passed += 1
                            return
                    else:
                        logger.error(f"      java_name mismatch: expected 'isOpAdd', got '{ws_op_add.get('java_name')}'")
                else:
                    logger.error(f"      WS-OP-ADD not found. Available conditions: {[c['name'] for c in cond_names]}")
            else:
                logger.error(f"      Expected 2 conditions, found {len(cond_names)}")
        
        logger.error("   ❌ Condition name extraction failed")
        if ws_operation:
            logger.error(f"      WS-OPERATION has condition_names: {'condition_names' in ws_operation}")
            if "condition_names" in ws_operation:
                logger.error(f"      Number of conditions: {len(ws_operation['condition_names'])}")
                # Print first condition details
                if ws_operation['condition_names']:
                    first_cond = ws_operation['condition_names'][0]
                    logger.error(f"      First condition: name={first_cond.get('name')}, java_name={first_cond.get('java_name')}")
        else:
            logger.error("      WS-OPERATION field not found")
        self.failed += 1
    
    def test_working_storage_extraction(self):
        """Test working storage variable extraction"""
        logger.info("\n📋 Test 2: Working Storage Variable Extraction")
        
        # Create mock IR with working storage
        ir_data = {
            "program_name": "MAINPROG",
            "data_model": {
                "records": [
                    {
                        "name": "WS-DISPLAY-RESULT",
                        "level": 1,
                        "fields": [
                            {
                                "name": "WS-DISPLAY-RESULT",
                                "level": 1,
                                "pic": "Z(9)9.99-",
                                "type": "STRING"
                            }
                        ],
                        "metadata": {"section": "WORKING-STORAGE"},
                        "copybook_source": None
                    },
                    {
                        "name": "WS-CONTINUE-FLAG",
                        "level": 1,
                        "fields": [
                            {
                                "name": "WS-CONTINUE-FLAG",
                                "level": 1,
                                "pic": "X",
                                "type": "STRING",
                                "initial_value": "Y"
                            }
                        ],
                        "metadata": {"section": "WORKING-STORAGE"},
                        "copybook_source": None,
                        "conditions": [
                            {
                                "name": "WS-CONTINUE",
                                "parent_field": "WS-CONTINUE-FLAG",
                                "condition_values": ["Y", "y"]
                            },
                            {
                                "name": "WS-STOP",
                                "parent_field": "WS-CONTINUE-FLAG",
                                "condition_values": ["N", "n"]
                            }
                        ]
                    }
                ]
            }
        }
        
        # Extract working storage
        ws_vars = self.pipeline.blueprint_enhancements._extract_working_storage_variables(
            ir_data, "MAINPROG"
        )
        
        # Validate
        if len(ws_vars) == 2:
            # Check first variable
            if ws_vars[0]["name"] == "WS-DISPLAY-RESULT":
                if ws_vars[0]["pic"] == "Z(9)9.99-":
                    if "formatting_details" in ws_vars[0]:
                        # Check second variable
                        if ws_vars[1]["name"] == "WS-CONTINUE-FLAG":
                            if "condition_names" in ws_vars[1]:
                                logger.info("   ✅ Working storage variables extracted correctly")
                                self.passed += 1
                                return
        
        logger.error("   ❌ Working storage extraction failed")
        logger.error(f"      Found {len(ws_vars)} variables, expected 2")
        self.failed += 1
    
    def test_program_classification(self):
        """Test program type classification"""
        logger.info("\n📋 Test 3: Program Type Classification")
        
        # Test MAIN PROGRAM
        main_ir = {
            "program_name": "MAINPROG",
            "data_model": {"records": []},
            "procedure_division": {
                "paragraphs": [
                    {
                        "name": "0000-MAIN-PROCESS",
                        "statements": [
                            {"stype": "STOP", "data": {"stop_type": "RUN"}}
                        ]
                    }
                ]
            }
        }
        
        classification = self.pipeline.blueprint_enhancements._classify_program_type(
            main_ir, "MAINPROG"
        )
        
        if classification["type"] == "MAIN_PROGRAM":
            if classification["entry_point"] == True:
                if classification["java_main_method"] == True:
                    logger.info("   ✅ MAIN PROGRAM classified correctly")
                    self.passed += 1
                else:
                    logger.error("   ❌ java_main_method should be True")
                    self.failed += 1
            else:
                logger.error("   ❌ entry_point should be True")
                self.failed += 1
        else:
            logger.error(f"   ❌ Expected MAIN_PROGRAM, got {classification['type']}")
            self.failed += 1
        
        # Test SUBPROGRAM
        sub_ir = {
            "program_name": "CALCUTIL",
            "data_model": {
                "records": [
                    {
                        "name": "WS-CALC-RECORD",
                        "metadata": {"section": "LINKAGE"}
                    }
                ]
            },
            "procedure_division": {
                "using_parameters": ["WS-CALC-RECORD"],
                "paragraphs": [
                    {
                        "name": "0000-MAIN-PROCESS",
                        "statements": [
                            {"stype": "GOBACK", "data": {}}
                        ]
                    }
                ]
            }
        }
        
        classification = self.pipeline.blueprint_enhancements._classify_program_type(
            sub_ir, "CALCUTIL"
        )
        
        if classification["type"] == "SUBPROGRAM":
            if classification["entry_point"] == False:
                if classification["has_linkage_section"] == True:
                    logger.info("   ✅ SUBPROGRAM classified correctly")
                    self.passed += 1
                else:
                    logger.error("   ❌ has_linkage_section should be True")
                    self.failed += 1
            else:
                logger.error("   ❌ entry_point should be False")
                self.failed += 1
        else:
            logger.error(f"   ❌ Expected SUBPROGRAM, got {classification['type']}")
            self.failed += 1
    
    def test_spring_annotations(self):
        """Test Spring Boot annotation generation"""
        logger.info("\n📋 Test 4: Spring Boot Annotations")
        
        service_info = {
            "name": "MainprogService",
            "type": "SERVICE",
            "methods": [
                {"name": "mainProcess", "mapped_from_paragraph": "0000-MAIN-PROCESS"}
            ],
            "dependencies": ["CalcutilService"]
        }
        
        classification = {
            "type": "MAIN_PROGRAM",
            "spring_boot_application": True
        }
        
        enhanced = self.pipeline.blueprint_enhancements._add_spring_annotations(
            service_info, classification
        )
        
        # Validate
        if "spring_annotations" in enhanced:
            annotations = enhanced["spring_annotations"]
            
            # Check class-level annotations
            if "@Service" in annotations["class_level"]:
                if '@Scope("prototype")' in annotations["class_level"]:
                    # Check method-level annotations
                    if "mainProcess" in annotations["method_level"]:
                        # Check field-level annotations (case-insensitive check)
                        field_keys = [k.lower() for k in annotations["field_level"].keys()]
                        if "calcutilservice" in field_keys:
                            logger.info("   ✅ Spring annotations generated correctly")
                            self.passed += 1
                            return
        
        logger.error("   ❌ Spring annotation generation failed")
        if "spring_annotations" in enhanced:
            annotations = enhanced["spring_annotations"]
            logger.error(f"      Class-level: {annotations.get('class_level', [])}")
            logger.error(f"      Method-level: {list(annotations.get('method_level', {}).keys())}")
            logger.error(f"      Field-level: {list(annotations.get('field_level', {}).keys())}")
        else:
            logger.error("      spring_annotations key not found in enhanced service")
        self.failed += 1
    
    def test_statement_enhancements(self):
        """Test statement enhancement (ACCEPT, EVALUATE, arithmetic)"""
        logger.info("\n📋 Test 5: Statement Enhancements")
        
        # Test ACCEPT enhancement
        accept_stmt = {
            "stype": "ACCEPT",
            "data": {
                "variable": "WS-OPERAND-1"
            }
        }
        
        symbol_table = {
            "WS-OPERAND-1": {
                "type": "BigDecimal",
                "pic": "S9(9)V99"
            }
        }
        
        enhanced = self.pipeline.ir_enhancements._enhance_accept_statement(
            accept_stmt, symbol_table
        )
        
        if "java_implementation" in enhanced["data"]:
            if "complete_code" in enhanced["data"]["java_implementation"]:
                logger.info("   ✅ ACCEPT statement enhanced correctly")
                self.passed += 1
            else:
                logger.error("   ❌ ACCEPT enhancement missing complete_code")
                self.failed += 1
        else:
            logger.error("   ❌ ACCEPT enhancement failed")
            self.failed += 1
        
        # Test EVALUATE enhancement
        evaluate_stmt = {
            "stype": "EVALUATE",
            "data": {
                "subject": "TRUE",
                "when_clauses": [
                    {
                        "condition": "WS-OP-ADD",
                        "statements": [
                            {"stype": "PERFORM", "data": {"target": "2100-ADD-OPERATION"}}
                        ]
                    }
                ]
            }
        }
        
        condition_names = {
            "WS-OP-ADD": {
                "java_name": "isOpAdd"
            }
        }
        
        enhanced = self.pipeline.ir_enhancements._enhance_evaluate_statement(
            evaluate_stmt, condition_names
        )
        
        if "java_code" in enhanced["data"]:
            if "isOpAdd()" in enhanced["data"]["java_code"]:
                logger.info("   ✅ EVALUATE statement enhanced correctly")
                self.passed += 1
            else:
                logger.error("   ❌ EVALUATE enhancement missing condition method call")
                self.failed += 1
        else:
            logger.error("   ❌ EVALUATE enhancement failed")
            self.failed += 1
        
        # Test arithmetic enhancement
        add_stmt = {
            "stype": "ADD",
            "data": {
                "operands": ["WS-OPERAND-1", "WS-OPERAND-2"],
                "giving": ["WS-RESULT"],
                "rounded": False
            }
        }
        
        symbol_table = {
            "WS-OPERAND-1": {"type": "BigDecimal", "pic": "S9(9)V99"},
            "WS-OPERAND-2": {"type": "BigDecimal", "pic": "S9(9)V99"},
            "WS-RESULT": {"type": "BigDecimal", "pic": "S9(9)V99"}
        }
        
        enhanced = self.pipeline.ir_enhancements._enhance_arithmetic_operation(
            add_stmt, symbol_table
        )
        
        if "java_implementation" in enhanced["data"]:
            if "code" in enhanced["data"]["java_implementation"]:
                if ".add(" in enhanced["data"]["java_implementation"]["code"]:
                    logger.info("   ✅ Arithmetic operation enhanced correctly")
                    self.passed += 1
                else:
                    logger.error("   ❌ Arithmetic enhancement missing .add() method")
                    self.failed += 1
            else:
                logger.error("   ❌ Arithmetic enhancement missing code")
                self.failed += 1
        else:
            logger.error("   ❌ Arithmetic enhancement failed")
            self.failed += 1
    
    def test_repository_generation(self):
        """Test Phase 3: Repository generation"""
        logger.info("\n📋 Test 6: Repository Generation")
        
        test_manifest = {
            "classes": [
                {
                    "name": "Datadef",
                    "type": "DOMAIN",
                    "module": "shared-module",
                    "package": "com.company.shared.model",
                    "records": [
                        {
                            "name": "WS-CALC-RECORD",
                            "fields": [
                                {"name": "WS-OPERATION", "java_name": "wsOperation", "type": "String"},
                                {"name": "WS-RESULT", "java_name": "wsResult", "type": "BigDecimal"}
                            ]
                        }
                    ]
                }
            ]
        }
        
        test_ir = {"procedure_division": {"paragraphs": []}}
        
        enhanced_manifest = self.pipeline.blueprint_enhancements.generate_repositories(
            test_ir, test_manifest
        )
        
        repositories = [c for c in enhanced_manifest.get('classes', []) if c.get('type') == 'REPOSITORY']
        
        if repositories:
            repo = repositories[0]
            if (repo.get('name') == 'DatadefRepository' and
                repo.get('entity') == 'Datadef' and
                repo.get('extends') == 'JpaRepository' and
                len(repo.get('methods', [])) >= 4):
                logger.info("   ✅ Repository generated correctly")
                self.passed += 1
            else:
                logger.error("   ❌ Repository structure incorrect")
                self.failed += 1
        else:
            logger.error("   ❌ No repository generated")
            self.failed += 1
    
    def test_required_imports(self):
        """Test Phase 3: Required imports generation"""
        logger.info("\n📋 Test 7: Required Imports Generation")
        
        test_manifest = {
            "classes": [
                {
                    "name": "TestService",
                    "type": "SERVICE",
                    "spring_annotations": {"class_level": ["@Service", "@Scope(\"prototype\")"]},
                    "records": [],
                    "working_storage_variables": [
                        {"name": "WS-AMOUNT", "type": "BigDecimal"},
                        {"name": "WS-DISPLAY", "type": "BigDecimal", "formatting_details": {
                            "java_implementation": {"requires_imports": ["java.text.DecimalFormat"]}
                        }}
                    ]
                }
            ]
        }
        
        enhanced_manifest = self.pipeline.blueprint_enhancements.generate_required_imports(test_manifest)
        imports = enhanced_manifest.get('required_imports', {})
        
        if ('org.springframework.stereotype' in imports and
            'Service' in imports['org.springframework.stereotype'] and
            'java.math' in imports and
            'BigDecimal' in imports['java.math'] and
            'java.text' in imports and
            'DecimalFormat' in imports['java.text']):
            logger.info("   ✅ Required imports generated correctly")
            self.passed += 1
        else:
            logger.error(f"   ❌ Required imports incomplete: {imports}")
            self.failed += 1
    
    def test_exception_generation(self):
        """Test Phase 3: Exception generation"""
        logger.info("\n📋 Test 8: Exception Generation")
        
        test_ir = {
            "procedure_division": {
                "paragraphs": [
                    {
                        "name": "2400-DIVIDE-OPERATION",
                        "statements": [
                            {"stype": "DIVIDE", "data": {"dividend": "A", "divisor": "B"}}
                        ]
                    }
                ]
            }
        }
        
        enhanced_manifest = self.pipeline.blueprint_enhancements.generate_exceptions(
            test_ir, {"classes": []}
        )
        exceptions = [c for c in enhanced_manifest.get('classes', []) if c.get('type') == 'EXCEPTION']
        
        exception_names = [e.get('name') for e in exceptions]
        
        if ('BusinessException' in exception_names and
            'DivisionByZeroException' in exception_names and
            'CalculationException' in exception_names):
            logger.info("   ✅ Exceptions generated correctly")
            self.passed += 1
        else:
            logger.error(f"   ❌ Exception generation incomplete: {exception_names}")
            self.failed += 1
    
    def test_class_naming_fix(self):
        """Test Phase 3: Class naming fix"""
        logger.info("\n📋 Test 9: Class Naming Fix")
        
        test_manifest = {
            "classes": [
                {
                    "name": "Datadef",
                    "type": "DOMAIN",
                    "mapped_from": "DATADEF",
                    "file_path": "shared-module/src/main/java/com/company/shared/model/Datadef.java",
                    "records": [
                        {"name": "WS-CALC-RECORD", "fields": []}
                    ]
                }
            ]
        }
        
        enhanced_manifest = self.pipeline.blueprint_enhancements.fix_class_naming(test_manifest)
        domain_class = enhanced_manifest['classes'][0]
        
        if (domain_class.get('name') == 'WsCalcRecord' and
            domain_class.get('original_copybook_name') == 'DATADEF' and
            'WsCalcRecord' in domain_class.get('file_path', '')):
            logger.info("   ✅ Class naming fixed correctly")
            self.passed += 1
        else:
            logger.error(f"   ❌ Class naming fix failed: {domain_class.get('name')}")
            self.failed += 1
    
    def test_utility_generation(self):
        """Test Phase 3: Utility generation"""
        logger.info("\n📋 Test 10: Utility Generation")
        
        test_ir = {
            "procedure_division": {
                "paragraphs": [
                    {
                        "name": "2100-ADD-OPERATION",
                        "statements": [
                            {"stype": "ADD", "data": {}},
                            {"stype": "INSPECT", "data": {}}
                        ]
                    }
                ]
            }
        }
        
        enhanced_manifest = self.pipeline.blueprint_enhancements.generate_utilities(
            test_ir, {"classes": []}
        )
        utilities = [c for c in enhanced_manifest.get('classes', []) if c.get('type') == 'UTILITY']
        
        utility_names = [u.get('name') for u in utilities]
        
        if ('CobolMathUtils' in utility_names and
            'CobolStringUtils' in utility_names):
            logger.info("   ✅ Utilities generated correctly")
            self.passed += 1
        else:
            logger.error(f"   ❌ Utility generation incomplete: {utility_names}")
            self.failed += 1


def main():
    """Main entry point"""
    tests = ManifestEnhancementTests()
    success = tests.run_all_tests()
    
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
