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
            status = "ok" if getattr(self, "_last_had_key", self.api_key) else "offline"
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
        self._explicit_provider = provider.lower() if provider is not None else None
        self.provider = (provider or config.llm_provider).lower()
        self.last_usage = {}
        self._explicit_api_key = api_key
        self._last_had_key = False
        if api_key is not None:
            self.api_key = api_key
        elif self.provider == "gemini":
            chaves = config.all_gemini_keys()
            self.api_key = chaves[0] if chaves else None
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

    def _resolve_provider(self, model: str) -> str:
        """Roteamento híbrido: modelos com '/' vão para OpenRouter; sem '/' vão para Gemini."""
        if self._explicit_provider is not None:
            return self._explicit_provider
        if "/" in (model or ""):
            if config.openrouter_api_key or self.provider == "openrouter":
                return "openrouter"
            return self.provider
        if config.all_gemini_keys():
            return "gemini"
        if config.openrouter_api_key:
            return "openrouter"
        return self.provider

    @measure_call
    async def generate(
        self,
        model: str,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.3,
        max_tokens: Optional[int] = None,
        fallback_model: Optional[str] = None
    ) -> str:
        """Gera texto via o provedor configurado (híbrido por modelo), com retries e fallback resiliente."""
        effective_provider = self._resolve_provider(model)
        if self._explicit_api_key is not None:
            effective_key = self._explicit_api_key
        elif effective_provider == "gemini":
            chaves = config.all_gemini_keys()
            effective_key = chaves[0] if chaves else None
        else:
            effective_key = config.openrouter_api_key

        self._last_had_key = bool(effective_key)
        if not effective_key:
            # Modo offline / mock quando chave não estiver configurada
            return f"[Modo Offline Heurístico] Síntese gerada para o modelo {model}:\n{prompt[:300]}..."

        messages: List[Dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        if effective_provider == "gemini":
            return await self._generate_gemini(
                model, prompt, system_prompt, temperature, max_tokens
            )

        openrouter_base = self.base_url if (self._explicit_provider == "openrouter" or self.provider != "gemini") else "https://openrouter.ai/api/v1"
        return await self._call_openrouter(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            fallback_model=fallback_model,
            api_key=effective_key,
            base_url=openrouter_base,
        )

    async def _call_openrouter(
        self,
        *,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float,
        max_tokens: Optional[int] = None,
        fallback_model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: str = "https://openrouter.ai/api/v1",
    ) -> str:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None and max_tokens > 0:
            payload["max_tokens"] = max_tokens
        headers = dict(self.headers)
        chave = api_key or self.api_key
        if chave:
            headers["Authorization"] = f"Bearer {chave}"
        endpoint = f"{(self.base_url if api_key is None and self.provider != 'gemini' else base_url).rstrip('/')}/chat/completions"

        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                    response = await client.post(endpoint, json=payload, headers=headers)
                    if response.status_code == 402:
                        err_text = response.text
                        afford_match = re.search(r'can only afford (\d+)', err_text)
                        if afford_match:
                            afford_tokens = int(afford_match.group(1))
                            novo_max = max(350, afford_tokens - 50)
                            if payload.get("max_tokens") is None or novo_max < payload["max_tokens"]:
                                payload["max_tokens"] = novo_max
                                await asyncio.sleep(0.5)
                                continue
                    response.raise_for_status()
                    data = response.json()

                    choices = data.get("choices", [])
                    if choices:
                        msg = choices[0].get("message", {})
                        raw_content = msg.get("content") or msg.get("reasoning_content") or msg.get("reasoning") or msg.get("refusal") or ""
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
                raise RuntimeError(f"Falha na chamada LLM para o modelo {model}: {e}")

        return ""

    async def _generate_gemini(
        self,
        model: str,
        prompt: str,
        system_prompt: Optional[str],
        temperature: float,
        max_tokens: Optional[int] = None,
    ) -> str:
        target_model = (config.gemini_model or model) if "/" in model else model
        gen_config: Dict[str, Any] = {
            "temperature": temperature,
        }
        if max_tokens is not None and max_tokens > 0:
            gen_config["maxOutputTokens"] = max_tokens
        thinking_level = (config.gemini_thinking_level or "").strip().upper()
        if thinking_level and any(p in target_model for p in ("gemini-2.5", "gemini-3", "gemini-4")):
            gen_config["thinkingConfig"] = {"thinkingLevel": thinking_level}

        contents = [{"role": "user", "parts": [{"text": prompt}]}]
        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": gen_config,
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        chaves_gemini = [self.api_key] if self.api_key else []
        if self._explicit_api_key is None:
            for k in config.all_gemini_keys():
                if k not in chaves_gemini:
                    chaves_gemini.append(k)

        endpoint = f"{self.base_url}/models/{target_model}:generateContent"
        last_error: Exception | None = None
        for chave in chaves_gemini:
            for attempt in range(2):
                try:
                    async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                        response = await client.post(endpoint, params={"key": chave}, json=payload, headers=self.headers)
                        if response.is_error:
                            detail = response.text[:500]
                            err = RuntimeError(f"HTTP {response.status_code} do Gemini: {detail}")
                            if response.status_code in (401, 403, 429):
                                last_error = err
                                break
                            raise err
                        data = response.json()
                        candidates = data.get("candidates", [])
                        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
                        content = "".join(part.get("text", "") for part in parts).strip()
                        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
                        if content:
                            self.last_usage = {"model": data.get("modelVersion") or target_model,
                                               "tokens": (data.get("usageMetadata") or {}).get("totalTokenCount")}
                            return content
                        raise RuntimeError(f"Payload Gemini sem texto válido: {data}")
                except Exception as exc:
                    last_error = exc
                    if attempt == 0:
                        await asyncio.sleep(0.5)

        openrouter_key = config.openrouter_api_key
        if openrouter_key:
            messages: List[Dict[str, str]] = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})
            for fb_model in (config.fallback_gpt_model, config.fallback_deepseek_model):
                if not fb_model:
                    continue
                try:
                    return await self._call_openrouter(
                        model=fb_model,
                        messages=messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        api_key=openrouter_key,
                    )
                except Exception as fb_exc:
                    last_error = fb_exc

        raise RuntimeError(f"Falha na chamada Gemini para o modelo {model}: {last_error}")
