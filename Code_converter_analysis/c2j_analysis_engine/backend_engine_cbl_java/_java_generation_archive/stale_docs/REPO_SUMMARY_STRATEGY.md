# Repo-Level Summary (LLM) – Strategy & Context-Length Handling

**Goal:** Generate one LLM-written narrative answering “what does this repo do?” using all per-program summaries (purpose + overview), and handle context length when the combined input is large.

---

## 1. Input Source

- **From:** All per-program summary files in the project.
- **Path pattern:** `{project_dir}/analysis/analysis/batch_*/summary/*_program_summary.json`
- **Fields to use per program:** `program_name`, `purpose`, `overview` only (ignore data_structures, blueprint, etc. to keep input small).
- **Format per program (for the prompt):**
  ```
  ## PROGRAM_NAME
  Purpose: <purpose>
  Overview: <overview>
  ```
- **Rough size:** ~200–600 tokens per program (purpose 1–2 sentences, overview 1 paragraph). So 100 programs ≈ 20k–60k tokens; 500 programs ≈ 100k–300k tokens.

---

## 2. Context-Length Strategy (Clever Handling)

Assume a **context budget** for the “repo summary” model (e.g. 128k total; reserve ~6k for system prompt + user prompt + output). So **available for program summaries ≈ 100k–120k tokens** (or lower if you use a smaller model).

### Option A: Single pass (small/medium repos)

- **When:** Total input (all purpose + overview texts) ≤ **token threshold** (e.g. 80k tokens).
- **How:** One LLM call with:
  - System: “You are summarizing a COBOL repository. Given the following per-program summaries, write a single concise repo-level summary (what this codebase does, main themes, how programs relate).”
  - User: concatenation of all “## PROGRAM_NAME / Purpose / Overview” blocks.
- **Output:** One repo summary (e.g. 2–4 sentences or one short paragraph).
- **Pros:** Simple, one call, best quality.  
- **Cons:** Fails or truncates if repo is large.

### Option B: Map-reduce (large repos)

- **When:** Total input **> token threshold** (e.g. > 80k tokens).
- **How:**
  1. **Chunk:** Split the list of program summaries into chunks. Each chunk’s text ≤ **chunk_token_limit** (e.g. 40k tokens). Chunk by **program boundary** (do not split a program’s text across chunks).
  2. **Map:** For each chunk, one LLM call: “Given these program summaries, write a short **chunk summary** (what this subset of programs does, main themes).” Output: 1–3 sentences per chunk.
  3. **Reduce:** Single LLM call with **only the chunk summaries** as input (plus instruction): “These are summaries of different parts of the same COBOL repository. Synthesize them into one repo-level summary (what the whole codebase does, main themes, how the parts relate).”
- **Pros:** Handles arbitrarily large repos; final summary sees “the whole picture” via chunk summaries.  
- **Cons:** More LLM calls (number of chunks + 1).

### Option C: Hybrid (recommended)

- **Step 1 – Estimate:** Compute total token count (or character count ÷ 4) of all “program_name + purpose + overview” texts.
- **Step 2 – Branch:**
  - If total ≤ **single_pass_threshold** (e.g. 80k tokens) → **Single pass** (Option A).
  - If total > single_pass_threshold → **Map-reduce** (Option B).
- **Step 3 – Token limits:**
  - Single pass: cap input at 80k tokens (if somehow over); truncate from the **end** (or drop lowest-priority programs) only if needed.
  - Map-reduce: chunk_token_limit = e.g. 40k tokens per chunk so that (number of chunks × 2k) + 4k ≤ model context for the reduce step.

### Token estimation (no model call)

- Use a **simple estimator:** e.g. `len(text) / 4` for English, or `tiktoken` if available. No need for exact tokenization for the threshold check; a safe upper bound is enough (e.g. char_count / 3).

---

## 3. Prompt Design (Concise)

**Single-pass system prompt (example):**
```
You are summarizing a COBOL repository. Below are per-program summaries (purpose and overview) for every program in the project.
Write one short repo-level summary (2–5 sentences) that describes:
1. What this codebase is for overall.
2. Main themes (e.g. batch reporting, date utilities, CICS transactions).
3. How the main programs relate.
Be concise and factual. Output only the repo summary, no preamble.
```

**Map step (per chunk):**
```
Below are per-program summaries for a subset of programs from one COBOL repository.
Write a short chunk summary (1–3 sentences): what this subset does and its main theme.
Output only the chunk summary.
```

**Reduce step:**
```
Below are summaries of different parts of the same COBOL repository (each line is one “part”).
Synthesize them into one repo-level summary (2–5 sentences): what the whole codebase does, main themes, how the parts relate.
Output only the final repo summary.
```

---

## 4. Where in the Pipeline

- **When:** After **all** per-program summaries exist for the project (i.e. after Stage 3 summarization for every file).
- **Where:** In the **batch orchestrator**, add a new stage that runs **once per project** after Stage 6 (unified blueprint) or as part of Stage 6:
  - **Stage 6b (or 7): Generate repo summary**
  - Input: project_dir, list of batch_* summary dirs (or glob `batch_*/summary/*_program_summary.json`).
  - Steps: collect (program_name, purpose, overview) → estimate tokens → single-pass or map-reduce → write output.
- **No dependency on JCL/classification** for the narrative; classification can still be used later in the UI alongside the repo summary.

---

## 5. Output Artifact

- **Path:** `{project_dir}/analysis/unified/repo_summary.json` (or alongside `classification_report.json`).
- **Shape (example):**
  ```json
  {
    "repo_summary": "This repository contains date-calculation utilities for mainframe batch. DATECALC computes day difference between two dates; DATEDAYS ... The codebase is used for ...",
    "generated_at": "2026-02-21T12:00:00Z",
    "strategy_used": "single_pass",
    "program_count": 2,
    "token_estimate_input": 450
  }
  ```
- **Optional:** If map-reduce was used, add `"chunk_count": 3` and keep `strategy_used: "map_reduce"` for debugging.

---

## 6. Edge Cases

| Case | Handling |
|------|----------|
| **No program summaries** | Skip repo summary; write `repo_summary.json` with `repo_summary: null` and `error: "No program summaries found"` or do not create file. |
| **One program** | Single pass with one block; LLM still asked for “repo” summary (will describe the single program as the repo). |
| **All summaries empty** | If every purpose/overview is empty, still call LLM with “The following programs have no description: P1, P2, …” and ask for a one-sentence placeholder, or set repo_summary to null. |
| **Very large repo (e.g. 2000 programs)** | Map-reduce with e.g. 40k-token chunks → ~20–30 chunks → 20–30 map calls + 1 reduce. Consider caching chunk summaries if you re-run. |
| **Model context smaller than 128k** | Lower single_pass_threshold and chunk_token_limit (e.g. 32k / 24k for a 32k model). |

---

## 7. Implementation Checklist (High Level)

1. **Collector:** Function that, given project_dir, globs all `*_program_summary.json`, reads `program_name`, `purpose`, `overview`, returns list of dicts and total char/token estimate.
2. **Tokenizer/estimator:** Simple token estimate (e.g. chars/4) or tiktoken; configurable `single_pass_threshold` and `chunk_token_limit`.
3. **Single-pass path:** Build one user message (all programs), call LLM, parse one block of text as repo_summary.
4. **Map-reduce path:** Split list into chunks by token count; for each chunk build map prompt and call LLM; collect chunk summaries; build reduce prompt and call LLM; final answer = repo_summary.
5. **Orchestrator:** After Stage 6 (or when all analyses are done), call “generate repo summary”; write `repo_summary.json` to `analysis/unified/`.
6. **API:** Include `repo_summary` in existing overview response (e.g. GET `/cobol/{id}/overview`) by reading `repo_summary.json` if present.
7. **Frontend:** Show `repo_summary` at top of Project Summary / Overview tab (in addition to existing overview content).

---

## 8. Config (Suggested)

- `repo_summary.single_pass_threshold_tokens`: 80000  
- `repo_summary.chunk_token_limit`: 40000  
- `repo_summary.max_output_tokens`: 500  
- Use same LLM as program summaries (e.g. from existing llm_config) for consistency.

---

This gives you Option A (all per-program summaries) with **context handled** by a hybrid single-pass vs map-reduce strategy and clear placement in the pipeline and API.
