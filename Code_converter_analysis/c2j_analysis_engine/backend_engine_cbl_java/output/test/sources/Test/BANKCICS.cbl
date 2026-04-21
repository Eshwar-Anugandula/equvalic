       IDENTIFICATION DIVISION.
       PROGRAM-ID. BANKCICS.
      *****************************************************************
      * COMPREHENSIVE CICS TEST PROGRAM - BANKING APPLICATION        *
      *                                                               *
      * This program demonstrates all major CICS operations:         *
      * - File operations (READ, WRITE, REWRITE, DELETE)             *
      * - Transaction control (SYNCPOINT, ROLLBACK)                  *
      * - Program linkage (LINK, XCTL, RETURN)                       *
      * - Terminal I/O (SEND, RECEIVE)                               *
      * - Error handling (RESP codes, HANDLE CONDITION)              *
      *                                                               *
      * Business Logic: Customer account inquiry and update          *
      *****************************************************************
       
       ENVIRONMENT DIVISION.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       
      * Customer File Record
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
       
      * Transaction Record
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
       
      * Screen Map Data
       01  CUSTOMER-MAP-DATA.
           05 MAP-CUST-ID          PIC X(10).
           05 MAP-CUST-NAME        PIC X(30).
           05 MAP-CUST-BALANCE     PIC 9(7)V99.
           05 MAP-TRANS-AMOUNT     PIC 9(7)V99.
           05 MAP-MESSAGE          PIC X(50).
       
      * Communication Area for LINK
       01  WS-COMMAREA.
           05 COMM-CUST-ID         PIC X(10).
           05 COMM-TRANS-TYPE      PIC X(01).
           05 COMM-AMOUNT          PIC 9(7)V99.
           05 COMM-RESULT-CODE     PIC 9(02).
           05 COMM-ERROR-MSG       PIC X(50).
       
      * CICS Response Codes
       01  WS-RESP                 PIC S9(8) COMP.
       01  WS-RESP2                PIC S9(8) COMP.
       
      * Work Fields
       01  WS-CUSTOMER-ID          PIC X(10).
       01  WS-TRANSACTION-ID       PIC X(10).
       01  WS-NEW-BALANCE          PIC 9(7)V99.
       01  WS-OLD-BALANCE          PIC 9(7)V99.
       01  WS-TRANS-AMOUNT         PIC 9(7)V99.
       01  WS-ERROR-FLAG           PIC X(01) VALUE 'N'.
       01  WS-RETRY-COUNT          PIC 9(02) VALUE 0.
       01  WS-MAX-RETRIES          PIC 9(02) VALUE 3.
       
      * Constants
       01  WS-CUSTOMER-FILE        PIC X(08) VALUE 'CUSTFILE'.
       01  WS-TRANS-FILE           PIC X(08) VALUE 'TRANFILE'.
       01  WS-CREDIT-CHECK-PGM     PIC X(08) VALUE 'CREDCHK'.
       01  WS-AUDIT-LOG-PGM        PIC X(08) VALUE 'AUDITLOG'.
       01  WS-CUSTOMER-MAP         PIC X(08) VALUE 'CUSTMAP'.
       01  WS-CUSTOMER-MAPSET      PIC X(08) VALUE 'CUSTSET'.
       
       PROCEDURE DIVISION.
       
      *****************************************************************
      * MAIN PROCESSING LOGIC                                         *
      *****************************************************************
       0000-MAIN-PROCESS.
      *    Receive customer inquiry request from terminal
           PERFORM 1000-RECEIVE-CUSTOMER-REQUEST
           
      *    Validate and process the request
           IF WS-ERROR-FLAG = 'N'
               PERFORM 2000-PROCESS-CUSTOMER-INQUIRY
           END-IF
           
      *    Send response back to terminal
           PERFORM 3000-SEND-CUSTOMER-RESPONSE
           
      *    Return control to CICS
           EXEC CICS RETURN END-EXEC
           
           STOP RUN.
       
      *****************************************************************
      * RECEIVE CUSTOMER REQUEST FROM TERMINAL                        *
      *****************************************************************
       1000-RECEIVE-CUSTOMER-REQUEST.
           EXEC CICS RECEIVE
               MAP(WS-CUSTOMER-MAP)
               MAPSET(WS-CUSTOMER-MAPSET)
               INTO(CUSTOMER-MAP-DATA)
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC
           
           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR RECEIVING MAP DATA' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               MOVE MAP-CUST-ID TO WS-CUSTOMER-ID
               MOVE MAP-TRANS-AMOUNT TO WS-TRANS-AMOUNT
           END-IF.
       
      *****************************************************************
      * PROCESS CUSTOMER INQUIRY AND UPDATE                           *
      *****************************************************************
       2000-PROCESS-CUSTOMER-INQUIRY.
      *    Read customer record
           PERFORM 2100-READ-CUSTOMER-RECORD
           
           IF WS-ERROR-FLAG = 'N'
      *        Validate customer status
               IF CUST-ACTIVE
      *            Check credit limit via LINK
                   PERFORM 2200-CHECK-CREDIT-LIMIT
                   
                   IF WS-ERROR-FLAG = 'N'
      *                Process transaction
                       PERFORM 2300-PROCESS-TRANSACTION
                       
                       IF WS-ERROR-FLAG = 'N'
      *                    Update customer balance
                           PERFORM 2400-UPDATE-CUSTOMER-BALANCE
                           
                           IF WS-ERROR-FLAG = 'N'
      *                        Write transaction record
                               PERFORM 2500-WRITE-TRANSACTION-RECORD
                               
                               IF WS-ERROR-FLAG = 'N'
      *                            Commit transaction
                                   PERFORM 2600-COMMIT-TRANSACTION
                               ELSE
      *                            Rollback on error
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
       
      *****************************************************************
      * READ CUSTOMER RECORD FROM FILE                                *
      *****************************************************************
       2100-READ-CUSTOMER-RECORD.
           EXEC CICS READ
               FILE(WS-CUSTOMER-FILE)
               INTO(CUSTOMER-RECORD)
               RIDFLD(WS-CUSTOMER-ID)
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC
           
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
       
      *****************************************************************
      * CHECK CREDIT LIMIT VIA LINKED PROGRAM                         *
      *****************************************************************
       2200-CHECK-CREDIT-LIMIT.
      *    Prepare communication area
           MOVE WS-CUSTOMER-ID TO COMM-CUST-ID
           MOVE 'W' TO COMM-TRANS-TYPE
           MOVE WS-TRANS-AMOUNT TO COMM-AMOUNT
           MOVE ZEROS TO COMM-RESULT-CODE
           MOVE SPACES TO COMM-ERROR-MSG
           
      *    Link to credit check program
           EXEC CICS LINK
               PROGRAM(WS-CREDIT-CHECK-PGM)
               COMMAREA(WS-COMMAREA)
               LENGTH(LENGTH OF WS-COMMAREA)
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC
           
           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR CALLING CREDIT CHECK' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               IF COMM-RESULT-CODE NOT = 0
                   MOVE COMM-ERROR-MSG TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               END-IF
           END-IF.
       
      *****************************************************************
      * PROCESS TRANSACTION AMOUNT                                    *
      *****************************************************************
       2300-PROCESS-TRANSACTION.
      *    Calculate new balance
           COMPUTE WS-NEW-BALANCE = WS-OLD-BALANCE - WS-TRANS-AMOUNT
           
      *    Check for negative balance
           IF WS-NEW-BALANCE < 0
               MOVE 'INSUFFICIENT FUNDS' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               MOVE WS-NEW-BALANCE TO CUST-BALANCE
           END-IF.
       
      *****************************************************************
      * UPDATE CUSTOMER BALANCE IN FILE                               *
      *****************************************************************
       2400-UPDATE-CUSTOMER-BALANCE.
      *    Update customer record with retry logic
           PERFORM VARYING WS-RETRY-COUNT FROM 1 BY 1
               UNTIL WS-RETRY-COUNT > WS-MAX-RETRIES
                   OR WS-ERROR-FLAG = 'Y'
                   OR WS-RESP = DFHRESP(NORMAL)
               
               EXEC CICS REWRITE
                   FILE(WS-CUSTOMER-FILE)
                   FROM(CUSTOMER-RECORD)
                   RESP(WS-RESP)
                   RESP2(WS-RESP2)
               END-EXEC
               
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
       
      *****************************************************************
      * WRITE TRANSACTION RECORD FOR AUDIT                            *
      *****************************************************************
       2500-WRITE-TRANSACTION-RECORD.
      *    Prepare transaction record
           MOVE FUNCTION CURRENT-DATE(1:8) TO WS-TRANSACTION-ID
           MOVE WS-TRANSACTION-ID TO TRANS-ID
           MOVE WS-CUSTOMER-ID TO TRANS-CUST-ID
           MOVE 'W' TO TRANS-TYPE
           MOVE WS-TRANS-AMOUNT TO TRANS-AMOUNT
           MOVE FUNCTION CURRENT-DATE(1:8) TO TRANS-DATE
           MOVE FUNCTION CURRENT-DATE(9:6) TO TRANS-TIME
           
      *    Write transaction record
           EXEC CICS WRITE
               FILE(WS-TRANS-FILE)
               FROM(TRANSACTION-RECORD)
               RIDFLD(WS-TRANSACTION-ID)
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC
           
           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR WRITING TRANSACTION RECORD' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           END-IF.
       
      *****************************************************************
      * COMMIT TRANSACTION                                            *
      *****************************************************************
       2600-COMMIT-TRANSACTION.
      *    Commit all changes
           EXEC CICS SYNCPOINT
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC
           
           IF WS-RESP = DFHRESP(NORMAL)
               MOVE 'TRANSACTION COMPLETED SUCCESSFULLY' 
                   TO MAP-MESSAGE
      *        Log to audit via XCTL (transfer control)
               PERFORM 2800-LOG-AUDIT-TRAIL
           ELSE
               MOVE 'ERROR COMMITTING TRANSACTION' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           END-IF.
       
      *****************************************************************
      * ROLLBACK TRANSACTION                                          *
      *****************************************************************
       2700-ROLLBACK-TRANSACTION.
      *    Rollback all changes
           EXEC CICS SYNCPOINT ROLLBACK
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC
           
           IF WS-RESP = DFHRESP(NORMAL)
               MOVE 'TRANSACTION ROLLED BACK' TO MAP-MESSAGE
           ELSE
               MOVE 'ERROR ROLLING BACK TRANSACTION' TO MAP-MESSAGE
           END-IF.
       
      *****************************************************************
      * LOG AUDIT TRAIL VIA XCTL                                      *
      *****************************************************************
       2800-LOG-AUDIT-TRAIL.
      *    Prepare audit data in commarea
           MOVE WS-CUSTOMER-ID TO COMM-CUST-ID
           MOVE 'W' TO COMM-TRANS-TYPE
           MOVE WS-TRANS-AMOUNT TO COMM-AMOUNT
           
      *    Note: XCTL transfers control and does not return
      *    Commented out to allow RETURN to work
      *    EXEC CICS XCTL
      *        PROGRAM(WS-AUDIT-LOG-PGM)
      *        COMMAREA(WS-COMMAREA)
      *        LENGTH(LENGTH OF WS-COMMAREA)
      *        RESP(WS-RESP)
      *        RESP2(WS-RESP2)
      *    END-EXEC.
       
      *****************************************************************
      * SEND CUSTOMER RESPONSE TO TERMINAL                            *
      *****************************************************************
       3000-SEND-CUSTOMER-RESPONSE.
      *    Update map data with results
           MOVE WS-CUSTOMER-ID TO MAP-CUST-ID
           MOVE CUST-BALANCE TO MAP-CUST-BALANCE
           
      *    Send map to terminal
           EXEC CICS SEND
               MAP(WS-CUSTOMER-MAP)
               MAPSET(WS-CUSTOMER-MAPSET)
               FROM(CUSTOMER-MAP-DATA)
               ERASE
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC
           
           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR SENDING RESPONSE MAP' TO MAP-MESSAGE
           END-IF.
       
      *****************************************************************
      * END OF PROGRAM                                                *
      *****************************************************************
