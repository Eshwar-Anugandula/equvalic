# Feature: Select & Load Existing Analyzed Projects from Code Wiki

**Date:** 2026-04-18  
**Status:** Implemented  
**Scope:** Frontend UI (3 files) + Backend endpoint hardening (1 file)

---

## 1. Problem Statement

When a user clicked **Code Wiki** from the products page, they were presented with only two options:

1. **Single File Scan** — upload and analyze a single COBOL file
2. **Repository Scan** — upload a folder and analyze the entire project

There was **no way to open a project that had already been analyzed**. Users who had previously uploaded and analyzed a project (e.g., `test3`) had to re-upload and re-analyze it every time, or navigate through the separate "My Projects" dashboard to find it.

This was a poor experience because:
- Analysis takes 5–10 minutes per project
- The artifacts (AST, IR, dependency graph, classification report, wave plan) already exist on disk
- The Project DNA dashboard can render them instantly — no re-analysis needed

---

## 2. Solution Overview

Added a third option to the Code Wiki ingestion page: **"Existing Project"** — a dropdown selector that lists all previously analyzed projects by name. Selecting a project navigates directly to its Project DNA dashboard, loading all existing artifacts.

### User Flow (Before)

```
Code Wiki → Step 1: Ingestion Method
  ├─ 📄 Single File Scan → upload → analyze → dashboard
  └─ 📂 Repository Scan  → upload → analyze → dashboard
```

### User Flow (After)

```
Code Wiki → Step 1: Ingestion Method
  ├─ 📄 Single File Scan → upload → analyze → dashboard
  ├─ 📂 Repository Scan  → upload → analyze → dashboard
  └─ 📊 Existing Project → [dropdown: test3, myapp, ...] → dashboard (instant)
```

---

## 3. Architecture & Data Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                        FRONTEND (Browser)                       │
│                                                                 │
│  wiki-setup-page                                                │
│  ┌──────────┐  ┌──────────┐  ┌─────────────────────────┐       │
│  │ Single   │  │ Repo     │  │ Existing Project        │       │
│  │ File     │  │ Scan     │  │ ┌─────────────────────┐ │       │
│  │ Scan     │  │          │  │ │ — Select a project —│ │       │
│  │          │  │          │  │ │ test3 (2 programs)  │ │       │
│  │          │  │          │  │ │ myapp (15 programs) │ │       │
│  └──────────┘  └──────────┘  │ └─────────────────────┘ │       │
│                              └────────────┬────────────┘       │
│                                           │                     │
│                              onchange: onExistingProjectSelected│
│                                           │                     │
│                              window.location.href =             │
│                              /static/project-dna.html           │
│                              ?project={projectId}               │
└───────────────────────────────┬─────────────────────────────────┘
                                │
                    ┌───────────▼───────────┐
                    │   GET /api/v1/projects │  ← dropdown population
                    │                       │
                    │   GET /api/v1/cobol/   │  ← dashboard data
                    │   {id}/project-dna    │
                    └───────────┬───────────┘
                                │
┌───────────────────────────────▼─────────────────────────────────┐
│                    BACKEND (analysis-engine)                     │
│                                                                 │
│  GET /api/v1/projects                                           │
│  ├─ scan_existing_projects() → scans output/ directory          │
│  ├─ project_registry.list_projects() → persistent JSON registry │
│  └─ Returns: [{project_id, name, status, program_count, ...}]  │
│                                                                 │
│  GET /api/v1/cobol/{id}/project-dna                             │
│  ├─ _ensure_project_in_db(id) ← NEW: disk scan fallback        │
│  ├─ ProjectDnaService.generate_project_dna()                    │
│  │   ├─ Reads: analysis/classification_report.json              │
│  │   ├─ Reads: analysis/analysis/project_dependency_graph.json  │
│  │   ├─ Reads: Per-program IR files for LOC/complexity          │
│  │   └─ Reads: Source files for file-type breakdown             │
│  └─ Returns: {hero_metrics, system_anatomy, dependency_graph,   │
│               business_impact}                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 4. Files Changed — Complete Code

### 4.1 Frontend HTML

**File:** `Code_converter_analysis/c2j_analysis_engine/Frontend2/index.html`  
**Section:** `<div id="wiki-setup-page">` → `<div class="upload-options">`

The third card was added after the "Repository Scan" card. It contains a `<select>` dropdown instead of an `onclick` handler:

```html
<!-- Wiki Setup Page (Ingestion Selection) -->
<div id="wiki-setup-page" class="page">
    <div class="container">
        <header class="page-header">
            <button class="back-button" onclick="showProducts()">
                <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                    <path d="M12.5 15L7.5 10L12.5 5" stroke="currentColor" stroke-width="2"
                        stroke-linecap="round" stroke-linejoin="round" />
                </svg>
                <span>Back</span>
            </button>
            <div class="logo">
                <span class="logo-icon">⚡</span>
                <span class="logo-text">ShiftScripts</span>
            </div>
        </header>

        <section class="upload-section">
            <h2 class="section-title">Step 1: Ingestion Method</h2>
            <p class="section-subtitle">What would you like to analyze?</p>

            <div class="upload-options">
                <!-- Single File Scan (existing, unchanged) -->
                <div class="upload-option-card" onclick="showSingleFileAnalysis()">
                    <div class="upload-icon">📄</div>
                    <h3>Single File Scan</h3>
                    <p>Deep dive into a single file.</p>
                    <div class="upload-arrow">
                        <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
                            <path d="M5 12H19M19 12L12 5M19 12L12 19" stroke="currentColor"
                                stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                        </svg>
                    </div>
                </div>

                <!-- Repository Scan (existing, unchanged) -->
                <div class="upload-option-card" onclick="showFolderUpload()">
                    <div class="upload-icon">📂</div>
                    <h3>Repository Scan</h3>
                    <p>Analyze your entire project at once.</p>
                    <div class="upload-arrow">
                        <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
                            <path d="M5 12H19M19 12L12 5M19 12L12 19" stroke="currentColor"
                                stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                        </svg>
                    </div>
                </div>

                <!-- ✅ NEW: Existing Analyzed Project (dropdown) -->
                <div class="upload-option-card existing-project-selector"
                     id="existing-project-card">
                    <div class="upload-icon">📊</div>
                    <h3>Existing Project</h3>
                    <p>Open an already analyzed project.</p>
                    <select id="existing-project-dropdown"
                            class="existing-project-dropdown"
                            onchange="onExistingProjectSelected(this.value)">
                        <option value="">— Select a project —</option>
                        <!-- Populated dynamically by loadExistingProjectDropdown() -->
                    </select>
                </div>
            </div>
        </section>
    </div>
</div>
```

---

### 4.2 Frontend JavaScript

**File:** `Code_converter_analysis/c2j_analysis_engine/Frontend2/app.js`

#### 4.2.1 Modified: `showWikiSetup()` — triggers dropdown population

```javascript
function showWikiSetup() {
    showPage('wiki-setup-page');
    // Populate the existing-project dropdown with analyzed projects
    loadExistingProjectDropdown();
}
```

#### 4.2.2 New: `loadExistingProjectDropdown()` — fetches projects and populates `<select>`

```javascript
async function loadExistingProjectDropdown() {
    const dropdown = document.getElementById('existing-project-dropdown');
    if (!dropdown) return;

    // Keep the placeholder, clear old options
    dropdown.innerHTML = '<option value="">— Select a project —</option>';

    try {
        const api = getApiClient();
        // Fetch all projects (analyzed, converted, or in-progress)
        // — not just analyzed_only, because legacy disk-scanned projects
        // have status "batch_converted" which the server filter misses
        const allProjects = await api.request('/projects');

        // Filter client-side: keep projects that have been analyzed or converted
        const analyzedStatuses = new Set([
            'ANALYSIS_COMPLETED', 'CONVERSION_COMPLETED', 'CONVERSION_IN_PROGRESS',
            'CONVERSION_FAILED', 'batch_converted'
        ]);
        const projects = (allProjects || []).filter(p =>
            analyzedStatuses.has(p.status) || p.has_analysis
        );

        if (!projects || projects.length === 0) {
            dropdown.innerHTML = '<option value="">No analyzed projects found</option>';
            return;
        }

        for (const p of projects) {
            const rawName = p.name || 'Unnamed';
            // Strip trailing _hexsuffix (e.g. test3_0bd3afdc → test3)
            const name = rawName.replace(/_[0-9a-fA-F]{6,12}$/, '');
            const programs = p.program_count || p.programs_count || '?';
            const opt = document.createElement('option');
            opt.value = p.project_id;
            opt.textContent = name + ' (' + programs + ' programs)';
            dropdown.appendChild(opt);
        }
    } catch (err) {
        console.error('Failed to load projects for dropdown:', err);
        dropdown.innerHTML = '<option value="">Failed to load projects</option>';
    }
}
```

#### 4.2.3 New: `onExistingProjectSelected()` — navigates to Project DNA

```javascript
function onExistingProjectSelected(projectId) {
    if (!projectId) return;
    // Navigate to project-dna page; it will load artifacts from the backend
    window.location.href = '/static/project-dna.html?project='
        + encodeURIComponent(projectId);
}
```

#### 4.2.4 Global exports (bottom of app.js)

```javascript
window.showFolderUpload = showFolderUpload;
window.loadExistingProjectDropdown = loadExistingProjectDropdown;  // ✅ NEW
window.onExistingProjectSelected = onExistingProjectSelected;      // ✅ NEW
window.showAnalyticsDash = showAnalyticsDash;
```

---

### 4.3 Frontend CSS

**File:** `Code_converter_analysis/c2j_analysis_engine/Frontend2/styles.css`  
**Location:** After `.upload-option-card:hover .upload-arrow` rule (~line 703)

```css
/* Existing project dropdown inside the card */
.existing-project-selector {
    cursor: default;
}
.existing-project-selector:hover {
    transform: translateY(-4px);
}
.existing-project-dropdown {
    width: 100%;
    padding: 0.65rem 1rem;
    font-size: 0.95rem;
    font-family: inherit;
    border: 2px solid var(--color-border);
    border-radius: var(--border-radius-md, 8px);
    background: var(--color-white);
    color: var(--color-text-primary);
    cursor: pointer;
    transition: border-color 0.2s;
    appearance: auto;
}
.existing-project-dropdown:hover,
.existing-project-dropdown:focus {
    border-color: var(--color-accent);
    outline: none;
}
```

---

### 4.4 Backend: Project Lookup Hardening

**File:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/api/routers/cobol_conversion_modular.py`

#### 4.4.1 The Bug

When the user selected a project from the dropdown, the browser navigated to:
```
/static/project-dna.html?project=a065b591-f235-4f2a-b046-44df2d742a0f
```

The `project-dna.js` script called:
```
GET /api/v1/cobol/a065b591-f235-4f2a-b046-44df2d742a0f/project-dna
```

The backend endpoint did:
```python
if project_id not in projects_db:
    raise HTTPException(status_code=404, detail="Project not found")
```

`projects_db` is an **in-memory Python dict**. It gets populated by:
1. Startup scan in `main.py` (walks `output/` directory)
2. `GET /api/v1/projects` endpoint (re-scans and merges)

But the project UUID returned by `GET /projects` comes from the **persistent registry** (`project_registry.json`). If the registry has a UUID that wasn't merged into `projects_db` (race condition, or the startup scan generated a different deterministic UUID), the `project-dna` endpoint returned 404.

The log confirmed this:
```
API 404 error: /api/v1/cobol/a065b591-.../project-dna - Project not found
```

#### 4.4.2 The Fix: `_ensure_project_in_db()` helper

Added after the router definition (~line 103):

```python
def _ensure_project_in_db(project_id: str) -> None:
    """Ensure *project_id* is present in ``projects_db``.

    The ``GET /projects`` endpoint populates ``projects_db`` via disk scan,
    but standalone pages (project-dna, risk-assessment, conversion-status)
    may be loaded directly without hitting that endpoint first.  This helper
    performs the same scan-and-merge so the project is available.

    Raises ``HTTPException(404)`` if the project cannot be found after scanning.
    """
    if project_id in projects_db:
        return

    logger.info(
        f"Project {project_id} not in projects_db, "
        f"running disk scan fallback..."
    )
    try:
        existing = scan_existing_projects(force_refresh=True)
        with projects_db_lock:
            for pid, pdata in existing.items():
                if pid not in projects_db:
                    projects_db[pid] = pdata
    except Exception as exc:
        logger.warning(f"Disk scan fallback failed: {exc}", exc_info=True)

    # Also check the persistent registry (projects created via API may not
    # be on disk yet but are in the registry).
    if project_id not in projects_db:
        try:
            reg = project_registry.get_project(project_id)
            if reg and reg.get("project_dir"):
                projects_db[project_id] = {
                    "project_id": project_id,
                    "name": reg.get("name", ""),
                    "project_dir": reg["project_dir"],
                    "status": reg.get("status", "created"),
                    "description": reg.get("description", ""),
                    "created_at": reg.get("created_at", datetime.now()),
                    "has_analysis": reg.get(
                        "analysis", {}
                    ).get("has_wave_plan", False),
                }
        except Exception:
            pass

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
```

The helper performs a **3-tier lookup**:

| Tier | Source | Speed | When it helps |
|------|--------|-------|---------------|
| 1 | `projects_db` (in-memory dict) | O(1) | Project was loaded at startup or by a previous API call |
| 2 | `scan_existing_projects()` (disk walk) | ~50ms | Project directory exists but wasn't in memory (e.g., created by another process) |
| 3 | `project_registry.get_project()` (JSON file) | ~5ms | Project was created via API but directory hasn't been scanned yet |

#### 4.4.3 Endpoints updated

Five endpoints were changed from the old pattern to use the helper:

**`GET /{project_id}/project-dna`** — Project DNA dashboard

```python
@router.get("/{project_id}/project-dna")
async def get_project_dna(project_id: str):
    """Get Project DNA dashboard data (executive summary)"""
    from services.project_dna_service import ProjectDnaService
    
    _ensure_project_in_db(project_id)  # ← was: if project_id not in projects_db: raise 404
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    raw_project_name = project.get("name") or project_dir.name
    
    service = ProjectDnaService()
    dna_data = service.generate_project_dna(
        project_id, project_dir, raw_project_name=raw_project_name
    )
    
    if not dna_data.get("success"):
        raise HTTPException(
            status_code=404,
            detail=dna_data.get("error", "DNA data not available"),
        )
    
    return dna_data
```

**`GET /{project_id}/risk-assessment`** — Risk assessment dashboard

```python
@router.get("/{project_id}/risk-assessment")
async def get_risk_assessment(project_id: str):
    """Get Risk Assessment dashboard data."""
    from services.risk_assessment_service import RiskAssessmentService

    _ensure_project_in_db(project_id)  # ← was: if project_id not in projects_db: raise 404

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    raw_project_name = project.get("name") or project_dir.name

    service = RiskAssessmentService()
    result = service.generate_risk_assessment(
        project_id, project_dir, raw_project_name=raw_project_name
    )

    if not result.get("success"):
        raise HTTPException(
            status_code=404,
            detail=result.get("error", "Risk assessment data not available"),
        )

    return result
```

**`GET /{project_id}/risk-assessment/validation-framework`** — Validation framework

```python
@router.get("/{project_id}/risk-assessment/validation-framework")
async def get_validation_framework(project_id: str):
    """Get Equivalic Validation Framework data."""
    from core.equivalic_complexity_score import WEIGHTS, NORMALIZATION_REFERENCE
    from core.equivalic_validation_framework import EquivicValidationFramework
    from services.risk_assessment_service import RiskAssessmentService

    _ensure_project_in_db(project_id)  # ← was: if project_id not in projects_db: raise 404

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    # ... rest unchanged
```

**`GET /{project_id}/conversion-status`** — Conversion status dashboard

```python
@router.get("/{project_id}/conversion-status")
async def get_conversion_status(project_id: str):
    """Get conversion status for dashboard"""
    from services.conversion_status_service import ConversionStatusService
    
    _ensure_project_in_db(project_id)  # ← was: if project_id not in projects_db: raise 404
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    
    service = ConversionStatusService()
    status = service.get_conversion_status(project_id, project_dir)
    # ... rest unchanged
```

**`GET /{project_id}/wiki/dashboard`** — Code Wiki dashboard

```python
@router.get("/{project_id}/wiki/dashboard")
async def get_wiki_dashboard(project_id: str):
    """Get Code Wiki dashboard data - executive summary and asset breakdown"""
    _ensure_project_in_db(project_id)  # ← was: if project_id not in projects_db: raise 404
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    # ... rest unchanged
```

---

## 5. API Endpoints Consumed

### Dropdown Population

| Step | Endpoint | Method | Response |
|------|----------|--------|----------|
| Load dropdown options | `/api/v1/projects` | GET | `[{project_id, name, status, program_count, has_analysis, ...}]` |

The frontend filters the response client-side to keep only projects with status in `{ANALYSIS_COMPLETED, CONVERSION_COMPLETED, CONVERSION_IN_PROGRESS, CONVERSION_FAILED, batch_converted}` or `has_analysis: true`.

### Dashboard Loading (after selection)

| Step | Endpoint | Method | Response |
|------|----------|--------|----------|
| Project DNA | `/api/v1/cobol/{id}/project-dna` | GET | `{hero_metrics, system_anatomy, dependency_graph, business_impact}` |
| Risk Assessment | `/api/v1/cobol/{id}/risk-assessment` | GET | `{risk_score, risk_factors, mitigation_strategies}` |
| Conversion Status | `/api/v1/cobol/{id}/conversion-status` | GET | `{programs, compilation_status, health_card}` |
| Plan Conversion | `/api/v1/cobol/{id}/wave-plan` | GET | `{waves, programs, dependencies}` |

All of these read artifacts from the project's `analysis/` directory on disk. No re-analysis is performed.

---

## 6. Artifact Loading — What Gets Loaded from Disk

When a user selects an existing project, the Project DNA page loads these artifacts:

```
output/{project_name}/
├── analysis/
│   ├── classification_report.json      ← program classifications, environments
│   ├── project_dna.json                ← cached DNA (if previously generated)
│   ├── wave_plan.json                  ← conversion wave plan
│   ├── unified/
│   │   ├── unified_architecture.json   ← module structure
│   │   ├── enriched_manifest.json      ← class blueprints with fields
│   │   ├── generation_manifest.json    ← generation plan
│   │   ├── blueprint.json              ← entity/service/repo definitions
│   │   ├── batch_schedule.json         ← JCL orchestration
│   │   ├── bms_maps.json              ← screen layouts
│   │   ├── cics_resources.json        ← CICS transaction definitions
│   │   ├── db2_ddl.json               ← inferred DB2 table schemas
│   │   ├── repo_summary.json          ← LLM-generated project summary
│   │   └── variable_registry.json     ← COBOL→Java field mappings
│   └── analysis/
│       ├── project_dependency_graph.json ← cross-file dependencies
│       ├── batch_ORDVAL/
│       │   ├── ast/ORDVAL_ast.json     ← parsed AST
│       │   ├── ir/IR.json              ← intermediate representation
│       │   └── summary/ORDVAL_program_summary.json
│       └── batch_ORDINV/
│           ├── ast/ORDINV_ast.json
│           ├── ir/IR.json
│           └── summary/ORDINV_program_summary.json
└── sources/                            ← original uploaded COBOL files
    └── test3/
        ├── COBOL/*.cbl
        ├── COPYBOOK/*.cpy
        └── JCL/*.jcl
```

---

## 7. Project ID Lifecycle — Why the 404 Bug Occurred

```
1. User uploads via UI
   → POST /api/v1/projects {name: "test3"}
   → Backend generates UUID: "0bd3afdc-2637-4eba-..."
   → Creates directory: output/test3_0bd3afdc/
   → Stores in projects_db AND project_registry.json

2. Docker restarts
   → projects_db is empty (in-memory)
   → main.py startup scan walks output/ directory
   → Finds output/test3_0bd3afdc/
   → Generates deterministic UUID: uuid5(DNS, "test3_0bd3afdc_{path}")
   → This UUID may DIFFER from the original "0bd3afdc-..."
   → Stores in projects_db with the NEW UUID

3. GET /projects is called (dropdown population)
   → Re-scans disk, merges with projects_db
   → Also reads project_registry.json (has the ORIGINAL UUID)
   → Returns projects from BOTH sources

4. User selects project from dropdown
   → Dropdown has the UUID from the registry response
   → project-dna endpoint checks projects_db
   → If the UUID is from the registry but not in projects_db → 404!

5. _ensure_project_in_db() FIXES step 4
   → Tier 1: Check projects_db (miss)
   → Tier 2: scan_existing_projects() → merge into projects_db
   → Tier 3: project_registry.get_project() → add to projects_db
   → Now the project is found → 200 OK
```

---

## 8. Testing Checklist

### Manual Testing

- [ ] Navigate to Code Wiki → verify 3 cards appear (Single File, Repository, Existing Project)
- [ ] Verify the dropdown shows project names (not UUIDs, not directory names with hex suffixes)
- [ ] Verify the dropdown shows program count for each project
- [ ] Select a project → verify Project DNA dashboard loads with all metrics
- [ ] Verify hero metrics (total programs, LOC, complexity, copybooks, BMS, JCL) are populated
- [ ] Verify dependency graph renders
- [ ] Verify system anatomy charts render
- [ ] Navigate to Risk Assessment from the nav bar → verify it loads
- [ ] Navigate to Conversion Status from the nav bar → verify it loads
- [ ] Navigate to Plan Conversion from the nav bar → verify it loads
- [ ] Restart Docker (`docker-compose down && docker-compose up --build`) → repeat above
- [ ] Verify no 404 errors in the analysis-engine logs

### Edge Cases

- [ ] No analyzed projects exist → dropdown shows "No analyzed projects found"
- [ ] API is unreachable → dropdown shows "Failed to load projects"
- [ ] Project directory was deleted from disk → project not shown in dropdown
- [ ] Multiple projects with the same name → each shown with unique program count

---

## 9. Known Limitations & Future Work

1. **~35 other endpoints still use the old pattern** — They do `if project_id not in projects_db: raise 404` without the fallback scan. These endpoints are not hit by the existing-project flow but should be migrated to `_ensure_project_in_db()` in a follow-up.

2. **Duplicate projects in dropdown** — If a project was created via API (UUID A) and then the container restarted (disk scan generates UUID B for the same directory), both may appear in the dropdown. The `list_projects` endpoint tries to deduplicate by path, but edge cases exist.

3. **No search/filter in dropdown** — For users with many projects (50+), a plain `<select>` dropdown may be hard to navigate. A searchable dropdown (e.g., Select2 or a custom component) would be better for large project counts.

4. **Dropdown loads on every page show** — `loadExistingProjectDropdown()` is called every time `showWikiSetup()` is invoked. For most users this is fine (the API call takes <100ms), but it could be cached client-side with a TTL.
