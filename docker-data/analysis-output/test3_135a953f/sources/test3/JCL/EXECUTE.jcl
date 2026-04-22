//EXECUTE  JOB (ACCT),'EXECUTE ORDERS',
//             CLASS=A,
//             MSGCLASS=X,
//             MSGLEVEL=(1,1),
//             NOTIFY=&SYSUID
//*
//*****************************************************************
//* JOB: EXECUTE - EXECUTE ORDER PROCESSING PROGRAMS              *
//* DESC: RUNS ORDVAL AND ORDINV WITH DB2 ACCESS                  *
//*****************************************************************
//*
//*----------------------------------------------------------------
//* STEP 1: VALIDATE CUSTOMER ORDERS
//*----------------------------------------------------------------
//STEP010  EXEC PGM=IKJEFT01
//STEPLIB  DD DSN=PROD.LOADLIB,DISP=SHR
//         DD DSN=DSN.V12R1M0.SDSNLOAD,DISP=SHR
//         DD DSN=CEE.SCEERUN,DISP=SHR
//ORDERS   DD DSN=PROD.ORDERS.INPUT,DISP=SHR
//VALIDORD DD DSN=PROD.ORDERS.VALID,
//            DISP=(NEW,CATLG,DELETE),
//            UNIT=SYSDA,
//            SPACE=(CYL,(5,1),RLSE),
//            DCB=(RECFM=FB,LRECL=200,BLKSIZE=2000)
//ERRORD   DD DSN=PROD.ORDERS.ERROR,
//            DISP=(NEW,CATLG,DELETE),
//            UNIT=SYSDA,
//            SPACE=(CYL,(2,1),RLSE),
//            DCB=(RECFM=FB,LRECL=200,BLKSIZE=2000)
//SYSOUT   DD SYSOUT=*
//SYSPRINT DD SYSOUT=*
//SYSTSPRT DD SYSOUT=*
//SYSUDUMP DD SYSOUT=*
//SYSTSIN  DD *
  DSN SYSTEM(DB2P)
  RUN PROGRAM(ORDVAL) PLAN(ORDVAL)
  END
/*
//*
//*----------------------------------------------------------------
//* STEP 2: UPDATE INVENTORY AND ORDER STATUS
//*----------------------------------------------------------------
//STEP020  EXEC PGM=IKJEFT01,COND=(4,LT,STEP010)
//STEPLIB  DD DSN=PROD.LOADLIB,DISP=SHR
//         DD DSN=DSN.V12R1M0.SDSNLOAD,DISP=SHR
//         DD DSN=CEE.SCEERUN,DISP=SHR
//VALIDORD DD DSN=PROD.ORDERS.VALID,DISP=SHR
//UPDATED  DD DSN=PROD.ORDERS.PROCESSED,
//            DISP=(NEW,CATLG,DELETE),
//            UNIT=SYSDA,
//            SPACE=(CYL,(5,1),RLSE),
//            DCB=(RECFM=FB,LRECL=250,BLKSIZE=2500)
//SYSOUT   DD SYSOUT=*
//SYSPRINT DD SYSOUT=*
//SYSTSPRT DD SYSOUT=*
//SYSUDUMP DD SYSOUT=*
//SYSTSIN  DD *
  DSN SYSTEM(DB2P)
  RUN PROGRAM(ORDINV) PLAN(ORDINV)
  END
/*
//*
