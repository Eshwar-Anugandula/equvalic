# Analysis-Only UI Guide

## Overview

This document explains the shift from **direct conversion** to **two-stage pipeline (Analysis + Conversion)** and provides guidance for building a dedicated **Analysis-Only UI** to display analysis artifacts.

---

## Architecture Evolution

### Previous Architecture: Direct Conversion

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
- No intermediate artifacts
- Immediate Java code generation
- Limited visibility into analysis process

### Current Architecture: Two-Stage Pipeline

```
┌─────────────┐
│  COBOL File │
└──────┬──────┘
       │
       ▼
┌─────────────────┐      ┌──────────────────┐
│  Analysis Engine │ ───▶ │ Analysis Artifacts│
│  (Stage 1)       │      │  (JSON files)     │
└─────────────────┘      └────────┬─────────┘
                                   │
                                   ▼
                          ┌─────────────────┐
                          │ Conversion Engine│
                          │  (Stage 2)      │
                          └────────┬────────┘
                                   │
                                   ▼
                          ┌─────────────┐
                          │  Java Code  │
                          └─────────────┘
```

**Benefits:**
- ✅ **Separation of Concerns**: Analysis and conversion are independent
- ✅ **Artifact Visibility**: Rich JSON artifacts for inspection
- ✅ **Reusability**: Analysis artifacts can be used by multiple conversion strategies
- ✅ **Debugging**: Can inspect analysis results before conversion
- ✅ **Iterative Improvement**: Can refine analysis without re-running conversion

---

## Analysis Artifacts Structure

The analysis engine generates a comprehensive set of artifacts organized in a hierarchical structure:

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

## Artifact Types & Descriptions

### 1. AST (Abstract Syntax Tree)

**Location**: `analysis/analysis/batch_{program}/ast/`

**Files**:
- `{program}_ast.json` - Full AST with all nodes
- `{program}_ast_original.json` - Original parser output
- `{program}_ast_cleaned.json` - Cleaned (normalized)
- `{program}_ast_transformed.json` - Transformed (IF nesting, data structure)
- `{program}_ast_simplified.json` - Simplified (for visualization)

**Purpose**: 
- Shows parsed COBOL structure
- Useful for debugging parsing issues
- Foundation for IR generation

**Display Suggestions**:
- Tree visualization (collapsible nodes)
- Syntax highlighting
- Search/filter capabilities
- Comparison view (original vs transformed)

---

### 2. IR (Intermediate Representation)

**Location**: `analysis/analysis/batch_{program}/ir/IR.json`

**Structure**:
```json
{
  "program_name": "PROGRAM-NAME",
  "data_model": {
    "records": [...],      // COBOL data structures
    "variables": [...]
  },
  "control_flow": {
    "entry_point": "MAIN",
    "paragraphs": [
      {
        "name": "MAIN-LOGIC",
        "statements": [...]  // DISPLAY, MOVE, IF, SQL, etc.
      }
    ]
  },
  "io": {
    "files": [...]         // File operations
  },
  "metadata": {
    "sql_statements": {...},
    "paragraph_dependencies": {...},
    "copybook_dependencies": [...]
  }
}
```

**Purpose**:
- Language-agnostic representation
- Contains all program logic
- Used by conversion engine
- Foundation for code generation

**Display Suggestions**:
- Tabbed interface (Data Model, Control Flow, Metadata)
- Interactive paragraph navigation
- Statement-level drill-down
- SQL statement highlighting
- Dependency graph visualization

---

### 3. Program Summary

**Location**: `analysis/analysis/batch_{program}/summary/{program}_program_summary.json`

**Structure**:
```json
{
  "program_name": "PROGRAM-NAME",
  "purpose": "High-level description",
  "overview": "Detailed overview",
  "data_structures": {
    "records": [...],
    "variables": [...]
  },
  "control_flow": {
    "entry_point": "...",
    "paragraphs": [...],
    "flow_description": "..."
  },
  "io_operations": {...},
  "dependencies": {...},
  "key_business_logic": [...],
  "complexity": {
    "level": "Low|Medium|High",
    "factors": [...]
  },
  "conversion_notes": [...]
}
```

**Purpose**:
- LLM-generated human-readable summary
- Business logic explanation
- Complexity assessment
- Conversion guidance

**Display Suggestions**:
- Markdown rendering
- Expandable sections
- Color-coded complexity badges
- Business logic highlights

---

### 4. Blueprint

**Location**: `analysis/analysis/batch_{program}/summary/blueprint.json`

**Structure**:
```json
{
  "artifact_type": "CLI_APP|BATCH_JOB|REST_API",
  "base_package": "com.company.project",
  "entities": [
    {
      "name": "EntityName",
      "mapped_from_record": "COBOL-RECORD",
      "fields": [...]
    }
  ],
  "services": [
    {
      "name": "ServiceName",
      "methods": [
        {
          "name": "methodName",
          "mapped_from_paragraph": "COBOL-PARAGRAPH",
          "params": [...],
          "return_type": "..."
        }
      ]
    }
  ],
  "repositories": [...],
  "rest_endpoints": [...],
  "project_structure": {
    "modules": [...]
  }
}
```

**Purpose**:
- Java architecture design
- Maps COBOL → Java structure
- Defines package/module organization
- Guides code generation

**Display Suggestions**:
- Architecture diagram
- Entity-relationship view
- Service method mapping
- Package structure tree
- REST endpoint preview

---

### 5. Dependency Graph

**Location**: 
- Per-program: `analysis/analysis/batch_{program}/ir/dependency_graph.json`
- Project-level: `analysis/analysis/project_dependency_graph.json`

**Structure**:
```json
{
  "nodes": [
    {
      "id": "PROGRAM-NAME",
      "type": "program",
      "metadata": {...}
    }
  ],
  "edges": [
    {
      "source": "PROGRAM-A",
      "target": "PROGRAM-B",
      "type": "calls",
      "metadata": {...}
    }
  ]
}
```

**Purpose**:
- Shows program relationships
- Identifies dependencies
- Determines conversion order
- Visualizes call hierarchy

**Display Suggestions**:
- Interactive graph visualization (D3.js, Cytoscape.js)
- Node filtering/search
- Edge type highlighting
- Zoom/pan capabilities
- Export to image

---

### 6. Unified Artifacts

**Location**: `analysis/unified/`

**Files**:
- `unified_architecture.json` - Merged architecture across all programs
- `generation_manifest.json` - Manifest for code generation
- `enriched_manifest.json` - Enriched with additional metadata

**Purpose**:
- Project-wide view
- Cross-program relationships
- Generation planning
- Module organization

**Display Suggestions**:
- Project dashboard
- Module dependency view
- Generation readiness checklist
- Statistics/metrics

---

## Building the Analysis-Only UI

### Step 1: Create Analysis Page

Create a new page/section dedicated to analysis:

```html
<!-- index.html -->
<div id="analysis-page" class="page">
    <div class="container">
        <header class="page-header">
            <h1>COBOL Analysis Dashboard</h1>
            <p>Inspect analysis artifacts before conversion</p>
        </header>
        
        <!-- Project Selection -->
        <div class="project-selector">
            <select id="analysis-project-select">
                <option>Select a project...</option>
            </select>
            <button onclick="loadAnalysisArtifacts()">Load Analysis</button>
        </div>
        
        <!-- Artifact Navigation -->
        <div class="artifact-nav">
            <nav class="artifact-tabs">
                <button class="tab active" data-artifact="overview">Overview</button>
                <button class="tab" data-artifact="ast">AST</button>
                <button class="tab" data-artifact="ir">IR</button>
                <button class="tab" data-artifact="summary">Summary</button>
                <button class="tab" data-artifact="blueprint">Blueprint</button>
                <button class="tab" data-artifact="dependencies">Dependencies</button>
                <button class="tab" data-artifact="unified">Unified View</button>
            </nav>
        </div>
        
        <!-- Artifact Display Area -->
        <div id="artifact-display" class="artifact-display">
            <!-- Content loaded dynamically -->
        </div>
    </div>
</div>
```

---

### Step 2: Add API Methods for Analysis

Extend `api.js` with analysis-specific methods:

```javascript
// Frontend2/api.js

class APIClient {
    // ... existing methods ...
    
    /**
     * Get analysis artifacts for a project
     */
    async getAnalysisArtifacts(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/analysis/artifacts`);
    }
    
    /**
     * Get list of programs analyzed
     */
    async getAnalyzedPrograms(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/analysis/programs`);
    }
    
    /**
     * Get AST for a specific program
     */
    async getProgramAST(projectId, programName, variant = 'simplified') {
        const prefix = this.getApiPrefix();
        return await this.request(
            `${prefix}/${projectId}/analysis/${programName}/ast/${variant}`
        );
    }
    
    /**
     * Get IR for a specific program
     */
    async getProgramIR(projectId, programName) {
        const prefix = this.getApiPrefix();
        return await this.request(
            `${prefix}/${projectId}/analysis/${programName}/ir`
        );
    }
    
    /**
     * Get program summary
     */
    async getProgramSummary(projectId, programName) {
        const prefix = this.getApiPrefix();
        return await this.request(
            `${prefix}/${projectId}/analysis/${programName}/summary`
        );
    }
    
    /**
     * Get blueprint for a specific program
     */
    async getProgramBlueprint(projectId, programName) {
        const prefix = this.getApiPrefix();
        return await this.request(
            `${prefix}/${projectId}/analysis/${programName}/blueprint`
        );
    }
    
    /**
     * Get dependency graph (project-level or program-level)
     */
    async getDependencyGraph(projectId, programName = null) {
        const prefix = this.getApiPrefix();
        const endpoint = programName 
            ? `${prefix}/${projectId}/analysis/${programName}/dependencies`
            : `${prefix}/${projectId}/analysis/dependencies`;
        return await this.request(endpoint);
    }
    
    /**
     * Get unified architecture
     */
    async getUnifiedArchitecture(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(
            `${prefix}/${projectId}/analysis/unified/architecture`
        );
    }
    
    /**
     * Get analysis statistics
     */
    async getAnalysisStatistics(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(
            `${prefix}/${projectId}/analysis/statistics`
        );
    }
}
```

---

### Step 3: Create Analysis UI Component

Create a new component for displaying analysis artifacts:

```javascript
// Frontend2/components/analysis/AnalysisViewer.js

class AnalysisViewer {
    constructor(containerElement, apiClient) {
        this.container = containerElement;
        this.apiClient = apiClient;
        this.currentProjectId = null;
        this.currentProgram = null;
        this.artifacts = {};
    }
    
    /**
     * Initialize for a project
     */
    async initialize(projectId) {
        this.currentProjectId = projectId;
        
        try {
            // Load program list
            const programs = await this.apiClient.getAnalyzedPrograms(projectId);
            this.renderProgramSelector(programs);
            
            // Load overview
            await this.loadOverview();
            
        } catch (error) {
            console.error('Failed to initialize analysis viewer:', error);
            this.showError(error.message);
        }
    }
    
    /**
     * Load overview dashboard
     */
    async loadOverview() {
        try {
            const stats = await this.apiClient.getAnalysisStatistics(this.currentProjectId);
            const unified = await this.apiClient.getUnifiedArchitecture(this.currentProjectId);
            
            this.renderOverview(stats, unified);
        } catch (error) {
            console.error('Failed to load overview:', error);
        }
    }
    
    /**
     * Load AST for current program
     */
    async loadAST(variant = 'simplified') {
        if (!this.currentProgram) {
            this.showError('Please select a program first');
            return;
        }
        
        try {
            const ast = await this.apiClient.getProgramAST(
                this.currentProjectId,
                this.currentProgram,
                variant
            );
            
            this.renderAST(ast, variant);
        } catch (error) {
            console.error('Failed to load AST:', error);
            this.showError(error.message);
        }
    }
    
    /**
     * Load IR for current program
     */
    async loadIR() {
        if (!this.currentProgram) {
            this.showError('Please select a program first');
            return;
        }
        
        try {
            const ir = await this.apiClient.getProgramIR(
                this.currentProjectId,
                this.currentProgram
            );
            
            this.renderIR(ir);
        } catch (error) {
            console.error('Failed to load IR:', error);
            this.showError(error.message);
        }
    }
    
    /**
     * Load program summary
     */
    async loadSummary() {
        if (!this.currentProgram) {
            this.showError('Please select a program first');
            return;
        }
        
        try {
            const summary = await this.apiClient.getProgramSummary(
                this.currentProjectId,
                this.currentProgram
            );
            
            this.renderSummary(summary);
        } catch (error) {
            console.error('Failed to load summary:', error);
            this.showError(error.message);
        }
    }
    
    /**
     * Load blueprint
     */
    async loadBlueprint() {
        if (!this.currentProgram) {
            this.showError('Please select a program first');
            return;
        }
        
        try {
            const blueprint = await this.apiClient.getProgramBlueprint(
                this.currentProjectId,
                this.currentProgram
            );
            
            this.renderBlueprint(blueprint);
        } catch (error) {
            console.error('Failed to load blueprint:', error);
            this.showError(error.message);
        }
    }
    
    /**
     * Load dependency graph
     */
    async loadDependencies(programLevel = false) {
        try {
            const programName = programLevel ? this.currentProgram : null;
            const graph = await this.apiClient.getDependencyGraph(
                this.currentProjectId,
                programName
            );
            
            this.renderDependencyGraph(graph, programLevel);
        } catch (error) {
            console.error('Failed to load dependencies:', error);
            this.showError(error.message);
        }
    }
    
    /**
     * Render overview dashboard
     */
    renderOverview(stats, unified) {
        const html = `
            <div class="analysis-overview">
                <div class="stats-grid">
                    <div class="stat-card">
                        <div class="stat-value">${stats.total_programs || 0}</div>
                        <div class="stat-label">Programs Analyzed</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.total_entities || 0}</div>
                        <div class="stat-label">Entities Identified</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.total_services || 0}</div>
                        <div class="stat-label">Services Identified</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.analysis_time_seconds?.toFixed(1) || 0}s</div>
                        <div class="stat-label">Analysis Time</div>
                    </div>
                </div>
                
                <div class="modules-section">
                    <h3>Modules</h3>
                    <div class="modules-list">
                        ${(unified.modules || []).map(module => `
                            <div class="module-card">
                                <h4>${module.name}</h4>
                                <p>${module.type}</p>
                                <div class="module-packages">
                                    ${(module.packages || []).map(pkg => `
                                        <span class="package-tag">${pkg}</span>
                                    `).join('')}
                                </div>
                            </div>
                        `).join('')}
                    </div>
                </div>
            </div>
        `;
        
        this.container.innerHTML = html;
    }
    
    /**
     * Render AST with tree visualization
     */
    renderAST(ast, variant) {
        // Use existing ArtifactViewer for JSON display
        const viewer = new ArtifactViewer(this.container, this.apiClient);
        
        // Convert AST to displayable format
        const content = JSON.stringify(ast, null, 2);
        viewer.currentArtifact = {
            path: `ast_${variant}.json`,
            type: 'json',
            content: content
        };
        
        viewer._renderArtifact();
        
        // Add tree visualization toggle
        this.addTreeVisualizationToggle();
    }
    
    /**
     * Render IR with tabbed interface
     */
    renderIR(ir) {
        const html = `
            <div class="ir-viewer">
                <div class="ir-tabs">
                    <button class="ir-tab active" data-section="data">Data Model</button>
                    <button class="ir-tab" data-section="control">Control Flow</button>
                    <button class="ir-tab" data-section="io">I/O Operations</button>
                    <button class="ir-tab" data-section="metadata">Metadata</button>
                </div>
                
                <div class="ir-content">
                    <div class="ir-section active" data-section="data">
                        <h3>Data Structures</h3>
                        ${this.renderDataModel(ir.data_model)}
                    </div>
                    
                    <div class="ir-section" data-section="control">
                        <h3>Control Flow</h3>
                        ${this.renderControlFlow(ir.control_flow)}
                    </div>
                    
                    <div class="ir-section" data-section="io">
                        <h3>I/O Operations</h3>
                        ${this.renderIO(ir.io)}
                    </div>
                    
                    <div class="ir-section" data-section="metadata">
                        <h3>Metadata</h3>
                        <pre>${JSON.stringify(ir.metadata, null, 2)}</pre>
                    </div>
                </div>
            </div>
        `;
        
        this.container.innerHTML = html;
        this.attachIRTabHandlers();
    }
    
    /**
     * Render program summary with markdown
     */
    renderSummary(summary) {
        const html = `
            <div class="summary-viewer">
                <div class="summary-header">
                    <h2>${summary.program_name}</h2>
                    <span class="complexity-badge ${summary.complexity?.level?.toLowerCase()}">
                        ${summary.complexity?.level || 'Unknown'} Complexity
                    </span>
                </div>
                
                <div class="summary-section">
                    <h3>Purpose</h3>
                    <p>${summary.purpose || 'N/A'}</p>
                </div>
                
                <div class="summary-section">
                    <h3>Overview</h3>
                    <div class="markdown-content">
                        ${this.markdownToHTML(summary.overview || '')}
                    </div>
                </div>
                
                <div class="summary-section">
                    <h3>Key Business Logic</h3>
                    <ul>
                        ${(summary.key_business_logic || []).map(logic => `
                            <li>${logic}</li>
                        `).join('')}
                    </ul>
                </div>
                
                <div class="summary-section">
                    <h3>Data Structures</h3>
                    ${this.renderDataStructures(summary.data_structures)}
                </div>
                
                <div class="summary-section">
                    <h3>Control Flow</h3>
                    ${this.renderControlFlowSummary(summary.control_flow)}
                </div>
                
                ${summary.conversion_notes?.length ? `
                    <div class="summary-section">
                        <h3>Conversion Notes</h3>
                        <div class="notes-list">
                            ${summary.conversion_notes.map(note => `
                                <div class="note-item">${note}</div>
                            `).join('')}
                        </div>
                    </div>
                ` : ''}
            </div>
        `;
        
        this.container.innerHTML = html;
    }
    
    /**
     * Render blueprint with architecture diagram
     */
    renderBlueprint(blueprint) {
        const html = `
            <div class="blueprint-viewer">
                <div class="blueprint-header">
                    <h2>Java Architecture Blueprint</h2>
                    <div class="blueprint-meta">
                        <span>Type: ${blueprint.artifact_type}</span>
                        <span>Package: ${blueprint.base_package}</span>
                    </div>
                </div>
                
                <div class="blueprint-sections">
                    <div class="blueprint-section">
                        <h3>Entities (${blueprint.entities?.length || 0})</h3>
                        ${this.renderEntities(blueprint.entities)}
                    </div>
                    
                    <div class="blueprint-section">
                        <h3>Services (${blueprint.services?.length || 0})</h3>
                        ${this.renderServices(blueprint.services)}
                    </div>
                    
                    ${blueprint.repositories?.length ? `
                        <div class="blueprint-section">
                            <h3>Repositories (${blueprint.repositories.length})</h3>
                            ${this.renderRepositories(blueprint.repositories)}
                        </div>
                    ` : ''}
                    
                    ${blueprint.rest_endpoints?.length ? `
                        <div class="blueprint-section">
                            <h3>REST Endpoints (${blueprint.rest_endpoints.length})</h3>
                            ${this.renderRESTEndpoints(blueprint.rest_endpoints)}
                        </div>
                    ` : ''}
                </div>
                
                <div class="blueprint-section">
                    <h3>Project Structure</h3>
                    ${this.renderProjectStructure(blueprint.project_structure)}
                </div>
            </div>
        `;
        
        this.container.innerHTML = html;
    }
    
    /**
     * Render dependency graph with visualization
     */
    renderDependencyGraph(graph, programLevel) {
        const html = `
            <div class="dependency-graph-viewer">
                <div class="graph-controls">
                    <button onclick="this.viewer.layoutGraph('hierarchical')">Hierarchical</button>
                    <button onclick="this.viewer.layoutGraph('force')">Force-Directed</button>
                    <button onclick="this.viewer.exportGraph()">Export Image</button>
                </div>
                <div id="graph-container" class="graph-container"></div>
            </div>
        `;
        
        this.container.innerHTML = html;
        
        // Initialize graph visualization (using D3.js or Cytoscape.js)
        this.initializeGraphVisualization(graph);
    }
    
    // Helper methods...
    renderProgramSelector(programs) {
        // Implementation
    }
    
    renderDataModel(dataModel) {
        // Implementation
    }
    
    renderControlFlow(controlFlow) {
        // Implementation
    }
    
    markdownToHTML(markdown) {
        // Simple markdown to HTML converter
        // Or use a library like marked.js
    }
    
    initializeGraphVisualization(graph) {
        // Use D3.js or Cytoscape.js for graph visualization
    }
}
```

---

### Step 4: Add Styling

Create styles for the analysis UI:

```css
/* Frontend2/styles.css - Add these styles */

/* Analysis Page */
#analysis-page {
    padding: 2rem;
}

.page-header {
    margin-bottom: 2rem;
}

.page-header h1 {
    font-size: 2rem;
    margin-bottom: 0.5rem;
}

/* Project Selector */
.project-selector {
    display: flex;
    gap: 1rem;
    margin-bottom: 2rem;
    padding: 1rem;
    background: #f5f5f5;
    border-radius: 8px;
}

.project-selector select {
    flex: 1;
    padding: 0.5rem;
    border: 1px solid #ddd;
    border-radius: 4px;
}

/* Artifact Tabs */
.artifact-nav {
    border-bottom: 2px solid #e0e0e0;
    margin-bottom: 2rem;
}

.artifact-tabs {
    display: flex;
    gap: 0.5rem;
}

.artifact-tabs .tab {
    padding: 0.75rem 1.5rem;
    border: none;
    background: transparent;
    cursor: pointer;
    border-bottom: 3px solid transparent;
    transition: all 0.2s;
}

.artifact-tabs .tab:hover {
    background: #f5f5f5;
}

.artifact-tabs .tab.active {
    border-bottom-color: #3b82f6;
    color: #3b82f6;
    font-weight: 600;
}

/* Artifact Display */
.artifact-display {
    min-height: 400px;
    padding: 1rem;
    background: white;
    border-radius: 8px;
    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
}

/* Overview Stats */
.stats-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 1rem;
    margin-bottom: 2rem;
}

.stat-card {
    padding: 1.5rem;
    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    color: white;
    border-radius: 8px;
    text-align: center;
}

.stat-value {
    font-size: 2.5rem;
    font-weight: bold;
    margin-bottom: 0.5rem;
}

.stat-label {
    font-size: 0.9rem;
    opacity: 0.9;
}

/* IR Viewer */
.ir-viewer {
    display: flex;
    flex-direction: column;
    height: 100%;
}

.ir-tabs {
    display: flex;
    gap: 0.5rem;
    border-bottom: 2px solid #e0e0e0;
    margin-bottom: 1rem;
}

.ir-tab {
    padding: 0.75rem 1.5rem;
    border: none;
    background: transparent;
    cursor: pointer;
    border-bottom: 3px solid transparent;
}

.ir-tab.active {
    border-bottom-color: #3b82f6;
    color: #3b82f6;
    font-weight: 600;
}

.ir-content {
    flex: 1;
    overflow-y: auto;
}

.ir-section {
    display: none;
}

.ir-section.active {
    display: block;
}

/* Summary Viewer */
.summary-viewer {
    max-width: 900px;
}

.summary-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 2rem;
    padding-bottom: 1rem;
    border-bottom: 2px solid #e0e0e0;
}

.complexity-badge {
    padding: 0.5rem 1rem;
    border-radius: 20px;
    font-size: 0.9rem;
    font-weight: 600;
}

.complexity-badge.low {
    background: #d1fae5;
    color: #065f46;
}

.complexity-badge.medium {
    background: #fef3c7;
    color: #92400e;
}

.complexity-badge.high {
    background: #fee2e2;
    color: #991b1b;
}

.summary-section {
    margin-bottom: 2rem;
}

.summary-section h3 {
    color: #1f2937;
    margin-bottom: 1rem;
}

/* Blueprint Viewer */
.blueprint-viewer {
    max-width: 1200px;
}

.blueprint-header {
    margin-bottom: 2rem;
    padding-bottom: 1rem;
    border-bottom: 2px solid #e0e0e0;
}

.blueprint-meta {
    display: flex;
    gap: 1rem;
    margin-top: 0.5rem;
    color: #6b7280;
    font-size: 0.9rem;
}

.blueprint-sections {
    display: grid;
    gap: 2rem;
}

.blueprint-section {
    padding: 1.5rem;
    background: #f9fafb;
    border-radius: 8px;
}

/* Dependency Graph */
.dependency-graph-viewer {
    height: 600px;
    display: flex;
    flex-direction: column;
}

.graph-controls {
    display: flex;
    gap: 0.5rem;
    margin-bottom: 1rem;
}

.graph-container {
    flex: 1;
    border: 1px solid #e0e0e0;
    border-radius: 8px;
    background: white;
}
```

---

### Step 5: Integrate with Main App

Update `app.js` to include analysis functionality:

```javascript
// Frontend2/app.js

// Add navigation to analysis page
function showAnalysisPage() {
    hideAllPages();
    document.getElementById('analysis-page').classList.add('active');
    
    // Initialize analysis viewer
    const container = document.getElementById('artifact-display');
    const analysisViewer = new AnalysisViewer(container, getApiClient());
    
    // Load projects
    loadProjectsForAnalysis();
}

// Load projects for analysis dropdown
async function loadProjectsForAnalysis() {
    try {
        const apiClient = getApiClient();
        const projects = await apiClient.getProjects();
        
        const select = document.getElementById('analysis-project-select');
        select.innerHTML = '<option>Select a project...</option>';
        
        projects.forEach(project => {
            const option = document.createElement('option');
            option.value = project.id;
            option.textContent = project.name;
            select.appendChild(option);
        });
    } catch (error) {
        console.error('Failed to load projects:', error);
    }
}

// Load analysis artifacts
async function loadAnalysisArtifacts() {
    const select = document.getElementById('analysis-project-select');
    const projectId = select.value;
    
    if (!projectId) {
        showToast('Please select a project', 'error');
        return;
    }
    
    const container = document.getElementById('artifact-display');
    const analysisViewer = new AnalysisViewer(container, getApiClient());
    
    await analysisViewer.initialize(projectId);
}

// Tab switching
document.addEventListener('DOMContentLoaded', () => {
    const tabs = document.querySelectorAll('.artifact-tabs .tab');
    tabs.forEach(tab => {
        tab.addEventListener('click', () => {
            // Remove active class from all tabs
            tabs.forEach(t => t.classList.remove('active'));
            // Add active class to clicked tab
            tab.classList.add('active');
            
            // Load corresponding artifact
            const artifactType = tab.dataset.artifact;
            loadArtifactByType(artifactType);
        });
    });
});

async function loadArtifactByType(type) {
    const select = document.getElementById('analysis-project-select');
    const projectId = select.value;
    
    if (!projectId) {
        return;
    }
    
    const container = document.getElementById('artifact-display');
    const analysisViewer = new AnalysisViewer(container, getApiClient());
    analysisViewer.currentProjectId = projectId;
    
    switch (type) {
        case 'overview':
            await analysisViewer.loadOverview();
            break;
        case 'ast':
            await analysisViewer.loadAST();
            break;
        case 'ir':
            await analysisViewer.loadIR();
            break;
        case 'summary':
            await analysisViewer.loadSummary();
            break;
        case 'blueprint':
            await analysisViewer.loadBlueprint();
            break;
        case 'dependencies':
            await analysisViewer.loadDependencies();
            break;
        case 'unified':
            await analysisViewer.loadUnified();
            break;
    }
}
```

---

## Backend API Endpoints Needed

You'll need to add these endpoints to your FastAPI backend:

```python
# backend_engine_cbl_java/api/routers/cobol_analysis.py

@router.get("/{project_id}/analysis/programs")
async def get_analyzed_programs(project_id: str):
    """Get list of programs that have been analyzed"""
    # Scan analysis directory for batch_* folders
    # Return list of program names

@router.get("/{project_id}/analysis/{program_name}/ast/{variant}")
async def get_program_ast(project_id: str, program_name: str, variant: str):
    """Get AST for a specific program"""
    # Load AST file from analysis/analysis/batch_{program}/ast/{program}_ast_{variant}.json

@router.get("/{project_id}/analysis/{program_name}/ir")
async def get_program_ir(project_id: str, program_name: str):
    """Get IR for a specific program"""
    # Load IR.json from analysis/analysis/batch_{program}/ir/IR.json

@router.get("/{project_id}/analysis/{program_name}/summary")
async def get_program_summary(project_id: str, program_name: str):
    """Get program summary"""
    # Load summary from analysis/analysis/batch_{program}/summary/{program}_program_summary.json

@router.get("/{project_id}/analysis/{program_name}/blueprint")
async def get_program_blueprint(project_id: str, program_name: str):
    """Get blueprint for a specific program"""
    # Load blueprint.json from analysis/analysis/batch_{program}/summary/blueprint.json

@router.get("/{project_id}/analysis/dependencies")
async def get_project_dependencies(project_id: str):
    """Get project-level dependency graph"""
    # Load project_dependency_graph.json

@router.get("/{project_id}/analysis/{program_name}/dependencies")
async def get_program_dependencies(project_id: str, program_name: str):
    """Get program-level dependency graph"""
    # Load dependency_graph.json from ir/ folder

@router.get("/{project_id}/analysis/unified/architecture")
async def get_unified_architecture(project_id: str):
    """Get unified architecture"""
    # Load unified_architecture.json

@router.get("/{project_id}/analysis/statistics")
async def get_analysis_statistics(project_id: str):
    """Get analysis statistics"""
    # Calculate stats from analysis artifacts
```

---

## Example Usage Flow

1. **User uploads COBOL files** → Creates project
2. **User starts analysis** → Backend runs analysis engine
3. **Analysis completes** → Artifacts saved to `output/{project}/analysis/`
4. **User navigates to Analysis page** → Selects project
5. **UI loads overview** → Shows statistics and modules
6. **User selects program** → Chooses from dropdown
7. **User clicks "IR" tab** → Loads and displays IR.json
8. **User explores artifacts** → Can switch between AST, Summary, Blueprint, etc.
9. **User reviews dependencies** → Views graph visualization
10. **User proceeds to conversion** → When ready, starts conversion engine

---

## Next Steps

1. ✅ **Create Analysis Page HTML** - Add to `index.html`
2. ✅ **Extend API Client** - Add analysis methods to `api.js`
3. ✅ **Create AnalysisViewer Component** - New component file
4. ✅ **Add Styling** - CSS for analysis UI
5. ✅ **Integrate with App** - Wire up navigation and event handlers
6. ⏳ **Add Backend Endpoints** - Implement API routes for artifact access
7. ⏳ **Add Graph Visualization** - Integrate D3.js or Cytoscape.js
8. ⏳ **Add Search/Filter** - Enhance artifact browsing
9. ⏳ **Add Export Features** - Download artifacts as JSON/PDF
10. ⏳ **Add Comparison View** - Compare different analysis runs

---

## Additional Features to Consider

### 1. Artifact Comparison
- Compare AST variants (original vs transformed)
- Compare IR across different analysis runs
- Diff view for changes

### 2. Search & Filter
- Search across all artifacts
- Filter by artifact type
- Filter by program name
- Filter by complexity level

### 3. Export & Share
- Export artifacts as JSON
- Generate PDF reports
- Share analysis links
- Export dependency graphs as images

### 4. Validation & Quality Checks
- Show validation results
- Highlight potential issues
- Show accuracy metrics
- Display warnings/errors

### 5. Interactive Visualizations
- AST tree viewer (collapsible)
- Control flow diagram
- Data structure hierarchy
- SQL statement highlighting

---

## Summary

The shift to a two-stage pipeline (Analysis + Conversion) enables:

1. **Better Visibility**: Rich artifacts for inspection
2. **Separation of Concerns**: Analysis independent of conversion
3. **Reusability**: Analysis artifacts can drive multiple conversions
4. **Debugging**: Inspect analysis before committing to conversion
5. **Iteration**: Refine analysis without re-running conversion

The Analysis-Only UI provides a dedicated interface for exploring these artifacts, making the analysis process transparent and actionable.
