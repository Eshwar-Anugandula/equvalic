# Requirements Document

## Introduction

Dependency-Aware Healing integrates the Maven dependency-graph infrastructure from `maven_module_dependency_validator.py` into the post-compilation healing pipeline (`post_compilation_healing_module.py`). Currently the healing module resolves missing imports via brute-force file-system scan (`rglob`) and handles type mismatches with hardcoded regex patterns. The Maven validator already builds a package→module map, parses POM dependencies, and extracts Java imports — but the healing module does not use any of it.

This feature adds three capabilities that sit between the ErrorCollapser (which identifies root causes) and the healing module (which applies fixes):

1. POM-dependency-aware import injection — before injecting an import, verify the target module is a declared POM dependency and auto-add it if missing.
2. Package→module map resolution — use the Maven validator's `_build_package_to_module_map` to resolve ambiguous class names instead of the current priority heuristic.
3. Dependency-aware type inference — scan actual generated class files in dependent modules to infer correct type signatures for type-mismatch healing, rather than relying solely on the COBOL enhanced_registry.

## Glossary

- **Healing_Module**: The existing `PostCompilationHealingModule` class in `core/post_compilation_healing_module.py` that applies targeted fixes to compilation errors.
- **Maven_Validator**: The existing module `core/maven_module_dependency_validator.py` containing functions for POM parsing, package→module mapping, dependency validation, and POM modification.
- **Package_To_Module_Map**: A dictionary mapping Java package prefixes to Maven module names, built by `_build_package_to_module_map()` in the Maven_Validator.
- **POM_Dependency**: A `<dependency>` entry in a Maven child module's `pom.xml` that declares a compile-time dependency on a sibling module.
- **Dependency_Resolver**: A new component (class or mixin) that wraps Maven_Validator functions and exposes them to the Healing_Module for dependency-aware decisions.
- **Import_Injection**: The act of adding an `import` statement to a Java source file to resolve a "cannot find symbol: class X" compilation error.
- **Ambiguous_Class**: A class name that exists in multiple Maven modules, requiring the Package_To_Module_Map to determine the correct fully-qualified import.
- **Type_Signature**: The Java type (class name, generic parameters) of a field, method parameter, or return value in a generated class file.
- **Dependent_Module**: A Maven module that the current module declares as a POM_Dependency.
- **ErrorCollapser**: The existing module in `core/error_collapser.py` that groups cascading compilation errors by root symbol before healing.
- **Project_Root**: The top-level directory of the generated Maven project containing the parent `pom.xml`.
- **Group_ID**: The Maven `groupId` shared by all sibling modules in the generated project.

## Requirements

### Requirement 1: POM-Dependency-Aware Import Injection

**User Story:** As a conversion operator, I want the healing module to verify that the target module is a declared POM dependency before injecting an import, so that injected imports do not produce classpath errors at compile time.

#### Acceptance Criteria

1. WHEN the Healing_Module resolves a missing import to a class in a sibling module, THE Dependency_Resolver SHALL check whether the failing module's POM declares a dependency on the sibling module.
2. WHEN the sibling module is a declared POM_Dependency, THE Healing_Module SHALL inject the import statement as it does today.
3. WHEN the sibling module is not a declared POM_Dependency, THE Dependency_Resolver SHALL invoke `_add_dependency_to_pom` from the Maven_Validator to add the missing dependency before the Healing_Module injects the import.
4. WHEN `_add_dependency_to_pom` succeeds, THE Healing_Module SHALL inject the import and log a message containing the added dependency artifact ID and the target POM file name.
5. IF `_add_dependency_to_pom` fails, THEN THE Healing_Module SHALL skip the import injection for that class and log a warning containing the failing module name and the missing dependency artifact ID.
6. WHEN the resolved class is in the same module as the failing file, THE Dependency_Resolver SHALL skip the POM dependency check and allow the import injection to proceed.
7. THE Dependency_Resolver SHALL cache the parsed POM dependencies per module for the duration of a single healing pass to avoid redundant XML parsing.
8. WHEN the project has no parent `pom.xml` (single-module layout), THE Dependency_Resolver SHALL skip all POM dependency checks and allow the Healing_Module to proceed with its existing behavior.

### Requirement 2: Package→Module Map Resolution for Ambiguous Classes

**User Story:** As a conversion operator, I want the healing module to use the Maven validator's package→module map to resolve ambiguous class names correctly, so that imports point to the correct module instead of relying on a fragile priority heuristic.

#### Acceptance Criteria

1. WHEN the Healing_Module needs to resolve a class name to a fully-qualified import, THE Dependency_Resolver SHALL build the Package_To_Module_Map using `_build_package_to_module_map` from the Maven_Validator.
2. WHEN a class name exists in exactly one package across all modules, THE Dependency_Resolver SHALL return that package's fully-qualified class name without consulting the priority heuristic.
3. WHEN a class name exists in multiple packages across modules, THE Dependency_Resolver SHALL prefer the candidate whose owning module is already a declared POM_Dependency of the failing module.
4. WHEN multiple candidates are declared POM dependencies, THE Dependency_Resolver SHALL fall back to the existing priority heuristic (domain > repository > model > other > service) as a tiebreaker.
5. THE Dependency_Resolver SHALL build the Package_To_Module_Map once per healing pass and cache the result for subsequent lookups within the same pass.
6. WHEN the Package_To_Module_Map is empty (no modules found or single-module project), THE Healing_Module SHALL fall back to the existing `_discover_import_in_project` file-system scan.
7. THE Dependency_Resolver SHALL log the resolution path chosen (map-based vs fallback scan) at DEBUG level for each class name lookup.

### Requirement 3: Dependency-Aware Type Inference from Generated Class Files

**User Story:** As a conversion operator, I want the healing module to scan actual generated Java class files in dependent modules to infer correct type signatures for type-mismatch errors, so that type fixes use real signatures instead of relying solely on the COBOL enhanced_registry.

#### Acceptance Criteria

1. WHEN the Healing_Module encounters a type mismatch error referencing a class from a Dependent_Module, THE Dependency_Resolver SHALL scan the source files of that Dependent_Module to extract the Type_Signature of the referenced field or method.
2. WHEN the Dependency_Resolver finds a matching field or method declaration in the Dependent_Module source, THE Healing_Module SHALL use the extracted Type_Signature for the type-mismatch fix instead of the enhanced_registry type.
3. WHEN the Dependency_Resolver cannot find a matching declaration in any Dependent_Module, THE Healing_Module SHALL fall back to the existing enhanced_registry and regex-based type inference.
4. THE Dependency_Resolver SHALL extract Type_Signatures by parsing Java source files for field declarations (`<access> <type> <name>`) and method return types (`<access> <return_type> <name>(<params>)`).
5. WHEN scanning Dependent_Module sources, THE Dependency_Resolver SHALL only scan modules that are declared POM dependencies of the failing module.
6. THE Dependency_Resolver SHALL cache extracted Type_Signatures per module for the duration of a single healing pass.
7. IF a Dependent_Module source directory does not exist or is empty, THEN THE Dependency_Resolver SHALL skip that module and log a DEBUG message.

### Requirement 4: Dependency Resolver Initialization and Lifecycle

**User Story:** As a conversion operator, I want the dependency resolver to initialize lazily and integrate cleanly with the existing healing pipeline, so that the feature does not break existing healing behavior when Maven infrastructure is unavailable.

#### Acceptance Criteria

1. THE Healing_Module SHALL accept an optional `project_root` parameter and an optional `group_id` parameter in its constructor or healing entry points.
2. WHEN `project_root` is provided and a parent `pom.xml` exists at that path, THE Healing_Module SHALL initialize the Dependency_Resolver with the project root and group ID.
3. WHEN `project_root` is not provided or no parent `pom.xml` exists, THE Healing_Module SHALL operate with its existing behavior and all dependency-aware features SHALL be disabled.
4. THE Dependency_Resolver SHALL be initialized lazily on first use during a healing pass, not at Healing_Module construction time.
5. IF the Dependency_Resolver initialization fails (POM parse error, missing modules), THEN THE Healing_Module SHALL log a warning and fall back to existing behavior for the entire healing pass.
6. WHEN `heal_parsed_errors` or `heal_compilation_errors` is called, THE Healing_Module SHALL pass the `project_path` argument to the Dependency_Resolver as the Project_Root.
7. THE Dependency_Resolver SHALL expose a `reset()` method that clears all cached state (Package_To_Module_Map, POM dependencies, Type_Signatures) so that consecutive healing passes start with fresh data.

### Requirement 5: Logging and Diagnostics

**User Story:** As a conversion operator, I want clear logging of dependency-aware healing decisions, so that I can diagnose why an import was injected, skipped, or why a POM dependency was added.

#### Acceptance Criteria

1. WHEN the Dependency_Resolver adds a POM dependency, THE Dependency_Resolver SHALL log an INFO message containing the source module, target module, and artifact ID.
2. WHEN the Dependency_Resolver skips an import injection due to a failed POM dependency addition, THE Dependency_Resolver SHALL log a WARNING message containing the class name, source module, and target module.
3. WHEN the Dependency_Resolver resolves an ambiguous class using the Package_To_Module_Map, THE Dependency_Resolver SHALL log an INFO message listing all candidate modules and the chosen resolution.
4. WHEN the Dependency_Resolver falls back to the file-system scan, THE Dependency_Resolver SHALL log a DEBUG message indicating the fallback reason.
5. WHEN the Dependency_Resolver extracts a Type_Signature from a Dependent_Module source file, THE Dependency_Resolver SHALL log a DEBUG message containing the class name, field or method name, and inferred type.
