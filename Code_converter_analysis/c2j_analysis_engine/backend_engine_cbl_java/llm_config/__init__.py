"""
Simple LLM Configuration - OpenAI Only

Usage:
    from llm_config import get_llm
    
    llm = get_llm()
    response = llm.invoke(messages)
"""

from .llm_factory import get_llm, clear_cache

__all__ = ["get_llm", "clear_cache"]
