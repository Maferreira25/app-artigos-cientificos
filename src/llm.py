import asyncio
import hashlib
import math
import re
import time
from contextvars import ContextVar
from functools import wraps
from typing import Any

import httpx

from src.config import ASTRA_CACHE_MODELS, config

usage_reporter = ContextVar("usage_reporter", default=None)


async def gather_reviews(model, review, items, *, return_exceptions=False):
    """No Astra, a primeira avaliação real grava o prefixo antes das demais."""
    pending = list(items)
    first = []
    if model in ASTRA_CACHE_MODELS and len(pending) > 1:
        first = await asyncio.gather(review(*pending[0]), return_exceptions=return_exceptions)
        pending = pending[1:]
    return first + await asyncio.gather(
        *(review(*item) for item in pending), return_exceptions=return_exceptions
    )


def _astra_cache(messages, prefix):
    # Sem marcador, o modo explícito evita pagar pela gravação de entradas de uso único.
    options = {"prompt_cache_options": {"mode": "explicit"}}
    if prefix is None:
        return options
    if not isinstance(prefix, str) or not prefix.strip():
        raise ValueError("O prefixo do cache deve ser um texto não vazio.")
    prompt = messages[-1]["content"]
    if not prompt.startswith(prefix) or len(prefix) == len(prompt):
        raise ValueError("O cache exige um prefixo comum seguido da tarefa específica.")
    key = hashlib.sha256(prefix.encode("utf-8")).hexdigest()
    blocks = [
        {"type": "text", "text": prefix, "prompt_cache_breakpoint": {"mode": "explicit"}},
        {"type": "text", "text": prompt[len(prefix):]},
    ]
    return {**options, "prompt_cache_key": key,
            "messages": [*messages[:-1], {**messages[-1], "content": blocks}]}


def _openrouter_usage(data, model):
    usage = data.get("usage")
    if not isinstance(usage, dict):
        usage = {}

    def count(value):
        return value if type(value) is int and value >= 0 else None

    result = {"model": data.get("model") or model, "tokens": count(usage.get("total_tokens"))}
    cost = usage.get("cost")
    if type(cost) in (int, float) and 0 <= cost < math.inf:
        result["cost_usd"] = cost
    prompt = count(usage.get("prompt_tokens"))
    details = usage.get("prompt_tokens_details")
    if prompt is not None:
        result["prompt_tokens"] = prompt
        if isinstance(details, dict):
            for field in ("cached_tokens", "cache_write_tokens"):
                value = count(details.get(field))
                if value is not None and value <= prompt:
                    result[field] = value
    return result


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
                usage = self.last_usage if status == "ok" else {}
                report({"requested_model": model, "model": None, "tokens": None, **usage, "status": status,
                        "seconds": round(time.monotonic()-start, 2)})
    return measured


class RespostaTruncada(RuntimeError):
    """O provedor interrompeu a geração antes de entregar a resposta completa."""


class LlmClient:
    """Cliente unificado para OpenRouter e Gemini, com fallback offline."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
        provider: str | None = None,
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
        if self._explicit_provider is not None or self._explicit_api_key is not None:
            # Uma credencial explícita pertence apenas ao provedor escolhido no construtor.
            return self.provider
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
        system_prompt: str | None = None,
        temperature: float = 0.3,
        max_tokens: int | None = None,
        fallback_model: str | None = None,
        response_format: dict[str, Any] | None = None,
        require_model: bool = False,
        cache_prefix: str | None = None,
    ) -> str:
        """Gera texto via o provedor configurado (híbrido por modelo), com retries e fallback resiliente."""
        effective_provider = self._resolve_provider(model)
        if require_model and (effective_provider != "openrouter" or fallback_model):
            raise ValueError("A banca independente exige OpenRouter sem modelo substituto.")
        if self._explicit_api_key is not None:
            effective_key = self._explicit_api_key
        elif effective_provider == "gemini":
            chaves = config.all_gemini_keys()
            effective_key = chaves[0] if chaves else None
        else:
            effective_key = config.openrouter_api_key

        self._last_had_key = bool(effective_key)
        if not effective_key:
            if require_model:
                raise RuntimeError("Chave ausente para a banca independente.")
            # Modo offline / mock quando chave não estiver configurada
            return f"[Modo Offline Heurístico] Síntese gerada para o modelo {model}:\n{prompt[:300]}..."

        messages: list[dict[str, str]] = []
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
            response_format=response_format,
            require_model=require_model,
            cache_prefix=cache_prefix,
        )

    async def _call_openrouter(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int | None = None,
        fallback_model: str | None = None,
        api_key: str | None = None,
        base_url: str = "https://openrouter.ai/api/v1",
        response_format: dict[str, Any] | None = None,
        require_model: bool = False,
        cache_prefix: str | None = None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
        }
        if max_tokens is not None and max_tokens > 0:
            payload["max_tokens"] = max_tokens
        if model.startswith("anthropic/claude-"):
            payload["max_tokens"] = max(payload.get("max_tokens") or 0, 64000)
        if response_format is not None:
            payload["response_format"] = response_format
        headers = dict(self.headers)
        chave = api_key or self.api_key
        if chave:
            headers["Authorization"] = f"Bearer {chave}"
        endpoint = f"{(self.base_url if api_key is None and self.provider != 'gemini' else base_url).rstrip('/')}/chat/completions"

        for attempt in range(3):
            # Astra e Opus 5.5 não aceitam temperatura. Reavaliar após cada troca de modelo.
            if payload["model"] in ASTRA_CACHE_MODELS:
                params = _astra_cache(messages, cache_prefix)
            elif payload["model"] == "anthropic/claude-opus-5.5":
                params = {}
            elif payload["model"] == "google/gemini-4-carbon":
                params = {"temperature": temperature, "reasoning": {"effort": "medium"}}
            else:
                params = {"temperature": temperature}
            try:
                async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                    response = await client.post(endpoint, json={**payload, **params}, headers=headers)
                    if response.status_code == 402 and attempt == 0:
                        err_text = response.text
                        afford_match = re.search(r'can only afford (\d+)', err_text)
                        if afford_match:
                            afford_tokens = int(afford_match.group(1))
                            novo_max = int(afford_tokens * 0.8)
                            if novo_max >= 350 and novo_max < payload.get("max_tokens", float("inf")):
                                payload["max_tokens"] = novo_max
                                await asyncio.sleep(0.5)
                                continue
                    response.raise_for_status()
                    data = response.json()

                    if require_model and not re.fullmatch(
                        re.escape(model) + r"(?:-\d{4}-\d{2}-\d{2})?", str(data.get("model") or "")
                    ):
                        raise RuntimeError("O provedor não confirmou o modelo independente solicitado.")
                    choices = data.get("choices", [])
                    content = ""
                    if choices:
                        if choices[0].get("finish_reason") == "length":
                            raise RespostaTruncada("Resposta interrompida pelo limite de tokens")
                        msg = choices[0].get("message", {})
                        raw_content = msg.get("content") or msg.get("refusal") or ""
                        content = re.sub(r'<think>.*?</think>', '', raw_content, flags=re.DOTALL).strip()
                    if not content:
                        raise RuntimeError("Payload de resposta sem conteúdo final válido")
                # O fechamento assíncrono do transporte pode intercalar chamadas do mesmo cliente.
                self.last_usage = _openrouter_usage(data, payload["model"])
                return content
            except Exception as e:
                if require_model and isinstance(e, RuntimeError):
                    raise
                if attempt < 2 and fallback_model and fallback_model != payload.get("model"):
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
        system_prompt: str | None,
        temperature: float,
        max_tokens: int | None = None,
    ) -> str:
        target_model = (config.gemini_model or model) if "/" in model else model
        gen_config: dict[str, Any] = {
            "temperature": temperature,
        }
        if max_tokens is not None and max_tokens > 0:
            gen_config["maxOutputTokens"] = max_tokens
        thinking_level = (config.gemini_thinking_level or "").strip().upper()
        if thinking_level and any(p in target_model for p in ("gemini-2.5", "gemini-3", "gemini-4")):
            gen_config["thinkingConfig"] = {"thinkingLevel": thinking_level}

        contents = [{"role": "user", "parts": [{"text": prompt}]}]
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": gen_config,
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        chaves_gemini = ([self._explicit_api_key] if self._explicit_api_key is not None
                         else config.all_gemini_keys())
        base = self.base_url if self.provider == "gemini" else config.gemini_base_url.rstrip("/")
        endpoint = f"{base}/models/{target_model}:generateContent"
        headers = {k: v for k, v in self.headers.items() if k.lower() != "authorization"}
        last_error: Exception | None = None
        for chave in chaves_gemini:
            for attempt in range(2):
                try:
                    async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                        response = await client.post(endpoint, json=payload, headers={**headers, "x-goog-api-key": chave})
                        if response.is_error:
                            err = RuntimeError(f"HTTP {response.status_code} do Gemini")
                            if response.status_code in (401, 403, 429):
                                last_error = err
                                break
                            raise err
                        data = response.json()
                        candidates = data.get("candidates", [])
                        if candidates and candidates[0].get("finishReason") == "MAX_TOKENS":
                            raise RuntimeError("Resposta interrompida pelo limite de tokens")
                        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
                        content = "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()
                        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
                        if content:
                            self.last_usage = {"model": data.get("modelVersion") or target_model,
                                               "tokens": (data.get("usageMetadata") or {}).get("totalTokenCount")}
                            return content
                        raise RuntimeError("Payload Gemini sem texto válido")
                except Exception as exc:
                    last_error = exc
                    if attempt == 0:
                        await asyncio.sleep(0.5)

        openrouter_key = config.openrouter_api_key
        if openrouter_key:
            messages: list[dict[str, str]] = []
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
