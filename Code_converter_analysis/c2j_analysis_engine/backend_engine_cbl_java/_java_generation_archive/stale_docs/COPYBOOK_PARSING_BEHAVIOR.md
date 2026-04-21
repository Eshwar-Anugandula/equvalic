# Copybook Parsing Behavior

## Short answer

**Copybooks are parsed only when they are used in a COBOL program** (via `COPY`). They are **not** parsed as standalone files to produce their own AST/IR/summary.

---

## What actually happens

### 1. File discovery (Stage 1)

- **FileDiscoveryService** scans the source directory (e.g. `output/testing_multiple` or your uploaded folder).
- It classifies files by extension:
  - **Programs:** `.cob`, `.cbl`, `.cobol`
  - **Copybooks:** `.cpy`, `.copy`
  - **JCL:** `.jcl`, `.job`
- It returns separate lists: `files['programs']`, `files['copybooks']`, `files['jcl']`.
- So copybook **files** are discovered and counted, but that is only for reporting and Stage 4 count.

### 2. Analysis pipeline (Stage 2)

- **Only programs** are sent through the full analysis (parse → AST → IR → summary).
- Each program is parsed with `source_file_path` set to that program’s path (e.g. `.../testing_multiple/PROG.cbl`).
- **Copybook files are not** passed to `analyze_cobol()` as separate inputs. There is no “parse this copybook by itself” step.

### 3. When a program is parsed

- The parser (ANTLR/Proleap) runs a **preprocessor** before building the AST.
- The preprocessor:
  - Reads the **program** source.
  - When it sees a `COPY copybook-name` (or `COPY copybook-name. REPLACING ...`), it:
    - Resolves the copybook **file** by name (e.g. `copybook-name.cpy` / `.cbl`) in a set of search paths.
    - Search paths include: the program’s directory, parent directories (up to a limit), and any configured `copybook_paths`.
  - **Loads the copybook file from disk** and **inlines its content** in place of the `COPY` statement (with optional REPLACING).
  - Recursively preprocesses the inlined copybook (so nested COPYs in the copybook are also expanded).
- The **result** is one expanded source text (program + all inlined copybooks). That expanded text is what gets parsed to AST and then to IR.
- So a copybook is “parsed” only as part of that expanded text when some program that references it is parsed.

### 4. Stage 4 “Copybook resolution”

- In the current implementation, Stage 4 only **counts** the copybooks from the discovery list.
- It does **not** parse copybooks as standalone units or produce separate copybook ASTs/IRs.

---

## Summary table

| Question | Answer |
|----------|--------|
| Are copybook files discovered? | Yes (by extension `.cpy` / `.copy`). |
| Are copybooks parsed as standalone files (own AST/IR)? | **No.** |
| When are copybooks parsed? | **Only when a COBOL program that contains `COPY copybook-name` is parsed.** The preprocessor loads the copybook file and inlines it into the program source before parsing. |
| Where does resolution happen? | In the preprocessor (`cobol_preprocessor.py`), during program parsing, using the program’s directory and configured copybook paths. |

So for your output under `.../output/testing_multiple`: **copybooks are only involved when a program in that run uses them via `COPY`**. They are not parsed directly as separate artifacts.
