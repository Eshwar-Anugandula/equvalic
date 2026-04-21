FROM python:3.12-slim

# Install build prerequisites for compiling the Tree-sitter COBOL grammar
# Note: Using python:3.12-slim (Debian Bookworm) which has active repositories
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        git \
        ca-certificates \
        nodejs \
        npm \
    && rm -rf /var/lib/apt/lists/* \
    && update-ca-certificates

# Install Tree-sitter CLI to regenerate parser from modified grammar
RUN npm install -g tree-sitter-cli

WORKDIR /app

# Copy the local COBOL grammar (allows us to modify it!)
COPY grammar-source tree-sitter-cobol
COPY Cobol_parser_tree_sitter.py .
RUN pip install --no-cache-dir tree_sitter==0.20.4

# Regenerate parser from modified grammar.js
WORKDIR /app/tree-sitter-cobol
RUN tree-sitter generate
WORKDIR /app

# Build the shared library at image build time so runtime containers just parse
RUN python - <<'PY'
from tree_sitter import Language
from pathlib import Path
lang_path = Path('build/cobol.so')
lang_path.parent.mkdir(parents=True, exist_ok=True)
Language.build_library(str(lang_path), ['tree-sitter-cobol'])
PY

# Default COBOL source location can be overridden via -e COBOL_SOURCE=/path
ENV COBOL_SOURCE=/data/input.cob

# Use ENTRYPOINT so arguments passed to docker run are appended to this command
ENTRYPOINT ["python", "Cobol_parser_tree_sitter.py"]
CMD []
