       IDENTIFICATION DIVISION.
       PROGRAM-ID. CALCUTIL.
      *> ================================================================*
      *>  PROGRAM:  CALCUTIL                                            *
      *>  PURPOSE:  Subprogram that performs arithmetic calculations    *
      *>  CALLED BY: MAINPROG.cbl                                       *
      *>  DEPENDS:  DATADEF.cpy (copybook)                              *
      *> ================================================================*
      *> AUTHOR. DEVELOPMENT-TEAM.
      *> DATE-WRITTEN. 2026-01-23.
       
       ENVIRONMENT DIVISION.
       CONFIGURATION SECTION.
       SOURCE-COMPUTER. IBM-MAINFRAME.
       OBJECT-COMPUTER. IBM-MAINFRAME.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       
       01  WS-TEMP-RESULT            PIC S9(15)V99 COMP-3.
       
       LINKAGE SECTION.
      *> ----------------------------------------------------------------*
      *>  Include shared data definitions from copybook                  *
      *>  This creates the interface for data passed from calling pgm    *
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
       
       PROCEDURE DIVISION USING WS-CALC-RECORD.
       
       0000-MAIN-PROCESS.
           PERFORM 1000-INITIALIZE
           PERFORM 2000-PERFORM-CALCULATION
           GOBACK.
       
       1000-INITIALIZE.
           MOVE 0 TO WS-RETURN-CODE
           MOVE SPACES TO WS-ERROR-MESSAGE
           MOVE 0 TO WS-RESULT.
       
       2000-PERFORM-CALCULATION.
           EVALUATE TRUE
               WHEN WS-OP-ADD
                   PERFORM 2100-ADD-OPERATION
               WHEN WS-OP-SUBTRACT
                   PERFORM 2200-SUBTRACT-OPERATION
               WHEN WS-OP-MULTIPLY
                   PERFORM 2300-MULTIPLY-OPERATION
               WHEN WS-OP-DIVIDE
                   PERFORM 2400-DIVIDE-OPERATION
               WHEN OTHER
                   PERFORM 2900-INVALID-OPERATION
           END-EVALUATE.
       
       2100-ADD-OPERATION.
           ADD WS-OPERAND-1 TO WS-OPERAND-2
               GIVING WS-RESULT
           MOVE 00 TO WS-RETURN-CODE.
       
       2200-SUBTRACT-OPERATION.
           SUBTRACT WS-OPERAND-2 FROM WS-OPERAND-1
               GIVING WS-RESULT
           MOVE 00 TO WS-RETURN-CODE.
       
       2300-MULTIPLY-OPERATION.
           MULTIPLY WS-OPERAND-1 BY WS-OPERAND-2
               GIVING WS-RESULT
           MOVE 00 TO WS-RETURN-CODE.
       
       2400-DIVIDE-OPERATION.
           IF WS-OPERAND-2 = 0
               MOVE 02 TO WS-RETURN-CODE
               MOVE 'ERROR: Division by zero is not allowed'
                   TO WS-ERROR-MESSAGE
           ELSE
               DIVIDE WS-OPERAND-1 BY WS-OPERAND-2
                   GIVING WS-RESULT ROUNDED
               MOVE 00 TO WS-RETURN-CODE
           END-IF.
       
       2900-INVALID-OPERATION.
           MOVE 01 TO WS-RETURN-CODE
           STRING 'ERROR: Invalid operation - ' DELIMITED SIZE
                  WS-OPERATION DELIMITED SPACE
                  INTO WS-ERROR-MESSAGE
           END-STRING.
