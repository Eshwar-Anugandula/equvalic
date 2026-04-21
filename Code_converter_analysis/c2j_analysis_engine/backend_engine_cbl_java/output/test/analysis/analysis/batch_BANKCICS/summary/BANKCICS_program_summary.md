# BANKCICS — Program Summary

> Generated: 2026-04-09T17:23:51.998795  
> Generator: rule_based_summarizer  
> Project: test  
> Processing Time: 0.0582s

---

## Purpose

Processes online banking transactions using CICS commands to manage customer inquiries, credit checks, and transaction updates.

## Overview

BANKCICS is a CICS-based COBOL online transaction processing program structured into 12 paragraphs, beginning execution at 0000-MAIN-PROCESS. It handles customer requests by reading customer records, performing credit limit checks, processing transactions, updating balances, and writing transaction records, all coordinated through 9 CICS commands including READ, RECEIVE, SEND, and WRITE. The program uses 21 data records with 40 fields, including detailed customer and transaction records, and maintains state through working storage variables such as retry counts and error flags. Business logic involves arithmetic calculations, conditional branching for business rules, and iterative processing with multiple PERFORM calls. External dependencies are limited to CICS, which facilitates communication and transaction control, including commit and rollback operations. For modernization, the program's CICS online interaction can be mapped to RESTful services, and condition names can be converted to boolean methods or enums to improve maintainability and integration with modern architectures.

---

## Data Structures

### Records (21)

#### CUSTOMER-RECORD

Level 1 data record with 7 field(s)

| Field | Type | Description |
|-------|------|-------------|
| CUST-ID | STRING | PIC X ( 10 ) |
| CUST-NAME | STRING | PIC X ( 30 ) |
| CUST-ADDRESS | STRING | PIC X ( 50 ) |
| CUST-PHONE | STRING | PIC X ( 15 ) |
| CUST-BALANCE | DECIMAL | PIC 9 ( 7 ) V99 |
| CUST-STATUS | STRING | PIC X ( 01 ) |
| CUST-LAST-UPDATE | STRING | PIC X ( 10 ) |
#### TRANSACTION-RECORD

Level 1 data record with 6 field(s)

| Field | Type | Description |
|-------|------|-------------|
| TRANS-ID | STRING | PIC X ( 10 ) |
| TRANS-CUST-ID | STRING | PIC X ( 10 ) |
| TRANS-TYPE | STRING | PIC X ( 01 ) |
| TRANS-AMOUNT | DECIMAL | PIC 9 ( 7 ) V99 |
| TRANS-DATE | STRING | PIC X ( 10 ) |
| TRANS-TIME | STRING | PIC X ( 08 ) |
#### CUSTOMER-MAP-DATA

Level 1 data record with 5 field(s)

| Field | Type | Description |
|-------|------|-------------|
| MAP-CUST-ID | STRING | PIC X ( 10 ) |
| MAP-CUST-NAME | STRING | PIC X ( 30 ) |
| MAP-CUST-BALANCE | DECIMAL | PIC 9 ( 7 ) V99 |
| MAP-TRANS-AMOUNT | DECIMAL | PIC 9 ( 7 ) V99 |
| MAP-MESSAGE | STRING | PIC X ( 50 ) |
#### WS-COMMAREA

Level 1 data record with 5 field(s)

| Field | Type | Description |
|-------|------|-------------|
| COMM-CUST-ID | STRING | PIC X ( 10 ) |
| COMM-TRANS-TYPE | STRING | PIC X ( 01 ) |
| COMM-AMOUNT | DECIMAL | PIC 9 ( 7 ) V99 |
| COMM-RESULT-CODE | INTEGER | PIC 9 ( 02 ) |
| COMM-ERROR-MSG | STRING | PIC X ( 50 ) |
#### WS-RESP

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-RESP | INTEGER | PIC S9 ( 8 ) |
#### WS-RESP2

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-RESP2 | INTEGER | PIC S9 ( 8 ) |
#### WS-CUSTOMER-ID

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-CUSTOMER-ID | STRING | PIC X ( 10 ) |
#### WS-TRANSACTION-ID

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-TRANSACTION-ID | STRING | PIC X ( 10 ) |
#### WS-NEW-BALANCE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-NEW-BALANCE | DECIMAL | PIC 9 ( 7 ) V99 |
#### WS-OLD-BALANCE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-OLD-BALANCE | DECIMAL | PIC 9 ( 7 ) V99 |
#### WS-TRANS-AMOUNT

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-TRANS-AMOUNT | DECIMAL | PIC 9 ( 7 ) V99 |
#### WS-ERROR-FLAG

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-ERROR-FLAG | STRING | PIC X ( 01 ) |
#### WS-RETRY-COUNT

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-RETRY-COUNT | INTEGER | PIC 9 ( 02 ) |
#### WS-MAX-RETRIES

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-MAX-RETRIES | INTEGER | PIC 9 ( 02 ) |
#### WS-CUSTOMER-FILE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-CUSTOMER-FILE | STRING | PIC X ( 08 ) |
#### WS-TRANS-FILE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-TRANS-FILE | STRING | PIC X ( 08 ) |
#### WS-CREDIT-CHECK-PGM

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-CREDIT-CHECK-PGM | STRING | PIC X ( 08 ) |
#### WS-AUDIT-LOG-PGM

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-AUDIT-LOG-PGM | STRING | PIC X ( 08 ) |
#### WS-CUSTOMER-MAP

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-CUSTOMER-MAP | STRING | PIC X ( 08 ) |
#### WS-CUSTOMER-MAPSET

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-CUSTOMER-MAPSET | STRING | PIC X ( 08 ) |
#### DFHCOMMAREA

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| DFHCOMMAREA | STRING | PIC X ( 32768 ) |

### Key Variables (21)

- **CUSTOMER-RECORD** — GROUP — Level 1 record
- **TRANSACTION-RECORD** — GROUP — Level 1 record
- **CUSTOMER-MAP-DATA** — GROUP — Level 1 record
- **WS-COMMAREA** — GROUP — Level 1 record
- **WS-RESP** — GROUP — Level 1 record
- **WS-RESP2** — GROUP — Level 1 record
- **WS-CUSTOMER-ID** — GROUP — Level 1 record
- **WS-TRANSACTION-ID** — GROUP — Level 1 record
- **WS-NEW-BALANCE** — GROUP — Level 1 record
- **WS-OLD-BALANCE** — GROUP — Level 1 record
- **WS-TRANS-AMOUNT** — GROUP — Level 1 record
- **WS-ERROR-FLAG** — GROUP — Level 1 record
- **WS-RETRY-COUNT** — GROUP — Level 1 record
- **WS-MAX-RETRIES** — GROUP — Level 1 record
- **WS-CUSTOMER-FILE** — GROUP — Level 1 record
- **WS-TRANS-FILE** — GROUP — Level 1 record
- **WS-CREDIT-CHECK-PGM** — GROUP — Level 1 record
- **WS-AUDIT-LOG-PGM** — GROUP — Level 1 record
- **WS-CUSTOMER-MAP** — GROUP — Level 1 record
- **WS-CUSTOMER-MAPSET** — GROUP — Level 1 record
- **DFHCOMMAREA** — GROUP — Level 1 record

---

## Control Flow

**Entry Point:** 0000-MAIN-PROCESS

Program execution starts at 0000-MAIN-PROCESS.

### Paragraphs (12)

| Paragraph | Statements | Details |
|-----------|------------|---------|
| 0000-MAIN-PROCESS | 6 | Contains 6 statement(s): 1 CICS, 1 CONTINUE, 1 IF, 2 PERFORM, 1 STOP |
| 1000-RECEIVE-CUSTOMER-REQUEST | 3 | Contains 3 statement(s): 1 CICS, 1 CONTINUE, 1 IF, (2 branches) |
| 2000-PROCESS-CUSTOMER-INQUIRY | 2 | Contains 2 statement(s): 1 IF, 1 PERFORM |
| 2100-READ-CUSTOMER-RECORD | 3 | Contains 3 statement(s): 1 CICS, 1 CONTINUE, 1 EVALUATE |
| 2200-CHECK-CREDIT-LIMIT | 8 | Contains 8 statement(s): 1 CICS, 1 CONTINUE, 1 IF, 5 MOVE, (2 branches) |
| 2300-PROCESS-TRANSACTION | 2 | Contains 2 statement(s): 1 COMPUTE, 1 IF, (2 branches) |
| 2400-UPDATE-CUSTOMER-BALANCE | 2 | Contains 2 statement(s): 1 CICS, 1 PERFORM |
| 2500-WRITE-TRANSACTION-RECORD | 10 | Contains 10 statement(s): 1 CICS, 1 CONTINUE, 1 IF, 7 MOVE |
| 2600-COMMIT-TRANSACTION | 3 | Contains 3 statement(s): 1 CICS, 1 CONTINUE, 1 IF, (2 branches) |
| 2700-ROLLBACK-TRANSACTION | 3 | Contains 3 statement(s): 1 CICS, 1 CONTINUE, 1 IF, (2 branches) |
| 2800-LOG-AUDIT-TRAIL | 4 | Contains 4 statement(s): 1 CONTINUE, 3 MOVE |
| 3000-SEND-CUSTOMER-RESPONSE | 5 | Contains 5 statement(s): 1 CICS, 1 CONTINUE, 1 IF, 2 MOVE |

---

## I/O Operations


### Operations

- CICS READ (1x)
- CICS RECEIVE (1x)
- CICS SEND (1x)
- CICS WRITE (1x)


---

## Dependencies



### External Dependencies
- CICS


---

## Business Logic

- Arithmetic/calculation logic (1 operations)
- Conditional/business rule processing (22 branches)
- CICS online transaction processing (9 commands)
- Iterative processing with 13 PERFORM calls

---

## Complexity Assessment

**Level:** High

**Factors:**
- 12 paragraphs (moderate)
- 111 total statements (moderate)
- 40 data fields (moderate)
- 22 conditional branches (high)
- 9 CICS commands

---

## Conversion Notes

- CICS online program - map to Spring REST controller or service
- 6 level-88 condition name(s) - map to boolean methods or enum
