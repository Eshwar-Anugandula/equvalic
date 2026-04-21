# Risk Assessment Engine for Mainframe-to-Java Migration

## A Quantitative Framework for Scoring, Prioritizing, and De-Risking COBOL Portfolio Conversion

---

## Abstract

Migrating large COBOL portfolios to Java is one of the highest-risk undertakings in enterprise modernization. The challenge is not converting a single program — it is understanding which of hundreds or thousands of programs will fail, why they will fail, and in what order they should be attempted. This paper describes a Risk Assessment Engine built to answer those questions quantitatively. The engine implements a three-layer scoring pipeline (Primitives → Derived Metrics → Business Scores), produces a unified "Equivalic Complexity Score" per program, and aggregates portfolio-level risk indicators across six dimensions: complexity distribution, classification summary, dependency health, migration roadmap, wave planning, and assessment trending. The system is designed to operate on real analysis artifacts (IR trees, dependency graphs, classification reports) produced by an upstream COBOL analysis engine, and surfaces results through an interactive dashboard with drill-down, export, and historical comparison capabilities.

---

## 1. Introduction

### 1.1 The Problem

Enterprise COBOL portfolios typically contain 500 to 50,000 programs accumulated over 30-50 years. These programs vary enormously in complexity: a simple batch utility may have 200 lines and no branching, while a CICS-DB2 transaction handler may have 15,000 lines, deeply nested EVALUATE statements, ALTER-based self-modifying code, and implicit scope terminators. When fed to an LLM-based conversion pipeline, the simple program converts in one pass; the complex one may consume 5x the token budget, trigger multiple auto-healing loops, and still produce code that fails compilation.

The core problem is triage: given a portfolio of N programs, which ones can be automated, which need human oversight, and which should be manually rewritten? Without a quantitative answer, migration teams either attempt everything uniformly (wasting budget on programs that will fail) or rely on gut feel (missing programs that could have been automated).

### 1.2 Design Goals

The Risk Assessment Engine was designed with four goals:

1. **Quantitative scoring**: Every program receives a numeric score (0-100) derived from measurable code properties, not subjective judgment.
2. **Business-facing output**: Scores are translated into T-shirt sizes (AUTOMATED, STANDARD, COMPLEX, CRITICAL_RISK) that map directly to team assignments, automation levels, and budget allocations.
3. **Portfolio-level aggregation**: Individual scores are rolled up into dependency health metrics, wave plans, migration roadmaps, and trending comparisons.
4. **Transparency**: Every score can be decomposed into its constituent metrics, and the weighting system is exposed for inspection and tuning.

---

## 2. Architecture

### 2.1 Three-Layer Pipeline

The scoring pipeline follows a strict layered architecture where each layer has a single responsibility and never reaches into the layer below it:

```
┌─────────────────────────────────────────────────────────────┐
│  Layer 1: PRIMITIVES (ComplexityPrimitives)                 │
│  Single-pass extraction from AST + source code              │
│  Output: PrimitiveResult (raw counts, never interpreted)    │
├─────────────────────────────────────────────────────────────┤
│  Layer 2: DERIVED METRICS (ComplexityAnalyzer)              │
│  Pure math on primitives — no IR/source access              │
│  Output: CC, Halstead Volume, Heuristic, MI                 │
├─────────────────────────────────────────────────────────────┤
│  Layer 3: BUSINESS SCORES (EquivicComplexityScore)          │
│  Weighted composite, T-shirt sizing, risk profile, effort   │
│  Output: Equivalic Score + business category + roadmap      │
└─────────────────────────────────────────────────────────────┘
```

This separation ensures that extraction happens exactly once per program, derived metrics are reproducible pure functions, and business logic can be tuned independently of the measurement layer.

### 2.2 Why AST Over IR

The primitives layer extracts directly from the Abstract Syntax Tree (AST) rather than an intermediate representation. The AST is the parser's direct output — it preserves the exact syntactic structure of the COBOL source, including nesting depth, scope boundaries, and statement ordering. This gives absolute truth about the program's structure. An IR, by contrast, may have been transformed, optimized, or simplified by earlier pipeline stages, potentially losing structural details (implicit scope terminators, paragraph boundaries, nesting relationships) that are critical for accurate complexity measurement. By operating on the AST, the primitives layer measures what the code actually is, not what a transformation decided it should be.

### 2.2 Orchestration

The `RiskAssessmentService` sits above the pipeline and orchestrates the full assessment:

```
RiskAssessmentService.generate_risk_assessment()
    ├── Load classification_report.json
    ├── Load project_dependency_graph.json
    ├── Extract programs from classification
    ├── _get_risk_mitigation()          → dead code, missing deps, high complexity count
    ├── _get_modernization_readiness()  → quality score, risk level, readiness status
    ├── _get_migration_roadmap()        → 3-phase plan with effort/duration
    ├── _get_complexity_analysis()      → wave plan + wave statistics
    ├── _get_classification_summary()   → env/access/role distributions
    ├── _get_dependency_health()        → nodes, edges, circular deps, semantic validation
    ├── _build_per_program_metrics()    → flattened per-program table
    ├── _persist_assessment()           → snapshot for trending (max 1/hour)
    └── _load_assessment_history()      → all past snapshots
```

Each sub-method catches its own exceptions, so a failure in one section (e.g., dependency graph not found) does not prevent the rest of the assessment from rendering. This graceful degradation is critical for real-world portfolios where analysis artifacts may be incomplete.

---

## 3. The Equivalic Complexity Score

### 3.1 Input Metrics

The Equivalic Score combines four normalized dimensions:

| Dimension | Source | What It Measures | Weight |
|-----------|--------|-----------------|--------|
| Cyclomatic Complexity (CC) | McCabe: 1 + decision_points + nesting_bonus | Branching complexity — how many paths through the code | 0.25 |
| Halstead Volume | V = N × log₂(n), where N = total operators+operands, n = distinct | Vocabulary richness — how much "information" the code contains | 0.20 |
| Heuristic Complexity | Weighted COBOL statement types + SQL/CICS/file bonuses | COBOL-specific difficulty — patterns that confuse LLM conversion | 0.30 |
| Anti-Pattern Penalty | Sum(count × penalty) for 13 detected anti-patterns | Structural hazards — ALTER, GO TO DEPENDING, self-modifying code | 0.25 |

The heuristic dimension receives the highest weight (0.30) because empirical observation shows that COBOL-specific patterns (nested PERFORM VARYING, CICS command interleaving, implicit scope terminators) are stronger predictors of LLM conversion failure than generic complexity metrics.

### 3.2 Normalization

All four dimensions are normalized to a 0-100 scale using logarithmic compression:

```
score = 100 × log(1 + raw_value) / log(1 + reference_max)
```

Reference maxima are:
- Cyclomatic: 50
- Halstead: 5,000
- Heuristic: 200
- Anti-pattern: 200

The logarithmic curve ensures that the score is sensitive to differences in the low-to-mid range (where most programs cluster) while compressing extreme outliers. A program with CC=10 and one with CC=50 are meaningfully different; a program with CC=200 and one with CC=500 are both "extremely complex" and the distinction matters less for triage purposes.

### 3.3 CICS-DB2 Hybrid Penalty

Programs that contain both CICS commands and embedded SQL statements are disproportionately harder to convert because:
- CICS transaction management interacts with DB2 commit/rollback semantics
- The Java target must coordinate Spring transaction boundaries with CICS-equivalent middleware
- Error handling paths multiply (CICS ABEND × SQL SQLCODE × Java exceptions)

When both `cics_command_count > 0` and `sql_statement_count > 0`, the composite score is multiplied by 1.25 (capped at 100). This hybrid multiplier was introduced based on observed conversion failure rates where CICS-DB2 programs failed at roughly 1.25x the rate of programs with equivalent complexity but only one of the two technologies.

### 3.4 T-Shirt Sizing

The composite score maps to four business categories:

| Score Range | T-Shirt Size | Automation Level | Expected Success Rate | Team Assignment |
|-------------|-------------|-----------------|----------------------|-----------------|
| 0 – 30 | AUTOMATED | 100% | 95%+ | Autonomous pipeline |
| 31 – 50 | STANDARD | 80% | 85% | Standard conversion team |
| 51 – 85 | COMPLEX | 50% | 70% | Senior engineers + LLM tuning |
| 86 – 100 | CRITICAL_RISK | 20% | 40% | Specialist architects + manual coding |

These thresholds are initial calibration points. The Equivalic Validation Framework (Section 7) provides the mechanism to empirically tune them against actual conversion outcomes.

### 3.5 Effort Estimation

Effort is estimated using a complexity-adjusted formula:

```
base_days = (LOC / 1000) × 1.0
multiplier = 1.0 + (equivalic_score / 100) × 4
adjusted_days = base_days × multiplier
person_weeks = adjusted_days / 5
```

A 5,000-LOC program with an Equivalic score of 30 (AUTOMATED) gets: `base=5, multiplier=2.2, adjusted=11 days ≈ 2.2 weeks`. The same program with a score of 85 (COMPLEX) gets: `base=5, multiplier=4.4, adjusted=22 days ≈ 4.4 weeks`. This 2x difference reflects the reality that complex programs require more prompt engineering iterations, manual review, and auto-healing loops.

---

## 4. Anti-Pattern Detection

### 4.1 The 13 Anti-Patterns

The engine detects 13 COBOL anti-patterns during primitive extraction, each with a per-occurrence penalty weight:

| Anti-Pattern | Penalty | Risk | Why It Matters |
|-------------|---------|------|---------------|
| ALTER statement | 50 | CRITICAL | Runtime GOTO modification — completely breaks LLM context window |
| GO TO DEPENDING | 30 | CRITICAL | Computed GOTO — unpredictable control flow that has no Java equivalent |
| Self-modifying code | 25 | CRITICAL | Code that modifies its own instructions at runtime |
| Nested REDEFINES | 20 | HIGH | Deep redefinition chains confuse type system mapping |
| Unstructured flow | 20 | HIGH | Heavy GO TO usage creating spaghetti control flow |
| Dynamic CALL | 15 | HIGH | Runtime program name resolution — cannot resolve at parse time |
| Obsolete syntax | 15 | HIGH | Legacy COBOL features (REMARKS, NOTE) with no Java equivalent |
| Complex PERFORM VARYING | 12 | MEDIUM | Multiple VARYING clauses creating complex nested loop logic |
| Missing END-IF | 10 | MEDIUM | Implicit scope — ambiguous block boundaries in conversion |
| Missing END-PERFORM | 10 | MEDIUM | Implicit scope terminator |
| Missing END-EVALUATE | 10 | MEDIUM | Implicit scope terminator |
| Deep nesting | 8 | MEDIUM | Structures nested beyond 4 levels — high cognitive load |
| Inline PERFORM | 5 | MEDIUM | PERFORM INLINE blocks — harder to extract into methods |

The penalty weights reflect empirical severity: an ALTER statement (penalty 50) is roughly 10x more damaging to conversion success than an inline PERFORM (penalty 5). A single ALTER in a program can cause the LLM to produce completely incorrect control flow, while an inline PERFORM is merely inconvenient.

### 4.2 Penalty Aggregation

The total anti-pattern penalty is the sum of (count × penalty) across all detected patterns. This raw total is then log-normalized against a reference maximum of 200 to produce the normalized anti-pattern component of the Equivalic score.

A program with 2 ALTER statements and 3 GO TO DEPENDING occurrences would have: `(2 × 50) + (3 × 30) = 190`, which normalizes to approximately 98.7 out of 100 — nearly maxing out the anti-pattern dimension alone.

---

## 5. Portfolio-Level Risk Dimensions

### 5.1 Dependency Health

The dependency health module reads the project dependency graph and computes:

- **Node count and edge count**: Basic graph size metrics
- **Node criticality**: Each node receives a criticality score based on:
  - In-degree (how many other programs call it)
  - Execution environment weight (CICS = 1.5x, batch = 1.0x)
  - Node type weight (MAIN/DRIVER = 1.5x, UTILITY/COPYBOOK = 0.5x)
  - Formula: `score = (1 + in_degree) × env_weight × type_weight`
- **Weighted circular dependencies**: Each circular dependency cycle is annotated with the maximum criticality score of any node in the cycle, then sorted by severity. A circular dependency involving two utility copybooks is less urgent than one involving a CICS transaction handler with 15 callers.
- **Semantic validation**: Copybook consistency checks and CALL-LINKAGE matching from the dependency graph's validation pass.

### 5.2 Classification Summary

The classification summary extracts distribution counts from the classification report across three dimensions:
- **Execution environment**: Batch, CICS, IMS, mixed
- **Data access pattern**: DB2, VSAM, flat file, mixed
- **Functional role**: Transaction handler, batch processor, utility, report generator

These distributions are rendered as pie charts and inform wave planning — a portfolio that is 80% batch/VSAM has a very different migration profile than one that is 60% CICS/DB2.

### 5.3 Migration Roadmap

The migration roadmap divides the portfolio into three phases with estimated duration, program count, effort percentage, and risk level. This provides a high-level timeline for stakeholder communication.

### 5.4 Wave Planning

Wave planning uses the Equivalic T-shirt sizes to assign programs to four conversion waves:

| Wave | T-Shirt | Strategy |
|------|---------|----------|
| Wave 1: Automated | AUTOMATED | Full automation, no human review |
| Wave 2: Standard | STANDARD | Automated with QA gates |
| Wave 3: Complex | COMPLEX | Senior engineer oversight, custom prompts |
| Wave 4: Critical Risk | CRITICAL_RISK | Architect review, possible manual rewrite |

Each wave includes aggregate statistics: program count, total LOC, total effort weeks, and automation percentage. The recommended conversion sequence starts with Wave 1 (quick wins that build confidence and validate the pipeline) and progresses to Wave 4.

---

## 6. Risk Mitigation Metrics

The risk overview surfaces six key indicators:

1. **Quality Score** (0-100): Composite modernization readiness score
2. **Dead Code %**: Percentage of programs identified as unreachable — these can be excluded from migration scope entirely
3. **Missing Dependencies**: Count of programs referenced but not found in the repository — these represent integration risks
4. **High Complexity Count**: Number of programs classified as HIGH complexity — the primary conversion risk pool
5. **CICS Programs**: Count of online transaction programs — these require specialized middleware mapping
6. **Empty Files / Orphaned Paragraphs**: Code quality indicators that affect conversion reliability

Each metric card in the dashboard is interactive: clicking "High Complexity: 12" filters the per-program table to show only those 12 programs, enabling immediate drill-down from portfolio-level indicators to program-level detail.

---

## 7. Equivalic Validation Framework

### 7.1 The Calibration Problem

The Equivalic Score weights (CC: 0.25, Halstead: 0.20, Heuristic: 0.30, Anti-Pattern: 0.25) are initial estimates based on domain expertise. The question is: do these weights actually predict conversion success?

The Validation Framework provides three mechanisms to answer this:

### 7.2 Phase 1: Correlation Check

Before tuning weights, verify that the input metrics are measuring different things. If cyclomatic complexity and heuristic complexity are highly correlated (r > 0.7), one of them is redundant and its weight is wasted. The framework exports raw metrics to CSV for correlation matrix analysis.

### 7.3 Phase 3: A/B Testing

Four weight variants are defined, each with a hypothesis:

| Variant | CC | Halstead | Heuristic | Anti-Pattern | Hypothesis |
|---------|-----|----------|-----------|-------------|-----------|
| A: CC Heavy | 0.40 | 0.15 | 0.20 | 0.25 | Branching confuses LLM most |
| B: Heuristic Heavy | 0.20 | 0.15 | 0.40 | 0.25 | COBOL patterns are the real killers |
| C: Balanced (current) | 0.25 | 0.20 | 0.30 | 0.25 | All three dimensions matter equally |
| D: AP Heavy | 0.15 | 0.15 | 0.25 | 0.45 | Anti-patterns are 80% of the problem |

The validation workflow is:
1. Select 50 representative programs across all T-shirt sizes
2. Run each through the conversion pipeline
3. Record: actual outcome (SUCCESS/SYNTAX_ERROR/COMPILATION_FAILURE/TIMEOUT), tokens consumed, healing loops triggered
4. Score each variant's prediction accuracy
5. Deploy the highest-scoring variant's weights to production

The ranking score combines: `accuracy × 0.4 + token_efficiency × 0.3 + failure_prediction × 0.3`.

### 7.4 Dashboard Exposure

The Validation Framework is surfaced in the dashboard with:
- Current production weights displayed as percentage bars
- All four A/B variants with their hypotheses and weight distributions
- The currently active variant highlighted
- A per-program score breakdown table showing each metric's normalized contribution, the maintainability index, and the hybrid multiplier

This transparency allows migration architects to understand exactly why a program received its score and to identify which metric dimension is driving the risk.

---

## 8. Assessment Trending

### 8.1 Persistence

Each time the risk assessment is generated, a snapshot is persisted to `analysis/risk_assessment_history/assessment_YYYYMMDD_HHMMSS.json`. Snapshots are throttled to at most one per hour to prevent filesystem bloat during rapid iteration.

Each snapshot captures: quality score, risk level, readiness status, total programs, high complexity count, circular dependency count, dead code percentage, missing dependencies, and wave statistics.

### 8.2 Visualization

The trending section renders a dual-axis line chart:
- Left axis: Quality Score (0-100) as a filled area
- Right axis: High Complexity count and Circular Dependencies count as dashed lines

A comparison card shows the delta between the latest and previous assessments for four key metrics, with green/red indicators showing improvement or regression.

This enables teams to track whether their remediation efforts (refactoring complex programs, resolving circular dependencies, removing dead code) are actually improving the portfolio's migration readiness over time.

---

## 9. Data Export

The dashboard provides CSV export for two key datasets:

1. **Per-Program Metrics**: Program name, LOC, cyclomatic complexity, Equivalic score, T-shirt size, complexity level, execution environment, data access pattern, SQL count, file operations, dependency count. This is the primary dataset for migration planning spreadsheets.

2. **Score Breakdown**: Program name, Equivalic score, T-shirt size, normalized cyclomatic/Halstead/heuristic components, anti-pattern penalty, maintainability index, and hybrid indicator. This is the dataset for scoring model analysis and A/B test evaluation.

Both exports respect active filters — if the user has drilled down to "High Complexity Programs," the CSV contains only those programs.

---

## 10. Conversion Risk Profile

Each program receives a detailed conversion risk profile containing:

- **Risk level**: LOW / MEDIUM / HIGH / CRITICAL
- **Estimated token multiplier**: How many times the base token budget this program is expected to consume (1.0x to 5.0x)
- **Compilation failure probability**: Estimated likelihood of first-pass compilation failure (0.0 to 0.5)
- **Syntax error probability**: Estimated likelihood of syntax errors in generated code (0.0 to 0.3)
- **Anti-pattern severity**: LOW / MEDIUM / HIGH / CRITICAL based on total penalty
- **Actionable recommendation**: A specific next-step recommendation ranging from "Send to automated pipeline immediately" to "Recommend manual rewrite — LLM conversion likely to fail"

These risk profiles feed directly into the wave planning algorithm and provide the justification for team assignment decisions.

---

## 11. Limitations and Future Work

### 11.1 Current Limitations

1. **Weights are not yet empirically validated**: The A/B testing framework exists but has not been run against actual conversion outcomes. The current weights are expert estimates.

2. **No runtime behavior analysis**: The engine analyzes static code properties only. Programs with complex runtime behavior (dynamic CALLs, ALTER-based flow modification) may be more or less risky than their static score suggests.

3. **Effort estimation is linear**: The effort formula assumes a linear relationship between LOC and base effort. In practice, very large programs (>20,000 LOC) may have superlinear effort due to integration complexity.

4. **Single-portfolio scope**: The engine assesses one project at a time. Cross-project dependencies (shared copybooks, common subroutine libraries) are not yet factored into the risk model.

### 11.2 Future Work

1. **Empirical weight calibration**: Run the A/B test protocol against 50+ programs with actual conversion outcomes to validate or adjust the weight distribution.

2. **Predictive token budgeting**: Correlate Equivalic scores with actual token consumption to build a regression model for accurate cost forecasting.

3. **Cross-portfolio dependency analysis**: Extend the dependency health module to handle shared copybook libraries and common subroutine pools across multiple projects.

4. **Automated remediation suggestions**: For programs in the COMPLEX and CRITICAL_RISK categories, generate specific refactoring recommendations (e.g., "Split this 8,000-line program at paragraph X into two programs to reduce CC from 45 to 22").

---

## 12. Conclusion

The Risk Assessment Engine transforms mainframe migration from a qualitative guessing game into a quantitative, data-driven process. By combining four orthogonal complexity dimensions into a single Equivalic Score, weighting for COBOL-specific anti-patterns and CICS-DB2 hybrid complexity, and aggregating across portfolio-level dimensions (dependency health, classification, wave planning, trending), the engine provides migration teams with the information they need to allocate resources effectively, sequence work optimally, and track progress over time.

The three-layer architecture (Primitives → Derived Metrics → Business Scores) ensures that the scoring model is transparent, reproducible, and tunable. The Validation Framework provides the mechanism to ground the model in empirical conversion data, closing the loop between predicted risk and actual outcomes.

---

*Engine Version: 1.0*
*Scoring Pipeline: ComplexityPrimitives → ComplexityAnalyzer → EquivicComplexityScore*
*Orchestration: RiskAssessmentService → ProjectDnaService*
*Frontend: Vanilla HTML/CSS/JS + Chart.js*
*Backend: Python FastAPI*
