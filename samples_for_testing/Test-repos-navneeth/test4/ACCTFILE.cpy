      *****************************************************************
      * FILE CONTROL COPYBOOK FOR ACCOUNT FILE                        *
      *****************************************************************
      * ADD TO CICS FILE CONTROL TABLE (FCT):                         *
      * DEFINE FILE(ACCTFILE) GROUP(ACCTGRP)                          *
      *   DSNAME(ACCT.MASTER.FILE)                                    *
      *   RECORDSIZE(67)                                              *
      *   KEYLENGTH(10)                                               *
      *   ADD                                                          *
      *****************************************************************
      * RECORD LAYOUT:                                                *
      * - ACCT-NUMBER    : 10 BYTES (KEY)                             *
      * - ACCT-NAME      : 30 BYTES                                   *
      * - ACCT-TYPE      : 15 BYTES                                   *
      * - ACCT-BALANCE   : 8 BYTES (PACKED DECIMAL)                   *
      * - ACCT-STATUS    : 10 BYTES                                   *
      * TOTAL            : 73 BYTES                                   *
      *****************************************************************
