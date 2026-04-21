# DATECALC — Program Summary

> Generated: 2026-04-12T00:29:46.380393  
> Generator: rule_based_summarizer  
> Project: test1  
> Processing Time: 0.0101s

---

## Purpose

Calculates the difference in days between an input date and the current date.

## Overview

DATECALC is a simple command-line COBOL program structured around a single paragraph, CALC-DAYS, which performs the core calculation. It uses four main data records to represent the input date, current date, and the computed difference in days, each broken down into year, month, and day components or integer representations. The program begins execution at CALC-DAYS, where it performs three arithmetic COMPUTE operations to calculate the days difference, followed by a GOBACK statement to terminate. There are no input/output operations or external dependencies, indicating that the program likely relies on pre-initialized data or is intended to be integrated into a larger system. The business logic is straightforward, focusing solely on date arithmetic without any complex branching or error handling. From a modernization perspective, the lack of I/O and external calls simplifies conversion, and the program's low complexity suggests it can be easily refactored or integrated into modern environments without special considerations.

---

## Data Structures

### Records (4)

#### WORK-FIELDS

Level 1 data record with 2 field(s)

| Field | Type | Description |
|-------|------|-------------|
| INPUT-DATE-INT | INTEGER | PIC 9 ( 8 ) |
| CURRENT-DATE-INT | INTEGER | PIC 9 ( 8 ) |
#### LS-INPUT-DATE

Level 1 data record with 3 field(s)

| Field | Type | Description |
|-------|------|-------------|
| LS-INPUT-YEAR | INTEGER | PIC 9 ( 4 ) |
| LS-INPUT-MONTH | INTEGER | PIC 9 ( 2 ) |
| LS-INPUT-DAY | INTEGER | PIC 9 ( 2 ) |
#### LS-CURRENT-DATE

Level 1 data record with 3 field(s)

| Field | Type | Description |
|-------|------|-------------|
| LS-CURR-YEAR | INTEGER | PIC 9 ( 4 ) |
| LS-CURR-MONTH | INTEGER | PIC 9 ( 2 ) |
| LS-CURR-DAY | INTEGER | PIC 9 ( 2 ) |
#### LS-DAYS-DIFF

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| LS-DAYS-DIFF | INTEGER | PIC S9 ( 8 ) |

### Key Variables (4)

- **WORK-FIELDS** — GROUP — Level 1 record
- **LS-INPUT-DATE** — GROUP — Level 1 record
- **LS-CURRENT-DATE** — GROUP — Level 1 record
- **LS-DAYS-DIFF** — GROUP — Level 1 record

---

## Control Flow

**Entry Point:** CALC-DAYS

Program execution starts at CALC-DAYS.

### Paragraphs (1)

| Paragraph | Statements | Details |
|-----------|------------|---------|
| CALC-DAYS | 4 | Contains 4 statement(s): 3 COMPUTE, 1 GOBACK |

---

## I/O Operations



_No I/O operations detected._

---

## Dependencies




_No external dependencies detected._

---

## Business Logic

- Arithmetic/calculation logic (3 operations)

---

## Complexity Assessment

**Level:** Low

**Factors:**
- Simple program structure

---

## Conversion Notes

- No special conversion considerations identified
