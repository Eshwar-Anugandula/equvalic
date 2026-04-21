# Frontend2 UI Flow Documentation

## Overview

The **Frontend2** folder contains the UI for the code conversion platform. It has evolved from handling both analysis and conversion together to supporting a **two-stage pipeline architecture** (Analysis → Conversion).

---

## Current UI Flow (As Per Code)

### 🏠 **1. Homepage** (`#homepage`)
```
┌─────────────────────────────────────────┐
│         ShiftScripts Platform           │
│    Enterprise Code Transformation        │
│                                          │
│  [Features] [Solutions] [Enterprise]     │
│                                          │
│  ⚡ Transform Legacy Code                │
│     Into Modern Solutions               │
│                                          │
│  Stats: 99.9% Accuracy | 10x Faster     │
│                                          │
│  [Try Me Button] ──────────────────▶    │
└─────────────────────────────────────────┘
                    │
                    ▼
```

### 📦 **2. Products Page** (`#products-page`)
```
┌─────────────────────────────────────────┐
│  [← Back]  ShiftScripts                 │
│                                          │
│  Our Products                            │
│  Choose a product to get started        │
│                                          │
│  ┌─────────────┐  ┌─────────────┐      │
│  │ 🔄 Code     │  │ ⚡ Code     │      │
│  │ Conversion  │  │ Optimization│      │
│  │             │  │             │      │
│  │ Single File │  │ Bug Detect  │      │
│  │ Folder      │  │ Performance │      │
│  │ Batch       │  │ Refactoring │      │
│  │             │  │             │      │
│  │ [→] ────────▶  │ (Coming     │      │
│  └─────────────┘  │  Soon)      │      │
│                   └─────────────┘      │
│                                          │
│  ┌─────────────┐                        │
│  │ 📚 Code Wiki│                        │
│  │ (Coming Soon)│                       │
│  └─────────────┘                        │
└─────────────────────────────────────────┘
                    │
                    ▼ (Click Code Conversion)
```

### 🔄 **3. Code Conversion Page** (`#conversion-page`)
```
┌─────────────────────────────────────────┐
│  [← Back]  ShiftScripts                 │
│                                          │
│  Code Conversion                         │
│  Choose how you want to upload your code │
│                                          │
│  ┌──────────────┐  ┌──────────────┐    │
│  │ 📄 Single    │  │ 📂 Folder    │    │
│  │ File Upload  │  │ Upload       │    │
│  │              │  │              │    │
│  │ Upload and   │  │ Upload an    │    │
│  │ convert a    │  │ entire folder│    │
│  │ single COBOL │  │ for batch    │    │
│  │ file         │  │ conversion   │    │
│  │              │  │              │    │
│  │ [→] ────────▶│  │ [→] ────────▶│    │
│  └──────────────┘  └──────────────┘    │
└─────────────────────────────────────────┘
         │                    │
         ▼                    ▼
```

### 📄 **4a. Single File Upload** (`#single-file-page`)
```
┌─────────────────────────────────────────┐
│  [← Back]  ShiftScripts                 │
│                                          │
│  Upload Single File                      │
│  Drag and drop or click to browse       │
│                                          │
│  ┌───────────────────────────────────┐ │
│  │                                     │ │
│  │         📄                          │ │
│  │                                     │ │
│  │  Drag and drop your file here       │ │
│  │         or                          │ │
│  │  [Browse Files]                     │ │
│  │                                     │ │
│  │  Supports .cob, .cbl, .cobol files  │ │
│  │                                     │ │
│  └───────────────────────────────────┘ │
│                                          │
│  ┌───────────────────────────────────┐ │
│  │ 📄 filename.cob                   │ │
│  │    123 KB                          │ │
│  │                                    │ │
│  │  Project Name: [my-cobol-file]    │ │
│  │                                    │ │
│  │  [Start Conversion]                │ │
│  └───────────────────────────────────┘ │
└─────────────────────────────────────────┘
                    │
                    ▼ (Click Start Conversion)
```

### 📂 **4b. Folder Upload** (`#folder-page`)
```
┌─────────────────────────────────────────┐
│  [← Back]  ShiftScripts                 │
│                                          │
│  Upload Folder                           │
│  Upload an entire folder for batch      │
│                                          │
│  ┌───────────────────────────────────┐ │
│  │                                     │ │
│  │         📂                          │ │
│  │                                     │ │
│  │  Drag and drop your folder here     │ │
│  │         or                          │ │
│  │  [Browse Folder]                    │ │
│  │                                     │ │
│  │  All COBOL files will be processed  │ │
│  │                                     │ │
│  └───────────────────────────────────┘ │
│                                          │
│  ┌───────────────────────────────────┐ │
│  │ 📂 folder-name                     │ │
│  │    15 files                        │ │
│  │                                    │ │
│  │  Project Name: [my-project]       │ │
│  │                                    │ │
│  │  [Start Batch Conversion]          │ │
│  └───────────────────────────────────┘ │
└─────────────────────────────────────────┘
                    │
                    ▼ (Click Start Batch Conversion)
```

### ⚙️ **5. Conversion Process Flow**

#### **Current Implementation (app.js):**

```
┌─────────────────────────────────────────┐
│  UPLOAD PHASE                            │
│  ─────────────────────────────────────  │
│  • File/Folder selected                  │
│  • Project name entered                  │
│  • Upload to backend                     │
│  • Project ID created                    │
└─────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────┐
│  CONVERSION PHASE (Animated Messages)    │
│  ─────────────────────────────────────  │
│  🔍 Analyzing COBOL source code...       │
│  📖 Parsing COBOL syntax...              │
│  🔗 Resolving copybook dependencies...   │
│  🏗️ Building Abstract Syntax Tree...     │
│  🧬 Generating Intermediate Rep...       │
│  📊 Analyzing data structures...         │
│  🔄 Mapping COBOL types to Java...       │
│  ⚙️ Analyzing program logic...           │
│  🎯 Identifying business rules...        │
│  📦 Creating Java package structure...   │
│  🏛️ Generating Java domain classes...    │
│  💾 Generating JPA entities...          │
│  🔧 Generating service layer...          │
│  🎨 Generating REST API controllers...    │
│  📝 Creating Maven configuration...      │
│  🔨 Compiling generated Java code...     │
│  ✨ Optimizing generated code...         │
│  🧪 Validating conversion accuracy...   │
│  📋 Generating conversion report...      │
│  🎉 Finalizing conversion process...    │
└─────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────┐
│  VALIDATION PHASE                        │
│  ─────────────────────────────────────  │
│  • Show validation results               │
│  • Display accuracy metrics              │
│  • Show warnings/errors                  │
└─────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────┐
│  RESULTS DISPLAY                         │
│  ─────────────────────────────────────  │
│  • Conversion complete                   │
│  • Download Java code                    │
│  • View conversion report                │
│  • View generated files                  │
└─────────────────────────────────────────┘
```

---

## Architecture Evolution

### **Previous Architecture (Direct Conversion)**
```
┌─────────────┐
│  COBOL File │
└──────┬──────┘
       │
       ▼
┌─────────────────┐
│  Direct Converter│
│  (All-in-one)    │
└──────┬───────────┘
       │
       ▼
┌─────────────┐
│  Java Code  │
└─────────────┘
```

**Characteristics:**
- Single-step process
- No intermediate artifacts visible
- Immediate Java code generation
- Limited visibility into analysis

### **Current Architecture (Two-Stage Pipeline)**

```
┌─────────────┐
│  COBOL File │
└──────┬──────┘
       │
       ▼
┌─────────────────┐      ┌──────────────────┐
│  Analysis Engine │ ───▶ │ Analysis Artifacts│
│  (Stage 1)       │      │  (JSON files)     │
│                  │      │                   │
│  • Parse COBOL   │      │  • AST files      │
│  • Build IR      │      │  • IR files      │
│  • Generate      │      │  • Summaries     │
│    Blueprint     │      │  • Blueprints     │
│  • Dependencies  │      │  • Dependency    │
│                  │      │    Graphs        │
└─────────────────┘      └────────┬─────────┘
                                   │
                                   ▼
                          ┌─────────────────┐
                          │ Conversion Engine│
                          │  (Stage 2)      │
                          │                 │
                          │  • Generate     │
                          │    Java Code    │
                          │  • Create       │
                          │    Project      │
                          │  • Compile      │
                          └────────┬────────┘
                                   │
                                   ▼
                          ┌─────────────┐
                          │  Java Code  │
                          └─────────────┘
```

**Benefits:**
- ✅ Separation of concerns
- ✅ Artifact visibility
- ✅ Reusability
- ✅ Debugging capability
- ✅ Iterative improvement

---

## Pipeline Stages (From PipelineManager.js)

The system has **7 main stages** with sub-stages:

```
┌─────────────────────────────────────────────────────────┐
│  STAGE 1: Parse COBOL to AST                            │
│  ─────────────────────────────────────────────────────  │
│  • Parse COBOL source code                              │
│  • Generate Abstract Syntax Tree                        │
│  • Output: AST JSON files                               │
└─────────────────────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────────┐
│  STAGE 2: Build IR from AST                             │
│  ─────────────────────────────────────────────────────  │
│  • Transform AST into Intermediate Representation       │
│  • Build dependency graph                               │
│  • Output: IR.json, dependency_graph.json              │
└─────────────────────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────────┐
│  STAGE 3: Summarize & Design Blueprint                  │
│  ─────────────────────────────────────────────────────  │
│  • Generate program summary using LLM                   │
│  • Design Java architecture blueprint                  │
│  • Output: program_summary.json, blueprint.json        │
└─────────────────────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────────┐
│  STAGE 4: Generate Java Code                           │
│  ─────────────────────────────────────────────────────  │
│  • Generate Java code from blueprint and IR             │
│  • Create domain classes, services, repositories        │
│  • Output: Java source files                            │
└─────────────────────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────────┐
│  STAGE 5: Create Maven Project                         │
│  ─────────────────────────────────────────────────────  │
│  • Generate pom.xml                                     │
│  • Setup project structure                              │
│  • Output: Maven project structure                     │
└─────────────────────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────────┐
│  STAGE 6: Compile Java Code                            │
│  ─────────────────────────────────────────────────────  │
│  • Compile generated Java code                          │
│  • Resolve dependencies                                 │
│  • Output: Compiled classes                            │
└─────────────────────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────────┐
│  STAGE 7: Validate & Generate Report                   │
│  ─────────────────────────────────────────────────────  │
│  • Validate conversion accuracy                         │
│  • Generate conversion report                          │
│  • Output: Validation results, report                  │
└─────────────────────────────────────────────────────────┘
```

---

## Analysis Artifacts Structure

When analysis runs, it generates artifacts in this structure:

```
output/
└── {project_name}/
    └── analysis/
        ├── analysis/                          # Per-program analysis
        │   ├── project_dependency_graph.json  # Project-level dependencies
        │   └── batch_{program_name}/          # Per-program artifacts
        │       ├── ast/                      # Abstract Syntax Trees
        │       │   ├── {program}_ast.json
        │       │   ├── {program}_ast_original.json
        │       │   ├── {program}_ast_cleaned.json
        │       │   ├── {program}_ast_transformed.json
        │       │   └── {program}_ast_simplified.json
        │       ├── ir/                       # Intermediate Representation
        │       │   ├── IR.json               # Main IR file
        │       │   ├── dependency_graph.json
        │       │   └── dependency_graph.pruned.json
        │       ├── summary/                 # LLM-generated summaries
        │       │   ├── {program}_program_summary.json
        │       │   ├── blueprint.json        # Java architecture blueprint
        │       │   └── dependency_graph.json
        │       └── preprocessed/            # Preprocessed COBOL
        │           └── {program}_preprocessed.cbl
        └── unified/                          # Unified project artifacts
            ├── unified_architecture.json     # Merged architecture
            ├── generation_manifest.json      # Generation manifest
            └── enriched_manifest.json         # Enriched metadata
```

---

## Current UI State

### ✅ **What's Currently Implemented:**

1. **Homepage** - Landing page with product overview
2. **Products Page** - Product selection
3. **Code Conversion Page** - Upload options (Single File / Folder)
4. **Upload Pages** - File/folder upload interface
5. **Conversion Process** - Animated progress with messages
6. **Results Display** - Shows conversion results

### ⏳ **What's Planned (Per ANALYSIS_UI_GUIDE.md):**

1. **Analysis-Only UI Page** - Dedicated page for viewing analysis artifacts
2. **Artifact Viewer** - Display AST, IR, Summaries, Blueprints
3. **Dependency Graph Visualization** - Interactive graph view
4. **Analysis Dashboard** - Overview with statistics
5. **Artifact Navigation** - Tabbed interface for different artifact types

---

## Key Files in Frontend2

### **Main UI Files:**
- `index.html` - Main HTML structure
- `app.js` - Main application logic and navigation
- `styles.css` - Styling
- `api.js` - API client for backend communication

### **Pipeline Components:**
- `components/pipeline/PipelineManager.js` - Pipeline state management
- `components/pipeline/FlowDiagram.js` - Visual flow diagram
- `components/pipeline/StageVisualizer.js` - Stage visualization
- `components/pipeline/ProgressiveArtifactUI.js` - Artifact display
- `components/pipeline/SequentialArtifactDisplay.js` - Sequential artifact view

### **Documentation:**
- `ANALYSIS_UI_GUIDE.md` - Guide for building Analysis-Only UI
- `UI_FLOW_DOCUMENTATION.md` - This document (current UI flow)

---

## Summary

**Frontend2** currently focuses on the **conversion workflow**:
- User uploads COBOL files
- System processes through 7 pipeline stages
- Results are displayed

**The shift to two-stage pipeline** means:
- **Stage 1 (Analysis)** generates rich artifacts (AST, IR, Blueprints)
- **Stage 2 (Conversion)** uses those artifacts to generate Java code

**Next step:** Build the **Analysis-Only UI** to let users inspect analysis artifacts before conversion, as described in `ANALYSIS_UI_GUIDE.md`.
