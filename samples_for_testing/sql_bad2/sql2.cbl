IDENTIFICATION DIVISION.
       PROGRAM-ID. TEST-COMMENTS.
       PROCEDURE DIVISION.
           
           EXEC SQL
              SELECT COUNT(*)
      * This line is a COBOL comment and should vanish
              INTO :WS-COUNT
              FROM ORDERS -- This is a SQL comment
              WHERE STATUS = 'A'
           END-EXEC.