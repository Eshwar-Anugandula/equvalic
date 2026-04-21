       IDENTIFICATION DIVISION.
       PROGRAM-ID. CREATE-TEST-DATA.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ACCOUNT-FILE
               ASSIGN TO "ACCOUNTS.DAT"
               ORGANIZATION IS INDEXED
               ACCESS MODE IS SEQUENTIAL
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
       01  WS-COUNTER                  PIC 9(02) VALUE 0.
       
       PROCEDURE DIVISION.
       0000-MAIN.
           OPEN OUTPUT ACCOUNT-FILE.
           
           IF WS-FILE-STATUS NOT = "00"
               DISPLAY "ERROR OPENING FILE: " WS-FILE-STATUS
               STOP RUN
           END-IF.
           
           PERFORM 1000-CREATE-RECORDS.
           
           CLOSE ACCOUNT-FILE.
           
           DISPLAY "TEST DATA CREATED SUCCESSFULLY".
           DISPLAY WS-COUNTER " RECORDS WRITTEN".
           STOP RUN.
       
       1000-CREATE-RECORDS.
           MOVE 1234567890 TO ACCT-KEY.
           MOVE "JOHN DOE" TO ACCT-NAME.
           MOVE "CHECKING" TO ACCT-TYPE.
           MOVE 15000.50 TO ACCT-BALANCE.
           MOVE "ACTIVE" TO ACCT-STATUS.
           WRITE ACCOUNT-RECORD.
           ADD 1 TO WS-COUNTER.
           
           MOVE 9876543210 TO ACCT-KEY.
           MOVE "JANE SMITH" TO ACCT-NAME.
           MOVE "SAVINGS" TO ACCT-TYPE.
           MOVE 50000.00 TO ACCT-BALANCE.
           MOVE "ACTIVE" TO ACCT-STATUS.
           WRITE ACCOUNT-RECORD.
           ADD 1 TO WS-COUNTER.
           
           MOVE 5555555555 TO ACCT-KEY.
           MOVE "ACME CORPORATION" TO ACCT-NAME.
           MOVE "BUSINESS" TO ACCT-TYPE.
           MOVE 250000.75 TO ACCT-BALANCE.
           MOVE "ACTIVE" TO ACCT-STATUS.
           WRITE ACCOUNT-RECORD.
           ADD 1 TO WS-COUNTER.
           
           MOVE 1111111111 TO ACCT-KEY.
           MOVE "BOB JOHNSON" TO ACCT-NAME.
           MOVE "CHECKING" TO ACCT-TYPE.
           MOVE 500.25 TO ACCT-BALANCE.
           MOVE "FROZEN" TO ACCT-STATUS.
           WRITE ACCOUNT-RECORD.
           ADD 1 TO WS-COUNTER.
           
           MOVE 7777777777 TO ACCT-KEY.
           MOVE "MARY WILLIAMS" TO ACCT-NAME.
           MOVE "SAVINGS" TO ACCT-TYPE.
           MOVE 125000.00 TO ACCT-BALANCE.
           MOVE "ACTIVE" TO ACCT-STATUS.
           WRITE ACCOUNT-RECORD.
           ADD 1 TO WS-COUNTER.
