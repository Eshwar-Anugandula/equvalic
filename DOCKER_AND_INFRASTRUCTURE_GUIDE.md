# Docker & Infrastructure Guide — COBOL-to-Java Conversion Platform

**Date:** 2026-04-18  
**Platform:** macOS / Linux (Docker Desktop)  
**Python:** 3.11  
**Containers:** 2 (analysis-engine, conversion-engine)

---

## 1. Repository Structure

```
c2j_new_platform_rajesh/                    ← workspace root
├── .env                                     ← environment variables (secrets)
├── .env.example                             ← template for .env
├── .dockerignore                            ← files excluded from Docker build context
├── docker-compose.yml                       ← container orchestration
├── Dockerfile.analysis                      ← analysis engine image
├── Dockerfile.conversion                    ← conversion engine image
├── platform_config.json                     ← shared platform configuration
├── project_registry.json                    ← persistent project state (shared volume)
│
├── shared/                                  ← shared Python package (both engines)
│   ├── pyproject.toml
│   ├── __init__.py
│   ├── platform_config.py
│   ├── project_registry.py
│   ├── file_lock.py
│   ├── path_resolver.py
│   ├── artifact_validator.py
│   ├── wave_plan_contract.py
│   ├── layout_contract.py
│   ├── sql_table_inference.py
│   └── schemas/                             ← JSON schemas for artifact validation
│
├── ir-schema/                               ← IR schema package (both engines)
│   ├── pyproject.toml
│   └── ir_schema/
│       ├── models.py                        ← IRField, IRProgram, etc.
│       └── validators.py
│
├── Code_converter_analysis/                 ← ANALYSIS ENGINE source
│   └── c2j_analysis_engine/
│       ├── backend_engine_cbl_java/         ← Python backend (port 8000)
│       │   ├── main.py                      ← FastAPI entrypoint
│       │   ├── requirements.txt
│       │   └── api/routers/                 ← API endpoints
│       └── Frontend2/                       ← HTML/JS/CSS frontend
│           ├── index.html
│           ├── app.js
│           ├── api.js
│           ├── styles.css
│           ├── project-dna.html
│           ├── project-dna.js
│           ├── conversion-status.html
│           ├── risk-assessment.html
│           └── plan-conversion.html
│
├── code-converter-cobol-java/               ← CONVERSION ENGINE source
│   ├── backend_conversion_engine/           ← Python backend (port 8001)
│   │   ├── api/app.py                       ← FastAPI entrypoint
│   │   ├── requirements.txt
│   │   ├── config/
│   │   │   ├── generation_config.yaml
│   │   │   ├── type_mappings.json
│   │   │   └── framework_contract.yaml
│   │   ├── core/                            ← Gate B, C, D pipeline
│   │   │   ├── advanced_ir_models.py        ← CicsCommandType, CicsCommand, CicsIR
│   │   │   ├── cics_code_generator.py       ← Queue code generation patterns
│   │   │   ├── dialect/cics_plugin.py       ← Queue detection, IR enrichment, Gate D hints
│   │   │   └── gate_c/cics_fixers.py        ← Queue compilation error fixers
│   │   ├── generators/                      ← Service/entity generators
│   │   ├── templates/
│   │   │   └── config/
│   │   │       └── cics_queue_service.java.j2  ← Jinja2 template for CicsQueueService
│   │   ├── utils/                           ← TypeMapper, PromptBuilder, etc.
│   │   └── lib/javaparser/                  ← JavaParser JAR + CLI
│   └── frontend/                            ← Conversion engine static files
│
└── samples_for_testing/                     ← Test COBOL repositories
    └── Test-repos-navneeth/
        └── test3/
            ├── COBOL/
            ├── COPYBOOK/
            └── JCL/
```

---

## 2. Environment Variables (`.env`)

### Template (`.env.example`)

```dotenv
# =============================================================================
# COBOL-to-Java Conversion Platform — Environment Variables
# =============================================================================
# Copy this file to .env and fill in your values:
#   cp .env.example .env
#
# IMPORTANT: Never commit .env to version control.
# =============================================================================

# --- Parser Selection (Analysis Engine) ---
CONVERSION_PARSER_ACTIVE="antlr_proleap"  # Options: antlr_proleap, tree_sitter

# --- LLM API Keys ---
# Required: OpenAI API key (used by both engines)
OPENAI_API_KEY=your-openai-api-key-here

# --- AWS Bedrock (optional, for alternative LLM provider) ---
# AWS_ACCESS_KEY_ID=your-aws-access-key-id
# AWS_SECRET_ACCESS_KEY=your-aws-secret-access-key
# AWS_SESSION_TOKEN=
# AWS_DEFAULT_REGION=us-east-1

# --- Docker Compose Overrides (set automatically by docker-compose.yml) ---
# These are set in docker-compose.yml; uncomment only to override defaults:
# CONVERSION_ENGINE_BASE_URL=http://conversion-engine:8001
# CONVERSION_ENGINE_AUTO_START=false
```

### Setup

```bash
cp .env.example .env
# Edit .env and set your OPENAI_API_KEY
```

The `.env` file is loaded by both containers via `env_file: - .env` in docker-compose.yml. Both engines read `OPENAI_API_KEY` for LLM calls. The analysis engine also reads `CONVERSION_PARSER_ACTIVE` to select the COBOL parser (ANTLR ProLeap or tree-sitter).

---

## 3. Docker Compose (`docker-compose.yml`)

```yaml
services:
  conversion-engine:
    build:
      context: .
      dockerfile: Dockerfile.conversion
    ports:
      - "8001:8001"
    env_file:
      - .env
    environment:
      - PYTHONUNBUFFERED=1
      # Prefer local Maven (now installed in the image) over Docker-in-Docker
      - GATE_D_MAVEN_PREFERENCE=local
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
      - ${HOME}/.m2:/root/.m2:rw
      # Shared output: analysis engine writes here, conversion engine reads
      - shared-output:/workspace/Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/output:rw
      # Conversion engine's own output
      - conversion-output:/workspace/code-converter-cobol-java/backend_conversion_engine/output:rw
      - ./platform_config.json:/workspace/platform_config.json:ro
      - ./project_registry.json:/workspace/project_registry.json:rw
    networks:
      - c2j-network
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8001/health"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 30s

  analysis-engine:
    build:
      context: .
      dockerfile: Dockerfile.analysis
    ports:
      - "8000:8000"
    env_file:
      - .env
    environment:
      - PYTHONUNBUFFERED=1
      - CONVERSION_ENGINE_BASE_URL=http://conversion-engine:8001
      - CONVERSION_ENGINE_AUTO_START=false
      - ANALYSIS_ENGINE_BIND_HOST=0.0.0.0
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
      # Analysis engine output — same volume mounted in conversion-engine
      - shared-output:/workspace/Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/output:rw
      # Conversion engine output — analysis engine needs read access
      - conversion-output:/workspace/code-converter-cobol-java/backend_conversion_engine/output:ro
      - ./platform_config.json:/workspace/platform_config.json:ro
      - ./project_registry.json:/workspace/project_registry.json:rw
      # Live-reload frontend: bind mount so JS changes apply without rebuild
      - ./Code_converter_analysis/c2j_analysis_engine/Frontend2:/workspace/Code_converter_analysis/c2j_analysis_engine/Frontend2:ro
    depends_on:
      conversion-engine:
        condition: service_healthy
    networks:
      - c2j-network
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 30s

volumes:
  shared-output:
  conversion-output:

networks:
  c2j-network:
    driver: bridge
```

### Key Design Decisions

| Aspect | Decision | Why |
|--------|----------|-----|
| **Build context** | `.` (workspace root) | Both Dockerfiles need `shared/`, `ir-schema/`, and their own engine code |
| **Shared output volume** | `shared-output` mounted at same path in both containers | Analysis engine writes artifacts, conversion engine reads them |
| **Conversion output volume** | `conversion-output` mounted `:rw` in conversion, `:ro` in analysis | Analysis engine reads conversion reports but never writes |
| **Docker socket** | `/var/run/docker.sock` bind mount | Enables Docker-in-Docker for COBOL parsing (tree-sitter-cobol-parser image) and Maven compilation |
| **Maven cache** | `${HOME}/.m2:/root/.m2:rw` | Shares host Maven cache so Gate D doesn't re-download dependencies on every run |
| **Frontend live-reload** | Bind mount `Frontend2/` as `:ro` | JS/CSS changes apply without `docker-compose build` — just refresh the browser |
| **Health checks** | `curl -f http://localhost:{port}/health` every 10s | `analysis-engine` waits for `conversion-engine` to be healthy before starting (`depends_on: condition: service_healthy`) |
| **Project registry** | `./project_registry.json` bind mount `:rw` in both | Persistent project state survives container restarts; both engines read/write |
| **Platform config** | `./platform_config.json` bind mount `:ro` | Shared configuration (timeouts, retry settings) |
| **Startup order** | `analysis-engine` depends on `conversion-engine` | Analysis engine calls conversion engine's `/health` endpoint during startup |

---

## 4. Dockerfile: Conversion Engine (`Dockerfile.conversion`)

```dockerfile
# Dockerfile.conversion
FROM python:3.11-slim

WORKDIR /workspace

# 1. Install system dependencies
#    - Docker CLI: installed from official static binary for DinD
#    - build-essential: C compiler required by tree-sitter native extensions
#    - default-jdk + maven: local Maven compilation so Gate D validation works
#      without needing to pull the Maven Docker image at runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    default-jdk \
    maven \
    && rm -rf /var/lib/apt/lists/* \
    && ARCH="$(uname -m)" \
    && curl -fsSL "https://download.docker.com/linux/static/stable/${ARCH}/docker-27.5.1.tgz" \
       | tar xz --strip-components=1 -C /usr/local/bin docker/docker

# 2. Copy shared libraries
COPY shared/ /workspace/shared/
COPY ir-schema/ /workspace/ir-schema/

# 3. Copy requirements and install
COPY code-converter-cobol-java/backend_conversion_engine/requirements.txt /workspace/requirements.txt
RUN sed '/^-e /d' /workspace/requirements.txt > /workspace/requirements-docker.txt \
    && pip install --no-cache-dir -r /workspace/requirements-docker.txt \
    && pip install --no-cache-dir /workspace/shared /workspace/ir-schema

# 4. Copy application code
COPY code-converter-cobol-java/backend_conversion_engine/ \
     /workspace/code-converter-cobol-java/backend_conversion_engine/
COPY code-converter-cobol-java/frontend/ \
     /workspace/code-converter-cobol-java/frontend/

# 5. Copy platform config
COPY platform_config.json /workspace/platform_config.json

EXPOSE 8001

WORKDIR /workspace/code-converter-cobol-java/backend_conversion_engine

ENV PYTHONUNBUFFERED=1

CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8001"]
```

### Layer Caching Strategy

```
Layer 1: apt-get + JDK + Maven + Docker CLI     ← rarely changes, cached
Layer 2: shared/ + ir-schema/                    ← changes occasionally
Layer 3: requirements.txt → pip install          ← changes when deps change
Layer 4: application code                        ← changes most often
Layer 5: platform_config.json                    ← rarely changes
```

The `sed '/^-e /d'` command strips editable installs (`-e ../../shared`) from requirements.txt because Docker can't resolve relative editable paths. Instead, `shared/` and `ir-schema/` are installed as regular packages via `pip install /workspace/shared /workspace/ir-schema`.

### System Dependencies

| Package | Purpose |
|---------|---------|
| `default-jdk` | Java runtime for JavaParser JAR (Gate B AST parsing) and Maven compilation (Gate D) |
| `maven` | Local Maven compilation for Gate D healing loop — avoids Docker-in-Docker Maven |
| `build-essential` | C compiler for tree-sitter native extensions (`.so` compilation) |
| `curl` | Health check endpoint probing |
| `docker` CLI | Docker-in-Docker for COBOL parsing (tree-sitter-cobol-parser container) |

---

## 5. Dockerfile: Analysis Engine (`Dockerfile.analysis`)

```dockerfile
# Dockerfile.analysis
FROM python:3.11-slim

WORKDIR /workspace

# 1. Install system dependencies
#    - build-essential: C compiler required by tree-sitter native extensions
#    - Docker CLI: installed from official static binary for DinD via socket mount
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/* \
    && ARCH="$(uname -m)" \
    && curl -fsSL "https://download.docker.com/linux/static/stable/${ARCH}/docker-27.5.1.tgz" \
       | tar xz --strip-components=1 -C /usr/local/bin docker/docker

# 2. Copy shared libraries first (changes less often → cached layer)
COPY shared/ /workspace/shared/
COPY ir-schema/ /workspace/ir-schema/

# 3. Copy requirements and install dependencies
COPY Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/requirements.txt \
     /workspace/requirements.txt
RUN sed '/^-e /d' /workspace/requirements.txt > /workspace/requirements-docker.txt \
    && pip install --no-cache-dir -r /workspace/requirements-docker.txt \
    && pip install --no-cache-dir /workspace/shared /workspace/ir-schema

# 4. Copy application code (changes most often → last layer)
COPY Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/ \
     /workspace/Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/
COPY Code_converter_analysis/c2j_analysis_engine/Frontend2/ \
     /workspace/Code_converter_analysis/c2j_analysis_engine/Frontend2/

# 5. Copy platform config as default (overridden by bind mount at runtime)
COPY platform_config.json /workspace/platform_config.json

EXPOSE 8000

WORKDIR /workspace/Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java

ENV PYTHONUNBUFFERED=1

CMD ["python", "main.py"]
```

### Differences from Conversion Engine

| Aspect | Analysis Engine | Conversion Engine |
|--------|----------------|-------------------|
| **JDK/Maven** | Not installed | Installed (Gate D needs `mvn compile`) |
| **Entrypoint** | `python main.py` | `uvicorn api.app:app` |
| **Port** | 8000 | 8001 |
| **Frontend** | `Frontend2/` (main UI) | `frontend/` (conversion-specific) |
| **Image size** | ~500MB | ~1.2GB (JDK + Maven add ~700MB) |

---

## 6. Requirements Files

### Conversion Engine (`code-converter-cobol-java/backend_conversion_engine/requirements.txt`)

```
jinja2>=3.1.2
sqlglot>=23.0.0
# Java structural repair (syntax_validity_gate, AST sanitizer, Gate B structure checks)
# RC-4 fix: Pin upper bounds to avoid breaking API changes (0.22+ changed Language() signature)
tree-sitter>=0.21.0,<0.24.0
tree-sitter-java>=0.21.0,<0.24.0
pyyaml>=6.0
openai>=1.0.0
pathlib>=1.0.1
jsonschema>=4.17.0
fastapi>=0.110.0
uvicorn>=0.23.0
python-multipart>=0.0.6
python-dotenv>=1.0.0
loguru>=0.7.0
httpx>=0.24.0
colorama>=0.4.6
dataclasses-json>=0.6.0
lark>=1.1.0
-e ../../shared
hypothesis>=6.82.0
langgraph>=0.2
-e ../../ir-schema
```

| Package | Purpose |
|---------|---------|
| `jinja2` | Java code templates (entity, service, ProgramContext) |
| `sqlglot` | SQL AST parsing for DB2 statement analysis |
| `tree-sitter`, `tree-sitter-java` | Error-tolerant Java AST parsing (SymRes fallback) |
| `openai` | LLM API client (GPT-5.2 for code generation) |
| `fastapi`, `uvicorn` | HTTP API server |
| `httpx` | Async HTTP client (calls analysis engine) |
| `loguru` | Structured logging |
| `lark` | Grammar parsing (COBOL pattern matching) |
| `hypothesis` | Property-based testing |
| `langgraph` | Gate D deep agent (observe→plan→act loop) |
| `dataclasses-json` | JSON serialization for dataclasses |

### Analysis Engine (`Code_converter_analysis/.../requirements.txt`)

```
jinja2>=3.1.2
pyyaml>=6.0
openai>=1.0.0
pathlib>=1.0.1
jsonschema>=4.17.0
fastapi>=0.110.0
uvicorn>=0.23.0
python-multipart>=0.0.6
python-dotenv>=1.0.0
antlr4-python3-runtime==4.13.1
langchain-core>=0.2.0
langchain-openai>=0.1.0
httpx>=0.24.0
colorama>=0.4.6
-e ./shared
-e ../../../ir-schema
```

| Package | Purpose |
|---------|---------|
| `antlr4-python3-runtime==4.13.1` | ANTLR ProLeap COBOL parser (pinned — grammar depends on exact version) |
| `langchain-core`, `langchain-openai` | LLM orchestration for program summarization |
| `openai` | Direct LLM calls for analysis enrichment |
| `fastapi`, `uvicorn` | HTTP API server |
| `httpx` | Calls conversion engine API |

### Shared Libraries

Both engines depend on two workspace-level packages:

**`shared/` (cobol-platform-shared)**
```toml
[project]
name = "cobol-platform-shared"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = ["filelock>=3.12", "jsonschema>=4.20"]
```

Contains: `platform_config.py`, `project_registry.py`, `file_lock.py`, `path_resolver.py`, `artifact_validator.py`, `wave_plan_contract.py`, `layout_contract.py`, `sql_table_inference.py`

**`ir-schema/` (ir-schema)**
```toml
[project]
name = "ir-schema"
version = "0.1.0"
requires-python = ">=3.10"
```

Contains: `ir_schema/models.py` (IRField, IRProgram, IRStatement dataclasses), `ir_schema/validators.py`

---

## 7. Platform Configuration (`platform_config.json`)

```json
{
  "conversion_engine": {
    "port": 8001,
    "base_url": "http://localhost:8001",
    "auto_start": true,
    "startup_timeout_seconds": 30,
    "health_check_interval_seconds": 30,
    "health_check_max_failures": 3
  },
  "file_lock": {
    "timeout_seconds": 10,
    "max_retries": 3
  },
  "retry": {
    "max_attempts": 2,
    "base_delay_seconds": 1.0
  },
  "pipeline": {
    "auto_validate_artifacts": true
  },
  "sse": {
    "fallback_poll_interval_seconds": 5
  },
  "schemas_dir": "shared/schemas"
}
```

This file is bind-mounted as `:ro` in both containers. The `conversion_engine.base_url` is overridden by the `CONVERSION_ENGINE_BASE_URL` environment variable in docker-compose.yml (set to `http://conversion-engine:8001` for inter-container communication).

### CICS Queue Generation Keys (`generation_config.yaml`)

The conversion engine's `config/generation_config.yaml` includes CICS queue-specific settings under `cics_generation`:

```yaml
cics_generation:
  enabled: true
  generate_exception_hierarchy: true
  generate_message_service: true
  generate_queue_service: true          # Controls CicsQueueService generation
  queue_max_bytes_per_queue: 0          # Per-queue storage limit in bytes (0 = no limit)
```

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `generate_queue_service` | `bool` | `true` | When `true` and queue commands exist in the IR, generates `CicsQueueService.java`, `CicsQueueException.java`, `QueueDataSerializer.java`, and `CicsQueueServiceIT.java` |
| `queue_max_bytes_per_queue` | `int` | `0` | Maximum bytes per queue. When > 0, writes exceeding this limit throw `CicsQueueException` with NOSPACE. `0` = no limit |

---

## 8. `.dockerignore`

```
# Version control
.git
.gitignore

# IDE and editor files
.idea
.vscode
.cursor
.claude
.kiro
*.swp
*.swo

# Python artifacts
__pycache__
*.pyc
*.pyo
*.egg-info
.venv
venv

# Test artifacts
.hypothesis
.pytest_cache

# OS files
.DS_Store

# Node modules
node_modules

# Output directories (mounted as volumes at runtime)
output/

# Log files (generated at runtime)
logs/

# Documentation and analysis files not needed in images
*.md
!README.md
```

Key exclusions:
- `output/` — mounted as Docker volumes at runtime, not baked into images
- `logs/` — generated at runtime
- `*.md` — documentation not needed in production images (except README.md)
- `.git` — saves ~100MB+ from build context

---

## 9. Volume Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         HOST MACHINE                            │
│                                                                 │
│  ~/.m2/                    ← Maven cache (shared with container)│
│  ./platform_config.json    ← Read-only config                   │
│  ./project_registry.json   ← Read-write project state           │
│  ./Frontend2/              ← Live-reload frontend (bind mount)  │
│  /var/run/docker.sock      ← Docker socket for DinD             │
└─────────────────────────────────────────────────────────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│  shared-output   │  │conversion-output│  │  bind mounts    │
│  (Docker volume) │  │ (Docker volume) │  │                 │
│                  │  │                 │  │ platform_config  │
│  Analysis writes │  │ Conversion      │  │ project_registry │
│  Conversion reads│  │ writes          │  │ Frontend2/       │
│                  │  │ Analysis reads  │  │ docker.sock      │
│  Mounted at:     │  │ (read-only)     │  │ ~/.m2            │
│  /workspace/     │  │                 │  │                 │
│  Code_converter_ │  │ Mounted at:     │  │                 │
│  analysis/.../   │  │ /workspace/     │  │                 │
│  output/         │  │ code-converter- │  │                 │
│                  │  │ cobol-java/.../  │  │                 │
│                  │  │ output/         │  │                 │
└─────────────────┘  └─────────────────┘  └─────────────────┘
```

---

## 10. Network Architecture

```
┌──────────────────────────────────────────────────────────┐
│                    c2j-network (bridge)                   │
│                                                          │
│  ┌─────────────────────┐    ┌─────────────────────────┐  │
│  │  analysis-engine     │    │  conversion-engine       │  │
│  │  Port: 8000          │───▶│  Port: 8001              │  │
│  │                      │    │                          │  │
│  │  Frontend (HTML/JS)  │    │  Gate B (LLM generation) │  │
│  │  Project management  │    │  Gate C (type consistency)│  │
│  │  COBOL parsing       │    │  Gate D (compilation)    │  │
│  │  IR generation       │    │  Gate E (testing)        │  │
│  │  Blueprint planning  │    │  Maven compilation       │  │
│  │  Wave planning       │    │  JavaParser JAR          │  │
│  └─────────────────────┘    └─────────────────────────┘  │
│           │                           │                   │
│           ▼                           ▼                   │
│     localhost:8000              localhost:8001             │
│     (browser access)           (internal only*)           │
└──────────────────────────────────────────────────────────┘

* Port 8001 is exposed to host for debugging but normally only
  accessed by analysis-engine via http://conversion-engine:8001
```

### Inter-Container Communication

The analysis engine calls the conversion engine via:
```
CONVERSION_ENGINE_BASE_URL=http://conversion-engine:8001
```

This is set as an environment variable in docker-compose.yml. The `conversion-engine` hostname resolves via Docker's built-in DNS on the `c2j-network` bridge network.

Key API calls from analysis → conversion:
- `POST /batch/wave/convert-all` — triggers full conversion pipeline
- `GET /health` — health check (used by `depends_on: condition: service_healthy`)

---

## 11. Application Entrypoints

### Analysis Engine (`main.py`)

```python
# Startup sequence:
# 1. Import FastAPI, routers, shared modules
# 2. Create FastAPI app with lifespan context manager
# 3. Mount static files (Frontend2/)
# 4. Include routers: projects, auth, analysis_jobs, cobol_conversion_modular
# 5. On startup:
#    a. Check Docker health (tree-sitter-cobol-parser image)
#    b. Scan existing projects from output/ directory
#    c. Merge into projects_db + project_registry
#    d. Start uvicorn on 0.0.0.0:8000

CMD ["python", "main.py"]
# main.py internally calls: uvicorn.run(app, host="0.0.0.0", port=8000)
```

### Conversion Engine (`api/app.py`)

```python
# Startup sequence:
# 1. Import FastAPI, shared modules via importlib
# 2. Create FastAPI app
# 3. Mount static files (frontend/)
# 4. Include conversion API routes
# 5. Uvicorn starts externally via CMD

CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8001"]
```

---

## 12. How to Build and Run

### First Time Setup

```bash
# 1. Clone the repository
git clone <repo-url> c2j_new_platform_rajesh
cd c2j_new_platform_rajesh

# 2. Create .env from template
cp .env.example .env
# Edit .env and set OPENAI_API_KEY

# 3. Create empty project registry (if not exists)
echo '{}' > project_registry.json

# 4. Build and start
docker-compose up --build
```

### Subsequent Runs

```bash
# Start without rebuilding (uses cached images)
docker-compose up

# Rebuild after code changes
docker-compose up --build

# Rebuild only one service
docker-compose build conversion-engine
docker-compose up

# Stop
docker-compose down

# Stop and remove volumes (WARNING: deletes all project data)
docker-compose down -v
```

### Accessing the Platform

| URL | Purpose |
|-----|---------|
| `http://localhost:8000` | Main UI (ShiftScripts frontend) |
| `http://localhost:8000/api/docs` | Analysis engine Swagger docs |
| `http://localhost:8001/health` | Conversion engine health check |
| `http://localhost:8001/docs` | Conversion engine Swagger docs |

### Frontend Live-Reload

The `Frontend2/` directory is bind-mounted into the analysis-engine container as `:ro`. This means:
- Edit `Frontend2/app.js` on your host machine
- Refresh the browser — changes are immediate
- No `docker-compose build` needed for frontend changes

Backend changes (Python) require a rebuild:
```bash
docker-compose up --build
```

---

## 13. Troubleshooting

### Container won't start

```bash
# Check logs
docker-compose logs analysis-engine
docker-compose logs conversion-engine

# Common issues:
# - .env file missing → "OPENAI_API_KEY not set"
# - Port 8000/8001 already in use → "address already in use"
# - Docker socket permission → "permission denied /var/run/docker.sock"
```

### Analysis engine waits forever for conversion engine

The `depends_on: condition: service_healthy` means the analysis engine won't start until the conversion engine's health check passes. If the conversion engine fails to start:

```bash
# Check conversion engine logs
docker-compose logs conversion-engine

# Common issues:
# - JDK installation failed (network issue during build)
# - Maven cache corruption → delete ~/.m2 and rebuild
```

### Project not found (404) after restart

The `projects_db` is in-memory and gets repopulated at startup by scanning the `output/` directory. If a project was created via API (UUID A) but the disk scan generates a different UUID (UUID B), the project-dna endpoint returns 404.

**Fix:** The `_ensure_project_in_db()` helper (added in this session) performs a 3-tier lookup: in-memory → disk scan → persistent registry.

### Maven compilation fails in Gate D

```bash
# Check if Maven is available in the container
docker-compose exec conversion-engine mvn --version

# Check Maven cache
docker-compose exec conversion-engine ls /root/.m2/repository/

# If cache is corrupted, clear it:
rm -rf ~/.m2/repository
docker-compose up --build
```

---

## Appendix A: As-Is Requirements Files (Complete, Copy-Paste Ready)

### A.1 Conversion Engine Requirements

**File:** `code-converter-cobol-java/backend_conversion_engine/requirements.txt`

```
jinja2>=3.1.2
sqlglot>=23.0.0
# Java structural repair (syntax_validity_gate, AST sanitizer, Gate B structure checks)
# RC-4 fix: Pin upper bounds to avoid breaking API changes (0.22+ changed Language() signature)
tree-sitter>=0.21.0,<0.24.0
tree-sitter-java>=0.21.0,<0.24.0
pyyaml>=6.0
openai>=1.0.0
pathlib>=1.0.1
jsonschema>=4.17.0
fastapi>=0.110.0
uvicorn>=0.23.0
python-multipart>=0.0.6
python-dotenv>=1.0.0
loguru>=0.7.0
httpx>=0.24.0
colorama>=0.4.6
dataclasses-json>=0.6.0
lark>=1.1.0
-e ../../shared
hypothesis>=6.82.0
langgraph>=0.2
-e ../../ir-schema
```

> **Note:** The `-e ../../shared` and `-e ../../ir-schema` lines are editable installs for local development. During Docker build, these are stripped by `sed '/^-e /d'` and the packages are installed separately via `pip install /workspace/shared /workspace/ir-schema`.

### A.2 Analysis Engine Requirements

**File:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/requirements.txt`

```
# C2J Analysis Engine deps. Run: pip install -r this_file from project root.
jinja2>=3.1.2
pyyaml>=6.0
openai>=1.0.0
pathlib>=1.0.1
jsonschema>=4.17.0
fastapi>=0.110.0
uvicorn>=0.23.0
python-multipart>=0.0.6
python-dotenv>=1.0.0
antlr4-python3-runtime==4.13.1
langchain-core>=0.2.0
langchain-openai>=0.1.0
httpx>=0.24.0
colorama>=0.4.6
-e ./shared
-e ../../../ir-schema
```

> **Note:** `antlr4-python3-runtime==4.13.1` is pinned to an exact version because the ANTLR ProLeap COBOL grammar was generated with this specific version. Using a different version causes parser incompatibilities.

### A.3 Shared Library (`shared/pyproject.toml`)

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "cobol-platform-shared"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = ["filelock>=3.12", "jsonschema>=4.20"]

[tool.setuptools.packages.find]
where = ["."]
include = ["shared*"]
```

### A.4 IR Schema (`ir-schema/pyproject.toml`)

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "ir-schema"
version = "0.1.0"
description = "Shared IR schema package for the COBOL-to-Java conversion platform"
requires-python = ">=3.10"

[tool.setuptools.packages.find]
where = ["."]
include = ["ir_schema*"]
```
