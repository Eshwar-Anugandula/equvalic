# Where Program Summary Is Created

Quick reference: **where** the program summary is generated and **where** the file is written.

---

## 1. Output location (where the file is written)

**Path pattern:**

```
{output_root}/analysis/analysis/batch_{program_name}/summary/{program_name}_program_summary.json
```

**Example:**

```
output/myproject_abc123/analysis/analysis/batch_main_driver/summary/MAIN-DRIVER_program_summary.json
```

- **Batch analysis:** Each COBOL program gets its own `batch_{program_name}/` folder; inside it, `summary/{program_name}_program_summary.json` is the program summary file.
- **Single-program flow:** The same filename pattern is used under the conversion/output directory passed to the summarizer.

---

## 2. Where it is created (code)

### A. Content generation + file write (main path)

| What | Where |
|------|--------|
| **Generate summary content** (LLM workflow: purpose, key components, complexity, blueprint) | `backend_engine_cbl_java/core/cobol_program_summarizer.py` |
| **Entry point** | `summarize_cobol_program()` (around line 1067) |
| **Workflow** | LangGraph: OrchestratorAgent → SummarizerAgent → blueprint/summary. State and steps are in the same file. |
| **Write to disk** | Same file, around lines **1227–1249**: `summary_path = output_dir / f"{project_name}_program_summary.json"` then `json.dump(summary, f, ...)`. |

So: **program summary is created in `core/cobol_program_summarizer.py`** (both content and the `*_program_summary.json` file).

### B. Analysis pipeline (who calls it)

| Step | Where | What |
|------|--------|------|
| **Stage 3: Summarize program** | `modules/analysis/services/analysis_orchestrator.py` (around lines 206–241) | For each program, sets `summary_output_dir = analysis_output_dir / "summary"`, then calls `self.summarizer.summarize(...)`. |
| **Summarizer wrapper** | `modules/analysis/core/summarizer.py` | `ProgramSummarizer.summarize()` calls `summarize_cobol_program()` from `core/cobol_program_summarizer.py` and maps the result to `program_summary_path`. |
| **Batch flow** | `modules/batch/services/batch_orchestrator.py` | Invokes the analysis orchestrator per file; the summarizer runs as part of that. For **empty files** only, batch orchestrator writes a minimal placeholder summary (around lines 508–524) to `summary_dir / f"{project_name}_program_summary.json"`. |

So: **creation is triggered by the analysis orchestrator** (per program); the actual generation and write happen in **`core/cobol_program_summarizer.py`**.

### C. Other uses (read-only or alternate generation)

- **Wiki file detail API** (read): `api/routers/cobol_conversion_modular.py` — reads `program_dir / "summary" / f"{program_name}_program_summary.json"` (around line 2365).
- **Project DNA / Project Overview** (read): `services/project_dna_service.py`, `services/project_overview_service.py` — glob `*_program_summary.json` to aggregate.
- **Fallback summary (different file):** `services/cobol_summary_service.py` writes `{project_name}_summary.json` (not `_program_summary.json`) when the API summary is generated without IR (e.g. POST `/{project_id}/summary/generate` fallback).

---

## 3. Summary

| Question | Answer |
|----------|--------|
| **Where is the program summary created?** | **`backend_engine_cbl_java/core/cobol_program_summarizer.py`** — in `summarize_cobol_program()`; the JSON file is written in the same function (lines 1227–1249). |
| **Where is the file saved?** | `{output_dir}/{project_name}_program_summary.json`. In batch, `output_dir` is `analysis/analysis/batch_{program_name}/summary/`, so the file is `.../batch_{program_name}/summary/{program_name}_program_summary.json`. |
| **What triggers creation?** | **Analysis orchestrator** (Stage 3) in `modules/analysis/services/analysis_orchestrator.py`, via `modules/analysis/core/summarizer.py` → `summarize_cobol_program()`. |
| **What generates the content?** | LangGraph workflow in `cobol_program_summarizer.py` (OrchestratorAgent + SummarizerAgent, LLM-based). |
