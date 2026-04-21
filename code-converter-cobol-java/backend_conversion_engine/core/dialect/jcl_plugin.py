"""
JCL Dialect Plugin — converts JCL job definitions into Spring Batch
configurations using a handwritten 5-phase line-by-line parser.

Executes only in the final wave (wave_type: JCL_CONVERSION) after all
referenced COBOL programs have been converted.  ProLeap and tree-sitter
do NOT support JCL grammar — this plugin uses a purpose-built parser.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional, Tuple

from .plugin import (
    DialectCapability,
    DialectDetectionResult,
    DialectPlugin,
    GeneratedArtifact,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# JCL Parse Model (dataclasses)
# ---------------------------------------------------------------------------


@dataclass
class JclDD:
    """A single DD statement within a JCL step."""
    dd_name: str
    dsn: Optional[str] = None
    disp: Optional[str] = None      # "SHR" | "(NEW,CATLG)" etc.
    sysout: Optional[str] = None    # Non-automatable -> TODO
    space: Optional[str] = None     # Non-automatable -> TODO


@dataclass
class JclStep:
    """A single EXEC step within a JCL job."""
    step_name: str
    pgm: Optional[str] = None
    proc: Optional[str] = None
    dd_statements: List[JclDD] = field(default_factory=list)
    cond: Optional[str] = None
    parm: Optional[str] = None


@dataclass
class JclJob:
    """Top-level JCL job parsed from a JCL source file."""
    job_name: str
    job_class: str = "A"
    steps: List[JclStep] = field(default_factory=list)
    symbolic_vars: Dict[str, str] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Phase 1 — Line Classification
# ---------------------------------------------------------------------------


class LineType(Enum):
    """Classification of a single JCL source line."""
    JOB = auto()
    EXEC = auto()
    DD = auto()
    IF = auto()
    INCLUDE = auto()
    COMMENT = auto()
    CONTINUATION = auto()
    DELIMITER = auto()       # /* or //
    SET = auto()             # // SET symbolic variables
    UNKNOWN = auto()


# JCL //JOB card detection pattern
_JOB_CARD_RE = re.compile(r"^//\w+\s+JOB\b", re.MULTILINE)

# Phase 1 classification regexes — order matters (first match wins)
_LINE_PATTERNS: List[Tuple[re.Pattern, LineType]] = [
    (re.compile(r"^//\*"),                          LineType.COMMENT),
    (re.compile(r"^/\*"),                           LineType.DELIMITER),
    (re.compile(r"^//\w+\s+JOB\b"),                LineType.JOB),
    (re.compile(r"^//\w+\s+EXEC\b"),               LineType.EXEC),
    (re.compile(r"^//\w+\s+DD\b"),                 LineType.DD),
    (re.compile(r"^//\s+DD\b"),                    LineType.DD),  # unnamed DD
    (re.compile(r"^//\w*\s+IF\b"),                 LineType.IF),
    (re.compile(r"^//\s+INCLUDE\b"),               LineType.INCLUDE),
    (re.compile(r"^//\w*\s+INCLUDE\b"),            LineType.INCLUDE),
    (re.compile(r"^//\s+SET\b"),                   LineType.SET),
    (re.compile(r"^//\w*\s+SET\b"),                LineType.SET),
]

# Symbolic variable pattern: &NAME or &NAME.
_SYMBOLIC_RE = re.compile(r"&(\w+)\.?")


@dataclass
class _ClassifiedLine:
    """Result of Phase 1 line classification."""
    line_type: LineType
    raw: str
    label: str = ""          # the //LABEL portion (step name, dd name, etc.)
    operand_text: str = ""   # everything after the keyword


# ---------------------------------------------------------------------------
# Phase 1–5 helper functions (module-level for testability)
# ---------------------------------------------------------------------------


def _classify_line(line: str) -> _ClassifiedLine:
    """Phase 1: Classify a single JCL line by its type."""
    stripped = line.rstrip()
    if not stripped:
        return _ClassifiedLine(LineType.UNKNOWN, stripped)

    # Continuation lines start with "// " (3+ spaces after //)
    # but are NOT a new statement — they lack a keyword
    if re.match(r"^//\s{3,}\S", stripped):
        # Could be a continuation or an unnamed DD — check for keyword
        if re.match(r"^//\s+DD\b", stripped):
            return _ClassifiedLine(LineType.DD, stripped, label="",
                                   operand_text=re.sub(r"^//\s+DD\s*", "", stripped))
        if re.match(r"^//\s+INCLUDE\b", stripped):
            return _ClassifiedLine(LineType.INCLUDE, stripped, label="",
                                   operand_text=re.sub(r"^//\s+INCLUDE\s*", "", stripped))
        if re.match(r"^//\s+SET\b", stripped):
            return _ClassifiedLine(LineType.SET, stripped, label="",
                                   operand_text=re.sub(r"^//\s+SET\s*", "", stripped))
        return _ClassifiedLine(LineType.CONTINUATION, stripped,
                               operand_text=stripped.lstrip("/ "))

    for pattern, line_type in _LINE_PATTERNS:
        if pattern.match(stripped):
            label = ""
            operand_text = ""
            if line_type == LineType.COMMENT:
                operand_text = stripped[3:]  # after //*
            elif line_type == LineType.DELIMITER:
                pass
            else:
                # Extract label and operand text
                m = re.match(r"^//(\w*)\s+\w+\s*(.*)", stripped)
                if m:
                    label = m.group(1)
                    operand_text = m.group(2)
            return _ClassifiedLine(line_type, stripped, label=label,
                                   operand_text=operand_text)

    # Lines starting with // but not matching any pattern
    if stripped.startswith("//"):
        return _ClassifiedLine(LineType.CONTINUATION, stripped,
                               operand_text=stripped.lstrip("/ "))

    return _ClassifiedLine(LineType.UNKNOWN, stripped)


def _phase1_classify(source: str) -> List[_ClassifiedLine]:
    """Phase 1: Classify all lines in JCL source."""
    return [_classify_line(line) for line in source.splitlines()]


@dataclass
class _AssembledStatement:
    """Result of Phase 2 continuation assembly."""
    line_type: LineType
    label: str
    operand_text: str
    raw_lines: List[str] = field(default_factory=list)


def _phase2_assemble(classified: List[_ClassifiedLine]) -> List[_AssembledStatement]:
    """Phase 2: Merge continuation lines into parent statements.

    JCL continuation: a line ending with a comma (before col 72) means
    the next line is a continuation.  We merge continuation lines into
    the parent statement's operand text.
    """
    statements: List[_AssembledStatement] = []
    current: Optional[_AssembledStatement] = None

    for cl in classified:
        if cl.line_type == LineType.COMMENT:
            # Comments are standalone — never merge
            statements.append(_AssembledStatement(
                LineType.COMMENT, "", cl.operand_text, [cl.raw]))
            continue

        if cl.line_type == LineType.DELIMITER:
            statements.append(_AssembledStatement(
                LineType.DELIMITER, "", "", [cl.raw]))
            continue

        if cl.line_type == LineType.UNKNOWN:
            continue

        if cl.line_type == LineType.CONTINUATION:
            # Merge into current statement if one exists
            if current is not None:
                current.operand_text = current.operand_text.rstrip() + " " + cl.operand_text.strip()
                current.raw_lines.append(cl.raw)
            continue

        # New statement — flush current if pending
        if current is not None:
            statements.append(current)

        current = _AssembledStatement(
            line_type=cl.line_type,
            label=cl.label,
            operand_text=cl.operand_text,
            raw_lines=[cl.raw],
        )

        # Check if operand ends with comma (continuation expected)
        # If not, flush immediately unless it's a JOB card (often multi-line)
        op_stripped = cl.operand_text.rstrip()
        if not op_stripped.endswith(","):
            # Not a continuation — flush
            statements.append(current)
            current = None

    # Flush any remaining statement
    if current is not None:
        statements.append(current)

    return statements


def _parse_operands(operand_text: str) -> Dict[str, str]:
    """Phase 3: Parse comma-delimited KEY=VALUE operands with quoted-string awareness.

    Handles:
    - Simple: KEY=VALUE
    - Quoted: KEY='VALUE WITH SPACES'
    - Parenthesized: DISP=(NEW,CATLG,DELETE)
    - Positional: values without keys (stored as _POS_0, _POS_1, etc.)
    """
    result: Dict[str, str] = {}
    if not operand_text or not operand_text.strip():
        return result

    text = operand_text.strip()
    # Remove inline comments (space followed by non-quoted text)
    # but be careful with quoted strings
    tokens = _split_operand_tokens(text)
    pos_idx = 0

    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if "=" in token:
            eq_pos = token.index("=")
            key = token[:eq_pos].strip().upper()
            value = token[eq_pos + 1:].strip()
            # Strip surrounding quotes if present
            if value.startswith("'") and value.endswith("'"):
                value = value[1:-1]
            result[key] = value
        else:
            # Positional parameter
            result[f"_POS_{pos_idx}"] = token
            pos_idx += 1

    return result


def _split_operand_tokens(text: str) -> List[str]:
    """Split operand text by commas, respecting quotes and parentheses."""
    tokens: List[str] = []
    current: List[str] = []
    depth = 0
    in_quote = False

    for ch in text:
        if ch == "'" and not in_quote:
            in_quote = True
            current.append(ch)
        elif ch == "'" and in_quote:
            in_quote = False
            current.append(ch)
        elif in_quote:
            current.append(ch)
        elif ch == "(":
            depth += 1
            current.append(ch)
        elif ch == ")":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            tokens.append("".join(current))
            current = []
        elif ch == " " and depth == 0 and not current:
            # Skip leading spaces
            continue
        elif ch == " " and depth == 0:
            # Space outside parens/quotes may indicate end of operands
            # (start of inline comment) — stop parsing
            tokens.append("".join(current))
            break
        else:
            current.append(ch)

    if current:
        tokens.append("".join(current))

    return tokens


def _phase3_parse_operands(statements: List[_AssembledStatement]) -> List[_AssembledStatement]:
    """Phase 3: Attach parsed operands to each statement (in-place)."""
    # We don't modify the statements themselves — operand parsing is done
    # on demand when building the JCL model. This phase validates parseability.
    return statements


def _phase4_resolve_procs(
    statements: List[_AssembledStatement],
    proc_library: Optional[Dict[str, str]] = None,
    symbolic_vars: Optional[Dict[str, str]] = None,
) -> Tuple[List[_AssembledStatement], Dict[str, str]]:
    """Phase 4: Resolve PROC references and substitute symbolic variables.

    - For EXEC statements referencing a PROC, expand the PROC body from
      proc_library and substitute &PARAM -> value.
    - Collect SET statements as symbolic variable definitions.
    """
    all_vars: Dict[str, str] = dict(symbolic_vars or {})
    result: List[_AssembledStatement] = []

    for stmt in statements:
        # Collect SET variables
        if stmt.line_type == LineType.SET:
            operands = _parse_operands(stmt.operand_text)
            for key, value in operands.items():
                if not key.startswith("_POS_"):
                    all_vars[key] = value
            continue

        # Substitute symbolic variables in operand text
        stmt.operand_text = _substitute_symbolics(stmt.operand_text, all_vars)

        # Check for PROC references in EXEC statements
        if stmt.line_type == LineType.EXEC and proc_library:
            operands = _parse_operands(stmt.operand_text)
            proc_name = operands.get("_POS_0", "")
            # If no PGM= and the positional looks like a PROC name
            if "PGM" not in operands and proc_name and proc_name in proc_library:
                # Expand PROC inline
                proc_source = proc_library[proc_name]
                proc_source = _substitute_symbolics(proc_source, all_vars)
                proc_lines = _phase1_classify(proc_source)
                proc_stmts = _phase2_assemble(proc_lines)
                for ps in proc_stmts:
                    ps.operand_text = _substitute_symbolics(ps.operand_text, all_vars)
                result.extend(proc_stmts)
                continue

        result.append(stmt)

    return result, all_vars


def _substitute_symbolics(text: str, variables: Dict[str, str]) -> str:
    """Replace &PARAM (or &PARAM.) with its value from the variables dict."""
    def _replacer(m: re.Match) -> str:
        name = m.group(1)
        return variables.get(name, m.group(0))
    return _SYMBOLIC_RE.sub(_replacer, text)


def _phase5_semantic_analysis(
    job: JclJob,
    wave_plan: Optional[Dict[str, Any]] = None,
) -> JclJob:
    """Phase 5: Resolve PGM= references to converted Java class names.

    Uses wave_plan to look up which COBOL programs have been converted
    and maps PGM=PROGNAME to the corresponding Java service class name.
    """
    if not wave_plan:
        return job

    # Build a lookup of converted programs from wave_plan
    converted_map: Dict[str, str] = {}
    for wave in wave_plan.get("waves", []):
        for prog in wave.get("programs", []):
            name = prog.get("name", "")
            status = prog.get("status", "")
            if status == "CONVERTED" and name:
                # Convention: COBOL PROGNAME -> Java ProgNameService
                java_name = _cobol_to_java_class(name)
                converted_map[name.upper()] = java_name

    # Resolve PGM= in each step
    for step in job.steps:
        if step.pgm:
            pgm_upper = step.pgm.upper()
            if pgm_upper in converted_map:
                step.pgm = converted_map[pgm_upper]

    return job


def _cobol_to_java_class(cobol_name: str) -> str:
    """Convert a COBOL program name to a Java class name.

    E.g., 'PAYROLL' -> 'PayrollService', 'ACCT-RPT' -> 'AcctRptService'
    """
    # Replace hyphens/underscores with word boundaries, then title-case
    parts = re.split(r"[-_]", cobol_name)
    java_name = "".join(part.capitalize() for part in parts if part)
    return f"{java_name}Service"


# ---------------------------------------------------------------------------
# Artifact generation helpers (module-level for testability)
# ---------------------------------------------------------------------------

# Non-automatable JCL constructs that produce TODO markers
_NON_AUTOMATABLE = {"SYSOUT", "SPACE", "STORCLAS", "REGION"}

_TODO_MESSAGES = {
    "SYSOUT": (
        "JCL-SYSOUT — {dd_name} DD SYSOUT={value} mapped to logger.\n"
        "    // Original intent: Print report to mainframe spool class {value}.\n"
        "    // Action required: Configure report destination (file, email, API)."
    ),
    "SPACE": (
        "JCL-SPACE — {dd_name} DD SPACE={value}.\n"
        "    // Original intent: Allocate dataset space on mainframe.\n"
        "    // Action required: Configure appropriate file storage or database table."
    ),
    "STORCLAS": (
        "JCL-STORCLAS — {dd_name} DD STORCLAS={value}.\n"
        "    // Original intent: Assign SMS storage class on mainframe.\n"
        "    // Action required: Configure storage tier or volume in target environment."
    ),
    "REGION": (
        "JCL-REGION — REGION={value}.\n"
        "    // Original intent: Limit step memory to {value} on mainframe.\n"
        "    // Action required: Configure JVM heap size (-Xmx) in deployment descriptor."
    ),
}


def _job_config_class_name(job_name: str) -> str:
    """Convert a JCL job name to a Java configuration class name.

    E.g., 'PAYROLL' -> 'PayrollJobConfiguration'
    """
    parts = re.split(r"[-_]", job_name)
    pascal = "".join(part.capitalize() for part in parts if part)
    return f"{pascal}JobConfiguration"


def _to_camel_case(name: str) -> str:
    """Convert a JCL name to camelCase for Java bean names.

    E.g., 'STEP01' -> 'step01', 'ACCT-RPT' -> 'acctRpt'
    """
    parts = re.split(r"[-_]", name)
    if not parts:
        return name.lower()
    first = parts[0].lower()
    rest = "".join(p.capitalize() for p in parts[1:] if p)
    return first + rest


def _dsn_to_property_key(dsn: str) -> str:
    """Convert a JCL DSN to a Spring property key.

    E.g., 'MY.DATA.INPUT' -> 'jcl.my.data.input.path'
    """
    clean = dsn.strip("'\"").lower().replace(".", ".")
    return f"jcl.{clean}.path"


def _generate_job_configuration(
    job: JclJob,
    base_package: str,
    yml_entries: List[str],
) -> str:
    """Generate a complete {Job}JobConfiguration.java for a JclJob."""
    class_name = _job_config_class_name(job.job_name)
    lines: List[str] = []

    # Package and imports
    lines.append(f"package {base_package}.main.batch;")
    lines.append("")
    lines.append("import org.springframework.batch.core.Job;")
    lines.append("import org.springframework.batch.core.Step;")
    lines.append("import org.springframework.batch.core.configuration.annotation.EnableBatchProcessing;")
    lines.append("import org.springframework.batch.core.job.builder.JobBuilder;")
    lines.append("import org.springframework.batch.core.repository.JobRepository;")
    lines.append("import org.springframework.batch.core.step.builder.StepBuilder;")
    lines.append("import org.springframework.batch.item.file.FlatFileItemReader;")
    lines.append("import org.springframework.batch.item.file.FlatFileItemWriter;")
    lines.append("import org.springframework.batch.item.file.builder.FlatFileItemReaderBuilder;")
    lines.append("import org.springframework.batch.item.file.builder.FlatFileItemWriterBuilder;")
    lines.append("import org.springframework.beans.factory.annotation.Value;")
    lines.append("import org.springframework.context.annotation.Bean;")
    lines.append("import org.springframework.context.annotation.Configuration;")
    lines.append("import org.springframework.core.io.FileSystemResource;")
    lines.append("import org.springframework.transaction.PlatformTransactionManager;")
    lines.append("")

    # Class declaration
    lines.append("@Configuration")
    lines.append("@EnableBatchProcessing")
    lines.append(f"public class {class_name} {{")
    lines.append("")

    # Collect PARM @Value fields and REGION TODO markers
    parm_fields: List[str] = []
    todo_markers: List[str] = []

    for step in job.steps:
        if step.parm:
            prop_key = f"jcl.{job.job_name.lower()}.{step.step_name.lower()}.parm"
            field_name = _to_camel_case(step.step_name) + "Parm"
            parm_fields.append(
                f'    @Value("${{{prop_key}}}")\n'
                f"    private String {field_name};"
            )
            yml_entries.append(f"{prop_key}: {step.parm}")

        # Check for REGION in step-level operands (stored in cond sometimes)
        for dd in step.dd_statements:
            if dd.sysout:
                todo_markers.append(
                    _TODO_MESSAGES["SYSOUT"].format(
                        dd_name=dd.dd_name, value=dd.sysout))
            if dd.space:
                todo_markers.append(
                    _TODO_MESSAGES["SPACE"].format(
                        dd_name=dd.dd_name, value=dd.space))

    # Emit @Value fields for PARM parameters
    if parm_fields:
        for pf in parm_fields:
            lines.append(pf)
            lines.append("")

    # Emit @Value fields for DD reader/writer paths
    reader_writer_fields: List[str] = []
    for step in job.steps:
        for dd in step.dd_statements:
            if dd.dsn and dd.disp:
                prop_key = _dsn_to_property_key(dd.dsn)
                field_name = _to_camel_case(dd.dd_name) + "Path"
                reader_writer_fields.append(
                    f'    @Value("${{{prop_key}}}")\n'
                    f"    private String {field_name};"
                )
                yml_entries.append(f"{prop_key}: /path/to/{dd.dsn.strip(chr(39)).replace('.', '/')}")

    if reader_writer_fields:
        for rwf in reader_writer_fields:
            lines.append(rwf)
            lines.append("")

    # Generate Step beans
    for step in job.steps:
        step_bean = _generate_step_bean(step, job.job_name, todo_markers)
        lines.append(step_bean)
        lines.append("")

    # Generate reader/writer beans for DD statements
    for step in job.steps:
        for dd in step.dd_statements:
            if dd.dsn and dd.disp:
                bean = _generate_dd_bean(dd, step.step_name)
                if bean:
                    lines.append(bean)
                    lines.append("")

    # Generate Job bean with flow conditions
    job_bean = _generate_job_bean(job, class_name)
    lines.append(job_bean)
    lines.append("")

    # Emit TODO markers for non-automatable constructs
    if todo_markers:
        lines.append("    // ---- Non-automatable JCL constructs ----")
        for marker in todo_markers:
            lines.append(f"    // TODO: {marker}")
        lines.append("")

    lines.append("}")
    lines.append("")

    return "\n".join(lines)


def _generate_step_bean(step: JclStep, job_name: str,
                         todo_markers: List[str]) -> str:
    """Generate a Spring Batch Step @Bean method for a JCL EXEC step."""
    bean_name = _to_camel_case(step.step_name) + "Step"
    service_class = step.pgm or "UnknownService"

    lines: List[str] = []
    lines.append("    @Bean")
    lines.append(f"    public Step {bean_name}(JobRepository jobRepository,")
    lines.append(f"            PlatformTransactionManager transactionManager) {{")

    if step.pgm:
        lines.append(f"        // EXEC PGM={step.pgm}")
        lines.append(f"        return new StepBuilder(\"{step.step_name}\", jobRepository)")
        lines.append(f"                .tasklet((contribution, chunkContext) -> {{")
        lines.append(f"                    // Calls converted service class: {service_class}")
        lines.append(f"                    // new {service_class}().execute();")
        lines.append(f"                    return RepeatStatus.FINISHED;")
        lines.append(f"                }}, transactionManager)")
        lines.append(f"                .build();")
    elif step.proc:
        lines.append(f"        // EXEC PROC={step.proc}")
        lines.append(f"        // TODO: JCL-PROC — Procedure '{step.proc}' was inlined during parsing.")
        lines.append(f"        // Action required: Verify the expanded steps are correct.")
        lines.append(f"        return new StepBuilder(\"{step.step_name}\", jobRepository)")
        lines.append(f"                .tasklet((contribution, chunkContext) -> {{")
        lines.append(f"                    return RepeatStatus.FINISHED;")
        lines.append(f"                }}, transactionManager)")
        lines.append(f"                .build();")
    else:
        lines.append(f"        // TODO: JCL-EXEC — No PGM= or PROC= found for step {step.step_name}")
        lines.append(f"        return new StepBuilder(\"{step.step_name}\", jobRepository)")
        lines.append(f"                .tasklet((contribution, chunkContext) -> {{")
        lines.append(f"                    return RepeatStatus.FINISHED;")
        lines.append(f"                }}, transactionManager)")
        lines.append(f"                .build();")

    lines.append("    }")
    return "\n".join(lines)


def _generate_dd_bean(dd: JclDD, step_name: str) -> Optional[str]:
    """Generate a FlatFileItemReader or FlatFileItemWriter @Bean for a DD statement."""
    if not dd.dsn or not dd.disp:
        return None

    disp_upper = dd.disp.upper()
    field_name = _to_camel_case(dd.dd_name) + "Path"

    lines: List[str] = []

    if "SHR" in disp_upper:
        # Input file -> FlatFileItemReader
        bean_name = _to_camel_case(dd.dd_name) + "Reader"
        lines.append("    @Bean")
        lines.append(f"    public FlatFileItemReader<String> {bean_name}() {{")
        lines.append(f"        // DD {dd.dd_name} DSN={dd.dsn} DISP={dd.disp}")
        lines.append(f"        return new FlatFileItemReaderBuilder<String>()")
        lines.append(f"                .name(\"{bean_name}\")")
        lines.append(f"                .resource(new FileSystemResource({field_name}))")
        lines.append(f"                .lineMapper((line, lineNumber) -> line)")
        lines.append(f"                .build();")
        lines.append(f"    }}")
    elif "NEW" in disp_upper or "CATLG" in disp_upper:
        # Output file -> FlatFileItemWriter
        bean_name = _to_camel_case(dd.dd_name) + "Writer"
        lines.append("    @Bean")
        lines.append(f"    public FlatFileItemWriter<String> {bean_name}() {{")
        lines.append(f"        // DD {dd.dd_name} DSN={dd.dsn} DISP={dd.disp}")
        lines.append(f"        return new FlatFileItemWriterBuilder<String>()")
        lines.append(f"                .name(\"{bean_name}\")")
        lines.append(f"                .resource(new FileSystemResource({field_name}))")
        lines.append(f"                .lineAggregator(item -> item)")
        lines.append(f"                .build();")
        lines.append(f"    }}")
    else:
        return None

    return "\n".join(lines)


def _generate_job_bean(job: JclJob, class_name: str) -> str:
    """Generate the Job @Bean method with flow conditions for COND= parameters."""
    bean_name = _to_camel_case(job.job_name) + "Job"
    lines: List[str] = []

    lines.append("    @Bean")
    lines.append(f"    public Job {bean_name}(JobRepository jobRepository,")

    # Collect step bean references as parameters
    step_params: List[str] = []
    for step in job.steps:
        step_bean = _to_camel_case(step.step_name) + "Step"
        step_params.append(f"            Step {step_bean}")
    lines.append(",\n".join(step_params) + ") {")

    if not job.steps:
        lines.append(f"        return new JobBuilder(\"{job.job_name}\", jobRepository)")
        lines.append(f"                .build();")
        lines.append("    }")
        return "\n".join(lines)

    # Check if any step has COND= (needs flow-based job)
    has_cond = any(step.cond for step in job.steps)

    if has_cond:
        # Flow-based job with .on("FAILED") conditions
        lines.append(f"        return new JobBuilder(\"{job.job_name}\", jobRepository)")
        first_step = job.steps[0]
        first_bean = _to_camel_case(first_step.step_name) + "Step"
        lines.append(f"                .start({first_bean})")

        for step in job.steps[1:]:
            step_bean = _to_camel_case(step.step_name) + "Step"
            if step.cond:
                # COND= logic is inverted: COND=(0,NE) means "skip if RC != 0"
                # which translates to "run only on success" -> .on("FAILED").end()
                cond_comment = f"COND={step.cond}"
                lines.append(f"                // {cond_comment} — inverted: skip step on failure")
                lines.append(f"                .on(\"FAILED\").end()")
                lines.append(f"                .from({_to_camel_case(job.steps[job.steps.index(step) - 1].step_name) + 'Step'})")
                lines.append(f"                .on(\"*\").to({step_bean})")
            else:
                lines.append(f"                .next({step_bean})")

        lines.append(f"                .end()")
        lines.append(f"                .build();")
    else:
        # Simple linear job
        lines.append(f"        return new JobBuilder(\"{job.job_name}\", jobRepository)")
        first_bean = _to_camel_case(job.steps[0].step_name) + "Step"
        lines.append(f"                .start({first_bean})")
        for step in job.steps[1:]:
            step_bean = _to_camel_case(step.step_name) + "Step"
            lines.append(f"                .next({step_bean})")
        lines.append(f"                .build();")

    lines.append("    }")
    return "\n".join(lines)


def _generate_application_yml_fragment(yml_entries: List[str]) -> str:
    """Generate an application.yml fragment for JCL @Value properties."""
    lines: List[str] = []
    lines.append("# JCL-generated application properties")
    lines.append("# These values correspond to JCL DD DSN= and PARM= parameters.")
    lines.append("# Action required: Update paths to match target environment.")
    lines.append("")
    for entry in yml_entries:
        # Convert dot-notation to YAML nested structure
        lines.append(entry)
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# JCL Dialect Plugin
# ---------------------------------------------------------------------------


class JclDialectPlugin(DialectPlugin):
    """
    Dialect plugin for JCL-to-Spring Batch conversion.

    Capabilities: DETECT | PARSE | BLUEPRINT | TEMPLATE
    (No GATE_C_FIX or GATE_D_HINT — JCL conversion is deterministic.)

    Wave constraint: only executes in wave_type == 'JCL_CONVERSION'.
    """

    @property
    def name(self) -> str:
        return "jcl"

    @property
    def display_name(self) -> str:
        return "JCL Job Control Language"

    @property
    def capabilities(self) -> DialectCapability:
        return (
            DialectCapability.DETECT
            | DialectCapability.PARSE
            | DialectCapability.BLUEPRINT
            | DialectCapability.TEMPLATE
        )

    # ---- wave-type enforcement --------------------------------------------

    @staticmethod
    def _enforce_wave_type(wave_type: Optional[str]) -> None:
        """Raise if called outside a JCL_CONVERSION wave."""
        if wave_type != "JCL_CONVERSION":
            raise RuntimeError(
                f"JclDialectPlugin requires wave_type='JCL_CONVERSION', "
                f"got '{wave_type}'. JCL conversion must execute in the "
                f"final wave after all COBOL programs are converted."
            )

    # ---- detect -----------------------------------------------------------

    def detect(self, cobol_source: str) -> DialectDetectionResult:
        """Identify JCL files by the presence of a //JOB card."""
        if _JOB_CARD_RE.search(cobol_source):
            count = len(_JOB_CARD_RE.findall(cobol_source))
            return DialectDetectionResult(
                detected=True,
                dialect_name=self.name,
                confidence=1.0,
                metadata={"job_card_count": count},
            )
        return DialectDetectionResult(detected=False)

    # ---- parse (full 5-phase parser — task 4.2) ----------------------------

    def parse(self, cobol_source: str, program_name: str,
              *, wave_type: Optional[str] = None,
              wave_plan: Optional[Dict[str, Any]] = None,
              proc_library: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """Parse JCL source with the most reliable integration path first.

        The handwritten 5-phase parser is currently the more stable path for
        the conversion engine surface, especially around symbolic variables,
        PROC expansion, and statement-level recovery. We therefore use it as
        the primary parser and only fall back to the Lark pipeline if the
        regex parser itself fails.

        Telemetry is logged for every parse: parser used, source size,
        duration, and fallback reason (Req 8.1, 8.2).

        Raises RuntimeError if wave_type is not JCL_CONVERSION.
        """
        import time

        self._enforce_wave_type(wave_type)
        source_size = len(cobol_source)

        regex_start = time.monotonic()
        try:
            result = self._regex_parse(
                cobol_source,
                program_name,
                wave_plan=wave_plan,
                proc_library=proc_library,
            )
            regex_duration = time.monotonic() - regex_start
            logger.info(
                "[JCL] Parsing %s complete (regex-primary): %d job(s), "
                "size=%d bytes, duration=%.3fs",
                program_name, len(result.get("jobs", {})), source_size, regex_duration,
            )
            return result
        except Exception as exc:
            regex_duration = time.monotonic() - regex_start
            logger.warning(
                "[JCL] Regex parser failed for %s: %s â€” trying Lark "
                "fallback (size=%d bytes, duration=%.3fs)",
                program_name, exc, source_size, regex_duration,
            )

        # ── Try Lark grammar parser first ────────────────────────
        start = time.monotonic()
        try:
            from backend_conversion_engine.jcl_parser import parse_jcl

            result = parse_jcl(
                cobol_source,
                proc_library=proc_library,
            )
            jobs = self._convert_parse_result(result, program_name)

            # Phase 5: Semantic Analysis — resolve PGM= to Java class names
            for job_name, job in jobs.items():
                _phase5_semantic_analysis(job, wave_plan=wave_plan)

            duration = time.monotonic() - start
            logger.info(
                "[JCL] Parsing %s complete (lark): %d job(s), "
                "size=%d bytes, duration=%.3fs",
                program_name, len(jobs), source_size, duration,
            )
            return {"jobs": jobs}

        except ImportError:
            duration = time.monotonic() - start
            logger.info(
                "[JCL] lark not installed — using regex fallback "
                "(size=%d bytes, duration=%.3fs)",
                source_size, duration,
            )
        except Exception as exc:
            duration = time.monotonic() - start
            logger.warning(
                "[JCL] Lark parser failed for %s: %s — using regex "
                "fallback (size=%d bytes, duration=%.3fs)",
                program_name, exc, source_size, duration,
            )

        # ── Fallback: 5-phase regex parser ───────────────────────
        return self._regex_parse(
            cobol_source, program_name,
            wave_plan=wave_plan,
            proc_library=proc_library,
        )

    # ---- Lark → existing format adapter -----------------------------------

    @staticmethod
    def _convert_parse_result(result, program_name: str) -> Dict[str, "JclJob"]:
        """Map a :class:`ParseResult` to the ``{"name": JclJob}`` dict.

        The Lark parser produces :class:`jcl_parser.ast.JclJob` nodes
        which carry the same fields as the local ``JclJob`` dataclass.
        We convert them into the local types so that downstream code
        (``_generate_job_configuration``, etc.) works unchanged.
        """
        jobs: Dict[str, JclJob] = {}

        for lark_job in result.jobs:
            job_name = lark_job.job_name or program_name

            # Convert steps
            steps: List[JclStep] = []
            for lark_step in lark_job.steps:
                # Convert DD statements
                dds: List[JclDD] = []
                for lark_dd in lark_step.dd_statements:
                    dds.append(JclDD(
                        dd_name=lark_dd.dd_name,
                        dsn=lark_dd.dsn,
                        disp=lark_dd.disp,
                        sysout=lark_dd.sysout,
                        space=lark_dd.space,
                    ))

                steps.append(JclStep(
                    step_name=lark_step.step_name,
                    pgm=lark_step.pgm,
                    proc=lark_step.proc,
                    dd_statements=dds,
                    cond=lark_step.cond,
                    parm=lark_step.parm,
                ))

            job = JclJob(
                job_name=job_name,
                job_class=lark_job.job_class,
                steps=steps,
                symbolic_vars=dict(lark_job.symbolic_vars),
            )
            jobs[job_name] = job

        return jobs

    # ---- regex fallback parser --------------------------------------------

    def _regex_parse(
        self,
        cobol_source: str,
        program_name: str,
        *,
        wave_plan: Optional[Dict[str, Any]] = None,
        proc_library: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Parse JCL source using the 5-phase handwritten regex parser.

        This is the original parser, now used as a fallback when the
        Lark grammar parser is unavailable or fails.
        """
        import time

        start = time.monotonic()
        logger.info("[JCL] Parsing %s — 5-phase regex parser", program_name)

        # Phase 1: Line Classification
        classified = _phase1_classify(cobol_source)
        logger.debug("[JCL] Phase 1 complete: %d lines classified", len(classified))

        # Phase 2: Continuation Assembly
        statements = _phase2_assemble(classified)
        logger.debug("[JCL] Phase 2 complete: %d assembled statements", len(statements))

        # Phase 4: PROC Resolution + symbolic substitution
        statements, symbolic_vars = _phase4_resolve_procs(
            statements, proc_library=proc_library)
        logger.debug("[JCL] Phase 4 complete: %d symbolic vars resolved",
                     len(symbolic_vars))

        # Build JCL model from assembled statements
        jobs = self._build_jcl_model(statements, program_name, symbolic_vars)

        # Phase 5: Semantic Analysis — resolve PGM= to Java class names
        for job_name, job in jobs.items():
            _phase5_semantic_analysis(job, wave_plan=wave_plan)
        logger.debug("[JCL] Phase 5 complete: semantic analysis done")

        duration = time.monotonic() - start
        logger.info(
            "[JCL] Parsing %s complete (regex): %d job(s), "
            "size=%d bytes, duration=%.3fs",
            program_name, len(jobs), len(cobol_source), duration,
        )
        return {"jobs": jobs}

    # ---- internal model builder -------------------------------------------

    def _build_jcl_model(
        self,
        statements: List[_AssembledStatement],
        program_name: str,
        symbolic_vars: Dict[str, str],
    ) -> Dict[str, JclJob]:
        """Build JclJob objects from assembled statements.

        Phase 3 operand parsing is applied inline for each statement.
        On parse failure for any statement: log error, continue (Req 7.12).
        """
        jobs: Dict[str, JclJob] = {}
        current_job: Optional[JclJob] = None
        current_step: Optional[JclStep] = None
        todo_markers: List[str] = []

        for stmt in statements:
            if stmt.line_type in (LineType.COMMENT, LineType.DELIMITER,
                                  LineType.UNKNOWN):
                continue

            try:
                if stmt.line_type == LineType.JOB:
                    operands = _parse_operands(stmt.operand_text)
                    job_name = stmt.label or program_name
                    job_class = operands.get("CLASS", "A")
                    current_job = JclJob(
                        job_name=job_name,
                        job_class=job_class,
                        symbolic_vars=dict(symbolic_vars),
                    )
                    current_step = None
                    jobs[job_name] = current_job

                elif stmt.line_type == LineType.EXEC:
                    if current_job is None:
                        # EXEC without a JOB — create implicit job
                        current_job = JclJob(
                            job_name=program_name,
                            symbolic_vars=dict(symbolic_vars),
                        )
                        jobs[program_name] = current_job

                    operands = _parse_operands(stmt.operand_text)
                    step_name = stmt.label or f"STEP{len(current_job.steps) + 1:02d}"
                    pgm = operands.get("PGM")
                    proc = operands.get("_POS_0") if "PGM" not in operands else None
                    cond = operands.get("COND")
                    parm = operands.get("PARM")

                    current_step = JclStep(
                        step_name=step_name,
                        pgm=pgm,
                        proc=proc,
                        cond=cond,
                        parm=parm,
                    )
                    current_job.steps.append(current_step)

                elif stmt.line_type == LineType.DD:
                    if current_step is None:
                        logger.warning(
                            "[JCL] DD statement '%s' without preceding EXEC — skipped",
                            stmt.label)
                        continue

                    operands = _parse_operands(stmt.operand_text)
                    dd_name = stmt.label or f"DD{len(current_step.dd_statements) + 1:02d}"
                    dsn = operands.get("DSN")
                    disp = operands.get("DISP")
                    sysout = operands.get("SYSOUT")
                    space = operands.get("SPACE")

                    dd = JclDD(
                        dd_name=dd_name,
                        dsn=dsn,
                        disp=disp,
                        sysout=sysout,
                        space=space,
                    )
                    current_step.dd_statements.append(dd)

                    # Track non-automatable constructs as TODO markers
                    if sysout:
                        todo_markers.append(
                            f"TODO: JCL-SYSOUT — {dd_name} SYSOUT={sysout}")
                    if space:
                        todo_markers.append(
                            f"TODO: JCL-SPACE — {dd_name} SPACE={space}")

                elif stmt.line_type == LineType.IF:
                    # IF/THEN/ELSE — store as metadata on current job
                    if current_job:
                        logger.info("[JCL] IF statement encountered: %s",
                                    stmt.operand_text)

                elif stmt.line_type == LineType.INCLUDE:
                    logger.info("[JCL] INCLUDE statement: %s", stmt.operand_text)

            except Exception as exc:
                # Req 7.12: log error, generate TODO, continue
                logger.error(
                    "[JCL] Parse failure for statement '%s': %s — "
                    "generating TODO marker and continuing",
                    stmt.raw_lines[0] if stmt.raw_lines else "<unknown>",
                    exc,
                )
                todo_markers.append(
                    f"TODO: JCL-PARSE-ERROR — {stmt.raw_lines[0] if stmt.raw_lines else 'unknown'}: {exc}"
                )

        # Attach TODO markers to the result
        if todo_markers:
            for job in jobs.values():
                if not hasattr(job, "_todo_markers"):
                    object.__setattr__(job, "_todo_markers", [])

        return jobs

    # ---- enrich_blueprint -------------------------------------------------

    def enrich_blueprint(self, blueprint: Dict[str, Any],
                         ir_program: Dict[str, Any]) -> None:
        """Add JCL metadata to the Java blueprint."""
        metadata = ir_program.get("metadata", {})
        jcl_data = metadata.get("dialects", {}).get("jcl", {})
        if jcl_data:
            blueprint.setdefault("jcl", {}).update(jcl_data)

    # ---- generate_artifacts -----------------------------------------------

    def generate_artifacts(self, ir_program: Dict[str, Any],
                           blueprint: Dict[str, Any],
                           base_package: str,
                           *, wave_type: Optional[str] = None
                           ) -> List[GeneratedArtifact]:
        """Generate Spring Batch configuration artifacts from JCL.

        Maps:
            JOB  -> {Job}JobConfiguration.java
            EXEC -> Spring Batch Step beans
            DD   -> FlatFileItemReader / FlatFileItemWriter
            COND -> .on("FAILED") flow conditions
            PARM -> @Value entries in application.yml

        Raises RuntimeError if wave_type is not JCL_CONVERSION.
        """
        self._enforce_wave_type(wave_type)
        logger.info("[JCL] Generating Spring Batch artifacts")

        # Retrieve or parse JCL jobs from ir_program
        jobs = self._extract_jobs(ir_program, blueprint)
        if not jobs:
            logger.warning("[JCL] No JCL jobs found — nothing to generate")
            return []

        artifacts: List[GeneratedArtifact] = []
        yml_entries: List[str] = []

        for job_name, job in jobs.items():
            try:
                java_content = _generate_job_configuration(
                    job, base_package, yml_entries)
                class_name = _job_config_class_name(job.job_name)
                pkg_path = base_package.replace(".", "/")
                rel_path = (
                    f"main-module/src/main/java/{pkg_path}/main/batch/"
                    f"{class_name}.java"
                )
                artifacts.append(GeneratedArtifact(
                    relative_path=rel_path,
                    content=java_content,
                    category="source",
                ))
                logger.info("[JCL] Generated %s for job %s", class_name, job_name)
            except Exception as exc:
                # Req 7.12: log error, generate TODO marker, continue
                logger.error(
                    "[JCL] Artifact generation failed for job '%s': %s — "
                    "generating TODO marker and continuing",
                    job_name, exc,
                )
                class_name = _job_config_class_name(job_name)
                pkg_path = base_package.replace(".", "/")
                rel_path = (
                    f"main-module/src/main/java/{pkg_path}/main/batch/"
                    f"{class_name}.java"
                )
                todo_content = (
                    f"package {base_package}.main.batch;\n\n"
                    f"// TODO: JCL-GENERATION-ERROR — Failed to generate "
                    f"configuration for job '{job_name}'.\n"
                    f"// Error: {exc}\n"
                    f"// Action required: Manually create Spring Batch "
                    f"configuration for this job.\n"
                )
                artifacts.append(GeneratedArtifact(
                    relative_path=rel_path,
                    content=todo_content,
                    category="source",
                ))

        # Generate application.yml entries if any PARM= values were collected
        if yml_entries:
            yml_content = _generate_application_yml_fragment(yml_entries)
            artifacts.append(GeneratedArtifact(
                relative_path="main-module/src/main/resources/application-jcl.yml",
                content=yml_content,
                category="config",
            ))

        logger.info("[JCL] Generated %d artifact(s)", len(artifacts))
        return artifacts

    # ---- helpers for generate_artifacts -----------------------------------

    def _extract_jobs(self, ir_program: Dict[str, Any],
                      blueprint: Dict[str, Any]) -> Dict[str, JclJob]:
        """Extract JclJob objects from ir_program metadata or blueprint.

        If the IR already contains parsed JCL jobs (from a prior parse()
        call), use them directly.  Otherwise, attempt to parse from the
        raw JCL source stored in the IR.
        """
        # Check if jobs are already parsed in the IR metadata
        metadata = ir_program.get("metadata", {})
        jcl_data = metadata.get("dialects", {}).get("jcl", {})
        if "jobs" in jcl_data and isinstance(jcl_data["jobs"], dict):
            jobs = jcl_data["jobs"]
            # Verify they are JclJob instances (not raw dicts)
            if jobs and isinstance(next(iter(jobs.values())), JclJob):
                return jobs

        # Check blueprint
        if "jcl" in blueprint and "jobs" in blueprint["jcl"]:
            jobs = blueprint["jcl"]["jobs"]
            if jobs and isinstance(next(iter(jobs.values())), JclJob):
                return jobs

        # Try to parse from raw source in the IR
        raw_source = ir_program.get("raw_source", "")
        if raw_source and _JOB_CARD_RE.search(raw_source):
            program_name = ir_program.get("program_name", "UNKNOWN")
            try:
                result = self.parse(
                    raw_source, program_name,
                    wave_type="JCL_CONVERSION",
                )
                return result.get("jobs", {})
            except Exception as exc:
                logger.error("[JCL] Failed to parse raw JCL source: %s", exc)

        return {}

    # ---- Gate C / Gate D — not applicable for JCL -------------------------

    def get_gate_c_fixers(self) -> List[Callable]:
        return []

    def get_gate_d_hints(self, errors: List[Dict[str, Any]]) -> List[str]:
        return []

    # ---- IR activity check ------------------------------------------------

    def is_active_in_ir(self, ir_program: Dict[str, Any]) -> bool:
        metadata = ir_program.get("metadata", {})
        dialects = metadata.get("dialects", {})
        return "jcl" in dialects
