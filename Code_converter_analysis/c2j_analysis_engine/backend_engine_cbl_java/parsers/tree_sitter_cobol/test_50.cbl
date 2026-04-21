IDENTIFICATION DIVISION.
       PROGRAM-ID. STUGRDSYS.
      *
       DATA DIVISION.
       WORKING-STORAGE SECTION.
      * Student Input Data Structure (Internally populated)
       01  STUDENT-RECORD.
           05  SR-NAME        PIC X(15) VALUE 'Alice Johnson'.
           05  SR-SCORE-1     PIC 9(3)  VALUE 85.
           05  SR-SCORE-2     PIC 9(3)  VALUE 92.
           05  SR-SCORE-3     PIC 9(3)  VALUE 78.
      *
      * Processing Variables
       01  CALC-VARIABLES.
           05  CV-TOTAL       PIC 9(4)V9.
           05  CV-AVERAGE     PIC 9(3)V9.
           05  CV-GRADE       PIC X(1)  VALUE SPACE.
      *
      * Report Output Line Structure
       01  REPORT-LINE.
           05  RL-NAME        PIC X(15).
           05  FILLER         PIC X(3)  VALUE SPACES.
           05  RL-AVG         PIC Z9.9.
           05  FILLER         PIC X(5)  VALUE SPACES.
           05  RL-GRADE       PIC X(1).
      *
       PROCEDURE DIVISION.
       MAIN-LOGIC.
      * 1. Calculate the total and average score
           COMPUTE CV-TOTAL = SR-SCORE-1 + SR-SCORE-2 + SR-SCORE-3.
           DIVIDE CV-TOTAL BY 3 GIVING CV-AVERAGE ROUNDED.
      *
      * 2. Determine the letter grade
           IF CV-AVERAGE >= 90
               MOVE 'A' TO CV-GRADE
           ELSE IF CV-AVERAGE >= 80
               MOVE 'B' TO CV-GRADE
           ELSE IF CV-AVERAGE >= 70
               MOVE 'C' TO CV-GRADE
           ELSE IF CV-AVERAGE >= 60
               MOVE 'D' TO CV-GRADE
           ELSE
               MOVE 'F' TO CV-GRADE
           END-IF.
      *
      * 3. Prepare and Display Report
           DISPLAY "--- Student Grading Report ---".
           DISPLAY "Name             Average  Grade".
           DISPLAY "----------------- -------  -----".
      *
           MOVE SR-NAME TO RL-NAME.
           MOVE CV-AVERAGE TO RL-AVG.
           MOVE CV-GRADE TO RL-GRADE.
      *
           DISPLAY REPORT-LINE.
      *
       END-PROGRAM.
           STOP RUN.