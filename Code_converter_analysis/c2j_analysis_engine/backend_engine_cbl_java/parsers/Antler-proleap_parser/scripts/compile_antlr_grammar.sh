#!/bin/bash
set -e

echo "Compiling ANTLR COBOL85 grammar..."

ANTLR_JAR="parsers/antlr/lib/antlr-4.13.1-complete.jar"
GRAMMAR_DIR="parsers/antlr/cobol85-grammar/src/main/antlr4/io/proleap/cobol"
OUTPUT_DIR="parsers/antlr/generated"

mkdir -p "$OUTPUT_DIR"

# Compile the grammar files directly
echo "Compiling Cobol85 grammar..."
java -jar "$ANTLR_JAR" -Dlanguage=Python3 -o "$OUTPUT_DIR" -visitor -no-listener \
    "$GRAMMAR_DIR/Cobol.g4" \
    "$GRAMMAR_DIR/CobolPreprocessor.g4"

echo "✓ ANTLR grammar compiled successfully"
echo "Generated files in: $OUTPUT_DIR"
ls -la "$OUTPUT_DIR"
