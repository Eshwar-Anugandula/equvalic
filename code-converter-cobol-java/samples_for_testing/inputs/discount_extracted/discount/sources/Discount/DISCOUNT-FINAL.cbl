       IDENTIFICATION DIVISION.
       PROGRAM-ID. DISCOUNT-FINAL.
       AUTHOR. B2B System Team.
      *****************************************************************
      * TIER-BASED DISCOUNT CALCULATOR                                *
      * Calculates customer discounts based on daily sales totals     *
      * Discount Tiers:                                               *
      *   5% for sales <= $50,000                                     *
      *   7% for sales $50,001 - $100,000                             *
      *  10% for sales $100,001 - $200,000                            *
      *  15% for sales > $200,000                                     *
      *****************************************************************
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       
      * SQL Host Variables
       EXEC SQL BEGIN DECLARE SECTION END-EXEC.
       01  DBNAME                  PIC X(30) VALUE "b2b_system".
       01  USERNAME                PIC X(30) VALUE SPACE.
       01  PASSWD                  PIC X(30) VALUE SPACE.
       01  HCUSTID                 PIC X(10).
       01  HNAME                   PIC X(50).
       01  HSALES                  PIC S9(10)V99 COMP-3.
       01  WRATE                   PIC S9(2)V99 COMP-3.
       01  WAMT                    PIC S9(10)V99 COMP-3.
       EXEC SQL END DECLARE SECTION END-EXEC.
       
       EXEC SQL INCLUDE SQLCA END-EXEC.
       
      * Working Storage Variables
       01  WS-CUSTOMER-COUNT       PIC 9(5) VALUE ZERO.
       01  WS-RECORD-COUNT         PIC 9(5) VALUE ZERO.
       01  WS-NET-AMOUNT           PIC S9(10)V99 COMP-3.
       01  WS-TOTAL-SALES          PIC S9(12)V99 COMP-3 VALUE ZERO.
       01  WS-TOTAL-DISCOUNT       PIC S9(12)V99 COMP-3 VALUE ZERO.
       01  WS-TOTAL-NET            PIC S9(12)V99 COMP-3 VALUE ZERO.
       
       PROCEDURE DIVISION.
      *****************************************************************
      * MAIN ROUTINE                                                  *
      *****************************************************************
       MAIN-RTN.
           DISPLAY "==========================================".
           DISPLAY "TIER-BASED DISCOUNT CALCULATOR".
           DISPLAY "==========================================".
           
           PERFORM 1000-CONNECT-DB.
           IF SQLCODE = ZERO
               PERFORM 2000-PROCESS-CUSTOMERS
               PERFORM 3000-DISCONNECT-DB
           END-IF.
           
           DISPLAY "Customers Processed: " WS-CUSTOMER-COUNT.
           DISPLAY "Records Written: " WS-RECORD-COUNT.
           DISPLAY "==========================================".
           STOP RUN.
       
      *****************************************************************
      * DATABASE CONNECTION                                           *
      *****************************************************************
       1000-CONNECT-DB.
           DISPLAY "Connecting to PostgreSQL...".
           
           EXEC SQL
               CONNECT :USERNAME IDENTIFIED BY :PASSWD USING :DBNAME
           END-EXEC.
           
           IF SQLCODE NOT = ZERO
               DISPLAY "X Connection failed. Code: " SQLCODE
           ELSE
               DISPLAY "V Connected to PostgreSQL"
               DISPLAY "=========================================="
           END-IF.
       
      *****************************************************************
      * PROCESS CUSTOMERS AND CALCULATE DISCOUNTS                     *
      *****************************************************************
       2000-PROCESS-CUSTOMERS.
           PERFORM 2100-CLEAR-OLD-RECORDS.
           PERFORM 2200-DECLARE-CURSOR.
           PERFORM 2300-OPEN-CURSOR.
           
           IF SQLCODE = ZERO
               PERFORM 2400-DISPLAY-HEADER
               PERFORM 2500-FETCH-AND-PROCESS
               PERFORM 2600-CLOSE-CURSOR
               PERFORM 2700-DISPLAY-TOTALS
           END-IF.
           
       2000-EXIT.
           EXIT.
       
      *****************************************************************
      * CLEAR OLD RECORDS                                             *
      *****************************************************************
       2100-CLEAR-OLD-RECORDS.
           EXEC SQL
               DELETE FROM DAILY_DISCOUNTS 
               WHERE BUSINESS_DATE = CURRENT_DATE
           END-EXEC.
           
           IF SQLCODE NOT = ZERO AND SQLCODE NOT = 100
               DISPLAY "Error clearing old records. Code: " SQLCODE
               PERFORM ERROR-RTN
               GO TO 2000-EXIT
           END-IF.
           
           DISPLAY "Old records cleared successfully".
           DISPLAY "==========================================".
       
      *****************************************************************
      * DECLARE CURSOR FOR CUSTOMER SALES                             *
      *****************************************************************
       2200-DECLARE-CURSOR.
           EXEC SQL
               DECLARE C1 CURSOR FOR
               SELECT c.CUSTOMER_ID, c.CUSTOMER_NAME,
                      COALESCE(SUM(s.SALE_AMOUNT), 0)
               FROM CUSTOMER_MASTER c
               LEFT JOIN DAILY_SALES s
                   ON c.CUSTOMER_ID = s.CUSTOMER_ID
                   AND s.SALE_DATE = CURRENT_DATE
               GROUP BY c.CUSTOMER_ID, c.CUSTOMER_NAME
               HAVING COALESCE(SUM(s.SALE_AMOUNT), 0) > 0
           END-EXEC.
       
      *****************************************************************
      * OPEN CURSOR                                                   *
      *****************************************************************
       2300-OPEN-CURSOR.
           EXEC SQL OPEN C1 END-EXEC.
           
           IF SQLCODE NOT = ZERO
               DISPLAY "X Cursor Open Failed. Code: " SQLCODE
               PERFORM ERROR-RTN
           ELSE
               DISPLAY "Processing..."
           END-IF.
       
      *****************************************************************
      * DISPLAY REPORT HEADER                                         *
      *****************************************************************
       2400-DISPLAY-HEADER.
           DISPLAY " ".
           DISPLAY "CUSTOMER DISCOUNT CALCULATION REPORT".
           DISPLAY " ".
           DISPLAY "Customer | Sales Amount  | Rate | Discount  "
                   " | Net Amount".
           DISPLAY "---------+---------------+------+-----------"
                   "+-------------".
       
      *****************************************************************
      * FETCH AND PROCESS EACH CUSTOMER                               *
      *****************************************************************
       2500-FETCH-AND-PROCESS.
           PERFORM UNTIL SQLCODE NOT = ZERO
               EXEC SQL
                   FETCH C1 INTO :HCUSTID, :HNAME, :HSALES
               END-EXEC
               
               IF SQLCODE = ZERO
                   PERFORM 2510-CALCULATE-DISCOUNT
                   PERFORM 2520-INSERT-DISCOUNT
                   ADD 1 TO WS-CUSTOMER-COUNT
               END-IF
           END-PERFORM.
       
      *****************************************************************
      * CALCULATE DISCOUNT BASED ON TIER                              *
      *****************************************************************
       2510-CALCULATE-DISCOUNT.
           EVALUATE TRUE
               WHEN HSALES <= 50000
                   MOVE 5.00 TO WRATE
               WHEN HSALES <= 100000
                   MOVE 7.00 TO WRATE
               WHEN HSALES <= 200000
                   MOVE 10.00 TO WRATE
               WHEN OTHER
                   MOVE 15.00 TO WRATE
           END-EVALUATE.
           
           COMPUTE WAMT = HSALES * WRATE / 100.
           COMPUTE WS-NET-AMOUNT = HSALES - WAMT.
           
           ADD HSALES TO WS-TOTAL-SALES.
           ADD WAMT TO WS-TOTAL-DISCOUNT.
           ADD WS-NET-AMOUNT TO WS-TOTAL-NET.
           
           DISPLAY HCUSTID "  | $" HSALES " | " WRATE "% | $" 
                   WAMT " | $" WS-NET-AMOUNT.
       
      *****************************************************************
      * INSERT DISCOUNT RECORD                                        *
      *****************************************************************
       2520-INSERT-DISCOUNT.
           EXEC SQL
               INSERT INTO DAILY_DISCOUNTS
               (BUSINESS_DATE, CUSTOMER_ID, TOTAL_SALES, 
                DISCOUNT_RATE, DISCOUNT_AMT)
               VALUES
               (CURRENT_DATE, TRIM(:HCUSTID), :HSALES, :WRATE, :WAMT)
           END-EXEC.
           
           IF SQLCODE NOT = ZERO
               DISPLAY "X Insert failed. Code: " SQLCODE
               PERFORM ERROR-RTN
           ELSE
               ADD 1 TO WS-RECORD-COUNT
           END-IF.
       
      *****************************************************************
      * CLOSE CURSOR AND COMMIT                                       *
      *****************************************************************
       2600-CLOSE-CURSOR.
           EXEC SQL CLOSE C1 END-EXEC.
           EXEC SQL COMMIT END-EXEC.
       
      *****************************************************************
      * DISPLAY TOTALS                                                *
      *****************************************************************
       2700-DISPLAY-TOTALS.
           DISPLAY "---------+---------------+------+-----------"
                   "+-------------".
           DISPLAY "TOTALS   | $" WS-TOTAL-SALES " |      | $" 
                   WS-TOTAL-DISCOUNT " | $" WS-TOTAL-NET.
           DISPLAY " ".
       
      *****************************************************************
      * DISCONNECT FROM DATABASE                                      *
      *****************************************************************
       3000-DISCONNECT-DB.
           EXEC SQL DISCONNECT ALL END-EXEC.
       
      *****************************************************************
      * ERROR HANDLING ROUTINE                                        *
      *****************************************************************
       ERROR-RTN.
           DISPLAY "SQL Error Message: " SQLERRMC.
           EXEC SQL ROLLBACK END-EXEC.
      ORPHAN-PROC.
           DISPLAY "Orrrr".

