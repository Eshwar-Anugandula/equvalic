IDENTIFICATION DIVISION.
       PROGRAM-ID. DB-CONNECT-SAMPLE.

       DATA DIVISION.
       WORKING-STORAGE SECTION.

      * Include the SQL Communications Area (handles error codes)
           EXEC SQL INCLUDE SQLCA END-EXEC.

      * Host Variables: COBOL variables that talk to SQL
           EXEC SQL BEGIN DECLARE SECTION END-EXEC.
       01  DB-CREDENTIALS.
           05  DB-NAME     PIC X(20) VALUE "MY_DATABASE".
           05  DB-USER     PIC X(20) VALUE "my_username".
           05  DB-PASS     PIC X(20) VALUE "my_password".

       01  EMPLOYEE-REC.
           05  EMP-ID      PIC 9(5).
           05  EMP-NAME    PIC X(25).
           05  EMP-ROLE    PIC X(20).
           EXEC SQL END DECLARE SECTION END-EXEC.

       PROCEDURE DIVISION.
       MAIN-LOGIC.
           DISPLAY "Starting Database Operation...".

      * 1. CONNECT TO THE DATABASE
           EXEC SQL
               CONNECT TO :DB-NAME USER :DB-USER USING :DB-PASS
           END-EXEC.

           IF SQLCODE NOT = 0
               DISPLAY "Error Connecting: " SQLCODE
               GO TO PROG-EXIT
           ELSE
               DISPLAY "Connected successfully!".

      * 2. PREPARE DATA TO INSERT
           MOVE 1001 TO EMP-ID.
           MOVE "John Doe" TO EMP-NAME.
           MOVE "Developer" TO EMP-ROLE.

      * 3. EXECUTE COMMAND (INSERT)
           EXEC SQL
               INSERT INTO EMPLOYEES (ID, NAME, ROLE)
               VALUES (:EMP-ID, :EMP-NAME, :EMP-ROLE)
           END-EXEC.

           IF SQLCODE NOT = 0
               DISPLAY "Error Inserting Data: " SQLCODE
               EXEC SQL ROLLBACK END-EXEC
           ELSE
               DISPLAY "Record Inserted.".

      * 4. SAVE IT (COMMIT)
           EXEC SQL COMMIT END-EXEC.
           DISPLAY "Changes Saved (Committed).".

      * 5. DISCONNECT
           EXEC SQL CONNECT RESET END-EXEC.

       PROG-EXIT.
           STOP RUN.