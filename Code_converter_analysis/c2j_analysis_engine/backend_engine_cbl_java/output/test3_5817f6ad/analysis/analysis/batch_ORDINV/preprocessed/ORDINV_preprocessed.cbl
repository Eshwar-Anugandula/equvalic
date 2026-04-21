       IDENTIFICATION DIVISION.
       PROGRAM-ID. ORDINV.
      *> AUTHOR. SYSTEM.
       
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT VALID-ORDER-FILE ASSIGN TO VALIDORD
               ORGANIZATION IS SEQUENTIAL
               ACCESS MODE IS SEQUENTIAL
               FILE STATUS IS WS-VALID-STATUS.
           
           SELECT UPDATED-FILE ASSIGN TO UPDATED
               ORGANIZATION IS SEQUENTIAL
               ACCESS MODE IS SEQUENTIAL
               FILE STATUS IS WS-UPDATE-STATUS.
       
       DATA DIVISION.
       FILE SECTION.
       FD  VALID-ORDER-FILE
           RECORDING MODE IS F
           BLOCK CONTAINS 0 RECORDS.
       01  VALID-ORDER-RECORD.
           05  VO-ORDER-ID         PIC X(10).
           05  VO-CUSTOMER-ID      PIC X(10).
           05  VO-PRODUCT-ID       PIC X(10).
           05  VO-QUANTITY         PIC 9(5).
           05  VO-ORDER-DATE       PIC X(10).
           05  FILLER              PIC X(155).
       
       FD  UPDATED-FILE
           RECORDING MODE IS F
           BLOCK CONTAINS 0 RECORDS.
       01  UPDATED-RECORD.
           05  UPD-ORDER-ID        PIC X(10).
           05  UPD-CUSTOMER-ID     PIC X(10).
           05  UPD-PRODUCT-ID      PIC X(10).
           05  UPD-QUANTITY        PIC 9(5).
           05  UPD-ORDER-DATE      PIC X(10).
           05  UPD-STATUS          PIC X(10).
           05  UPD-PROCESS-DATE    PIC X(10).
           05  FILLER              PIC X(195).
       
       WORKING-STORAGE SECTION.
      *> COPYBOOK-START: SQLCODES
      *> COPY-STATEMENT: COPY SQLCODES.
       01  SQL-RETURN-CODES.
           05  SQL-SUCCESS         PIC S9(4) COMP VALUE 0.
           05  SQL-NOT-FOUND       PIC S9(4) COMP VALUE 100.
           05  SQL-DUPLICATE       PIC S9(4) COMP VALUE -803.
           05  SQL-DEADLOCK        PIC S9(4) COMP VALUE -911.
           05  SQL-TIMEOUT         PIC S9(4) COMP VALUE -913.
      *> COPYBOOK-END: SQLCODES
       
       01  WS-FILE-STATUS.
           05  WS-VALID-STATUS     PIC XX VALUE SPACES.
           05  WS-UPDATE-STATUS    PIC XX VALUE SPACES.
       
       01  WS-COUNTERS.
           05  WS-ORDERS-PROC      PIC 9(7) VALUE ZERO.
           05  WS-ORDERS-SUCCESS   PIC 9(7) VALUE ZERO.
           05  WS-ORDERS-FAILED    PIC 9(7) VALUE ZERO.
       
       01  WS-EOF-FLAG             PIC X VALUE 'N'.
           88  END-OF-FILE         VALUE 'Y'.
       
       01  WS-CURRENT-DATE.
           05  WS-CURR-YEAR        PIC 9(4).
           05  WS-CURR-MONTH       PIC 9(2).
           05  WS-CURR-DAY         PIC 9(2).
       
       01  WS-FORMATTED-DATE       PIC X(10).
       
       *> [SQL] EXEC SQL INCLUDE SQLCA END-EXEC.
       
       *> [SQL] EXEC SQL BEGIN DECLARE SECTION END-EXEC.
       01  SQL-ORDER-ID            PIC X(10).
       01  SQL-PRODUCT-ID          PIC X(10).
       01  SQL-QUANTITY            PIC S9(5) COMP-3.
       01  SQL-AVAILABLE-QTY       PIC S9(5) COMP-3.
       01  SQL-ORDER-STATUS        PIC X(10).
       01  SQL-PROCESS-DATE        PIC X(10).
       *> [SQL] EXEC SQL END DECLARE SECTION END-EXEC.
       
       PROCEDURE DIVISION.
       0000-MAIN-PROCESS.
           PERFORM 1000-INITIALIZE
           PERFORM 2000-PROCESS-ORDERS
               UNTIL END-OF-FILE
           PERFORM 3000-FINALIZE
           STOP RUN.
       
       1000-INITIALIZE.
           OPEN INPUT VALID-ORDER-FILE
           OPEN OUTPUT UPDATED-FILE
           
           ACCEPT WS-CURRENT-DATE FROM DATE YYYYMMDD.
           STRING WS-CURR-YEAR '-' WS-CURR-MONTH '-' WS-CURR-DAY
               DELIMITED BY SIZE INTO WS-FORMATTED-DATE
           
           DISPLAY '*** INVENTORY UPDATE STARTED ***'
           
           PERFORM 1100-READ-ORDER.
       
       1100-READ-ORDER.
           READ VALID-ORDER-FILE
               AT END
                   MOVE 'Y' TO WS-EOF-FLAG
               NOT AT END
                   ADD 1 TO WS-ORDERS-PROC
           END-READ.
       
       2000-PROCESS-ORDERS.
           PERFORM 2100-CHECK-INVENTORY
           PERFORM 2500-WRITE-UPDATED-ORDER
           PERFORM 1100-READ-ORDER.
       
       2100-CHECK-INVENTORY.
           MOVE VO-PRODUCT-ID TO SQL-PRODUCT-ID
           MOVE VO-QUANTITY TO SQL-QUANTITY
           
           *> [SQL] EXEC SQL
           *> [SQL] SELECT AVAILABLE_QTY
           *> [SQL] INTO :SQL-AVAILABLE-QTY
           *> [SQL] FROM INVENTORY
           *> [SQL] WHERE PRODUCT_ID = :SQL-PRODUCT-ID
           *> [SQL] FOR UPDATE OF AVAILABLE_QTY
           *> [SQL] END-EXEC
           CONTINUE
           
           IF SQLCODE = 0
               IF SQL-AVAILABLE-QTY >= SQL-QUANTITY
                   PERFORM 2200-UPDATE-INVENTORY
                   PERFORM 2300-INSERT-ORDER-STATUS
                   MOVE 'PROCESSED' TO SQL-ORDER-STATUS
                   ADD 1 TO WS-ORDERS-SUCCESS
               ELSE
                   MOVE 'BACKORDER' TO SQL-ORDER-STATUS
                   PERFORM 2400-INSERT-BACKORDER
                   ADD 1 TO WS-ORDERS-FAILED
               END-IF
           ELSE
               MOVE 'ERROR' TO SQL-ORDER-STATUS
               ADD 1 TO WS-ORDERS-FAILED
           END-IF.
       
       2200-UPDATE-INVENTORY.
           COMPUTE SQL-AVAILABLE-QTY =
               SQL-AVAILABLE-QTY - SQL-QUANTITY
           
           *> [SQL] EXEC SQL
           *> [SQL] UPDATE INVENTORY
           *> [SQL] SET AVAILABLE_QTY = :SQL-AVAILABLE-QTY,
           *> [SQL] LAST_UPDATE = CURRENT TIMESTAMP
           *> [SQL] WHERE PRODUCT_ID = :SQL-PRODUCT-ID
           *> [SQL] END-EXEC
           CONTINUE
           
           IF SQLCODE NOT = 0
               *> [SQL] EXEC SQL ROLLBACK END-EXEC
               CONTINUE
           END-IF.
       
       2300-INSERT-ORDER-STATUS.
           MOVE VO-ORDER-ID TO SQL-ORDER-ID
           MOVE WS-FORMATTED-DATE TO SQL-PROCESS-DATE
           
           *> [SQL] EXEC SQL
           *> [SQL] INSERT INTO ORDER_STATUS
           *> [SQL] (ORDER_ID, STATUS, PROCESS_DATE, QUANTITY)
           *> [SQL] VALUES
           *> [SQL] (:SQL-ORDER-ID, :SQL-ORDER-STATUS,
           *> [SQL] :SQL-PROCESS-DATE, :SQL-QUANTITY)
           *> [SQL] END-EXEC
           CONTINUE
           
           IF SQLCODE = 0
               *> [SQL] EXEC SQL COMMIT END-EXEC
               CONTINUE
           ELSE
               *> [SQL] EXEC SQL ROLLBACK END-EXEC
               CONTINUE
           END-IF.
       
       2400-INSERT-BACKORDER.
           MOVE VO-ORDER-ID TO SQL-ORDER-ID
           MOVE WS-FORMATTED-DATE TO SQL-PROCESS-DATE
           
           *> [SQL] EXEC SQL
           *> [SQL] INSERT INTO ORDER_STATUS
           *> [SQL] (ORDER_ID, STATUS, PROCESS_DATE, QUANTITY)
           *> [SQL] VALUES
           *> [SQL] (:SQL-ORDER-ID, 'BACKORDER',
           *> [SQL] :SQL-PROCESS-DATE, :SQL-QUANTITY)
           *> [SQL] END-EXEC
           CONTINUE
           
           IF SQLCODE = 0
               *> [SQL] EXEC SQL COMMIT END-EXEC
               CONTINUE
           END-IF.
       
       2500-WRITE-UPDATED-ORDER.
           MOVE VO-ORDER-ID TO UPD-ORDER-ID
           MOVE VO-CUSTOMER-ID TO UPD-CUSTOMER-ID
           MOVE VO-PRODUCT-ID TO UPD-PRODUCT-ID
           MOVE VO-QUANTITY TO UPD-QUANTITY
           MOVE VO-ORDER-DATE TO UPD-ORDER-DATE
           MOVE SQL-ORDER-STATUS TO UPD-STATUS
           MOVE WS-FORMATTED-DATE TO UPD-PROCESS-DATE
           
           WRITE UPDATED-RECORD.
       
       3000-FINALIZE.
           CLOSE VALID-ORDER-FILE
           CLOSE UPDATED-FILE
           
           DISPLAY '*** INVENTORY UPDATE COMPLETED ***'
           DISPLAY 'ORDERS PROCESSED : ' WS-ORDERS-PROC
           DISPLAY 'ORDERS SUCCESS   : ' WS-ORDERS-SUCCESS
           DISPLAY 'ORDERS FAILED    : ' WS-ORDERS-FAILED.
