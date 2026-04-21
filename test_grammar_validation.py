"""Temporary validation script for grammar.lark — delete after validation."""
from lark import Lark
from pathlib import Path
import sys

grammar_path = Path("code-converter-cobol-java/backend_conversion_engine/jcl_parser/grammar.lark")
grammar_text = grammar_path.read_text()
parser = Lark(grammar_text, parser="earley", start="jcl_file")

tests = [
    # --- Basic statement types ---
    ("JOB statement",
     "//MYJOB JOB (ACCT),'PROGRAMMER',CLASS=A,MSGCLASS=X"),
    ("EXEC statement",
     "//STEP1 EXEC PGM=IEFBR14,PARM='VALUE'"),
    ("DD statement",
     "//DD1   DD DSN=MY.DATA,DISP=SHR"),
    ("SET statement",
     "//     SET VAR1=VALUE1,VAR2=VALUE2"),
    ("PROC statement",
     "//MYPROC PROC DEFAULT1=VAL1,DEFAULT2=VAL2"),
    ("PEND statement",
     "//     PEND"),
    ("INCLUDE statement",
     "//     INCLUDE MEMBER=MYMEMBER"),
    ("JCLLIB statement",
     "//     JCLLIB ORDER=(SYS1.PROCLIB,SYS2.PROCLIB)"),
    ("IF statement",
     "//     IF (STEP1.RC = 0) THEN"),
    ("ENDIF statement",
     "//     ENDIF"),
    ("NULL statement",
     "//"),
    ("JES control statement",
     "/*JOBPARM SYSAFF=*"),

    # --- Edge cases ---
    ("Concatenated DD (blank name)",
     "//     DD DSN=CONCAT.DATA,DISP=SHR"),
    ("Step-override DD",
     "//STEP1.DD1 DD DSN=OVERRIDE.DATA,DISP=SHR"),
    ("EXEC with positional proc name",
     "//STEP2 EXEC MYPROC,REGION=4M"),
    ("DD with SYSOUT",
     "//SYSPRINT DD SYSOUT=A"),
    ("DD with nested tuple DISP",
     "//DD1 DD DSN=MY.DATA,DISP=(NEW,CATLG,DELETE)"),
    ("DD with SPACE tuple",
     "//DD1 DD DSN=MY.DATA,SPACE=(CYL,(10,5),RLSE)"),
    ("JOB with empty tuple element",
     "//MYJOB JOB (,ACCT2),CLASS=A"),
    ("Quoted string with embedded quotes",
     "//STEP1 EXEC PGM=MYPGM,PARM='IT''S A TEST'"),
    ("JCLLIB single dataset",
     "//     JCLLIB ORDER=SYS1.PROCLIB"),
    ("ELSE statement",
     "//     ELSE"),
    ("IF with complex condition",
     "//     IF (STEP1.RC <= 4) AND (STEP2.ABEND = FALSE) THEN"),
    ("IF with OR condition",
     "//     IF (STEP1.RC = 0) OR (STEP1.RC = 4) THEN"),
    ("IF with NOT",
     "//     IF (NOT STEP1.ABEND) THEN"),
    ("IF with nested parens",
     "//     IF ((STEP1.RC = 0) AND (STEP2.RC = 0)) OR (STEP3.RUN = TRUE) THEN"),
    ("SET with symbolic ref value",
     "//     SET VAR1=&SYSUID"),
    ("DD with symbolic ref in DSN",
     "//DD1 DD DSN=&SYSUID..MY.DATA,DISP=SHR"),
    ("DD with temp DSN ref",
     "//DD1 DD DSN=&&TEMP,DISP=(NEW,PASS)"),
    ("PROC with no defaults",
     "//MYPROC PROC"),
    ("DD with no params (DD *)",
     "//SYSIN DD"),
    ("Named PEND",
     "//MYPROC PEND"),

    # --- Multi-statement file ---
    ("Multi-statement JCL file",
     "//MYJOB JOB (ACCT),'PGM',CLASS=A\n//STEP1 EXEC PGM=IEFBR14\n//DD1 DD DSN=MY.DATA,DISP=SHR\n//"),

    # --- Additional edge cases ---
    ("DD with star (instream trigger)",
     "//SYSIN DD *"),
    ("DD with DATA keyword",
     "//SYSIN DD DATA"),
    ("DD with DLM parameter",
     "//SYSIN DD DATA,DLM=ZZ"),
    ("EXEC with PROC= keyword",
     "//STEP1 EXEC PROC=MYPROC,REGION=4M"),
    ("JOB with only accounting",
     "//MYJOB JOB (ACCT)"),
    ("JOB with no params",
     "//MYJOB JOB"),
    ("DD with DCB sub-params",
     "//DD1 DD DSN=MY.DATA,DCB=(RECFM=FB,LRECL=80,BLKSIZE=27920)"),
    ("IF with ¬= operator",
     "//     IF (STEP1.RC ¬= 0) THEN"),
    ("IF with ABENDCC",
     "//     IF (STEP1.ABENDCC = 0) THEN"),
    ("SET with empty value",
     "//     SET VAR1="),
    ("PROC default with empty value",
     "//MYPROC PROC VAR1=,VAR2=DEFAULT"),
    ("DD with multiple symbolic refs",
     "//DD1 DD DSN=&HLQ..&MID..&LLQ,DISP=SHR"),
    ("Compound JCL stream",
     "//MYJOB JOB (ACCT),'PGM'\n//     JCLLIB ORDER=(SYS1.PROCLIB)\n//STEP1 EXEC PGM=IEFBR14\n//DD1 DD DSN=MY.DATA,DISP=SHR\n//     IF (STEP1.RC = 0) THEN\n//STEP2 EXEC PGM=IEBGENER\n//     ENDIF\n//"),
]

passed = 0
failed = 0
for name, text in tests:
    try:
        tree = parser.parse(text)
        print(f"  PASS: {name}")
        passed += 1
    except Exception as e:
        print(f"  FAIL: {name}")
        print(f"        Input: {text!r}")
        print(f"        Error: {e}")
        failed += 1

print(f"\n{passed}/{passed+failed} tests passed")
if failed:
    sys.exit(1)
