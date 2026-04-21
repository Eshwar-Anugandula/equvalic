# ORDVAL — Program Summary

> Generated: 2026-04-19T08:35:00.050097  
> Generator: rule_based_summarizer  
> Project: test3  
> Processing Time: 0.0763s

---

## Purpose

ORDVAL is a batch COBOL program that processes order records by validating customer information via embedded SQL and segregating valid and error orders into separate output files.

## Overview

The program ORDVAL begins execution at the 0000-MAIN-PROCESS paragraph and follows a structured flow involving initialization, reading orders, processing each order, validating customers through embedded SQL queries, and writing results to either valid or error order files. It manages multiple data records including ORDER-RECORD, VALID-ORDER-RECORD, ERROR-ORDER-RECORD, and INVENTORY-STRUCTURE, facilitating detailed order and inventory data handling. The business logic includes conditional checks and arithmetic operations to validate orders and update counters for processed, valid, and error records. External dependencies include DB2 for database access and copybooks for shared data structures, which must be considered during modernization. The program uses four embedded SQL statements, requiring careful conversion to modern data access frameworks such as Spring JDBC or JPA. File I/O operations are performed on three files: ORDER-FILE, VALID-ORDER-FILE, and ERROR-ORDER-FILE, with appropriate open, read, write, and close operations. Conversion considerations include mapping level-88 condition names to boolean methods or enums to improve code readability and maintainability in the target environment.

---

## Data Structures

### Records (12)

#### ORDER-RECORD

Level 1 data record with 6 field(s)

| Field | Type | Description |
|-------|------|-------------|
| ORD-ORDER-ID | STRING | PIC X ( 10 ) |
| ORD-CUSTOMER-ID | STRING | PIC X ( 10 ) |
| ORD-PRODUCT-ID | STRING | PIC X ( 10 ) |
| ORD-QUANTITY | INTEGER | PIC 9 ( 5 ) |
| ORD-ORDER-DATE | STRING | PIC X ( 10 ) |
| FILLER-1 | STRING | PIC X ( 155 ) |
#### VALID-ORDER-RECORD

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| VALID-ORDER-RECORD | STRING | PIC X ( 200 ) |
#### ERROR-ORDER-RECORD

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| ERROR-ORDER-RECORD | STRING | PIC X ( 200 ) |
#### ORDER-STRUCTURE

Level 1 data record with 8 field(s)

| Field | Type | Description |
|-------|------|-------------|
| OS-ORDER-ID | STRING | PIC X ( 10 ) |
| OS-CUSTOMER-ID | STRING | PIC X ( 10 ) |
| OS-PRODUCT-ID | STRING | PIC X ( 10 ) |
| OS-QUANTITY | INTEGER | PIC 9 ( 5 ) |
| OS-ORDER-DATE | STRING | PIC X ( 10 ) |
| OS-ORDER-AMOUNT | DECIMAL | PIC 9 ( 7 ) V99 |
| OS-CURRENCY | STRING | PIC X ( 3 ) |
| FILLER-2 | STRING | PIC X ( 143 ) |
#### INVENTORY-STRUCTURE

Level 1 data record with 7 field(s)

| Field | Type | Description |
|-------|------|-------------|
| INV-PRODUCT-ID | STRING | PIC X ( 10 ) |
| INV-PRODUCT-NAME | STRING | PIC X ( 50 ) |
| INV-AVAILABLE-QTY | INTEGER | PIC 9 ( 7 ) |
| INV-RESERVED-QTY | INTEGER | PIC 9 ( 7 ) |
| INV-REORDER-LEVEL | INTEGER | PIC 9 ( 5 ) |
| INV-UNIT-PRICE | DECIMAL | PIC 9 ( 7 ) V99 |
| FILLER-3 | STRING | PIC X ( 108 ) |
#### WS-FILE-STATUS

Level 1 data record with 3 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-ORDER-STATUS | STRING | PIC XX |
| WS-VALID-STATUS | STRING | PIC XX |
| WS-ERROR-STATUS | STRING | PIC XX |
#### WS-COUNTERS

Level 1 data record with 3 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-ORDERS-READ | INTEGER | PIC 9 ( 7 ) |
| WS-ORDERS-VALID | INTEGER | PIC 9 ( 7 ) |
| WS-ORDERS-ERROR | INTEGER | PIC 9 ( 7 ) |
#### WS-EOF-FLAG

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-EOF-FLAG | STRING | PIC X |
#### WS-CUSTOMER-FOUND

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-CUSTOMER-FOUND | STRING | PIC X |
#### SQL-CUSTOMER-ID

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-CUSTOMER-ID | STRING | PIC X ( 10 ) |
#### SQL-CUSTOMER-NAME

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-CUSTOMER-NAME | STRING | PIC X ( 50 ) |
#### SQL-CUSTOMER-STATUS

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SQL-CUSTOMER-STATUS | STRING | PIC X ( 1 ) |

### Key Variables (12)

- **ORDER-RECORD** — GROUP — Level 1 record
- **VALID-ORDER-RECORD** — GROUP — Level 1 record
- **ERROR-ORDER-RECORD** — GROUP — Level 1 record
- **ORDER-STRUCTURE** — GROUP — Level 1 record
- **INVENTORY-STRUCTURE** — GROUP — Level 1 record
- **WS-FILE-STATUS** — GROUP — Level 1 record
- **WS-COUNTERS** — GROUP — Level 1 record
- **WS-EOF-FLAG** — GROUP — Level 1 record
- **WS-CUSTOMER-FOUND** — GROUP — Level 1 record
- **SQL-CUSTOMER-ID** — GROUP — Level 1 record
- **SQL-CUSTOMER-NAME** — GROUP — Level 1 record
- **SQL-CUSTOMER-STATUS** — GROUP — Level 1 record

---

## Control Flow

**Entry Point:** 0000-MAIN-PROCESS

Program execution starts at 0000-MAIN-PROCESS.

### Paragraphs (8)

| Paragraph | Statements | Details |
|-----------|------------|---------|
| 0000-MAIN-PROCESS | 4 | Contains 4 statement(s): 3 PERFORM, 1 STOP |
| 1000-INITIALIZE | 5 | Contains 5 statement(s): 1 DISPLAY, 3 OPEN, 1 PERFORM |
| 1100-READ-ORDER | 1 | Contains 1 statement(s): 1 READ |
| 2000-PROCESS-ORDERS | 3 | Contains 3 statement(s): 1 IF, 2 PERFORM, (2 branches) |
| 2100-VALIDATE-CUSTOMER | 5 | Contains 5 statement(s): 1 CONTINUE, 1 IF, 2 MOVE, 1 SQL |
| 2200-WRITE-VALID-ORDER | 2 | Contains 2 statement(s): 1 ADD, 1 WRITE |
| 2300-WRITE-ERROR-ORDER | 2 | Contains 2 statement(s): 1 ADD, 1 WRITE |
| 3000-FINALIZE | 7 | Contains 7 statement(s): 3 CLOSE, 4 DISPLAY |

---

## I/O Operations


### Operations

- READ (1x)
- WRITE (2x)
- OPEN (3x)
- CLOSE (3x)
- DISPLAY (5x)


---

## Dependencies


### File Dependencies
- ORDER-FILE
- VALID-ORDER-FILE
- ERROR-ORDER-FILE

### External Dependencies
- DB2
- COPYBOOK:INVSTRUC
- COPYBOOK:ORDSTRUC


---

## Business Logic

- Arithmetic/calculation logic (2 operations)
- Conditional/business rule processing (3 branches)
- File I/O processing (3 operations)
- SQL SELECT
- SQL INCLUDE
- SQL END
- SQL BEGIN
- Iterative processing with 8 PERFORM calls

---

## Complexity Assessment

**Level:** Low

**Factors:**
- 34 data fields (moderate)
- 4 SQL statements

---

## Conversion Notes

- Embedded SQL requires Spring JDBC or JPA mapping
- 2 level-88 condition name(s) - map to boolean methods or enum
