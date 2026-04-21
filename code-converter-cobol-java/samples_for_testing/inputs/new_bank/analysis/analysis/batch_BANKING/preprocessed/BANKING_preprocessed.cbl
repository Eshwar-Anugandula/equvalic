       IDENTIFICATION DIVISION.
       PROGRAM-ID. BANKING.
      *> AUTHOR. COBOL-BANKING-SYSTEM.
      *> DATE-WRITTEN. 2026-01-08.
      *> ****************************************************************
      *>  MINI BANKING APPLICATION - COBOL 85 STANDARD                  *
      *>  Provides account management, deposits, withdrawals,           *
      *>  balance inquiries, and transaction history tracking.          *
      *> ****************************************************************

       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ACCOUNT-FILE
               ASSIGN TO "ACCOUNTS.DAT"
               ORGANIZATION IS SEQUENTIAL
               ACCESS MODE IS SEQUENTIAL
               FILE STATUS IS ACCOUNT-FILE-STATUS.
           
           SELECT TRANSACTION-FILE
               ASSIGN TO "TRANSACTIONS.DAT"
               ORGANIZATION IS SEQUENTIAL
               ACCESS MODE IS SEQUENTIAL
               FILE STATUS IS TRANSACTION-FILE-STATUS.

       DATA DIVISION.
       FILE SECTION.
       
       FD  ACCOUNT-FILE
           LABEL RECORDS ARE STANDARD
           RECORD CONTAINS 61 CHARACTERS.
       01  ACCOUNT-RECORD.
           05  ACCOUNT-NUMBER          PIC 9(10).
           05  CUSTOMER-NAME           PIC X(30).
           05  ACCOUNT-BALANCE         PIC 9(10)V99.
           05  DATE-OPENED             PIC 9(8).
           05  ACCOUNT-STATUS          PIC X.
       
       FD  TRANSACTION-FILE
           LABEL RECORDS ARE STANDARD
           RECORD CONTAINS 87 CHARACTERS.
       01  TRANSACTION-RECORD.
           05  TRANS-ACCOUNT-NUMBER    PIC 9(10).
           05  TRANS-TYPE              PIC X.
           05  TRANS-AMOUNT            PIC 9(10)V99.
           05  TRANS-DATE              PIC 9(8).
           05  TRANS-TIME              PIC 9(6).
           05  TRANS-DESCRIPTION       PIC X(50).

       WORKING-STORAGE SECTION.
       
      *>  File Status Codes
       01  ACCOUNT-FILE-STATUS         PIC XX.
           88  ACCOUNT-FILE-OK         VALUE "00".
           88  ACCOUNT-FILE-EOF        VALUE "10".
           88  ACCOUNT-FILE-NOT-FOUND  VALUE "35".
       
       01  TRANSACTION-FILE-STATUS     PIC XX.
           88  TRANSACTION-FILE-OK     VALUE "00".
           88  TRANSACTION-FILE-EOF    VALUE "10".
           88  TRANS-FILE-NOT-FOUND    VALUE "35".
       
      *>  Menu and Control Variables
       01  MENU-CHOICE                 PIC 9.
           88  CHOICE-CREATE           VALUE 1.
           88  CHOICE-DEPOSIT          VALUE 2.
           88  CHOICE-WITHDRAW         VALUE 3.
           88  CHOICE-INQUIRY          VALUE 4.
           88  CHOICE-HISTORY          VALUE 5.
           88  CHOICE-EXIT             VALUE 6.
           88  VALID-CHOICE            VALUES 1 THRU 6.
       
       01  CONTINUE-FLAG               PIC X VALUE "Y".
           88  CONTINUE-PROGRAM        VALUE "Y".
           88  EXIT-PROGRAM            VALUE "N".
       
       01  EOF-FLAG                    PIC X VALUE "N".
           88  END-OF-FILE             VALUE "Y".
           88  NOT-END-OF-FILE         VALUE "N".
       
       01  ACCOUNT-FOUND-FLAG          PIC X VALUE "N".
           88  ACCOUNT-FOUND           VALUE "Y".
           88  ACCOUNT-NOT-FOUND       VALUE "N".
       
       01  VALIDATION-FLAG             PIC X VALUE "Y".
           88  VALIDATION-PASSED       VALUE "Y".
           88  VALIDATION-FAILED       VALUE "N".
       
      *>  Input Variables
       01  INPUT-ACCOUNT-NUMBER        PIC 9(10).
       01  INPUT-CUSTOMER-NAME         PIC X(30).
       01  INPUT-AMOUNT                PIC 9(10)V99.
       01  INPUT-BUFFER                PIC X(80).
       
      *>  Search and Working Variables
       01  SEARCH-ACCOUNT-NUMBER       PIC 9(10).
       01  WORK-ACCOUNT-NUMBER         PIC 9(10).
       01  WORK-CUSTOMER-NAME          PIC X(30).
       01  WORK-BALANCE                PIC 9(10)V99.
       01  WORK-DATE-OPENED            PIC 9(8).
       01  WORK-STATUS                 PIC X.
       
      *>  Transaction Working Variables
       01  WORK-TRANS-ACCOUNT          PIC 9(10).
       01  WORK-TRANS-TYPE             PIC X.
       01  WORK-TRANS-AMOUNT           PIC 9(10)V99.
       01  WORK-TRANS-DATE             PIC 9(8).
       01  WORK-TRANS-TIME             PIC 9(6).
       01  WORK-TRANS-DESC             PIC X(50).
       
      *>  Error Handling Variables
       01  ERROR-MESSAGE               PIC X(80).
       01  ERROR-TYPE                  PIC X(20).
       01  ERROR-FIELD                 PIC X(30).
       
      *>  Date and Time Variables
       01  CURRENT-DATE-TIME.
           05  CURRENT-DATE            PIC 9(8).
           05  CURRENT-TIME            PIC 9(6).
       
       01  WS-CURRENT-DATE-6.
           05  WS-YEAR-2               PIC 9(2).
           05  WS-MONTH                PIC 9(2).
           05  WS-DAY                  PIC 9(2).
       
       01  WS-CURRENT-DATE.
           05  WS-YEAR                 PIC 9(4).
           05  FILLER REDEFINES WS-YEAR.
               10  WS-CENTURY          PIC 9(2).
               10  WS-YEAR-PART        PIC 9(2).
           05  WS-MONTH-8              PIC 9(2).
           05  WS-DAY-8                PIC 9(2).
       
       01  WS-CURRENT-TIME.
           05  WS-HOUR                 PIC 9(2).
           05  WS-MINUTE               PIC 9(2).
           05  WS-SECOND               PIC 9(2).
       
      *>  Display and Formatting Variables
       01  DISPLAY-BALANCE             PIC $$$,$$$,$$$,$$9.99.
       01  DISPLAY-AMOUNT              PIC $$$,$$$,$$$,$$9.99.
       01  DISPLAY-DATE.
           05  DISPLAY-MONTH           PIC 99.
           05  FILLER                  PIC X VALUE "/".
           05  DISPLAY-DAY             PIC 99.
           05  FILLER                  PIC X VALUE "/".
           05  DISPLAY-YEAR            PIC 9999.
       
       01  DISPLAY-TIME.
           05  DISPLAY-HOUR            PIC 99.
           05  FILLER                  PIC X VALUE ":".
           05  DISPLAY-MINUTE          PIC 99.
           05  FILLER                  PIC X VALUE ":".
           05  DISPLAY-SECOND          PIC 99.
       
      *>  Counter Variables
       01  TRANSACTION-COUNT           PIC 9(5) VALUE ZERO.
       01  RECORD-COUNT                PIC 9(5) VALUE ZERO.
       
      *>  Validation Working Variables
       01  VALIDATION-WORK-AREA.
           05  VALIDATION-INDEX        PIC 9(2).
           05  VALIDATION-CHAR         PIC X.
           05  VALIDATION-NUMERIC      PIC 9.
           05  VALIDATION-LENGTH       PIC 9(2).
       
      *>  Constants
       01  CONSTANTS.
           05  ACTIVE-STATUS           PIC X VALUE "A".
           05  CLOSED-STATUS           PIC X VALUE "C".
           05  TRANS-CREATE            PIC X VALUE "C".
           05  TRANS-DEPOSIT           PIC X VALUE "D".
           05  TRANS-WITHDRAW          PIC X VALUE "W".
           05  TRANS-INQUIRY           PIC X VALUE "I".
           05  TRANS-ERROR             PIC X VALUE "E".
           05  ZERO-BALANCE            PIC 9(10)V99 VALUE ZERO.

       PROCEDURE DIVISION.

       MAIN-PROGRAM.
           PERFORM INITIALIZATION-SECTION.
           IF CONTINUE-PROGRAM
               PERFORM MAIN-MENU-SECTION
           END-IF.
           PERFORM TERMINATION-SECTION.

      *> ****************************************************************
      *>  INITIALIZATION-SECTION                                        *
      *>  Opens files and initializes working storage variables        *
      *> ****************************************************************
       INITIALIZATION-SECTION.
      *>  Get current date and time (DATE returns YYMMDD)
           ACCEPT WS-CURRENT-DATE-6 FROM DATE.
           ACCEPT WS-CURRENT-TIME FROM TIME.
           
      *>  Convert YY to YYYY (add century)
           IF WS-YEAR-2 < 50
               MOVE 20 TO WS-CENTURY
           ELSE
               MOVE 19 TO WS-CENTURY
           END-IF.
           MOVE WS-YEAR-2 TO WS-YEAR-PART.
           MOVE WS-MONTH TO WS-MONTH-8.
           MOVE WS-DAY TO WS-DAY-8.
           MOVE WS-CURRENT-DATE TO CURRENT-DATE.
           MOVE WS-CURRENT-TIME TO CURRENT-TIME.
           
      *>  Initialize flags
           SET CONTINUE-PROGRAM TO TRUE.
           SET NOT-END-OF-FILE TO TRUE.
           SET ACCOUNT-NOT-FOUND TO TRUE.
           SET VALIDATION-PASSED TO TRUE.
           
      *>  Initialize counters
           MOVE ZERO TO TRANSACTION-COUNT.
           MOVE ZERO TO RECORD-COUNT.
           
      *>  Open ACCOUNT-FILE for I-O (create if not exists)
           OPEN I-O ACCOUNT-FILE.
           
      *>  Handle file not found - create new file
           IF ACCOUNT-FILE-NOT-FOUND
               OPEN OUTPUT ACCOUNT-FILE
               CLOSE ACCOUNT-FILE
               OPEN I-O ACCOUNT-FILE
           END-IF.
           
      *>  Check for other file errors
           IF NOT ACCOUNT-FILE-OK
               DISPLAY "ERROR: Cannot open ACCOUNT-FILE"
               DISPLAY "File Status: " ACCOUNT-FILE-STATUS
               MOVE "N" TO CONTINUE-FLAG
           END-IF.
           
      *>  Open TRANSACTION-FILE for EXTEND (create if not exists)
           OPEN EXTEND TRANSACTION-FILE.
           
      *>  Handle file not found - create new file
           IF TRANS-FILE-NOT-FOUND
               OPEN OUTPUT TRANSACTION-FILE
               CLOSE TRANSACTION-FILE
               OPEN EXTEND TRANSACTION-FILE
           END-IF.
           
      *>  Check for other file errors
           IF NOT TRANSACTION-FILE-OK
               DISPLAY "ERROR: Cannot open TRANSACTION-FILE"
               DISPLAY "File Status: " TRANSACTION-FILE-STATUS
               MOVE "N" TO CONTINUE-FLAG
           END-IF.
           
      *>  Display initialization status
           IF CONTINUE-PROGRAM
               DISPLAY "System initialized successfully"
               DISPLAY " "
           END-IF.

      *> ****************************************************************
      *>  MAIN-MENU-SECTION                                             *
      *>  Displays main menu and processes user selections              *
      *> ****************************************************************
       MAIN-MENU-SECTION.
      *>  Loop until user selects exit option
           PERFORM UNTIL EXIT-PROGRAM
      *>  Display menu header
               DISPLAY " "
               DISPLAY "====================================="
               DISPLAY "  COBOL 85 MINI BANKING APPLICATION"
               DISPLAY "====================================="
               DISPLAY " "
               DISPLAY "MAIN MENU:"
               DISPLAY " "
               DISPLAY "  1. Create Account"
               DISPLAY "  2. Deposit"
               DISPLAY "  3. Withdraw"
               DISPLAY "  4. Balance Inquiry"
               DISPLAY "  5. Transaction History"
               DISPLAY "  6. Exit"
               DISPLAY " "
               DISPLAY "Enter your choice (1-6): " WITH NO ADVANCING
               
      *>  Accept user menu choice
               ACCEPT MENU-CHOICE
               
      *>  Validate menu choice is 1-6
               IF NOT VALID-CHOICE
                   DISPLAY " "
                   DISPLAY "ERROR: Invalid menu choice"
                   DISPLAY "Please enter a number between 1 and 6"
                   DISPLAY " "
               ELSE
      *>  Use EVALUATE to route to appropriate section
                   EVALUATE TRUE
                       WHEN CHOICE-CREATE
                           PERFORM CREATE-ACCOUNT-SECTION
                       WHEN CHOICE-DEPOSIT
                           PERFORM DEPOSIT-SECTION
                       WHEN CHOICE-WITHDRAW
                           PERFORM WITHDRAWAL-SECTION
                       WHEN CHOICE-INQUIRY
                           PERFORM BALANCE-INQUIRY-SECTION
                       WHEN CHOICE-HISTORY
                           PERFORM TRANSACTION-HISTORY-SECTION
                       WHEN CHOICE-EXIT
                           DISPLAY " "
                           DISPLAY "Exiting application..."
                           SET EXIT-PROGRAM TO TRUE
                   END-EVALUATE
               END-IF
           END-PERFORM.

      *> ****************************************************************
      *>  VALIDATE-ACCOUNT-NUMBER                                       *
      *>  Validates that account number is exactly 10 digits            *
      *> ****************************************************************
       VALIDATE-ACCOUNT-NUMBER.
      *>  Initialize validation flag to passed
           SET VALIDATION-PASSED TO TRUE.
           MOVE SPACES TO ERROR-MESSAGE.
           
      *>  Check if account number is exactly 10 digits
      *>  In COBOL, we check by inspecting the field
           IF INPUT-ACCOUNT-NUMBER = ZERO
               SET VALIDATION-FAILED TO TRUE
               MOVE "Account number cannot be zero" TO ERROR-MESSAGE
           ELSE
      *>  Check if all characters are numeric (already enforced by PIC 9)
      *>  For a PIC 9(10) field, COBOL ensures only digits
      *>  We just need to ensure it's not all zeros or invalid
               IF INPUT-ACCOUNT-NUMBER < 1000000000
                   SET VALIDATION-FAILED TO TRUE
                   MOVE "Account number must be exactly 10 digits" 
                       TO ERROR-MESSAGE
               END-IF
           END-IF.

      *> ****************************************************************
      *>  VALIDATE-AMOUNT                                               *
      *>  Validates that amount is positive with at most 2 decimals     *
      *> ****************************************************************
       VALIDATE-AMOUNT.
      *>  Initialize validation flag to passed
           SET VALIDATION-PASSED TO TRUE.
           MOVE SPACES TO ERROR-MESSAGE.
           
      *>  Check amount is positive (greater than zero)
           IF INPUT-AMOUNT <= ZERO
               SET VALIDATION-FAILED TO TRUE
               MOVE "Amount must be greater than zero" TO ERROR-MESSAGE
           END-IF.
           
      *>  Note: COBOL PIC 9(10)V99 automatically enforces 2 decimal places
      *>  No additional validation needed for decimal places

      *> ****************************************************************
      *>  VALIDATE-CUSTOMER-NAME                                        *
      *>  Validates that customer name is not empty or all whitespace   *
      *> ****************************************************************
       VALIDATE-CUSTOMER-NAME.
      *>  Initialize validation flag to passed
           SET VALIDATION-PASSED TO TRUE.
           MOVE SPACES TO ERROR-MESSAGE.
           
      *>  Check customer name is not empty or all spaces
           IF INPUT-CUSTOMER-NAME = SPACES
               SET VALIDATION-FAILED TO TRUE
               MOVE "Customer name cannot be empty" TO ERROR-MESSAGE
           END-IF.

      *> ****************************************************************
      *>  SEARCH-ACCOUNT                                                *
      *>  Searches for an account in the ACCOUNT-FILE                   *
      *>  Uses SEARCH-ACCOUNT-NUMBER as search key                      *
      *>  Sets ACCOUNT-FOUND-FLAG when match found                      *
      *> ****************************************************************
       SEARCH-ACCOUNT.
      *>  Initialize flags
           SET ACCOUNT-NOT-FOUND TO TRUE.
           SET NOT-END-OF-FILE TO TRUE.
           
      *>  Close and reopen file for sequential read from beginning
           CLOSE ACCOUNT-FILE.
           OPEN INPUT ACCOUNT-FILE.
           
      *>  Check file opened successfully
           IF NOT ACCOUNT-FILE-OK
               DISPLAY "ERROR: Cannot open ACCOUNT-FILE for search"
               DISPLAY "File Status: " ACCOUNT-FILE-STATUS
               GO TO SEARCH-ACCOUNT-END
           END-IF.
           
      *>  Read file sequentially until account found or EOF
           PERFORM UNTIL ACCOUNT-FOUND OR END-OF-FILE
               READ ACCOUNT-FILE INTO ACCOUNT-RECORD
                   AT END
                       SET END-OF-FILE TO TRUE
                   NOT AT END
      *>  Compare account numbers
                       IF ACCOUNT-NUMBER = SEARCH-ACCOUNT-NUMBER
                           SET ACCOUNT-FOUND TO TRUE
      *>  Save account data to working storage
                           MOVE ACCOUNT-NUMBER TO WORK-ACCOUNT-NUMBER
                           MOVE CUSTOMER-NAME TO WORK-CUSTOMER-NAME
                           MOVE ACCOUNT-BALANCE TO WORK-BALANCE
                           MOVE DATE-OPENED TO WORK-DATE-OPENED
                           MOVE ACCOUNT-STATUS TO WORK-STATUS
                       END-IF
               END-READ
           END-PERFORM.
           
       SEARCH-ACCOUNT-END.
      *>  Close and reopen file for I-O mode
           CLOSE ACCOUNT-FILE.
           OPEN I-O ACCOUNT-FILE.

      *> ****************************************************************
      *>  WRITE-TRANSACTION                                             *
      *>  Writes a transaction record to the TRANSACTION-FILE           *
      *>  Input: WORK-TRANS-ACCOUNT, WORK-TRANS-TYPE, WORK-TRANS-AMOUNT*
      *>         WORK-TRANS-DESC                                        *
      *> ****************************************************************
       WRITE-TRANSACTION.
      *>  Set transaction record fields
           MOVE WORK-TRANS-ACCOUNT TO TRANS-ACCOUNT-NUMBER.
           MOVE WORK-TRANS-TYPE TO TRANS-TYPE.
           MOVE WORK-TRANS-AMOUNT TO TRANS-AMOUNT.
           MOVE CURRENT-DATE TO TRANS-DATE.
           MOVE CURRENT-TIME TO TRANS-TIME.
           MOVE WORK-TRANS-DESC TO TRANS-DESCRIPTION.
           
      *>  Write transaction record
           WRITE TRANSACTION-RECORD.
           
      *>  Handle file status codes
           IF NOT TRANSACTION-FILE-OK
               DISPLAY "ERROR: Cannot write to TRANSACTION-FILE"
               DISPLAY "File Status: " TRANSACTION-FILE-STATUS
           END-IF.

      *> ****************************************************************
      *>  CREATE-ACCOUNT-SECTION                                        *
      *>  Creates a new account with validation and duplicate checking  *
      *> ****************************************************************
       CREATE-ACCOUNT-SECTION.
           DISPLAY " ".
           DISPLAY "===== CREATE NEW ACCOUNT =====".
           DISPLAY " ".
           
      *>  Accept account number from user
           DISPLAY "Enter 10-digit account number: " 
               WITH NO ADVANCING.
           ACCEPT INPUT-ACCOUNT-NUMBER.
           
      *>  Validate account number
           PERFORM VALIDATE-ACCOUNT-NUMBER.
           IF VALIDATION-FAILED
               DISPLAY " "
               DISPLAY "ERROR: " ERROR-MESSAGE
               DISPLAY " "
               GO TO CREATE-ACCOUNT-END.
           
      *>  Accept customer name from user
           DISPLAY "Enter customer name: " WITH NO ADVANCING.
           ACCEPT INPUT-CUSTOMER-NAME.
           
      *>  Validate customer name
           PERFORM VALIDATE-CUSTOMER-NAME.
           IF VALIDATION-FAILED
               DISPLAY " "
               DISPLAY "ERROR: " ERROR-MESSAGE
               DISPLAY " "
               GO TO CREATE-ACCOUNT-END.
           
      *>  Check for duplicate account number
           MOVE INPUT-ACCOUNT-NUMBER TO SEARCH-ACCOUNT-NUMBER.
           PERFORM SEARCH-ACCOUNT.
           
           IF ACCOUNT-FOUND
               DISPLAY " "
               DISPLAY "ERROR: Account number already exists"
               DISPLAY " "
               GO TO CREATE-ACCOUNT-END.
           
      *>  Create new account record
           MOVE INPUT-ACCOUNT-NUMBER TO ACCOUNT-NUMBER.
           MOVE INPUT-CUSTOMER-NAME TO CUSTOMER-NAME.
           MOVE ZERO-BALANCE TO ACCOUNT-BALANCE.
           MOVE CURRENT-DATE TO DATE-OPENED.
           MOVE ACTIVE-STATUS TO ACCOUNT-STATUS.
           
      *>  Close and reopen file in EXTEND mode to add new record
           CLOSE ACCOUNT-FILE.
           OPEN EXTEND ACCOUNT-FILE.
           
      *>  Write account record to file
           WRITE ACCOUNT-RECORD.
           
           IF NOT ACCOUNT-FILE-OK
               DISPLAY " "
               DISPLAY "ERROR: Cannot create account"
               DISPLAY "File Status: " ACCOUNT-FILE-STATUS
               DISPLAY " "
               CLOSE ACCOUNT-FILE
               OPEN I-O ACCOUNT-FILE
               GO TO CREATE-ACCOUNT-END.
           
      *>  Close and reopen in I-O mode for future operations
           CLOSE ACCOUNT-FILE.
           OPEN I-O ACCOUNT-FILE.
           
      *>  Write creation transaction
           MOVE INPUT-ACCOUNT-NUMBER TO WORK-TRANS-ACCOUNT.
           MOVE TRANS-CREATE TO WORK-TRANS-TYPE.
           MOVE ZERO TO WORK-TRANS-AMOUNT.
           MOVE "Account created" TO WORK-TRANS-DESC.
           PERFORM WRITE-TRANSACTION.
           
      *>  Display success message
           DISPLAY " ".
           DISPLAY "SUCCESS: Account created successfully".
           DISPLAY "Account Number: " INPUT-ACCOUNT-NUMBER.
           DISPLAY "Customer Name: " INPUT-CUSTOMER-NAME.
           DISPLAY "Initial Balance: $0.00".
           DISPLAY " ".
           
       CREATE-ACCOUNT-END.
           CONTINUE.

      *> ****************************************************************
      *>  DEPOSIT-SECTION                                               *
      *>  Processes a deposit to an existing account                    *
      *> ****************************************************************
       DEPOSIT-SECTION.
           DISPLAY " ".
           DISPLAY "===== DEPOSIT =====".
           DISPLAY " ".
           
      *>  Accept account number from user
           DISPLAY "Enter account number: " WITH NO ADVANCING.
           ACCEPT INPUT-ACCOUNT-NUMBER.
           
      *>  Validate account number
           PERFORM VALIDATE-ACCOUNT-NUMBER.
           IF VALIDATION-FAILED
               DISPLAY " "
               DISPLAY "ERROR: " ERROR-MESSAGE
               DISPLAY " "
               GO TO DEPOSIT-END.
           
      *>  Accept deposit amount from user
           DISPLAY "Enter deposit amount: " WITH NO ADVANCING.
           ACCEPT INPUT-AMOUNT.
           
      *>  Validate amount
           PERFORM VALIDATE-AMOUNT.
           IF VALIDATION-FAILED
               DISPLAY " "
               DISPLAY "ERROR: " ERROR-MESSAGE
               DISPLAY " "
               GO TO DEPOSIT-END.
           
      *>  Search for account
           MOVE INPUT-ACCOUNT-NUMBER TO SEARCH-ACCOUNT-NUMBER.
           PERFORM SEARCH-ACCOUNT.
           
           IF ACCOUNT-NOT-FOUND
               DISPLAY " "
               DISPLAY "ERROR: Account not found"
               DISPLAY " "
               GO TO DEPOSIT-END.
           
      *>  Add deposit amount to balance
           ADD INPUT-AMOUNT TO WORK-BALANCE.
           
      *>  Read the record again to position for REWRITE
           MOVE ZERO TO RECORD-COUNT.
           CLOSE ACCOUNT-FILE.
           OPEN I-O ACCOUNT-FILE.
           
           PERFORM UNTIL RECORD-COUNT > 0
               READ ACCOUNT-FILE
                   AT END
                       DISPLAY " "
                       DISPLAY "ERROR: Account not found for update"
                       DISPLAY " "
                       GO TO DEPOSIT-END
                   NOT AT END
                       IF ACCOUNT-NUMBER = INPUT-ACCOUNT-NUMBER
                           ADD 1 TO RECORD-COUNT
                           MOVE WORK-BALANCE TO ACCOUNT-BALANCE
                           REWRITE ACCOUNT-RECORD
                           IF NOT ACCOUNT-FILE-OK
                               DISPLAY " "
                               DISPLAY "ERROR: Cannot update account"
                               DISPLAY " "
                               GO TO DEPOSIT-END
                           END-IF
                       END-IF
               END-READ
           END-PERFORM.
           
      *>  Write deposit transaction
           MOVE INPUT-ACCOUNT-NUMBER TO WORK-TRANS-ACCOUNT.
           MOVE TRANS-DEPOSIT TO WORK-TRANS-TYPE.
           MOVE INPUT-AMOUNT TO WORK-TRANS-AMOUNT.
           MOVE "Deposit" TO WORK-TRANS-DESC.
           PERFORM WRITE-TRANSACTION.
           
      *>  Display new balance
           MOVE WORK-BALANCE TO DISPLAY-BALANCE.
           DISPLAY " ".
           DISPLAY "SUCCESS: Deposit completed".
           DISPLAY "New Balance: " DISPLAY-BALANCE.
           DISPLAY " ".
           
       DEPOSIT-END.
           CONTINUE.

      *> ****************************************************************
      *>  WITHDRAWAL-SECTION                                            *
      *>  Processes a withdrawal from an existing account               *
      *> ****************************************************************
       WITHDRAWAL-SECTION.
           DISPLAY " ".
           DISPLAY "===== WITHDRAWAL =====".
           DISPLAY " ".
           
      *>  Accept account number from user
           DISPLAY "Enter account number: " WITH NO ADVANCING.
           ACCEPT INPUT-ACCOUNT-NUMBER.
           
      *>  Validate account number
           PERFORM VALIDATE-ACCOUNT-NUMBER.
           IF VALIDATION-FAILED
               DISPLAY " "
               DISPLAY "ERROR: " ERROR-MESSAGE
               DISPLAY " "
               GO TO WITHDRAWAL-END.
           
      *>  Accept withdrawal amount from user
           DISPLAY "Enter withdrawal amount: " WITH NO ADVANCING.
           ACCEPT INPUT-AMOUNT.
           
      *>  Validate amount
           PERFORM VALIDATE-AMOUNT.
           IF VALIDATION-FAILED
               DISPLAY " "
               DISPLAY "ERROR: " ERROR-MESSAGE
               DISPLAY " "
               GO TO WITHDRAWAL-END.
           
      *>  Search for account
           MOVE INPUT-ACCOUNT-NUMBER TO SEARCH-ACCOUNT-NUMBER.
           PERFORM SEARCH-ACCOUNT.
           
           IF ACCOUNT-NOT-FOUND
               DISPLAY " "
               DISPLAY "ERROR: Account not found"
               DISPLAY " "
               GO TO WITHDRAWAL-END.
           
      *>  Check if sufficient funds
           IF WORK-BALANCE < INPUT-AMOUNT
               DISPLAY " "
               DISPLAY "ERROR: Insufficient funds"
               MOVE WORK-BALANCE TO DISPLAY-BALANCE
               DISPLAY "Current Balance: " DISPLAY-BALANCE
               DISPLAY " "
               GO TO WITHDRAWAL-END.
           
      *>  Subtract withdrawal amount from balance
           SUBTRACT INPUT-AMOUNT FROM WORK-BALANCE.
           
      *>  Read the record again to position for REWRITE
           MOVE ZERO TO RECORD-COUNT.
           CLOSE ACCOUNT-FILE.
           OPEN I-O ACCOUNT-FILE.
           
           PERFORM UNTIL RECORD-COUNT > 0
               READ ACCOUNT-FILE
                   AT END
                       DISPLAY " "
                       DISPLAY "ERROR: Account not found for update"
                       DISPLAY " "
                       GO TO WITHDRAWAL-END
                   NOT AT END
                       IF ACCOUNT-NUMBER = INPUT-ACCOUNT-NUMBER
                           ADD 1 TO RECORD-COUNT
                           MOVE WORK-BALANCE TO ACCOUNT-BALANCE
                           REWRITE ACCOUNT-RECORD
                           IF NOT ACCOUNT-FILE-OK
                               DISPLAY " "
                               DISPLAY "ERROR: Cannot update account"
                               DISPLAY " "
                               GO TO WITHDRAWAL-END
                           END-IF
                       END-IF
               END-READ
           END-PERFORM.
           
      *>  Write withdrawal transaction
           MOVE INPUT-ACCOUNT-NUMBER TO WORK-TRANS-ACCOUNT.
           MOVE TRANS-WITHDRAW TO WORK-TRANS-TYPE.
           MOVE INPUT-AMOUNT TO WORK-TRANS-AMOUNT.
           MOVE "Withdrawal" TO WORK-TRANS-DESC.
           PERFORM WRITE-TRANSACTION.
           
      *>  Display new balance
           MOVE WORK-BALANCE TO DISPLAY-BALANCE.
           DISPLAY " ".
           DISPLAY "SUCCESS: Withdrawal completed".
           DISPLAY "New Balance: " DISPLAY-BALANCE.
           DISPLAY " ".
           
       WITHDRAWAL-END.
           CONTINUE.

      *> ****************************************************************
      *>  BALANCE-INQUIRY-SECTION                                       *
      *>  Displays account balance and customer information             *
      *> ****************************************************************
       BALANCE-INQUIRY-SECTION.
           DISPLAY " ".
           DISPLAY "===== BALANCE INQUIRY =====".
           DISPLAY " ".
           
      *>  Accept account number from user
           DISPLAY "Enter account number: " WITH NO ADVANCING.
           ACCEPT INPUT-ACCOUNT-NUMBER.
           
      *>  Validate account number
           PERFORM VALIDATE-ACCOUNT-NUMBER.
           IF VALIDATION-FAILED
               DISPLAY " "
               DISPLAY "ERROR: " ERROR-MESSAGE
               DISPLAY " "
               GO TO BALANCE-INQUIRY-END.
           
      *>  Search for account
           MOVE INPUT-ACCOUNT-NUMBER TO SEARCH-ACCOUNT-NUMBER.
           PERFORM SEARCH-ACCOUNT.
           
           IF ACCOUNT-NOT-FOUND
               DISPLAY " "
               DISPLAY "ERROR: Account not found"
               DISPLAY " "
               GO TO BALANCE-INQUIRY-END.
           
      *>  Display customer name and balance
           MOVE WORK-BALANCE TO DISPLAY-BALANCE.
           DISPLAY " ".
           DISPLAY "Account Number: " INPUT-ACCOUNT-NUMBER.
           DISPLAY "Customer Name: " WORK-CUSTOMER-NAME.
           DISPLAY "Current Balance: " DISPLAY-BALANCE.
           DISPLAY " ".
           
      *>  Write inquiry transaction
           MOVE INPUT-ACCOUNT-NUMBER TO WORK-TRANS-ACCOUNT.
           MOVE TRANS-INQUIRY TO WORK-TRANS-TYPE.
           MOVE ZERO TO WORK-TRANS-AMOUNT.
           MOVE "Balance inquiry" TO WORK-TRANS-DESC.
           PERFORM WRITE-TRANSACTION.
           
       BALANCE-INQUIRY-END.
           CONTINUE.

      *> ****************************************************************
      *>  TRANSACTION-HISTORY-SECTION                                   *
      *>  Displays transaction history for an account                   *
      *> ****************************************************************
       TRANSACTION-HISTORY-SECTION.
           DISPLAY " ".
           DISPLAY "===== TRANSACTION HISTORY =====".
           DISPLAY " ".
           
      *>  Accept account number from user
           DISPLAY "Enter account number: " WITH NO ADVANCING.
           ACCEPT INPUT-ACCOUNT-NUMBER.
           
      *>  Validate account number
           PERFORM VALIDATE-ACCOUNT-NUMBER.
           IF VALIDATION-FAILED
               DISPLAY " "
               DISPLAY "ERROR: " ERROR-MESSAGE
               DISPLAY " "
               GO TO TRANSACTION-HISTORY-END.
           
      *>  Verify account exists
           MOVE INPUT-ACCOUNT-NUMBER TO SEARCH-ACCOUNT-NUMBER.
           PERFORM SEARCH-ACCOUNT.
           
           IF ACCOUNT-NOT-FOUND
               DISPLAY " "
               DISPLAY "ERROR: Account not found"
               DISPLAY " "
               GO TO TRANSACTION-HISTORY-END.
           
      *>  Close and reopen TRANSACTION-FILE for sequential read
           CLOSE TRANSACTION-FILE.
           OPEN INPUT TRANSACTION-FILE.
           
           IF NOT TRANSACTION-FILE-OK
               DISPLAY " "
               DISPLAY "ERROR: Cannot open transaction file"
               DISPLAY " "
               CLOSE TRANSACTION-FILE
               OPEN EXTEND TRANSACTION-FILE
               GO TO TRANSACTION-HISTORY-END.
           
      *>  Initialize transaction count
           MOVE ZERO TO TRANSACTION-COUNT.
           SET NOT-END-OF-FILE TO TRUE.
           
      *>  Display header
           DISPLAY " ".
           DISPLAY "Transactions for Account: " INPUT-ACCOUNT-NUMBER.
           DISPLAY "Type    Amount          Date        Time".
           DISPLAY "----    ------          ----        ----".
           
      *>  Read and display matching transactions
           PERFORM UNTIL END-OF-FILE
               READ TRANSACTION-FILE INTO TRANSACTION-RECORD
                   AT END
                       SET END-OF-FILE TO TRUE
                   NOT AT END
                       IF TRANS-ACCOUNT-NUMBER = INPUT-ACCOUNT-NUMBER
                           ADD 1 TO TRANSACTION-COUNT
                           MOVE TRANS-AMOUNT TO DISPLAY-AMOUNT
                           PERFORM FORMAT-DATE-TIME
                           DISPLAY TRANS-TYPE "       " DISPLAY-AMOUNT
                               "  " DISPLAY-DATE " " DISPLAY-TIME
                       END-IF
               END-READ
           END-PERFORM.
           
      *>  Display message if no transactions found
           IF TRANSACTION-COUNT = ZERO
               DISPLAY " "
               DISPLAY "No transaction history found"
           END-IF.
           
           DISPLAY " ".
           
      *>  Close and reopen TRANSACTION-FILE for EXTEND mode
           CLOSE TRANSACTION-FILE.
           OPEN EXTEND TRANSACTION-FILE.
           
       TRANSACTION-HISTORY-END.
           CONTINUE.

      *> ****************************************************************
      *>  FORMAT-DATE-TIME                                              *
      *>  Formats date and time for display                             *
      *> ****************************************************************
       FORMAT-DATE-TIME.
      *>  Format date from YYYYMMDD to MM/DD/YYYY
           MOVE TRANS-DATE(5:2) TO DISPLAY-MONTH.
           MOVE TRANS-DATE(7:2) TO DISPLAY-DAY.
           MOVE TRANS-DATE(1:4) TO DISPLAY-YEAR.
           
      *>  Format time from HHMMSS to HH:MM:SS
           MOVE TRANS-TIME(1:2) TO DISPLAY-HOUR.
           MOVE TRANS-TIME(3:2) TO DISPLAY-MINUTE.
           MOVE TRANS-TIME(5:2) TO DISPLAY-SECOND.

      *> ****************************************************************
      *>  ERROR-HANDLER                                                 *
      *>  Handles and logs errors                                       *
      *>  Input: ERROR-TYPE, ERROR-MESSAGE                              *
      *> ****************************************************************
       ERROR-HANDLER.
      *>  Display formatted error message
           DISPLAY " ".
           DISPLAY "ERROR: " ERROR-TYPE.
           DISPLAY ERROR-MESSAGE.
           DISPLAY " ".
           
      *>  Write error transaction if account number is available
           IF INPUT-ACCOUNT-NUMBER > ZERO
               MOVE INPUT-ACCOUNT-NUMBER TO WORK-TRANS-ACCOUNT
               MOVE TRANS-ERROR TO WORK-TRANS-TYPE
               MOVE ZERO TO WORK-TRANS-AMOUNT
               MOVE ERROR-MESSAGE TO WORK-TRANS-DESC
               PERFORM WRITE-TRANSACTION
           END-IF.

      *> ****************************************************************
      *>  TERMINATION-SECTION                                           *
      *>  Closes files and displays goodbye message                     *
      *> ****************************************************************
       TERMINATION-SECTION.
      *>  Close ACCOUNT-FILE
           CLOSE ACCOUNT-FILE.
           IF NOT ACCOUNT-FILE-OK
               DISPLAY "WARNING: Error closing ACCOUNT-FILE"
               DISPLAY "File Status: " ACCOUNT-FILE-STATUS
           END-IF.
           
      *>  Close TRANSACTION-FILE
           CLOSE TRANSACTION-FILE.
           IF NOT TRANSACTION-FILE-OK
               DISPLAY "WARNING: Error closing TRANSACTION-FILE"
               DISPLAY "File Status: " TRANSACTION-FILE-STATUS
           END-IF.
           
      *>  Display goodbye message
           DISPLAY " ".
           DISPLAY "===================================".
           DISPLAY "Thank you for using our banking system".
           DISPLAY "Goodbye!".
           DISPLAY "===================================".
           
      *>  Stop program execution
           STOP RUN.

