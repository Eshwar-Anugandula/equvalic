//DATAJOB  JOB (ACCT),'INSTREAM DD DATA',CLASS=A
//STEP1    EXEC PGM=MYPROG
//SYSIN    DD DATA
This data can contain /* in it
Because DD DATA only ends at //
And this is still data
//SYSPRINT DD SYSOUT=*
