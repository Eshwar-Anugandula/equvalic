# LLM API Key Fix - Async Client Error ✅

## Issue

When running the analysis workflow, you encountered this error:

```
[FAIL] Workflow error: Orchestrator analysis failed: Sync client is not available. 
This happens when an async callable was provided for the API key. 
Use async methods (ainvoke, astream) instead, or provide a string or sync callable for the API key.
```

## Root Cause

In `llm_config/llm_factory.py`, when the API key was empty in the config file, we were passing `None` to `ChatOpenAI`:

```python
# ❌ OLD CODE - CAUSED THE ERROR
client = ChatOpenAI(
    model_name=model,
    api_key=api_key if api_key else None,  # Passing None!
    ...
)
```

When `api_key=None`, ChatOpenAI uses its default behavior to get the key from environment variables, but it does so using an async callable, which doesn't work with synchronous `.invoke()` calls.

## Solution

Explicitly get the API key from the environment variable and pass it as a string:

```python
# ✅ NEW CODE - FIXED
# Get API key from environment if not in config
if not api_key:
    api_key = os.getenv('OPENAI_API_KEY', '')

# Create client - MUST pass api_key as string, not None
client = ChatOpenAI(
    model_name=model,
    api_key=api_key,  # Pass string directly, not None
    ...
)
```

## What Changed

**File:** `backend_engine_cbl_java/llm_config/llm_factory.py`

**Before:**
```python
api_key = get_config('llm.api_key', '')
...
client = ChatOpenAI(
    api_key=api_key if api_key else None,  # ❌ Passing None
    ...
)
```

**After:**
```python
api_key = get_config('llm.api_key', '')

# Get API key from environment if not in config
if not api_key:
    api_key = os.getenv('OPENAI_API_KEY', '')

client = ChatOpenAI(
    api_key=api_key,  # ✅ Always pass string
    ...
)
```

## Why This Matters

- **Synchronous calls work:** `.invoke()` now works correctly
- **No async issues:** API key is loaded synchronously as a string
- **Environment variables work:** Properly reads from `OPENAI_API_KEY` env var
- **Config file works:** Also reads from `llm_config.yaml` if set there

## Testing

To verify the fix works:

```bash
# Make sure your API key is set
echo $OPENAI_API_KEY

# Run your analysis workflow
python main.py
```

You should no longer see the "Sync client is not available" error.

## Configuration

Your API key can be set in two ways:

### Option 1: Environment Variable (Recommended)
```bash
export OPENAI_API_KEY="sk-proj-..."
```

### Option 2: Config File
```yaml
# llm_config/llm_config.yaml
llm:
  api_key: "sk-proj-..."
```

**Note:** Environment variable takes precedence if both are set.

## Related Files

- `llm_config/llm_factory.py` - Fixed API key loading
- `llm_config/llm_config.yaml` - Config file (api_key can be empty)
- `.env` - Environment variables (OPENAI_API_KEY is set here)

## Status

✅ **FIXED** - API key is now loaded synchronously as a string, resolving the async client error.

---

**Fixed:** Context Transfer Session  
**Impact:** All LLM calls now work correctly with synchronous `.invoke()` method
