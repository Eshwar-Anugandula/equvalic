# Mainframe Order Processing System

Customer order processing system with JCL and COBOL programs that interact with DB2 databases.

## Components

### JCL/ORDPROC.jcl
Main job that executes the order processing workflow in two steps.

### COBOL/ORDVAL.cbl
Validates customer orders by checking customer status in the database. Separates valid orders from errors.

Database operations:
- SELECT from CUSTOMER table to validate customer ID and status

### COBOL/ORDINV.cbl
Processes valid orders by updating inventory and recording order status.

Database operations:
- SELECT from INVENTORY table (with row locking)
- UPDATE INVENTORY table to reduce available quantity
- INSERT into ORDER_STATUS table to record processing results

## Workflow

1. ORDVAL reads orders and validates customers against DB2
2. Valid orders are passed to ORDINV
3. ORDINV checks inventory availability and updates DB2 tables
4. Final processed orders are written with status codes
