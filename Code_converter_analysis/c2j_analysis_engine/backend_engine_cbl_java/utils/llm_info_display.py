"""
LLM Information Display Utility
Displays which LLM model is being used in a nice boxed format
"""
import os
from config.config_loader import get_config


def get_llm_info():
    """Get current LLM configuration information"""
    provider = get_config('llm.provider', 'openai').lower()
    
    info = {
        'provider': provider,
        'model': None,
        'endpoint': None,
        'fallback': None
    }
    
    if provider == 'openai':
        # Always show gpt-5.2-2025-12-11 as it's hardcoded in the client
        info['model'] = 'gpt-5.2-2025-12-11'
        info['endpoint'] = get_config('llm.models.openai.base_url', 'https://api.openai.com/v1')
        info['fallback'] = None  # No fallback needed for OpenAI
    elif provider == 'azure_openai':
        info['model'] = get_config('llm.models.gpt4o.model_name', 'gpt-4o')
        info['endpoint'] = get_config('security.azure_endpoints.primary', 'Not configured')
        info['fallback'] = None
    elif provider == 'aws_bedrock':
        info['model'] = get_config('llm.models.bedrock.model_id', 'anthropic.claude-3-sonnet-20240229-v1:0')
        info['endpoint'] = f"AWS Bedrock ({get_config('security.aws.region', 'us-east-1')})"
        info['fallback'] = None
    elif provider == 'gemini':
        info['model'] = get_config('llm.models.gemini.model_name', 'gemini-pro')
        info['endpoint'] = 'Google AI Studio'
        info['fallback'] = 'gemini-1.5-pro (automatic fallback)'
    
    return info


def print_llm_info_box():
    """Print LLM information in a nice boxed format"""
    info = get_llm_info()
    
    # Box drawing characters
    top_left = '╔'
    top_right = '╗'
    bottom_left = '╚'
    bottom_right = '╝'
    horizontal = '═'
    vertical = '║'
    
    # Build content lines
    lines = [
        f"🤖 LLM Provider: {info['provider'].upper()}",
        f"📦 Model: {info['model']}",
    ]
    
    if info['endpoint']:
        lines.append(f"🌐 Endpoint: {info['endpoint']}")
    
    if info['fallback']:
        lines.append(f"🔄 Fallback: {info['fallback']}")
    
    # Calculate box width
    max_length = max(len(line) for line in lines)
    box_width = max_length + 4  # 2 spaces padding on each side
    
    # Build the box
    print()
    print(f"{top_left}{horizontal * (box_width - 2)}{top_right}")
    
    for line in lines:
        padding = box_width - len(line) - 3  # -3 for vertical bars and space
        print(f"{vertical} {line}{' ' * padding}{vertical}")
    
    print(f"{bottom_left}{horizontal * (box_width - 2)}{bottom_right}")
    print()


def get_llm_info_string():
    """Get LLM information as a formatted string (for logging)"""
    info = get_llm_info()
    parts = [
        f"Provider: {info['provider'].upper()}",
        f"Model: {info['model']}"
    ]
    
    if info['endpoint']:
        parts.append(f"Endpoint: {info['endpoint']}")
    
    if info['fallback']:
        parts.append(f"Fallback: {info['fallback']}")
    
    return " | ".join(parts)
