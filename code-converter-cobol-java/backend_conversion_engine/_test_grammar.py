"""Quick parser wrapper smoke test."""
from jcl_parser.preprocessor import preprocess
from jcl_parser.parser import parse_statements

source = """\
//MYJOB  JOB (ACCT),'PROGRAMMER'
//* This is a comment
//STEP1  EXEC PGM=IEFBR14
//DD1    DD DSN=MY.DATA,DISP=SHR
//SYSIN  DD *
HELLO WORLD
/*
//       IF STEP1.RC = 0 THEN
//STEP2  EXEC PGM=SORT
//       ENDIF
//       SET VAR1=VALUE1
//       INCLUDE MEMBER=MYMEM
//
"""

pp = preprocess(source)
print(f"Preprocessed: {len(pp.statements)} statements, {len(pp.full_line_comments)} comments, {len(pp.instream_blocks)} instream blocks")

result = parse_statements(pp)
print(f"Parsed: {len(result.trees)} trees, {len(result.todo_markers)} TODO markers")

for idx, tree in sorted(result.trees.items()):
    stmt = pp.statements[idx]
    children = tree.children if hasattr(tree, 'children') else []
    rule = children[0].data if children and hasattr(children[0], 'data') else '?'
    print(f"  [{idx}] {rule:20s} | {stmt.text[:60]}")

for marker in result.todo_markers:
    print(f"  TODO: {marker.kind} at line {marker.source_line}: {marker.original_text[:60]}")

assert len(result.todo_markers) == 0, f"Expected 0 TODO markers, got {len(result.todo_markers)}"
assert len(result.trees) == 11, f"Expected 11 trees, got {len(result.trees)}"
print("\nAll tests passed.")

