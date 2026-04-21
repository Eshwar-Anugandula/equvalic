       IDENTIFICATION DIVISION.
       PROGRAM-ID. MAINPROG.
      *****************************************************************
      * MAIN PROGRAM - ACCOUNT BALANCE INQUIRY SYSTEM                *
      * This program accepts account number and calls BALQUERY       *
      *****************************************************************
       
       ENVIRONMENT DIVISION.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       
      * Copy account structure
       COPY ACCOUNT.
       
      * Copy response structure
       COPY RESPONSE.
       
       01  WS-INPUT-ACCOUNT           PIC 9(10).
       01  WS-CONTINUE                PIC X(01).
       
       PROCEDURE DIVISION.
       
       MAIN-PROCESS.
           PERFORM DISPLAY-HEADER
           PERFORM PROCESS-INQUIRY UNTIL WS-CONTINUE = 'N'
           PERFORM DISPLAY-FOOTER
           STOP RUN.
       
       DISPLAY-HEADER.
           DISPLAY '========================================='
           DISPLAY '   BANK ACCOUNT BALANCE INQUIRY SYSTEM   '
           DISPLAY '========================================='
           DISPLAY SPACES.
       
       PROCESS-INQUIRY.
           PERFORM GET-ACCOUNT-NUMBER
           PERFORM CALL-BALANCE-QUERY
           PERFORM DISPLAY-RESULTS
           PERFORM ASK-CONTINUE.
       
       GET-ACCOUNT-NUMBER.
           DISPLAY 'ENTER ACCOUNT NUMBER (10 DIGITS): '
           ACCEPT WS-INPUT-ACCOUNT.
       
       CALL-BALANCE-QUERY.
      *    Initialize response structure before call
           INITIALIZE INQUIRY-RESPONSE
           
      *    Call the balance query program using copybook structures
           CALL 'BALQUERY' USING WS-INPUT-ACCOUNT
                                 INQUIRY-RESPONSE.
       
       DISPLAY-RESULTS.
           DISPLAY SPACES
           DISPLAY '--- INQUIRY RESULTS ---'
           
           EVALUATE TRUE
               WHEN RESP-SUCCESS
                   DISPLAY 'STATUS: SUCCESS'
                   DISPLAY 'MESSAGE: ' RESP-MESSAGE
                   DISPLAY 'ACCOUNT BALANCE: $' RESP-BALANCE
               WHEN RESP-NOT-FOUND
                   DISPLAY 'STATUS: NOT FOUND'
                   DISPLAY 'MESSAGE: ' RESP-MESSAGE
               WHEN OTHER
                   DISPLAY 'STATUS: ERROR'
                   DISPLAY 'MESSAGE: ' RESP-MESSAGE
           END-EVALUATE
           
           DISPLAY SPACES.
       
       ASK-CONTINUE.
           DISPLAY 'CONTINUE WITH ANOTHER INQUIRY? (Y/N): '
           ACCEPT WS-CONTINUE
           INSPECT WS-CONTINUE CONVERTING 'yn' TO 'YN'.
       
       DISPLAY-FOOTER.
           DISPLAY '========================================='
           DISPLAY '   THANK YOU FOR USING OUR SYSTEM        '
           DISPLAY '========================================='
           DISPLAY SPACES.
