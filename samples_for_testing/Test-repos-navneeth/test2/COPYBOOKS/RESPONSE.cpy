      * RESPONSE.cpy - Response structure for balance inquiry
       01  INQUIRY-RESPONSE.
           05  RESP-CODE              PIC 9(02).
               88  RESP-SUCCESS       VALUE 00.
               88  RESP-NOT-FOUND     VALUE 01.
               88  RESP-INVALID       VALUE 02.
           05  RESP-MESSAGE           PIC X(50).
           05  RESP-BALANCE           PIC 9(9)V99.
