# Quick Start Guide - Conversion Engine V2.2

## 🚀 Get Started in 5 Minutes

### Step 1: Install Dependencies

```bash
cd backend_conversion_engine
pip install -r requirements.txt
```

### Step 2: Verify Setup

```bash
python test_setup.py
```

Expected output:
```
✅ All tests passed! Setup is working correctly.
```

### Step 3: Set OpenAI API Key

```bash
export OPENAI_API_KEY="your-api-key-here"
```

### Step 4: Run Conversion

```bash
python main.py \
    --artifacts-dir ../backend_engine_cbl_java/output/project/analysis \
    --output-dir ../output/java_project
```

## 📋 What Gets Generated (Phase 1)

Currently generates:
- ✅ Maven project structure (parent + module POMs)
- ✅ Exception hierarchy (BusinessException, ValidationException, etc.)
- ✅ CobolMath utility class
- ✅ ProgramContext DTOs for all programs

## 🔍 Example Output

```
output/java_project/
├── pom.xml
├── shared-module/
│   ├── pom.xml
│   └── src/main/java/com/company/cobol/
│       ├── shared/
│       │   ├── exception/
│       │   │   ├── BusinessException.java
│       │   │   ├── ValidationException.java
│       │   │   └── InvalidCustomerIdException.java
│       │   └── dto/
│       │       └── CustinqProgramContext.java
└── util-module/
    ├── pom.xml
    └── src/main/java/com/company/cobol/
        └── util/
            └── math/
                └── CobolMath.java
```

## ⚙️ Configuration

Edit `config/generation_config.yaml` to customize:

```yaml
project:
  name: "my-cobol-conversion"
  group_id: "com.mycompany.cobol"

generation:
  use_lombok: true
  generate_tests: true
  
  llm:
    model: "gpt-4"
    temperature: 0.1
```

## 🧪 Testing Individual Components

```python
# Test naming conversion
from utils.naming_utils import NamingUtils

naming = NamingUtils()
print(naming.to_camel_case('CUSTOMER-ID'))  # → customerId
print(naming.to_pascal_case('CUSTOMER-RECORD'))  # → CustomerRecord
```

```python
# Test type mapping
from utils.type_mapper import TypeMapper

mapper = TypeMapper()
print(mapper.map_field_type({'pic': '9(10)'}))  # → Long
print(mapper.map_field_type({'pic': '9(10)V99'}))  # → BigDecimal
```

## 📊 Expected Output

```
📦 Loading artifacts...
✅ Loaded 3 programs

🚀 Starting code generation...

📋 Phase 1: Foundation & Core Infrastructure
  Generating Maven structure...
✅ Generated: pom.xml
✅ Generated: shared-module/pom.xml
✅ Generated: util-module/pom.xml
  Generating exception classes...
✅ Generated: shared-module/src/main/java/.../BusinessException.java
✅ Generated: shared-module/src/main/java/.../ValidationException.java
  Generating CobolMath utility...
✅ Generated: util-module/src/main/java/.../CobolMath.java
  Generating ProgramContext DTOs...
✅ Generated: shared-module/src/main/java/.../CustinqProgramContext.java

======================================================================
✅ Code generation complete!
📊 Files generated: 12
📁 Output directory: ../output/java_project
💰 LLM calls: 0
💵 Estimated cost: $0.00
======================================================================
```

## 🐛 Troubleshooting

### "Artifact not found" Error

Make sure your artifacts directory contains:
- `enriched_manifest.json`
- `unified_architecture.json`
- `ir/` directory with IR.json files

### "Schema version mismatch" Error

Your Analysis Engine output may be from an older version. Check:
```python
# In your artifact JSON files, verify:
{
  "_schema_version": "v3.0",  # Should match config/schema_versions.py
  ...
}
```

### "OPENAI_API_KEY not set" Error

```bash
export OPENAI_API_KEY="sk-..."
```

Or add to your `.bashrc` / `.zshrc`:
```bash
echo 'export OPENAI_API_KEY="sk-..."' >> ~/.bashrc
source ~/.bashrc
```

## 📚 Next Steps

1. Review generated code in output directory
2. Verify Maven project compiles: `mvn clean compile`
3. Wait for Phase 2 (Entity Generation) implementation
4. Provide feedback on generated code quality

## 💡 Tips

- Start with a small project (1-2 programs) to test
- Review `generation_config.yaml` before running
- Check `IMPLEMENTATION_STATUS.md` for current capabilities
- Phase 1 generates structure only - business logic comes in Phase 3

## 🆘 Need Help?

- Check `README.md` for detailed documentation
- Review `IMPLEMENTATION_STATUS.md` for current status
- See `CONVERSION_ENGINE_STRATEGY_V2.md` for architecture details
