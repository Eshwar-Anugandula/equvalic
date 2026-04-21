       IDENTIFICATION DIVISION.
       PROGRAM-ID. INVCICS.

       ENVIRONMENT DIVISION.

       DATA DIVISION.
       WORKING-STORAGE SECTION.

       01  PRODUCT-RECORD.
           05 PROD-CODE            PIC X(10).
           05 PROD-NAME            PIC X(40).
           05 PROD-CATEGORY        PIC X(02).
              88 CAT-ELECTRONICS   VALUE 'EL'.
              88 CAT-CLOTHING      VALUE 'CL'.
              88 CAT-FOOD          VALUE 'FD'.
              88 CAT-HARDWARE      VALUE 'HW'.
           05 PROD-UNIT-PRICE      PIC 9(5)V99.
           05 PROD-QTY-ON-HAND     PIC 9(5).
           05 PROD-REORDER-LEVEL   PIC 9(5).
           05 PROD-STATUS          PIC X(01).
              88 PROD-AVAILABLE    VALUE 'A'.
              88 PROD-DISCONTINUED VALUE 'D'.
              88 PROD-ON-ORDER     VALUE 'O'.
           05 PROD-LAST-UPDATED    PIC X(10).
           05 PROD-SUPPLIER-ID     PIC X(08).

       01  ORDER-RECORD.
           05 ORD-NUMBER           PIC X(12).
           05 ORD-PROD-CODE        PIC X(10).
           05 ORD-QUANTITY         PIC 9(5).
           05 ORD-UNIT-PRICE       PIC 9(5)V99.
           05 ORD-TOTAL-AMOUNT     PIC 9(7)V99.
           05 ORD-STATUS           PIC X(01).
              88 ORD-PENDING       VALUE 'P'.
              88 ORD-FULFILLED     VALUE 'F'.
              88 ORD-CANCELLED     VALUE 'C'.
              88 ORD-BACKORDERED   VALUE 'B'.
           05 ORD-DATE             PIC X(10).
           05 ORD-CUSTOMER-ID      PIC X(10).

       01  SUPPLIER-RECORD.
           05 SUPP-ID              PIC X(08).
           05 SUPP-NAME            PIC X(30).
           05 SUPP-LEAD-DAYS       PIC 9(03).
           05 SUPP-RATING          PIC X(01).
              88 SUPP-PREFERRED    VALUE 'A'.
              88 SUPP-STANDARD     VALUE 'B'.
              88 SUPP-PROBATION    VALUE 'C'.

       01  INVENTORY-MAP-DATA.
           05 MAP-PROD-CODE        PIC X(10).
           05 MAP-PROD-NAME        PIC X(40).
           05 MAP-PROD-PRICE       PIC 9(5)V99.
           05 MAP-PROD-QTY         PIC 9(5).
           05 MAP-ORD-QUANTITY     PIC 9(5).
           05 MAP-ACTION           PIC X(01).
              88 ACTION-INQUIRY    VALUE 'I'.
              88 ACTION-ADJUST     VALUE 'A'.
              88 ACTION-ORDER      VALUE 'O'.
              88 ACTION-DELETE      VALUE 'D'.
           05 MAP-MESSAGE          PIC X(60).

       01  WS-PRICE-COMMAREA.
           05 PRICE-PROD-CODE      PIC X(10).
           05 PRICE-QUANTITY       PIC 9(5).
           05 PRICE-UNIT-COST      PIC 9(5)V99.
           05 PRICE-DISCOUNT-PCT   PIC 9(3)V99.
           05 PRICE-TOTAL          PIC 9(7)V99.
           05 PRICE-RESULT-CODE    PIC 9(02).

       01  WS-REORDER-COMMAREA.
           05 REORDER-PROD-CODE    PIC X(10).
           05 REORDER-SUPPLIER-ID  PIC X(08).
           05 REORDER-QTY          PIC 9(5).
           05 REORDER-RESULT-CODE  PIC 9(02).
           05 REORDER-MSG          PIC X(40).

       01  WS-RESP                 PIC S9(8) COMP.
       01  WS-RESP2                PIC S9(8) COMP.

       01  WS-PRODUCT-CODE         PIC X(10).
       01  WS-ORDER-NUMBER         PIC X(12).
       01  WS-ADJUSTED-QTY         PIC 9(5).
       01  WS-TOTAL-COST           PIC 9(7)V99.
       01  WS-ERROR-FLAG           PIC X(01) VALUE 'N'.
       01  WS-BROWSE-COMPLETE      PIC X(01) VALUE 'N'.
       01  WS-ITEMS-FOUND          PIC 9(03) VALUE 0.
       01  WS-QUEUE-NAME           PIC X(08) VALUE 'INVQUEUE'.
       01  WS-QUEUE-ITEM           PIC 9(04) VALUE 0.
       01  WS-CURRENT-DATE         PIC X(10).

       01  WS-PRODUCT-FILE         PIC X(08) VALUE 'PRODFILE'.
       01  WS-ORDER-FILE           PIC X(08) VALUE 'ORDFILE'.
       01  WS-SUPPLIER-FILE        PIC X(08) VALUE 'SUPPFILE'.
       01  WS-PRICING-PGM          PIC X(08) VALUE 'PRICEPGM'.
       01  WS-REORDER-PGM          PIC X(08) VALUE 'REORDPGM'.
       01  WS-INV-MAP              PIC X(08) VALUE 'INVMAP'.
       01  WS-INV-MAPSET           PIC X(08) VALUE 'INVMSET'.
       01  WS-NEXT-TRANSID         PIC X(04) VALUE 'INV1'.
       LINKAGE SECTION.
      *> DFHCOMMAREA stub injected by preprocessor (CICS system area)
       01 DFHCOMMAREA PIC X(32768).

       PROCEDURE DIVISION.

       0000-MAIN-PROCESS.
           PERFORM 1000-RECEIVE-REQUEST

           IF WS-ERROR-FLAG = 'N'
               EVALUATE TRUE
                   WHEN ACTION-INQUIRY
                       PERFORM 2000-PROCESS-INQUIRY
                   WHEN ACTION-ADJUST
                       PERFORM 3000-PROCESS-ADJUSTMENT
                   WHEN ACTION-ORDER
                       PERFORM 4000-PROCESS-ORDER
                   WHEN ACTION-DELETE
                       PERFORM 5000-PROCESS-DELETE
                   WHEN OTHER
                       MOVE 'INVALID ACTION CODE' TO MAP-MESSAGE
                       MOVE 'Y' TO WS-ERROR-FLAG
               END-EVALUATE
           END-IF

           PERFORM 6000-SEND-RESPONSE

           *> [CICS] EXEC CICS RETURN
           *> [CICS] TRANSID(WS-NEXT-TRANSID)
           *> [CICS] END-EXEC
           CONTINUE

           STOP RUN.

       1000-RECEIVE-REQUEST.
           *> [CICS] EXEC CICS RECEIVE
           *> [CICS] MAP(WS-INV-MAP)
           *> [CICS] MAPSET(WS-INV-MAPSET)
           *> [CICS] INTO(INVENTORY-MAP-DATA)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] RESP2(WS-RESP2)
           *> [CICS] END-EXEC
           CONTINUE

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR RECEIVING MAP DATA' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               MOVE MAP-PROD-CODE TO WS-PRODUCT-CODE
           END-IF.

       2000-PROCESS-INQUIRY.
           PERFORM 2100-READ-PRODUCT

           IF WS-ERROR-FLAG = 'N'
               MOVE PROD-NAME TO MAP-PROD-NAME
               MOVE PROD-UNIT-PRICE TO MAP-PROD-PRICE
               MOVE PROD-QTY-ON-HAND TO MAP-PROD-QTY

               IF PROD-QTY-ON-HAND < PROD-REORDER-LEVEL
                   PERFORM 2200-BROWSE-LOW-STOCK
                   PERFORM 2300-CHECK-REORDER
               END-IF

               MOVE 'INQUIRY COMPLETED' TO MAP-MESSAGE
           END-IF.

       2100-READ-PRODUCT.
           *> [CICS] EXEC CICS READ
           *> [CICS] FILE(WS-PRODUCT-FILE)
           *> [CICS] INTO(PRODUCT-RECORD)
           *> [CICS] RIDFLD(WS-PRODUCT-CODE)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] RESP2(WS-RESP2)
           *> [CICS] END-EXEC
           CONTINUE

           EVALUATE WS-RESP
               WHEN DFHRESP(NORMAL)
                   CONTINUE
               WHEN DFHRESP(NOTFND)
                   MOVE 'PRODUCT NOT FOUND' TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               WHEN OTHER
                   MOVE 'ERROR READING PRODUCT FILE' TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
           END-EVALUATE.

       2200-BROWSE-LOW-STOCK.
           MOVE 'N' TO WS-BROWSE-COMPLETE
           MOVE 0 TO WS-ITEMS-FOUND

           *> [CICS] EXEC CICS STARTBR
           *> [CICS] FILE(WS-PRODUCT-FILE)
           *> [CICS] RIDFLD(WS-PRODUCT-CODE)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] END-EXEC
           CONTINUE

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'Y' TO WS-BROWSE-COMPLETE
           END-IF

           PERFORM UNTIL WS-BROWSE-COMPLETE = 'Y'
               *> [CICS] EXEC CICS READNEXT
               *> [CICS] FILE(WS-PRODUCT-FILE)
               *> [CICS] INTO(PRODUCT-RECORD)
               *> [CICS] RIDFLD(WS-PRODUCT-CODE)
               *> [CICS] RESP(WS-RESP)
               *> [CICS] END-EXEC
               CONTINUE

               IF WS-RESP = DFHRESP(NORMAL)
                   IF PROD-QTY-ON-HAND < PROD-REORDER-LEVEL
                       AND PROD-AVAILABLE
                       ADD 1 TO WS-ITEMS-FOUND
                       PERFORM 2210-WRITE-TO-QUEUE
                   END-IF
               ELSE
                   MOVE 'Y' TO WS-BROWSE-COMPLETE
               END-IF
           END-PERFORM

           *> [CICS] EXEC CICS ENDBR
           *> [CICS] FILE(WS-PRODUCT-FILE)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] END-EXEC.
           CONTINUE.

       2210-WRITE-TO-QUEUE.
           ADD 1 TO WS-QUEUE-ITEM

           *> [CICS] EXEC CICS WRITEQ TS
           *> [CICS] QUEUE(WS-QUEUE-NAME)
           *> [CICS] FROM(PRODUCT-RECORD)
           *> [CICS] ITEM(WS-QUEUE-ITEM)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] END-EXEC
           CONTINUE

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR WRITING TO QUEUE' TO MAP-MESSAGE
           END-IF.

       2300-CHECK-REORDER.
           IF WS-ITEMS-FOUND > 0
               MOVE WS-PRODUCT-CODE TO REORDER-PROD-CODE
               MOVE PROD-SUPPLIER-ID TO REORDER-SUPPLIER-ID
               COMPUTE REORDER-QTY =
                   PROD-REORDER-LEVEL - PROD-QTY-ON-HAND + 10

               *> [CICS] EXEC CICS LINK
               *> [CICS] PROGRAM(WS-REORDER-PGM)
               *> [CICS] COMMAREA(WS-REORDER-COMMAREA)
               *> [CICS] LENGTH(LENGTH OF WS-REORDER-COMMAREA)
               *> [CICS] RESP(WS-RESP)
               *> [CICS] END-EXEC
               CONTINUE

               IF WS-RESP NOT = DFHRESP(NORMAL)
                   MOVE 'ERROR CALLING REORDER PROGRAM'
                       TO MAP-MESSAGE
               ELSE
                   IF REORDER-RESULT-CODE = 0
                       MOVE 'O' TO PROD-STATUS
                   ELSE
                       MOVE REORDER-MSG TO MAP-MESSAGE
                   END-IF
               END-IF
           END-IF.

       3000-PROCESS-ADJUSTMENT.
           PERFORM 2100-READ-PRODUCT

           IF WS-ERROR-FLAG = 'N'
               IF PROD-DISCONTINUED
                   MOVE 'CANNOT ADJUST DISCONTINUED PRODUCT'
                       TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               ELSE
                   COMPUTE WS-ADJUSTED-QTY =
                       PROD-QTY-ON-HAND + MAP-ORD-QUANTITY
                   MOVE WS-ADJUSTED-QTY TO PROD-QTY-ON-HAND
                   MOVE FUNCTION CURRENT-DATE(1:8)
                       TO PROD-LAST-UPDATED

                   *> [CICS] EXEC CICS REWRITE
                   *> [CICS] FILE(WS-PRODUCT-FILE)
                   *> [CICS] FROM(PRODUCT-RECORD)
                   *> [CICS] RESP(WS-RESP)
                   *> [CICS] END-EXEC
                   CONTINUE

                   IF WS-RESP = DFHRESP(NORMAL)
                       MOVE 'STOCK ADJUSTED SUCCESSFULLY'
                           TO MAP-MESSAGE

                       *> [CICS] EXEC CICS SYNCPOINT
                       *> [CICS] RESP(WS-RESP)
                       *> [CICS] END-EXEC
                       CONTINUE
                   ELSE
                       MOVE 'ERROR UPDATING PRODUCT' TO MAP-MESSAGE
                       MOVE 'Y' TO WS-ERROR-FLAG

                       *> [CICS] EXEC CICS SYNCPOINT ROLLBACK
                       *> [CICS] RESP(WS-RESP)
                       *> [CICS] END-EXEC
                       CONTINUE
                   END-IF
               END-IF
           END-IF.

       4000-PROCESS-ORDER.
           PERFORM 2100-READ-PRODUCT

           IF WS-ERROR-FLAG = 'N'
               IF NOT PROD-AVAILABLE
                   MOVE 'PRODUCT NOT AVAILABLE FOR ORDER'
                       TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               ELSE
                   IF MAP-ORD-QUANTITY > PROD-QTY-ON-HAND
                       MOVE 'INSUFFICIENT STOCK' TO MAP-MESSAGE
                       MOVE 'Y' TO WS-ERROR-FLAG
                   ELSE
                       PERFORM 4100-CALCULATE-PRICING
                       IF WS-ERROR-FLAG = 'N'
                           PERFORM 4200-CREATE-ORDER
                           IF WS-ERROR-FLAG = 'N'
                               PERFORM 4300-UPDATE-STOCK
                           END-IF
                       END-IF
                   END-IF
               END-IF
           END-IF.

       4100-CALCULATE-PRICING.
           MOVE WS-PRODUCT-CODE TO PRICE-PROD-CODE
           MOVE MAP-ORD-QUANTITY TO PRICE-QUANTITY
           MOVE PROD-UNIT-PRICE TO PRICE-UNIT-COST
           MOVE ZEROS TO PRICE-DISCOUNT-PCT
           MOVE ZEROS TO PRICE-TOTAL
           MOVE ZEROS TO PRICE-RESULT-CODE

           *> [CICS] EXEC CICS LINK
           *> [CICS] PROGRAM(WS-PRICING-PGM)
           *> [CICS] COMMAREA(WS-PRICE-COMMAREA)
           *> [CICS] LENGTH(LENGTH OF WS-PRICE-COMMAREA)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] END-EXEC
           CONTINUE

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR CALLING PRICING PROGRAM' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               IF PRICE-RESULT-CODE NOT = 0
                   MOVE 'PRICING CALCULATION FAILED' TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               ELSE
                   MOVE PRICE-TOTAL TO WS-TOTAL-COST
               END-IF
           END-IF.

       4200-CREATE-ORDER.
           MOVE FUNCTION CURRENT-DATE(1:8) TO WS-ORDER-NUMBER
           STRING WS-PRODUCT-CODE DELIMITED BY SPACES
                  WS-ORDER-NUMBER DELIMITED BY SIZE
                  INTO ORD-NUMBER
           END-STRING
           MOVE WS-PRODUCT-CODE TO ORD-PROD-CODE
           MOVE MAP-ORD-QUANTITY TO ORD-QUANTITY
           MOVE PROD-UNIT-PRICE TO ORD-UNIT-PRICE
           MOVE WS-TOTAL-COST TO ORD-TOTAL-AMOUNT
           MOVE 'P' TO ORD-STATUS
           MOVE FUNCTION CURRENT-DATE(1:8) TO ORD-DATE
           MOVE MAP-PROD-CODE TO ORD-CUSTOMER-ID

           *> [CICS] EXEC CICS WRITE
           *> [CICS] FILE(WS-ORDER-FILE)
           *> [CICS] FROM(ORDER-RECORD)
           *> [CICS] RIDFLD(ORD-NUMBER)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] END-EXEC
           CONTINUE

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR CREATING ORDER' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               MOVE 'ORDER CREATED SUCCESSFULLY' TO MAP-MESSAGE
           END-IF.

       4300-UPDATE-STOCK.
           COMPUTE PROD-QTY-ON-HAND =
               PROD-QTY-ON-HAND - MAP-ORD-QUANTITY
           MOVE FUNCTION CURRENT-DATE(1:8) TO PROD-LAST-UPDATED

           *> [CICS] EXEC CICS REWRITE
           *> [CICS] FILE(WS-PRODUCT-FILE)
           *> [CICS] FROM(PRODUCT-RECORD)
           *> [CICS] RESP(WS-RESP)
           *> [CICS] END-EXEC
           CONTINUE

           IF WS-RESP = DFHRESP(NORMAL)
               *> [CICS] EXEC CICS SYNCPOINT
               *> [CICS] RESP(WS-RESP)
               *> [CICS] END-EXEC
               CONTINUE

               IF WS-RESP = DFHRESP(NORMAL)
                   MOVE 'ORDER FULFILLED AND STOCK UPDATED'
                       TO MAP-MESSAGE
               ELSE
                   MOVE 'COMMIT FAILED' TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               END-IF
           ELSE
               MOVE 'ERROR UPDATING STOCK' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG

               *> [CICS] EXEC CICS SYNCPOINT ROLLBACK
               *> [CICS] RESP(WS-RESP)
               *> [CICS] END-EXEC
               CONTINUE
           END-IF.

       5000-PROCESS-DELETE.
           PERFORM 2100-READ-PRODUCT

           IF WS-ERROR-FLAG = 'N'
               IF NOT PROD-DISCONTINUED
                   MOVE 'ONLY DISCONTINUED PRODUCTS CAN BE DELETED'
                       TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               ELSE
                   *> [CICS] EXEC CICS DELETE
                   *> [CICS] FILE(WS-PRODUCT-FILE)
                   *> [CICS] RIDFLD(WS-PRODUCT-CODE)
                   *> [CICS] RESP(WS-RESP)
                   *> [CICS] END-EXEC
                   CONTINUE

                   IF WS-RESP = DFHRESP(NORMAL)
                       *> [CICS] EXEC CICS SYNCPOINT
                       *> [CICS] RESP(WS-RESP)
                       *> [CICS] END-EXEC
                       CONTINUE
                       MOVE 'PRODUCT DELETED SUCCESSFULLY'
                           TO MAP-MESSAGE
                   ELSE
                       MOVE 'ERROR DELETING PRODUCT' TO MAP-MESSAGE
                       MOVE 'Y' TO WS-ERROR-FLAG
                   END-IF
               END-IF
           END-IF.

       6000-SEND-RESPONSE.
           MOVE WS-PRODUCT-CODE TO MAP-PROD-CODE

           *> [CICS] EXEC CICS SEND
           *> [CICS] MAP(WS-INV-MAP)
           *> [CICS] MAPSET(WS-INV-MAPSET)
           *> [CICS] FROM(INVENTORY-MAP-DATA)
           *> [CICS] ERASE
           *> [CICS] RESP(WS-RESP)
           *> [CICS] END-EXEC
           CONTINUE

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR SENDING RESPONSE' TO MAP-MESSAGE
           END-IF.

