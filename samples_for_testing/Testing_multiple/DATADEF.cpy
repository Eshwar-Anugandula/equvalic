      *================================================================*
      * COPYBOOK: DATADEF.cpy                                         *
      * PURPOSE:  Shared data definitions for calculation programs    *
      * USED BY:  MAINPROG.cbl, CALCUTIL.cbl                          *
      *================================================================*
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
