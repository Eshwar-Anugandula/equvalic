# Dependency Graph Visualization - Design Document

## Current Issue
- Single file projects show only one dot/node
- No meaningful visualization when there are no dependencies
- Need better presentation logic for all scenarios

## Design Principles

### 1. **Adaptive Visualization Based on Graph Complexity**

#### Scenario A: Single Node (No Dependencies)
**Current Problem**: Shows just one dot, not informative

**Design Solution**:
```
┌─────────────────────────────────────────────────────────┐
│  PROJECT DEPENDENCY GRAPH                               │
│  ─────────────────────────────────────────────────────  │
│                                                          │
│  📊 Graph Statistics                                     │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  │
│  │ Programs: 1  │  │ Dependencies:│  │ Copybooks:   │  │
│  │              │  │ 0            │  │ 0            │  │
│  └──────────────┘  └──────────────┘  └──────────────┘  │
│                                                          │
│  ┌──────────────────────────────────────────────────┐  │
│  │                                                   │  │
│  │         ┌─────────────────────┐                  │  │
│  │         │  DISCOUNT-FINAL      │                  │  │
│  │         │  (COBOL Program)      │                  │  │
│  │         │                      │                  │  │
│  │         │  📄 Standalone       │                  │  │
│  │         │  No dependencies     │                  │  │
│  │         └─────────────────────┘                  │  │
│  │                                                   │  │
│  │  [Click to view program details]                  │  │
│  └──────────────────────────────────────────────────┘  │
│                                                          │
│  ℹ️  This is a standalone program with no dependencies  │
└─────────────────────────────────────────────────────────┘
```

**Features**:
- Large, prominent node card (not just a dot)
- Statistics panel showing graph metrics
- Clear indication it's standalone
- Clickable to show program details
- Informative message explaining the graph state

---

#### Scenario B: Small Graph (2-5 nodes)
**Design Solution**:
```
┌─────────────────────────────────────────────────────────┐
│  PROJECT DEPENDENCY GRAPH                               │
│  ─────────────────────────────────────────────────────  │
│                                                          │
│  📊 3 Programs | 2 Dependencies                         │
│                                                          │
│  ┌──────────────────────────────────────────────────┐  │
│  │                                                   │  │
│  │    ┌──────────┐         ┌──────────┐            │  │
│  │    │ PROGRAM-A│─────────▶│ PROGRAM-B│            │  │
│  │    └──────────┘         └──────────┘            │  │
│  │         │                                        │  │
│  │         │                                        │  │
│  │         ▼                                        │  │
│  │    ┌──────────┐                                  │  │
│  │    │ PROGRAM-C│                                  │  │
│  │    └──────────┘                                  │  │
│  │                                                   │  │
│  └──────────────────────────────────────────────────┘  │
│                                                          │
│  [Hierarchical Layout] [Force-Directed] [Export]        │
└─────────────────────────────────────────────────────────┘
```

**Features**:
- Clear node labels
- Visible edges with arrows
- Interactive nodes (hover/click)
- Layout options
- Zoom controls for small graphs

---

#### Scenario C: Medium Graph (6-20 nodes)
**Design Solution**:
```
┌─────────────────────────────────────────────────────────┐
│  PROJECT DEPENDENCY GRAPH                               │
│  ─────────────────────────────────────────────────────  │
│                                                          │
│  [🔍 Search] [Filter: All | Programs | Copybooks | JCL] │
│                                                          │
│  ┌──────────────────────────────────────────────────┐  │
│  │  [Zoom: ─────●─────] [Pan] [Reset View]         │  │
│  │                                                   │  │
│  │  [Graph visualization with clustering]            │  │
│  │  - Nodes grouped by type/functionality           │  │
│  │  - Color-coded by category                       │  │
│  │  - Interactive zoom and pan                      │  │
│  │                                                   │  │
│  └──────────────────────────────────────────────────┘  │
│                                                          │
│  Legend: ● Programs  ● Copybooks  ● JCL                 │
└─────────────────────────────────────────────────────────┘
```

**Features**:
- Search and filter capabilities
- Zoom and pan controls
- Clustering/grouping of related nodes
- Minimap for navigation
- Node details on hover

---

#### Scenario D: Large Graph (20+ nodes)
**Design Solution**:
```
┌─────────────────────────────────────────────────────────┐
│  PROJECT DEPENDENCY GRAPH                               │
│  ─────────────────────────────────────────────────────  │
│                                                          │
│  [🔍 Search] [Filter] [Layout: Hierarchical | Force]    │
│                                                          │
│  ┌──────────────────┐  ┌───────────────────────────┐  │
│  │                  │  │                           │  │
│  │  Main Graph      │  │  Minimap                  │  │
│  │  (Zoomable)      │  │  (Overview)               │  │
│  │                  │  │                           │  │
│  │                  │  │                           │  │
│  └──────────────────┘  └───────────────────────────┘  │
│                                                          │
│  [Show: All | Only Programs | Only Dependencies]        │
│  [Export: PNG | SVG | JSON]                             │
└─────────────────────────────────────────────────────────┘
```

**Features**:
- Minimap for overview
- Advanced filtering
- Performance optimizations (virtual rendering)
- Export options
- Breadcrumb navigation

---

## 2. **Enhanced Single Node Presentation**

### Option A: Card-Based View (Recommended)
```
┌─────────────────────────────────────────────────────────┐
│  PROGRAM: DISCOUNT-FINAL                                │
│  ─────────────────────────────────────────────────────  │
│                                                          │
│  ┌──────────────────────────────────────────────────┐  │
│  │  📊 Program Overview                             │  │
│  │  ──────────────────────────────────────────────  │  │
│  │                                                   │  │
│  │  Type: COBOL Program                              │  │
│  │  Status: Standalone (No dependencies)            │  │
│  │  Lines of Code: 1,240                            │  │
│  │                                                   │  │
│  │  ┌──────────────────────────────────────────┐   │  │
│  │  │ Dependencies: None                       │   │  │
│  │  │ Called By: None                           │   │  │
│  │  │ Copybooks Used: 0                         │   │  │
│  │  └──────────────────────────────────────────┘   │  │
│  │                                                   │  │
│  │  [View Program Details] [View IR] [View AST]     │  │
│  └──────────────────────────────────────────────────┘  │
│                                                          │
│  📈 Graph Statistics                                     │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐             │
│  │ Nodes: 1 │  │ Edges: 0 │  │ Depth: 0 │             │
│  └──────────┘  └──────────┘  └──────────┘             │
└─────────────────────────────────────────────────────────┘
```

### Option B: Interactive Node View
```
┌─────────────────────────────────────────────────────────┐
│  ┌──────────────────────────────────────────────────┐  │
│  │                                                   │  │
│  │              ┌──────────────┐                     │  │
│  │              │              │                     │  │
│  │              │ DISCOUNT-    │                     │  │
│  │              │ FINAL        │                     │  │
│  │              │              │                     │  │
│  │              │ [COBOL]      │                     │  │
│  │              │              │                     │  │
│  │              └──────────────┘                     │  │
│  │                     │                             │  │
│  │                     ▼                             │  │
│  │              [View Details]                        │  │
│  │                                                   │  │
│  └──────────────────────────────────────────────────┘  │
│                                                          │
│  ℹ️  Standalone Program - No dependencies detected      │
└─────────────────────────────────────────────────────────┘
```

---

## 3. **Progressive Disclosure Strategy**

### Level 1: Overview (Default View)
- Show graph structure
- Basic statistics
- Node types and counts

### Level 2: Interaction (On Hover)
- Node details tooltip
- Edge information
- Quick stats

### Level 3: Details (On Click)
- Full program information
- Dependency details
- Related artifacts
- Navigation to file detail page

---

## 4. **Visual Design Recommendations**

### Color Coding
- **Blue (#3b82f6)**: COBOL Programs (main entities)
- **Purple (#8b5cf6)**: Copybooks (shared resources)
- **Orange (#f59e0b)**: JCL/Jobs (entry points)
- **Gray (#64748b)**: Standalone/isolated nodes

### Node Sizing
- **Small graphs**: Larger nodes (40-50px radius) for visibility
- **Medium graphs**: Medium nodes (25-30px radius)
- **Large graphs**: Smaller nodes (15-20px radius) with labels

### Edge Styling
- **Solid lines**: Direct calls
- **Dashed lines**: Copybook dependencies
- **Thick lines**: High-frequency calls
- **Thin lines**: Low-frequency calls

### Layout Algorithms
1. **Hierarchical (Top-Down)**: Best for understanding call hierarchy
2. **Force-Directed**: Best for discovering clusters
3. **Circular**: Best for small graphs (<10 nodes)
4. **Grid**: Best for comparison

---

## 5. **Interaction Patterns**

### Single Node Scenario
1. **Click**: Show detailed program card
2. **Hover**: Show quick stats tooltip
3. **Double-click**: Navigate to file detail page

### Multi-Node Scenario
1. **Click node**: Highlight and show details panel
2. **Click edge**: Show dependency details
3. **Drag node**: Reposition (manual layout)
4. **Zoom**: Mouse wheel or controls
5. **Pan**: Click and drag background

---

## 6. **Information Architecture**

### Left Panel (Optional)
```
┌─────────────────┐
│ Graph Controls  │
│ ─────────────── │
│ • Layout        │
│ • Filter        │
│ • Search        │
│ • Export        │
└─────────────────┘
```

### Center Panel (Main)
```
┌─────────────────────────────────┐
│                                 │
│    Graph Visualization          │
│                                 │
│    (Interactive SVG/Canvas)     │
│                                 │
└─────────────────────────────────┘
```

### Right Panel (Details - Expandable)
```
┌─────────────────┐
│ Node Details    │
│ ─────────────── │
│ Program: X      │
│ Type: COBOL     │
│ Dependencies: 3 │
│ Called By: 2    │
│                 │
│ [View Full]     │
└─────────────────┘
```

---

## 7. **Recommended Implementation Approach**

### Phase 1: Single Node Enhancement
- Replace dot with informative card
- Add statistics panel
- Add click-to-detail functionality

### Phase 2: Small Graph Enhancement
- Improve node rendering
- Add edge labels
- Add interaction feedback

### Phase 3: Advanced Features
- Search and filter
- Multiple layout options
- Export functionality
- Minimap for large graphs

---

## 8. **User Experience Flow**

### Entry Point: Dashboard
```
Dashboard → [View Architecture Map] → Dependency Graph
```

### Graph View
```
1. Load graph data
2. Determine complexity (single/multi)
3. Render appropriate visualization
4. Enable interactions
```

### Node Interaction
```
Click Node → Show Details Panel → [View Full Details] → File Detail Page
```

---

## 9. **Technical Considerations**

### Performance
- **Single node**: Simple DOM rendering
- **Small graphs (<10)**: SVG with basic animations
- **Medium graphs (10-50)**: Canvas with clustering
- **Large graphs (50+)**: Virtual rendering, level-of-detail

### Data Loading
- Load project-level graph first
- Lazy load per-program details
- Cache graph layout calculations

### Responsive Design
- Mobile: Simplified view, list format
- Tablet: Compact graph
- Desktop: Full interactive graph

---

## 10. **Example UI States**

### State 1: Loading
```
[Loading spinner]
"Analyzing dependency graph..."
```

### State 2: Single Node
```
[Large program card with details]
[Statistics panel]
[Action buttons]
```

### State 3: Empty Graph
```
[Empty state illustration]
"No dependencies found. This is a standalone program."
```

### State 4: Error State
```
[Error icon]
"Unable to load dependency graph"
[Retry button]
```

---

## Summary

**Key Design Principles:**
1. ✅ **Adaptive**: Different views for different graph complexities
2. ✅ **Informative**: Even single nodes show meaningful information
3. ✅ **Interactive**: Click, hover, zoom, pan capabilities
4. ✅ **Progressive**: Show overview → details → full information
5. ✅ **Contextual**: Show relevant information based on graph state

**Recommended Starting Point:**
- Implement **Card-Based View** for single nodes
- Add **Statistics Panel** for all scenarios
- Implement **Click-to-Detail** functionality
- Add **Layout Options** for multi-node graphs

This approach ensures users always see meaningful information, regardless of graph complexity.
