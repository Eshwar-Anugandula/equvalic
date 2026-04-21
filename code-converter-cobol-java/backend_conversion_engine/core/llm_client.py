"""
LLM client for code generation
Integrates with OpenAI, Azure OpenAI, and AWS Bedrock APIs for intelligent code generation.

Logging: All LLM calls are logged to logs/llm_calls_*.log with full prompt/response content.
"""

import os
import json
import time
from pathlib import Path
from openai import OpenAI

# Import logging utilities
from utils.logging_config import (
    get_logger,
    log_llm_call,
    get_flow_context,
    FlowTracker,
)


class ConfigurationError(Exception):
    """Raised when LLM provider configuration is invalid or missing."""
    pass


class LLMProviderError(Exception):
    """Raised when an LLM provider call fails after all retries are exhausted."""
    pass

# Load .env file if it exists
def load_env():
    """Load environment variables from .env file"""
    env_file = Path(__file__).parent.parent / '.env'
    if env_file.exists():
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    os.environ[key.strip()] = value.strip()

load_env()

# Get logger for this module
logger = get_logger(__name__)


class LLMClient:
    """Client for LLM-assisted code generation"""
    
    def __init__(self, provider: str = "openai", model: str = "gpt-4", temperature: float = 0.1,
                 max_tokens: int = 2000, model_id: str = None):
        """
        Initialize LLM client
        
        Args:
            provider: LLM provider ('openai', 'azure', or 'bedrock')
            model: Model name (for OpenAI/Azure)
            temperature: Temperature for generation (0.0-1.0)
            max_tokens: Maximum tokens for response
            model_id: Bedrock model ID (e.g. 'anthropic.claude-v2')
        """
        self.provider = provider
        self.model = model
        self.model_id = model_id or model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.call_count = 0
        self.estimated_cost = 0.0
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        
        if provider == "openai":
            api_key = os.getenv('OPENAI_API_KEY')
            if not api_key:
                raise ConfigurationError("OPENAI_API_KEY environment variable not set")
            self.client = OpenAI(api_key=api_key)
        elif provider == "azure":
            azure_key = os.getenv('AZURE_OPENAI_KEY')
            azure_endpoint = os.getenv('AZURE_OPENAI_ENDPOINT')
            if not azure_key or not azure_endpoint:
                raise ConfigurationError(
                    "Azure OpenAI requires AZURE_OPENAI_KEY and AZURE_OPENAI_ENDPOINT environment variables"
                )
            self.client = OpenAI(
                api_key=azure_key,
                base_url=f"{azure_endpoint.rstrip('/')}/openai/deployments/{model}",
                default_headers={"api-key": azure_key},
            )
        elif provider == "bedrock":
            # Bedrock client is created per-call to avoid long-lived sessions
            # Credentials sourced from standard AWS env vars
            for var in ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_DEFAULT_REGION'):
                if not os.getenv(var):
                    raise ConfigurationError(
                        f"AWS Bedrock requires {var} environment variable. "
                        f"Set AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, and AWS_DEFAULT_REGION."
                    )
        else:
            raise ConfigurationError(f"Unknown LLM provider: {provider}")
    
    def generate(self, prompt: str, temperature: float = None, max_tokens: int = 2000,
                 method_name: str = None, paragraph_name: str = None, 
                 program_name: str = None, tier: str = None,
                 system_prompt: str = None) -> str:
        """
        Generate code from prompt (simple interface)
        
        Retries up to 3 times with exponential backoff on timeout or empty
        response.  Raises LLMProviderError after all retries are exhausted
        (Req 8.8, 20.1).
        
        Args:
            prompt: The prompt string (user message)
            temperature: Temperature override (optional)
            max_tokens: Max tokens for response
            method_name: Java method being generated (for logging)
            paragraph_name: COBOL paragraph being converted (for logging)
            program_name: COBOL program name (for logging)
            tier: Prompt tier (for logging)
            system_prompt: Optional system prompt override. When provided, replaces
                the default system message. Used by Gate B to send the v2 12-rule
                system prompt from PromptBuilder.get_system_prompt().
            
        Returns:
            Generated code
        """
        temp = temperature if temperature is not None else self.temperature
        max_retries = 3
        backoff_delays = [1, 2, 4]  # seconds
        
        # Use caller-provided system prompt or fall back to default
        sys_msg = system_prompt or "You are a COBOL to Java conversion expert. Generate production-ready Java code."
        
        logger.debug(f"LLM.generate called: model={self.model}, max_tokens={max_tokens}, temp={temp}")

        for attempt in range(max_retries):
            start_time = time.time()
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": sys_msg},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=temp,
                    max_completion_tokens=max_tokens
                )
                
                duration_ms = (time.time() - start_time) * 1000
                response_content = response.choices[0].message.content

                # Retry on empty response
                if not response_content or not response_content.strip():
                    logger.warning(
                        f"LLM generate returned empty response (attempt {attempt + 1}/{max_retries})"
                    )
                    if attempt < max_retries - 1:
                        time.sleep(backoff_delays[attempt])
                        continue
                    raise LLMProviderError(
                        f"LLM provider {self.provider} returned empty response after {max_retries} retries"
                    )
                
                self.call_count += 1
                # Rough cost estimate
                self.estimated_cost += 0.10
                
                # Log the LLM call with full content
                log_llm_call(
                    prompt=prompt,
                    response=response_content,
                    model=self.model,
                    duration_ms=duration_ms,
                    temperature=temp,
                    max_tokens=max_tokens,
                    call_type="generate",
                    method_name=method_name,
                    paragraph_name=paragraph_name,
                    program_name=program_name,
                    tier=tier,
                    success=True,
                )
                
                logger.info(f"LLM generate completed: {duration_ms:.0f}ms, response_len={len(response_content)}")
                
                return response_content
            
            except LLMProviderError:
                raise
            except Exception as e:
                duration_ms = (time.time() - start_time) * 1000
                
                # Log failed call
                log_llm_call(
                    prompt=prompt,
                    response=None,
                    model=self.model,
                    duration_ms=duration_ms,
                    temperature=temp,
                    max_tokens=max_tokens,
                    call_type="generate",
                    method_name=method_name,
                    paragraph_name=paragraph_name,
                    program_name=program_name,
                    tier=tier,
                    success=False,
                    error=str(e),
                )
                
                logger.warning(f"LLM API error (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    time.sleep(backoff_delays[attempt])
                    continue
                raise LLMProviderError(
                    f"LLM provider {self.provider} failed after {max_retries} retries: {e}"
                ) from e
    
    def generate_method(self, method_def: dict, context: dict, tier: str) -> str:
        """
        Generate method implementation with LLM
        
        Args:
            method_def: Method definition
            context: Context including IR statements, entities, etc.
            tier: Prompt tier ('MINIMAL' | 'STANDARD' | 'FULL')
        
        Returns:
            Generated Java method code
        """
        from utils.prompt_builder import PromptBuilder
        
        method_name = method_def.get('name', 'unknown')
        paragraph_name = method_def.get('mapped_from_paragraph', 'unknown')
        program_name = context.get('program_name', 'unknown')
        
        logger.debug(f"generate_method: method={method_name}, paragraph={paragraph_name}, tier={tier}")
        
        # Build prompt
        prompt_builder = PromptBuilder()
        prompt = prompt_builder.build_prompt(method_def, context, tier)
        system_prompt = prompt_builder.get_system_prompt()
        
        # Call LLM with logging
        response = self._call_llm(
            prompt=prompt,
            method_name=method_name,
            paragraph_name=paragraph_name,
            program_name=program_name,
            tier=tier,
            system_prompt=system_prompt,
        )
        
        # Track metrics
        self.call_count += 1
        self.estimated_cost += self._estimate_cost(prompt, response, tier)
        
        return response
    
    def _call_llm(self, prompt: str, method_name: str = None, paragraph_name: str = None,
                  program_name: str = None, tier: str = None, call_type: str = "generate_method",
                  system_prompt: str = None) -> str:
        """
        Call LLM API with full logging. Dispatches to the correct provider.
        
        Args:
            prompt: The prompt to send
            method_name: Java method being generated (for logging)
            paragraph_name: COBOL paragraph (for logging)
            program_name: COBOL program name (for logging)
            tier: Prompt tier (for logging)
            call_type: Type of call (for logging)
            system_prompt: Optional system prompt override for the system message role
            
        Returns:
            LLM response content
        """
        if self.provider == 'bedrock':
            return self._call_llm_bedrock(prompt, self.model_id)
        elif self.provider in ('openai', 'azure'):
            return self._call_llm_openai_azure(
                prompt, method_name=method_name, paragraph_name=paragraph_name,
                program_name=program_name, tier=tier, call_type=call_type,
                system_prompt=system_prompt
            )
        else:
            raise ConfigurationError(f'Unknown LLM provider: {self.provider}')

    def _call_llm_openai_azure(self, prompt: str, method_name: str = None, paragraph_name: str = None,
                  program_name: str = None, tier: str = None, call_type: str = "generate_method",
                  system_prompt: str = None) -> str:
        """
        Call OpenAI or Azure OpenAI API with full logging.
        
        Retries up to 3 times with exponential backoff on timeout or empty
        response.  Raises LLMProviderError after all retries are exhausted
        (Req 8.8, 20.1).
        """
        max_retries = 3
        backoff_delays = [1, 2, 4]  # seconds

        # Use caller-provided system prompt or fall back to default
        sys_msg = system_prompt or """You are a COBOL to Java conversion expert specializing in business logic preservation.

CRITICAL PRIORITIES:
1. Convert ALL EVALUATE statements to if-else or switch - they contain business logic!
2. Preserve ALL business rules and conditions exactly as in COBOL
3. Maintain exact logic equivalence - no shortcuts or assumptions

COMMON PATTERNS:
- EVALUATE TRUE with WHEN conditions -> if-else chain
- EVALUATE variable with WHEN values -> switch statement  
- WHEN OTHER -> else or default clause
- Numeric comparisons -> BigDecimal.compareTo()
- NEVER skip EVALUATE - it's critical business logic!

EXAMPLE (Generic Tiered Logic):
COBOL:
    EVALUATE TRUE
        WHEN VALUE <= 100
            MOVE 'LOW' TO CATEGORY
        WHEN VALUE <= 500
            MOVE 'MEDIUM' TO CATEGORY
        WHEN OTHER
            MOVE 'HIGH' TO CATEGORY
    END-EVALUATE

Java (CORRECT):
    String category;
    if (value.compareTo(new BigDecimal("100")) <= 0) {
        category = "LOW";
    } else if (value.compareTo(new BigDecimal("500")) <= 0) {
        category = "MEDIUM";
    } else {
        category = "HIGH";
    }
    ctx.setCategory(category);

Generate production-ready Java code that preserves ALL business logic."""

        for attempt in range(max_retries):
            start_time = time.time()
            
            logger.debug(f"_call_llm: model={self.model}, call_type={call_type}, attempt={attempt + 1}/{max_retries}")
            
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": sys_msg},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=self.temperature,
                )
                
                duration_ms = (time.time() - start_time) * 1000
                response_content = response.choices[0].message.content

                # Retry on empty response
                if not response_content or not response_content.strip():
                    logger.warning(
                        f"LLM returned empty response (attempt {attempt + 1}/{max_retries})"
                    )
                    if attempt < max_retries - 1:
                        time.sleep(backoff_delays[attempt])
                        continue
                    raise LLMProviderError(
                        f"LLM provider {self.provider} returned empty response after {max_retries} retries"
                    )
                
                # Log the LLM call with full content
                log_llm_call(
                    prompt=prompt,
                    response=response_content,
                    model=self.model,
                    duration_ms=duration_ms,
                    temperature=self.temperature,
                    call_type=call_type,
                    method_name=method_name,
                    paragraph_name=paragraph_name,
                    program_name=program_name,
                    tier=tier,
                    success=True,
                )
                
                logger.info(f"LLM {call_type} completed: {duration_ms:.0f}ms, response_len={len(response_content)}")
                
                return response_content
            
            except LLMProviderError:
                raise
            except Exception as e:
                duration_ms = (time.time() - start_time) * 1000
                
                # Log failed call
                log_llm_call(
                    prompt=prompt,
                    response=None,
                    model=self.model,
                    duration_ms=duration_ms,
                    temperature=self.temperature,
                    call_type=call_type,
                    method_name=method_name,
                    paragraph_name=paragraph_name,
                    program_name=program_name,
                    tier=tier,
                    success=False,
                    error=str(e),
                )
                
                logger.warning(f"LLM API error (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    time.sleep(backoff_delays[attempt])
                    continue
                raise LLMProviderError(
                    f"LLM provider {self.provider} failed after {max_retries} retries: {e}"
                ) from e
    
    def _call_llm_bedrock(self, prompt: str, model_id: str) -> str:
        """
        Call AWS Bedrock invoke_model API with retry logic.
        
        Uses Messages API format mapping. Retries up to 3 times with exponential
        backoff on timeout or empty response. Raises LLMProviderError on exhaustion.
        
        Args:
            prompt: The prompt to send
            model_id: Bedrock model identifier (e.g. 'anthropic.claude-v2')
            
        Returns:
            LLM response completion text
        """
        import boto3

        max_retries = 3
        backoff_delays = [1, 2, 4]  # seconds

        for attempt in range(max_retries):
            start_time = time.time()
            try:
                client = boto3.client('bedrock-runtime')
                body = json.dumps({
                    'prompt': f'\n\nHuman: {prompt}\n\nAssistant:',
                    'max_tokens_to_sample': self.max_tokens,
                    'temperature': self.temperature,
                })
                response = client.invoke_model(
                    modelId=model_id, body=body,
                    contentType='application/json', accept='application/json'
                )
                result = json.loads(response['body'].read())
                duration_ms = (time.time() - start_time) * 1000

                completion = result.get('completion', '')

                # Retry on empty response
                if not completion or not completion.strip():
                    logger.warning(
                        f"Bedrock returned empty response (attempt {attempt + 1}/{max_retries})"
                    )
                    if attempt < max_retries - 1:
                        time.sleep(backoff_delays[attempt])
                        continue
                    raise LLMProviderError(
                        f"Bedrock model {model_id} returned empty response after {max_retries} retries"
                    )

                # Record token usage
                self._record_usage(
                    input_tokens=result.get('usage', {}).get('input_tokens', 0),
                    output_tokens=result.get('usage', {}).get('output_tokens', 0),
                )

                self.call_count += 1
                logger.info(
                    f"Bedrock call completed: {duration_ms:.0f}ms, "
                    f"model={model_id}, response_len={len(completion)}"
                )
                return completion

            except LLMProviderError:
                raise
            except Exception as e:
                duration_ms = (time.time() - start_time) * 1000
                logger.warning(
                    f"Bedrock call failed (attempt {attempt + 1}/{max_retries}): {e}"
                )
                if attempt < max_retries - 1:
                    time.sleep(backoff_delays[attempt])
                    continue
                raise LLMProviderError(
                    f"Bedrock model {model_id} failed after {max_retries} retries: {e}"
                ) from e

    def _record_usage(self, input_tokens: int, output_tokens: int) -> None:
        """
        Record token usage for cost tracking.
        
        Args:
            input_tokens: Number of input tokens consumed
            output_tokens: Number of output tokens generated
        """
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        logger.debug(
            f"Token usage: input={input_tokens}, output={output_tokens}, "
            f"cumulative_input={self.total_input_tokens}, cumulative_output={self.total_output_tokens}"
        )

    def _estimate_cost(self, prompt: str, response: str, tier: str) -> float:
        """Estimate cost based on tier"""
        # Rough estimates based on token counts
        tier_costs = {
            'MINIMAL': 0.04,
            'STANDARD': 0.10,
            'FULL': 0.20,
            'FULL_WITH_REFACTORING': 0.30
        }
        return tier_costs.get(tier, 0.10)
