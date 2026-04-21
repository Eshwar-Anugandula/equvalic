"""Verify parse tree structure for key JCL statement types."""
from lark import Lark
from pathlib import Path

grammar_path = Path("code-converter-cobol-java/backend_conversion_engine/jcl_parser/grammar.lark")
grammar_text = grammar_path.read_text()
parser = Lark(grammar_text, parser="earley", start="jcl_file")

print("=" * 60)
print("1. JOB statement tree")
print("=" * 60)
tree = parser.parse("//MYJOB JOB (ACCT),'PROGRAMMER',CLASS=A,MSGCLASS=X")
print(tree.pretty())

print("=" * 60)
print("2. EXEC statement tree")
print("=" * 60)
tree = parser.parse("//STEP1 EXEC PGM=IEFBR14,PARM='VALUE'")
print(tree.pretty())

print("=" * 60)
print("3. DD with step override tree")
print("=" * 60)
tree = parser.parse("//STEP1.DD1 DD DSN=MY.DATA,DISP=(NEW,CATLG,DELETE)")
print(tree.pretty())

print("=" * 60)
print("4. IF condition tree")
print("=" * 60)
tree = parser.parse("//     IF (STEP1.RC <= 4) AND (STEP2.ABEND = FALSE) THEN")
print(tree.pretty())

print("=" * 60)
print("5. SET statement tree")
print("=" * 60)
tree = parser.parse("//     SET VAR1=VALUE1,VAR2=VALUE2")
print(tree.pretty())

print("=" * 60)
print("6. DD with symbolic ref in DSN")
print("=" * 60)
tree = parser.parse("//DD1 DD DSN=&SYSUID..MY.DATA,DISP=SHR")
print(tree.pretty())

print("=" * 60)
print("7. JES control statement")
print("=" * 60)
tree = parser.parse("/*JOBPARM SYSAFF=*")
print(tree.pretty())

print("=" * 60)
print("8. Multi-statement file")
print("=" * 60)
tree = parser.parse("//MYJOB JOB (ACCT),'PGM'\n//STEP1 EXEC PGM=IEFBR14\n//DD1 DD DSN=MY.DATA,DISP=SHR\n//")
print(tree.pretty())
