       IDENTIFICATION DIVISION.
       PROGRAM-ID. ORDVAL.
      *> AUTHOR. SYSTEM.
       
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ORDER-FILE ASSIGN TO ORDERS
               ORGANIZATION IS SEQUENTIAL
               ACCESS MODE IS SEQUENTIAL
               FILE STATUS IS WS-ORDER-STATUS.
           
           SELECT VALID-ORDER-FILE ASSIGN TO VALIDORD
               ORGANIZATION IS SEQUENTIAL
               ACCESS MODE IS SEQUENTIAL
               FILE STATUS IS WS-VALID-STATUS.
           
           SELECT ERROR-ORDER-FILE ASSIGN TO ERRORD
               ORGANIZATION IS SEQUENTIAL
               ACCESS MODE IS SEQUENTIAL
               FILE STATUS IS WS-ERROR-STATUS.
       
       DATA DIVISION.
       FILE SECTION.
       FD  ORDER-FILE
           RECORDING MODE IS F
           BLOCK CONTAINS 0 RECORDS.
       01  ORDER-RECORD.
           05  ORD-ORDER-ID        PIC X(10).
           05  ORD-CUSTOMER-ID     PIC X(10).
           05  ORD-PRODUCT-ID      PIC X(10).
           05  ORD-QUANTITY        PIC 9(5).
           05  ORD-ORDER-DATE      PIC X(10).
           05  FILLER              PIC X(155).
       
       FD  VALID-ORDER-FILE
           RECORDING MODE IS F
           BLOCK CONTAINS 0 RECORDS.
       01  VALID-ORDER-RECORD      PIC X(200).
       
       FD  ERROR-ORDER-FILE
           RECORDING MODE IS F
           BLOCK CONTAINS 0 RECORDS.
       01  ERROR-ORDER-RECORD      PIC X(200).
       
       WORKING-STORAGE SECTION.
      *> COPYBOOK-START: ORDSTRUC
      *> COPY-STATEMENT: COPY ORDSTRUC.
       01  ORDER-STRUCTURE.
           05  OS-ORDER-ID         PIC X(10).
           05  OS-CUSTOMER-ID      PIC X(10).
           05  OS-PRODUCT-ID       PIC X(10).
           05  OS-QUANTITY         PIC 9(5).
           05  OS-ORDER-DATE       PIC X(10).
           05  OS-ORDER-AMOUNT     PIC 9(7)V99.
           05  OS-CURRENCY         PIC X(3).
           05  FILLER              PIC X(143).
      *> COPYBOOK-END: ORDSTRUC
      *> COPYBOOK-START: INVSTRUC
      *> COPY-STATEMENT: COPY INVSTRUC.
       01  INVENTORY-STRUCTURE.
           05  INV-PRODUCT-ID      PIC X(10).
           05  INV-PRODUCT-NAME    PIC X(50).
           05  INV-AVAILABLE-QTY   PIC 9(7).
           05  INV-RESERVED-QTY    PIC 9(7).
           05  INV-REORDER-LEVEL   PIC 9(5).
           05  INV-UNIT-PRICE      PIC 9(7)V99.
           05  FILLER              PIC X(108).
      *> COPYBOOK-END: INVSTRUC
       
       01  WS-FILE-STATUS.
           05  WS-ORDER-STATUS     PIC XX VALUE SPACES.
           05  WS-VALID-STATUS     PIC XX VALUE SPACES.
           05  WS-ERROR-STATUS     PIC XX VALUE SPACES.
       
       01  WS-COUNTERS.
           05  WS-ORDERS-READ      PIC 9(7) VALUE ZERO.
           05  WS-ORDERS-VALID     PIC 9(7) VALUE ZERO.
           05  WS-ORDERS-ERROR     PIC 9(7) VALUE ZERO.
       
       01  WS-EOF-FLAG             PIC X VALUE 'N'.
           88  END-OF-FILE         VALUE 'Y'.
       
       01  WS-CUSTOMER-FOUND       PIC X VALUE 'N'.
           88  CUSTOMER-EXISTS     VALUE 'Y'.
       
       *> [SQL] EXEC SQL INCLUDE SQLCA END-EXEC.
       
       *> [SQL] EXEC SQL BEGIN DECLARE SECTION END-EXEC.
       01  SQL-CUSTOMER-ID         PIC X(10).
       01  SQL-CUSTOMER-NAME       PIC X(50).
       01  SQL-CUSTOMER-STATUS     PIC X(1).
       *> [SQL] EXEC SQL END DECLARE SECTION END-EXEC.
       
       PROCEDURE DIVISION.
       0000-MAIN-PROCESS.
           PERFORM 1000-INITIALIZE
           PERFORM 2000-PROCESS-ORDERS
               UNTIL END-OF-FILE
           PERFORM 3000-FINALIZE
           STOP RUN.
       
       1000-INITIALIZE.
           OPEN INPUT ORDER-FILE
           OPEN OUTPUT VALID-ORDER-FILE
           OPEN OUTPUT ERROR-ORDER-FILE
           
           DISPLAY '*** ORDER VALIDATION STARTED ***'
           
           PERFORM 1100-READ-ORDER.
       
       1100-READ-ORDER.
           READ ORDER-FILE
               AT END
                   MOVE 'Y' TO WS-EOF-FLAG
               NOT AT END
                   ADD 1 TO WS-ORDERS-READ
           END-READ.
       
       2000-PROCESS-ORDERS.
           PERFORM 2100-VALIDATE-CUSTOMER
           
           IF CUSTOMER-EXISTS
               PERFORM 2200-WRITE-VALID-ORDER
           ELSE
               PERFORM 2300-WRITE-ERROR-ORDER
           END-IF
           
           PERFORM 1100-READ-ORDER.
       
       2100-VALIDATE-CUSTOMER.
           MOVE 'N' TO WS-CUSTOMER-FOUND
           MOVE ORD-CUSTOMER-ID TO SQL-CUSTOMER-ID
           
           *> [SQL] EXEC SQL
           *> [SQL] SELECT CUSTOMER_NAME, STATUS
           *> [SQL] INTO :SQL-CUSTOMER-NAME, :SQL-CUSTOMER-STATUS
           *> [SQL] FROM CUSTOMER
           *> [SQL] WHERE CUSTOMER_ID = :SQL-CUSTOMER-ID
           *> [SQL] END-EXEC
           CONTINUE
           
           IF SQLCODE = 0
               IF SQL-CUSTOMER-STATUS = 'A'
                   MOVE 'Y' TO WS-CUSTOMER-FOUND
               END-IF
           END-IF.
       
       2200-WRITE-VALID-ORDER.
           WRITE VALID-ORDER-RECORD FROM ORDER-RECORD
           ADD 1 TO WS-ORDERS-VALID.
       
       2300-WRITE-ERROR-ORDER.
           WRITE ERROR-ORDER-RECORD FROM ORDER-RECORD
           ADD 1 TO WS-ORDERS-ERROR.
       
       3000-FINALIZE.
           CLOSE ORDER-FILE
           CLOSE VALID-ORDER-FILE
           CLOSE ERROR-ORDER-FILE
           
           DISPLAY '*** ORDER VALIDATION COMPLETED ***'
           DISPLAY 'ORDERS READ    : ' WS-ORDERS-READ
           DISPLAY 'ORDERS VALID   : ' WS-ORDERS-VALID
           DISPLAY 'ORDERS ERROR   : ' WS-ORDERS-ERROR.
