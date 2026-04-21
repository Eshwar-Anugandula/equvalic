# COBOL to Java Conversion Engine

A sophisticated conversion engine that transforms COBOL programs into modern Spring Boot Java applications with multi-module Maven project structure.

## Quick Start

### Python dependencies

From `backend_conversion_engine`, install requirements (includes **sqlglot** for DB2 SQL parsing and **tree-sitter** + **tree-sitter-java** for Java AST analysis in Gate C / Gate D):

```bash
cd backend_conversion_engine
pip install -r requirements.txt
```

**Local Maven (recommended):** Install Maven and ensure `mvn` is on `PATH`, or set `GATE_D_MAVEN_PATH_EXTRA` to a `bin` directory that contains `mvn` (colon-separated list on Unix). Gate D resolves `mvn` via `PATH` plus common Homebrew paths (`/opt/homebrew/bin`, `/usr/local/bin`). Set `GATE_D_SKIP_DOCKER_MAVEN=1` to disable Docker Maven fallback.

### 1. Start the Server

```bash
cd backend_conversion_engine
uvicorn api.app:app --host 0.0.0.0 --port 8000 --reload
```

to test the conversion
mvn clean install -DskipTests
mvn compile
mvn spring-boot:run -pl main-module


Server will be available at:
- **Web UI**: http://localhost:8000
- **API Docs (Swagger)**: http://localhost:8000/docs

---

## API Endpoints

### 1. Start Conversion (Local Path)

Use this when your analysis artifacts are on the local filesystem:

```bash
curl -X POST "http://localhost:8000/convert" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "artifacts_dir=/path/to/your/artifacts" \
  -d "output_dir=my_converted_project"
```

**Example:**
```bash
curl -X POST "http://localhost:8000/convert" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "artifacts_dir=/Users/raghav/Downloads/discount" \
  -d "output_dir=discount_converted"
```

**Response:**
```json
{
  "job_id": "a1b2c3d4e5f6...",
  "status": "queued",
  "output_dir": "/Users/raghav/Desktop/out/code_converter/backend_conversion_engine/output/discount_converted"
}
```

---

### 2. Start Conversion (ZIP Upload)

Upload a ZIP file containing your analysis artifacts:

```bash
curl -X POST "http://localhost:8000/convert" \
  -F "artifacts_zip=@/path/to/artifacts.zip" \
  -F "output_dir=my_converted_project"
```

**Example:**
```bash
curl -X POST "http://localhost:8000/convert" \
  -F "artifacts_zip=@/Users/raghav/Downloads/new_bank.zip" \
  -F "output_dir=new_bank_converted"
```

---

### 3. Check Job Status

Poll this endpoint to check if your conversion is complete:

```bash
curl -X GET "http://localhost:8000/convert/{job_id}"
```

**Example:**
```bash
curl -X GET "http://localhost:8000/convert/a1b2c3d4e5f6"
```

**Response (Running):**
```json
{
  "status": "running",
  "artifacts_dir": "/tmp/artifacts_xxx/extracted",
  "output_dir": "/path/to/output",
  "error": null,
  "summary": null
}
```

**Response (Completed):**
```json
{
  "status": "completed",
  "output_dir": "/path/to/output",
  "summary": "{\"total_files\": 25, \"services\": 2, ...}",
  "download_url": "/download/a1b2c3d4e5f6"
}
```

---

### 4. List All Jobs

```bash
curl -X GET "http://localhost:8000/convert"
```

**Response:**
```json
{
  "jobs": ["a1b2c3d4e5f6", "b2c3d4e5f6a1", ...]
}
```

---

### 5. Download Converted Output

Download the converted Java project as a ZIP file:

```bash
curl -X GET "http://localhost:8000/download/{job_id}" -o output.zip
```

**Example:**
```bash
curl -X GET "http://localhost:8000/download/a1b2c3d4e5f6" -o converted_project.zip
```

---

### 6. Analyze Artifacts (Before Conversion)

Analyze your artifacts to see what will be processed:

```bash
curl -X POST "http://localhost:8000/analyze-artifacts" \
  -F "artifacts_zip=@/path/to/artifacts.zip"
```

**Response:**
```json
{
  "success": true,
  "analysis": {
    "total_files": 15,
    "ir_files": 2,
    "program_summaries": 2,
    "enriched_manifest": true,
    "unified_architecture": true,
    "cobol_programs": ["MAINPROG", "CALCUTIL"],
    "artifact_type": "processed"
  }
}
```

---

### 7. Get Conversion Structure

After conversion completes, get the structure of the generated Java project:

```bash
curl -X GET "http://localhost:8000/convert/{job_id}/structure"
```

**Response:**
```json
{
  "project_name": "discount_converted",
  "modules": [
    {
      "name": "main-module",
      "file_count": 5,
      "packages": {
        "com.company.cobol.main": [
          {"name": "MainApplication", "type": "application"},
          {"name": "DiscountService", "type": "service"}
        ]
      }
    }
  ],
  "total_classes": 12,
  "total_services": 2,
  "total_entities": 3
}
```

---

## Complete Workflow Example

Here's a full workflow using curl:

```bash
# Step 1: Start conversion
JOB_RESPONSE=$(curl -s -X POST "http://localhost:8000/convert" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "artifacts_dir=/Users/raghav/Downloads/discount" \
  -d "output_dir=discount_converted")

JOB_ID=$(echo $JOB_RESPONSE | python3 -c "import sys, json; print(json.load(sys.stdin)['job_id'])")
echo "Started job: $JOB_ID"

# Step 2: Poll for completion
while true; do
  STATUS=$(curl -s "http://localhost:8000/convert/$JOB_ID" | python3 -c "import sys, json; print(json.load(sys.stdin)['status'])")
  echo "Status: $STATUS"
  
  if [ "$STATUS" = "completed" ]; then
    echo "Conversion completed!"
    break
  elif [ "$STATUS" = "failed" ]; then
    echo "Conversion failed!"
    exit 1
  fi
  
  sleep 5
done

# Step 3: Download output
curl -X GET "http://localhost:8000/download/$JOB_ID" -o converted_project.zip
echo "Downloaded: converted_project.zip"

# Step 4: Get structure
curl -s "http://localhost:8000/convert/$JOB_ID/structure" | python3 -m json.tool
```

---

## Input Requirements

Your artifacts directory should contain the output from the Analysis Engine:

```
artifacts/
├── unified/
│   ├── enriched_manifest.json
│   ├── unified_architecture.json
│   └── dependency_graph.json
└── analysis/
    └── <program_name>/
        └── IR.json
```

---

## Output Structure

The conversion produces a multi-module Maven project:

```
output/
├── pom.xml                    # Parent POM
├── main-module/
│   ├── pom.xml
│   └── src/main/java/.../
│       ├── MainApplication.java
│       └── service/
│           └── *Service.java
├── shared-module/
│   ├── pom.xml
│   └── src/main/java/.../
│       ├── dto/
│       │   └── *ProgramContext.java
│       ├── entity/
│       └── repository/
└── util-module/
    ├── pom.xml
    └── src/main/java/.../
        └── math/
            └── CobolMath.java
```

---

## Configuration

Optional: Specify a custom config file:

```bash
curl -X POST "http://localhost:8000/convert" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "artifacts_dir=/path/to/artifacts" \
  -d "output_dir=my_output" \
  -d "config_path=/path/to/custom_config.yaml"
```

---

## Web UI

Alternatively, use the web interface:
1. Navigate to http://localhost:8000
2. Click on "Conversion"
3. Upload your artifacts ZIP file
4. Click "Convert" and monitor progress
