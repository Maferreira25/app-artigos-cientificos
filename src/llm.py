import re
import asyncio
import time
from contextvars import ContextVar
from functools import wraps
import httpx
from typing import Optional, Dict, Any, List
from src.config import config

usage_reporter = ContextVar("usage_reporter", default=None)


def measure_call(generate):
    @wraps(generate)
    async def measured(self, model, *args, **kwargs):
        self.last_usage = {}
        start = time.monotonic()
        status = "erro"
        try:
            result = await generate(self, model, *args, **kwargs)
            status = "ok" if self.api_key else "offline"
            return result
        finally:
            report = usage_reporter.get()
            if report:
                report({"requested_model": model, "model": self.last_usage.get("model"),
                        "tokens": self.last_usage.get("tokens"), "status": status,
                        "seconds": round(time.monotonic()-start, 2)})
    return measured


class LlmClient:
    """Cliente unificado para OpenRouter e Gemini, com fallback offline."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 120.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        provider: Optional[str] = None,
    ):
        self.provider = (provider or config.llm_provider).lower()
        self.last_usage = {}
        if api_key is not None:
            self.api_key = api_key
        elif self.provider == "gemini":
            self.api_key = config.gemini_api_key
        else:
            self.api_key = config.openrouter_api_key
        default_base_url = config.gemini_base_url if self.provider == "gemini" else "https://openrouter.ai/api/v1"
        self.base_url = (base_url or default_base_url).rstrip("/")
        self.timeout = timeout
        self.transport = transport
        # Headers HTTP devem ser estritamente ASCII
        self.headers = {
            "Content-Type": "application/json",
            "HTTP-Referer": "https://app-artigos-cientificos.local",
            "X-Title": "Pipeline Autonomo de Teses e Artigos - Stricto Sensu"
        }
        if self.api_key and self.provider != "gemini":
            self.headers["Authorization"] = f"Bearer {self.api_key}"

    @measure_call
    async def generate(
        self,
        model: str,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.3,
        max_tokens: int = 4000,
        fallback_model: Optional[str] = None
    ) -> str:
        """Gera texto via o provedor configurado, com retries e fallback resiliente."""
        if not self.api_key:
            # Modo offline / mock quando chave não estiver configurada
            return f"[Modo Offline Heurístico] Síntese gerada para o modelo {model}:\n{prompt[:300]}..."

        messages: List[Dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        if self.provider == "gemini":
            return await self._generate_gemini(
                model, prompt, system_prompt, temperature, max_tokens
            )

        payload = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        endpoint = f"{self.base_url}/chat/completions"

        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                    response = await client.post(endpoint, json=payload, headers=self.headers)
                    if response.status_code == 402:
                        err_text = response.text
                        afford_match = re.search(r'can only afford (\d+)', err_text)
                        if afford_match:
                            afford_tokens = int(afford_match.group(1))
                            novo_max = max(350, afford_tokens - 50)
                            if novo_max < payload.get("max_tokens", 4000):
                                payload["max_tokens"] = novo_max
                                await asyncio.sleep(0.5)
                                continue
                    response.raise_for_status()
                    data = response.json()

                    choices = data.get("choices", [])
                    if choices:
                        msg = choices[0].get("message", {})
                        raw_content = msg.get("content") or msg.get("reasoning_content") or msg.get("reasoning") or msg.get("refusal") or ""
                        # Remove blocos de raciocinio interno (<think>...</think>) do texto final se presentes
                        content = re.sub(r'<think>.*?</think>', '', raw_content, flags=re.DOTALL).strip()
                        if content:
                            self.last_usage = {"model": data.get("model") or payload["model"],
                                               "tokens": (data.get("usage") or {}).get("total_tokens")}
                            return content
                    raise RuntimeError(f"Payload de resposta sem 'content' válido retornado pela API: {data}")
            except Exception as e:
                if attempt == 0 and fallback_model and fallback_model != payload.get("model"):
                    payload["model"] = fallback_model
                    await asyncio.sleep(1.0)
                    continue
                if attempt < 2:
                    await asyncio.sleep(1.0)
                    continue
                # Se falhar após retries, levanta erro descritivo
                raise RuntimeError(f"Falha na chamada LLM para o modelo {model}: {e}")

        return ""

    async def _generate_gemini(
        self,
        model: str,
        prompt: str,
        system_prompt: Optional[str],
        temperature: float,
        max_tokens: int,
    ) -> str:
        contents = [{"role": "user", "parts": [{"text": prompt}]}]
        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        endpoint = f"{self.base_url}/models/{model}:generateContent"
        params = {"key": self.api_key}
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                    response = await client.post(endpoint, params=params, json=payload, headers=self.headers)
                    if response.is_error:
                        detail = response.text[:500]
                        raise RuntimeError(f"HTTP {response.status_code} do Gemini: {detail}")
                    data = response.json()
                    candidates = data.get("candidates", [])
                    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
                    content = "".join(part.get("text", "") for part in parts).strip()
                    content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
                    if content:
                        self.last_usage = {"model": data.get("modelVersion") or model,
                                           "tokens": (data.get("usageMetadata") or {}).get("totalTokenCount")}
                        return content
                    raise RuntimeError(f"Payload Gemini sem texto válido: {data}")
            except Exception as exc:
                last_error = exc
                if attempt < 2:
                    await asyncio.sleep(1.0)
        raise RuntimeError(f"Falha na chamada Gemini para o modelo {model}: {last_error}")
