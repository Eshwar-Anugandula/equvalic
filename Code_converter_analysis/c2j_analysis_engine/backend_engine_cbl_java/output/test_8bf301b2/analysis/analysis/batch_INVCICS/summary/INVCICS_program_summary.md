# INVCICS — Program Summary

> Generated: 2026-04-18T18:50:09.407229  
> Generator: rule_based_summarizer  
> Project: test  
> Processing Time: 0.0638s

---

## Purpose

INVCICS is a CICS online COBOL program that processes inventory and order transactions through interactive terminal commands.

## Overview

INVCICS is structured into 14 paragraphs, beginning execution at 0000-MAIN-PROCESS, and handles online transaction processing using 19 CICS commands. It manages multiple data records including product, order, supplier, and inventory mapping, facilitating operations such as product inquiries, stock browsing, order creation, pricing calculations, stock updates, and reorder checks. The program performs conditional business logic with 26 branches and iterative processing through 13 PERFORM calls, integrating arithmetic calculations and string manipulations to support transaction workflows. External dependencies are primarily on CICS for communication and data handling, with key data passed via DFHCOMMAREA and other working storage areas. Conversion considerations include mapping CICS commands to modern RESTful services or microservices, and translating level-88 condition names into boolean methods or enums to improve maintainability and readability in modern environments.

---

## Data Structures

### Records (27)

#### PRODUCT-RECORD

Level 1 data record with 9 field(s)

| Field | Type | Description |
|-------|------|-------------|
| PROD-CODE | STRING | PIC X ( 10 ) |
| PROD-NAME | STRING | PIC X ( 40 ) |
| PROD-CATEGORY | STRING | PIC X ( 02 ) |
| PROD-UNIT-PRICE | DECIMAL | PIC 9 ( 5 ) V99 |
| PROD-QTY-ON-HAND | INTEGER | PIC 9 ( 5 ) |
| PROD-REORDER-LEVEL | INTEGER | PIC 9 ( 5 ) |
| PROD-STATUS | STRING | PIC X ( 01 ) |
| PROD-LAST-UPDATED | STRING | PIC X ( 10 ) |
| PROD-SUPPLIER-ID | STRING | PIC X ( 08 ) |
#### ORDER-RECORD

Level 1 data record with 8 field(s)

| Field | Type | Description |
|-------|------|-------------|
| ORD-NUMBER | STRING | PIC X ( 12 ) |
| ORD-PROD-CODE | STRING | PIC X ( 10 ) |
| ORD-QUANTITY | INTEGER | PIC 9 ( 5 ) |
| ORD-UNIT-PRICE | DECIMAL | PIC 9 ( 5 ) V99 |
| ORD-TOTAL-AMOUNT | DECIMAL | PIC 9 ( 7 ) V99 |
| ORD-STATUS | STRING | PIC X ( 01 ) |
| ORD-DATE | STRING | PIC X ( 10 ) |
| ORD-CUSTOMER-ID | STRING | PIC X ( 10 ) |
#### SUPPLIER-RECORD

Level 1 data record with 4 field(s)

| Field | Type | Description |
|-------|------|-------------|
| SUPP-ID | STRING | PIC X ( 08 ) |
| SUPP-NAME | STRING | PIC X ( 30 ) |
| SUPP-LEAD-DAYS | INTEGER | PIC 9 ( 03 ) |
| SUPP-RATING | STRING | PIC X ( 01 ) |
#### INVENTORY-MAP-DATA

Level 1 data record with 7 field(s)

| Field | Type | Description |
|-------|------|-------------|
| MAP-PROD-CODE | STRING | PIC X ( 10 ) |
| MAP-PROD-NAME | STRING | PIC X ( 40 ) |
| MAP-PROD-PRICE | DECIMAL | PIC 9 ( 5 ) V99 |
| MAP-PROD-QTY | INTEGER | PIC 9 ( 5 ) |
| MAP-ORD-QUANTITY | INTEGER | PIC 9 ( 5 ) |
| MAP-ACTION | STRING | PIC X ( 01 ) |
| MAP-MESSAGE | STRING | PIC X ( 60 ) |
#### WS-PRICE-COMMAREA

Level 1 data record with 6 field(s)

| Field | Type | Description |
|-------|------|-------------|
| PRICE-PROD-CODE | STRING | PIC X ( 10 ) |
| PRICE-QUANTITY | INTEGER | PIC 9 ( 5 ) |
| PRICE-UNIT-COST | DECIMAL | PIC 9 ( 5 ) V99 |
| PRICE-DISCOUNT-PCT | DECIMAL | PIC 9 ( 3 ) V99 |
| PRICE-TOTAL | DECIMAL | PIC 9 ( 7 ) V99 |
| PRICE-RESULT-CODE | INTEGER | PIC 9 ( 02 ) |
#### WS-REORDER-COMMAREA

Level 1 data record with 5 field(s)

| Field | Type | Description |
|-------|------|-------------|
| REORDER-PROD-CODE | STRING | PIC X ( 10 ) |
| REORDER-SUPPLIER-ID | STRING | PIC X ( 08 ) |
| REORDER-QTY | INTEGER | PIC 9 ( 5 ) |
| REORDER-RESULT-CODE | INTEGER | PIC 9 ( 02 ) |
| REORDER-MSG | STRING | PIC X ( 40 ) |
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
#### WS-PRODUCT-CODE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-PRODUCT-CODE | STRING | PIC X ( 10 ) |
#### WS-ORDER-NUMBER

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-ORDER-NUMBER | STRING | PIC X ( 12 ) |
#### WS-ADJUSTED-QTY

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-ADJUSTED-QTY | INTEGER | PIC 9 ( 5 ) |
#### WS-TOTAL-COST

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-TOTAL-COST | DECIMAL | PIC 9 ( 7 ) V99 |
#### WS-ERROR-FLAG

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-ERROR-FLAG | STRING | PIC X ( 01 ) |
#### WS-BROWSE-COMPLETE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-BROWSE-COMPLETE | STRING | PIC X ( 01 ) |
#### WS-ITEMS-FOUND

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-ITEMS-FOUND | INTEGER | PIC 9 ( 03 ) |
#### WS-QUEUE-NAME

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-QUEUE-NAME | STRING | PIC X ( 08 ) |
#### WS-QUEUE-ITEM

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-QUEUE-ITEM | INTEGER | PIC 9 ( 04 ) |
#### WS-CURRENT-DATE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-CURRENT-DATE | STRING | PIC X ( 10 ) |
#### WS-PRODUCT-FILE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-PRODUCT-FILE | STRING | PIC X ( 08 ) |
#### WS-ORDER-FILE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-ORDER-FILE | STRING | PIC X ( 08 ) |
#### WS-SUPPLIER-FILE

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-SUPPLIER-FILE | STRING | PIC X ( 08 ) |
#### WS-PRICING-PGM

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-PRICING-PGM | STRING | PIC X ( 08 ) |
#### WS-REORDER-PGM

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-REORDER-PGM | STRING | PIC X ( 08 ) |
#### WS-INV-MAP

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-INV-MAP | STRING | PIC X ( 08 ) |
#### WS-INV-MAPSET

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-INV-MAPSET | STRING | PIC X ( 08 ) |
#### WS-NEXT-TRANSID

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| WS-NEXT-TRANSID | STRING | PIC X ( 04 ) |
#### DFHCOMMAREA

Level 1 data record with 1 field(s)

| Field | Type | Description |
|-------|------|-------------|
| DFHCOMMAREA | STRING | PIC X ( 32768 ) |

### Key Variables (27)

- **PRODUCT-RECORD** — GROUP — Level 1 record
- **ORDER-RECORD** — GROUP — Level 1 record
- **SUPPLIER-RECORD** — GROUP — Level 1 record
- **INVENTORY-MAP-DATA** — GROUP — Level 1 record
- **WS-PRICE-COMMAREA** — GROUP — Level 1 record
- **WS-REORDER-COMMAREA** — GROUP — Level 1 record
- **WS-RESP** — GROUP — Level 1 record
- **WS-RESP2** — GROUP — Level 1 record
- **WS-PRODUCT-CODE** — GROUP — Level 1 record
- **WS-ORDER-NUMBER** — GROUP — Level 1 record
- **WS-ADJUSTED-QTY** — GROUP — Level 1 record
- **WS-TOTAL-COST** — GROUP — Level 1 record
- **WS-ERROR-FLAG** — GROUP — Level 1 record
- **WS-BROWSE-COMPLETE** — GROUP — Level 1 record
- **WS-ITEMS-FOUND** — GROUP — Level 1 record
- **WS-QUEUE-NAME** — GROUP — Level 1 record
- **WS-QUEUE-ITEM** — GROUP — Level 1 record
- **WS-CURRENT-DATE** — GROUP — Level 1 record
- **WS-PRODUCT-FILE** — GROUP — Level 1 record
- **WS-ORDER-FILE** — GROUP — Level 1 record
- **WS-SUPPLIER-FILE** — GROUP — Level 1 record
- **WS-PRICING-PGM** — GROUP — Level 1 record
- **WS-REORDER-PGM** — GROUP — Level 1 record
- **WS-INV-MAP** — GROUP — Level 1 record
- **WS-INV-MAPSET** — GROUP — Level 1 record
- **WS-NEXT-TRANSID** — GROUP — Level 1 record
- **DFHCOMMAREA** — GROUP — Level 1 record

---

## Control Flow

**Entry Point:** 0000-MAIN-PROCESS

Program execution starts at 0000-MAIN-PROCESS.

### Paragraphs (14)

| Paragraph | Statements | Details |
|-----------|------------|---------|
| 0000-MAIN-PROCESS | 6 | Contains 6 statement(s): 1 CICS, 1 CONTINUE, 1 IF, 2 PERFORM, 1 STOP |
| 1000-RECEIVE-REQUEST | 3 | Contains 3 statement(s): 1 CICS, 1 CONTINUE, 1 IF, (2 branches) |
| 2000-PROCESS-INQUIRY | 2 | Contains 2 statement(s): 1 IF, 1 PERFORM |
| 2100-READ-PRODUCT | 3 | Contains 3 statement(s): 1 CICS, 1 CONTINUE, 1 EVALUATE |
| 2200-BROWSE-LOW-STOCK | 8 | Contains 8 statement(s): 2 CICS, 2 CONTINUE, 1 IF, 2 MOVE, 1 PERFORM |
| 2210-WRITE-TO-QUEUE | 4 | Contains 4 statement(s): 1 ADD, 1 CICS, 1 CONTINUE, 1 IF |
| 2300-CHECK-REORDER | 2 | Contains 2 statement(s): 1 CICS, 1 IF |
| 3000-PROCESS-ADJUSTMENT | 5 | Contains 5 statement(s): 3 CICS, 1 IF, 1 PERFORM |
| 4000-PROCESS-ORDER | 2 | Contains 2 statement(s): 1 IF, 1 PERFORM |
| 4100-CALCULATE-PRICING | 9 | Contains 9 statement(s): 1 CICS, 1 CONTINUE, 1 IF, 6 MOVE, (3 branches) |
| 4200-CREATE-ORDER | 12 | Contains 12 statement(s): 1 CICS, 1 CONTINUE, 1 IF, 8 MOVE, 1 STRING, (2 branches) |
| 4300-UPDATE-STOCK | 7 | Contains 7 statement(s): 3 CICS, 1 COMPUTE, 1 CONTINUE, 1 IF, 1 MOVE, (2 branches) |
| 5000-PROCESS-DELETE | 4 | Contains 4 statement(s): 2 CICS, 1 IF, 1 PERFORM |
| 6000-SEND-RESPONSE | 4 | Contains 4 statement(s): 1 CICS, 1 CONTINUE, 1 IF, 1 MOVE |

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

- Arithmetic/calculation logic (5 operations)
- Conditional/business rule processing (26 branches)
- CICS online transaction processing (19 commands)
- Iterative processing with 13 PERFORM calls
- String manipulation (1 operations)

---

## Complexity Assessment

**Level:** High

**Factors:**
- 14 paragraphs (moderate)
- 176 total statements (moderate)
- 60 data fields (moderate)
- 26 conditional branches (high)
- 19 CICS commands

---

## Conversion Notes

- CICS online program - map to Spring REST controller or service
- 18 level-88 condition name(s) - map to boolean methods or enum
