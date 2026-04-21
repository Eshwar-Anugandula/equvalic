      *****************************************************************
      * COPYBOOK: INVSTRUC - INVENTORY RECORD STRUCTURE               *
      *****************************************************************
       01  INVENTORY-STRUCTURE.
           05  INV-PRODUCT-ID      PIC X(10).
           05  INV-PRODUCT-NAME    PIC X(50).
           05  INV-AVAILABLE-QTY   PIC 9(7).
           05  INV-RESERVED-QTY    PIC 9(7).
           05  INV-REORDER-LEVEL   PIC 9(5).
           05  INV-UNIT-PRICE      PIC 9(7)V99.
           05  FILLER              PIC X(108).
