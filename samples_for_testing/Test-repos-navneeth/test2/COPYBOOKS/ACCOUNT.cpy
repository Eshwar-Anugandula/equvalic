      * ACCOUNT.cpy - Account record structure
       01  ACCOUNT-RECORD.
           05  ACCT-NUMBER            PIC 9(10).
           05  ACCT-HOLDER-NAME       PIC X(30).
           05  ACCT-TYPE              PIC X(10).
           05  ACCT-BALANCE           PIC 9(9)V99.
           05  ACCT-STATUS            PIC X(01).
               88  ACCT-ACTIVE        VALUE 'A'.
               88  ACCT-CLOSED        VALUE 'C'.
               88  ACCT-SUSPENDED     VALUE 'S'.
