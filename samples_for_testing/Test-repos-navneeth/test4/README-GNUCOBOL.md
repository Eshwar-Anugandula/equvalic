# GnuCOBOL Account Inquiry Demo

This is a runnable version of the account inquiry system using GnuCOBOL's SCREEN SECTION instead of CICS/BMS.

## What's Different from CICS/BMS Version?

| Feature | CICS/BMS (Original) | GnuCOBOL (This Version) |
|---------|---------------------|-------------------------|
| Screen Definition | BMS Map (.bms file) | SCREEN SECTION in COBOL |
| Screen I/O | EXEC CICS SEND/RECEIVE | ACCEPT/DISPLAY statements |
| File Access | VSAM with EXEC CICS READ | Indexed file with READ |
| Environment | Requires CICS Transaction Server | Runs standalone on any OS |
| Compilation | Separate BMS compilation + CICS preprocessing | Single cobc command |

## Files

- `ACCTINQ-SCREEN.cbl` - Main inquiry program using SCREEN SECTION
- `create-test-data.cbl` - Utility to create test account records
- `run-demo.sh` - Automated setup and run script

## Prerequisites

Install GnuCOBOL on macOS:

```bash
brew install gnucobol
```

## Quick Start

Simply run:

```bash
./run-demo.sh
```

This script will:
1. Check for GnuCOBOL installation
2. Compile both programs
3. Create test data with 5 sample accounts
4. Launch the inquiry application

## Manual Compilation

If you prefer to compile manually:

```bash
# Compile and create test data
cobc -x -free create-test-data.cbl
./create-test-data

# Compile and run main program
cobc -x -free ACCTINQ-SCREEN.cbl
./ACCTINQ-SCREEN
```

## Test Data

The demo includes 5 test accounts:

| Account Number | Name | Type | Balance | Status |
|----------------|------|------|---------|--------|
| 1234567890 | JOHN DOE | CHECKING | $15,000.50 | ACTIVE |
| 9876543210 | JANE SMITH | SAVINGS | $50,000.00 | ACTIVE |
| 5555555555 | ACME CORPORATION | BUSINESS | $250,000.75 | ACTIVE |
| 1111111111 | BOB JOHNSON | CHECKING | $500.25 | FROZEN |
| 7777777777 | MARY WILLIAMS | SAVINGS | $125,000.00 | ACTIVE |

## Testing Validation

Try these inputs to test error handling:

1. **Valid account**: `1234567890` - Should display account info
2. **Non-numeric**: `ABC123` - Should show "MUST BE NUMERIC" error
3. **Not found**: `0000000000` - Should show "NOT FOUND" error
4. **Empty input**: Press ENTER without typing - Should show "PLEASE ENTER" error
5. **Exit**: Type `X` and press ENTER - Exits the program

## How to Use

1. Enter a 10-digit account number
2. Press ENTER to process
3. View account information or error message
4. Press ENTER to continue to next inquiry
5. Type `X` and press ENTER to exit

## Limitations vs Real CICS/BMS

This GnuCOBOL version simulates the functionality but lacks:
- Transaction management (CICS handles multi-user transactions)
- Terminal control features (cursor positioning, field attributes)
- COMMAREA for pseudo-conversational processing
- Integration with CICS resources (temporary storage, transient data)
- 3270 terminal emulation features

However, it demonstrates the same core logic:
- Input validation
- Numeric data type checking
- Database lookup
- Error handling and display
