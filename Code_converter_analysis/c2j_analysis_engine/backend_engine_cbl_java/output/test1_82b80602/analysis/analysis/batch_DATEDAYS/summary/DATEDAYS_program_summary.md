# DATEDAYS — Program Summary

> Generated: 2026-04-11T23:24:48.134353  
> Generator: rule_based_summarizer  
> Project: test1  
> Processing Time: 0.0121s

---

## Purpose

Calculates and displays the difference in days between a user-input date and the current date by calling an external date calculation program.

## Overview

DATEDAYS is a simple command-line COBOL program structured around a single paragraph, MAIN-LOGIC, which orchestrates the program flow. It defines three main data records: INPUT-DATE for capturing the user-entered year, month, and day; CURRENT-DATE-DATA for storing the current system date; and WORK-FIELDS for holding the computed days difference and a formatted display string. The program begins by accepting input from the user, then calls the external DATECALC program to compute the difference in days between the input date and the current date. After receiving the result, it conditionally processes the output to format and display the days difference. The program includes basic conditional branching to handle different scenarios and terminates gracefully after displaying the results. Notably, the signed numeric field representing the days difference requires careful handling during modernization to preserve sign integrity and avoid data corruption.

---

## Data Structures

### Records (3)

#### INPUT-DATE

Level 1 data record with 3 field(s)

| Field | Type | Description |
|-------|------|-------------|
| INPUT-YEAR | INTEGER | PIC 9 ( 4 ) |
| INPUT-MONTH | INTEGER | PIC 9 ( 2 ) |
| INPUT-DAY | INTEGER | PIC 9 ( 2 ) |
#### CURRENT-DATE-DATA

Level 1 data record with 3 field(s)

| Field | Type | Description |
|-------|------|-------------|
| CURR-YEAR | INTEGER | PIC 9 ( 4 ) |
| CURR-MONTH | INTEGER | PIC 9 ( 2 ) |
| CURR-DAY | INTEGER | PIC 9 ( 2 ) |
#### WORK-FIELDS

Level 1 data record with 2 field(s)

| Field | Type | Description |
|-------|------|-------------|
| DAYS-DIFFERENCE | INTEGER | PIC S9 ( 8 ) |
| DISPLAY-DAYS | STRING | PIC - ( 7 ) 9 |

### Key Variables (3)

- **INPUT-DATE** — GROUP — Level 1 record
- **CURRENT-DATE-DATA** — GROUP — Level 1 record
- **WORK-FIELDS** — GROUP — Level 1 record

---

## Control Flow

**Entry Point:** MAIN-LOGIC

Program execution starts at MAIN-LOGIC.

### Paragraphs (1)

| Paragraph | Statements | Details |
|-----------|------------|---------|
| MAIN-LOGIC | 11 | Contains 11 statement(s): 2 ACCEPT, 1 CALL, 5 DISPLAY, 1 IF, 1 MOVE, 1 STOP, (3 branches) |

---

## I/O Operations


### Operations

- DISPLAY (8x)
- ACCEPT (2x)


---

## Dependencies

### Called Programs
- DATECALC




---

## Business Logic

- Conditional/business rule processing (3 branches)
- Subprogram delegation (1 CALL statements)

---

## Complexity Assessment

**Level:** Low

**Factors:**
- Simple program structure

---

## Conversion Notes

- 1 signed numeric field(s) need careful sign handling
