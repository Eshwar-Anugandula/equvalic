//TUPLJOB  JOB (ACCT),'TUPLE TEST',CLASS=A
//STEP1    EXEC PGM=IEFBR14
//DD1      DD DSN=MY.DATA,
//            DISP=(NEW,CATLG,DELETE),
//            SPACE=(CYL,(100,50),RLSE),
//            DCB=(RECFM=FB,LRECL=80,BLKSIZE=27920)
//DD2      DD DSN=MY.DATA2,
//            DISP=(,CATLG),
//            SPACE=(TRK,(10,5))
//DD3      DD DSN=MY.DATA3,
//            DISP=(MOD,CATLG,DELETE),
//            SPACE=(CYL,(1,1),RLSE,,ROUND)
