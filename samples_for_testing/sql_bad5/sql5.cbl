       IDENTIFICATION DIVISION.
       PROGRAM-ID. TEST-FAKE.
       PROCEDURE DIVISION.
           
      * The code below is disabled:
      * This works because the AST Parser ignores lines with '*' in Col 7
      *    EXEC SQL
      *       DROP TABLE PRODUCTION_DB
      *    END-EXEC.
       
           DISPLAY "No SQL here".