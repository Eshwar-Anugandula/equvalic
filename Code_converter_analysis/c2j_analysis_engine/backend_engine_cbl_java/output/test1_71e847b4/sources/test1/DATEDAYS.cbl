       IDENTIFICATION DIVISION.
       PROGRAM-ID. DATEDAYS.
       AUTHOR. KIRO.
      *****************************************************************
      * Program to calculate days between input date and current date *
      * Calls DATECALC submodule to perform calculation               *
      *****************************************************************
       
       ENVIRONMENT DIVISION.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  INPUT-DATE.
           05  INPUT-YEAR          PIC 9(4).
           05  INPUT-MONTH         PIC 9(2).
           05  INPUT-DAY           PIC 9(2).
       
       01  CURRENT-DATE-DATA.
           05  CURR-YEAR           PIC 9(4).
           05  CURR-MONTH          PIC 9(2).
           05  CURR-DAY            PIC 9(2).
       
       01  WORK-FIELDS.
           05  DAYS-DIFFERENCE     PIC S9(8).
           05  DISPLAY-DAYS        PIC -(7)9.
       
       PROCEDURE DIVISION.
       MAIN-LOGIC.
           DISPLAY "Enter date (YYYYMMDD format): " WITH NO ADVANCING.
           ACCEPT INPUT-DATE.
           
      *    Get current date
           ACCEPT CURRENT-DATE-DATA FROM DATE YYYYMMDD.
           
      *    Call submodule to calculate days difference
           CALL 'DATECALC' USING INPUT-DATE
                                 CURRENT-DATE-DATA
                                 DAYS-DIFFERENCE.
           
           MOVE DAYS-DIFFERENCE TO DISPLAY-DAYS.
           
           DISPLAY " ".
           DISPLAY "Input Date: " INPUT-YEAR "-" INPUT-MONTH 
               "-" INPUT-DAY.
           DISPLAY "Current Date: " CURR-YEAR "-" CURR-MONTH 
               "-" CURR-DAY.
           DISPLAY "Days Difference: " DISPLAY-DAYS.
           
           IF DAYS-DIFFERENCE > 0
               DISPLAY "(Input date is in the past)"
           ELSE IF DAYS-DIFFERENCE < 0
               DISPLAY "(Input date is in the future)"
           ELSE
               DISPLAY "(Dates are the same)"
           END-IF.
           
           STOP RUN.
