
      ******************************************************************
      * PROGRAM-ID: SALES-PROCESS                                      *
      * PURPOSE: PROCESSES SALES ORDER RECORDS, CALCULATES TOTALS,     *
      * APPLIES DISCOUNTS/TAX, AND GENERATES A REPORT.        *
      * AUTHOR: GEMINI                                                 *
      ******************************************************************
       IDENTIFICATION DIVISION.
       PROGRAM-ID. SALES-PROCESS.
       DATE-WRITTEN. NOVEMBER 24, 2025.

       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT SALES-INPUT ASSIGN TO "ORDERS.DAT"
               ORGANIZATION IS LINE SEQUENTIAL.
           SELECT SALES-REPORT ASSIGN TO "SALES.RPT"
               ORGANIZATION IS LINE SEQUENTIAL.
           SELECT AUDIT-FILE ASSIGN TO "AUDIT.LOG"
               ORGANIZATION IS LINE SEQUENTIAL.

      ******************************************************************
       DATA DIVISION.
       FILE SECTION.

      * Sales Input File Definition (Fichier 1)
       FD  SALES-INPUT.
       01  SALES-RECORD-IN.
           05  SR-CUSTOMER-ID      PIC X(10).
           05  SR-ORDER-DATE       PIC 9(8).
           05  SR-ITEM-DETAILS.
               10  SR-LINE-ITEM OCCURS 10 TIMES.
                   15  SR-PROD-ID      PIC X(5).
                   15  SR-QUANTITY     PIC 9(3).
                   15  SR-FILLER       PIC X(2).

      * Sales Report File Definition (Fichier 2)
       FD  SALES-REPORT.
       01  REPORT-LINE-OUT         PIC X(132).

      * Audit/Error File Definition (Fichier 3)
       FD  AUDIT-FILE.
       01  AUDIT-RECORD-OUT        PIC X(132).

      ******************************************************************
       WORKING-STORAGE SECTION.

      * Control Variables (WS-FLAGS)
       01  WS-FLAGS.
           05  WS-SALES-EOF-FLAG   PIC X(1) VALUE 'N'.
           88  SALES-EOF           VALUE 'Y'.
           05  WS-VALID-RECORD-FLAG PIC X(1) VALUE 'Y'.
           88  RECORD-IS-VALID     VALUE 'Y'.
           88  RECORD-HAS-ERROR    VALUE 'N'.

      * Constants and Global Variables (WS-CONSTANTS)
       01  WS-CONSTANTS.
           05  WS-TAX-RATE         PIC V9(4) VALUE 0.0825.
           05  WS-MAX-ITEMS        PIC 9(2) VALUE 10.
           05  WS-DISCOUNT-THRESHOLD PIC 9(4)V9(2) VALUE 500.00.
           05  WS-DISCOUNT-RATE    PIC V9(2) VALUE 0.10.

      * Calculation Variables (WS-CALCULATIONS)
       01  WS-CALCULATIONS.
           05  WS-LINE-TOTAL       PIC 9(5)V9(2) VALUE ZERO.
           05  WS-SUB-TOTAL        PIC 9(6)V9(2) VALUE ZERO.
           05  WS-TOTAL-DISCOUNT   PIC 9(5)V9(2) VALUE ZERO.
           05  WS-SALES-TAX-AMT    PIC 9(5)V9(2) VALUE ZERO.
           05  WS-ORDER-TOTAL      PIC 9(6)V9(2) VALUE ZERO.
           05  WS-TEMP-PRICE       PIC 9(4)V9(2) VALUE ZERO.
           05  WS-INDEX            PIC 9(2) VALUE ZERO.

      * Product Master Table (Inline Initialization) (WS-PRODUCT-TABLE)
       01  WS-PRODUCT-DATA.
           05  FILLER              PIC X(25) VALUE 'A1010WIDGET-X  015.00'.
           05  FILLER              PIC X(25) VALUE 'B2020GADGET-Y  099.99'.
           05  FILLER              PIC X(25) VALUE 'C3030DOOHICKEY 005.50'.
           05  FILLER              PIC X(25) VALUE 'D4040THINGAMAJ 125.00'.
           05  FILLER              PIC X(25) VALUE 'E5050FLIMFLAM  050.00'.

       01  WS-PRODUCT-TABLE REDEFINES WS-PRODUCT-DATA.
           05  WS-PROD-ENTRY OCCURS 5 TIMES
               INDEXED BY WS-PROD-IDX.
               10  WS-PROD-ID      PIC X(5).
               10  WS-PROD-DESC    PIC X(12).
               10  WS-PROD-PRICE   PIC 9(4)V9(2).

      * Report Heading and Detail Lines (WS-REPORT-LAYOUTS)
       01  WS-REPORT-LAYOUTS.
           05  HL-TITLE-LINE.
               10  FILLER          PIC X(30) VALUE SPACES.
               10  FILLER          PIC X(70) VALUE
                  'SALES ORDER TRANSACTION REPORT'.
               10  FILLER          PIC X(32) VALUE SPACES.

           05  HL-COLUMN-HEADERS.
               10  FILLER          PIC X(1) VALUE SPACES.
               10  FILLER          PIC X(10) VALUE 'CUSTOMER'.
               10  FILLER          PIC X(10) VALUE 'ORDER DATE'.
               10  FILLER          PIC X(22) VALUE 'PROD ID'.
               10  FILLER          PIC X(18) VALUE 'QTY'.
               10  FILLER          PIC X(15) VALUE 'PRICE'.
               10  FILLER          PIC X(14) VALUE 'LINE TOTAL'.
               10  FILLER          PIC X(42) VALUE SPACES.
               10  HL-SEP-LINE     PIC X(132) VALUE ALL '-'.

           05  DL-DETAIL-LINE.
               10  FILLER          PIC X(1) VALUE SPACES.
               10  DL-CUSTOMER-ID  PIC X(10).
               10  FILLER          PIC X(3) VALUE SPACES.
               10  DL-ORDER-DATE   PIC 99/99/9999.
               10  FILLER          PIC X(5) VALUE SPACES.
               10  DL-PROD-ID      PIC X(5).
               10  FILLER          PIC X(5) VALUE SPACES.
               10  DL-PROD-DESC    PIC X(12).
               10  FILLER          PIC X(3) VALUE SPACES.
               10  DL-QUANTITY     PIC ZZZ9.
               10  FILLER          PIC X(3) VALUE SPACES.
               10  DL-UNIT-PRICE   PIC ZZZ9.99.
               10  FILLER          PIC X(3) VALUE SPACES.
               10  DL-LINE-TOTAL   PIC ZZZZ9.99.
               10  FILLER          PIC X(42) VALUE SPACES.

           05  TL-SUMMARY-LINE.
               10  FILLER          PIC X(75) VALUE SPACES.
               10  FILLER          PIC X(20) VALUE 'TOTAL ORDER VALUE:'.
               10  TL-ORDER-TOTAL  PIC $$,$$$,$$9.99.

      * Audit Line Layout (WS-AUDIT-LAYOUT)
       01  WS-AUDIT-LAYOUT.
           05  AL-ERROR-LINE.
               10  AL-CUSTOMER-ID  PIC X(10).
               10  FILLER          PIC X(2) VALUE SPACES.
               10  AL-ORDER-DATE   PIC 9(8).
               10  FILLER          PIC X(2) VALUE SPACES.
               10  AL-ERROR-MSG    PIC X(100).
               10  FILLER          PIC X(10) VALUE SPACES.

      ******************************************************************
       PROCEDURE DIVISION.
       0000-MAIN-LOGIC.
           PERFORM 1000-INITIALIZE.
           PERFORM 2000-PROCESS-MAIN-LOOP
               UNTIL SALES-EOF.
           PERFORM 3000-TERMINATE.
           STOP RUN.

      * 1000-INITIALIZE: Open files and prime the read.
       1000-INITIALIZE.
           OPEN INPUT SALES-INPUT.
           OPEN OUTPUT SALES-REPORT
                       AUDIT-FILE.
           PERFORM 1100-WRITE-HEADERS.
           PERFORM 1200-READ-SALES-RECORD.

      * 1100-WRITE-HEADERS: Write report titles and column headings.
       1100-WRITE-HEADERS.
           MOVE HL-TITLE-LINE TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.
           MOVE SPACES TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.
           MOVE HL-COLUMN-HEADERS TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.
           MOVE HL-SEP-LINE TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.

      * 1200-READ-SALES-RECORD: Read one record from the sales file.
       1200-READ-SALES-RECORD.
           READ SALES-INPUT INTO SALES-RECORD-IN
               AT END MOVE 'Y' TO WS-SALES-EOF-FLAG
           END-READ.

      * 2000-PROCESS-MAIN-LOOP: Main processing loop for each record.
       2000-PROCESS-MAIN-LOOP.
           MOVE 'Y' TO WS-VALID-RECORD-FLAG.
           PERFORM 2100-RESET-CALCULATIONS.
           PERFORM 2200-PROCESS-LINE-ITEMS
               VARYING WS-INDEX FROM 1 BY 1 UNTIL WS-INDEX > WS-MAX-ITEMS.
           
           IF RECORD-IS-VALID
               PERFORM 2300-CALCULATE-TOTALS
               PERFORM 2400-WRITE-REPORT-DETAIL
           ELSE
               PERFORM 2500-WRITE-AUDIT-RECORD
           END-IF.
           PERFORM 1200-READ-SALES-RECORD.

      * 2100-RESET-CALCULATIONS: Clear accumulators for a new record.
       2100-RESET-CALCULATIONS.
           INITIALIZE WS-CALCULATIONS
           REPLACING NUMERIC DATA BY ZERO
           ALPHANUMERIC DATA BY SPACES.

      * 2200-PROCESS-LINE-ITEMS: Validate and calculate each line item.
       2200-PROCESS-LINE-ITEMS.
      * Validate product ID and fetch price using indexed search.
           SET WS-PROD-IDX TO 1.
           SEARCH WS-PROD-ENTRY
               WHEN SR-PROD-ID OF SR-LINE-ITEM(WS-INDEX)
                    = WS-PROD-ID OF WS-PROD-ENTRY(WS-PROD-IDX)
                   MOVE WS-PROD-PRICE OF WS-PROD-ENTRY(WS-PROD-IDX)
                       TO WS-TEMP-PRICE
               WHEN OTHER
                   MOVE 'N' TO WS-VALID-RECORD-FLAG
                   MOVE 'Invalid Product ID' TO AL-ERROR-MSG OF AL-ERROR-LINE
                   PERFORM 2500-WRITE-AUDIT-RECORD
                   MOVE WS-MAX-ITEMS TO WS-INDEX  *> Abort the inner loop
           END-SEARCH.

           IF RECORD-IS-VALID
      * Calculate Line Item Total
               COMPUTE WS-LINE-TOTAL ROUNDED =
                   WS-TEMP-PRICE * SR-QUANTITY OF SR-LINE-ITEM(WS-INDEX)
      * Accumulate Sub-Total
               ADD WS-LINE-TOTAL TO WS-SUB-TOTAL
      * Write the detail line immediately to the report
               PERFORM 2400-WRITE-LINE-DETAIL
           END-IF.

      * 2300-CALCULATE-TOTALS: Apply business logic (Discount & Tax).
       2300-CALCULATE-TOTALS.
      * Apply Discount if sub-total hits threshold
           IF WS-SUB-TOTAL >= WS-DISCOUNT-THRESHOLD
               COMPUTE WS-TOTAL-DISCOUNT ROUNDED =
                   WS-SUB-TOTAL * WS-DISCOUNT-RATE
           END-IF.

      * Calculate Tax
           COMPUTE WS-SALES-TAX-AMT ROUNDED =
               (WS-SUB-TOTAL - WS-TOTAL-DISCOUNT) * WS-TAX-RATE.

      * Calculate Final Total
           COMPUTE WS-ORDER-TOTAL ROUNDED =
               WS-SUB-TOTAL - WS-TOTAL-DISCOUNT + WS-SALES-TAX-AMT.

      * 2400-WRITE-LINE-DETAIL: Write a single line item detail to report.
       2400-WRITE-LINE-DETAIL.
           MOVE SR-CUSTOMER-ID TO DL-CUSTOMER-ID.
           MOVE SR-ORDER-DATE TO DL-ORDER-DATE.
           MOVE SR-PROD-ID OF SR-LINE-ITEM(WS-INDEX) TO DL-PROD-ID.
           MOVE WS-PROD-DESC OF WS-PROD-ENTRY(WS-PROD-IDX) TO DL-PROD-DESC.
           MOVE SR-QUANTITY OF SR-LINE-ITEM(WS-INDEX) TO DL-QUANTITY.
           MOVE WS-TEMP-PRICE TO DL-UNIT-PRICE.
           MOVE WS-LINE-TOTAL TO DL-LINE-TOTAL.
           MOVE DL-DETAIL-LINE TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.

      * 2400-WRITE-REPORT-DETAIL: Write the final summary line.
       2400-WRITE-REPORT-DETAIL.
           MOVE SPACES TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.
           MOVE WS-ORDER-TOTAL TO TL-ORDER-TOTAL.
           MOVE TL-SUMMARY-LINE TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.
           MOVE ALL '*' TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.

      * 2500-WRITE-AUDIT-RECORD: Write error to audit file.
       2500-WRITE-AUDIT-RECORD.
           MOVE SR-CUSTOMER-ID TO AL-CUSTOMER-ID.
           MOVE SR-ORDER-DATE TO AL-ORDER-DATE.
      * AL-ERROR-MSG is already set in calling paragraph.
           MOVE AL-ERROR-LINE TO AUDIT-RECORD-OUT.
           WRITE AUDIT-RECORD-OUT.

      * 3000-TERMINATE: Close files.
       3000-TERMINATE.
           CLOSE SALES-INPUT
                 SALES-REPORT
                 AUDIT-FILE.

      ******************************************************************
       END PROGRAM SALES-PROCESS.
      ******************************************************************