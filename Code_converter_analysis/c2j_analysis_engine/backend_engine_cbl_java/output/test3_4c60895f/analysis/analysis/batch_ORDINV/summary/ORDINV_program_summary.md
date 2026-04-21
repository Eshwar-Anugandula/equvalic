# ORDINV — Program Summary

> Generated: 2026-04-17T20:55:36.195327  
> Generator: rule_based_summarizer  
> Project: test3  
> Processing Time: 0.0508s

---

## Purpose

ORDINV is a batch COBOL program that processes order records by validating inventory, updating order statuses, and managing backorders using embedded SQL operations.

## Overview

The ORDINV program begins execution at the 0000-MAIN-PROCESS paragraph and orchestrates a sequence of operations including initialization, reading orders, processing inventory checks, updating inventory, inserting order statuses, handling backorders, writing updated orders, and finalizing the batch run. It manages 14 data records with 35 fields, including key structures for valid orders, updated orders, SQL return codes, and various working storage variables for counters, flags, and dates. The program performs 11 embedded SQL statements such as SELECT, INSERT, UPDATE, COMMIT, and ROLLBACK to interact with a DB2 database, ensuring transactional integrity and concurrency control. Business logic includes conditional branching to handle inventory availability and order status updates, arithmetic calculations for quantities, and string manipulations for date formatting. File I/O operations involve reading from a valid order file and writing to an updated order file, with careful handling of file statuses and end-of-file conditions. Conversion considerations highlight the need for precise sign handling on numeric fields, mapping embedded SQL to modern data access frameworks like Spring JDBC or JPA, and translating level-88 condition names into boolean methods or enums for improved readability and maintainability.

---

## Data Structures

### Records (14)

#### VALID-ORDER-RECORD

Level 1 data record with 6 field(s)

| Field | Type | Description |
|-------|------|-------------|
| VO-ORDER-ID | STRING | PIC X ( 10 ) |
| VO-CUSTOMER-ID | STRING | PIC X ( 10 ) |
| VO-PRODUCT-ID | STRING | PIC X ( 10 ) |
| VO-QUANTITY | INTEGER | PIC 9 ( 5 ) |
| VO-ORDER-DATE | STRING | PIC X ( 10 ) |
| FILLER-1 | STRING | PIC X ( 155 ) |
#### UPDATED-RECORD

Level 1 data record with 8 field(s)

| Field | Type | Description |
|-------|------|-------------|
| UPD-ORDER-ID | STRING | PIC X ( 10 ) |
| UPD-CUSTOMER-ID | STRING | PIC X ( 10 ) |
| UPD-PRODUCT-ID | STRING | PIC X ( 10 ) |
| UPD-QUANTITY | INTEGER | PIC 9 ( 5 ) |
| UPD-ORDER-DATE | STRING | PIC X ( 10 ) |
| UPD-STATUS | STRING | PIC X ( 10 ) |
| UPD-PROCESS-DATE | STRING | PIC X ( 10 ) |
| FILLER-2 | STRING | PIC X ( 195 ) |
#### SQL-RETURN-CODES

Level 1 data record with 5 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-SUCCESS | INTEGER | PIC S9 ( 4 ) |
| SQL-NOT-FOUND | INTEGER | PIC S9 ( 4 ) |
| SQL-DUPLICATE | INTEGER | PIC S9 ( 4 ) |
| SQL-DEADLOCK | INTEGER | PIC S9 ( 4 ) |
| SQL-TIMEOUT | INTEGER | PIC S9 ( 4 ) |
#### WS-FILE-STATUS

Level 1 data record with 2 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-VALID-STATUS | STRING | PIC XX |
| WS-UPDATE-STATUS | STRING | PIC XX |
#### WS-COUNTERS

Level 1 data record with 3 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-ORDERS-PROC | INTEGER | PIC 9 ( 7 ) |
| WS-ORDERS-SUCCESS | INTEGER | PIC 9 ( 7 ) |
| WS-ORDERS-FAILED | INTEGER | PIC 9 ( 7 ) |
#### WS-EOF-FLAG

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-EOF-FLAG | STRING | PIC X |
#### WS-CURRENT-DATE

Level 1 data record with 3 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-CURR-YEAR | INTEGER | PIC 9 ( 4 ) |
| WS-CURR-MONTH | INTEGER | PIC 9 ( 2 ) |
| WS-CURR-DAY | INTEGER | PIC 9 ( 2 ) |
#### WS-FORMATTED-DATE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-FORMATTED-DATE | STRING | PIC X ( 10 ) |
#### SQL-ORDER-ID

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-ORDER-ID | STRING | PIC X ( 10 ) |
#### SQL-PRODUCT-ID

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-PRODUCT-ID | STRING | PIC X ( 10 ) |
#### SQL-QUANTITY

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-QUANTITY | INTEGER | PIC S9 ( 5 ) |
#### SQL-AVAILABLE-QTY

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-AVAILABLE-QTY | INTEGER | PIC S9 ( 5 ) |
#### SQL-ORDER-STATUS

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-ORDER-STATUS | STRING | PIC X ( 10 ) |
#### SQL-PROCESS-DATE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-PROCESS-DATE | STRING | PIC X ( 10 ) |

### Key Variables (14)

- **VALID-ORDER-RECORD** — GROUP — Level 1 record
- **UPDATED-RECORD** — GROUP — Level 1 record
- **SQL-RETURN-CODES** — GROUP — Level 1 record
- **WS-FILE-STATUS** — GROUP — Level 1 record
- **WS-COUNTERS** — GROUP — Level 1 record
- **WS-EOF-FLAG** — GROUP — Level 1 record
- **WS-CURRENT-DATE** — GROUP — Level 1 record
- **WS-FORMATTED-DATE** — GROUP — Level 1 record
- **SQL-ORDER-ID** — GROUP — Level 1 record
- **SQL-PRODUCT-ID** — GROUP — Level 1 record
- **SQL-QUANTITY** — GROUP — Level 1 record
- **SQL-AVAILABLE-QTY** — GROUP — Level 1 record
- **SQL-ORDER-STATUS** — GROUP — Level 1 record
- **SQL-PROCESS-DATE** — GROUP — Level 1 record

---

## Control Flow

**Entry Point:** 0000-MAIN-PROCESS

Program execution starts at 0000-MAIN-PROCESS.

### Paragraphs (10)

| Paragraph | Statements | Details |
|-----------|------------|---------|
| 0000-MAIN-PROCESS | 4 | Contains 4 statement(s): 3 PERFORM, 1 STOP |
| 1000-INITIALIZE | 6 | Contains 6 statement(s): 1 ACCEPT, 1 DISPLAY, 2 OPEN, 1 PERFORM, 1 STRING |
| 1100-READ-ORDER | 1 | Contains 1 statement(s): 1 READ |
| 2000-PROCESS-ORDERS | 3 | Contains 3 statement(s): 3 PERFORM |
| 2100-CHECK-INVENTORY | 5 | Contains 5 statement(s): 1 CONTINUE, 1 IF, 2 MOVE, 1 SQL, (2 branches) |
| 2200-UPDATE-INVENTORY | 5 | Contains 5 statement(s): 1 COMPUTE, 1 CONTINUE, 1 IF, 2 SQL |
| 2300-INSERT-ORDER-STATUS | 7 | Contains 7 statement(s): 1 CONTINUE, 1 IF, 2 MOVE, 3 SQL, (2 branches) |
| 2400-INSERT-BACKORDER | 6 | Contains 6 statement(s): 1 CONTINUE, 1 IF, 2 MOVE, 2 SQL |
| 2500-WRITE-UPDATED-ORDER | 8 | Contains 8 statement(s): 7 MOVE, 1 WRITE |
| 3000-FINALIZE | 6 | Contains 6 statement(s): 2 CLOSE, 4 DISPLAY |

---

## I/O Operations


### Operations

- READ (1x)
- WRITE (1x)
- OPEN (2x)
- CLOSE (2x)
- DISPLAY (5x)
- ACCEPT (1x)


---

## Dependencies


### File Dependencies
- VALID-ORDER-FILE
- UPDATED-FILE

### External Dependencies
- DB2
- COPYBOOK:SQLCODES


---

## Business Logic

- Arithmetic/calculation logic (4 operations)
- Conditional/business rule processing (6 branches)
- File I/O processing (2 operations)
- SQL SELECT
- SQL INSERT
- SQL INCLUDE
- SQL COMMIT
- SQL ROLLBACK
- SQL UPDATE
- SQL BEGIN
- SQL END
- Iterative processing with 10 PERFORM calls
- String manipulation (1 operations)

---

## Complexity Assessment

**Level:** Medium

**Factors:**
- 71 total statements (moderate)
- 35 data fields (moderate)
- 6 conditional branches (moderate)
- 11 SQL statements (high)

---

## Conversion Notes

- 5 signed numeric field(s) need careful sign handling
- Embedded SQL requires Spring JDBC or JPA mapping
- 1 level-88 condition name(s) - map to boolean methods or enum
