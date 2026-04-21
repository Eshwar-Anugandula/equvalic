******************************************************************
      * PROGRAM-ID: STUDENT-PROCESS                                    *
      * PURPOSE: READS STUDENT RECORDS, CALCULATES WEIGHTED GRADES,    *
      * AND PRINTS A DETAILED REPORT.                         *
      ******************************************************************
       IDENTIFICATION DIVISION.
       PROGRAM-ID. STUDENT-PROCESS.
       AUTHOR. GEMINI.

      ******************************************************************
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT STUDENT-FILE ASSIGN TO "STUDENT.DAT"
               ORGANIZATION IS LINE SEQUENTIAL.
           SELECT REPORT-FILE ASSIGN TO "GRADES.RPT"
               ORGANIZATION IS LINE SEQUENTIAL.

      ******************************************************************
       DATA DIVISION.
       FILE SECTION.
      * Student Input File Definition
       FD  STUDENT-FILE.
       01  STUDENT-RECORD-IN.
           05  SR-ID               PIC X(5).
           05  SR-NAME             PIC X(20).
           05  SR-ASSIGNMENTS.
               10  SR-SCORE        PIC 9(3) OCCURS 5 TIMES.
           05  SR-EXAM-SCORE       PIC 9(3).

      * Report Output File Definition
       FD  REPORT-FILE.
       01  REPORT-LINE-OUT         PIC X(132).

      ******************************************************************
       WORKING-STORAGE SECTION.
      * End-of-File Flag
       01  WS-FLAGS.
           05  WS-EOF-FLAG         PIC X(1) VALUE 'N'.
               88  EOF-REACHED     VALUE 'Y'.
      *
      * Weights for Weighted Average Calculation (Must sum to 100)
       01  WS-WEIGHTS.
           05  WS-ASSIGN-WEIGHT    PIC 9(2) VALUE 40.  *> 40%
           05  WS-EXAM-WEIGHT      PIC 9(2) VALUE 60.  *> 60%
      *
      * Processing Variables
       01  WS-CALCULATIONS.
           05  WS-ASSIGN-TOTAL     PIC 9(4) VALUE ZEROES.
           05  WS-ASSIGN-AVG       PIC 9(3)V9(2) VALUE ZEROES.
           05  WS-WEIGHTED-SCORE   PIC 9(3)V9(2) VALUE ZEROES.
           05  WS-INDEX            PIC 9(1) VALUE ZEROES.
           05  WS-TEMP-NUM         PIC 9(5)V9(2).
           05  WS-GRADE-OUT        PIC X(1).

      * Grade Threshold Table (OCCURS/INDEXED BY for lookup)
       01  GRADE-TABLE.
           05  GRADE-ENTRY OCCURS 5 TIMES INDEXED BY GRD-IDX.
               10  GRD-THRESHOLD   PIC 9(3).
               10  GRD-LETTER      PIC X(1).

       01  GRADE-INITIALIZER.
           05  FILLER              PIC X(4) VALUE '90A'.
           05  FILLER              PIC X(4) VALUE '80B'.
           05  FILLER              PIC X(4) VALUE '70C'.
           05  FILLER              PIC X(4) VALUE '60D'.
           05  FILLER              PIC X(4) VALUE '00F'.

       01  REDEF GRADE-TABLE RE DEFINES GRADE-INITIALIZER.

      * Report Layouts
       01  HEADING-LINE-1.
           05  FILLER              PIC X(40) VALUE SPACES.
           05  FILLER              PIC X(52) VALUE
               "STUDENT WEIGHTED GRADE REPORT".
           05  FILLER              PIC X(40) VALUE SPACES.

       01  HEADING-LINE-2.
           05  FILLER              PIC X(1) VALUE SPACES.
           05  FILLER              PIC X(5) VALUE "ID".
           05  FILLER              PIC X(20) VALUE "NAME".
           05  FILLER              PIC X(10) VALUE "ASSIGN AVG".
           05  FILLER              PIC X(10) VALUE "EXAM".
           05  FILLER              PIC X(10) VALUE "WEIGHTED".
           05  FILLER              PIC X(5) VALUE "GRADE".

       01  DETAIL-LINE.
           05  FILLER              PIC X(1) VALUE SPACES.
           05  DL-ID               PIC X(5).
           05  FILLER              PIC X(1) VALUE SPACES.
           05  DL-NAME             PIC X(20).
           05  FILLER              PIC X(2) VALUE SPACES.
           05  DL-ASSIGN-AVG       PIC ZZ9.99.
           05  FILLER              PIC X(5) VALUE SPACES.
           05  DL-EXAM-SCORE       PIC 999.
           05  FILLER              PIC X(5) VALUE SPACES.
           05  DL-WEIGHTED-SCORE   PIC ZZ9.99.
           05  FILLER              PIC X(5) VALUE SPACES.
           05  DL-GRADE            PIC X(1).

      ******************************************************************
       PROCEDURE DIVISION.
       0000-MAIN-LOGIC SECTION.
           PERFORM 1000-INITIALIZE.
           PERFORM 2000-PROCESS-RECORDS UNTIL EOF-REACHED.
           PERFORM 3000-TERMINATE.
           STOP RUN.

      * Initializes files and writes report headers.
       1000-INITIALIZE.
           OPEN INPUT STUDENT-FILE.
           OPEN OUTPUT REPORT-FILE.
           PERFORM 1100-WRITE-HEADERS.
           READ STUDENT-FILE
               AT END MOVE 'Y' TO WS-EOF-FLAG
           END-READ.

       1100-WRITE-HEADERS.
           MOVE HEADING-LINE-1 TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.
           MOVE SPACES TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.
           MOVE HEADING-LINE-2 TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.
           MOVE ALL '-' TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.

      * Loops through all student records.
       2000-PROCESS-RECORDS.
           PERFORM 2100-CALCULATE-AVERAGES.
           PERFORM 2200-DETERMINE-GRADE.
           PERFORM 2300-WRITE-DETAIL-LINE.

           READ STUDENT-FILE
               AT END MOVE 'Y' TO WS-EOF-FLAG
           END-READ.

      * Calculates simple assignment average and weighted final score.
       2100-CALCULATE-AVERAGES.
           MOVE ZEROES TO WS-ASSIGN-TOTAL.
           PERFORM VARYING WS-INDEX FROM 1 BY 1 UNTIL WS-INDEX > 5
               ADD SR-SCORE(WS-INDEX) TO WS-ASSIGN-TOTAL
           END-PERFORM.

           DIVIDE 5 INTO WS-ASSIGN-TOTAL GIVING WS-ASSIGN-AVG ROUNDED.

           MOVE ZEROES TO WS-WEIGHTED-SCORE.
           COMPUTE WS-TEMP-NUM = (WS-ASSIGN-AVG * WS-ASSIGN-WEIGHT).
           COMPUTE WS-TEMP-NUM = WS-TEMP-NUM + (SR-EXAM-SCORE * WS-EXAM-WEIGHT).
           DIVIDE 100 INTO WS-TEMP-NUM GIVING WS-WEIGHTED-SCORE ROUNDED.

      * Compares weighted score against the grade table.
       2200-DETERMINE-GRADE.
           SET GRD-IDX TO 1.
           SEARCH GRADE-ENTRY
               WHEN WS-WEIGHTED-SCORE >= GRD-THRESHOLD(GRD-IDX)
                   MOVE GRD-LETTER(GRD-IDX) TO WS-GRADE-OUT
               WHEN OTHER
                   CONTINUE
           END-SEARCH.

      * Formats the output and writes the detail line to the report.
       2300-WRITE-DETAIL-LINE.
           MOVE SR-ID          TO DL-ID.
           MOVE SR-NAME        TO DL-NAME.
           MOVE WS-ASSIGN-AVG  TO DL-ASSIGN-AVG.
           MOVE SR-EXAM-SCORE  TO DL-EXAM-SCORE.
           MOVE WS-WEIGHTED-SCORE TO DL-WEIGHTED-SCORE.
           MOVE WS-GRADE-OUT   TO DL-GRADE.

           MOVE DETAIL-LINE TO REPORT-LINE-OUT.
           WRITE REPORT-LINE-OUT.

      * Closes files.
       3000-TERMINATE.
           CLOSE STUDENT-FILE.
           CLOSE REPORT-FILE.

       END PROGRAM STUDENT-PROCESS.