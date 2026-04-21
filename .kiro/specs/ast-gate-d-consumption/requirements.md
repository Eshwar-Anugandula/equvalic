# Requirements Document

## Introduction

This feature enables the Conversion Engine to load COBOL AST (Abstract Syntax Tree) files produced by the Analysis Engine and make them available as an attribute on the ConversionEngine. The COBOL AST provides structural knowledge of the original source program — paragraph boundaries, data division layouts, PERFORM targets, and statement-level context — for use by any downstream component that needs it.

## Glossary

- **ManifestLoader**: The component (`manifest_loader.py`) responsible for loading all Analysis Engine artifacts from disk into the Conversion Engine's memory.
- **AST_File**: A JSON file produced by the Analysis Engine's TreeSitterParserWrapper, containing the parsed COBOL syntax tree for a single program. Located at `analysis/{batch|online}_{PROGRAM}/ast/{PROGRAM}_ast.json`.
- **ConversionEngine**: The main orchestrator (`generator.py`) that loads artifacts, runs code generation, and invokes downstream pipelines.

## Requirements

### Requirement 1: Load AST Files from Analysis Engine Output

**User Story:** As a conversion engineer, I want the ManifestLoader to load COBOL AST files from the Analysis Engine output, so that downstream components can access the original program structure.

#### Acceptance Criteria

1. WHEN the analysis output directory contains AST files at `analysis/{batch|online}_{PROGRAM}/ast/{PROGRAM}_ast.json`, THE ManifestLoader SHALL load each AST file and return a dictionary mapping program name to parsed AST data.
2. WHEN an AST file contains invalid JSON, THE ManifestLoader SHALL log an error identifying the program name and file path, and exclude that program from the AST result.
3. WHEN no AST files are found in the analysis output directory, THE ManifestLoader SHALL return an empty dictionary and log a warning.
4. THE ManifestLoader SHALL support a fallback path of `ast/*.json` at the artifacts root when no per-program AST directories are found.
5. WHEN an AST file is loaded successfully, THE ManifestLoader SHALL store the AST data keyed by the same program name used for the corresponding IR file.

### Requirement 2: ConversionEngine Loads and Stores AST Data

**User Story:** As a conversion engineer, I want the ConversionEngine to load AST data during initialization alongside IR files, so that AST data is available for all downstream pipeline phases.

#### Acceptance Criteria

1. WHEN the ConversionEngine initializes, THE ConversionEngine SHALL call `ManifestLoader.load_ast_files()` and store the result in an `ast_files` attribute.
2. WHEN AST data is loaded, THE ConversionEngine SHALL log the number of programs for which AST data was loaded.
3. WHEN AST loading fails with an unexpected exception, THE ConversionEngine SHALL log a warning and set `ast_files` to an empty dictionary, without blocking initialization.

### Requirement 3: AST Data Keying Consistency

**User Story:** As a conversion engineer, I want AST data to be keyed consistently with IR data, so that the correct AST is matched to the correct program during any downstream usage.

#### Acceptance Criteria

1. THE ManifestLoader SHALL derive AST program keys using the same naming convention used for IR program keys (stripping the `batch_` or `online_` prefix from the directory name).
2. WHEN the ConversionEngine looks up AST data for a specific program, THE ConversionEngine SHALL use the same program name key used for the IR data.
3. IF an AST file exists for a program but the corresponding IR file does not, THEN THE ManifestLoader SHALL log a warning identifying the orphaned AST file.
