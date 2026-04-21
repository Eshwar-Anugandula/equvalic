# SQL Analysis UI - Requirements & Implementation Plan

## 📋 Overview

This document outlines the requirements and implementation plan for displaying SQL analysis data in the frontend, including:
- SQL commands breakdown by file
- Table usage analysis
- Data flow visualization
- SQL statement details
- Interactive visualizations (mind map, tree, dependency graph)

---

## 🎯 User Requirements (From User Request)

### Primary Requirements
1. **Show SQL commands by file** - Display all SQL statements found in each COBOL program
2. **Table usage visualization** - Show which tables are accessed by which programs
3. **Interactive visualizations** - Mind map, tree view, or dependency graph
4. **Variable registry integration** - Connect SQL analysis with existing variable registry
5. **Requirements gathering support** - Help users understand database complexity for migration planning

### Improved Requirements
Based on the enhanced backend script capabilities, we should display:

1. **SQL Command Breakdown**
   - Count and percentage of each SQL command type
   - Visual bars for frequency
   - Categorization (DML, TCL, Cursor, Connection, DDL, Other)

2. **Table Usage Analysis**
   - Which programs access which tables
   - Operations performed (SELECT, INSERT, UPDATE, DELETE)
   - Read-only vs Write-only vs Read-Write tables

3. **Per-Program SQL Summary**
   - SQL statement count per program
   - Commands used
   - Tables accessed
   - Host variables used

4. **Data Flow Insights**
   - Transaction management patterns (COMMIT/ROLLBACK)
   - Cursor usage patterns
   - Database connection patterns

5. **Recommendations**
   - Migration complexity assessment
   - Database modernization suggestions
   - Performance optimization opportunities

---

## 📊 Data Structure (From Backend)

### IR.json Structure (Per Program)
```json
{
  "program_name": "DISCOUNT-FINAL",
  "metadata": {
    "sql_statements": {
      "count": 13,
      "enriched_count": 10,
      "types": ["INSERT", "DELETE", "SELECT", "COMMIT", "ROLLBACK", ...],
      "tables": ["DAILY_DISCOUNTS", "CUSTOMER_MASTER", "DAILY_SALES"]
    }
  },
  "control_flow": {
    "paragraphs": [
      {
        "name": "2200-DECLARE-CURSOR",
        "statements": [
          {
            "stype": "SQL",
            "data": {
              "sql_type": "DECLARE",
              "original_sql": "DECLARE C1 CURSOR FOR SELECT...",
              "parsed_sql": {
                "operation": "DECLARE",
                "host_variables": [":HCUSTID", ":HNAME", ":HSALES"],
                "tables": ["CUSTOMER_MASTER", "DAILY_SALES"],
                "columns": ["CUSTOMER_ID", "CUSTOMER_NAME"]
              },
              "line": 129,
              "conversion_hint": "cursor_to_stream"
            }
          }
        ]
      }
    ]
  }
}
```

### Classification Report Structure (Project Level)
```json
{
  "project_name": "discount_test",
  "total_programs": 1,
  "programs": [
    {
      "program_name": "DISCOUNT-FINAL",
      "classification": {
        "execution_environment": ["Batch"],
        "data_access": ["DB2"],
        "functional_role": "Main Programs",
        "programming_model": "Legacy/Unstructured COBOL",
        "hybrid": ["Batch-DB2"]
      },
      "sql_metadata": {
        "count": 13,
        "types": [...],
        "tables": [...]
      }
    }
  ]
}
```

---

## 🎨 UI Components to Build

### 1. SQL Analysis Dashboard (New Page)

**Location**: New page accessible from Code Wiki dashboard

**Layout**:
```
┌─────────────────────────────────────────────────────────────┐
│  SQL Analysis Dashboard                                      │
│  Project: discount_test                                      │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐          │
│  │ 13 SQL  │ │ 3 Tables│ │ 1 DB2   │ │ 5 Types │          │
│  │ Stmts   │ │ Accessed│ │ Programs│ │ DML/TCL │          │
│  └─────────┘ └─────────┘ └─────────┘ └─────────┘          │
├─────────────────────────────────────────────────────────────┤
│  Tabs: [Overview] [By Program] [By Table] [Commands] [Flow]│
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  Content Area (changes based on tab)                         │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

### 2. SQL Commands Breakdown View

**Visual Design**:
```
SQL Command Breakdown
─────────────────────────────────────────────────────────────
Data Manipulation (DML):
  INSERT          :   1 (  7.7%) ███
  DELETE          :   1 (  7.7%) ███
  SELECT          :   1 (  7.7%) ███

Transaction Control:
  COMMIT          :   1 (  7.7%) ███
  ROLLBACK        :   1 (  7.7%) ███

Cursor Operations:
  DECLARE         :   1 (  7.7%) ███
  OPEN            :   1 (  7.7%) ███
  FETCH           :   1 (  7.7%) ███
  CLOSE           :   1 (  7.7%) ███
```

### 3. Table Usage Mind Map

**Visualization**: Interactive mind map showing:
- Center node: Database
- First level: Tables
- Second level: Programs accessing each table
- Third level: Operations (SELECT, INSERT, UPDATE, DELETE)

**Example**:
```
                    ┌─────────────┐
                    │  Database   │
                    └──────┬──────┘
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
   ┌────▼────┐      ┌─────▼─────┐     ┌─────▼─────┐
   │ DAILY_  │      │ CUSTOMER_ │     │  DAILY_   │
   │DISCOUNTS│      │  MASTER   │     │  SALES    │
   └────┬────┘      └─────┬─────┘     └─────┬─────┘
        │                 │                  │
   ┌────▼────┐       ┌────▼────┐       ┌────▼────┐
   │DISCOUNT-│       │DISCOUNT-│       │DISCOUNT-│
   │ FINAL   │       │ FINAL   │       │ FINAL   │
   └────┬────┘       └────┬────┘       └────┬────┘
        │                 │                  │
   ┌────▼────┐       ┌────▼────┐       ┌────▼────┐
   │INSERT(1)│       │SELECT(1)│       │SELECT(1)│
   │DELETE(1)│       │         │       │ (JOIN)  │
   └─────────┘       └─────────┘       └─────────┘
```

### 4. SQL by Program Tree View

**Visualization**: Collapsible tree showing:
```
📁 Project: discount_test
  └─ 📄 DISCOUNT-FINAL.cbl
      ├─ 📊 SQL Summary
      │   ├─ Total Statements: 13
      │   ├─ Tables: 3
      │   └─ Commands: 13 types
      ├─ 📝 SQL Statements
      │   ├─ 🔗 CONNECT (Line 45)
      │   │   └─ Host Variables: :USERNAME, :PASSWD, :DBNAME
      │   ├─ 🗑️ DELETE (Line 89)
      │   │   ├─ Table: DAILY_DISCOUNTS
      │   │   └─ WHERE: BUSINESS_DATE = CURRENT_DATE
      │   ├─ 📋 DECLARE CURSOR (Line 129)
      │   │   ├─ Tables: CUSTOMER_MASTER, DAILY_SALES
      │   │   ├─ Join Type: LEFT JOIN
      │   │   └─ Host Variables: :HCUSTID, :HNAME, :HSALES
      │   ├─ ➕ INSERT (Line 189)
      │   │   ├─ Table: DAILY_DISCOUNTS
      │   │   └─ Host Variables: :HCUSTID, :HSALES, :WRATE, :WAMT
      │   └─ ✅ COMMIT (Line 210)
      └─ 📊 Tables Accessed
          ├─ DAILY_DISCOUNTS (INSERT, DELETE)
          ├─ CUSTOMER_MASTER (SELECT)
          └─ DAILY_SALES (SELECT via JOIN)
```

### 5. Table Dependency Graph

**Visualization**: Interactive graph showing:
- Nodes: Programs and Tables
- Edges: Access relationships (colored by operation type)
- Filters: By operation type, by program, by table

**Example**:
```
   ┌──────────────┐
   │ DISCOUNT-    │
   │   FINAL      │
   └───┬──┬───┬───┘
       │  │   │
   READ│  │   │WRITE
       │  │   │
       ▼  ▼   ▼
   ┌───────┐ ┌───────┐ ┌───────┐
   │DAILY_ │ │CUSTOM │ │DAILY_ │
   │SALES  │ │MASTER │ │DISCNT │
   └───────┘ └───────┘ └───────┘
```

### 6. Data Flow Insights Panel

**Visual Design**:
```
┌─────────────────────────────────────────────────────────────┐
│  Data Flow Insights                                          │
├─────────────────────────────────────────────────────────────┤
│  📖 Read-Only Tables (1)                                     │
│     • DAILY_SALES                                            │
│     → Only queried via SELECT in JOIN                        │
├─────────────────────────────────────────────────────────────┤
│  ✏️  Write-Only Tables (0)                                   │
│     None                                                     │
├─────────────────────────────────────────────────────────────┤
│  🔄 Read-Write Tables (2)                                    │
│     • DAILY_DISCOUNTS (INSERT, DELETE)                       │
│     • CUSTOMER_MASTER (SELECT, INSERT)                       │
│     → These tables are both queried and modified             │
├─────────────────────────────────────────────────────────────┤
│  💾 Transaction Management                                   │
│     ✅ COMMIT statements found (1)                           │
│     ↩️  ROLLBACK statements found (1)                        │
│     → Programs use explicit transaction control              │
├─────────────────────────────────────────────────────────────┤
│  🔍 Cursor Usage                                             │
│     DECLARE: 1 | OPEN: 1 | FETCH: 1 | CLOSE: 1              │
│     → Programs use cursor-based data processing              │
│     → Consider converting to result set processing           │
└─────────────────────────────────────────────────────────────┘
```

---

## 🔧 Implementation Plan

### Phase 1: Backend API Endpoints (REQUIRED)

**New endpoints needed in `main.py`**:

```python
# Get SQL analysis for a project
@router.get("/api/v1/cobol/{project_id}/analysis/sql")
async def get_sql_analysis(project_id: str):
    """
    Returns aggregated SQL analysis across all programs
    """
    pass

# Get SQL analysis for a specific program
@router.get("/api/v1/cobol/{project_id}/analysis/sql/{program_name}")
async def get_program_sql_analysis(project_id: str, program_name: str):
    """
    Returns detailed SQL analysis for a specific program
    """
    pass

# Get table usage analysis
@router.get("/api/v1/cobol/{project_id}/analysis/tables")
async def get_table_usage_analysis(project_id: str):
    """
    Returns table usage analysis (which programs access which tables)
    """
    pass

# Get SQL command breakdown
@router.get("/api/v1/cobol/{project_id}/analysis/sql/commands")
async def get_sql_command_breakdown(project_id: str):
    """
    Returns SQL command breakdown with counts and percentages
    """
    pass
```

**Implementation**: Create a new service `SQLAnalysisService` that:
1. Reads all IR.json files for a project
2. Aggregates SQL metadata
3. Calculates statistics
4. Returns structured data for frontend

### Phase 2: Frontend API Client Methods

**Add to `Frontend2/api.js`**:

```javascript
/**
 * Get SQL analysis for a project
 */
async getSQLAnalysis(projectId) {
    return await this.request(`/api/v1/cobol/${projectId}/analysis/sql`);
}

/**
 * Get SQL analysis for a specific program
 */
async getProgramSQLAnalysis(projectId, programName) {
    return await this.request(`/api/v1/cobol/${projectId}/analysis/sql/${programName}`);
}

/**
 * Get table usage analysis
 */
async getTableUsageAnalysis(projectId) {
    return await this.request(`/api/v1/cobol/${projectId}/analysis/tables`);
}

/**
 * Get SQL command breakdown
 */
async getSQLCommandBreakdown(projectId) {
    return await this.request(`/api/v1/cobol/${projectId}/analysis/sql/commands`);
}
```

### Phase 3: SQL Analysis Dashboard Component

**Create `Frontend2/components/analysis/SQLAnalysisDashboard.js`**:

```javascript
class SQLAnalysisDashboard {
    constructor(containerElement, apiClient, projectId) {
        this.container = containerElement;
        this.apiClient = apiClient;
        this.projectId = projectId;
        this.currentView = 'overview';
        this.sqlData = null;
        this.tableData = null;
        this.commandData = null;
    }
    
    async initialize() {
        // Load all SQL analysis data
        await this.loadData();
        // Render dashboard
        this.render();
    }
    
    async loadData() {
        try {
            [this.sqlData, this.tableData, this.commandData] = await Promise.all([
                this.apiClient.getSQLAnalysis(this.projectId),
                this.apiClient.getTableUsageAnalysis(this.projectId),
                this.apiClient.getSQLCommandBreakdown(this.projectId)
            ]);
        } catch (error) {
            console.error('Failed to load SQL analysis data:', error);
            throw error;
        }
    }
    
    render() {
        this.container.innerHTML = `
            <div class="sql-analysis-dashboard">
                ${this.renderHeader()}
                ${this.renderStats()}
                ${this.renderTabs()}
                ${this.renderContent()}
            </div>
        `;
        
        this.attachEventListeners();
    }
    
    renderHeader() {
        return `
            <div class="dashboard-header">
                <h1>SQL Analysis Dashboard</h1>
                <p>Project: ${this.sqlData.project_name}</p>
            </div>
        `;
    }
    
    renderStats() {
        return `
            <div class="stats-grid">
                <div class="stat-card">
                    <div class="stat-value">${this.sqlData.total_sql_statements}</div>
                    <div class="stat-label">SQL Statements</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">${this.tableData.total_tables}</div>
                    <div class="stat-label">Tables Accessed</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">${this.sqlData.programs_with_sql}</div>
                    <div class="stat-label">Programs with SQL</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">${this.commandData.unique_command_types}</div>
                    <div class="stat-label">Command Types</div>
                </div>
            </div>
        `;
    }
    
    renderTabs() {
        const tabs = [
            { id: 'overview', label: 'Overview', icon: '📊' },
            { id: 'by-program', label: 'By Program', icon: '📄' },
            { id: 'by-table', label: 'By Table', icon: '🗄️' },
            { id: 'commands', label: 'Commands', icon: '⚡' },
            { id: 'flow', label: 'Data Flow', icon: '🔄' },
            { id: 'mindmap', label: 'Mind Map', icon: '🧠' }
        ];
        
        return `
            <div class="sql-tabs">
                ${tabs.map(tab => `
                    <button class="sql-tab ${tab.id === this.currentView ? 'active' : ''}" 
                            data-view="${tab.id}">
                        <span class="tab-icon">${tab.icon}</span>
                        <span class="tab-label">${tab.label}</span>
                    </button>
                `).join('')}
            </div>
        `;
    }
    
    renderContent() {
        switch (this.currentView) {
            case 'overview':
                return this.renderOverview();
            case 'by-program':
                return this.renderByProgram();
            case 'by-table':
                return this.renderByTable();
            case 'commands':
                return this.renderCommands();
            case 'flow':
                return this.renderDataFlow();
            case 'mindmap':
                return this.renderMindMap();
            default:
                return '<div>Unknown view</div>';
        }
    }
    
    renderOverview() {
        // Implementation
    }
    
    renderByProgram() {
        // Tree view of programs with SQL statements
    }
    
    renderByTable() {
        // Table-centric view showing which programs access each table
    }
    
    renderCommands() {
        // SQL command breakdown with visual bars
    }
    
    renderDataFlow() {
        // Data flow insights panel
    }
    
    renderMindMap() {
        // Interactive mind map visualization
    }
    
    attachEventListeners() {
        // Tab switching
        this.container.querySelectorAll('.sql-tab').forEach(tab => {
            tab.addEventListener('click', (e) => {
                this.currentView = e.currentTarget.dataset.view;
                this.render();
            });
        });
    }
}
```

### Phase 4: Integration with Existing Dashboard

**Modify `Frontend2/index.html`** to add SQL Analysis button:

```html
<!-- In the analytics-dash-page section -->
<div class="dashboard-actions">
    <button class="action-button" onclick="showSQLAnalysis()">
        <span class="button-icon">🗄️</span>
        <span class="button-label">SQL Analysis</span>
    </button>
    <!-- Other buttons -->
</div>
```

**Add to `Frontend2/app.js`**:

```javascript
async function showSQLAnalysis() {
    if (!currentProjectId) {
        showToast('No project loaded', 'error');
        return;
    }
    
    showPage('sql-analysis-page');
    
    // Initialize SQL Analysis Dashboard
    const container = document.getElementById('sql-analysis-container');
    const apiClient = getApiClient();
    
    const dashboard = new SQLAnalysisDashboard(container, apiClient, currentProjectId);
    await dashboard.initialize();
}
```

### Phase 5: Mind Map Visualization

**Use D3.js for interactive mind map**:

```javascript
class SQLMindMapVisualization {
    constructor(containerElement, data) {
        this.container = containerElement;
        this.data = data;
        this.svg = null;
        this.simulation = null;
    }
    
    render() {
        // Create SVG
        this.svg = d3.select(this.container)
            .append('svg')
            .attr('width', '100%')
            .attr('height', '600px');
        
        // Prepare data for D3
        const nodes = this.prepareNodes();
        const links = this.prepareLinks();
        
        // Create force simulation
        this.simulation = d3.forceSimulation(nodes)
            .force('link', d3.forceLink(links).id(d => d.id))
            .force('charge', d3.forceManyBody().strength(-300))
            .force('center', d3.forceCenter(width / 2, height / 2));
        
        // Render nodes and links
        this.renderLinks(links);
        this.renderNodes(nodes);
        
        // Start simulation
        this.simulation.on('tick', () => this.tick());
    }
    
    prepareNodes() {
        const nodes = [];
        
        // Center node: Database
        nodes.push({
            id: 'database',
            label: 'Database',
            type: 'database',
            level: 0
        });
        
        // Level 1: Tables
        this.data.tables.forEach(table => {
            nodes.push({
                id: `table-${table.name}`,
                label: table.name,
                type: 'table',
                level: 1,
                metadata: table
            });
        });
        
        // Level 2: Programs
        this.data.programs.forEach(program => {
            nodes.push({
                id: `program-${program.name}`,
                label: program.name,
                type: 'program',
                level: 2,
                metadata: program
            });
        });
        
        // Level 3: Operations
        // ... add operation nodes
        
        return nodes;
    }
    
    prepareLinks() {
        const links = [];
        
        // Connect database to tables
        this.data.tables.forEach(table => {
            links.push({
                source: 'database',
                target: `table-${table.name}`,
                type: 'contains'
            });
        });
        
        // Connect tables to programs
        this.data.table_usage.forEach(usage => {
            links.push({
                source: `table-${usage.table}`,
                target: `program-${usage.program}`,
                type: 'accessed_by'
            });
        });
        
        return links;
    }
    
    renderNodes(nodes) {
        const node = this.svg.selectAll('.node')
            .data(nodes)
            .enter()
            .append('g')
            .attr('class', 'node')
            .call(d3.drag()
                .on('start', (event, d) => this.dragStarted(event, d))
                .on('drag', (event, d) => this.dragged(event, d))
                .on('end', (event, d) => this.dragEnded(event, d)));
        
        // Add circles
        node.append('circle')
            .attr('r', d => this.getNodeRadius(d))
            .attr('fill', d => this.getNodeColor(d));
        
        // Add labels
        node.append('text')
            .text(d => d.label)
            .attr('text-anchor', 'middle')
            .attr('dy', '.35em');
        
        return node;
    }
    
    renderLinks(links) {
        const link = this.svg.selectAll('.link')
            .data(links)
            .enter()
            .append('line')
            .attr('class', 'link')
            .attr('stroke', d => this.getLinkColor(d))
            .attr('stroke-width', 2);
        
        return link;
    }
    
    getNodeRadius(node) {
        switch (node.type) {
            case 'database': return 40;
            case 'table': return 30;
            case 'program': return 25;
            case 'operation': return 20;
            default: return 20;
        }
    }
    
    getNodeColor(node) {
        switch (node.type) {
            case 'database': return '#3B82F6';
            case 'table': return '#10B981';
            case 'program': return '#F59E0B';
            case 'operation': return '#8B5CF6';
            default: return '#6B7280';
        }
    }
    
    getLinkColor(link) {
        switch (link.type) {
            case 'contains': return '#3B82F6';
            case 'accessed_by': return '#10B981';
            case 'performs': return '#F59E0B';
            default: return '#6B7280';
        }
    }
    
    tick() {
        this.svg.selectAll('.link')
            .attr('x1', d => d.source.x)
            .attr('y1', d => d.source.y)
            .attr('x2', d => d.target.x)
            .attr('y2', d => d.target.y);
        
        this.svg.selectAll('.node')
            .attr('transform', d => `translate(${d.x},${d.y})`);
    }
    
    dragStarted(event, d) {
        if (!event.active) this.simulation.alphaTarget(0.3).restart();
        d.fx = d.x;
        d.fy = d.y;
    }
    
    dragged(event, d) {
        d.fx = event.x;
        d.fy = event.y;
    }
    
    dragEnded(event, d) {
        if (!event.active) this.simulation.alphaTarget(0);
        d.fx = null;
        d.fy = null;
    }
}
```

---

## 📝 Summary

### What Needs to Be Built

1. **Backend**:
   - SQL Analysis Service (aggregates SQL data from IR files)
   - 4 new API endpoints for SQL analysis
   - Table usage analysis logic
   - SQL command breakdown logic

2. **Frontend**:
   - SQL Analysis Dashboard page
   - SQL Analysis Dashboard component
   - Mind Map visualization component
   - Tree view for SQL by program
   - Table dependency graph visualization
   - Data flow insights panel
   - Integration with existing dashboard

3. **Styling**:
   - CSS for SQL analysis components
   - Responsive design for visualizations
   - Color schemes for different SQL command types

### Estimated Effort

- Backend API: 4-6 hours
- Frontend Components: 8-12 hours
- Visualizations: 6-8 hours
- Testing & Integration: 4-6 hours
- **Total**: 22-32 hours

### Priority Order

1. **Phase 1**: Backend API endpoints (CRITICAL - needed for everything else)
2. **Phase 2**: Frontend API client methods
3. **Phase 3**: Basic SQL Analysis Dashboard (overview + stats)
4. **Phase 4**: By Program tree view (most requested)
5. **Phase 5**: By Table view
6. **Phase 6**: SQL Commands breakdown
7. **Phase 7**: Mind Map visualization
8. **Phase 8**: Data Flow insights

---

## 🚀 Next Steps

1. **Review this requirements document** with the team
2. **Prioritize features** based on user needs
3. **Start with Phase 1** (Backend API endpoints)
4. **Iterate** based on user feedback

---

**Last Updated**: February 1, 2026  
**Status**: Requirements defined, awaiting implementation
