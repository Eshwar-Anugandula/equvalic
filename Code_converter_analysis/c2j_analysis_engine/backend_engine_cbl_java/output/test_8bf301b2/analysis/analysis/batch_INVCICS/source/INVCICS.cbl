       IDENTIFICATION DIVISION.
       PROGRAM-ID. INVCICS.
      *****************************************************************
      * CICS INVENTORY MANAGEMENT PROGRAM                             *
      *                                                               *
      * Business Logic: Product inventory lookup, stock adjustment,   *
      * and order fulfillment for a warehouse system.                 *
      *                                                               *
      * CICS operations exercised:                                    *
      * - File READ, WRITE, REWRITE, DELETE                           *
      * - STARTBR / READNEXT / ENDBR (browse)                        *
      * - WRITEQ TS / READQ TS (temp storage queues)                  *
      * - LINK to sub-programs                                        *
      * - SEND / RECEIVE MAP                                          *
      * - SYNCPOINT / SYNCPOINT ROLLBACK                              *
      * - RETURN with TRANSID                                         *
      * - EVALUATE with multiple conditions                           *
      * - 88-level conditions on several fields                       *
      *****************************************************************

       ENVIRONMENT DIVISION.

       DATA DIVISION.
       WORKING-STORAGE SECTION.

      * Product Master Record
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

      * Order Record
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

      * Supplier Record
       01  SUPPLIER-RECORD.
           05 SUPP-ID              PIC X(08).
           05 SUPP-NAME            PIC X(30).
           05 SUPP-LEAD-DAYS       PIC 9(03).
           05 SUPP-RATING          PIC X(01).
              88 SUPP-PREFERRED    VALUE 'A'.
              88 SUPP-STANDARD     VALUE 'B'.
              88 SUPP-PROBATION    VALUE 'C'.

      * Screen Map Data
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

      * Communication Area for pricing sub-program
       01  WS-PRICE-COMMAREA.
           05 PRICE-PROD-CODE      PIC X(10).
           05 PRICE-QUANTITY       PIC 9(5).
           05 PRICE-UNIT-COST      PIC 9(5)V99.
           05 PRICE-DISCOUNT-PCT   PIC 9(3)V99.
           05 PRICE-TOTAL          PIC 9(7)V99.
           05 PRICE-RESULT-CODE    PIC 9(02).

      * Communication Area for reorder sub-program
       01  WS-REORDER-COMMAREA.
           05 REORDER-PROD-CODE    PIC X(10).
           05 REORDER-SUPPLIER-ID  PIC X(08).
           05 REORDER-QTY          PIC 9(5).
           05 REORDER-RESULT-CODE  PIC 9(02).
           05 REORDER-MSG          PIC X(40).

      * CICS Response Codes
       01  WS-RESP                 PIC S9(8) COMP.
       01  WS-RESP2                PIC S9(8) COMP.

      * Work Fields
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

      * Constants
       01  WS-PRODUCT-FILE         PIC X(08) VALUE 'PRODFILE'.
       01  WS-ORDER-FILE           PIC X(08) VALUE 'ORDFILE'.
       01  WS-SUPPLIER-FILE        PIC X(08) VALUE 'SUPPFILE'.
       01  WS-PRICING-PGM          PIC X(08) VALUE 'PRICEPGM'.
       01  WS-REORDER-PGM          PIC X(08) VALUE 'REORDPGM'.
       01  WS-INV-MAP              PIC X(08) VALUE 'INVMAP'.
       01  WS-INV-MAPSET           PIC X(08) VALUE 'INVMSET'.
       01  WS-NEXT-TRANSID         PIC X(04) VALUE 'INV1'.

       PROCEDURE DIVISION.

      *****************************************************************
      * MAIN PROCESSING LOGIC                                         *
      *****************************************************************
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

           EXEC CICS RETURN
               TRANSID(WS-NEXT-TRANSID)
           END-EXEC

           STOP RUN.

      *****************************************************************
      * RECEIVE REQUEST FROM TERMINAL                                 *
      *****************************************************************
       1000-RECEIVE-REQUEST.
           EXEC CICS RECEIVE
               MAP(WS-INV-MAP)
               MAPSET(WS-INV-MAPSET)
               INTO(INVENTORY-MAP-DATA)
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR RECEIVING MAP DATA' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               MOVE MAP-PROD-CODE TO WS-PRODUCT-CODE
           END-IF.

      *****************************************************************
      * INQUIRY: Read product and browse low-stock items              *
      *****************************************************************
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
           EXEC CICS READ
               FILE(WS-PRODUCT-FILE)
               INTO(PRODUCT-RECORD)
               RIDFLD(WS-PRODUCT-CODE)
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC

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

      *****************************************************************
      * BROWSE: Scan products below reorder level                     *
      *****************************************************************
       2200-BROWSE-LOW-STOCK.
           MOVE 'N' TO WS-BROWSE-COMPLETE
           MOVE 0 TO WS-ITEMS-FOUND

           EXEC CICS STARTBR
               FILE(WS-PRODUCT-FILE)
               RIDFLD(WS-PRODUCT-CODE)
               RESP(WS-RESP)
           END-EXEC

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'Y' TO WS-BROWSE-COMPLETE
           END-IF

           PERFORM UNTIL WS-BROWSE-COMPLETE = 'Y'
               EXEC CICS READNEXT
                   FILE(WS-PRODUCT-FILE)
                   INTO(PRODUCT-RECORD)
                   RIDFLD(WS-PRODUCT-CODE)
                   RESP(WS-RESP)
               END-EXEC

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

           EXEC CICS ENDBR
               FILE(WS-PRODUCT-FILE)
               RESP(WS-RESP)
           END-EXEC.

      *****************************************************************
      * WRITE LOW-STOCK ITEM TO TEMP STORAGE QUEUE                    *
      *****************************************************************
       2210-WRITE-TO-QUEUE.
           ADD 1 TO WS-QUEUE-ITEM

           EXEC CICS WRITEQ TS
               QUEUE(WS-QUEUE-NAME)
               FROM(PRODUCT-RECORD)
               ITEM(WS-QUEUE-ITEM)
               RESP(WS-RESP)
           END-EXEC

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR WRITING TO QUEUE' TO MAP-MESSAGE
           END-IF.

      *****************************************************************
      * CHECK IF REORDER IS NEEDED AND LINK TO REORDER PROGRAM        *
      *****************************************************************
       2300-CHECK-REORDER.
           IF WS-ITEMS-FOUND > 0
               MOVE WS-PRODUCT-CODE TO REORDER-PROD-CODE
               MOVE PROD-SUPPLIER-ID TO REORDER-SUPPLIER-ID
               COMPUTE REORDER-QTY =
                   PROD-REORDER-LEVEL - PROD-QTY-ON-HAND + 10

               EXEC CICS LINK
                   PROGRAM(WS-REORDER-PGM)
                   COMMAREA(WS-REORDER-COMMAREA)
                   LENGTH(LENGTH OF WS-REORDER-COMMAREA)
                   RESP(WS-RESP)
               END-EXEC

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

      *****************************************************************
      * STOCK ADJUSTMENT: Update quantity on hand                     *
      *****************************************************************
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

                   EXEC CICS REWRITE
                       FILE(WS-PRODUCT-FILE)
                       FROM(PRODUCT-RECORD)
                       RESP(WS-RESP)
                   END-EXEC

                   IF WS-RESP = DFHRESP(NORMAL)
                       MOVE 'STOCK ADJUSTED SUCCESSFULLY'
                           TO MAP-MESSAGE

                       EXEC CICS SYNCPOINT
                           RESP(WS-RESP)
                       END-EXEC
                   ELSE
                       MOVE 'ERROR UPDATING PRODUCT' TO MAP-MESSAGE
                       MOVE 'Y' TO WS-ERROR-FLAG

                       EXEC CICS SYNCPOINT ROLLBACK
                           RESP(WS-RESP)
                       END-EXEC
                   END-IF
               END-IF
           END-IF.

      *****************************************************************
      * ORDER FULFILLMENT: Create order and reduce stock              *
      *****************************************************************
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

      *****************************************************************
      * CALCULATE PRICING VIA LINKED PROGRAM                          *
      *****************************************************************
       4100-CALCULATE-PRICING.
           MOVE WS-PRODUCT-CODE TO PRICE-PROD-CODE
           MOVE MAP-ORD-QUANTITY TO PRICE-QUANTITY
           MOVE PROD-UNIT-PRICE TO PRICE-UNIT-COST
           MOVE ZEROS TO PRICE-DISCOUNT-PCT
           MOVE ZEROS TO PRICE-TOTAL
           MOVE ZEROS TO PRICE-RESULT-CODE

           EXEC CICS LINK
               PROGRAM(WS-PRICING-PGM)
               COMMAREA(WS-PRICE-COMMAREA)
               LENGTH(LENGTH OF WS-PRICE-COMMAREA)
               RESP(WS-RESP)
           END-EXEC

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

      *****************************************************************
      * CREATE ORDER RECORD                                           *
      *****************************************************************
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

           EXEC CICS WRITE
               FILE(WS-ORDER-FILE)
               FROM(ORDER-RECORD)
               RIDFLD(ORD-NUMBER)
               RESP(WS-RESP)
           END-EXEC

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR CREATING ORDER' TO MAP-MESSAGE
               MOVE 'Y' TO WS-ERROR-FLAG
           ELSE
               MOVE 'ORDER CREATED SUCCESSFULLY' TO MAP-MESSAGE
           END-IF.

      *****************************************************************
      * UPDATE STOCK AFTER ORDER                                      *
      *****************************************************************
       4300-UPDATE-STOCK.
           COMPUTE PROD-QTY-ON-HAND =
               PROD-QTY-ON-HAND - MAP-ORD-QUANTITY
           MOVE FUNCTION CURRENT-DATE(1:8) TO PROD-LAST-UPDATED

           EXEC CICS REWRITE
               FILE(WS-PRODUCT-FILE)
               FROM(PRODUCT-RECORD)
               RESP(WS-RESP)
           END-EXEC

           IF WS-RESP = DFHRESP(NORMAL)
               EXEC CICS SYNCPOINT
                   RESP(WS-RESP)
               END-EXEC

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

               EXEC CICS SYNCPOINT ROLLBACK
                   RESP(WS-RESP)
               END-EXEC
           END-IF.

      *****************************************************************
      * DELETE DISCONTINUED PRODUCT                                   *
      *****************************************************************
       5000-PROCESS-DELETE.
           PERFORM 2100-READ-PRODUCT

           IF WS-ERROR-FLAG = 'N'
               IF NOT PROD-DISCONTINUED
                   MOVE 'ONLY DISCONTINUED PRODUCTS CAN BE DELETED'
                       TO MAP-MESSAGE
                   MOVE 'Y' TO WS-ERROR-FLAG
               ELSE
                   EXEC CICS DELETE
                       FILE(WS-PRODUCT-FILE)
                       RIDFLD(WS-PRODUCT-CODE)
                       RESP(WS-RESP)
                   END-EXEC

                   IF WS-RESP = DFHRESP(NORMAL)
                       EXEC CICS SYNCPOINT
                           RESP(WS-RESP)
                       END-EXEC
                       MOVE 'PRODUCT DELETED SUCCESSFULLY'
                           TO MAP-MESSAGE
                   ELSE
                       MOVE 'ERROR DELETING PRODUCT' TO MAP-MESSAGE
                       MOVE 'Y' TO WS-ERROR-FLAG
                   END-IF
               END-IF
           END-IF.

      *****************************************************************
      * SEND RESPONSE TO TERMINAL                                     *
      *****************************************************************
       6000-SEND-RESPONSE.
           MOVE WS-PRODUCT-CODE TO MAP-PROD-CODE

           EXEC CICS SEND
               MAP(WS-INV-MAP)
               MAPSET(WS-INV-MAPSET)
               FROM(INVENTORY-MAP-DATA)
               ERASE
               RESP(WS-RESP)
           END-EXEC

           IF WS-RESP NOT = DFHRESP(NORMAL)
               MOVE 'ERROR SENDING RESPONSE' TO MAP-MESSAGE
           END-IF.

      *****************************************************************
      * END OF PROGRAM                                                *
      *****************************************************************
