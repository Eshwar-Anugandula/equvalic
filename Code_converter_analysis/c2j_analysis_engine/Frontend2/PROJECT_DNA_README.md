# Project DNA Page - Complete Frontend Specification 📊

> **Comprehensive guide for frontend team to build the Project DNA dashboard**

---

## 🎯 What is Project DNA?

Project DNA is an **executive summary dashboard** that provides a high-level business view of a COBOL project. It's designed for:
- **Executives** - Quick overview of project scope and complexity
- **Project Managers** - Risk assessment and planning
- **Technical Leads** - System architecture understanding

Think of it as the "30,000 foot view" of the codebase.

---

## 📐 Page Layout Overview

The page has **5 main sections** (top to bottom):

```
┌─────────────────────────────────────────────┐
│  1. HERO SECTION (Header)                   │
│     - Project name                          │
│     - Subtitle                              │
│     - Generated timestamp                   │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  2. HERO METRICS (3 Cards)                  │
│     ┌──────┐  ┌──────┐  ┌──────┐          │
│     │ 📊   │  │ 📝   │  │ 🎯   │          │
│     │ 41   │  │9,578 │  │ 46.3 │          │
│     └──────┘  └──────┘  └──────┘          │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  3. RISK MITIGATION (4 Cards)               │
│     ┌──────┐  ┌──────┐                     │
│     │ ⚠️   │  │ 🔗   │                     │
│     └──────┘  └──────┘                     │
│     ┌──────┐  ┌──────┐                     │
│     │ 🎯   │  │ 💾   │                     │
│     └──────┘  └──────┘                     │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  4. SYSTEM ANATOMY (4 Charts)               │
│     ┌──────┐  ┌──────┐                     │
│     │ Pie  │  │ Pie  │                     │
│     └──────┘  └──────┘                     │
│     ┌──────┐  ┌──────┐                     │
│     │ Bar  │  │ Pie  │                     │
│     └──────┘  └──────┘                     │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  5. DEPENDENCY GRAPH (Interactive)          │
│     - D3.js visualization                   │
│     - Zoom/scroll controls                  │
│     - Shows program relationships           │
└─────────────────────────────────────────────┘
```

---

## 📊 Section 1: Hero Section (Header)

### What It Shows
- **Project Name** - e.g., "Project DNA: Cd8A6Ee1 Fee4 4Cdd B2F8 D7F501Dde46E"
- **Subtitle** - "Executive Summary & Business Impact Analysis"
- **Generated Timestamp** - When the analysis was run

### Design Specs
```css
Background: Purple gradient (#6366f1 to #8b5cf6)
Text Color: White
Font: Large, bold for project name
Alignment: Center
Padding: 40px vertical
```

### Data Source
```javascript
// API: GET /api/v1/cobol/{project_id}/project-dna
{
  "project_name": "cobol-legacy-benchmark-suite",
  "generated_at": "2024-02-19T10:30:00Z"
}
```

---

## 📊 Section 2: Hero Metrics (3 Cards)

### Card 1: Total Programs 📊

**What It Shows:**
- Total number of programs in the project
- Breakdown by type: Batch, CICS, Mixed

**Visual:**
```
┌─────────────────────┐
│       📊            │
│       41            │  ← Large number
│  Total Programs     │  ← Label
│ 35 Batch • 4 CICS • │  ← Breakdown
│     2 Mixed         │
└─────────────────────┘
```

**Data Structure:**
```javascript
{
  "total_programs": 41,
  "program_breakdown": {
    "batch": 35,
    "cics": 4,
    "mixed": 2
  }
}
```

### Card 2: Lines of Code 📝

**What It Shows:**
- Total lines of code
- Active vs Dead code percentage

**Visual:**
```
┌─────────────────────┐
│       📝            │
│      9,578          │  ← Large number with comma
│  Lines of Code      │  ← Label
│ 85% Active • 15%    │  ← Breakdown
│     Dead            │
└─────────────────────┘
```

**Data Structure:**
```javascript
{
  "total_loc": 9578,
  "active_loc_pct": 85,
  "dead_code_pct": 15
}
```

### Card 3: Complexity Score 🎯

**What It Shows:**
- Overall complexity score (0-100)
- Distribution: Low, Medium, High

**Visual:**
```
┌─────────────────────┐
│       🎯            │
│      46.3           │  ← Decimal number
│ Complexity Score    │  ← Label
│ 20 Low • 15 Med •   │  ← Breakdown
│     6 High          │
└─────────────────────┘
```

**Data Structure:**
```javascript
{
  "complexity_score": 46.3,
  "complexity_distribution": {
    "low": 20,
    "medium": 15,
    "high": 6
  }
}
```

### Design Specs for All Cards
```css
Card Style:
- Background: White
- Border: 1px solid #e5e7eb
- Border Radius: 8px
- Padding: 24px
- Box Shadow: 0 1px 3px rgba(0,0,0,0.1)
- Hover: Slight lift effect

Icon:
- Size: 48px
- Color: Gradient or solid color

Number:
- Font Size: 36px
- Font Weight: Bold
- Color: #1f2937

Label:
- Font Size: 14px
- Color: #6b7280
- Margin Top: 8px

Breakdown:
- Font Size: 12px
- Color: #9ca3af
- Margin Top: 4px
```

---

## 🛡️ Section 3: Risk Mitigation (4 Cards)

### What It Shows
Business risks and mitigation strategies for the modernization project.

### Card Layout (2x2 Grid)

```
┌──────────────────┐  ┌──────────────────┐
│  ⚠️ Dead Code    │  │  🔗 Missing Deps │
│  5% of codebase  │  │  3 programs      │
│  [Action Link]   │  │  [Action Link]   │
└──────────────────┘  └──────────────────┘

┌──────────────────┐  ┌──────────────────┐
│  🎯 High Complex │  │  💾 CICS Programs│
│  6 programs      │  │  4 programs      │
│  [Action Link]   │  │  [Action Link]   │
└──────────────────┘  └──────────────────┘
```

### Risk Card Structure

Each card has:
1. **Icon** - Visual indicator (⚠️, 🔗, 🎯, 💾)
2. **Title** - Risk name (e.g., "Dead Code: 5%")
3. **Description** - Brief explanation
4. **Action Link** - What to do about it

### Data Structure
```javascript
{
  "business_impact": {
    "risk_mitigation": [
      {
        "icon": "⚠️",
        "title": "Dead Code: 5%",
        "description": "5 programs with unused paragraphs",
        "action": "Review business logic to reduce scope",
        "severity": "medium"
      },
      {
        "icon": "🔗",
        "title": "Missing Dependencies: 3",
        "description": "3 programs with unresolved includes",
        "action": "Locate and add missing copybooks",
        "severity": "high"
      },
      {
        "icon": "🎯",
        "title": "High Complexity: 6 programs",
        "description": "6 programs exceed complexity threshold",
        "action": "Consider breaking into smaller modules",
        "severity": "medium"
      },
      {
        "icon": "💾",
        "title": "CICS Programs: 4",
        "description": "Online programs need CICS API conversion",
        "action": "Design Spring Boot REST API replacements",
        "severity": "high"
      }
    ]
  }
}
```

### Design Specs
```css
Card Style:
- Background: White
- Border: 1px solid #e5e7eb
- Border Radius: 8px
- Padding: 20px
- Min Height: 150px

Icon:
- Size: 32px
- Position: Top left

Title:
- Font Size: 16px
- Font Weight: 600
- Color: #1f2937
- Margin Bottom: 8px

Description:
- Font Size: 14px
- Color: #6b7280
- Line Height: 1.5

Action Link:
- Font Size: 13px
- Color: #6366f1 (purple)
- Text Decoration: Underline on hover
- Margin Top: 12px

Severity Indicator:
- High: Red dot or border
- Medium: Yellow dot or border
- Low: Green dot or border
```

---

## 📈 Section 4: System Anatomy (4 Charts)

### Chart 1: All Files Breakdown (Pie Chart)

**What It Shows:**
- Distribution of ALL file types in the project
- DYNAMIC - shows whatever file extensions exist

**Example Data:**
```javascript
{
  "file_breakdown": {
    ".cbl": 41,    // COBOL programs
    ".jcl": 15,    // JCL scripts
    ".cpy": 8,     // Copybooks
    ".sql": 3,     // SQL scripts
    ".txt": 2      // Documentation
  }
}
```

**Visual:**
```
All Files Breakdown
┌─────────────────┐
│                 │
│   🥧 Pie Chart  │
│                 │
│  CBL: 41 (59%)  │
│  JCL: 15 (22%)  │
│  CPY: 8 (12%)   │
│  SQL: 3 (4%)    │
│  TXT: 2 (3%)    │
└─────────────────┘
```

**Colors:** Auto-generate based on number of file types

### Chart 2: Program Breakdown (Pie Chart)

**What It Shows:**
- Distribution of COBOL programs by type
- Batch vs CICS vs Mixed

**Data:**
```javascript
{
  "program_breakdown": {
    "batch": 35,
    "cics": 4,
    "mixed": 2
  }
}
```

**Visual:**
```
Program Breakdown
┌─────────────────┐
│                 │
│   🥧 Pie Chart  │
│                 │
│  Batch: 35 (85%)│
│  CICS: 4 (10%)  │
│  Mixed: 2 (5%)  │
└─────────────────┘
```

**Colors:**
- Batch: Blue (#3b82f6)
- CICS: Purple (#8b5cf6)
- Mixed: Green (#10b981)

### Chart 3: Complexity Distribution (Bar Chart)

**What It Shows:**
- How many programs fall into each complexity category

**Data:**
```javascript
{
  "complexity_distribution": {
    "low": 20,
    "medium": 15,
    "high": 6
  }
}
```

**Visual:**
```
Complexity Distribution
┌─────────────────┐
│                 │
│  20 ████████    │ Low
│  15 ██████      │ Medium
│   6 ███         │ High
│                 │
└─────────────────┘
```

**Colors:**
- Low: Green (#10b981)
- Medium: Yellow (#f59e0b)
- High: Red (#ef4444)

### Chart 4: Data Access Patterns (Pie Chart)

**What It Shows:**
- How programs access data
- DB2, Files, CICS, None

**Data:**
```javascript
{
  "data_access_patterns": {
    "db2": 25,
    "files": 10,
    "cics": 4,
    "none": 2
  }
}
```

**Visual:**
```
Data Access Patterns
┌─────────────────┐
│                 │
│   🥧 Pie Chart  │
│                 │
│  DB2: 25 (61%)  │
│  Files: 10 (24%)│
│  CICS: 4 (10%)  │
│  None: 2 (5%)   │
└─────────────────┘
```

**Colors:**
- DB2: Blue (#3b82f6)
- Files: Orange (#f97316)
- CICS: Purple (#8b5cf6)
- None: Gray (#6b7280)

### Chart Library
Use **Chart.js** for all charts:
```html
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
```

### Chart Configuration
```javascript
// Example for Pie Chart
new Chart(ctx, {
  type: 'pie',
  data: {
    labels: ['Batch', 'CICS', 'Mixed'],
    datasets: [{
      data: [35, 4, 2],
      backgroundColor: ['#3b82f6', '#8b5cf6', '#10b981']
    }]
  },
  options: {
    responsive: true,
    plugins: {
      legend: {
        position: 'bottom'
      }
    }
  }
});
```

---

## 🕸️ Section 5: Dependency Graph (Interactive)

### What It Shows
- Visual representation of program dependencies
- Which programs call which other programs
- Helps understand system architecture

### Features

**1. Interactive Visualization**
- Nodes = Programs
- Edges = Dependencies (calls)
- Zoom in/out
- Pan/scroll
- Click nodes for details

**2. Controls**
```
┌─────────────────────────────────────┐
│ [🔍+ Zoom In] [🔍- Zoom Out]       │
│ [▲ Scroll Up] [▼ Scroll Down]      │
│ [Reset View]                        │
└─────────────────────────────────────┘
```

**3. Node Types**
- **Batch Programs** - Blue circles
- **CICS Programs** - Purple circles
- **Mixed Programs** - Green circles
- **External/Missing** - Gray circles

**4. Edge Types**
- **Direct Call** - Solid line
- **Indirect Call** - Dashed line

### Data Structure
```javascript
{
  "dependency_graph": {
    "nodes": [
      {
        "id": "PROG001",
        "name": "CUSTMAST",
        "type": "batch",
        "complexity": "medium",
        "loc": 450
      },
      {
        "id": "PROG002",
        "name": "CUSTUPD",
        "type": "cics",
        "complexity": "high",
        "loc": 680
      }
    ],
    "edges": [
      {
        "source": "PROG001",
        "target": "PROG002",
        "type": "direct"
      }
    ]
  }
}
```

### Library
Use **D3.js** for visualization:
```html
<script src="https://d3js.org/d3.v7.min.js"></script>
```

### Implementation Example
```javascript
// Create force-directed graph
const simulation = d3.forceSimulation(nodes)
  .force("link", d3.forceLink(edges).id(d => d.id))
  .force("charge", d3.forceManyBody().strength(-300))
  .force("center", d3.forceCenter(width / 2, height / 2));

// Add zoom behavior
const zoom = d3.zoom()
  .scaleExtent([0.1, 4])
  .on("zoom", (event) => {
    svg.attr("transform", event.transform);
  });
```

---

## 🔌 API Endpoints

### Main Endpoint
```
GET /api/v1/cobol/{project_id}/project-dna
```

**Response Structure:**
```javascript
{
  "success": true,
  "project_name": "cobol-legacy-benchmark-suite",
  "project_id": "cd8a6ee1-fee4-4cdd-b2f8-d7f501dde46e",
  "generated_at": "2024-02-19T10:30:00Z",
  
  "hero_metrics": {
    "total_programs": 41,
    "program_breakdown": {
      "batch": 35,
      "cics": 4,
      "mixed": 2
    },
    "total_loc": 9578,
    "active_loc_pct": 85,
    "dead_code_pct": 15,
    "complexity_score": 46.3,
    "complexity_distribution": {
      "low": 20,
      "medium": 15,
      "high": 6
    }
  },
  
  "system_anatomy": {
    "file_breakdown": {
      ".cbl": 41,
      ".jcl": 15,
      ".cpy": 8,
      ".sql": 3,
      ".txt": 2
    },
    "program_breakdown": {
      "batch": 35,
      "cics": 4,
      "mixed": 2
    },
    "complexity_distribution": {
      "low": 20,
      "medium": 15,
      "high": 6
    },
    "data_access_patterns": {
      "db2": 25,
      "files": 10,
      "cics": 4,
      "none": 2
    }
  },
  
  "business_impact": {
    "risk_mitigation": [
      {
        "icon": "⚠️",
        "title": "Dead Code: 5%",
        "description": "5 programs with unused paragraphs",
        "action": "Review business logic to reduce scope",
        "severity": "medium"
      }
      // ... more risks
    ]
  },
  
  "dependency_graph": {
    "nodes": [
      {
        "id": "PROG001",
        "name": "CUSTMAST",
        "type": "batch",
        "complexity": "medium",
        "loc": 450
      }
      // ... more nodes
    ],
    "edges": [
      {
        "source": "PROG001",
        "target": "PROG002",
        "type": "direct"
      }
      // ... more edges
    ]
  }
}
```

---

## 🎨 Design System

### Colors

**Primary Colors:**
```css
--purple-600: #6366f1;
--purple-700: #8b5cf6;
--blue-500: #3b82f6;
--green-500: #10b981;
--yellow-500: #f59e0b;
--red-500: #ef4444;
--orange-500: #f97316;
```

**Neutral Colors:**
```css
--gray-50: #f9fafb;
--gray-100: #f3f4f6;
--gray-200: #e5e7eb;
--gray-600: #6b7280;
--gray-700: #4b5563;
--gray-900: #1f2937;
```

### Typography

```css
--font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;

--text-xs: 12px;
--text-sm: 14px;
--text-base: 16px;
--text-lg: 18px;
--text-xl: 20px;
--text-2xl: 24px;
--text-3xl: 30px;
--text-4xl: 36px;
```

### Spacing

```css
--spacing-1: 4px;
--spacing-2: 8px;
--spacing-3: 12px;
--spacing-4: 16px;
--spacing-5: 20px;
--spacing-6: 24px;
--spacing-8: 32px;
--spacing-10: 40px;
```

### Shadows

```css
--shadow-sm: 0 1px 2px 0 rgba(0, 0, 0, 0.05);
--shadow: 0 1px 3px 0 rgba(0, 0, 0, 0.1);
--shadow-md: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
--shadow-lg: 0 10px 15px -3px rgba(0, 0, 0, 0.1);
```

---

## 📱 Responsive Design

### Breakpoints

```css
/* Mobile */
@media (max-width: 640px) {
  /* Stack cards vertically */
  /* Single column layout */
}

/* Tablet */
@media (min-width: 641px) and (max-width: 1024px) {
  /* 2 column grid */
}

/* Desktop */
@media (min-width: 1025px) {
  /* 3-4 column grid */
}
```

### Mobile Considerations

1. **Hero Metrics** - Stack vertically on mobile
2. **Risk Cards** - Single column on mobile
3. **Charts** - Full width on mobile
4. **Dependency Graph** - Touch gestures for zoom/pan

---

## 🔄 Loading States

### Initial Load
```html
<div class="loading-spinner">
  <div class="spinner"></div>
  <p>Loading Project DNA...</p>
</div>
```

### Skeleton Screens
Show placeholder cards while data loads:
```html
<div class="metric-card skeleton">
  <div class="skeleton-icon"></div>
  <div class="skeleton-text"></div>
  <div class="skeleton-text small"></div>
</div>
```

---

## ⚠️ Error Handling

### Error States

**1. No Project ID**
```javascript
if (!projectId) {
  alert('No project ID specified');
  window.location.href = 'index.html';
}
```

**2. API Error**
```javascript
try {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
} catch (error) {
  showError('Failed to load Project DNA: ' + error.message);
}
```

**3. No Data**
```html
<div class="empty-state">
  <p>No data available for this project</p>
  <button onclick="retry()">Retry</button>
</div>
```

---

## 🧪 Testing Checklist

### Functionality
- [ ] Page loads with project ID
- [ ] All 3 hero metrics display correctly
- [ ] All 4 risk cards display
- [ ] All 4 charts render
- [ ] Dependency graph is interactive
- [ ] Zoom/scroll controls work
- [ ] Navigation links work

### Data
- [ ] Numbers format correctly (commas, decimals)
- [ ] Percentages calculate correctly
- [ ] Charts show correct data
- [ ] Graph nodes/edges render

### Responsive
- [ ] Mobile layout works
- [ ] Tablet layout works
- [ ] Desktop layout works
- [ ] Touch gestures work on mobile

### Performance
- [ ] Page loads in < 2 seconds
- [ ] Charts render smoothly
- [ ] Graph interactions are smooth
- [ ] No memory leaks

---

## 📦 Dependencies

```json
{
  "dependencies": {
    "chart.js": "^4.0.0",
    "d3": "^7.0.0"
  }
}
```

**CDN Links:**
```html
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<script src="https://d3js.org/d3.v7.min.js"></script>
```

---

## 🚀 Quick Start for Frontend Team

### Step 1: Setup
```bash
# No build needed - pure HTML/CSS/JS
# Just open in browser or serve with any HTTP server
python -m http.server 8080
```

### Step 2: Test with Mock Data
```javascript
// Use mock data for development
const mockData = {
  "success": true,
  "project_name": "Test Project",
  "hero_metrics": { /* ... */ },
  // ... rest of mock data
};
```

### Step 3: Connect to API
```javascript
// Replace mock data with real API call
const response = await fetch(`${API_BASE}/${projectId}/project-dna`);
const data = await response.json();
```

### Step 4: Test All Features
- Load page with different project IDs
- Test all interactive elements
- Verify responsive design
- Check error handling

---

## 📚 Additional Resources

### Existing Files
- `project-dna.html` - Current HTML structure
- `project-dna.css` - Current styles
- `project-dna.js` - Current JavaScript
- `PROJECT_OVERVIEW_DASHBOARD_REQUIREMENTS.md` - Original requirements

### Backend Documentation
- API endpoint: `/api/v1/cobol/{project_id}/project-dna`
- Service: `backend_engine_cbl_java/services/project_dna_service.py`

### Design References
- Screenshot provided shows the current design
- Follow existing Code Wiki design patterns
- Maintain consistency with Conversion Status page

---

## 🎯 Success Criteria

The Project DNA page is complete when:

1. ✅ All 5 sections render correctly
2. ✅ Data loads from API successfully
3. ✅ All charts display accurate data
4. ✅ Dependency graph is interactive
5. ✅ Responsive design works on all devices
6. ✅ Error handling works properly
7. ✅ Loading states are smooth
8. ✅ Navigation between pages works
9. ✅ Performance is acceptable (< 2s load)
10. ✅ Code is clean and maintainable

---

**Questions? Issues?**
Contact the backend team or refer to the API documentation.

**Happy Coding! 🚀**
