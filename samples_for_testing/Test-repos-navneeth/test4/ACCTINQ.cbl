       IDENTIFICATION DIVISION.
       PROGRAM-ID. ACCTINQ.
       AUTHOR. SYSTEM.
      *****************************************************************
      * ACCOUNT INQUIRY PROGRAM                                       *
      * - RECEIVES ACCOUNT NUMBER FROM BMS MAP                        *
      * - VALIDATES INPUT FOR NUMERIC DATA TYPE                       *
      * - RETRIEVES ACCOUNT INFORMATION FROM DATABASE                 *
      * - DISPLAYS RESULTS OR ERROR MESSAGES                          *
      *****************************************************************
       ENVIRONMENT DIVISION.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
      *****************************************************************
      * CICS COMMUNICATION AREA                                       *
      *****************************************************************
       01  WS-COMMAREA.
           05  WS-FIRST-TIME-FLAG      PIC X(01) VALUE 'Y'.
      
      *****************************************************************
      * WORKING STORAGE VARIABLES                                     *
      *****************************************************************
       01  WS-RESPONSE                 PIC S9(08) COMP.
       01  WS-ACCOUNT-NUMBER           PIC 9(10).
       01  WS-ERROR-FLAG               PIC X(01) VALUE 'N'.
       01  WS-VALID-FLAG               PIC X(01) VALUE 'Y'.
       
      *****************************************************************
      * DATABASE RECORD STRUCTURE                                     *
      *****************************************************************
       01  ACCOUNT-RECORD.
           05  ACCT-NUMBER             PIC 9(10).
           05  ACCT-NAME               PIC X(30).
           05  ACCT-TYPE               PIC X(15).
           05  ACCT-BALANCE            PIC S9(13)V99 COMP-3.
           05  ACCT-STATUS             PIC X(10).
       
       01  WS-BALANCE-DISPLAY          PIC ZZZ,ZZZ,ZZZ.99.
       
      *****************************************************************
      * ERROR MESSAGES                                                *
      *****************************************************************
       01  WS-ERROR-MESSAGES.
           05  ERR-INVALID-INPUT       PIC X(60) VALUE
               'ERROR: ACCOUNT NUMBER MUST BE NUMERIC (10 DIGITS)'.
           05  ERR-NOT-FOUND           PIC X(60) VALUE
               'ERROR: ACCOUNT NUMBER NOT FOUND IN DATABASE'.
           05  ERR-NO-INPUT            PIC X(60) VALUE
               'ERROR: PLEASE ENTER AN ACCOUNT NUMBER'.
           05  ERR-DATABASE            PIC X(60) VALUE
               'ERROR: DATABASE ACCESS ERROR - PLEASE TRY AGAIN'.
       
      *****************************************************************
      * BMS MAP COPYBOOK                                              *
      *****************************************************************
           COPY ACCTMAP.
       
       LINKAGE SECTION.
       01  DFHCOMMAREA                 PIC X(01).
       
       PROCEDURE DIVISION.
      *****************************************************************
      * MAIN PROCESSING LOGIC                                         *
      *****************************************************************
       0000-MAIN-PROCESS.
           EVALUATE TRUE
               WHEN EIBCALEN = ZERO
                   PERFORM 1000-FIRST-TIME-PROCESS
               WHEN OTHER
                   MOVE DFHCOMMAREA TO WS-COMMAREA
                   PERFORM 2000-PROCESS-INPUT
           END-EVALUATE.
           
           EXEC CICS RETURN
               TRANSID('ACCT')
               COMMAREA(WS-COMMAREA)
               LENGTH(1)
           END-EXEC.
           
           GOBACK.

      *****************************************************************
      * FIRST TIME PROCESSING - DISPLAY INITIAL SCREEN               *
      *****************************************************************
       1000-FIRST-TIME-PROCESS.
           MOVE LOW-VALUES TO ACCTSCRО.
           MOVE 'N' TO WS-FIRST-TIME-FLAG.
           
           EXEC CICS SEND
               MAP('ACCTSCR')
               MAPSET('ACCTMAP')
               FROM(ACCTSCRО)
               ERASE
               CURSOR
           END-EXEC.
       
      *****************************************************************
      * PROCESS USER INPUT                                            *
      *****************************************************************
       2000-PROCESS-INPUT.
           PERFORM 2100-RECEIVE-MAP.
           
           IF EIBAID = DFHCLEAR OR EIBAID = DFHPF3
               EXEC CICS SEND CONTROL
                   ERASE
                   FREEKB
               END-EXEC
               EXEC CICS RETURN
               END-EXEC
           END-IF.
           
           IF EIBAID = DFHENTER
               PERFORM 3000-VALIDATE-INPUT
               IF WS-VALID-FLAG = 'Y'
                   PERFORM 4000-READ-DATABASE
               END-IF
               PERFORM 5000-SEND-MAP
           ELSE
               MOVE 'ERROR: INVALID KEY PRESSED' TO ERRMSGO
               PERFORM 5000-SEND-MAP
           END-IF.
       
      *****************************************************************
      * RECEIVE MAP FROM TERMINAL                                     *
      *****************************************************************
       2100-RECEIVE-MAP.
           EXEC CICS RECEIVE
               MAP('ACCTSCR')
               MAPSET('ACCTMAP')
               INTO(ACCTSCRІ)
           END-EXEC.
       
      *****************************************************************
      * VALIDATE ACCOUNT NUMBER INPUT                                 *
      *****************************************************************
       3000-VALIDATE-INPUT.
           MOVE 'Y' TO WS-VALID-FLAG.
           MOVE SPACES TO ERRMSGO.
           
      *    CHECK IF INPUT IS EMPTY
           IF ACCTNOI = SPACES OR ACCTNOI = LOW-VALUES
               MOVE ERR-NO-INPUT TO ERRMSGO
               MOVE 'N' TO WS-VALID-FLAG
               GO TO 3000-EXIT
           END-IF.
           
      *    VALIDATE NUMERIC DATA TYPE
           IF ACCTNOI IS NOT NUMERIC
               MOVE ERR-INVALID-INPUT TO ERRMSGO
               MOVE 'N' TO WS-VALID-FLAG
               GO TO 3000-EXIT
           END-IF.
           
      *    MOVE TO WORKING STORAGE IF VALID
           MOVE ACCTNOI TO WS-ACCOUNT-NUMBER.
           
       3000-EXIT.
           EXIT.

      *****************************************************************
      * READ ACCOUNT INFORMATION FROM DATABASE                        *
      *****************************************************************
       4000-READ-DATABASE.
           INITIALIZE ACCOUNT-RECORD.
           
           EXEC CICS READ
               FILE('ACCTFILE')
               INTO(ACCOUNT-RECORD)
               RIDFLD(WS-ACCOUNT-NUMBER)
               RESP(WS-RESPONSE)
           END-EXEC.
           
           EVALUATE WS-RESPONSE
               WHEN DFHRESP(NORMAL)
                   PERFORM 4100-FORMAT-OUTPUT
               WHEN DFHRESP(NOTFND)
                   MOVE ERR-NOT-FOUND TO ERRMSGO
                   PERFORM 4200-CLEAR-OUTPUT
               WHEN OTHER
                   MOVE ERR-DATABASE TO ERRMSGO
                   PERFORM 4200-CLEAR-OUTPUT
           END-EVALUATE.
       
      *****************************************************************
      * FORMAT OUTPUT DATA FOR DISPLAY                                *
      *****************************************************************
       4100-FORMAT-OUTPUT.
           MOVE ACCT-NAME TO ACCTNAMEO.
           MOVE ACCT-TYPE TO ACCTTYPEO.
           MOVE ACCT-BALANCE TO WS-BALANCE-DISPLAY.
           MOVE WS-BALANCE-DISPLAY TO BALANCEO.
           MOVE ACCT-STATUS TO STATUSO.
           MOVE SPACES TO ERRMSGO.
       
      *****************************************************************
      * CLEAR OUTPUT FIELDS ON ERROR                                  *
      *****************************************************************
       4200-CLEAR-OUTPUT.
           MOVE SPACES TO ACCTNAMEO.
           MOVE SPACES TO ACCTTYPEO.
           MOVE SPACES TO BALANCEO.
           MOVE SPACES TO STATUSO.
       
      *****************************************************************
      * SEND MAP TO TERMINAL                                          *
      *****************************************************************
       5000-SEND-MAP.
           EXEC CICS SEND
               MAP('ACCTSCR')
               MAPSET('ACCTMAP')
               FROM(ACCTSCRО)
               DATAONLY
               CURSOR
           END-EXEC.
