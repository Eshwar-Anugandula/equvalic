# LLM Quick Start Guide 🚀

> **TL;DR:** Use `from llm_config import get_llm` everywhere. That's it!

---

## 30-Second Quick Start

```python
from llm_config import get_llm

# Get LLM client
llm = get_llm()

# Use it
response = llm.invoke([
    {"role": "system", "content": "You are a helpful assistant."},
    {"role": "user", "content": "Hello!"}
])

print(response.content)
```

Done! 🎉

---

## Common Use Cases

### 1. Basic Usage
```python
from llm_config import get_llm

llm = get_llm()
response = llm.invoke("Your prompt here")
```

### 2. With Dependency Injection (Testing)
```python
from llm_config import get_llm

def my_service(llm_client=None):
    llm = get_llm(llm_client=llm_client)  # Uses provided client or creates new one
    return llm.invoke("Your prompt")
```

### 3. Disable Logging (for specific call)
```python
from llm_config import get_llm

llm = get_llm(enable_logging=False)
response = llm.invoke("Your prompt")
```

---

## 📋 Available Providers

### OpenAI (Default)
```python
# llm_config/llm_config.yaml
llm:
  provider: "openai"
  model: "gpt-5.2-2025-12-11"
```

### AWS Bedrock
```python
# llm_config/llm_config.yaml
llm:
  provider: "aws_bedrock"
  model: "anthropic.claude-3-sonnet-20240229-v1:0"
```

See `LLM_AWS_BEDROCK_GUIDE.md` for AWS setup instructions.

---

## Configuration

### Set API Key
```bash
export OPENAI_API_KEY=your_key_here
```

### Override Model
```bash
export LLM_LLM_MODEL=gpt-4o
```

### Override Temperature
```bash
export LLM_LLM_TEMPERATURE=0.7
```

### Edit Config File
```yaml
# backend_engine_cbl_java/llm_config/llm_config.yaml
llm:
  model: "gpt-5.2-2025-12-11"
  temperature: 0
  max_tokens: null
  timeout_seconds: 180
  max_retries: 1
  logging_enabled: true
```

---

## Migration Guide

### Old Code (Don't Use)
```python
# ❌ OLD - Don't use these anymore
from utils.llm import get_gpt5_client
from utils.llm import get_gpt4_dev_client
from utils.llm.client import get_client
from utils.llm.providers import get_provider

llm = get_gpt5_client()
```

### New Code (Use This)
```python
# ✅ NEW - Use this everywhere
from llm_config import get_llm

llm = get_llm()
```

---

## FAQ

### Q: Where is the LLM configuration?
**A:** `backend_engine_cbl_java/llm_config/llm_config.yaml`

### Q: How do I change the model?
**A:** Set environment variable: `export LLM_LLM_MODEL=gpt-4o`  
Or edit `llm_config/llm_config.yaml`

### Q: How do I disable logging?
**A:** `llm = get_llm(enable_logging=False)`  
Or set `logging_enabled: false` in config

### Q: Can I use a different provider?
**A:** Currently only OpenAI is supported. To add others, edit `llm_factory.py`

### Q: How do I test with a mock LLM?
**A:** Use dependency injection:
```python
def my_function(llm_client=None):
    llm = get_llm(llm_client=llm_client)
    # ...

# In tests
mock_llm = MockLLM()
my_function(llm_client=mock_llm)
```

### Q: Where are the old files?
**A:** Deleted! The old `utils/llm/` folder is gone. Everything is now in `llm_config/`

---

## Troubleshooting

### Import Error
```python
# ❌ Error: No module named 'llm_config'
from llm_config import get_llm

# ✅ Fix: Make sure you're in the right directory
import sys
sys.path.insert(0, 'backend_engine_cbl_java')
from llm_config import get_llm
```

### API Key Error
```python
# ❌ Error: OpenAI API key not found

# ✅ Fix: Set environment variable
export OPENAI_API_KEY=your_key_here
```

### Timeout Error
```python
# ❌ Error: Request timed out

# ✅ Fix: Increase timeout in config
# llm_config/llm_config.yaml
llm:
  timeout_seconds: 300  # Increase from 180
```

---

## Examples

### Example 1: Code Generation
```python
from llm_config import get_llm

llm = get_llm()
prompt = """
Convert this COBOL code to Java:
MOVE A TO B.
"""
response = llm.invoke(prompt)
print(response.content)
```

### Example 2: Code Review
```python
from llm_config import get_llm

llm = get_llm()
messages = [
    {"role": "system", "content": "You are a code reviewer."},
    {"role": "user", "content": f"Review this code:\n{code}"}
]
response = llm.invoke(messages)
print(response.content)
```

### Example 3: With Service Class
```python
from llm_config import get_llm

class MyService:
    def __init__(self, llm_client=None):
        self.llm = get_llm(llm_client=llm_client)
    
    def process(self, input_text):
        return self.llm.invoke(input_text)

# Usage
service = MyService()
result = service.process("Hello!")
```

---

## File Structure

```
llm_config/
├── __init__.py           # Exports get_llm()
├── llm_config.yaml       # Configuration
├── config_loader.py      # Load config
├── llm_factory.py        # Create client
└── logging_wrapper.py    # Log calls
```

---

## Key Points

1. ✅ **One import:** `from llm_config import get_llm`
2. ✅ **One function:** `get_llm()`
3. ✅ **One config:** `llm_config/llm_config.yaml`
4. ✅ **Simple:** No complex provider system
5. ✅ **Fast:** Client caching enabled
6. ✅ **Observable:** Logging enabled by default
7. ✅ **Testable:** Dependency injection support

---

## Need More Help?

- **Full Documentation:** See `LLM_CENTRALIZATION_FINAL_SUMMARY.md`
- **Visual Guide:** See `LLM_CENTRALIZATION_VISUAL_SUMMARY.md`
- **Architecture:** See `LLM_ARCHITECTURE_DIAGRAM.md`
- **Usage Map:** See `LLM_USAGE_MAP.md`

---

**Remember:** Just use `from llm_config import get_llm` everywhere! 🎉
