//CONTJOB  JOB (ACCT),
//         'CONTINUATION TEST',
//         CLASS=A,
//         MSGCLASS=X,
//         MSGLEVEL=(1,1),
//         NOTIFY=&SYSUID
//STEP1    EXEC PGM=IEFBR14,
//         REGION=4M,
//         TIME=5
//DD1      DD DSN=MY.VERY.LONG.DATASET.NAME.QUALIFIER,
//            DISP=(NEW,CATLG,DELETE),
//            SPACE=(CYL,(100,50),RLSE),
//            UNIT=SYSDA,
//            DCB=(RECFM=FB,LRECL=80,BLKSIZE=27920)
