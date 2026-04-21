      *****************************************************************
      * COPYBOOK: ORDSTRUC - ORDER RECORD STRUCTURE                   *
      *****************************************************************
       01  ORDER-STRUCTURE.
           05  OS-ORDER-ID         PIC X(10).
           05  OS-CUSTOMER-ID      PIC X(10).
           05  OS-PRODUCT-ID       PIC X(10).
           05  OS-QUANTITY         PIC 9(5).
           05  OS-ORDER-DATE       PIC X(10).
           05  OS-ORDER-AMOUNT     PIC 9(7)V99.
           05  OS-CURRENCY         PIC X(3).
           05  FILLER              PIC X(143).
