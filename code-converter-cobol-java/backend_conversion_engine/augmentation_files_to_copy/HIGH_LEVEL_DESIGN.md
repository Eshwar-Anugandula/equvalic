# High-Level Design (HLD) - COBOL to Java Conversion Engine

> **Version**: 2.0  
> **Last Updated**: January 2026  
> **Component**: `backend_engine_cbl_java`

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [System Architecture Overview](#2-system-architecture-overview)
3. [Classification: Analysis vs Conversion](#3-classification-analysis-vs-conversion)
4. [ANALYSIS Phase - Detailed Design](#4-analysis-phase---detailed-design)
   - 4.1 [COBOL Parsing Subsystem](#41-cobol-parsing-subsystem)
   - 4.2 [Intermediate Representation (IR) Builder](#42-intermediate-representation-ir-builder)
   - 4.3 [Dependency Graph Construction](#43-dependency-graph-construction)
   - 4.4 [Program Summarization](#44-program-summarization)
   - 4.5 [Enhanced Variable Registry](#45-enhanced-variable-registry)
   - 4.6 [Analysis Orchestrator](#46-analysis-orchestrator)
5. [CONVERSION Phase - Detailed Design](#5-conversion-phase---detailed-design)
   - 5.1 [Blueprint Design Service](#51-blueprint-design-service)
   - 5.2 [Tiered Code Generation](#52-tiered-code-generation)
   - 5.3 [Gate System Architecture](#53-gate-system-architecture)
   - 5.4 [Validation Services](#54-validation-services)
   - 5.5 [Post-Compilation Healing](#55-post-compilation-healing)
   - 5.6 [Generation Orchestrator](#56-generation-orchestrator)
6. [API Layer Design](#6-api-layer-design)
7. [Data Models](#7-data-models)
8. [Technology Stack](#8-technology-stack)
9. [Directory Structure](#9-directory-structure)
10. [Design Patterns & Principles](#10-design-patterns--principles)
11. [Error Handling & Resilience](#11-error-handling--resilience)
12. [Observability & Logging](#12-observability--logging)
13. [Appendices](#13-appendices)

---

## 1. Executive Summary

### 1.1 Purpose

The **backend_engine_cbl_java** is a sophisticated enterprise-grade code conversion engine that transforms legacy COBOL programs into modern, production-ready Spring Boot Java applications. The engine employs a multi-stage pipeline architecture combining:

- **Deterministic parsing and template generation** for structural consistency
- **LLM-assisted code generation** for complex business logic translation
- **Multi-gate validation system** for quality assurance
- **Automatic healing capabilities** for compilation error resolution

### 1.2 Key Capabilities

| Capability | Description |
|------------|-------------|
| **COBOL Parsing** | Tree-sitter based parsing with Prolog DCG fallback for robustness |
| **Semantic Analysis** | Deep IR construction capturing data structures, control flow, and dependencies |
| **Architecture Design** | LLM-assisted blueprint generation for Spring Boot microservice architecture |
| **Code Generation** | Hybrid deterministic + LLM approach for Java code generation |
| **Validation** | 4-gate validation system (Pre-LLM, Post-LLM, Type Consistency, Healing) |
| **Compilation** | Maven-based compilation validation with Docker isolation |
| **Test Generation** | JUnit test scaffolding and math validation test generation |

### 1.3 Target Output

The engine produces a complete, compilable Spring Boot Maven project including:

- JPA Entity classes with proper annotations
- Spring Data JPA Repository interfaces
- Service classes with translated business logic
- Utility classes (CobolMath for COBOL-compatible arithmetic)
- Data serialization classes for EBCDIC conversion
- Spring Boot configuration files
- JUnit test scaffolding

---

## 2. System Architecture Overview

### 2.1 High-Level Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                        COBOL TO JAVA CONVERSION ENGINE                              │
│                           (backend_engine_cbl_java)                                 │
├─────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                     │
│  ┌───────────────────────────────────────────────────────────────────────────────┐ │
│  │                              API LAYER (FastAPI)                              │ │
│  │  ┌─────────────────┐ ┌──────────────────┐ ┌────────────────────────────────┐ │ │
│  │  │ Projects Router │ │ Modular Convert  │ │ Hierarchical Convert Router    │ │ │
│  │  └─────────────────┘ └──────────────────┘ └────────────────────────────────┘ │ │
│  └───────────────────────────────────────────────────────────────────────────────┘ │
│                                       │                                             │
│                                       ▼                                             │
│  ┌─────────────────────────────────────────────────────────────────────────────────┐│
│  │                          ORCHESTRATION LAYER                                    ││
│  │  ┌─────────────────────────────┐    ┌─────────────────────────────────────┐    ││
│  │  │   Analysis Orchestrator     │    │     Generation Orchestrator         │    ││
│  │  │   (Parse → IR → Summary)    │    │   (Blueprint → Code → Validate)     │    ││
│  │  └─────────────────────────────┘    └─────────────────────────────────────┘    ││
│  └─────────────────────────────────────────────────────────────────────────────────┘│
│                     │                                    │                          │
│                     ▼                                    ▼                          │
│  ┌──────────────────────────────────┐  ┌────────────────────────────────────────┐  │
│  │        ANALYSIS PHASE            │  │         CONVERSION PHASE               │  │
│  │                                  │  │                                        │  │
│  │  ┌────────────────────────────┐  │  │  ┌──────────────────────────────────┐  │  │
│  │  │ COBOL Parser Service       │  │  │  │ Blueprint Service                │  │  │
│  │  │ (Tree-sitter + Prolog DCG) │  │  │  │ (Java Design Agent - LLM)        │  │  │
│  │  └────────────────────────────┘  │  │  └──────────────────────────────────┘  │  │
│  │              │                   │  │              │                         │  │
│  │              ▼                   │  │              ▼                         │  │
│  │  ┌────────────────────────────┐  │  │  ┌──────────────────────────────────┐  │  │
│  │  │ IR Builder                 │  │  │  │ Code Generator Service           │  │  │
│  │  │ (AST → IR Transformation)  │  │  │  │ (Templates + LLM Hybrid)         │  │  │
│  │  └────────────────────────────┘  │  │  └──────────────────────────────────┘  │  │
│  │              │                   │  │              │                         │  │
│  │              ▼                   │  │              ▼                         │  │
│  │  ┌────────────────────────────┐  │  │  ┌──────────────────────────────────┐  │  │
│  │  │ Dependency Graph Builder   │  │  │  │ Validation Service               │  │  │
│  │  │ (Call Graph + Pruning)     │  │  │  │ (Structural + IR Comparison)     │  │  │
│  │  └────────────────────────────┘  │  │  └──────────────────────────────────┘  │  │
│  │              │                   │  │              │                         │  │
│  │              ▼                   │  │              ▼                         │  │
│  │  ┌────────────────────────────┐  │  │  ┌──────────────────────────────────┐  │  │
│  │  │ Program Summarizer         │  │  │  │ Type Consistency Engine (Gate C) │  │  │
│  │  │ (LLM-Based Summarization)  │  │  │  │ (BigDecimal ↔ String Fixes)      │  │  │
│  │  └────────────────────────────┘  │  │  └──────────────────────────────────┘  │  │
│  │              │                   │  │              │                         │  │
│  │              ▼                   │  │              ▼                         │  │
│  │  ┌────────────────────────────┐  │  │  ┌──────────────────────────────────┐  │  │
│  │  │ Enhanced Variable Registry │  │  │  │ Post-Compilation Healing (Gate D)│  │  │
│  │  │ (Type Immutability)        │  │  │  │ (Error-to-Action Mapping)        │  │  │
│  │  └────────────────────────────┘  │  │  └──────────────────────────────────┘  │  │
│  │                                  │  │                                        │  │
│  └──────────────────────────────────┘  └────────────────────────────────────────┘  │
│                                                                                     │
│  ┌─────────────────────────────────────────────────────────────────────────────────┐│
│  │                           INFRASTRUCTURE LAYER                                  ││
│  │  ┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐ ┌───────────────┐ ││
│  │  │ Docker Manager  │ │ LLM Client      │ │ File System     │ │ Logging       │ ││
│  │  │ (Parsers/Maven) │ │ (GPT-5/Claude)  │ │ (I/O Utilities) │ │ (Observability)│ ││
│  │  └─────────────────┘ └─────────────────┘ └─────────────────┘ └───────────────┘ ││
│  └─────────────────────────────────────────────────────────────────────────────────┘│
│                                                                                     │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Data Flow Overview

```
                    COBOL Source Code (.cbl/.CBL)
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      ANALYSIS PHASE                             │
│  ┌─────────────┐   ┌─────────────┐   ┌─────────────────────┐   │
│  │ Preprocessor│──▶│ AST Parser  │──▶│ IR Builder          │   │
│  └─────────────┘   └─────────────┘   └─────────────────────┘   │
│                                              │                  │
│                         ┌────────────────────┼────────────────┐ │
│                         ▼                    ▼                ▼ │
│                 ┌──────────────┐    ┌──────────────┐  ┌──────────────┐
│                 │ IR.json      │    │ dep_graph.json│  │ summary.json │
│                 └──────────────┘    └──────────────┘  └──────────────┘
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     CONVERSION PHASE                            │
│  ┌─────────────────┐   ┌──────────────────┐   ┌──────────────┐ │
│  │ Blueprint Design│──▶│ Code Generation  │──▶│ Validation   │ │
│  │ (LLM)           │   │ (Templates + LLM)│   │ (4-Gate)     │ │
│  └─────────────────┘   └──────────────────┘   └──────────────┘ │
│                                                      │          │
│                         ┌────────────────────────────┼────────┐ │
│                         ▼                            ▼        ▼ │
│               ┌───────────────────┐       ┌──────────────────────┐
│               │ blueprint.json    │       │ Spring Boot Project  │
│               └───────────────────┘       │  ├── pom.xml         │
│                                           │  ├── src/main/java/  │
│                                           │  └── src/test/java/  │
│                                           └──────────────────────┘
└─────────────────────────────────────────────────────────────────┘
```

---

## 3. Classification: Analysis vs Conversion

The engine's components are classified into two primary functional domains:

### 3.1 Classification Matrix

| Phase | Component | Location | Type | Description |
|-------|-----------|----------|------|-------------|
| **ANALYSIS** | CobolParserService | `services/cobol_parser_service.py` | Core | Tree-sitter + Prolog DCG parsing |
| **ANALYSIS** | CobolPreprocessor | `cobol_preprocessor.py` | Core | FIXED/VARIABLE format normalization |
| **ANALYSIS** | IR Conversion | `core/ir_conversion.py` | Core | AST → IR transformation |
| **ANALYSIS** | Dependency Graph Utils | `core/dependency_graph_utils.py` | Core | Call graph construction |
| **ANALYSIS** | Program Summarizer | `modules/analysis/core/summarizer.py` | LLM | Business logic summarization |
| **ANALYSIS** | Enhanced Variable Registry | `core/enhanced_variable_registry.py` | Core | Type tracking & immutability |
| **ANALYSIS** | Parser Service | `modules/analysis/services/parser_service.py` | Service | Parser coordination |
| **ANALYSIS** | IR Builder | `modules/analysis/core/ir_builder.py` | Service | IR building coordination |
| **ANALYSIS** | Analysis Orchestrator | `modules/analysis/services/analysis_orchestrator.py` | Orchestrator | Full analysis pipeline |
| **CONVERSION** | Blueprint Service | `modules/generation/services/blueprint_service.py` | LLM | Architecture design |
| **CONVERSION** | Java Design Agent | `core/java_design_agent.py` | LLM | artifact_type decisions |
| **CONVERSION** | Java Template Generator | `core/java_template_generator.py` | Deterministic | Boilerplate generation |
| **CONVERSION** | Java Code Generator | `core/java_code_generator.py` | Hybrid | LLM + Template generation |
| **CONVERSION** | Code Generator Service | `modules/generation/services/code_generator_service.py` | Service | Code gen coordination |
| **CONVERSION** | Validation Service | `modules/generation/services/validation_service.py` | Core | Structural validation |
| **CONVERSION** | Type Consistency Engine | `core/automatic_type_consistency_engine.py` | Core | Gate C type fixing |
| **CONVERSION** | Post-Compilation Healing | `core/post_compilation_healing_module.py` | Core | Gate D error healing |
| **CONVERSION** | Review Service | `modules/generation/services/review_service.py` | LLM | Code review & patching |
| **CONVERSION** | Math Validation Service | `modules/generation/services/math_validation_service.py` | Core | Math operation validation |
| **CONVERSION** | Static Data Service | `modules/generation/services/static_data_service.py` | Core | Constants lifting |
| **CONVERSION** | Data Serialization Service | `modules/generation/services/data_serialization_service.py` | Core | EBCDIC serialization |
| **CONVERSION** | Generation Orchestrator | `modules/generation/services/generation_orchestrator.py` | Orchestrator | Full generation pipeline |

### 3.2 Visual Classification

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           COMPONENT CLASSIFICATION                              │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  ╔═══════════════════════════════════════════════════════════════════════════╗ │
│  ║                        ANALYSIS PHASE                                     ║ │
│  ║                                                                           ║ │
│  ║   Purpose: Understand and represent COBOL source code                     ║ │
│  ║                                                                           ║ │
│  ║   ┌─────────────────────────────────────────────────────────────────────┐ ║ │
│  ║   │ PARSING LAYER                                                       │ ║ │
│  ║   │  • CobolParserService (Tree-sitter via Docker)                      │ ║ │
│  ║   │  • CobolPreprocessor (Code normalization)                           │ ║ │
│  ║   │  • Prolog DCG Parser (Fallback for DATA DIVISION)                   │ ║ │
│  ║   │  • AST Transformers (IF nesting, Data Division hierarchization)     │ ║ │
│  ║   └─────────────────────────────────────────────────────────────────────┘ ║ │
│  ║                                                                           ║ │
│  ║   ┌─────────────────────────────────────────────────────────────────────┐ ║ │
│  ║   │ SEMANTIC ANALYSIS LAYER                                             │ ║ │
│  ║   │  • IR Conversion (Data structures, Control flow, File operations)   │ ║ │
│  ║   │  • Dependency Graph Builder (PERFORM/CALL graph)                    │ ║ │
│  ║   │  • Enhanced Variable Registry (Type consistency source of truth)    │ ║ │
│  ║   │  • Program Summarizer (LLM-based business logic understanding)      │ ║ │
│  ║   └─────────────────────────────────────────────────────────────────────┘ ║ │
│  ║                                                                           ║ │
│  ║   Outputs: AST.json, IR.json, dependency_graph.json, program_summary.json ║ │
│  ║                                                                           ║ │
│  ╚═══════════════════════════════════════════════════════════════════════════╝ │
│                                                                                 │
│  ╔═══════════════════════════════════════════════════════════════════════════╗ │
│  ║                       CONVERSION PHASE                                    ║ │
│  ║                                                                           ║ │
│  ║   Purpose: Transform IR into production-ready Spring Boot Java code      ║ │
│  ║                                                                           ║ │
│  ║   ┌─────────────────────────────────────────────────────────────────────┐ ║ │
│  ║   │ DESIGN LAYER                                                        │ ║ │
│  ║   │  • Blueprint Service (Architecture decisions)                       │ ║ │
│  ║   │  • Java Design Agent (LLM-based artifact_type selection)            │ ║ │
│  ║   │  • DAO Detection (File operation → Repository mapping)              │ ║ │
│  ║   └─────────────────────────────────────────────────────────────────────┘ ║ │
│  ║                                                                           ║ │
│  ║   ┌─────────────────────────────────────────────────────────────────────┐ ║ │
│  ║   │ CODE GENERATION LAYER                                               │ ║ │
│  ║   │  • Java Template Generator (Deterministic boilerplate)              │ ║ │
│  ║   │  • Java Code Generator (LLM-assisted method bodies)                 │ ║ │
│  ║   │  • Spring Batch Generator (Batch job components)                    │ ║ │
│  ║   │  • Data Serialization Generator (EBCDIC conversion)                 │ ║ │
│  ║   │  • Static Data Lifter (Constants and configuration)                 │ ║ │
│  ║   └─────────────────────────────────────────────────────────────────────┘ ║ │
│  ║                                                                           ║ │
│  ║   ┌─────────────────────────────────────────────────────────────────────┐ ║ │
│  ║   │ VALIDATION & HEALING LAYER                                          │ ║ │
│  ║   │  • Gate A: Pre-LLM Validation (Framework & Boilerplate)             │ ║ │
│  ║   │  • Gate B: Post-LLM Validation (Syntax & Naming)                    │ ║ │
│  ║   │  • Gate B.2: Reviewer Agent (Senior Architect persona)              │ ║ │
│  ║   │  • Gate C: Type Consistency Engine (BigDecimal/String fixes)        │ ║ │
│  ║   │  • Gate D: Post-Compilation Healing (Error-to-Action mapping)       │ ║ │
│  ║   │  • IR Comparison Validation (COBOL IR ↔ Java IR)                    │ ║ │
│  ║   │  • Math Validation Service (Arithmetic correctness tests)           │ ║ │
│  ║   └─────────────────────────────────────────────────────────────────────┘ ║ │
│  ║                                                                           ║ │
│  ║   Outputs: blueprint.json, Spring Boot Maven Project (compilable)        ║ │
│  ║                                                                           ║ │
│  ╚═══════════════════════════════════════════════════════════════════════════╝ │
│                                                                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 4. ANALYSIS Phase - Detailed Design

### 4.1 COBOL Parsing Subsystem

#### 4.1.1 Overview

The parsing subsystem converts COBOL source code into an Abstract Syntax Tree (AST). It employs a hybrid approach with Tree-sitter as the primary parser and Prolog DCG as a fallback for DATA DIVISION extraction.

#### 4.1.2 Component: CobolParserService

**Location**: `services/cobol_parser_service.py`

**Responsibilities**:
- Invoke Tree-sitter COBOL parser via Docker
- Preprocess COBOL code for different source formats (FIXED, VARIABLE, TANDEM)
- Apply AST transformations (IF block nesting, Data Division hierarchization)
- Detect DATA DIVISION parsing failures and invoke Prolog fallback
- Merge Prolog results into Tree-sitter AST

**Key Methods**:

```python
class CobolParserService:
    def __init__(self, docker_image: str = "tree-sitter-cobol-parser"):
        """Initialize with Docker image for Tree-sitter parser"""
        
    def parse_cobol_file(
        self,
        cobol_file_path: str,
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """Parse COBOL file and return AST with metadata"""
        
    def parse_cobol_code(
        self,
        cobol_code: str,
        file_name: str = "temp.cob",
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """Parse COBOL code string and return AST with metadata"""
```

**Processing Flow**:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                        COBOL PARSING FLOW                                    │
└──────────────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  STEP 1: PREPROCESSING                                                       │
│  ════════════════════                                                         │
│                                                                              │
│  ┌─────────────────┐    ┌────────────────────────────────────────────────┐  │
│  │ COBOL Source    │───▶│ CobolPreprocessor                              │  │
│  │ (.cbl/.CBL)     │    │                                                │  │
│  └─────────────────┘    │  • Strip sequence columns (cols 1-6)           │  │
│                         │  • Normalize tabs to spaces                    │  │
│                         │  • Handle comment lines (* in col 7)           │  │
│                         │  • Normalize comparison operators              │  │
│                         │  • Handle FIXED vs VARIABLE format             │  │
│                         └────────────────────────────────────────────────┘  │
│                                            │                                 │
│                                            ▼                                 │
│                               ┌────────────────────────┐                    │
│                               │ Normalized COBOL Code  │                    │
│                               └────────────────────────┘                    │
└──────────────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  STEP 2: TREE-SITTER PARSING (Docker)                                        │
│  ═══════════════════════════════════                                         │
│                                                                              │
│  ┌────────────────────────────────────────────────────────────────────────┐ │
│  │ Docker Container: tree-sitter-cobol-parser                             │ │
│  │                                                                        │ │
│  │  ┌────────────────┐                     ┌─────────────────────────┐   │ │
│  │  │ Normalized     │────────────────────▶│ Tree-sitter Grammar     │   │ │
│  │  │ COBOL Code     │                     │ (COBOL-specific rules)  │   │ │
│  │  └────────────────┘                     └─────────────────────────┘   │ │
│  │                                                     │                  │ │
│  │                                                     ▼                  │ │
│  │                                         ┌─────────────────────────┐   │ │
│  │                                         │ Raw AST JSON            │   │ │
│  │                                         │ (Flat structure)        │   │ │
│  │                                         └─────────────────────────┘   │ │
│  └────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  STEP 3: AST TRANSFORMATIONS                                                 │
│  ═══════════════════════════                                                 │
│                                                                              │
│  ┌────────────────────────────────────────────────────────────────────────┐ │
│  │ Transform 1: IF Block Nesting                                          │ │
│  │ ─────────────────────────────                                          │ │
│  │  Converts flat IF/ELSE/END-IF sequences into nested hierarchies        │ │
│  │                                                                        │ │
│  │  Before: [IF, statement, statement, ELSE, statement, END-IF]           │ │
│  │  After:  {IF: {then: [stmt, stmt], else: [stmt]}}                      │ │
│  └────────────────────────────────────────────────────────────────────────┘ │
│                                            │                                 │
│                                            ▼                                 │
│  ┌────────────────────────────────────────────────────────────────────────┐ │
│  │ Transform 2: Data Division Hierarchization                             │ │
│  │ ──────────────────────────────────────────                             │ │
│  │  Converts flat level-number entries into parent-child hierarchy        │ │
│  │                                                                        │ │
│  │  Before: [01 REC, 05 FIELD-A, 05 FIELD-B, 10 SUB-FIELD]               │ │
│  │  After:  {01 REC: {children: [05 FIELD-A, {05 FIELD-B: [10 SUB]}]}}   │ │
│  └────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  STEP 4: DATA DIVISION FALLBACK (If Needed)                                  │
│  ═════════════════════════════════════════                                   │
│                                                                              │
│  ┌────────────────────────────────────────────────────────────────────────┐ │
│  │ Check: Is DATA DIVISION empty in Tree-sitter AST?                      │ │
│  │                                                                        │ │
│  │  If YES:                                                               │ │
│  │  ┌──────────────────────────────────────────────────────────────────┐ │ │
│  │  │ Prolog DCG Parser (parsers/prolog_cobol_parser.py)               │ │ │
│  │  │                                                                  │ │ │
│  │  │  • Uses Definite Clause Grammar for COBOL DATA DIVISION          │ │ │
│  │  │  • Extracts field definitions with PIC clauses                   │ │ │
│  │  │  • Handles OCCURS, REDEFINES, VALUE clauses                      │ │ │
│  │  │  • Returns list of IRField objects                               │ │ │
│  │  └──────────────────────────────────────────────────────────────────┘ │ │
│  │                               │                                        │ │
│  │                               ▼                                        │ │
│  │  ┌──────────────────────────────────────────────────────────────────┐ │ │
│  │  │ Merge: Insert Prolog DATA DIVISION into Tree-sitter AST         │ │ │
│  │  │        Create synthetic workingStorageSection node               │ │ │
│  │  │        Mark with metadata.source = "prolog_dcg_fallback"         │ │ │
│  │  └──────────────────────────────────────────────────────────────────┘ │ │
│  └────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
                        ┌─────────────────────┐
                        │ Final AST.json      │
                        │ (Transformed +      │
                        │  Potentially Merged)│
                        └─────────────────────┘
```

#### 4.1.3 Component: CobolPreprocessor

**Location**: `cobol_preprocessor.py`

**Responsibilities**:
- Normalize COBOL source code for consistent parsing
- Handle FIXED format (columns 1-6 sequence, column 7 indicator)
- Handle VARIABLE format (free-form)
- Remove/preserve comment lines based on configuration
- Normalize tabs and whitespace

**Configuration Options**:

```python
class CobolPreprocessor:
    def __init__(
        self,
        strip_sequence_columns: bool = True,   # Remove cols 1-6
        tab_width: int = 4,                     # Tab expansion
        comment_mode: str = "remove"            # "remove" | "preserve"
    )
```

#### 4.1.4 AST Output Format

```json
{
  "type": "compilationUnit",
  "children": [
    {
      "type": "identificationDivision",
      "children": [
        {"type": "programId", "value": "CUSTMAINT"}
      ]
    },
    {
      "type": "dataDivision",
      "children": [
        {
          "type": "workingStorageSection",
          "children": [
            {
              "type": "dataDescriptionEntry",
              "level": 1,
              "name": "WS-CUSTOMER-RECORD",
              "children": [
                {
                  "type": "dataDescriptionEntry",
                  "level": 5,
                  "name": "WS-CUSTOMER-ID",
                  "pic": "9(10)"
                }
              ]
            }
          ]
        }
      ]
    },
    {
      "type": "procedureDivision",
      "children": [...]
    }
  ],
  "metadata": {
    "parser": "tree-sitter-cobol",
    "source_format": "VARIABLE",
    "if_blocks_transformed": 15,
    "data_entries_nested": 45,
    "prolog_fallback_used": false
  }
}
```

---

### 4.2 Intermediate Representation (IR) Builder

#### 4.2.1 Overview

The IR Builder transforms the AST into a structured Intermediate Representation that captures the semantic meaning of the COBOL program, including data structures, control flow, and file operations.

#### 4.2.2 Component: IR Conversion

**Location**: `core/ir_conversion.py`

**Responsibilities**:
- Extract DATA DIVISION structures (records, fields, conditions)
- Extract PROCEDURE DIVISION logic (paragraphs, statements)
- Extract FILE SECTION definitions (FD entries, file operations)
- Build Enhanced Variable Registry for type consistency
- Generate dependency graph edges for PERFORM/CALL statements

**Key Functions**:

```python
def build_ir_from_ast(
    ast_file_path: Path,
    project_name: str,
    output_dir: Path,
    conversion_id: str
) -> Dict[str, Any]:
    """
    Build IR from AST file.
    
    Returns:
        {
            'success': bool,
            'ir_path': str,
            'dependency_graph_path': str,
            'error': Optional[str]
        }
    """
```

#### 4.2.3 IR Data Model

```python
# Field Type Classification
class IRFieldType(str, Enum):
    STRING = "STRING"       # PIC X, PIC A
    DECIMAL = "DECIMAL"     # PIC 9 with V or S9V9
    INTEGER = "INTEGER"     # PIC 9 without decimal
    BOOLEAN = "BOOLEAN"     # Level-88 condition
    GROUP = "GROUP"         # Level 01-49 without PIC (container)
    CONDITION = "CONDITION" # Level-88 condition names
    RENAME = "RENAME"       # Level-66 RENAMES clause
    UNKNOWN = "UNKNOWN"

# Field Definition
@dataclass
class IRField:
    name: str                           # COBOL field name
    type: IRFieldType                   # Inferred type
    level: int                          # COBOL level number (01-88)
    pic: Optional[str]                  # PIC clause (e.g., "9(5)V99")
    usage: Optional[str]                # USAGE clause (COMP, COMP-3, etc.)
    initial_value: Optional[str]        # VALUE clause
    parent_field: Optional[str]         # Parent field name for hierarchy
    precision: Optional[int]            # Total digits for numeric
    scale: Optional[int]                # Decimal places
    occurs_min: Optional[int]           # OCCURS minimum
    occurs_max: Optional[int]           # OCCURS maximum
    occurs_depending_on: Optional[str]  # OCCURS DEPENDING ON field
    condition_values: Optional[List[str]]  # Level-88 values
    metadata: Dict[str, Any]            # Additional metadata

# Record (01-level structure)
@dataclass
class IRRecord:
    name: str
    fields: List[IRField]
    conditions: List[IRCondition]  # Associated Level-88s
    renames: List[IRRename]        # Associated Level-66s
    level: int
    metadata: Dict[str, Any]

# File Definition
@dataclass
class IRFile:
    name: str                      # FD name
    filename: Optional[str]        # External filename
    organization: Optional[str]    # SEQUENTIAL, INDEXED, RELATIVE
    access_mode: Optional[str]     # SEQUENTIAL, RANDOM, DYNAMIC
    record_key: Optional[str]      # Primary key for indexed files
    alternate_keys: List[str]      # Secondary indexes
    file_status_var: Optional[str] # File status variable

# Statement (PROCEDURE DIVISION instruction)
@dataclass
class IRStatement:
    stype: str                     # Statement type (MOVE, COMPUTE, IF, etc.)
    data: Dict[str, Any]           # Statement-specific data

# Paragraph
@dataclass
class IRParagraph:
    name: str
    statements: List[IRStatement]

# Complete Program IR
@dataclass
class IRProgram:
    name: str
    records: List[IRRecord]
    paragraphs: List[IRParagraph]
    files: List[IRFile]
    metadata: Dict[str, Any]       # Includes Enhanced Variable Registry
```

#### 4.2.4 Statement Type Mapping

| COBOL Statement | stype | Key Data Fields |
|-----------------|-------|-----------------|
| MOVE | `MOVE` | `source`, `target` |
| COMPUTE | `COMPUTE` | `target`, `expression` |
| ADD | `ADD` | `operands`, `to_field`, `giving` |
| SUBTRACT | `SUBTRACT` | `operands`, `from_field`, `giving` |
| MULTIPLY | `MULTIPLY` | `operands`, `by_field`, `giving` |
| DIVIDE | `DIVIDE` | `dividend`, `divisor`, `giving`, `remainder` |
| IF | `IF` | `condition`, `then_statements`, `else_statements` |
| EVALUATE | `EVALUATE` | `subject`, `when_clauses` |
| PERFORM | `PERFORM` | `paragraph`, `times`, `until`, `varying` |
| CALL | `CALL` | `program`, `using`, `returning` |
| READ | `READ` | `file`, `into`, `at_end`, `not_at_end` |
| WRITE | `WRITE` | `record`, `from`, `after`, `before` |
| OPEN | `OPEN` | `files`, `mode` |
| CLOSE | `CLOSE` | `files` |
| DISPLAY | `DISPLAY` | `items` |
| ACCEPT | `ACCEPT` | `item`, `from` |
| STRING | `STRING` | `sources`, `delimited_by`, `into`, `pointer` |
| UNSTRING | `UNSTRING` | `source`, `delimited_by`, `into_fields` |
| INSPECT | `INSPECT` | `item`, `tallying`, `replacing` |
| INITIALIZE | `INITIALIZE` | `items`, `replacing` |
| SET | `SET` | `targets`, `to_value` |
| GO TO | `GOTO` | `paragraph`, `depending_on` |
| STOP RUN | `STOP_RUN` | - |

#### 4.2.5 IR Output Format

```json
{
  "name": "CUSTMAINT",
  "records": [
    {
      "name": "WS-CUSTOMER-RECORD",
      "level": 1,
      "fields": [
        {
          "name": "WS-CUSTOMER-ID",
          "type": "INTEGER",
          "level": 5,
          "pic": "9(10)",
          "precision": 10,
          "scale": 0,
          "parent_field": "WS-CUSTOMER-RECORD"
        },
        {
          "name": "WS-CUSTOMER-NAME",
          "type": "STRING",
          "level": 5,
          "pic": "X(50)",
          "parent_field": "WS-CUSTOMER-RECORD"
        },
        {
          "name": "WS-CUSTOMER-BALANCE",
          "type": "DECIMAL",
          "level": 5,
          "pic": "S9(7)V99",
          "precision": 9,
          "scale": 2,
          "parent_field": "WS-CUSTOMER-RECORD"
        }
      ],
      "conditions": [],
      "renames": []
    }
  ],
  "paragraphs": [
    {
      "name": "MAIN-LOGIC",
      "statements": [
        {
          "stype": "PERFORM",
          "data": {"paragraph": "INITIALIZE-FIELDS"}
        },
        {
          "stype": "PERFORM",
          "data": {
            "paragraph": "PROCESS-CUSTOMER",
            "until": {"condition": "END-OF-FILE = 'Y'"}
          }
        }
      ]
    }
  ],
  "files": [
    {
      "name": "CUSTOMER-FILE",
      "filename": "CUSTMAST.DAT",
      "organization": "INDEXED",
      "access_mode": "DYNAMIC",
      "record_key": "CUST-KEY"
    }
  ],
  "metadata": {
    "conversion_id": "conv_12345",
    "project_name": "CUSTMAINT",
    "enhanced_variable_registry": {...}
  }
}
```

---

### 4.3 Dependency Graph Construction

#### 4.3.1 Overview

The Dependency Graph captures call relationships between paragraphs (PERFORM) and programs (CALL), enabling proper sequencing and cross-program analysis.

#### 4.3.2 Component: Dependency Graph Utils

**Location**: `core/dependency_graph_utils.py`

**Responsibilities**:
- Build call graph from PERFORM and CALL statements
- Identify entry points and terminal paragraphs
- Prune graph for focused analysis (configurable hops)
- Support cross-program dependency tracking

**Key Functions**:

```python
def load_dependency_graph(path: Path) -> Optional[Dict[str, Any]]:
    """Load dependency graph from JSON file"""

def prune_dependency_graph(
    graph: Dict[str, Any],
    root_program: str,
    max_hops: int = 1,
    max_programs: Optional[int] = None
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Prune graph to limit scope.
    
    Returns:
        (pruned_graph, summary)
    """

def save_dependency_graph(graph: Dict[str, Any], path: Path) -> None:
    """Save dependency graph to JSON file"""
```

#### 4.3.3 Graph Structure

```json
{
  "programs": ["CUSTMAINT"],
  "nodes": {
    "MAIN-LOGIC": {
      "type": "paragraph",
      "program": "CUSTMAINT"
    },
    "INITIALIZE-FIELDS": {
      "type": "paragraph",
      "program": "CUSTMAINT"
    },
    "PROCESS-CUSTOMER": {
      "type": "paragraph",
      "program": "CUSTMAINT"
    }
  },
  "edges": [
    {
      "from": "MAIN-LOGIC",
      "to": "INITIALIZE-FIELDS",
      "type": "PERFORM"
    },
    {
      "from": "MAIN-LOGIC",
      "to": "PROCESS-CUSTOMER",
      "type": "PERFORM"
    },
    {
      "from": "PROCESS-CUSTOMER",
      "to": "SUBPROG1",
      "type": "CALL"
    }
  ],
  "entry_points": ["MAIN-LOGIC"],
  "external_calls": ["SUBPROG1"]
}
```

---

### 4.4 Program Summarization

#### 4.4.1 Overview

The Program Summarizer uses LLM to generate human-readable summaries of COBOL program business logic, aiding in blueprint design and code generation.

#### 4.4.2 Component: Program Summarizer

**Location**: `modules/analysis/core/summarizer.py`

**Responsibilities**:
- Generate business logic summary from IR
- Identify key algorithms and data flows
- Extract cross-program dependencies
- Support blueprint design with contextual information

**Key Methods**:

```python
class ProgramSummarizer:
    def summarize(
        self,
        ir_path: Path,
        dependency_graph_path: Path,
        cobol_code: str,
        conversion_id: str,
        output_dir: Path,
        project_name: str,
        generate_code: bool = False
    ) -> Dict[str, Any]:
        """
        Generate program summary.
        
        Returns:
            {
                'success': bool,
                'output_files': {'program_summary_path': str},
                'error': Optional[str]
            }
        """
```

#### 4.4.3 Summary Output Format

```json
{
  "program_name": "CUSTMAINT",
  "business_purpose": "Customer maintenance program for updating customer records in the master file",
  "key_functions": [
    "Read customer records from indexed file",
    "Validate customer data against business rules",
    "Update customer balance with transaction amounts",
    "Generate audit trail for changes"
  ],
  "data_structures": {
    "main_records": ["WS-CUSTOMER-RECORD", "WS-TRANSACTION-RECORD"],
    "work_areas": ["WS-WORK-FIELDS", "WS-ERROR-HANDLING"]
  },
  "algorithms": [
    {
      "name": "Balance Calculation",
      "description": "Applies transaction amount to customer balance with rounding",
      "complexity": "medium"
    }
  ],
  "file_operations": [
    {
      "file": "CUSTOMER-FILE",
      "operations": ["READ", "REWRITE"],
      "access_pattern": "DYNAMIC"
    }
  ],
  "external_dependencies": ["DATEUTIL", "AUDITLOG"]
}
```

---

### 4.5 Enhanced Variable Registry

#### 4.5.1 Overview

The Enhanced Variable Registry is a critical component that maintains type consistency information across the entire conversion pipeline. It serves as the "source of truth" for COBOL field types and their Java mappings.

#### 4.5.2 Component: Enhanced Variable Registry

**Location**: `core/enhanced_variable_registry.py`

**Responsibilities**:
- Track all COBOL fields and their inferred Java types
- Maintain immutability after IR construction
- Provide type lookup for code generation
- Enable Gate C type consistency validation

**Key Classes**:

```python
@dataclass
class FieldTypeMapping:
    cobol_name: str
    cobol_pic: Optional[str]
    java_type: str           # "String", "BigDecimal", "int", "boolean"
    is_numeric: bool
    precision: Optional[int]
    scale: Optional[int]
    validation_errors: List[str]

class EnhancedVariableRegistry:
    def __init__(self):
        self.field_type_mappings: Dict[str, FieldTypeMapping] = {}
        self._frozen: bool = False
    
    def register_field(self, field: IRField) -> None:
        """Register a field's type mapping"""
    
    def get_java_type(self, cobol_name: str) -> Optional[str]:
        """Get Java type for a COBOL field"""
    
    def freeze(self) -> None:
        """Freeze registry to prevent further modifications"""
    
    def validate_immutability(self) -> None:
        """Verify registry hasn't been modified after freeze"""
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize for storage in IR metadata"""
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'EnhancedVariableRegistry':
        """Deserialize from IR metadata"""
```

#### 4.5.3 Type Mapping Rules

| COBOL PIC | Java Type | Notes |
|-----------|-----------|-------|
| `X(n)` | `String` | Alphanumeric |
| `A(n)` | `String` | Alphabetic |
| `9(n)` | `int` or `long` | Integer (based on size) |
| `9(n)V9(m)` | `BigDecimal` | Decimal with scale |
| `S9(n)V9(m)` | `BigDecimal` | Signed decimal |
| `S9(n)` | `int` or `long` | Signed integer |
| `9(n) COMP` | `int` or `long` | Binary integer |
| `9(n) COMP-3` | `BigDecimal` | Packed decimal |
| Level 88 | `boolean` | Condition name |
| Group item | Custom class | Nested structure |

---

### 4.6 Analysis Orchestrator

#### 4.6.1 Overview

The Analysis Orchestrator coordinates the complete analysis pipeline, managing the flow from COBOL source to IR and summary.

#### 4.6.2 Component: Analysis Orchestrator

**Location**: `modules/analysis/services/analysis_orchestrator.py`

**Responsibilities**:
- Coordinate parsing, IR building, and summarization
- Manage output file organization
- Handle errors and partial failures gracefully
- Provide unified analysis result

**Key Methods**:

```python
class AnalysisOrchestrator:
    def __init__(self, output_base_dir: Optional[Path] = None):
        self.parser_service = ParserService()
        self.ir_builder = IRBuilder()
        self.summarizer = ProgramSummarizer()
    
    def analyze_cobol(
        self,
        cobol_code: str,
        file_name: str,
        conversion_id: str,
        output_dir: Path,
        project_name: str
    ) -> Dict[str, Any]:
        """
        Complete analysis pipeline: Parse → IR → Summary
        
        Returns:
            {
                'success': bool,
                'conversion_id': str,
                'output_files': {
                    'ast_path': str,
                    'ir_path': str,
                    'dependency_graph_path': str,
                    'program_summary_path': str
                },
                'errors': List[str],
                'warnings': List[str]
            }
        """
```

#### 4.6.3 Analysis Pipeline Stages

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                      ANALYSIS ORCHESTRATOR PIPELINE                          │
└──────────────────────────────────────────────────────────────────────────────┘

  Stage 1: PARSING
  ────────────────
  Input:  COBOL source code, file_name, source_format
  Output: AST.json
  
  ┌─────────────────┐     ┌───────────────────────────────────────────────────┐
  │ ParserService   │────▶│ Output: analysis/{conversion_id}/ast/{name}_ast.json
  └─────────────────┘     └───────────────────────────────────────────────────┘
           │
           ▼
  Stage 2: IR BUILDING
  ────────────────────
  Input:  AST.json, project_name
  Output: IR.json, dependency_graph.json
  
  ┌─────────────────┐     ┌───────────────────────────────────────────────────┐
  │ IRBuilder       │────▶│ Output: analysis/{conversion_id}/ir/IR.json       │
  └─────────────────┘     │         analysis/{conversion_id}/ir/dep_graph.json│
           │              └───────────────────────────────────────────────────┘
           ▼
  Stage 3: SUMMARIZATION
  ──────────────────────
  Input:  IR.json, dependency_graph.json, COBOL code
  Output: program_summary.json
  
  ┌─────────────────┐     ┌───────────────────────────────────────────────────┐
  │ Summarizer      │────▶│ Output: analysis/{conversion_id}/summary/         │
  │ (LLM)           │     │         {name}_program_summary.json               │
  └─────────────────┘     └───────────────────────────────────────────────────┘
```

---

## 5. CONVERSION Phase - Detailed Design

### 5.1 Blueprint Design Service

#### 5.1.1 Overview

The Blueprint Service uses LLM to design the Java application architecture, determining class structure, package organization, and component types.

#### 5.1.2 Component: Blueprint Service

**Location**: `modules/generation/services/blueprint_service.py`

**Responsibilities**:
- Design Java application architecture from IR
- Determine artifact type (Spring Boot Service, Batch Job, etc.)
- Define entities, services, DAOs, and configuration classes
- Detect file operations and map to Spring Data repositories

**Key Methods**:

```python
class BlueprintService:
    def design_blueprint(
        self,
        ir_path: Path,
        program_summary_path: Optional[Path],
        dependency_graph_path: Path,
        conversion_id: str,
        output_dir: Path,
        project_name: str
    ) -> Dict[str, Any]:
        """
        Design Java blueprint with DAO detection.
        
        Returns:
            {
                'success': bool,
                'blueprint_path': str,
                'error': Optional[str]
            }
        """
    
    def _detect_required_daos(
        self,
        ir_data: Dict[str, Any],
        blueprint: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Detect DAOs needed for file operations"""
```

#### 5.1.3 Component: Java Design Agent

**Location**: `core/java_design_agent.py`

**Responsibilities**:
- LLM-based architecture decision making
- Artifact type selection based on program characteristics
- Package structure design
- Spring component mapping

#### 5.1.4 Blueprint Output Format

```json
{
  "project_name": "custmaint",
  "base_package": "com.company.custmaint",
  "artifact_type": "SPRING_BOOT_SERVICE",
  
  "entities": [
    {
      "name": "CustomerRecord",
      "package": "com.company.custmaint.domain",
      "source_record": "WS-CUSTOMER-RECORD",
      "fields": [
        {
          "name": "customerId",
          "type": "Long",
          "source_field": "WS-CUSTOMER-ID",
          "annotations": ["@Id", "@GeneratedValue"]
        },
        {
          "name": "customerName",
          "type": "String",
          "source_field": "WS-CUSTOMER-NAME",
          "annotations": ["@Column(length = 50)"]
        },
        {
          "name": "customerBalance",
          "type": "BigDecimal",
          "source_field": "WS-CUSTOMER-BALANCE",
          "annotations": ["@Column(precision = 9, scale = 2)"]
        }
      ]
    }
  ],
  
  "services": [
    {
      "name": "CustmaintService",
      "package": "com.company.custmaint.service",
      "source_paragraphs": ["MAIN-LOGIC", "PROCESS-CUSTOMER"],
      "methods": [
        {
          "name": "processCustomer",
          "source_paragraph": "PROCESS-CUSTOMER",
          "return_type": "void",
          "parameters": []
        }
      ]
    }
  ],
  
  "daos": [
    {
      "name": "CustomerDao",
      "package": "com.company.custmaint.dao",
      "entity": "CustomerRecord",
      "file_name": "CUSTOMER-FILE",
      "operations": ["findById", "save", "findAll"]
    }
  ],
  
  "config_classes": [
    {
      "name": "CustmaintConfig",
      "package": "com.company.custmaint.config",
      "constants": ["MAX_RETRY_COUNT", "DEFAULT_BALANCE"]
    }
  ],
  
  "utilities": [
    {
      "name": "CobolMath",
      "package": "com.company.custmaint.utils",
      "purpose": "COBOL-compatible arithmetic operations"
    }
  ]
}
```

#### 5.1.5 Artifact Types

| Artifact Type | Description | Components Generated |
|---------------|-------------|---------------------|
| `SPRING_BOOT_SERVICE` | Standard REST service | Controller, Service, Repository |
| `SPRING_BATCH_JOB` | Batch processing job | Job, Step, ItemProcessor, ItemWriter |
| `SPRING_BOOT_CLI` | Command-line application | CommandLineRunner, Service |
| `LIBRARY` | Reusable library | Service classes only |

---

### 5.2 Tiered Code Generation

#### 5.2.1 Overview

Code generation follows a tiered approach to ensure proper dependency ordering:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                        TIERED CODE GENERATION                                │
└──────────────────────────────────────────────────────────────────────────────┘

  ╔════════════════════════════════════════════════════════════════════════════╗
  ║  TIER 1: FOUNDATION                                                        ║
  ║  ══════════════════                                                        ║
  ║                                                                            ║
  ║  Components:                                                               ║
  ║  • Domain Classes (@Entity) - JPA entities with annotations                ║
  ║  • CobolMath.java - BigDecimal arithmetic utilities                        ║
  ║  • pom.xml - Maven project configuration with dependencies                 ║
  ║  • Application.java - Spring Boot main class                               ║
  ║                                                                            ║
  ║  Validation: STOP-SHIP if domain classes missing                           ║
  ║                                                                            ║
  ╚════════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
  ╔════════════════════════════════════════════════════════════════════════════╗
  ║  TIER 2: DATA LAYER                                                        ║
  ║  ═════════════════                                                         ║
  ║                                                                            ║
  ║  Components:                                                               ║
  ║  • DAO Classes (@Repository) - Spring Data JPA interfaces                  ║
  ║  • Serialization Classes - EBCDIC ↔ Java conversion                        ║
  ║  • Static Data Lifters - Constants and configuration classes               ║
  ║                                                                            ║
  ║  Validation: STOP-SHIP if DAO directory missing (when DAOs expected)       ║
  ║                                                                            ║
  ╚════════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
  ╔════════════════════════════════════════════════════════════════════════════╗
  ║  TIER 3: LOGIC LAYER                                                       ║
  ║  ═══════════════════                                                       ║
  ║                                                                            ║
  ║  Components:                                                               ║
  ║  • Service Classes (@Service) - Translated business logic                  ║
  ║  • Spring Boot Configuration (application.properties)                      ║
  ║  • Spring Batch Components (if SPRING_BATCH_JOB artifact)                  ║
  ║                                                                            ║
  ║  Validation: Reviewer Agent (Gate B.2) validates patterns                  ║
  ║                                                                            ║
  ╚════════════════════════════════════════════════════════════════════════════╝
```

#### 5.2.2 Component: Java Template Generator

**Location**: `core/java_template_generator.py`

**Responsibilities**:
- Generate deterministic boilerplate code
- Create class skeletons with proper annotations
- Generate imports and package declarations
- Create pom.xml with correct dependencies

**Generated Files**:

| Tier | File | Generator Method |
|------|------|------------------|
| 1 | `domain/{Entity}.java` | `generate_entity_class()` |
| 1 | `utils/CobolMath.java` | `generate_cobol_math()` |
| 1 | `pom.xml` | `generate_pom_xml()` |
| 1 | `Application.java` | `generate_application_class()` |
| 2 | `dao/{Entity}Dao.java` | `generate_dao_interface()` |
| 2 | `serialization/{Entity}Serializer.java` | `generate_serializer()` |
| 3 | `service/{Service}.java` | `generate_service_class()` |
| 3 | `resources/application.properties` | `generate_app_properties()` |

#### 5.2.3 Component: Java Code Generator

**Location**: `core/java_code_generator.py`

**Responsibilities**:
- Generate method bodies using LLM
- Apply deterministic templates for structure
- Validate syntax after generation
- Apply parent field validation for group items

**Key Methods**:

```python
class JavaCodeGenerator:
    def __init__(self, llm: BaseChatModel):
        self.llm = llm
    
    def generate(
        self,
        ir_program: Dict[str, Any],
        blueprint: Dict[str, Any],
        program_summary: Dict[str, Any],
        dependency_graph: Optional[Dict[str, Any]] = None,
        conversion_id: Optional[str] = None
    ) -> Dict[str, str]:
        """
        Generate Java source files.
        
        Returns:
            {
                "src/main/java/.../Service.java": "...code...",
                "src/main/java/.../Entity.java": "...code...",
                ...
            }
        """
```

#### 5.2.4 Hybrid Generation Strategy

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                      HYBRID GENERATION STRATEGY                              │
└──────────────────────────────────────────────────────────────────────────────┘

  ┌────────────────────────────────────────────────────────────────────────────┐
  │ DETERMINISTIC (Template Generator)                                         │
  │ ─────────────────────────────────                                          │
  │                                                                            │
  │ • Package declarations                                                     │
  │ • Import statements                                                        │
  │ • Class/interface declarations                                             │
  │ • Spring annotations (@Entity, @Service, @Repository)                      │
  │ • JPA annotations (@Id, @Column, @GeneratedValue)                          │
  │ • Field declarations with types                                            │
  │ • Getter/Setter methods                                                    │
  │ • Constructor signatures                                                   │
  │ • CobolMath utility class (entire file)                                    │
  │ • pom.xml (entire file)                                                    │
  │                                                                            │
  │ Characteristics: 100% reproducible, no LLM calls, fast execution           │
  └────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
  ┌────────────────────────────────────────────────────────────────────────────┐
  │ LLM-ASSISTED (Code Generator)                                              │
  │ ──────────────────────────────                                             │
  │                                                                            │
  │ • Method body implementation                                               │
  │ • Business logic translation                                               │
  │ • Complex control flow (nested IF, EVALUATE)                               │
  │ • String manipulation (STRING, UNSTRING, INSPECT)                          │
  │ • Arithmetic expressions (COMPUTE with complex formulas)                   │
  │ • Error handling logic                                                     │
  │ • File I/O operations mapping                                              │
  │                                                                            │
  │ Characteristics: Context-aware, handles edge cases, requires validation    │
  └────────────────────────────────────────────────────────────────────────────┘
```

---

### 5.3 Gate System Architecture

#### 5.3.1 Overview

The gate system ensures code quality through progressive validation:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                           GATE SYSTEM ARCHITECTURE                           │
└──────────────────────────────────────────────────────────────────────────────┘

  ┌────────────────────────────────────────────────────────────────────────────┐
  │ GATE A: PRE-LLM VALIDATION                                                 │
  │ ═══════════════════════════                                                │
  │                                                                            │
  │ Position: Before LLM code generation                                       │
  │ Purpose:  Validate templates and boilerplate                               │
  │                                                                            │
  │ Checks:                                                                    │
  │ • Package structure is valid                                               │
  │ • Required annotations present                                             │
  │ • Import statements correct                                                │
  │ • Class naming conventions followed                                        │
  │ • Dependency injection setup correct                                       │
  │                                                                            │
  │ Action on Failure: Fix templates before proceeding                         │
  └────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
  ┌────────────────────────────────────────────────────────────────────────────┐
  │ GATE B: POST-LLM VALIDATION                                                │
  │ ════════════════════════════                                               │
  │                                                                            │
  │ Position: After LLM generates method bodies                                │
  │ Purpose:  Validate syntax and naming                                       │
  │                                                                            │
  │ Checks:                                                                    │
  │ • Java syntax is valid (using JavaParser)                                  │
  │ • Method names follow Java conventions                                     │
  │ • Variable naming is correct                                               │
  │ • No undefined symbols                                                     │
  │ • Parent field access is valid                                             │
  │                                                                            │
  │ Action on Failure: Log warnings, attempt auto-fix                          │
  └────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
  ┌────────────────────────────────────────────────────────────────────────────┐
  │ GATE B.2: REVIEWER AGENT                                                   │
  │ ═════════════════════════                                                  │
  │                                                                            │
  │ Position: After Gate B, before final code output                           │
  │ Purpose:  Architectural review by Senior Java Architect persona            │
  │                                                                            │
  │ Reviews:                                                                   │
  │ • Spring Boot best practices                                               │
  │ • Design pattern adherence                                                 │
  │ • Code quality and maintainability                                         │
  │ • Security considerations                                                  │
  │ • Performance implications                                                 │
  │                                                                            │
  │ Action on Failure: Multi-pass correction (up to 5 iterations)              │
  └────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
  ┌────────────────────────────────────────────────────────────────────────────┐
  │ GATE C: TYPE CONSISTENCY SWEEP                                             │
  │ ══════════════════════════════                                             │
  │                                                                            │
  │ Position: After all code generation, before compilation                    │
  │ Purpose:  Fix type mismatches using Enhanced Variable Registry             │
  │                                                                            │
  │ Strategy: Global sweep with registry as source of truth                    │
  │                                                                            │
  │ Fixes:                                                                     │
  │ • BigDecimal ↔ String mismatches                                           │
  │ • Missing .toString() calls                                                │
  │ • Incorrect constructor arguments                                          │
  │ • Type casting issues                                                      │
  │ • EBCDIC conversion method calls                                           │
  │                                                                            │
  │ Action: Iterative fixing until compilation succeeds                        │
  └────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
  ┌────────────────────────────────────────────────────────────────────────────┐
  │ GATE D: POST-COMPILATION HEALING                                           │
  │ ════════════════════════════════                                           │
  │                                                                            │
  │ Position: After compilation attempt                                        │
  │ Purpose:  Fix remaining compilation errors                                 │
  │                                                                            │
  │ Strategy: Error-to-action mapping with targeted fixes                      │
  │                                                                            │
  │ Error Types Handled:                                                       │
  │ • MISSING_PACKAGE - Create missing package directories                     │
  │ • MISSING_IMPORT - Add required import statements                          │
  │ • CANNOT_FIND_SYMBOL - Resolve symbol references                           │
  │ • INCOMPATIBLE_TYPES - Apply type conversions                              │
  │ • DUPLICATE_VARIABLE - Rename conflicting variables                        │
  │ • UNREACHABLE_STATEMENT - Remove or restructure code                       │
  │                                                                            │
  │ Action: Apply healing actions, re-attempt compilation                      │
  └────────────────────────────────────────────────────────────────────────────┘
```

#### 5.3.2 Component: Automatic Type Consistency Engine

**Location**: `core/automatic_type_consistency_engine.py`

**Responsibilities**:
- Parse Maven compilation errors
- Identify type mismatch patterns
- Apply targeted fixes based on Enhanced Variable Registry
- Iterate until compilation succeeds or max iterations reached

**Key Methods**:

```python
class AutomaticTypeConsistencyEngine:
    def ensure_compilation_success(
        self,
        java_project_path: Path,
        ir_path: Path,
        conversion_id: str,
        max_iterations: int = 10
    ) -> Dict[str, Any]:
        """
        Ensure Java project compiles successfully.
        
        Returns:
            {
                'success': bool,
                'iterations': int,
                'fixes_applied': List[Dict],
                'compilation_errors': List[str],
                'pic_x_fixes': int,
                'registry_fixes': int,
                'runtime_fixes': int,
                'ebcdic_fixes': int,
                'tostring_fixes': int,
                'structural_fixes': int,
                'type_consistency_fixes': int
            }
        """
```

#### 5.3.3 Component: Post-Compilation Healing Module

**Location**: `core/post_compilation_healing_module.py`

**Responsibilities**:
- Classify compilation errors by type
- Apply error-specific healing actions
- Integrate with Enhanced Variable Registry for context
- Track healing history for debugging

**Error Classification**:

```python
class ErrorType(Enum):
    # Variable/Method Issues
    DUPLICATE_VARIABLE = "duplicate_variable"
    CANNOT_FIND_SYMBOL_VARIABLE = "cannot_find_symbol_variable"
    CANNOT_FIND_SYMBOL_METHOD = "cannot_find_symbol_method"
    CANNOT_FIND_SYMBOL_CLASS = "cannot_find_symbol_class"
    
    # Type Issues
    INCOMPATIBLE_TYPES = "incompatible_types"
    METHOD_NOT_APPLICABLE = "method_not_applicable"
    CONSTRUCTOR_ERROR = "constructor_error"
    
    # Structural Issues
    MISSING_PACKAGE = "missing_package"
    MISSING_IMPORT = "missing_import"
    STRUCTURAL_ISSUE = "structural_issue"
    
    # Syntax/Logic
    UNREACHABLE_STATEMENT = "unreachable_statement"
    MISSING_RETURN_STATEMENT = "missing_return_statement"
    
    UNKNOWN = "unknown"
```

---

### 5.4 Validation Services

#### 5.4.1 Component: Validation Service

**Location**: `modules/generation/services/validation_service.py`

**Responsibilities**:
- Structural validation of generated Java code
- Java to IR parsing for comparison
- IR equivalence validation (COBOL IR vs Java IR)
- Math validation test generation
- Deterministic linting

**Key Methods**:

```python
class ValidationService:
    def validate_java_structure(
        self,
        java_code_dir: Path,
        blueprint_path: Optional[Path],
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """Validate Java code structure against blueprint"""
    
    def parse_java_to_ir(
        self,
        java_code_dir: Path,
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """Parse generated Java code to IR for comparison"""
    
    def compare_irs(
        self,
        cobol_ir_path: Path,
        java_ir_path: Path,
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """Compare COBOL IR with Java IR for semantic equivalence"""
    
    def generate_math_validation_tests(
        self,
        ir_path: Path,
        java_code_dir: Path
    ) -> Dict[str, Any]:
        """Generate JUnit tests for math operation validation"""
    
    def deterministic_validation_lint(
        self,
        java_code_dir: Path,
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """Apply deterministic linting rules"""
    
    def ensure_compilation_success(
        self,
        java_project_path: Path,
        ir_path: Path,
        conversion_id: str
    ) -> Dict[str, Any]:
        """Gate C: Ensure compilation via Type Consistency Engine"""
```

#### 5.4.2 IR Comparison Validation

**Location**: `core/ir_comparison_validation.py`

**Purpose**: Ensure semantic equivalence between source COBOL and generated Java.

**Comparison Aspects**:

| Aspect | COBOL IR | Java IR | Validation |
|--------|----------|---------|------------|
| Data Structures | IRRecord/IRField | Class/Field | Field count, types match |
| Control Flow | IRParagraph/IRStatement | Method/Statement | Logic flow preserved |
| Arithmetic | COMPUTE expressions | BigDecimal operations | Precision maintained |
| File Operations | IRFile with operations | Repository methods | CRUD operations mapped |
| Conditions | Level-88 conditions | Boolean methods | Condition logic correct |

---

### 5.5 Post-Compilation Healing

#### 5.5.1 Overview

Gate D is the final healing phase that resolves compilation errors through targeted fixes.

#### 5.5.2 Healing Action Types

```python
@dataclass
class HealingAction:
    action_type: str      # Type of action taken
    file_path: str        # File being modified
    line_number: int      # Line number of the fix
    description: str      # Human-readable description
    success: bool         # Whether the fix succeeded

@dataclass
class HealingResult:
    success: bool                    # Overall healing success
    message: str                     # Summary message
    healing_actions: List[HealingAction]  # All actions taken
```

#### 5.5.3 Healing Strategies

| Error Pattern | Healing Strategy |
|---------------|------------------|
| `package X does not exist` | Create missing package directory, add import |
| `cannot find symbol: class X` | Add import statement, check classpath |
| `incompatible types` | Apply type conversion (.toString(), new BigDecimal()) |
| `cannot find symbol: method X` | Check method signature, add missing method |
| `duplicate variable` | Rename variable with unique suffix |
| `unreachable statement` | Remove or restructure dead code |
| `missing return statement` | Add appropriate return statement |

---

### 5.6 Generation Orchestrator

#### 5.6.1 Overview

The Generation Orchestrator coordinates the complete conversion pipeline with tier verification and gate enforcement.

#### 5.6.2 Component: Generation Orchestrator

**Location**: `modules/generation/services/generation_orchestrator.py`

**Responsibilities**:
- Coordinate blueprint design, code generation, and validation
- Enforce tier-based generation order
- Execute gate system (A, B, B.2, C, D)
- Manage output file organization
- Provide unified generation result

**Key Methods**:

```python
class GenerationOrchestrator:
    def __init__(
        self,
        output_base_dir: Optional[Path] = None,
        generate_tests: bool = False
    ):
        self.blueprint_service = BlueprintService()
        self.code_generator_service = CodeGeneratorService()
        self.data_serialization_service = DataSerializationService()
        self.static_data_service = StaticDataService()
        self.validation_service = ValidationService()
        self.review_service = ReviewService()
        self.ir_deduplication_service = IRDeduplicationService()
    
    def generate_java_code(
        self,
        ir_path: Path,
        dependency_graph_path: Path,
        program_summary_path: Optional[Path],
        conversion_id: str,
        output_dir: Path,
        project_name: str
    ) -> Dict[str, Any]:
        """
        Complete generation pipeline with tier verification and gates.
        
        Returns:
            {
                'success': bool,
                'conversion_id': str,
                'output_files': {
                    'blueprint_path': str,
                    'java_code_dir': str,
                    'java_ir_path': str,
                    'validation_reports': {...},
                    'patched_code_dir': str
                },
                'errors': List[str],
                'warnings': List[str],
                'tier_verification': {
                    'tier_1_verified': bool,
                    'tier_2_verified': bool,
                    'tier_3_verified': bool
                }
            }
        """
```

#### 5.6.3 Generation Pipeline Stages

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                     GENERATION ORCHESTRATOR PIPELINE                         │
└──────────────────────────────────────────────────────────────────────────────┘

  Stage 0a: IR DEDUPLICATION
  ──────────────────────────
  Purpose: Remove duplicate fields, methods, imports from IR
  Output:  {conversion_id}_deduplicated.json
  
  Stage 0b: BLUEPRINT DESIGN
  ──────────────────────────
  Purpose: Design Java architecture from IR
  Output:  blueprint.json
  
  Stage 1: JAVA CODE GENERATION (All Tiers)
  ─────────────────────────────────────────
  Purpose: Generate all Java source files
  Output:  src/main/java/**/*.java, pom.xml
  
  TIER VERIFICATION
  ─────────────────
  • Tier 1: Verify domain classes, CobolMath, pom.xml exist
  • Tier 2: Verify DAO classes, serialization classes exist
  • Tier 3: Verify service classes, configuration exist
  
  STOP-SHIP: Raise CriticalGenerationError if verification fails
  
  Stage 2.5: STATIC DATA LIFTING
  ──────────────────────────────
  Purpose: Extract constants to configuration classes
  Output:  config/*Config.java
  
  Stage 3: JAVA IR PARSING
  ────────────────────────
  Purpose: Parse generated Java to IR for comparison
  Output:  java_ir.json, java_dependency_graph.json
  
  Stage 4: STRUCTURAL VALIDATION
  ──────────────────────────────
  Purpose: Validate Java structure against blueprint
  Output:  structural_filter_report.json
  
  Stage 4.5: DETERMINISTIC LINTING
  ────────────────────────────────
  Purpose: Apply deterministic fix rules
  Output:  deterministic_lint_report.json
  
  Stage 6: IR COMPARISON
  ──────────────────────
  Purpose: Compare COBOL IR with Java IR
  Output:  ir_comparison_report.json
  
  Stage 8: MATH VALIDATION TESTS
  ──────────────────────────────
  Purpose: Generate JUnit tests for arithmetic operations
  Output:  src/test/java/**/*MathValidationTest.java
  
  GATE C: TYPE CONSISTENCY SWEEP
  ──────────────────────────────
  Purpose: Fix BigDecimal/String mismatches via registry
  Strategy: Global sweep with iterative fixing
  
  GATE D: POST-COMPILATION HEALING
  ────────────────────────────────
  Purpose: Fix remaining compilation errors
  Strategy: Error-to-action mapping
  
  Stage 7: REVIEW AND FIX (If Needed)
  ───────────────────────────────────
  Purpose: Apply patches based on IR comparison/structural issues
  Output:  patched/**/*.java
  
  Stage 9: TEST GENERATION (Optional)
  ───────────────────────────────────
  Purpose: Generate JUnit test scaffolding
  Output:  src/test/java/**/*Test.java
```

---

## 6. API Layer Design

### 6.1 Overview

The API layer provides RESTful endpoints for triggering conversions and retrieving results.

### 6.2 FastAPI Application

**Location**: `main.py`

**Features**:
- FastAPI with automatic OpenAPI documentation
- CORS middleware for cross-origin requests
- Static file serving for frontend
- Health check endpoints
- Docker availability monitoring

### 6.3 API Routers

| Router | Location | Prefix | Purpose |
|--------|----------|--------|---------|
| Projects | `api/routers/projects.py` | `/api/v1` | Project CRUD operations |
| Modular Conversion | `api/routers/cobol_conversion_modular.py` | `/api/v1` | Full modular pipeline |
| Simplified Conversion | `api/routers/cobol_conversion_simplified.py` | `/api/v1` | Convert→Test→Compile→Run |
| Hierarchical Conversion | `api/routers/hierarchical_conversion.py` | `/api/v1` | Multi-file project conversion |

### 6.4 Key Endpoints

#### 6.4.1 Project Management

```
POST   /api/v1/projects                    Create new project
GET    /api/v1/projects                    List all projects
GET    /api/v1/projects/{id}               Get project details
DELETE /api/v1/projects/{id}               Delete project
```

#### 6.4.2 Conversion Operations

```
POST   /api/v1/convert                     Single file conversion
POST   /api/v1/convert/hierarchical        Multi-file project conversion
GET    /api/v1/projects/{id}/status        Get conversion status
```

#### 6.4.3 Artifact Retrieval

```
GET    /api/v1/projects/{id}/ast           Get AST result
GET    /api/v1/projects/{id}/ir            Get IR result
GET    /api/v1/projects/{id}/blueprint     Get blueprint
GET    /api/v1/projects/{id}/summary       Get program summary
GET    /api/v1/projects/{id}/converted     Get generated Java code
GET    /api/v1/projects/{id}/validation    Get validation reports
```

#### 6.4.4 Health Checks

```
GET    /health                             Basic health check
GET    /api/v1/health                      API health check
GET    /health/docker                      Docker availability check
```

### 6.5 Request/Response Models

**Location**: `api/models/schemas.py`

```python
class ConversionRequest(BaseModel):
    cobol_code: str
    file_name: str
    project_name: Optional[str]
    source_format: str = "VARIABLE"
    generate_tests: bool = False

class ConversionResponse(BaseModel):
    success: bool
    conversion_id: str
    project_id: str
    message: str
    output_files: Dict[str, str]
    errors: List[str]
    warnings: List[str]

class ProjectStatus(BaseModel):
    project_id: str
    status: str  # "pending", "analyzing", "converting", "completed", "failed"
    progress: int
    current_stage: str
    errors: List[str]
```

---

## 7. Data Models

### 7.1 Core Data Models

#### 7.1.1 COBOL IR Model

```python
# Location: core/ir_conversion.py

@dataclass
class IRField:
    name: str
    type: IRFieldType
    level: int
    pic: Optional[str]
    usage: Optional[str]
    initial_value: Optional[str]
    parent_field: Optional[str]
    precision: Optional[int]
    scale: Optional[int]
    occurs_min: Optional[int]
    occurs_max: Optional[int]
    occurs_depending_on: Optional[str]
    condition_values: Optional[List[str]]
    metadata: Dict[str, Any]

@dataclass
class IRRecord:
    name: str
    fields: List[IRField]
    conditions: List[IRCondition]
    renames: List[IRRename]
    level: int
    metadata: Dict[str, Any]

@dataclass
class IRStatement:
    stype: str
    data: Dict[str, Any]

@dataclass
class IRParagraph:
    name: str
    statements: List[IRStatement]

@dataclass
class IRFile:
    name: str
    filename: Optional[str]
    organization: Optional[str]
    access_mode: Optional[str]
    record_key: Optional[str]
    alternate_keys: List[str]
    file_status_var: Optional[str]

@dataclass
class IRProgram:
    name: str
    records: List[IRRecord]
    paragraphs: List[IRParagraph]
    files: List[IRFile]
    metadata: Dict[str, Any]
```

#### 7.1.2 Blueprint Model

```python
# Location: modules/generation/services/blueprint_service.py (implied)

class Blueprint:
    project_name: str
    base_package: str
    artifact_type: str  # SPRING_BOOT_SERVICE, SPRING_BATCH_JOB, etc.
    
    entities: List[EntityDefinition]
    services: List[ServiceDefinition]
    daos: List[DaoDefinition]
    config_classes: List[ConfigDefinition]
    utilities: List[UtilityDefinition]

class EntityDefinition:
    name: str
    package: str
    source_record: str
    fields: List[FieldDefinition]

class ServiceDefinition:
    name: str
    package: str
    source_paragraphs: List[str]
    methods: List[MethodDefinition]

class DaoDefinition:
    name: str
    package: str
    entity: str
    file_name: str
    operations: List[str]
```

#### 7.1.3 Enhanced Variable Registry Model

```python
# Location: core/enhanced_variable_registry.py

@dataclass
class FieldTypeMapping:
    cobol_name: str
    cobol_pic: Optional[str]
    java_type: str
    is_numeric: bool
    precision: Optional[int]
    scale: Optional[int]
    validation_errors: List[str]

class EnhancedVariableRegistry:
    field_type_mappings: Dict[str, FieldTypeMapping]
    _frozen: bool
```

#### 7.1.4 Healing Models

```python
# Location: core/post_compilation_healing_module.py

class ErrorType(Enum):
    DUPLICATE_VARIABLE = "duplicate_variable"
    CANNOT_FIND_SYMBOL_VARIABLE = "cannot_find_symbol_variable"
    CANNOT_FIND_SYMBOL_METHOD = "cannot_find_symbol_method"
    CANNOT_FIND_SYMBOL_CLASS = "cannot_find_symbol_class"
    INCOMPATIBLE_TYPES = "incompatible_types"
    METHOD_NOT_APPLICABLE = "method_not_applicable"
    CONSTRUCTOR_ERROR = "constructor_error"
    MISSING_PACKAGE = "missing_package"
    MISSING_IMPORT = "missing_import"
    STRUCTURAL_ISSUE = "structural_issue"
    UNREACHABLE_STATEMENT = "unreachable_statement"
    MISSING_RETURN_STATEMENT = "missing_return_statement"
    UNKNOWN = "unknown"

@dataclass
class HealingAction:
    action_type: str
    file_path: str
    line_number: int
    description: str
    success: bool

@dataclass
class HealingResult:
    success: bool
    message: str
    healing_actions: List[HealingAction]
```

---

## 8. Technology Stack

### 8.1 Core Technologies

| Layer | Technology | Version | Purpose |
|-------|------------|---------|---------|
| **Language** | Python | 3.10+ | Primary implementation language |
| **Web Framework** | FastAPI | 0.100+ | REST API framework |
| **ASGI Server** | Uvicorn | 0.22+ | Production ASGI server |
| **LLM Framework** | LangChain | 0.1+ | LLM integration and prompt management |
| **LLM Provider** | OpenAI GPT-5 | - | Primary LLM for code generation |

### 8.2 Parsing Technologies

| Component | Technology | Purpose |
|-----------|------------|---------|
| **COBOL Parser** | Tree-sitter | Primary COBOL AST generation |
| **COBOL Fallback** | Prolog DCG | DATA DIVISION extraction fallback |
| **Java Parser** | JavaParser | Java AST generation for IR comparison |
| **Container Runtime** | Docker | Parser isolation and Maven compilation |

### 8.3 Target Java Stack

| Component | Technology | Version | Purpose |
|-----------|------------|---------|---------|
| **Framework** | Spring Boot | 3.x | Application framework |
| **ORM** | Spring Data JPA | 3.x | Database access |
| **Database** | H2 (default) | - | In-memory database for testing |
| **Build Tool** | Maven | 3.9+ | Dependency management and build |
| **Java Version** | Java | 17+ | Target runtime |

### 8.4 Infrastructure

| Component | Technology | Purpose |
|-----------|------------|---------|
| **Docker Image** | tree-sitter-cobol-parser | COBOL parsing |
| **Docker Image** | java-parser | Java AST generation |
| **Docker Image** | maven:3.9-eclipse-temurin-17 | Java compilation |

---

## 9. Directory Structure

```
backend_engine_cbl_java/
├── __init__.py
├── main.py                          # FastAPI application entry point
├── cobol_preprocessor.py            # COBOL code normalization
│
├── api/                             # API Layer
│   ├── models/
│   │   └── schemas.py               # Pydantic request/response models
│   └── routers/
│       ├── __init__.py
│       ├── projects.py              # Project management endpoints
│       ├── cobol_conversion_modular.py      # Modular conversion
│       ├── cobol_conversion_simplified.py   # Simplified conversion
│       └── hierarchical_conversion.py       # Multi-file conversion
│
├── modules/                         # Modular Architecture
│   ├── analysis/                    # ANALYSIS Phase
│   │   ├── core/
│   │   │   ├── ir_builder.py        # IR construction wrapper
│   │   │   └── summarizer.py        # Program summarization
│   │   ├── services/
│   │   │   ├── analysis_orchestrator.py  # Analysis pipeline
│   │   │   └── parser_service.py         # Parser coordination
│   │   └── interfaces.py
│   │
│   ├── generation/                  # CONVERSION Phase
│   │   ├── core/
│   │   ├── services/
│   │   │   ├── generation_orchestrator.py  # Generation pipeline
│   │   │   ├── blueprint_service.py        # Blueprint design
│   │   │   ├── code_generator_service.py   # Code generation
│   │   │   ├── validation_service.py       # Validation
│   │   │   ├── review_service.py           # Code review
│   │   │   ├── math_validation_service.py  # Math validation
│   │   │   ├── static_data_service.py      # Static data lifting
│   │   │   ├── data_serialization_service.py  # EBCDIC serialization
│   │   │   └── ir_deduplication_service.py    # IR deduplication
│   │   └── interfaces.py
│   │
│   ├── testing/                     # Testing Module
│   │   └── services/
│   │       ├── testing_orchestrator.py
│   │       ├── test_generator_service.py
│   │       ├── test_executor_service.py
│   │       └── test_validator_service.py
│   │
│   └── ingestion/                   # Code Ingestion
│       └── git_ingestor.py
│
├── core/                            # Core Business Logic
│   ├── ir_conversion.py             # COBOL AST → IR
│   ├── ir_model_v2.py               # IR data models
│   ├── enhanced_variable_registry.py    # Type consistency registry
│   ├── dependency_graph_utils.py    # Dependency graph operations
│   │
│   ├── java_design_agent.py         # LLM architecture design
│   ├── java_template_generator.py   # Deterministic templates
│   ├── java_code_generator.py       # Hybrid code generation
│   ├── java_code_reviewer.py        # Code review
│   ├── java_code_generator_reviewer_patch.py  # Reviewer agent patch
│   │
│   ├── java_ir_builder.py           # Java → IR
│   ├── java_ir_conversion.py        # Java IR operations
│   ├── java_ast_to_ir.py            # Java AST → IR
│   │
│   ├── java_syntax_validator.py     # Syntax validation
│   ├── java_structural_validation.py    # Structural validation
│   ├── java_compilation_validator.py    # Maven compilation
│   ├── ir_comparison_validation.py      # IR comparison
│   │
│   ├── automatic_type_consistency_engine.py  # Gate C
│   ├── post_compilation_healing_module.py    # Gate D
│   │
│   ├── type_mapper.py               # PIC → Java type mapping
│   ├── type_mapper_enhanced.py      # Enhanced type mapping
│   ├── variable_registry.py         # Basic variable registry
│   ├── variable_registry_integration.py  # Registry integration
│   │
│   ├── data_serialization_generator.py   # EBCDIC serializers
│   ├── StaticDataLifter.py              # Static data extraction
│   ├── SpringBatchGenerator.py          # Batch job generation
│   ├── redefines_code_generator.py      # REDEFINES handling
│   │
│   ├── analytics/                   # Analytics subsystem
│   │   ├── ir_analytics_engine.py
│   │   ├── usage_analytics_system.py
│   │   └── ...
│   │
│   └── quality/                     # Quality metrics
│       ├── metrics/
│       ├── analyzers/
│       └── reporting/
│
├── services/                        # Legacy Services
│   ├── cobol_parser_service.py      # Tree-sitter parser
│   ├── cobol_conversion_service.py
│   ├── cobol_analysis_report_service.py
│   └── ...
│
├── parsers/                         # Parser Implementations
│   ├── tree_sitter_cobol/
│   │   ├── Cobol_parser_tree_sitter.py
│   │   ├── transform_ast.py         # IF nesting transform
│   │   └── transform_data_division.py  # Data hierarchy transform
│   └── prolog_cobol_parser.py       # Prolog DCG fallback
│
├── helpers/                         # Helper Utilities
│   ├── extract_global_context_cobol.py
│   ├── extract_top_level_blocks_cobol.py
│   └── node_to_context_cobol.py
│
├── utils/                           # Shared Utilities
│   ├── llm/
│   │   ├── client.py                # LLM client wrapper
│   │   ├── providers.py             # LLM provider config
│   │   └── logging_wrapper.py       # LLM call logging
│   ├── system_logging.py            # System-wide logging
│   ├── llm_logging.py               # LLM-specific logging
│   ├── docker_check.py              # Docker availability
│   ├── file_utils.py                # File operations
│   └── ...
│
├── shared/                          # Shared Components
│   ├── exceptions.py                # Custom exceptions
│   └── utils/
│       └── logging_utils.py
│
├── config/                          # Configuration
│   ├── config.yaml                  # Main configuration
│   └── config_loader.py             # Config loading utilities
│
├── docs/                            # Documentation
│   ├── HIGH_LEVEL_DESIGN.md         # This document
│   └── deployment/
│       └── performance_tuning.md
│
├── Flow_charts/                     # Architecture Diagrams
│   ├── 01_Pipeline_Architecture.md
│   ├── 02_Observability_System.md
│   ├── ...
│   └── rendered_images/
│
├── tests/                           # Test Suite
│   └── ...
│
└── sandbox/                         # Docker Build Files
    └── docker/
        ├── cobol-test-runner/
        └── java-test-runner/
```

---

## 10. Design Patterns & Principles

### 10.1 Architectural Patterns

| Pattern | Application |
|---------|-------------|
| **Pipeline Architecture** | Sequential stage processing with clear inputs/outputs |
| **Orchestrator Pattern** | AnalysisOrchestrator and GenerationOrchestrator coordinate workflows |
| **Service Layer** | Clear separation between API, orchestration, and core logic |
| **Strategy Pattern** | Multiple parser strategies (Tree-sitter, Prolog DCG) |
| **Template Method** | Code generation with deterministic structure + LLM bodies |
| **Chain of Responsibility** | Gate system with progressive validation |

### 10.2 Design Principles

| Principle | Application |
|-----------|-------------|
| **Single Responsibility** | Each service handles one concern (parsing, IR building, etc.) |
| **Open/Closed** | New artifact types can be added without modifying core logic |
| **Dependency Inversion** | Services depend on abstractions (interfaces.py) |
| **Fail Fast** | STOP-SHIP verification at tier boundaries |
| **Immutability** | Enhanced Variable Registry frozen after IR construction |
| **Idempotency** | Same inputs produce same outputs (deterministic templates) |

### 10.3 Hybrid Generation Philosophy

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                     HYBRID GENERATION PHILOSOPHY                             │
└──────────────────────────────────────────────────────────────────────────────┘

  Principle: Use deterministic approaches where possible, LLM where necessary
  
  DETERMINISTIC (Preferred):
  ├── Package declarations
  ├── Import statements
  ├── Class structure and annotations
  ├── Field declarations
  ├── Getter/Setter methods
  ├── Standard utility classes (CobolMath)
  └── Configuration files (pom.xml, application.properties)
  
  LLM-ASSISTED (When Required):
  ├── Complex business logic translation
  ├── Algorithmic transformations
  ├── Error handling patterns
  ├── String manipulation logic
  └── Domain-specific rules
  
  Benefits:
  • Reproducibility: Same inputs → same structure
  • Speed: Deterministic generation is faster
  • Cost: Fewer LLM tokens consumed
  • Quality: Validated templates reduce errors
```

---

## 11. Error Handling & Resilience

### 11.1 Error Categories

| Category | Examples | Handling Strategy |
|----------|----------|-------------------|
| **Parsing Errors** | Invalid COBOL syntax | Fallback to Prolog DCG, return partial AST |
| **IR Errors** | Missing fields, invalid structures | Log warnings, continue with available data |
| **Generation Errors** | LLM timeout, invalid response | Retry with backoff, fallback to template-only |
| **Compilation Errors** | Java syntax errors, type mismatches | Gate C/D healing with iterative fixing |
| **Infrastructure Errors** | Docker unavailable, network issues | Health check failures, graceful degradation |

### 11.2 Resilience Mechanisms

```python
# Retry with exponential backoff
@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10)
)
def call_llm_with_retry(prompt: str) -> str:
    ...

# Graceful degradation
def parse_cobol(code: str) -> Dict:
    try:
        return tree_sitter_parse(code)
    except TreeSitterError:
        logger.warning("Tree-sitter failed, trying Prolog DCG")
        return prolog_dcg_parse(code)

# Partial success handling
def analyze_cobol(...) -> Dict:
    result = {'success': True, 'errors': [], 'warnings': []}
    
    # Continue even if summarization fails
    if not summary_result.get('success'):
        result['warnings'].append("Summarization failed")
        # Don't fail entire pipeline
    
    return result
```

### 11.3 Critical Failures (STOP-SHIP)

```python
class CriticalGenerationError(Exception):
    """
    Critical error that stops the pipeline immediately.
    Raised when essential files are missing or structural integrity compromised.
    """
    def __init__(self, message: str, missing_files: List[str], tier: str):
        self.message = message
        self.missing_files = missing_files
        self.tier = tier

# Example: Domain class verification
def _verify_tier_1_files(java_code_dir: Path, blueprint: Dict) -> bool:
    if not domain_dir.exists():
        raise CriticalGenerationError(
            message="Domain directory missing",
            missing_files=[str(domain_dir)],
            tier="TIER_1"
        )
```

---

## 12. Observability & Logging

### 12.1 Logging Architecture

**Location**: `utils/system_logging.py`, `utils/llm_logging.py`

**Log Levels**:
- `DEBUG`: Detailed diagnostic information
- `INFO`: General operational events
- `WARNING`: Potential issues that don't stop execution
- `ERROR`: Errors that affect functionality
- `CRITICAL`: Severe errors requiring immediate attention

### 12.2 Structured Logging

```python
def log_system_event(
    component: str,           # e.g., "services.parser"
    event_type: str,          # e.g., "DOCKER_PARSE_STARTED"
    message: str,
    metadata: Dict[str, Any] = None,
    file_details: List[Dict] = None,
    level: int = logging.INFO
):
    """
    Log structured system event with metadata.
    """
```

### 12.3 LLM Observability

```python
# LLM call logging
def log_llm_call(
    prompt_id: str,
    model_name: str,
    prompt: str,
    temperature: float,
    max_tokens: int,
    metadata: Dict[str, Any]
):
    """Log LLM request for tracing and debugging"""

def log_llm_response(
    prompt_id: str,
    response: str,
    tokens_used: int,
    latency_ms: float,
    metadata: Dict[str, Any]
):
    """Log LLM response with performance metrics"""
```

### 12.4 Key Metrics

| Metric | Description | Location |
|--------|-------------|----------|
| Parsing latency | Time to parse COBOL to AST | Docker parser |
| IR build time | Time to construct IR from AST | ir_conversion.py |
| LLM response time | Time for LLM to respond | llm_logging.py |
| Compilation attempts | Number of Gate C/D iterations | validation_service.py |
| Healing actions | Count and types of fixes applied | post_compilation_healing_module.py |

---

## 13. Appendices

### 13.1 Appendix A: COBOL Statement to Java Mapping

| COBOL Statement | Java Equivalent |
|-----------------|-----------------|
| `MOVE A TO B` | `b = a;` or `b = a.toString();` |
| `COMPUTE A = B + C` | `a = b.add(c);` (BigDecimal) |
| `ADD A TO B` | `b = b.add(a);` |
| `IF A > B` | `if (a.compareTo(b) > 0)` |
| `PERFORM PARA` | `para();` (method call) |
| `PERFORM PARA N TIMES` | `for (int i = 0; i < n; i++) { para(); }` |
| `PERFORM PARA UNTIL COND` | `while (!cond) { para(); }` |
| `EVALUATE TRUE` | `if/else if/else` chain |
| `STRING ... INTO` | `StringBuilder` operations |
| `READ FILE INTO WS` | `entity = repository.findById(key);` |
| `WRITE RECORD FROM WS` | `repository.save(entity);` |
| `DISPLAY` | `System.out.println()` or `logger.info()` |

### 13.2 Appendix B: PIC Clause to Java Type Mapping

| PIC Pattern | Java Type | Notes |
|-------------|-----------|-------|
| `X(n)` | `String` | Fixed-length string |
| `A(n)` | `String` | Alphabetic only |
| `9(n)` where n ≤ 9 | `int` | Integer |
| `9(n)` where n > 9 | `long` | Large integer |
| `9(n)V9(m)` | `BigDecimal` | Decimal with precision n+m, scale m |
| `S9(n)V9(m)` | `BigDecimal` | Signed decimal |
| `9(n) COMP` | `int` or `long` | Binary integer |
| `9(n) COMP-3` | `BigDecimal` | Packed decimal |
| `9(n) COMP-5` | `int` or `long` | Native binary |
| Level 88 | `boolean` | Condition name |

### 13.3 Appendix C: Configuration Options

**Location**: `config/config.yaml`

```yaml
# Dependency Graph Configuration
dependency_graph:
  prune:
    enabled: true
    max_hops: 1
    max_programs: null

# LLM Configuration
llm:
  provider: "openai"
  model: "gpt-5"
  temperature: 0.2
  max_tokens: 4096
  timeout_seconds: 120

# Generation Configuration
generation:
  generate_tests: false
  max_healing_iterations: 10
  enable_reviewer_agent: true
  reviewer_max_iterations: 5

# Docker Configuration
docker:
  cobol_parser_image: "tree-sitter-cobol-parser"
  java_parser_image: "java-parser"
  maven_image: "maven:3.9-eclipse-temurin-17"
```

### 13.4 Appendix D: Glossary

| Term | Definition |
|------|------------|
| **AST** | Abstract Syntax Tree - tree representation of source code structure |
| **IR** | Intermediate Representation - semantic model of the program |
| **Blueprint** | Architecture definition for generated Java application |
| **Gate** | Validation checkpoint in the generation pipeline |
| **Tier** | Layer of generated code (Foundation, Data, Logic) |
| **Enhanced Variable Registry** | Immutable type mapping from COBOL to Java |
| **Healing** | Automatic fixing of compilation errors |
| **PIC Clause** | COBOL PICTURE clause defining field format |
| **WORKING-STORAGE** | COBOL section for program variables |
| **PROCEDURE DIVISION** | COBOL section containing program logic |

---

## Document History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | Dec 2025 | - | Initial draft |
| 2.0 | Jan 2026 | - | Complete rewrite with Analysis/Conversion classification |

---

*This document provides a comprehensive high-level design of the COBOL to Java Conversion Engine. For implementation details, refer to the source code and inline documentation.*
