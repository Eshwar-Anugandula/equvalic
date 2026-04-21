# CICS Account Inquiry System

A CICS/COBOL application that provides account inquiry functionality with BMS map interface.

## Components

### 1. ACCTMAP.bms
BMS map definition that creates the screen interface with:
- Account number input field (10 digits)
- Display fields for account information (name, type, balance, status)
- Error message area
- Function key instructions

### 2. ACCTINQ.cbl
Main COBOL program that:
- Receives account number from terminal
- Validates input is numeric (10 digits)
- Reads account data from VSAM file
- Displays results or error messages

### 3. ACCTFILE.cpy
File control documentation for the VSAM account file

## Installation Steps

### 1. Compile BMS Map
```
CEDA DEFINE MAPSET(ACCTMAP) GROUP(yourgroup)
  PROGRAM(ACCTMAP)
  LANGUAGE(COBOL)
```

### 2. Define VSAM File
```
CEDA DEFINE FILE(ACCTFILE) GROUP(yourgroup)
  DSNAME(ACCT.MASTER.FILE)
  RECORDSIZE(73)
  KEYLENGTH(10)
  ADD
```

### 3. Define Transaction
```
CEDA DEFINE TRANSACTION(ACCT) GROUP(yourgroup)
  PROGRAM(ACCTINQ)
  TASKDATALOC(ANY)
```

### 4. Define Program
```
CEDA DEFINE PROGRAM(ACCTINQ) GROUP(yourgroup)
  LANGUAGE(COBOL)
  DATALOCATION(ANY)
```

### 5. Install Resources
```
CEDA INSTALL GROUP(yourgroup)
```

## Usage

1. Start transaction: `ACCT`
2. Enter 10-digit account number
3. Press ENTER to process
4. Press CLEAR or PF3 to exit

## Error Handling

The program validates and handles:
- Empty input: "ERROR: PLEASE ENTER AN ACCOUNT NUMBER"
- Non-numeric input: "ERROR: ACCOUNT NUMBER MUST BE NUMERIC (10 DIGITS)"
- Account not found: "ERROR: ACCOUNT NUMBER NOT FOUND IN DATABASE"
- Database errors: "ERROR: DATABASE ACCESS ERROR - PLEASE TRY AGAIN"

## Database Structure

Account records contain:
- Account Number (10 digits, key field)
- Account Name (30 characters)
- Account Type (15 characters)
- Balance (13 digits with 2 decimals)
- Status (10 characters)
