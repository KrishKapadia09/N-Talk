import asyncio
import json
import logging
from typing import AsyncGenerator, Optional

import aiohttp
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)

from app.core.config import settings
from app.utils.errors import LLMError

logger = logging.getLogger(__name__)


class OllamaService:
    def __init__(self):
        self.base_url = settings.OLLAMA_BASE_URL
        self.api_key = settings.OLLAMA_API_KEY
        self.model = settings.OLLAMA_MODEL_NAME
        self.timeout = settings.OLLAMA_TIMEOUT
    
    @retry(
        stop=stop_after_attempt(settings.RETRY_ATTEMPTS),
        wait=wait_exponential(multiplier=settings.RETRY_MULTIPLIER, min=settings.RETRY_MIN_WAIT, max=settings.RETRY_MAX_WAIT),
        retry=retry_if_exception_type((aiohttp.ClientError, asyncio.TimeoutError)),
    )
    async def generate(
        self,
        prompt: str,
        system_prompt: str,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        think: Optional[bool] = None,
    ) -> str:
        """
        Generate response from Ollama with retry logic and timeout.
        
        Args:
            prompt: User prompt
            system_prompt: System instruction
            temperature: Controls randomness (0.0-1.0)
            max_tokens: Maximum tokens to generate
            think: For reasoning-capable models (e.g. gpt-oss), whether to
                spend tokens on a hidden reasoning pass before answering.
                Pass False for short/simple tasks — with a small max_tokens
                budget, a reasoning model can burn the whole budget on
                thinking and return an empty final `response`. Left as None
                (Ollama's default) for calls that already use a generous
                max_tokens and want full reasoning quality.
            
        Returns:
            Generated response text
            
        Raises:
            LLMError: If generation fails
        """
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty")
        
        if not system_prompt or not system_prompt.strip():
            raise ValueError("System prompt cannot be empty")
        
        if not 0.0 <= temperature <= 1.0:
            temperature = max(0.0, min(1.0, temperature))
        
        headers = {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json'
        }
        
        payload = {
            "model": self.model,
            "prompt": prompt,
            "system": system_prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                # Ollama defaults to a small context window (often 2048-4096
                # tokens depending on model) if this isn't set explicitly.
                # A growing conversation history plus a large schema plus a
                # multi-CTE query can blow past that silently, truncating
                # the prompt and producing garbage or "context size" errors.
                "num_ctx": getattr(settings, "OLLAMA_NUM_CTX", 8192),
            }
        }
        
        if max_tokens and max_tokens > 0:
            payload["options"]["num_predict"] = max_tokens

        if think is not None:
            payload["think"] = think
        
        # Construct URL with /api/generate endpoint
        url = f"{self.base_url.rstrip('/')}/api/generate"
        
        logger.debug(f"Ollama request - Model: {self.model}, Prompt length: {len(prompt)}")
        
        try:
            from app.utils.http_client import get_http_session
            session = get_http_session()
            async with session.post(
                url,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=self.timeout)
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    logger.error(f"Ollama API error ({response.status}): {error_text}")
                    raise LLMError(f"API returned status {response.status}: {error_text}")
                
                try:
                    result = await response.json()
                except Exception as e:
                    logger.error(f"Failed to parse Ollama response: {str(e)}")
                    raise LLMError(f"Invalid response format: {str(e)}")
                
                response_text = result.get('response', '').strip()
                
                if not response_text:
                    logger.warning("Ollama returned empty response")
                    raise LLMError("Empty response from LLM")
                
                logger.debug(f"Ollama response length: {len(response_text)}")
                return response_text

                    
        except aiohttp.ClientConnectionError as e:
            logger.error(f"Cannot connect to Ollama at {self.base_url}: {str(e)}")
            raise LLMError(f"Cannot connect to Ollama service: {str(e)}")
        except asyncio.TimeoutError as e:
            logger.error(f"Ollama request timeout ({self.timeout}s): {str(e)}")
            raise LLMError(f"Request timeout: {str(e)}")
        except Exception as e:
            logger.error(f"Ollama generation error: {str(e)}")
            raise LLMError(f"Generation failed: {str(e)}")

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
    ) -> AsyncGenerator[str, None]:
        """Stream response text from Ollama as it is generated."""
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        if not system_prompt or not system_prompt.strip():
            raise ValueError("System prompt cannot be empty")

        if not 0.0 <= temperature <= 1.0:
            temperature = max(0.0, min(1.0, temperature))

        headers = {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json'
        }

        payload = {
            "model": self.model,
            "prompt": prompt,
            "system": system_prompt,
            "stream": True,
            "options": {
                "temperature": temperature,
                "num_ctx": getattr(settings, "OLLAMA_NUM_CTX", 8192),
            },
        }

        if max_tokens and max_tokens > 0:
            payload["options"]["num_predict"] = max_tokens

        url = f"{self.base_url.rstrip('/')}/api/generate"

        logger.info(f"[OLLAMA] stream start url={url} model={self.model} prompt_len={len(prompt)}")

        chunk_count = 0
        try:
            from app.utils.http_client import get_http_session

            session = get_http_session()
            async with session.post(
                url,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=self.timeout),
            ) as response:
                logger.info(f"[OLLAMA] response status={response.status}")
                if response.status != 200:
                    error_text = await response.text()
                    logger.error(f"Ollama API stream error ({response.status}): {error_text}")
                    raise LLMError(f"API returned status {response.status}: {error_text}")

                async for raw_line in response.content:
                    if not raw_line:
                        continue

                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line:
                        continue

                    for candidate in line.splitlines():
                        candidate = candidate.strip()
                        if not candidate:
                            continue

                        try:
                            payload_data = json.loads(candidate)
                        except json.JSONDecodeError:
                            logger.warning(f"[OLLAMA] non-JSON line skipped: {candidate[:200]}")
                            continue

                        chunk = payload_data.get("response") or ""
                        if chunk:
                            chunk_count += 1
                            yield chunk

                        if payload_data.get("done"):
                            logger.info(f"[OLLAMA] stream done=true, chunk_count={chunk_count}")
                            return

                # Loop exhausted without a done=true payload. Ollama closed the
                # connection early (crash, OOM, upstream proxy timeout, etc).
                # Previously this returned silently -> caller got zero chunks,
                # no exception, and quietly saved/sent an empty response.
                logger.error(
                    f"[OLLAMA] stream ended WITHOUT done=true (connection closed early), "
                    f"chunk_count={chunk_count}"
                )
                if chunk_count == 0:
                    raise LLMError(
                        "Ollama closed the stream with no data and no done signal "
                        "(check ollama server logs / OLLAMA_TIMEOUT / model status)"
                    )

        except aiohttp.ClientConnectionError as e:
            logger.error(f"Cannot connect to Ollama at {self.base_url}: {str(e)}")
            raise LLMError(f"Cannot connect to Ollama service: {str(e)}")
        except asyncio.TimeoutError as e:
            logger.error(f"Ollama stream timeout ({self.timeout}s): {str(e)}")
            raise LLMError(f"Request timeout: {str(e)}")
        except Exception as e:
            logger.error(f"Ollama stream generation error: {str(e)}")