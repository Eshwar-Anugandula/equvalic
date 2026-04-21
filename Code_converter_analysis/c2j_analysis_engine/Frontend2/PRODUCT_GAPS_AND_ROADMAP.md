# ShiftScripts Frontend – Product Gaps & Roadmap (PM View)

**Version:** 1.0  
**Date:** February 2026  
**Audience:** Product, Engineering, Stakeholders

---

## 1. Executive Summary

The Code Wiki (Analysis) flow is **live** and delivers tree view, file-level details, JCL dashboards, conversion status, and Project DNA. The main gap is that **project-level summary is not the default landing experience** and is under-surfaced. Several other gaps and opportunities exist for discovery, single-file use, post-analysis flow, and enterprise readiness.

---

## 2. What’s Missing

### 2.1 Project-level summary (confirmed gap)

- **Current state**
  - Backend exposes a rich **Project Overview** API (`GET /cobol/{id}/overview`): project stats, classification, SQL analysis, table usage, migration recommendations.
  - In the app:
    - **Full Project Overview page** exists (`project-overview-page`) and is implemented (`showProjectOverview()`, `renderProjectOverviewDashboard()`).
    - A **compact overview** appears in the Code Wiki **detail panel** only when the user selects the **project/root node** in the tree and the **Overview** tab.
  - There is **no header or nav button** on the Code Wiki dashboard that says “Project Overview” or “Project Summary”.
  - After analysis completes, users are redirected to **Project DNA** (separate page), not to a project summary inside the main app.

- **Gap**
  - There is no **default “project at a glance”** when opening a project.
  - Project-level summary is **hard to discover** (buried under tree + Overview tab).
  - No single, obvious place that answers: “What is this codebase? How big? What types? What’s the health?”

**Recommendation:** Add a prominent **“Project Summary” / “Project Overview”** entry point (e.g. header button on Code Wiki dashboard) and consider making it the **default first view** when opening a project (e.g. show summary first, then “Explore tree” / “Conversion status”).

---

### 2.2 Single-file analysis

- **Current state:** “Single File Scan” in Wiki Setup shows a toast “coming soon” and effectively sends users to folder upload.
- **Gap:** No end-to-end flow for “analyze one COBOL file” (upload → analyze → IR/summary/dependencies for that file). Important for quick checks and pilots.

---

### 2.3 Post-analysis landing and navigation

- **Current state:** When the async analysis job completes, users are redirected to **Project DNA** only (`project-dna.html?project=...`).
- **Gap:**
  - No choice: “Go to Code Wiki” vs “Go to Project DNA” vs “See project summary”.
  - No in-app “Project summary” as first stop; Project DNA is a separate page with different nav (links back to Code Wiki / Conversion Status but feels like a different product).
  - Risk: users never discover the tree, JCL tabs, or the Overview tab.

---

### 2.4 Project Overview discoverability

- **Current state:** Project Overview (full page) is reachable only via `showProjectOverview()` (exposed on `window`); no visible UI trigger on the main dashboard.
- **Gap:** Feature exists but is effectively hidden; most users will not find it.

---

### 2.5 Cross-page consistency and context

- **Gap:**
  - No **breadcrumbs** (e.g. “Project X > Code Wiki > Program Y”).
  - **Project name** may not be consistent everywhere (e.g. Project DNA vs Code Wiki header).
  - **Conversion Status** and **Project DNA** are separate HTML pages; back navigation and “where am I?” can be unclear.

---

### 2.5a Overview tab is repo-level only (validated)

- **Current state:** In Code Wiki, the **Overview** tab always calls `loadProjectOverviewTab()` → `getProjectOverview(projectId)` and shows **project/repo-level** stats (totals, classification, SQL, etc.). It does **not** consider the selected node.
- **Gap:** When a **program** is selected, users expect Overview to show **that program’s** summary (purpose, key components, complexity). Instead they always see repo-level. See `Frontend2/VALIDATION_USER_STATEMENTS.md`.

### 2.5b Program-wise summary missing in Code Wiki (validated)

- **Current state:** The file-detail API returns program summary (`purpose`, `overview`, `key_components`, `complexity`, `full_summary`). In the Code Wiki detail panel, when a program is selected, only `summary.type` is used in the Tree view; the Overview tab shows repo-level.
- **Gap:** There is **no dedicated program summary block** in the Code Wiki (e.g. “Purpose”, “Key components”, “Complexity”) for the selected program. Data exists; UI does not surface it. See `Frontend2/VALIDATION_USER_STATEMENTS.md`.

### 2.6 Search and quick navigation

- **Gap:** No **global search** across the project (program name, copybook, table name, JCL job). Users must scroll the tree or open Conversion Status to find files.

---

### 2.7 “Last analyzed” and freshness

- **Gap:** No visible **“Last analyzed”** timestamp or **“Re-run analysis”** on the dashboard. Users cannot tell if the summary/tree reflects the latest upload.

---

### 2.8 Export and sharing

- **Current state:** “Download Artifacts” exists (ZIP); Conversion Status and Project DNA have their own context.
- **Gap:** No **export of project summary** as a single shareable artifact (e.g. one-page PDF or HTML) for stakeholders who don’t use the app.

---

### 2.9 Onboarding and empty states

- **Gap:**
  - No **first-time tour** or tooltips for “Start here: upload → analyze → see summary.”
  - Empty states (e.g. no nodes in tree, no SQL) could better explain what to do next.

---

### 2.10 Project list and multi-project

- **Gap:** No **“My projects”** list or **recent projects** on the homepage. Users who close the tab may not remember the project ID to return via URL.

---

## 3. What Can Be Added (prioritized)

### P0 – Must-have (fix “project summary missing”)

| # | Feature | Description | Effort |
|---|--------|-------------|--------|
| 1 | **Project Summary as first-class entry** | Add a **“Project Summary”** (or “Project Overview”) button in the Code Wiki dashboard header (next to Conversion Status and Download). On click, open the existing `project-overview-page` or a new **summary-first** view. | S |
| 2 | **Default project landing = summary** | When user opens a project (e.g. `?project=id` or from post-analysis), show **project summary first** (stats + classification + one-line recommendations), with clear CTAs: “Explore tree”, “Conversion status”, “Project DNA”. | M |
| 3 | **Post-analysis choice** | After “Analysis complete”, show a short screen: “Where next?” with buttons: **Project summary** (in-app), **Code Wiki** (tree), **Project DNA** (executive), **Conversion status**. Optionally auto-redirect to “Project summary” instead of Project DNA. | S |

---

### P1 – Should-have (discovery and clarity)

| # | Feature | Description | Effort |
|---|--------|-------------|--------|
| 4 | **Overview = context-aware** | When a **program** (or copybook) is selected in Code Wiki, Overview tab shows **that item's** summary (purpose, key components, complexity). When project root selected, show repo-level. | M |
| 5 | **Program summary in Code Wiki** | When a program is selected, show program summary block (purpose, overview, key components, complexity) from file-detail API in the detail panel. | M |
| 6 | **Breadcrumbs** | e.g. `ShiftScripts > Project: my-cobol > Code Wiki > PROGRAM-A`. | S |
| 7 | **Last analyzed** | Show “Last analyzed: &lt;date/time&gt;” on dashboard and summary; add “Re-run analysis” where applicable. | S |
| 8 | **Project list / recent projects** | Homepage or nav: “Recent projects” or “Open project” (list from API or localStorage) so users can return without memorizing project ID. | M |
| 9 | **Single-file analysis** | End-to-end flow: upload one file → create/use project → run analysis for that file → show summary + deps + SQL in a dedicated single-file view. | M |

---

### P2 – Nice-to-have (power users and enterprise)

| # | Feature | Description | Effort |
|---|--------|-------------|--------|
| 8 | **Global search** | Search box: by program name, copybook, table, JCL job; results open in tree or detail panel. | M |
| 9 | **Export project summary** | “Export summary” → one-page PDF or HTML (stats, classification, top tables, recommendations) for sharing with non-users. | M |
| 10 | **Project health / readiness score** | Single metric or badge, e.g. “Conversion readiness: 72%” or “3 high-risk programs”, with short explanation. | M |
| 11 | **Impact view** | From a copybook or program: “Affected programs” / “Impact of change” (leverage existing dependency graph). | S–M |
| 12 | **Onboarding tour** | First-time or “?” help: 3–5 steps (Upload → Analyze → Summary → Tree → Conversion status). | S |

---

### P3 – Later (scale and governance)

| # | Feature | Description | Effort |
|---|--------|-------------|--------|
| 13 | **Compare projects** | Compare two projects (or two analyses): size, classification, table overlap. | L |
| 14 | **Goals and tracking** | e.g. “Target: convert 100 programs by Q2” and progress bar (for program managers). | L |
| 15 | **Notifications** | Optional “Analysis complete” (email/Slack) when async job finishes. | M |

---

## 4. Summary Table

| Category | Missing today | Add next |
|----------|----------------|----------|
| **Project-level summary** | No default landing; overview buried in tree tab; no header link | P0: Summary button + default landing + post-analysis choice |
| **Navigation / discovery** | No breadcrumbs; Project Overview not linked | P0/P1: Entry points, breadcrumbs, recent projects |
| **Single-file** | No real single-file flow | P1: Single-file analysis flow |
| **Freshness** | No “last analyzed” or re-run | P1: Timestamp + re-run |
| **Search** | No global search | P2: Search by name/table/JCL |
| **Export** | No one-page summary export | P2: PDF/HTML export |
| **Clarity** | Multiple pages (DNA vs Code Wiki); no tour | P1/P2: Post-analysis choice, tour |

---

## 5. Recommended Immediate Actions

1. **Add “Project Summary” or “Project Overview” button** to the Code Wiki dashboard header (same row as “Conversion Status” and “Download Artifacts”). Call existing `showProjectOverview()`.
2. **Decide default landing:** When opening a project, show either (a) Project Summary first, or (b) Code Wiki with the **Overview** tab pre-selected and **project/root node** pre-selected so the right panel shows the compact project overview without an extra click.
3. **Post-analysis:** After job completion, offer “Project summary” (in-app) and “Project DNA” (and optionally “Code Wiki” / “Conversion status”) instead of only redirecting to Project DNA.

These three changes directly address “project level summary is missing” and make the existing Project Overview data the central, visible entry point for every project.

---

**Document owner:** Product  
**Next review:** After P0 implementation
