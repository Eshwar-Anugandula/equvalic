#!/bin/bash
set -e

echo "Setting up ANTLR COBOL parser..."

# Create directories
mkdir -p parsers/antlr/lib

# Download ANTLR tool and runtime
echo "Downloading ANTLR..."
if [ ! -f "parsers/antlr/lib/antlr-4.13.1-complete.jar" ]; then
    curl -L -o parsers/antlr/lib/antlr-4.13.1-complete.jar \
        https://www.antlr.org/download/antlr-4.13.1-complete.jar
    echo "✓ ANTLR complete JAR downloaded"
fi

# Clone COBOL85 grammar for ANTLR
echo "Downloading COBOL85 ANTLR grammar..."
if [ ! -d "parsers/antlr/cobol85-grammar" ]; then
    git clone https://github.com/uwol/proleap-cobol-parser parsers/antlr/cobol85-grammar
fi

echo ""
echo "✓ Setup complete!"
echo ""
echo "Next steps:"
echo "  1. Compile ANTLR grammar: bash scripts/compile_antlr_grammar.sh"
echo "  2. Test parsing: python tools/test_with_preprocessor.py"
