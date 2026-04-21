      *****************************************************************
      * COPYBOOK: SQLCODES - SQL RETURN CODE DEFINITIONS              *
      *****************************************************************
       01  SQL-RETURN-CODES.
           05  SQL-SUCCESS         PIC S9(4) COMP VALUE 0.
           05  SQL-NOT-FOUND       PIC S9(4) COMP VALUE 100.
           05  SQL-DUPLICATE       PIC S9(4) COMP VALUE -803.
           05  SQL-DEADLOCK        PIC S9(4) COMP VALUE -911.
           05  SQL-TIMEOUT         PIC S9(4) COMP VALUE -913.
