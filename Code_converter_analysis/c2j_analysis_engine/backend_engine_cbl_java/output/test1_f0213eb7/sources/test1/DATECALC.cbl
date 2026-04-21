       IDENTIFICATION DIVISION.
       PROGRAM-ID. DATECALC.
      *****************************************************************
      * Submodule to calculate days between two dates                 *
      *****************************************************************
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WORK-FIELDS.
           05  INPUT-DATE-INT      PIC 9(8).
           05  CURRENT-DATE-INT    PIC 9(8).
       
       LINKAGE SECTION.
       01  LS-INPUT-DATE.
           05  LS-INPUT-YEAR       PIC 9(4).
           05  LS-INPUT-MONTH      PIC 9(2).
           05  LS-INPUT-DAY        PIC 9(2).
       
       01  LS-CURRENT-DATE.
           05  LS-CURR-YEAR        PIC 9(4).
           05  LS-CURR-MONTH       PIC 9(2).
           05  LS-CURR-DAY         PIC 9(2).
       
       01  LS-DAYS-DIFF           PIC S9(8).
       
       PROCEDURE DIVISION USING LS-INPUT-DATE 
                                LS-CURRENT-DATE 
                                LS-DAYS-DIFF.
       
       CALC-DAYS.
      *    Convert input date to integer format
           COMPUTE INPUT-DATE-INT = FUNCTION INTEGER-OF-DATE(
               LS-INPUT-YEAR * 10000 + 
               LS-INPUT-MONTH * 100 + 
               LS-INPUT-DAY).
           
      *    Convert current date to integer format
           COMPUTE CURRENT-DATE-INT = FUNCTION INTEGER-OF-DATE(
               LS-CURR-YEAR * 10000 + 
               LS-CURR-MONTH * 100 + 
               LS-CURR-DAY).
           
      *    Calculate difference
           COMPUTE LS-DAYS-DIFF = 
               CURRENT-DATE-INT - INPUT-DATE-INT.
           
           GOBACK.
