# DATEDAYS — Program Summary

> Generated: 2026-04-21T14:16:36.788169  
> Generator: rule_based_summarizer  
> Project: test1  
> Processing Time: 0.0328s

---

## Purpose

Calculates and displays the difference in days between an input date and the current date by calling an external date calculation program.

## Overview

DATEDAYS is a simple command-line COBOL utility that begins execution at the MAIN-LOGIC paragraph. It accepts user input for a date (year, month, day) and retrieves the current date, storing both in structured data records. The program then calls an external subprogram, DATECALC, to compute the difference in days between the input date and the current date. The result, stored as a signed numeric field, is conditionally processed and displayed to the user. The program uses three main data records to manage input, current date, and working fields, including a signed integer for the day difference and a string for display formatting. With only one paragraph and straightforward control flow, the program features minimal branching and simple I/O operations (ACCEPT and DISPLAY). Conversion considerations include careful handling of the signed numeric field to ensure correct sign representation during modernization or migration.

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
