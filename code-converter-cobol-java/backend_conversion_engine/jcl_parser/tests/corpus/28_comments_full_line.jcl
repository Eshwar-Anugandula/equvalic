//CMNTJOB  JOB (ACCT),'COMMENTS',CLASS=A
//*
//* This is a full-line comment
//* Another comment line
//*
//STEP1    EXEC PGM=IEFBR14
//* Comment between steps
//DD1      DD DSN=MY.DATA,DISP=SHR
//*
//STEP2    EXEC PGM=IEFBR14
//DD2      DD SYSOUT=*
