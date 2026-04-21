       IDENTIFICATION DIVISION.
       PROGRAM-ID. QUEUEPGM.
      *================================================================*
      * Sample COBOL program exercising all six CICS TS/TD queue       *
      * command types with both literal and field-reference queue names.*
      * Used as a test fixture for end-to-end pipeline validation.     *
      *================================================================*
       ENVIRONMENT DIVISION.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-QUEUE-NAME        PIC X(16) VALUE 'DYNQUEUE'.
       01  WS-DATA              PIC X(80) VALUE SPACES.
       01  WS-BUFFER            PIC X(80) VALUE SPACES.
       01  WS-LOG-DATA          PIC X(132) VALUE SPACES.
       01  WS-LOG-REC           PIC X(132) VALUE SPACES.
       01  WS-LEN               PIC S9(4) COMP VALUE 80.
       01  WS-ITEM-NUM          PIC S9(4) COMP VALUE 0.
       01  WS-COUNT             PIC S9(4) COMP VALUE 0.
       01  WS-RESP              PIC S9(8) COMP VALUE 0.
       01  WS-RESP2             PIC S9(8) COMP VALUE 0.

       PROCEDURE DIVISION.
       MAIN-LOGIC.
           PERFORM WRITE-TS-LITERAL
           PERFORM WRITE-TS-FIELD-REF
           PERFORM READ-TS-BY-ITEM
           PERFORM READ-TS-NEXT
           PERFORM DELETE-TS-QUEUE
           PERFORM WRITE-TD-LITERAL
           PERFORM READ-TD-QUEUE
           PERFORM DELETE-TD-QUEUE
           EXEC CICS RETURN END-EXEC
           STOP RUN.

       WRITE-TS-LITERAL.
      *    WRITEQ TS with literal queue name, FROM, LENGTH, REWRITE
           EXEC CICS WRITEQ TS
               QUEUE('TESTQ')
               FROM(WS-DATA)
               LENGTH(WS-LEN)
               ITEM(WS-ITEM-NUM)
               NUMITEMS(WS-COUNT)
               REWRITE
               RESP(WS-RESP)
           END-EXEC.

       WRITE-TS-FIELD-REF.
      *    WRITEQ TS with field-reference queue name
           EXEC CICS WRITEQ TS
               QUEUE(WS-QUEUE-NAME)
               FROM(WS-DATA)
               LENGTH(WS-LEN)
               RESP(WS-RESP)
               RESP2(WS-RESP2)
           END-EXEC.

       READ-TS-BY-ITEM.
      *    READQ TS with literal queue name, INTO, ITEM
           EXEC CICS READQ TS
               QUEUE('TESTQ')
               INTO(WS-BUFFER)
               LENGTH(WS-LEN)
               ITEM(WS-ITEM-NUM)
               RESP(WS-RESP)
           END-EXEC.

       READ-TS-NEXT.
      *    READQ TS with NEXT option (sequential read)
           EXEC CICS READQ TS
               QUEUE('TESTQ')
               INTO(WS-BUFFER)
               NEXT
               RESP(WS-RESP)
           END-EXEC.

       DELETE-TS-QUEUE.
      *    DELETEQ TS with literal queue name
           EXEC CICS DELETEQ TS
               QUEUE('TESTQ')
               RESP(WS-RESP)
           END-EXEC.

       WRITE-TD-LITERAL.
      *    WRITEQ TD with literal queue name
           EXEC CICS WRITEQ TD
               QUEUE('LOGTDQ')
               FROM(WS-LOG-DATA)
               LENGTH(WS-LEN)
               RESP(WS-RESP)
           END-EXEC.

       READ-TD-QUEUE.
      *    READQ TD with field-reference queue name
           EXEC CICS READQ TD
               QUEUE(WS-QUEUE-NAME)
               INTO(WS-LOG-REC)
               LENGTH(WS-LEN)
               RESP(WS-RESP)
           END-EXEC.

       DELETE-TD-QUEUE.
      *    DELETEQ TD with literal queue name
           EXEC CICS DELETEQ TD
               QUEUE('LOGTDQ')
               RESP(WS-RESP)
           END-EXEC.
