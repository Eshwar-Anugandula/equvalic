       IDENTIFICATION DIVISION.
       PROGRAM-ID. BALQUERY.
      *****************************************************************
      * BALANCE QUERY PROGRAM                                         *
      * This program retrieves account balance information            *
      *****************************************************************
       
       ENVIRONMENT DIVISION.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       
      * Copy account structure
       COPY ACCOUNT.
       
      * Copy response structure  
       COPY RESPONSE.
       
       01  WS-FOUND-FLAG              PIC X(01).
           88  ACCOUNT-FOUND          VALUE 'Y'.
           88  ACCOUNT-NOT-FOUND      VALUE 'N'.
       
       LINKAGE SECTION.
       01  LS-ACCOUNT-NUMBER          PIC 9(10).
       01  LS-RESPONSE.
           05  LS-RESP-CODE           PIC 9(02).
           05  LS-RESP-MESSAGE        PIC X(50).
           05  LS-RESP-BALANCE        PIC 9(9)V99.
       
       PROCEDURE DIVISION USING LS-ACCOUNT-NUMBER LS-RESPONSE.
       
       MAIN-LOGIC.
           PERFORM INITIALIZE-PROGRAM
           PERFORM RETRIEVE-ACCOUNT-DATA
           PERFORM PREPARE-RESPONSE
           GOBACK.
       
       INITIALIZE-PROGRAM.
           INITIALIZE ACCOUNT-RECORD
           INITIALIZE INQUIRY-RESPONSE
           SET ACCOUNT-NOT-FOUND TO TRUE.
       
       RETRIEVE-ACCOUNT-DATA.
      *    Simulate account lookup (in real scenario, read from file)
           IF LS-ACCOUNT-NUMBER = 1234567890
               MOVE 1234567890 TO ACCT-NUMBER
               MOVE 'JOHN DOE' TO ACCT-HOLDER-NAME
               MOVE 'SAVINGS' TO ACCT-TYPE
               MOVE 15000.50 TO ACCT-BALANCE
               SET ACCT-ACTIVE TO TRUE
               SET ACCOUNT-FOUND TO TRUE
           ELSE IF LS-ACCOUNT-NUMBER = 9876543210
               MOVE 9876543210 TO ACCT-NUMBER
               MOVE 'JANE SMITH' TO ACCT-HOLDER-NAME
               MOVE 'CHECKING' TO ACCT-TYPE
               MOVE 8500.75 TO ACCT-BALANCE
               SET ACCT-ACTIVE TO TRUE
               SET ACCOUNT-FOUND TO TRUE
           ELSE
               SET ACCOUNT-NOT-FOUND TO TRUE
           END-IF.
       
       PREPARE-RESPONSE.
           IF ACCOUNT-FOUND
               SET RESP-SUCCESS TO TRUE
               MOVE 'ACCOUNT FOUND - BALANCE RETRIEVED' 
                   TO RESP-MESSAGE
               MOVE ACCT-BALANCE TO RESP-BALANCE
           ELSE
               SET RESP-NOT-FOUND TO TRUE
               MOVE 'ACCOUNT NOT FOUND IN SYSTEM' TO RESP-MESSAGE
               MOVE ZERO TO RESP-BALANCE
           END-IF
           
           MOVE RESP-CODE TO LS-RESP-CODE
           MOVE RESP-MESSAGE TO LS-RESP-MESSAGE
           MOVE RESP-BALANCE TO LS-RESP-BALANCE.
