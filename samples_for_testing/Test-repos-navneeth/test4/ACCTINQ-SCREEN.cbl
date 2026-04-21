       IDENTIFICATION DIVISION.
       PROGRAM-ID. ACCTINQ-SCREEN.
       AUTHOR. SYSTEM.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ACCOUNT-FILE
               ASSIGN TO "ACCOUNTS.DAT"
               ORGANIZATION IS INDEXED
               ACCESS MODE IS RANDOM
               RECORD KEY IS ACCT-KEY
               FILE STATUS IS WS-FILE-STATUS.
       
       DATA DIVISION.
       FILE SECTION.
       FD  ACCOUNT-FILE.
       01  ACCOUNT-RECORD.
           05  ACCT-KEY                PIC 9(10).
           05  ACCT-NAME               PIC X(30).
           05  ACCT-TYPE               PIC X(15).
           05  ACCT-BALANCE            PIC S9(11)V99.
           05  ACCT-STATUS             PIC X(10).
       
       WORKING-STORAGE SECTION.
       01  WS-FILE-STATUS              PIC XX.
           88  FILE-SUCCESS            VALUE "00".
           88  RECORD-NOT-FOUND        VALUE "23".
       
       01  WS-ACCOUNT-NUMBER           PIC X(10).
       01  WS-ACCOUNT-NUMBER-NUM       PIC 9(10).
       01  WS-BALANCE-DISPLAY          PIC ZZZ,ZZZ,ZZZ.99.
       01  WS-USER-CHOICE              PIC X(01).
       01  WS-VALID-FLAG               PIC X(01).
       
       01  WS-DISPLAY-NAME             PIC X(30) VALUE SPACES.
       01  WS-DISPLAY-TYPE             PIC X(15) VALUE SPACES.
       01  WS-DISPLAY-BALANCE          PIC X(15) VALUE SPACES.
       01  WS-DISPLAY-STATUS           PIC X(10) VALUE SPACES.
       01  WS-ERROR-MESSAGE            PIC X(60) VALUE SPACES.

       SCREEN SECTION.
       01  MAIN-SCREEN.
           05  BLANK SCREEN.
           05  LINE 01 COLUMN 25 VALUE "ACCOUNT INQUIRY SYSTEM"
               HIGHLIGHT.
           05  LINE 03 COLUMN 01 VALUE 
               "--------------------------------------------------------------------------------".
           
           05  LINE 05 COLUMN 10 VALUE "ACCOUNT NUMBER:".
           05  LINE 05 COLUMN 27 PIC X(10) TO WS-ACCOUNT-NUMBER
               HIGHLIGHT REQUIRED.
           
           05  LINE 07 COLUMN 01 VALUE 
               "--------------------------------------------------------------------------------".
           
           05  LINE 08 COLUMN 10 VALUE "ACCOUNT NAME  :".
           05  LINE 08 COLUMN 27 PIC X(30) FROM WS-DISPLAY-NAME.
           
           05  LINE 10 COLUMN 10 VALUE "ACCOUNT TYPE  :".
           05  LINE 10 COLUMN 27 PIC X(15) FROM WS-DISPLAY-TYPE.
           
           05  LINE 12 COLUMN 10 VALUE "BALANCE       :".
           05  LINE 12 COLUMN 27 PIC X(15) FROM WS-DISPLAY-BALANCE.
           
           05  LINE 14 COLUMN 10 VALUE "STATUS        :".
           05  LINE 14 COLUMN 27 PIC X(10) FROM WS-DISPLAY-STATUS.
           
           05  LINE 16 COLUMN 01 VALUE 
               "--------------------------------------------------------------------------------".
           
           05  LINE 20 COLUMN 10 PIC X(60) FROM WS-ERROR-MESSAGE
               FOREGROUND-COLOR 4.
           
           05  LINE 23 COLUMN 10 VALUE 
               "ENTER=PROCESS  X=EXIT" HIGHLIGHT.
       
       01  CONTINUE-SCREEN.
           05  LINE 22 COLUMN 10 VALUE 
               "PRESS ENTER TO CONTINUE...".
           05  LINE 22 COLUMN 37 PIC X TO WS-USER-CHOICE.

       PROCEDURE DIVISION.
       0000-MAIN-PROCESS.
           OPEN INPUT ACCOUNT-FILE.
           
           IF NOT FILE-SUCCESS
               DISPLAY "ERROR: CANNOT OPEN ACCOUNT FILE"
               DISPLAY "FILE STATUS: " WS-FILE-STATUS
               STOP RUN
           END-IF.
           
           PERFORM 1000-PROCESS-INQUIRY
               UNTIL WS-USER-CHOICE = "X" OR WS-USER-CHOICE = "x".
           
           CLOSE ACCOUNT-FILE.
           STOP RUN.
       
       1000-PROCESS-INQUIRY.
           PERFORM 2000-CLEAR-FIELDS.
           DISPLAY MAIN-SCREEN.
           ACCEPT MAIN-SCREEN.
           
           IF WS-ACCOUNT-NUMBER = "X" OR WS-ACCOUNT-NUMBER = "x"
               MOVE "X" TO WS-USER-CHOICE
               GO TO 1000-EXIT
           END-IF.
           
           PERFORM 3000-VALIDATE-INPUT.
           
           IF WS-VALID-FLAG = "Y"
               PERFORM 4000-READ-ACCOUNT
           END-IF.
           
           DISPLAY MAIN-SCREEN.
           ACCEPT CONTINUE-SCREEN.
           
       1000-EXIT.
           EXIT.
       
       2000-CLEAR-FIELDS.
           MOVE SPACES TO WS-ACCOUNT-NUMBER.
           MOVE SPACES TO WS-DISPLAY-NAME.
           MOVE SPACES TO WS-DISPLAY-TYPE.
           MOVE SPACES TO WS-DISPLAY-BALANCE.
           MOVE SPACES TO WS-DISPLAY-STATUS.
           MOVE SPACES TO WS-ERROR-MESSAGE.
           MOVE "Y" TO WS-VALID-FLAG.

       3000-VALIDATE-INPUT.
           MOVE "Y" TO WS-VALID-FLAG.
           MOVE SPACES TO WS-ERROR-MESSAGE.
           
           IF WS-ACCOUNT-NUMBER = SPACES
               MOVE "ERROR: PLEASE ENTER AN ACCOUNT NUMBER"
                   TO WS-ERROR-MESSAGE
               MOVE "N" TO WS-VALID-FLAG
               GO TO 3000-EXIT
           END-IF.
           
           IF WS-ACCOUNT-NUMBER IS NOT NUMERIC
               MOVE "ERROR: ACCOUNT NUMBER MUST BE NUMERIC (10 DIGITS)"
                   TO WS-ERROR-MESSAGE
               MOVE "N" TO WS-VALID-FLAG
               GO TO 3000-EXIT
           END-IF.
           
           MOVE WS-ACCOUNT-NUMBER TO WS-ACCOUNT-NUMBER-NUM.
           
       3000-EXIT.
           EXIT.
       
       4000-READ-ACCOUNT.
           MOVE WS-ACCOUNT-NUMBER-NUM TO ACCT-KEY.
           
           READ ACCOUNT-FILE
               INVALID KEY
                   PERFORM 4200-HANDLE-NOT-FOUND
               NOT INVALID KEY
                   PERFORM 4100-FORMAT-OUTPUT
           END-READ.
       
       4100-FORMAT-OUTPUT.
           MOVE ACCT-NAME TO WS-DISPLAY-NAME.
           MOVE ACCT-TYPE TO WS-DISPLAY-TYPE.
           MOVE ACCT-BALANCE TO WS-BALANCE-DISPLAY.
           MOVE WS-BALANCE-DISPLAY TO WS-DISPLAY-BALANCE.
           MOVE ACCT-STATUS TO WS-DISPLAY-STATUS.
           MOVE SPACES TO WS-ERROR-MESSAGE.
       
       4200-HANDLE-NOT-FOUND.
           MOVE "ERROR: ACCOUNT NUMBER NOT FOUND IN DATABASE"
               TO WS-ERROR-MESSAGE.
           MOVE SPACES TO WS-DISPLAY-NAME.
           MOVE SPACES TO WS-DISPLAY-TYPE.
           MOVE SPACES TO WS-DISPLAY-BALANCE.
           MOVE SPACES TO WS-DISPLAY-STATUS.
