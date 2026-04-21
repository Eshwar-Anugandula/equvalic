//MCTNJOB  JOB (ACCT),
//         'MANY CONTINUATIONS',
//         CLASS=A,
//         MSGCLASS=X,
//         MSGLEVEL=(1,1),
//         REGION=0M,
//         TIME=1440,
//         NOTIFY=&SYSUID,
//         TYPRUN=SCAN
//STEP1    EXEC PGM=IEFBR14
//DD1      DD DSN=MY.DATA,DISP=SHR
