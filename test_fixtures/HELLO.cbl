       IDENTIFICATION DIVISION.
       PROGRAM-ID. HELLO.
       AUTHOR. TEST-FIXTURE.
      *
      * Minimal COBOL program for integration testing.
      * Displays a greeting and performs basic arithmetic.
      *
       ENVIRONMENT DIVISION.
       CONFIGURATION SECTION.
       SOURCE-COMPUTER. IBM-370.
       OBJECT-COMPUTER. IBM-370.

       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-GREETING        PIC X(30) VALUE 'HELLO WORLD'.
       01  WS-COUNTER         PIC 9(4)  VALUE 0.
       01  WS-RESULT          PIC 9(8)  VALUE 0.

       PROCEDURE DIVISION.
       MAIN-PARAGRAPH.
           DISPLAY WS-GREETING
           PERFORM COUNTING-LOOP
           DISPLAY 'FINAL COUNTER: ' WS-COUNTER
           DISPLAY 'RESULT: ' WS-RESULT
           STOP RUN.

       COUNTING-LOOP.
           PERFORM VARYING WS-COUNTER FROM 1 BY 1
               UNTIL WS-COUNTER > 5
               ADD WS-COUNTER TO WS-RESULT
           END-PERFORM.
