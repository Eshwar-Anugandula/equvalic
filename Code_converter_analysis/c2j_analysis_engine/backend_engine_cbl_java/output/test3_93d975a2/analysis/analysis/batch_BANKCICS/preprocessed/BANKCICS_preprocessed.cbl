       IDENTIFICATION DIVISION.
       PROGRAM-ID. BANKCICS.
       
       ENVIRONMENT DIVISION.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       
       01  CUSTOMER-RECORD.
           05 CUST-ID              PIC X(10).
           05 CUST-NAME            PIC X(30).
           05 CUST-ADDRESS         PIC X(50).
           05 CUST-PHONE           PIC X(15).
           05 CUST-BALANCE         PIC 9(7)V99.
           05 CUST-STATUS          PIC X(01).
              88 CUST-ACTIVE       VALUE 'A'.
              88 CUST-INACTIVE     VALUE 'I'.
              88 CUST-SUSPENDED    VALUE 'S'.
           05 CUST-LAST-UPDATE     PIC X(10).
       
       01  TRANSACTION-RECORD.
           05 TRANS-ID             PIC X(10).
           05 TRANS-CUST-ID        PIC X(10).
           05 TRANS-TYPE           PIC X(01).
              88 TRANS-DEPOSIT     VALUE 'D'.
              88 TRANS-WITHDRAWAL  VALUE 'W'.
              88 TRANS-TRANSFER    VALUE 'T'.
           05 TRANS-AMOUNT         PIC 9(7)V99.
           05 TRANS-DATE           PIC X(10).
           05 TRANS-TIME           PIC X(08).
       
       01  CUSTOMER-MAP-DATA.
           05 MAP-CUST-ID          PIC X(10).
           05 MAP-CUST-NAME        PIC X(30).
           05 MAP-CUST-BALANCE     PIC 9(7)V99.
           05 MAP-TRANS-AMOUNT     PIC 9(7)V99.
           05 MAP-MESSAGE          PIC X(50).
       
       01  WS-COMMAREA.
           05 COMM-CUST-ID         PIC X(10).
           05 COMM-TRANS-TYPE      PIC X(01).
           05 COMM-AMOUNT          PIC 9(7)V99.
           05 COMM-RESULT-CODE     PIC 9(02).
           05 COMM-ERROR-MSG       PIC X(50).
       
       01  WS-RESP                 PIC S9(8) COMP.
       01  WS-RESP2                PIC S9(8) COMP.
       
       01  WS-CUSTOMER-ID          PIC X(10).
       01  WS-TRANSACTION-ID       PIC X(10).
       01  WS-NEW-BALANCE          PIC 9(7)V99.
       01  WS-OLD-BALANCE          PIC 9(7)V99.
       01  WS-TRANS-AMOUNT         PIC 9(7)V99.
       01  WS-ERROR-FLAG           PIC X(01) VALUE 'N'.
       01  WS-RETRY-COUNT          PIC 9(02) VALUE 0.
       01  WS-MAX-RETRIES          PIC 9(02) VALUE 3.
       
       01  WS-CUSTOMER-FILE        PIC X(08) VALUE 'CUSTFILE'.
       01  WS-TRANS-FILE           PIC X(08) VALUE 'TRANFILE'.
       01  WS-CREDIT-CHECK-PGM     PIC X(08) VALUE 'CREDCHK'.
       01  WS-AUDIT-LOG-PGM        PIC X(08) VALUE 'AUDITLOG'.
       01  WS-CUSTOMER-MAP         PIC X(08) VALUE 'CUSTMAP'.
       01  WS-CUSTOMER-MAPSET      PIC X(08) VALUE 'CUSTSET'.
       LINKAGE SECTION.
      *> DFHCOMMAREA stub injected by preprocessor (CICS system area)
       01 DFHCOMMAREA PIC X(32768).
       
       PROCEDURE DIVISION.
       
       0000-MAIN-PROCESS.
           PERFORM 1000-RECEIVE-CUSTOMER-REQUEST
           
           IF WS-ERROR-FLAG = 'N'
               PERFORM 2000-PROCESS-CUSTOMER-INQUIRY
           END-IF
           
           PERFORM 3000-SEND-CUSTOMER-RESPONSE
           
           *> [CICS] EXEC CICS RETURN END-EXEC
           CONTINUE
           
           STOP RUN.
       
       1000-RECEIVE-CUSTOMER-REQUEST.
           *> [CICS] EXEC CICS RECEIVE
           *> [CICS] MAP(WS-CUSTOMER-MAP)
           *> [CICS] MAPSET(WS-CUSTOMER-MAPSET)
           *> [CICS] INTO(CUSTOMER-MAP-DATA)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] RESP2(WS-RESP2)
           *> [CICS] END-EXEC
           CONTINUE
           
           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR RECEIVING MAP DATA' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               MOVE MAP-CUST-ID TO WS-CUSTOMER-ID
               MOVE MAP-TRANS-AMOUNT TO WS-TRANS-AMOUNT
           END-IF.
       
       2000-PROCESS-CUSTOMER-INQUIRY.
           PERFORM 2100-READ-CUSTOMER-RECORD
           
           IF WS-ERROR-FLAG = 'N'
               IF CUST-ACTIVE
                   PERFORM 2200-CHECK-CREDIT-LIMIT
                   
                   IF WS-ERROR-FLAG = 'N'
                       PERFORM 2300-PROCESS-TRANSACTION
                       
                       IF WS-ERROR-FLAG = 'N'
                           PERFORM 2400-UPDATE-CUSTOMER-BALANCE
                           
                           IF WS-ERROR-FLAG = 'N'
                               PERFORM 2500-WRITE-TRANSACTION-RECORD
                               
                               IF WS-ERROR-FLAG = 'N'
                                   PERFORM 2600-COMMIT-TRANSACTION
                               ELSE
                                   PERFORM 2700-ROLLBACK-TRANSACTION
                               END-IF
                           ELSE
                               PERFORM 2700-ROLLBACK-TRANSACTION
                           END-IF
                       END-IF
                   END-IF
               ELSE
                   MOVE 'CUSTOMER ACCOUNT NOT ACTIVE' TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               END-IF
           END-IF.
       
       2100-READ-CUSTOMER-RECORD.
           *> [CICS] EXEC CICS READ
           *> [CICS] FILE(WS-CUSTOMER-FILE)
           *> [CICS] INTO(CUSTOMER-RECORD)
           *> [CICS] RIDFLD(WS-CUSTOMER-ID)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] RESP2(WS-RESP2)
           *> [CICS] END-EXEC
           CONTINUE
           
           EVALUATE WS-RESP
               WHEN DFHRESP(NORMAL)
                   MOVE CUST-BALANCE TO WS-OLD-BALANCE
                   MOVE CUST-NAME TO MAP-CUST-NAME
                   MOVE CUST-BALANCE TO MAP-CUST-BALANCE
               WHEN DFHRESP(NOTFND)
                   MOVE 'CUSTOMER NOT FOUND' TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               WHEN DFHRESP(IOERR)
                   MOVE 'FILE I/O ERROR' TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               WHEN OTHER
                   MOVE 'UNEXPECTED ERROR READING CUSTOMER'
                       TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
           END-EVALUATE.
       
       2200-CHECK-CREDIT-LIMIT.
           MOVE WS-CUSTOMER-ID TO COMM-CUST-ID
           MOVE 'W' TO COMM-TRANS-TYPE
           MOVE WS-TRANS-AMOUNT TO COMM-AMOUNT
           MOVE ZEROS TO COMM-RESULT-CODE
           MOVE SPACES TO COMM-ERROR-MSG
           
           *> [CICS] EXEC CICS LINK
           *> [CICS] PROGRAM(WS-CREDIT-CHECK-PGM)
           *> [CICS] COMMAREA(WS-COMMAREA)
           *> [CICS] LENGTH(LENGTH OF WS-COMMAREA)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] RESP2(WS-RESP2)
           *> [CICS] END-EXEC
           CONTINUE
           
           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR CALLING CREDIT CHECK' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               IF COMM-RESULT-CODE NOT = 0
                   MOVE COMM-ERROR-MSG TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               END-IF
           END-IF.
       
       2300-PROCESS-TRANSACTION.
           COMPUTE WS-NEW-BALANCE = WS-OLD-BALANCE - WS-TRANS-AMOUNT
           
           IF WS-NEW-BALANCE < 0
               MOVE 'INSUFFICIENT FUNDS' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               MOVE WS-NEW-BALANCE TO CUST-BALANCE
           END-IF.
       
       2400-UPDATE-CUSTOMER-BALANCE.
           PERFORM VARYING WS-RETRY-COUNT FROM 1 BY 1
               UNTIL WS-RETRY-COUNT > WS-MAX-RETRIES
                   OR WS-ERROR-FLAG = 'Y'
                   OR WS-RESP = DFHRESP(NORMAL)
               
               *> [CICS] EXEC CICS REWRITE
               *> [CICS] FILE(WS-CUSTOMER-FILE)
               *> [CICS] FROM(CUSTOMER-RECORD)
               *> [CICS] RESP(WS-RESP)
               *> [CICS] RESP2(WS-RESP2)
               *> [CICS] END-EXEC
               CONTINUE
               
               EVALUATE WS-RESP
                   WHEN DFHRESP(NORMAL)
                       MOVE 'BALANCE UPDATED SUCCESSFULLY'
                           TO MAP-MESSAGE
                   WHEN DFHRESP(NOTFND)
                       MOVE 'CUSTOMER RECORD NOT FOUND FOR UPDATE'
                           TO MAP-MESSAGE
                       MOVE 'Y' TO WS-ERROR-FLAG
                   WHEN DFHRESP(IOERR)
                       IF WS-RETRY-COUNT < WS-MAX-RETRIES
                           CONTINUE
                       ELSE
                           MOVE 'FILE I/O ERROR AFTER RETRIES'
                               TO MAP-MESSAGE
                           MOVE 'Y' TO WS-ERROR-FLAG
                       END-IF
                   WHEN OTHER
                       MOVE 'UNEXPECTED ERROR UPDATING CUSTOMER'
                           TO MAP-MESSAGE
                       MOVE 'Y' TO WS-ERROR-FLAG
               END-EVALUATE
           END-PERFORM.
       
       2500-WRITE-TRANSACTION-RECORD.
           MOVE FUNCTION CURRENT-DATE(1:8) TO WS-TRANSACTION-ID
           MOVE WS-TRANSACTION-ID TO TRANS-ID
           MOVE WS-CUSTOMER-ID TO TRANS-CUST-ID
           MOVE 'W' TO TRANS-TYPE
           MOVE WS-TRANS-AMOUNT TO TRANS-AMOUNT
           MOVE FUNCTION CURRENT-DATE(1:8) TO TRANS-DATE
           MOVE FUNCTION CURRENT-DATE(9:6) TO TRANS-TIME
           
           *> [CICS] EXEC CICS WRITE
           *> [CICS] FILE(WS-TRANS-FILE)
           *> [CICS] FROM(TRANSACTION-RECORD)
           *> [CICS] RIDFLD(WS-TRANSACTION-ID)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] RESP2(WS-RESP2)
           *> [CICS] END-EXEC
           CONTINUE
           
           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR WRITING TRANSACTION RECORD' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           END-IF.
       
       2600-COMMIT-TRANSACTION.
           *> [CICS] EXEC CICS SYNCPOINT
           *> [CICS] RESP(WS-RESP)
           *> [CICS] RESP2(WS-RESP2)
           *> [CICS] END-EXEC
           CONTINUE
           
           IF WS-RESP = DFHRESP(NORMAL)
               MOVE 'TRANSACTION COMPLETED SUCCESSFULLY'
                   TO MAP-MESSAGE
               PERFORM 2800-LOG-AUDIT-TRAIL
           ELSE
               MOVE 'ERROR COMMITTING TRANSACTION' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           END-IF.
       
       2700-ROLLBACK-TRANSACTION.
           *> [CICS] EXEC CICS SYNCPOINT ROLLBACK
           *> [CICS] RESP(WS-RESP)
           *> [CICS] RESP2(WS-RESP2)
           *> [CICS] END-EXEC
           CONTINUE
           
           IF WS-RESP = DFHRESP(NORMAL)
               MOVE 'TRANSACTION ROLLED BACK' TO MAP-MESSAGE
           ELSE
               MOVE 'ERROR ROLLING BACK TRANSACTION' TO MAP-MESSAGE
           END-IF.
       
       2800-LOG-AUDIT-TRAIL.
           MOVE WS-CUSTOMER-ID TO COMM-CUST-ID
           MOVE 'W' TO COMM-TRANS-TYPE
           MOVE WS-TRANS-AMOUNT TO COMM-AMOUNT
           
      CONTINUE.
       
       3000-SEND-CUSTOMER-RESPONSE.
           MOVE WS-CUSTOMER-ID TO MAP-CUST-ID
           MOVE CUST-BALANCE TO MAP-CUST-BALANCE
           
           *> [CICS] EXEC CICS SEND
           *> [CICS] MAP(WS-CUSTOMER-MAP)
           *> [CICS] MAPSET(WS-CUSTOMER-MAPSET)
           *> [CICS] FROM(CUSTOMER-MAP-DATA)
           *> [CICS] ERASE
           *> [CICS] RESP(WS-RESP)
           *> [CICS] RESP2(WS-RESP2)
           *> [CICS] END-EXEC
           CONTINUE
           
           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR SENDING RESPONSE MAP' TO MAP-MESSAGE
           END-IF.
       
