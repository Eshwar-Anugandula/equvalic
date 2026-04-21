"""
Shared fixtures and Hypothesis strategies for the JCL parser test suite.

Provides composite strategies that generate valid JCL source text and AST
fragments for property-based testing.  Each ``st_*`` function returns a
Hypothesis ``SearchStrategy`` that can be used with ``@given``.

Requirements: 13.1
"""

from __future__ import annotations

import string
from typing import Any, Dict, List, Optional, Tuple

import pytest
from hypothesis import strategies as st

# ---------------------------------------------------------------------------
# Re-usable character / name alphabets
# ---------------------------------------------------------------------------

# JCL names: 1-8 chars, start with A-Z @ # $, rest A-Z 0-9 @ # $
_NAME_FIRST = "ABCDEFGHIJKLMNOPQRSTUVWXYZ@#$"
_NAME_REST = _NAME_FIRST + "0123456789"

# Characters safe inside unquoted simple values (no whitespace, comma,
# equals, single-quote, parens, ampersand).
_SIMPLE_VALUE_CHARS = (
    string.ascii_uppercase + string.digits + ".+-*/"
)

# Characters safe inside quoted strings (anything except unescaped single
# quote — we handle '' escaping separately).
_QUOTED_BODY_CHARS = (
    string.ascii_letters + string.digits + " .,-+*/=()&@#$!%^_:;<>?"
)


# ---------------------------------------------------------------------------
# Primitive strategies
# ---------------------------------------------------------------------------


@st.composite
def st_jcl_name(draw) -> str:
    """Generate a valid JCL name (1-8 chars, valid alphabet)."""
    first = draw(st.sampled_from(list(_NAME_FIRST)))
    rest_len = draw(st.integers(min_value=0, max_value=7))
    rest = draw(
        st.text(alphabet=_NAME_REST, min_size=rest_len, max_size=rest_len)
    )
    return first + rest


@st.composite
def st_jcl_param_value(draw) -> str:
    """Generate a valid JCL parameter value (simple, quoted, or symbolic).

    Returns the *source-level* text including quotes / ampersands where
    appropriate.
    """
    kind = draw(st.sampled_from(["simple", "quoted", "symbolic", "numeric"]))

    if kind == "simple":
        return draw(
            st.text(alphabet=_SIMPLE_VALUE_CHARS, min_size=1, max_size=20)
        )

    if kind == "quoted":
        # Body may contain '' escape sequences
        body = draw(st.text(alphabet=_QUOTED_BODY_CHARS, min_size=0, max_size=30))
        # Randomly insert '' escapes
        if draw(st.booleans()):
            pos = draw(st.integers(min_value=0, max_value=max(len(body), 0)))
            body = body[:pos] + "''" + body[pos:]
        return f"'{body}'"

    if kind == "symbolic":
        name = draw(st_jcl_name())
        period = draw(st.sampled_from(["", "."]))
        return f"&{name}{period}"

    # numeric
    return str(draw(st.integers(min_value=0, max_value=99999)))


@st.composite
def st_jcl_tuple(draw, max_depth: int = 2) -> str:
    """Generate a parenthesized JCL tuple, possibly nested.

    Returns the source-level text including parens.
    """
    n_elements = draw(st.integers(min_value=0, max_value=5))
    elements: List[str] = []
    for _ in range(n_elements):
        if max_depth > 0 and draw(st.booleans()):
            # Nested tuple
            elements.append(draw(st_jcl_tuple(max_depth=max_depth - 1)))
        else:
            val = draw(st_jcl_param_value())
            # Optionally make it a keyword param inside the tuple
            if draw(st.booleans()):
                key = draw(st_jcl_name())
                elements.append(f"{key}={val}")
            else:
                elements.append(val)
    return "(" + ",".join(elements) + ")"


@st.composite
def st_jcl_params(draw, min_params: int = 0, max_params: int = 6) -> str:
    """Generate a comma-separated JCL parameter string.

    Returns source-level text like ``PGM=IEFBR14,PARM='X'``.
    """
    n = draw(st.integers(min_value=min_params, max_value=max_params))
    parts: List[str] = []
    for _ in range(n):
        if draw(st.booleans()):
            # keyword param
            key = draw(st_jcl_name())
            val = draw(st.one_of(st_jcl_param_value(), st_jcl_tuple(max_depth=1)))
            parts.append(f"{key}={val}")
        else:
            # positional param
            parts.append(draw(st_jcl_param_value()))
    return ",".join(parts)


# ---------------------------------------------------------------------------
# Statement-level strategies (return source text lines)
# ---------------------------------------------------------------------------


@st.composite
def st_jcl_job(draw) -> str:
    """Generate a valid JCL JOB statement source line."""
    name = draw(st_jcl_name())
    params = draw(st_jcl_params(min_params=0, max_params=4))
    if params:
        return f"//{name} JOB {params}"
    return f"//{name} JOB"


@st.composite
def st_jcl_exec(draw) -> str:
    """Generate a valid JCL EXEC statement source line."""
    name = draw(st_jcl_name())
    # Either PGM= or a proc name
    if draw(st.booleans()):
        pgm = draw(st_jcl_name())
        extra = draw(st_jcl_params(min_params=0, max_params=3))
        params = f"PGM={pgm}"
        if extra:
            params += f",{extra}"
    else:
        proc_name = draw(st_jcl_name())
        extra = draw(st_jcl_params(min_params=0, max_params=3))
        params = proc_name
        if extra:
            params += f",{extra}"
    return f"//{name} EXEC {params}"


@st.composite
def st_jcl_dd(draw) -> str:
    """Generate a valid JCL DD statement source line."""
    name = draw(st_jcl_name())
    # Common DD patterns
    kind = draw(st.sampled_from(["dsn", "sysout", "instream_star", "params"]))

    if kind == "dsn":
        dsn = draw(st_jcl_name()) + "." + draw(st_jcl_name())
        disp = draw(st.sampled_from(["SHR", "OLD", "(NEW,CATLG,DELETE)"]))
        return f"//{name} DD DSN={dsn},DISP={disp}"

    if kind == "sysout":
        cls = draw(st.sampled_from(["*", "A", "B", "X"]))
        return f"//{name} DD SYSOUT={cls}"

    if kind == "instream_star":
        return f"//{name} DD *"

    # Generic params
    params = draw(st_jcl_params(min_params=1, max_params=5))
    return f"//{name} DD {params}"


@st.composite
def st_jcl_set(draw) -> str:
    """Generate a valid JCL SET statement source line."""
    n = draw(st.integers(min_value=1, max_value=3))
    assignments: List[str] = []
    for _ in range(n):
        var = draw(st_jcl_name())
        val = draw(
            st.text(alphabet=_SIMPLE_VALUE_CHARS, min_size=1, max_size=10)
        )
        assignments.append(f"{var}={val}")
    return "// SET " + ",".join(assignments)


@st.composite
def st_jcl_proc(draw) -> str:
    """Generate a valid JCL PROC statement source line (header only)."""
    name = draw(st_jcl_name())
    n_defaults = draw(st.integers(min_value=0, max_value=3))
    defaults: List[str] = []
    for _ in range(n_defaults):
        var = draw(st_jcl_name())
        val = draw(
            st.text(alphabet=_SIMPLE_VALUE_CHARS, min_size=0, max_size=8)
        )
        if val:
            defaults.append(f"{var}={val}")
        else:
            defaults.append(f"{var}=")
    if defaults:
        return f"//{name} PROC {','.join(defaults)}"
    return f"//{name} PROC"


@st.composite
def st_jcl_if(draw) -> str:
    """Generate a valid JCL IF/THEN statement source line."""
    step = draw(st_jcl_name())
    prop = draw(st.sampled_from(["RC", "ABEND", "RUN"]))
    op = draw(st.sampled_from(["=", ">", "<", ">=", "<="]))
    val = draw(st.integers(min_value=0, max_value=4095))
    return f"// IF ({step}.{prop} {op} {val}) THEN"


@st.composite
def st_jcl_instream(draw) -> str:
    """Generate instream data lines (content between DD * and delimiter).

    Returns a multi-line string of instream content (no DD or delimiter).
    """
    n_lines = draw(st.integers(min_value=1, max_value=10))
    lines: List[str] = []
    for _ in range(n_lines):
        line = draw(
            st.text(
                alphabet=string.ascii_letters + string.digits + " .,-+*/=()&@#$!%^_",
                min_size=0,
                max_size=70,
            )
        )
        lines.append(line)
    return "\n".join(lines)


@st.composite
def st_jcl_source(draw) -> str:
    """Generate a complete, syntactically plausible JCL source stream.

    Produces a JOB statement followed by a random mix of EXEC, DD, SET,
    PROC/PEND, IF/ENDIF, and comment lines.  The result is a multi-line
    string suitable for feeding to the preprocessor and parser.
    """
    lines: List[str] = []

    # Always start with a JOB
    lines.append(draw(st_jcl_job()))

    n_stmts = draw(st.integers(min_value=1, max_value=15))
    open_ifs = 0
    in_proc = False

    for _ in range(n_stmts):
        kind = draw(
            st.sampled_from([
                "exec", "dd", "set", "comment", "null",
                "if", "proc",
            ])
        )

        if kind == "exec":
            lines.append(draw(st_jcl_exec()))
        elif kind == "dd":
            lines.append(draw(st_jcl_dd()))
        elif kind == "set":
            lines.append(draw(st_jcl_set()))
        elif kind == "comment":
            comment_text = draw(
                st.text(
                    alphabet=string.ascii_letters + string.digits + " ",
                    min_size=1,
                    max_size=40,
                )
            )
            lines.append(f"//* {comment_text}")
        elif kind == "null":
            lines.append("//")
        elif kind == "if":
            lines.append(draw(st_jcl_if()))
            open_ifs += 1
        elif kind == "proc":
            if not in_proc:
                lines.append(draw(st_jcl_proc()))
                in_proc = True
            else:
                # Close the open proc
                lines.append("// PEND")
                in_proc = False

    # Close any open PROC
    if in_proc:
        lines.append("// PEND")

    # Close any open IFs
    for _ in range(open_ifs):
        lines.append("// ENDIF")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Symbol table operation strategies
# ---------------------------------------------------------------------------


@st.composite
def st_symbol_table_ops(draw) -> List[Tuple[str, ...]]:
    """Generate a random sequence of symbol-table operations.

    Each operation is a tuple:
      ("push",)
      ("pop",)
      ("define", name, value)
      ("resolve", name)

    The sequence is constrained so that ``pop`` never underflows the
    global scope.
    """
    ops: List[Tuple[str, ...]] = []
    depth = 1  # global scope is always present

    n = draw(st.integers(min_value=1, max_value=30))
    for _ in range(n):
        choices = ["define", "resolve"]
        if depth < 10:
            choices.append("push")
        if depth > 1:
            choices.append("pop")

        op = draw(st.sampled_from(choices))

        if op == "push":
            ops.append(("push",))
            depth += 1
        elif op == "pop":
            ops.append(("pop",))
            depth -= 1
        elif op == "define":
            name = draw(st_jcl_name())
            value = draw(
                st.text(
                    alphabet=string.ascii_uppercase + string.digits,
                    min_size=1,
                    max_size=10,
                )
            )
            ops.append(("define", name, value))
        else:  # resolve
            name = draw(st_jcl_name())
            ops.append(("resolve", name))

    # Ensure we pop back to global scope
    while depth > 1:
        ops.append(("pop",))
        depth -= 1

    return ops


# ---------------------------------------------------------------------------
# Line-with-sequence-numbers strategy
# ---------------------------------------------------------------------------


@st.composite
def st_jcl_line_with_seq_numbers(draw) -> Tuple[str, str]:
    """Generate a JCL line with sequence numbers in columns 73-80.

    Returns ``(line_with_seq, expected_stripped)`` where
    ``expected_stripped`` is the content from columns 1-72 only.
    """
    # Content in columns 1-72 (pad to exactly 72 chars)
    content_len = draw(st.integers(min_value=3, max_value=72))
    # Start with // to look like a JCL line
    body = draw(
        st.text(
            alphabet=string.ascii_uppercase + string.digits + " .,-=",
            min_size=max(content_len - 2, 1),
            max_size=max(content_len - 2, 1),
        )
    )
    content = "//" + body
    # Pad to exactly 72 chars
    content = content.ljust(72)

    # Sequence numbers: 8 chars (digits or spaces)
    seq = draw(
        st.text(
            alphabet=string.digits + " ",
            min_size=8,
            max_size=8,
        )
    )

    return (content + seq, content)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_jcl_simple() -> str:
    """A minimal valid JCL stream for smoke tests."""
    return (
        "//MYJOB  JOB (ACCT),'PROGRAMMER',CLASS=A\n"
        "//STEP1  EXEC PGM=IEFBR14\n"
        "//DD1    DD DSN=MY.DATASET,DISP=SHR\n"
    )


@pytest.fixture
def sample_jcl_with_proc() -> str:
    """JCL with an inline PROC definition and invocation."""
    return (
        "//MYJOB  JOB (ACCT),'PROGRAMMER'\n"
        "//MYPROC PROC LIB=SYS1.LINKLIB\n"
        "//STEP1  EXEC PGM=IEFBR14\n"
        "//DD1    DD DSN=&LIB.,DISP=SHR\n"
        "//       PEND\n"
        "//RUN    EXEC MYPROC,LIB=USER.LINKLIB\n"
    )


@pytest.fixture
def sample_jcl_with_if() -> str:
    """JCL with IF/THEN/ELSE/ENDIF construct."""
    return (
        "//MYJOB  JOB (ACCT),'PROGRAMMER'\n"
        "//STEP1  EXEC PGM=PROG1\n"
        "//DD1    DD SYSOUT=*\n"
        "// IF (STEP1.RC = 0) THEN\n"
        "//STEP2  EXEC PGM=PROG2\n"
        "// ELSE\n"
        "//STEP3  EXEC PGM=PROG3\n"
        "// ENDIF\n"
    )


@pytest.fixture
def sample_jcl_with_instream() -> str:
    """JCL with instream data (DD *)."""
    return (
        "//MYJOB  JOB (ACCT),'PROGRAMMER'\n"
        "//STEP1  EXEC PGM=IEBGENER\n"
        "//SYSIN  DD *\n"
        " GENERATE MAXFLDS=5\n"
        " RECORD FIELD=(80)\n"
        "/*\n"
        "//SYSUT1 DD DSN=INPUT.DATA,DISP=SHR\n"
    )


@pytest.fixture
def sample_jcl_with_continuation() -> str:
    """JCL with continuation lines (trailing comma)."""
    return (
        "//MYJOB  JOB (ACCT),\n"
        "//       'PROGRAMMER',\n"
        "//       CLASS=A,\n"
        "//       MSGCLASS=X\n"
        "//STEP1  EXEC PGM=IEFBR14\n"
    )


@pytest.fixture
def sample_jcl_with_set() -> str:
    """JCL with SET statements and symbolic substitution."""
    return (
        "//MYJOB  JOB (ACCT),'PROGRAMMER'\n"
        "// SET HLQ=PROD\n"
        "// SET ENV=P1\n"
        "//STEP1  EXEC PGM=MYPROG\n"
        "//DD1    DD DSN=&HLQ..&ENV..DATA,DISP=SHR\n"
    )
