//DLMJOB   JOB (ACCT),'INSTREAM DLM',CLASS=A
//STEP1    EXEC PGM=MYPROG
//SYSIN    DD DATA,DLM=ZZ
This data can contain // and /* freely
Because the delimiter is ZZ
// This is still data
/* This is still data too
ZZ
//SYSPRINT DD SYSOUT=*
