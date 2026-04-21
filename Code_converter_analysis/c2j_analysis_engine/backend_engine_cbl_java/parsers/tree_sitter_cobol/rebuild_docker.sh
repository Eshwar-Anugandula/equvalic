#!/bin/bash
# Rebuild Docker image without cache to fix Debian Buster EOL issue

# Get the script directory (where Dockerfile is located)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Change to the script directory
cd "$SCRIPT_DIR"

echo "Rebuilding tree-sitter-cobol-parser Docker image without cache..."
echo "Working directory: $SCRIPT_DIR"
echo "This will fix the Debian Buster repository 404 errors"
echo ""

# Verify Dockerfile exists
if [ ! -f "Dockerfile" ]; then
    echo "ERROR: Dockerfile not found in $SCRIPT_DIR"
    exit 1
fi

echo "Found Dockerfile, starting build..."
echo ""

docker build --no-cache -t tree-sitter-cobol-parser .

if [ $? -eq 0 ]; then
    echo "✓ Docker image built successfully!"
    echo ""
    echo "Verify with:"
    echo "  docker images tree-sitter-cobol-parser"
    echo ""
    echo "Test with:"
    echo "  docker run --rm tree-sitter-cobol-parser --help"
else
    echo "✗ Docker build failed. Check the error messages above."
    exit 1
fi

