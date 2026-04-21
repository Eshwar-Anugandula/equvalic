IDENTIFICATION DIVISION.
       PROGRAM-ID. TEST-SPLIT.
       PROCEDURE DIVISION.
           
      * The query below tests split string handling
           EXEC SQL
              SELECT 'Error: Inval-
      -       'id Customer Type'
              INTO :WS-MSG
              FROM DUAL
           END-EXEC.