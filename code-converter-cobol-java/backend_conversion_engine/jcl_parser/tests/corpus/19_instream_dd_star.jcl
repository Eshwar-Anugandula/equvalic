//INSTRJOB JOB (ACCT),'INSTREAM DD STAR',CLASS=A
//STEP1    EXEC PGM=IEBGENER
//SYSUT1   DD *
This is instream data line 1
This is instream data line 2
With special chars: @#$%^&*()
/*
//SYSUT2   DD DSN=OUTPUT.DATA,DISP=(NEW,CATLG,DELETE),
//            SPACE=(TRK,(5,1)),UNIT=SYSDA
//SYSPRINT DD SYSOUT=*
//SYSIN    DD DUMMY
