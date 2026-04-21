# Validation: User Statements (Product / Code Wiki)

**Date:** February 2026

You asked to validate these statements:

1. **Project DNA** shows high-level info  
2. **Project Summary** exists (and then there’s Code Wiki)  
3. **Code Wiki page** – **program-wise summary is missing**  
4. **Overview** (button/tab) shows **repo level**, not **file level**

---

## 1. Project DNA shows high-level info — **VALIDATED**

- **Project DNA** (`project-dna.html` + `project-dna.js`) calls `GET /api/v1/cobol/{id}/project-dna`.
- It shows: hero metrics (total programs, LOC, complexity score), system anatomy (e.g. file breakdown charts), dependency graph, business impact.
- So it is **executive / high-level**, not file-level. **Your statement is correct.**

---

## 2. Project Summary exists — **VALIDATED**

- A **Project Summary / Project Overview** exists in the app:
  - **Full page:** `project-overview-page` with stats, classification, SQL analysis, table usage, recommendations (from `GET /cobol/{id}/overview`).
  - **In Code Wiki:** the **Overview** tab in the right-hand panel shows the same **repo-level** overview (via `loadProjectOverviewTab()` → `getProjectOverview(projectId)`).
- So there is a distinct “project summary” (repo-level). **Your statement is correct.**

---

## 3. Code Wiki – program-wise summary is missing — **VALIDATED**

- In **Code Wiki** (analytics-dash-page), when you select a **program** in the tree:
  - The app calls `getWikiFileDetail(projectId, nodeId + '.cbl')`.
  - The backend **does** return a program-level summary in the file-detail API:
    - `summary`: `description` (from purpose), `overview`, `type`, `loc`
    - `full_summary`: full JSON with `purpose`, `key_components`, `complexity`, etc.
- In the **Code Wiki UI**:
  - The **Overview** tab **always** shows **project/repo** overview (`loadProjectOverviewTab()`). It **does not** use the selected program’s summary.
  - The **Tree** view for the program only uses `fileDetail.summary?.type` (e.g. “COBOL Program”) in the program card. It does **not** show purpose, overview, key components, or complexity.
- So **program-wise summary is missing** in the Code Wiki detail panel, even though the data is available from the API. **Your statement is correct.**

(Note: The **file-detail page** (full-page “FILE: …” view with AI Summary, Dependencies, Insights) *does* show program summary when opened via “View source” or from the architecture map. That is a **different page**; in the **Code Wiki** panel itself, program summary is not shown.)

---

## 4. Overview shows repo level, not file level — **VALIDATED**

- In Code Wiki, the **Overview** tab is controlled by `switchDetailView('overview')` in `app.js`.
- When the user clicks **Overview**, the code **always** does:
  - `loadProjectOverviewTab()`  
  - which calls `getProjectOverview(currentProjectId)`  
  - and then `renderProjectOverviewInTab(result.data)`.
- So the Overview tab **always** shows **project/repo-level** data (totals, classification, SQL stats, etc.).
- It **does not** depend on the **selected node** (program vs copybook vs project root). So even when a **program** is selected, Overview still shows repo-level content.
- **Your statement is correct:** Overview is repo-level, not file/program-level.

---

## Summary

| Statement | Result |
|----------|--------|
| Project DNA shows high-level info | **Validated** |
| Project Summary exists | **Validated** (repo-level) |
| Code Wiki – program-wise summary is missing | **Validated** (data exists from API but not shown in Code Wiki panel) |
| Overview shows repo level not file level | **Validated** (Overview always loads project overview) |

---

## Code references (for engineers)

- Overview tab always repo-level: `app.js` → `switchDetailView('overview')` (line ~3594) → `loadProjectOverviewTab()` (line ~3627) → `getProjectOverview(currentProjectId)` and `renderProjectOverviewInTab(result.data)`. No use of selected node.
- Program detail in Code Wiki: `showNodeDetails()` → for program, `renderProgramDetailTree()`; only `fileDetail.summary?.type` used in the card (line ~2748). No display of `purpose`, `overview`, `key_components`, `complexity`.
- Backend file detail (program summary): `cobol_conversion_modular.py` → `get_wiki_file_detail` returns `summary` and `full_summary` with purpose, overview, key_components, complexity.
