"""Simple LLM Logging Wrapper with rate-limit backoff"""
import logging
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from utils.llm_logging import LLMCallLogger

_logger = logging.getLogger(__name__)

# Default backoff settings (overridable via config)
_DEFAULT_MAX_RETRIES = 5
_DEFAULT_BASE_DELAY = 1.0   # seconds
_DEFAULT_MAX_DELAY = 60.0   # seconds
_DEFAULT_JITTER = 0.5       # ±50 % jitter


def _is_rate_limit_error(exc: Exception) -> bool:
    """Detect 429 / rate-limit errors across providers."""
    msg = str(exc).lower()
    if "429" in msg or "rate limit" in msg or "rate_limit" in msg or "rate-limit" in msg:
        return True
    # OpenAI / LangChain specific
    cls = type(exc).__name__.lower()
    if "ratelimit" in cls:
        return True
    # Check for status_code attribute (httpx / openai)
    status = getattr(exc, "status_code", None) or getattr(exc, "http_status", None)
    if status == 429:
        return True
    return False


class LoggingLLMWrapper:
    """Wraps LLM client to log all calls with exponential backoff on 429."""

    def __init__(self, client, provider, model,
                 max_retries=_DEFAULT_MAX_RETRIES,
                 base_delay=_DEFAULT_BASE_DELAY,
                 max_delay=_DEFAULT_MAX_DELAY):
        self._client = client
        self._provider = provider
        self._model = model
        self._max_retries = max(max_retries, 1)
        self._base_delay = base_delay
        self._max_delay = max_delay

    def invoke(self, messages, **kwargs):
        """Invoke LLM with logging + exponential backoff on rate-limit."""
        # Normalize messages for logging
        if isinstance(messages, str):
            normalized = [{"role": "user", "content": messages}]
        elif isinstance(messages, list):
            normalized = []
            for msg in messages:
                if isinstance(msg, dict):
                    normalized.append(msg)
                elif hasattr(msg, 'type') and hasattr(msg, 'content'):
                    normalized.append({"role": msg.type, "content": msg.content})
                else:
                    normalized.append({"role": "unknown", "content": str(msg)})
        else:
            normalized = [{"role": "user", "content": str(messages)}]

        last_exc = None
        for attempt in range(1, self._max_retries + 1):
            try:
                with LLMCallLogger(
                    provider=self._provider,
                    model=self._model,
                    component="unknown",
                    messages=normalized,
                    request_params=kwargs,
                ) as llm_logger:
                    response = self._client.invoke(messages, **kwargs)
                    llm_logger.set_response(response)
                    return response
            except Exception as exc:
                last_exc = exc
                if _is_rate_limit_error(exc) and attempt < self._max_retries:
                    delay = min(self._base_delay * (2 ** (attempt - 1)), self._max_delay)
                    jitter = delay * _DEFAULT_JITTER * (random.random() * 2 - 1)
                    sleep_time = max(0.1, delay + jitter)
                    _logger.warning(
                        f"Rate-limited (429) on attempt {attempt}/{self._max_retries}. "
                        f"Retrying in {sleep_time:.1f}s... [{self._provider}/{self._model}]"
                    )
                    time.sleep(sleep_time)
                else:
                    raise
        # Exhausted retries
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("LLM invocation failed: no attempts were made")
    
    def __getattr__(self, name):
        """Forward other attributes to wrapped client"""
        return getattr(self._client, name)
