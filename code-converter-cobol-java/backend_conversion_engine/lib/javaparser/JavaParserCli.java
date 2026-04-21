import com.github.javaparser.*;
import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.*;
import com.github.javaparser.ast.type.*;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.stream.*;

/**
 * Lightweight CLI wrapper around JavaParser.
 *
 * Commands:
 *   validate  <file>          – parse and report errors as JSON
 *   structure <file>          – extract class/method/field structure as JSON
 *   fix-braces <file>         – detect and fix unbalanced braces, write back
 *
 * All output is JSON on stdout.  Exit code 0 = success, 1 = usage error,
 * 2 = file not found, 3 = parse produced errors (JSON still emitted).
 */
public class JavaParserCli {

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: java JavaParserCli <command> <file>");
            System.err.println("Commands: validate, structure, fix-braces");
            System.exit(1);
        }

        String command = args[0];
        Path filePath = Paths.get(args[1]);

        if (!Files.exists(filePath)) {
            json("{ \"success\": false, \"error\": \"File not found: " + esc(filePath.toString()) + "\" }");
            System.exit(2);
        }

        String source = Files.readString(filePath, StandardCharsets.UTF_8);

        switch (command) {
            case "validate":  doValidate(source, filePath); break;
            case "structure": doStructure(source, filePath); break;
            case "fix-braces": doFixBraces(source, filePath); break;
            default:
                System.err.println("Unknown command: " + command);
                System.exit(1);
        }
    }

    // ── validate ──────────────────────────────────────────────────────────
    private static void doValidate(String source, Path filePath) {
        ParserConfiguration config = new ParserConfiguration();
        config.setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_17);
        JavaParser parser = new JavaParser(config);

        ParseResult<CompilationUnit> result = parser.parse(source);

        StringBuilder sb = new StringBuilder();
        sb.append("{ \"success\": ").append(result.isSuccessful());
        sb.append(", \"file\": \"").append(esc(filePath.toString())).append("\"");

        List<Problem> problems = result.getProblems();
        sb.append(", \"error_count\": ").append(problems.size());
        sb.append(", \"errors\": [");
        for (int i = 0; i < problems.size(); i++) {
            Problem p = problems.get(i);
            if (i > 0) sb.append(", ");
            sb.append("{ \"message\": \"").append(esc(p.getVerboseMessage())).append("\"");
            p.getLocation().ifPresent(loc -> {
                sb.append(", \"line\": ").append(loc.getBegin().getRange()
                        .map(r -> r.begin.line).orElse(-1));
                sb.append(", \"column\": ").append(loc.getBegin().getRange()
                        .map(r -> r.begin.column).orElse(-1));
            });
            sb.append(" }");
        }
        sb.append("] }");

        json(sb.toString());
        System.exit(result.isSuccessful() ? 0 : 3);
    }

    // ── structure ─────────────────────────────────────────────────────────
    private static void doStructure(String source, Path filePath) {
        ParserConfiguration config = new ParserConfiguration();
        config.setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_17);
        JavaParser parser = new JavaParser(config);

        ParseResult<CompilationUnit> result = parser.parse(source);
        if (!result.isSuccessful() || result.getResult().isEmpty()) {
            doValidate(source, filePath);   // fall back to error report
            return;
        }

        CompilationUnit cu = result.getResult().get();
        StringBuilder sb = new StringBuilder();
        sb.append("{ \"success\": true");
        sb.append(", \"file\": \"").append(esc(filePath.toString())).append("\"");

        // Package
        cu.getPackageDeclaration().ifPresent(pkg ->
                sb.append(", \"package\": \"").append(esc(pkg.getNameAsString())).append("\""));

        // Imports
        sb.append(", \"imports\": [");
        List<ImportDeclaration> imports = cu.getImports();
        for (int i = 0; i < imports.size(); i++) {
            if (i > 0) sb.append(", ");
            sb.append("\"").append(esc(imports.get(i).getNameAsString())).append("\"");
        }
        sb.append("]");

        // Classes
        sb.append(", \"classes\": [");
        List<TypeDeclaration<?>> types = cu.getTypes();
        for (int t = 0; t < types.size(); t++) {
            if (t > 0) sb.append(", ");
            TypeDeclaration<?> td = types.get(t);
            sb.append("{ \"name\": \"").append(esc(td.getNameAsString())).append("\"");
            sb.append(", \"is_interface\": ").append(td instanceof ClassOrInterfaceDeclaration
                    && ((ClassOrInterfaceDeclaration) td).isInterface());

            // Fields
            sb.append(", \"fields\": [");
            List<FieldDeclaration> fields = td.getFields();
            for (int f = 0; f < fields.size(); f++) {
                if (f > 0) sb.append(", ");
                FieldDeclaration fd = fields.get(f);
                VariableDeclarator vd = fd.getVariable(0);
                sb.append("{ \"name\": \"").append(esc(vd.getNameAsString())).append("\"");
                sb.append(", \"type\": \"").append(esc(vd.getTypeAsString())).append("\"");
                sb.append(", \"line\": ").append(fd.getBegin().map(p -> p.line).orElse(-1));
                sb.append(" }");
            }
            sb.append("]");

            // Methods
            sb.append(", \"methods\": [");
            List<MethodDeclaration> methods = td.getMethods();
            for (int m = 0; m < methods.size(); m++) {
                if (m > 0) sb.append(", ");
                MethodDeclaration md = methods.get(m);
                sb.append("{ \"name\": \"").append(esc(md.getNameAsString())).append("\"");
                sb.append(", \"return_type\": \"").append(esc(md.getTypeAsString())).append("\"");
                sb.append(", \"line\": ").append(md.getBegin().map(p -> p.line).orElse(-1));
                sb.append(", \"end_line\": ").append(md.getEnd().map(p -> p.line).orElse(-1));
                sb.append(", \"params\": [");
                var params = md.getParameters();
                for (int pi = 0; pi < params.size(); pi++) {
                    if (pi > 0) sb.append(", ");
                    var param = params.get(pi);
                    sb.append("\"").append(esc(param.getTypeAsString()))
                            .append(" ").append(esc(param.getNameAsString())).append("\"");
                }
                sb.append("]");
                sb.append(" }");
            }
            sb.append("]");

            sb.append(" }");
        }
        sb.append("]");

        sb.append(" }");
        json(sb.toString());
    }

    // ── fix-braces ────────────────────────────────────────────────────────
    private static void doFixBraces(String source, Path filePath) throws IOException {
        ParserConfiguration config = new ParserConfiguration();
        config.setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_17);
        JavaParser parser = new JavaParser(config);

        ParseResult<CompilationUnit> result = parser.parse(source);
        if (result.isSuccessful()) {
            json("{ \"success\": true, \"modified\": false, \"message\": \"No errors found\" }");
            System.exit(0);
            return;
        }

        // Try incremental brace fixes: append closing braces and re-parse
        String fixed = source;
        int maxAttempts = 5;
        boolean wasFixed = false;

        for (int attempt = 0; attempt < maxAttempts; attempt++) {
            // Count braces outside strings/comments (simple heuristic)
            int depth = braceDepth(fixed);
            if (depth <= 0) break;

            // Append missing closing braces
            StringBuilder sb = new StringBuilder(fixed.stripTrailing());
            sb.append("\n");
            for (int i = 0; i < depth; i++) {
                sb.append("}\n");
            }
            fixed = sb.toString();

            ParseResult<CompilationUnit> retry = parser.parse(fixed);
            if (retry.isSuccessful()) {
                wasFixed = true;
                break;
            }
        }

        if (wasFixed) {
            Files.writeString(filePath, fixed, StandardCharsets.UTF_8);
            json("{ \"success\": true, \"modified\": true, \"message\": \"Fixed unbalanced braces\" }");
            System.exit(0);
        } else {
            // Report remaining errors
            ParseResult<CompilationUnit> finalResult = parser.parse(fixed);
            StringBuilder sb = new StringBuilder();
            sb.append("{ \"success\": false, \"modified\": false");
            sb.append(", \"error_count\": ").append(finalResult.getProblems().size());
            sb.append(", \"errors\": [");
            List<Problem> problems = finalResult.getProblems();
            for (int i = 0; i < problems.size(); i++) {
                if (i > 0) sb.append(", ");
                sb.append("\"").append(esc(problems.get(i).getVerboseMessage())).append("\"");
            }
            sb.append("] }");
            json(sb.toString());
            System.exit(3);
        }
    }

    private static int braceDepth(String source) {
        int depth = 0;
        boolean inString = false;
        boolean inChar = false;
        boolean inLineComment = false;
        boolean inBlockComment = false;
        boolean escape = false;

        for (int i = 0; i < source.length(); i++) {
            char c = source.charAt(i);
            char next = (i + 1 < source.length()) ? source.charAt(i + 1) : 0;

            if (escape) { escape = false; continue; }
            if (c == '\\' && (inString || inChar)) { escape = true; continue; }

            if (inLineComment) {
                if (c == '\n') inLineComment = false;
                continue;
            }
            if (inBlockComment) {
                if (c == '*' && next == '/') { inBlockComment = false; i++; }
                continue;
            }
            if (inString) {
                if (c == '"') inString = false;
                continue;
            }
            if (inChar) {
                if (c == '\'') inChar = false;
                continue;
            }

            if (c == '/' && next == '/') { inLineComment = true; i++; continue; }
            if (c == '/' && next == '*') { inBlockComment = true; i++; continue; }
            if (c == '"') { inString = true; continue; }
            if (c == '\'') { inChar = true; continue; }

            if (c == '{') depth++;
            else if (c == '}') depth--;
        }
        return depth;
    }

    // ── helpers ───────────────────────────────────────────────────────────
    private static void json(String s) {
        System.out.println(s);
    }

    private static String esc(String s) {
        if (s == null) return "";
        return s.replace("\\", "\\\\").replace("\"", "\\\"")
                .replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t");
    }
}
