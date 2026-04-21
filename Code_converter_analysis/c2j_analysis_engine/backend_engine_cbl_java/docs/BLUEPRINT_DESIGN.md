# Blueprint Design — Per-Program vs Unified

**Reference:** RCA_CONSIDERATIONS_FROM_ARTIFACT_FINDINGS.md § 3.1  
**Purpose:** Clarify the relationship between per-program blueprints and the unified blueprint.

---

## Per-Program Blueprints

Per-program blueprints (`batch_*/summary/blueprint.json`) are **pre-unification views** of a single COBOL program. They are generated during Stage 2 (per-program analysis) before project-level dependency resolution and blueprint aggregation.

### Characteristics

- **Scope:** One program only
- **Entities:** May show copybook-derived entities (e.g. AccountRecord, InquiryResponse) in **program-specific packages**
- **Use case:** Debugging, per-program inspection, early validation

### Why program-specific packages?

When the analysis runs per-program, it does not yet know which entities will be shared across the project. Copybook-derived entities are initially assigned to the program’s package. This is intentional and temporary.

---

## Unified Blueprint

The unified blueprint (`analysis/unified/blueprint.json`) is the **final, consolidated blueprint** used for code generation. It is produced in Stage 6 after:

1. Cross-file dependency resolution
2. Layout-aware entity deduplication
3. Shared-module classification

### Characteristics

- **Scope:** Entire project
- **Entities:** Shared entities (copybooks, common records) are placed in **shared-module** packages
- **Use case:** Java code generation, generation manifest

---

## Alignment

| Aspect            | Per-Program                     | Unified                          |
|-------------------|---------------------------------|----------------------------------|
| Entity packages   | Program-specific                 | Shared-module for copybooks      |
| Naming            | Program-qualified (e.g. DatecalcWorkFields) | Same after RCA 1.4 fix   |
| When generated    | Stage 2                         | Stage 6                          |

Per-program blueprints are not intended to match the unified blueprint exactly. They are intermediate artifacts. The unified blueprint is the source of truth for codegen.

---

## No Code Change Required

This design is intentional. Documenting it here (per RCA 3.1) avoids confusion when comparing per-program vs unified blueprints.
