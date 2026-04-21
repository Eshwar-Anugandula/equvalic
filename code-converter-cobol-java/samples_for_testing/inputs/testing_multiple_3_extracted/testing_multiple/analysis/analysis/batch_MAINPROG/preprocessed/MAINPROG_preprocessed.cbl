       IDENTIFICATION DIVISION.
       PROGRAM-ID. MAINPROG.
      *> ================================================================*
      *>  PROGRAM:  MAINPROG                                            *
      *>  PURPOSE:  Main program that demonstrates calling a subprogram *
      *>  DEPENDS:  CALCUTIL.cbl (subprogram)                           *
      *>            DATADEF.cpy (copybook)                              *
      *> ================================================================*
      *> AUTHOR. DEVELOPMENT-TEAM.
      *> DATE-WRITTEN. 2026-01-23.
       
       ENVIRONMENT DIVISION.
       CONFIGURATION SECTION.
       SOURCE-COMPUTER. IBM-MAINFRAME.
       OBJECT-COMPUTER. IBM-MAINFRAME.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       
      *> ----------------------------------------------------------------*
      *>  Include shared data definitions from copybook                  *
      *> ----------------------------------------------------------------*
      *> COPYBOOK-START: DATADEF
      *> COPY-STATEMENT: COPY DATADEF.
       01  WS-CALC-RECORD.
           05  WS-OPERATION          PIC X(10).
               88  WS-OP-ADD         VALUE 'ADD'.
               88  WS-OP-SUBTRACT    VALUE 'SUBTRACT'.
               88  WS-OP-MULTIPLY    VALUE 'MULTIPLY'.
               88  WS-OP-DIVIDE      VALUE 'DIVIDE'.
           05  WS-OPERAND-1          PIC S9(9)V99 COMP-3.
           05  WS-OPERAND-2          PIC S9(9)V99 COMP-3.
           05  WS-RESULT             PIC S9(9)V99 COMP-3.
           05  WS-RETURN-CODE        PIC 9(2).
               88  WS-SUCCESS        VALUE 00.
               88  WS-INVALID-OP     VALUE 01.
               88  WS-DIVIDE-BY-ZERO VALUE 02.
           05  WS-ERROR-MESSAGE      PIC X(50).
      *> COPYBOOK-END: DATADEF
       
       01  WS-DISPLAY-RESULT         PIC Z(9)9.99-.
       01  WS-CONTINUE-FLAG          PIC X VALUE 'Y'.
           88  WS-CONTINUE           VALUE 'Y' 'y'.
           88  WS-STOP               VALUE 'N' 'n'.
       
       PROCEDURE DIVISION.
       
       0000-MAIN-PROCESS.
           PERFORM 1000-INITIALIZE
           PERFORM 2000-PROCESS-CALCULATIONS
               UNTIL WS-STOP
           PERFORM 9000-TERMINATE
           STOP RUN.
       
       1000-INITIALIZE.
           DISPLAY '================================================='
           DISPLAY '       COBOL CALCULATOR - MAIN PROGRAM           '
           DISPLAY '================================================='
           DISPLAY ' '
           INITIALIZE WS-CALC-RECORD.
       
       2000-PROCESS-CALCULATIONS.
           PERFORM 2100-GET-INPUT
           PERFORM 2200-CALL-CALCULATOR
           PERFORM 2300-DISPLAY-RESULT
           PERFORM 2400-ASK-CONTINUE.
       
       2100-GET-INPUT.
           DISPLAY 'Enter first number: '
           ACCEPT WS-OPERAND-1
           
           DISPLAY 'Enter second number: '
           ACCEPT WS-OPERAND-2
           
           DISPLAY 'Enter operation (ADD/SUBTRACT/MULTIPLY/DIVIDE): '
           ACCEPT WS-OPERATION
           
           INSPECT WS-OPERATION 
               CONVERTING 'abcdefghijklmnopqrstuvwxyz'
               TO         'ABCDEFGHIJKLMNOPQRSTUVWXYZ'.
       
       2200-CALL-CALCULATOR.
      *> ----------------------------------------------------------------*
      *>  Call the CALCUTIL subprogram passing the shared data record    *
      *>  This demonstrates COBOL inter-program communication            *
      *> ----------------------------------------------------------------*
           CALL 'CALCUTIL' USING WS-CALC-RECORD
           
           IF WS-RETURN-CODE NOT = 00
               DISPLAY 'Error occurred during calculation'
               DISPLAY 'Error Code: ' WS-RETURN-CODE
               DISPLAY 'Message: ' WS-ERROR-MESSAGE
           END-IF.
       
       2300-DISPLAY-RESULT.
           IF WS-SUCCESS
               MOVE WS-RESULT TO WS-DISPLAY-RESULT
               DISPLAY ' '
               DISPLAY 'Operation: ' WS-OPERATION
               DISPLAY 'Result: ' WS-DISPLAY-RESULT
               DISPLAY ' '
           END-IF.
       
       2400-ASK-CONTINUE.
           DISPLAY 'Continue? (Y/N): '
           ACCEPT WS-CONTINUE-FLAG.
       
       9000-TERMINATE.
           DISPLAY ' '
           DISPLAY '================================================='
           DISPLAY '       PROGRAM ENDED SUCCESSFULLY                '
           DISPLAY '================================================='
           .
