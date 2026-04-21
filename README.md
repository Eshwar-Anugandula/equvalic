# Code Converter

COBOL-to-Java conversion platform with analysis and conversion engines.

**Prerequisites:** Python 3.10+. Run all commands from the **project root**.

**Workspace packages:** Both engines depend on `ir-schema` and `shared` at the project root. These are installed when you run the `pip install -r` steps below.

---

## Analysis Engine

COBOL parsing → IR (Intermediate Representation).

1. Install dependencies (from project root):

```bash
pip install -r Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/requirements.txt
```

2. Start the server:

```bash
python Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/main.py
```

- **App:** http://localhost:8000  
- **API docs:** http://localhost:8000/api/docs

---

## Conversion Engine

IR → Java code generation.

1. Install dependencies (from project root):

```bash
pip install -r code-converter-cobol-java/backend_conversion_engine/requirements.txt
```

2. Start the server:

```bash
cd code-converter-cobol-java/backend_conversion_engine
uvicorn api.app:app --reload --port 8001
```

- **App:** http://localhost:8001  
- **API docs:** http://localhost:8001/docs

---

## Troubleshooting

- **`ModuleNotFoundError: No module named 'ir_schema'`** — Run the Analysis Engine install step (step 1) from the project root.
- **Docker not ready** — COBOL parsing uses a Docker image (`tree-sitter-cobol-parser`). Start Docker Desktop and build the image if needed.
- **`localhost:8000` not reachable right after starting** — The Analysis Engine should accept connections as soon as you see `Application started successfully!`. If the conversion engine on `:8001` is slow, it now starts **in the background** so port **8000** is not blocked. Use **http://127.0.0.1:8000** if `localhost` fails. Override bind address: `set ANALYSIS_ENGINE_BIND_HOST=127.0.0.1` (Windows) before `python main.py`.
