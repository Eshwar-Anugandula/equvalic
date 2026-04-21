# DATEDAYS — Program Summary

> Generated: 2026-04-10T00:22:21.669603  
> Generator: rule_based_summarizer  
> Project: test1  
> Processing Time: 0.0733s

---

## Purpose

Calculates and displays the difference in days between a user-input date and the current date by calling an external date calculation program.

## Overview

DATEDAYS is a simple command-line COBOL utility that begins execution at the MAIN-LOGIC paragraph. It accepts a date input from the user and retrieves the current date, storing these in structured data records INPUT-DATE and CURRENT-DATE-DATA respectively. The program then calls an external subprogram, DATECALC, to compute the difference in days between the two dates. The result, stored in a signed numeric field within WORK-FIELDS, is conditionally processed and displayed to the user. The program includes basic control flow with conditional branching to handle different scenarios based on the calculation outcome. It performs input/output operations using ACCEPT and DISPLAY statements and terminates gracefully with a STOP statement. Conversion considerations include careful handling of the signed numeric field representing the day difference to ensure data integrity during modernization.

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
