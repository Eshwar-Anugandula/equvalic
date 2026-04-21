import fs from "node:fs/promises";
import path from "node:path";
import { FileBlob, PresentationFile } from "@oai/artifact-tool";

const inputPath = "C:\\Users\\esdep\\Downloads\\equivalic_pitch.pptx";
const outDir = "C:\\c2j_new_platform_rajesh-main6\\tmp\\slides\\equivalic_pitch_update\\outputs";
const outPath = path.join(outDir, "equivalic_pitch_updated.pptx");
const verificationPath = path.join(outDir, "verification.json");

const replacements = [
  {
    slide: 1,
    oldText:
      "A platform for converting mainframe COBOL to production-grade Java —\nwith engineering discipline, not prompt-and-pray.",
    newText:
      "A platform for converting mainframe COBOL to production-grade Java \u2014\nwith deterministic guardrails, benchmark-backed proof, and validated coverage across JCL, CICS, and SQL-driven flows.",
  },
  {
    slide: 3,
    oldText: "Five engines. One pipeline. One audit trail from legacy line to production service.",
    newText:
      "Five engines. One pipeline. Proven conversion today \u2014 and a roadmap to full-lifecycle modernization.",
  },
  {
    slide: 3,
    oldText: "Property-based tests, semantic equivalence validation, regression harness across releases.",
    newText:
      "JUnit smoke generation, semantic equivalence validation, and benchmark-backed Maven test execution.",
  },
  { slide: 3, oldText: "ROADMAP", newText: "LIVE", occurrence: 1 },
  { slide: 3, oldText: "ROADMAP", newText: "IN BUILD", occurrence: 1 },
  { slide: 3, oldText: "ROADMAP", newText: "IN BUILD", occurrence: 1 },
  {
    slide: 3,
    oldText: "Most vendors sell you the conversion step alone. Your team still owns testing, refactoring, and traceability. We don't.",
    newText:
      "Most vendors stop at code generation. We're proving conversion first, then layering testing, refactoring, and traceability into one governed platform.",
  },
  {
    slide: 4,
    oldText: "Three layers of engineering that competitors don't have — and can't bolt on.",
    newText: "Engineering depth plus real execution proof across code, job control, and data access.",
  },
  {
    slide: 4,
    oldText: "Type coercion matrix",
    newText: "SQL-driven JPA mappings",
  },
  {
    slide: 4,
    oldText: "12-way deterministic type conversion (Integer ↔ String ↔ Long ↔ BigDecimal) wraps every LLM output.",
    newText:
      "PK-aware repository derivation, nullable handling, pessimistic locking, and bulk-update telemetry make embedded SQL conversion deterministic instead of heuristic.",
  },
  {
    slide: 4,
    oldText: "Symbol-resolution gate",
    newText: "JCL parser with resilient + grammar paths",
  },
  {
    slide: 4,
    oldText: "Every method, field, and variable in generated Java is validated against the catalog. Hallucinated setters are neutralized at post-processing.",
    newText:
      "Regex recovery plus Lark-based parsing support symbolic resolution, PROC expansion, and real-world JCL structure instead of brittle text scraping.",
  },
  {
    slide: 4,
    oldText: "Intra-run learning cache",
    newText: "CICS TS/TD queue support",
  },
  {
    slide: 4,
    oldText: "Failure fingerprints from paragraph N inform paragraph N+1 — within the same run.",
    newText:
      "Six queue command types modeled in IR, generated to CicsQueueService, fixed in Gate C, and covered by end-to-end tests.",
  },
  {
    slide: 4,
    oldText: "Cross-run feedback persistence",
    newText: "Benchmark-backed proof",
  },
  {
    slide: 4,
    oldText: "Gate D compile errors from last run become Gate B prompt hints in the next run. The platform gets smarter on every customer.",
    newText:
      "Short smoke packs, cross-module packs, SQL/JPA slices, and a representative multi-program benchmark now run compile + test green.",
  },
  {
    slide: 6,
    oldText: "Where we sit in the market",
    newText: "Where we sit in the market today",
  },
  {
    slide: 6,
    oldText: "Four categories of modernization vendor. Each with different strengths — and gaps.",
    newText:
      "Enterprise-grade conversion engine for validated COBOL, JCL, CICS, and SQL/JPA scope \u2014 with a clear path to full-lifecycle leadership.",
  },
  {
    slide: 6,
    oldText: "Five-engine lifecycle platform",
    newText: "Enterprise-grade challenger",
  },
  {
    slide: 6,
    oldText:
      "Five-gate pipeline\nDeterministic guardrails\nSelf-learning loop\nCompile-clean first pass\nFull audit trail",
    newText:
      "Five-gate pipeline\nDeterministic guardrails\nJCL, CICS, and SQL/JPA coverage\nBenchmark-backed compile + test proof\nTesting engine live",
  },
  {
    slide: 6,
    oldText: "Narrow coverage, weak on CICS/JCL, no testing/refactoring story",
    newText: "Narrow coverage, shallow JCL/CICS depth, limited SQL/JPA fidelity, no testing/refactoring story",
  },
  {
    slide: 6,
    oldText: "We're not trying to out-scale IBM or out-staff Accenture. We win on engineering discipline and lifecycle coverage.",
    newText:
      "We don't have to out-scale IBM or out-staff Accenture. We win on engineering discipline, validated execution, and broad modernization coverage.",
  },
  {
    slide: 7,
    oldText: "Every LLM call is wrapped in a deterministic validator. Five quality gates, each enforcing specific invariants.",
    newText:
      "Every LLM call is wrapped in deterministic validators. Five gates now backed by green smoke packs, cross-module tests, JCL/CICS/SQL slices, and a representative benchmark.",
  },
  {
    slide: 7,
    oldText: "Test scaffolding + semantic equivalence checks",
    newText: "JUnit smoke tests + semantic equivalence + Maven test execution",
  },
  {
    slide: 7,
    oldText: "Repository method overload correctness (findById vs findByBusinessKey)",
    newText: "SQL-driven repository derivation, PK-aware lookups, and @Lock inference",
  },
  {
    slide: 7,
    oldText:
      "This is why output compiles on the first pass — and why the same pattern carries to Testing, Refactoring, and Observability.",
    newText:
      "This is why output compiles, tests, and scales from plain COBOL flows into enterprise JCL, CICS, and SQL-heavy programs.",
  },
  {
    slide: 8,
    oldText: "What this delivers for your program",
    newText: "What this now delivers",
  },
  {
    slide: 8,
    oldText: "No hero percentages. Architectural outcomes you can verify on your own codebase.",
    newText:
      "No hero percentages. Evidence-backed outcomes validated on code, tests, and representative benchmark runs.",
  },
  {
    slide: 8,
    oldText: "Compile-clean first pass",
    newText: "Benchmark-backed compile + test success",
  },
  {
    slide: 8,
    oldText:
      "Not \"mostly compiles after fixups.\" Deterministic fixers plus LLM healing guarantee compilation before your reviewers start reading.",
    newText:
      "Representative multi-program benchmark completed with Maven compile green and generated tests passing.",
  },
  {
    slide: 8,
    oldText: "Idiomatic Spring Boot, not Java-shaped COBOL",
    newText: "Spring Boot + SQL modernization, not Java-shaped COBOL",
  },
  {
    slide: 8,
    oldText:
      "JPA entities from DDL. Proper DTOs. @Transactional service layer. Modern patterns your team actually wants to own and extend.",
    newText:
      "SQL-driven JPA mappings, composite-PK-aware derivation, @Lock inference, DTOs, and @Transactional service layers produce code teams can own.",
  },
  {
    slide: 8,
    oldText: "Full audit trail, conversion to compliance",
    newText: "Governed path to auditability",
  },
  {
    slide: 8,
    oldText:
      "Every Java line traces back to its COBOL line. Every conversion decision is logged. Ready for SOX, HIPAA, PCI reviewers.",
    newText:
      "Traceability is still being completed, but conversion decisions, compile/heal outcomes, validation evidence, and SQL complexity inventory are already captured.",
  },
  {
    slide: 9,
    oldText: "The window for engineered modernization is now.",
    newText: "The window for engineered modernization is now â€” and we now have proof, not just architecture.",
  },
  {
    slide: 9,
    oldText: "LLMs are capable enough to automate, but not trustworthy enough unassisted.",
    newText:
      "LLMs are capable enough to automate, but only trustworthy when wrapped in deterministic control systems.",
  },
  {
    slide: 9,
    oldText: "Our deterministic-guardrail architecture is what makes them trustworthy in production.",
    newText: "That is what turns conversion from a demo into an enterprise-grade engine.",
  },
  {
    slide: 9,
    oldText: "You're not buying a conversion tool — you're buying a lifecycle platform.",
    newText:
      "You're not buying a prompt wrapper â€” you're buying a governed COBOL, JCL, CICS, and SQL modernization platform.",
  },
  {
    slide: 9,
    oldText: "Analyze. Convert. Test. Refactor. Observe. One pipeline. One audit trail.",
    newText: "Analyze. Convert. Test. Refactor. Trace. One pipeline. One control plane.",
  },
  {
    slide: 9,
    oldText: "The platform gets smarter on every program it converts.",
    newText: "The platform gets stronger with every benchmark, corpus, and defect pattern it absorbs.",
  },
  {
    slide: 9,
    oldText:
      "Intra-run learning + cross-run feedback mean your second program converts better than your first.",
    newText:
      "Intra-run learning, cross-run feedback, JCL parsing, and CICS-aware fixers mean later programs convert cleaner than earlier ones.",
  },
  {
    slide: 9,
    oldText: "See compile-clean Java output inside one week.",
    newText: "See benchmark-backed compile + test output on a representative COBOL/JCL flow inside one week.",
  },
];

function getTextValue(shape) {
  return shape?.text?.value ?? shape?.text?.toString?.() ?? "";
}

function setShapeText(shape, oldText, newText) {
  if (oldText.includes("\n") || newText.includes("\n")) {
    shape.text = newText;
    return;
  }
  if (shape?.text && typeof shape.text.replace === "function") {
    shape.text.replace(oldText, newText);
    return;
  }
  shape.text = newText;
}

const blob = await FileBlob.load(inputPath);
const presentation = await PresentationFile.importPptx(blob);

const applied = [];
const missing = [];

for (const replacement of replacements) {
  const slide = presentation.slides.getItem(replacement.slide - 1);
  if (!slide?.shapes?.items) {
    missing.push({ ...replacement, reason: "slide_missing" });
    continue;
  }

  let matched = false;
  let localCount = 0;
  const targetOccurrence = replacement.occurrence ?? 1;

  for (const shape of slide.shapes.items) {
    const current = getTextValue(shape);
    if (current !== replacement.oldText) {
      continue;
    }
    localCount += 1;
    if (localCount !== targetOccurrence) {
      continue;
    }
    setShapeText(shape, replacement.oldText, replacement.newText);
    matched = true;
    applied.push({
      slide: replacement.slide,
      from: replacement.oldText,
      to: replacement.newText,
    });
    break;
  }

  if (!matched) {
    missing.push({
      ...replacement,
      reason: "text_not_found",
    });
  }
}

await fs.mkdir(outDir, { recursive: true });
const exported = await PresentationFile.exportPptx(presentation);
await exported.save(outPath);
await fs.writeFile(
  verificationPath,
  JSON.stringify(
    {
      inputPath,
      outPath,
      appliedCount: applied.length,
      missingCount: missing.length,
      applied,
      missing,
    },
    null,
    2,
  ),
  "utf8",
);

console.log(JSON.stringify({ outPath, appliedCount: applied.length, missingCount: missing.length }, null, 2));
