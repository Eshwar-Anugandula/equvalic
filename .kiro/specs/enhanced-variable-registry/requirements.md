# Requirements Document: Enhanced Variable Registry

## Introduction

This feature adopts the sandbox's mature `EnhancedVariableRegistry` pattern into the main Conversion Engine pipeline. The registry will be built during Phase 0 / early initialization from IR data, serialized into IR metadata under the key `enhanced_variable_registry`, and consumed by Gate B.1 as an immutable type contract. This replaces the limited 6-attribute `FieldInfo` in `GroundTruthRegistry` with the full ~20-attribute `FieldTypeMapping` richness for LLM service generation, while maintaining backward compatibility for existing consumers (Gate C, Gate D, reviewer agent).

---

## Glossary

- **Conversion_Engine**: The `ConversionEngine` class in `core/generator.py` that orchestrates the 9-phase COBOL-to-Java pipeline.
- **Enhanced_Variable_Registry**: The `EnhancedVariableRegistry` class in `core/enhanced_variable_registry.py` that maps COBOL fields to rich `FieldTypeMapping` entries with ~20 attributes (domain_type, dao_parsing_type, getter/setter types, semantic flags, conversion rules).
- **FieldTypeMapping**: A dataclass representing a single COBOL field's complete Java type mapping, including cobol_name, java_type, domain_type, dao_parsing_type, getter_return_type, setter_parameter_type, pic_clause, precision, scale, conversion_rule, is_immutable, is_type_override_intentional, and semantic flags.
- **Ground_Truth_Registry**: The existing `GroundTruthRegistry` class in `core/ground_truth_registry.py` with 6-attribute `FieldInfo` entries, used by Gate C, Gate D, and the reviewer agent.
- **IR_Metadata**: The dictionary-based intermediate representation data (`ir_data`) that flows between pipeline phases, stored per program.
- **EVR_KEY**: The constant string `"enhanced_variable_registry"` used as the key for storing and retrieving the serialized Enhanced_Variable_Registry in IR metadata. Both the writer (Phase 0) and reader (Gate B.1) SHALL reference this constant — never a string literal.
- **Gate_B1**: The LLM-based service generation step within Phase 5 that produces Java service classes from COBOL IR data.
- **Phase_0**: The early initialization phase in `ConversionEngine.__init__` that runs IR deduplication, shared copybook detection, and type consistency enforcement before code generation begins.
- **Finalization**: The process of calling `finalize_registry()` to mark all `FieldTypeMapping` entries as immutable, sealing the registry against further modification.
- **Degraded_Mode**: A fallback operating mode where the pipeline continues with default type mappings when the Enhanced_Variable_Registry is empty but finalized.
- **Word_Boundary_Matching**: A regex-based field name classification technique using negative lookbehinds for COBOL hyphenation to prevent false positive matches (e.g., "ACCOUNT-DISCOUNT" incorrectly matching "COUNT").
- **AST_Fallback**: An emergency recovery path (`build_from_ast_fallback()`) that builds a registry directly from the raw COBOL AST when IR-based extraction produces no records.
- **Enhanced_Method_Constraints**: Per-paragraph constraint dictionaries containing required classes, type validation rules, and access patterns derived from the Enhanced_Variable_Registry for LLM prompt enrichment.

---

## Requirements

### Requirement 1: Build Enhanced Variable Registry During Phase 0

**User Story:** As a pipeline operator, I want the Enhanced Variable Registry built during Phase 0 initialization, so that rich type mappings are available to all downstream phases.

#### Acceptance Criteria

1. WHEN the Conversion_Engine initializes and IR files are loaded, THE Conversion_Engine SHALL build an Enhanced_Variable_Registry instance for each program by calling `register_from_ir_program()` with the program's IR data.

2. WHEN the Enhanced_Variable_Registry processes IR data, THE Enhanced_Variable_Registry SHALL reset its internal state (`field_type_mappings`, `variable_ownership`, `java_classes`, `method_signatures`, `enhanced_method_constraints`) before building from a new IR program.

3. WHEN the IR data_model contains records, THE Enhanced_Variable_Registry SHALL create a `FieldTypeMapping` entry for each field in each record, populating all available attributes (cobol_name, java_type, domain_type, dao_parsing_type, getter_return_type, setter_parameter_type, pic_clause, precision, scale, conversion_rule, semantic flags).

4. WHEN the IR data_model contains no records, THE Enhanced_Variable_Registry SHALL fall back to `data_model.classes` as an alternative source of field definitions.

5. WHEN the Enhanced_Variable_Registry processes an IR record, THE Enhanced_Variable_Registry SHALL create a `JavaClassInfo` entry in `java_classes` for that record with the PascalCase name and a "Record" suffix.

6. WHEN the IR data contains DB2 metadata, THE Enhanced_Variable_Registry SHALL explicitly extract DB2 host variables from `ir_data["metadata"]["dialects"]["db2"]["all_host_variables"]` and create corresponding `FieldTypeMapping` entries to ensure LLM service generation receives proper SQL parameter types.

7. IF any key in the path `ir_data["metadata"]["dialects"]["db2"]["all_host_variables"]` is absent, THE Enhanced_Variable_Registry SHALL skip DB2 host variable extraction without raising an error and without logging a warning for programs that have no DB2 metadata.

---

### Requirement 2: Finalize and Serialize Registry into IR Metadata

**User Story:** As a pipeline operator, I want the registry finalized and serialized into IR metadata, so that downstream phases receive an immutable type contract.

#### Acceptance Criteria

1. WHEN the Enhanced_Variable_Registry has been built for a program, THE Conversion_Engine SHALL call `finalize_registry()` to mark all FieldTypeMapping entries as immutable and set the `_is_finalized` flag to True.

2. WHEN `finalize_registry()` is called, THE Enhanced_Variable_Registry SHALL set `is_immutable` to True on every FieldTypeMapping entry in `field_type_mappings`.

3. WHEN the registry is finalized, THE Conversion_Engine SHALL call `to_dict()` and store the resulting dictionary in the program's IR metadata under the key `EVR_KEY` (`"enhanced_variable_registry"`). Both the write path (this requirement) and the read path (Requirement 5 AC1) SHALL reference the same `EVR_KEY` constant — never a string literal — to ensure they remain synchronized.

4. THE Enhanced_Variable_Registry SHALL implement `to_dict()` such that the output contains all FieldTypeMapping attributes, the `_is_finalized` flag, type_consistency_rules, and enhanced_method_constraints.

---

### Requirement 3: Serialization Round-Trip Integrity

**User Story:** As a pipeline developer, I want serialization and deserialization to produce equivalent registries, so that no type information is lost across pipeline stages.

#### Acceptance Criteria

1. FOR ALL valid Enhanced_Variable_Registry instances, THE Enhanced_Variable_Registry SHALL produce an equivalent registry when `from_dict(registry.to_dict())` is called — meaning every FieldTypeMapping entry has identical attribute values. Numeric fields (`precision`, `scale`) SHALL be stored as integers, not floats, ensuring exact equality after JSON serialization and deserialization without floating-point drift.

2. WHEN `from_dict()` deserializes a registry dictionary, THE Enhanced_Variable_Registry SHALL reconstruct all FieldTypeMapping entries with their original cobol_name, java_type, domain_type, dao_parsing_type, getter_return_type, setter_parameter_type, conversion_rule, is_immutable flag, is_type_override_intentional flag, and semantic flags.

3. WHEN `from_dict()` deserializes a registry dictionary, THE Enhanced_Variable_Registry SHALL restore the `_is_finalized` flag, type_consistency_rules, and enhanced_method_constraints to their serialized values.

---

### Requirement 4: Immutability Enforcement

**User Story:** As a pipeline developer, I want the registry to enforce immutability after finalization, so that downstream consumers cannot accidentally corrupt type mappings.

#### Acceptance Criteria

1. WHEN `validate_immutability()` is called on a finalized registry with field mappings, THE Enhanced_Variable_Registry SHALL verify that every FieldTypeMapping has `is_immutable` set to True and raise a ValueError listing non-immutable fields if any are found.

2. WHEN `validate_immutability()` is called on an empty registry that has `_is_finalized` set to True, THE Enhanced_Variable_Registry SHALL log a warning indicating the registry is operating in Degraded_Mode and return without raising an error.

3. WHEN `validate_immutability()` is called on an empty registry that has `_is_finalized` set to False, THE Enhanced_Variable_Registry SHALL raise a ValueError indicating the registry is empty and not finalized.

4. WHEN `validate_immutability()` is called on a non-empty registry that has `_is_finalized` set to False, THE Enhanced_Variable_Registry SHALL raise a ValueError indicating that `finalize_registry()` must be called before validation can proceed.

---

### Requirement 5: Gate B.1 Consumption of Enhanced Variable Registry

**User Story:** As a pipeline operator, I want Gate B.1 to consume the Enhanced Variable Registry, so that LLM service generation uses rich type mappings instead of limited FieldInfo data.

#### Acceptance Criteria

1. WHEN Gate_B1 generates a service for a program, THE Conversion_Engine SHALL deserialize the Enhanced_Variable_Registry from `ir_data[EVR_KEY]` (where `EVR_KEY = "enhanced_variable_registry"`) using `from_dict()`.

2. WHEN Gate_B1 has deserialized the registry, THE Conversion_Engine SHALL call `validate_immutability()` to confirm the registry is sealed before using it for generation.

3. WHEN Gate_B1 constructs the LLM prompt for a paragraph, THE Conversion_Engine SHALL call `get_enhanced_constraints_for_llm(method_name)` to retrieve type validation rules, required classes, getter/setter types, and conversion rules from the Enhanced_Variable_Registry.

4. WHEN Gate_B1 constructs the LLM prompt, THE Conversion_Engine SHALL include the FieldTypeMapping attributes (domain_type, dao_parsing_type, getter_return_type, setter_parameter_type, conversion_rule) in the prompt context for each accessed variable.

5. IF the Enhanced_Variable_Registry is absent from IR metadata or deserialization fails, THEN THE Conversion_Engine SHALL log a warning and proceed using the Ground_Truth_Registry as the type authority for Gate B.1 generation, following the same fallback behavior as all other existing consumers.

---

### Requirement 6: Enhanced Method Constraints per Paragraph

**User Story:** As a pipeline operator, I want per-paragraph method constraints derived from the Enhanced Variable Registry, so that the LLM receives precise type validation rules for each service method.

#### Acceptance Criteria

1. WHEN the Enhanced_Variable_Registry builds method constraints, THE Enhanced_Variable_Registry SHALL generate an `enhanced_method_constraints` entry for each paragraph containing: required_classes, type_validation_rules, access_patterns_with_types, setter_validation_rules, and cross_class_dependencies.

2. WHEN `get_enhanced_constraints_for_llm(method_name)` is called, THE Enhanced_Variable_Registry SHALL return a formatted string structured as labelled key-value sections in the following order: (1) TYPE VALIDATION RULES listing each field with its domain_type and conversion_rule, (2) REQUIRED IMPORTS listing fully qualified class names, (3) GETTER/SETTER SIGNATURES listing method names with return and parameter types, (4) CONVERSION RULES listing any explicit conversion logic. Each section SHALL be prefixed with its label on its own line. An empty section SHALL be omitted entirely.

3. IF `get_enhanced_constraints_for_llm()` is called with a method name that has no constraints, THEN THE Enhanced_Variable_Registry SHALL return an empty string.

---

### Requirement 7: Word-Boundary Matching in Field Purpose Classification

**User Story:** As a pipeline developer, I want field purpose classification to use strict word-boundary matching, so that substrings within hyphenated COBOL field names are not incorrectly classified.

#### Acceptance Criteria

1. WHEN `_determine_field_purpose_from_dict()` classifies a field name for ANY purpose, THE Enhanced_Variable_Registry SHALL use regex patterns that explicitly account for COBOL hyphenation using negative lookbehinds (ensuring alphabetical characters do not immediately precede the keyword match), not solely standard `\b` word boundaries. This applies to all purpose classifications including COUNTER, AMOUNT, DATE, FLAG, and IDENTIFIER.

2. WHEN a field named "ACCOUNT-BALANCE" is classified, THE Enhanced_Variable_Registry SHALL return a purpose other than COUNTER or AMOUNT.

3. WHEN a field named "ACCOUNT-DISCOUNT" is classified, THE Enhanced_Variable_Registry SHALL return a purpose other than COUNTER (the substring "COUNT" within "DISCOUNT" SHALL NOT trigger a COUNTER match).

4. WHEN a field named "RECORD-COUNT" is classified, THE Enhanced_Variable_Registry SHALL return COUNTER as the purpose.

---

### Requirement 8: AST Fallback for Empty IR

**User Story:** As a pipeline operator, I want an emergency AST fallback when IR extraction produces no records, so that the pipeline can continue in degraded mode rather than failing.

#### Acceptance Criteria

1. WHEN `build_from_ast_fallback(ast_json)` is called, THE Enhanced_Variable_Registry SHALL create a new registry instance, traverse the AST to extract field definitions from data division nodes, create FieldTypeMapping entries for each extracted field, and set `_is_finalized` to True. AST extraction SHALL populate at minimum `cobol_name`, `java_type`, and `pic_clause` for each extracted field. Attributes not recoverable from the AST SHALL be set to the following safe defaults: `domain_type = "String"`, `dao_parsing_type = "String"`, `getter_return_type = "String"`, `setter_parameter_type = "String"`, `conversion_rule = None`, `is_type_override_intentional = False`, and all semantic flags (`is_key_field`, `is_nullable`, `is_derived`) set to `False`.

2. WHEN AST extraction succeeds and produces fields, THE Enhanced_Variable_Registry SHALL populate `field_type_mappings` with one entry per extracted field, each marked as immutable (`is_immutable = True`).

3. IF AST extraction fails or produces no fields, THEN THE Enhanced_Variable_Registry SHALL return an empty but finalized registry (`_is_finalized = True`, `field_type_mappings = {}`) and log a warning indicating the AST fallback produced no fields and the pipeline is operating in Degraded_Mode.

---

### Requirement 9: Backward Compatibility with Ground Truth Registry

**User Story:** As a pipeline operator, I want existing Ground Truth Registry consumers to continue working unchanged, so that Gate C, Gate D, and the reviewer agent are not disrupted.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL continue to build and provide the Ground_Truth_Registry to Gate C (type consistency), Gate D (compilation healing), and the reviewer agent through existing code paths.

2. THE Conversion_Engine SHALL not modify the Ground_Truth_Registry's `FieldInfo` dataclass or its `build_from_ir()` method.

3. WHEN both registries are available for a program, THE Conversion_Engine SHALL use the Enhanced_Variable_Registry as the primary type authority for Gate_B1 and the Ground_Truth_Registry for all other existing consumers.

4. The Ground_Truth_Registry SHALL be fully built and treated as read-only before any parallel worker accesses it. THE Conversion_Engine SHALL not permit modification of the Ground_Truth_Registry after Phase 0 completes, ensuring thread-safe concurrent reads by the 1–16 parallel workers in Gate B.1.

---

### Requirement 10: Type Consistency within FieldTypeMapping

**User Story:** As a pipeline developer, I want each FieldTypeMapping to maintain internal type consistency, so that getter/setter types align with domain types.

#### Acceptance Criteria

1. WHEN a FieldTypeMapping is created, THE Enhanced_Variable_Registry SHALL set `getter_return_type` equal to `domain_type` and `setter_parameter_type` equal to `domain_type` unless the `is_type_override_intentional` flag is explicitly set to True on that FieldTypeMapping instance.

2. WHEN `_validate_type_consistency()` runs, THE Enhanced_Variable_Registry SHALL flag any FieldTypeMapping where `getter_return_type` differs from `domain_type` or `setter_parameter_type` differs from `domain_type` as a type consistency violation.

3. WHEN a type consistency violation is flagged and `is_type_override_intentional` is False, THE Enhanced_Variable_Registry SHALL log the violation as a warning AND automatically default the conflicting getter/setter types back to `domain_type` to ensure generation safety.

4. WHEN a type consistency violation is flagged and `is_type_override_intentional` is True, THE Enhanced_Variable_Registry SHALL log the inconsistency as an info-level message and preserve the overridden types unchanged.