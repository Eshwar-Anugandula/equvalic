"""
Simple LLM Factory - OpenAI and AWS Bedrock Support

Single function to get LLM client. That's it.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config.config_loader import get_config
from llm_config.logging_wrapper import LoggingLLMWrapper

# Client cache
_client_cache = {}


def get_llm(llm_client=None, fast=False, enable_logging=True, provider=None):
    """
    Get LLM client (OpenAI or AWS Bedrock).
    
    Args:
        llm_client: Optional pre-existing client (for dependency injection)
        fast: If True, return a faster/cheaper model (gpt-4.1-mini) for
              non-critical tasks like analysis planning
        enable_logging: Whether to enable logging (default: True)
        provider: Optional provider override (e.g. 'openai')
    
    Returns:
        LLM client ready to use
    
    Example:
        from llm_config import get_llm
        llm = get_llm()              # primary model
        fast_llm = get_llm(fast=True) # fast model for planning
        response = llm.invoke(messages)
    """
    # If client provided, return it
    if llm_client is not None:
        return llm_client
    
    # Get provider from config
    if provider is None:
        provider = get_config('llm.provider', 'openai').lower()
    
    # Check cache (include fast flag in key)
    cache_key = f"{provider}:{enable_logging}:{'fast' if fast else 'full'}"
    if cache_key in _client_cache:
        return _client_cache[cache_key]
    
    # Create client based on provider
    if provider == 'openai':
        client = _create_openai_client(fast=fast)
    elif provider == 'aws_bedrock' or provider == 'bedrock':
        client = _create_bedrock_client()
    else:
        raise ValueError(f"Unsupported provider: {provider}. Use 'openai' or 'aws_bedrock'")
    
    # Wrap with logging if enabled
    logging_enabled = get_config('llm.logging_enabled', True)
    if enable_logging and logging_enabled:
        if fast:
            model = get_config('llm.fast_model', 'gpt-4.1-mini')
        else:
            model = get_config('llm.model', 'unknown')
        max_retries = int(get_config('llm.rate_limit_max_retries', 5))
        base_delay = float(get_config('llm.rate_limit_base_delay', 1.0))
        max_delay = float(get_config('llm.rate_limit_max_delay', 60.0))
        client = LoggingLLMWrapper(
            client, provider, model,
            max_retries=max_retries,
            base_delay=base_delay,
            max_delay=max_delay,
        )
        
    # Cache and return
    _client_cache[cache_key] = client
    return client


def _create_openai_client(fast=False):
    """Create OpenAI client"""
    from langchain_openai import ChatOpenAI
    
    # Get config
    if fast:
        model = get_config('llm.fast_model', 'gpt-4.1-mini')
    else:
        model = get_config('llm.model', 'gpt-5.2-2025-12-11')
    api_key = get_config('llm.api_key', '')
    temperature = get_config('llm.temperature', 0)
    max_tokens = get_config('llm.max_tokens')
    timeout = get_config('llm.timeout_seconds', 180) if not fast else 60
    max_retries = get_config('llm.max_retries', 1)
    
    # Get API key from environment if not in config
    if not api_key:
        api_key = os.getenv('OPENAI_API_KEY', '')
    
    # Create client - MUST pass api_key as string, not None
    return ChatOpenAI(
        model_name=model,
        api_key=api_key,  # Pass string directly, not None
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
        max_retries=max_retries
    )


def _create_bedrock_client():
    """Create AWS Bedrock client"""
    from langchain_aws import ChatBedrock
    
    # Get config
    model = get_config('llm.model', 'anthropic.claude-3-sonnet-20240229-v1:0')
    temperature = get_config('llm.temperature', 0)
    max_tokens = get_config('llm.max_tokens', 4096)
    
    # Get AWS credentials from environment
    region = os.getenv('AWS_DEFAULT_REGION', get_config('llm.aws_region', 'us-east-1'))
    
    # Create client
    return ChatBedrock(
        model_id=model,
        region_name=region,
        model_kwargs={
            'temperature': temperature,
            'max_tokens': max_tokens,
        }
    )


def clear_cache():
    """Clear client cache"""
    global _client_cache
    _client_cache = {}
