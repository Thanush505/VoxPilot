"""OpenRouter BYOK Provider Adapter using httpx REST API (Phase 8E)."""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, List, Optional

import httpx

from backend.ai.providers.base import (
    AIProviderError,
    AIProviderRequest,
    AIProviderResponse,
    PROVIDER_BYOK,
    ProviderAuthenticationError,
    ProviderCancelledError,
    ProviderCapabilities,
    ProviderConfigurationError,
    ProviderHealth,
    ProviderModelInfo,
    ProviderNotConfiguredError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from backend.ai.providers.credentials import sanitize_secret
from backend.automation.emergency_stop import get_shared_emergency_stop_manager

logger = logging.getLogger(__name__)

DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "openai/gpt-4.1"
DEFAULT_OPENROUTER_TIMEOUT_SECONDS = 45.0
CATALOGUE_CACHE_TTL_SECONDS = 300.0

# Offline starter suggestions only — never restricts manual model ID entry or live catalogue discovery.
STARTER_OPENROUTER_MODELS: List[ProviderModelInfo] = [
    ProviderModelInfo(
        id="openai/gpt-4.1",
        name="OpenAI: GPT-4.1",
        context_length=1047576,
        supports_structured_output=True,
    ),
    ProviderModelInfo(
        id="openai/gpt-4o-mini",
        name="OpenAI: GPT-4o mini",
        context_length=128000,
        supports_structured_output=True,
    ),
    ProviderModelInfo(
        id="anthropic/claude-3.7-sonnet",
        name="Anthropic: Claude 3.7 Sonnet",
        context_length=200000,
        supports_structured_output=True,
    ),
    ProviderModelInfo(
        id="google/gemini-2.5-flash",
        name="Google: Gemini 2.5 Flash",
        context_length=1048576,
        supports_structured_output=True,
    ),
    ProviderModelInfo(
        id="meta-llama/llama-3.3-70b-instruct",
        name="Meta: Llama 3.3 70B Instruct",
        context_length=131072,
        supports_structured_output=True,
    ),
    ProviderModelInfo(
        id="deepseek/deepseek-chat-v3-0324",
        name="DeepSeek: Chat V3 0324",
        context_length=163840,
        supports_structured_output=True,
    ),
]


class OpenRouterBYOKAdapter:
    """Direct REST adapter for OpenRouter (https://openrouter.ai/api/v1)."""

    vendor = "openrouter"
    display_name = "OpenRouter"
    capabilities = ProviderCapabilities(
        streaming=False,
        structured_output=True,
        tool_calling=False,
        vision=False,
        local_only=False,
    )

    def __init__(
        self,
        base_url: str = DEFAULT_OPENROUTER_BASE_URL,
        default_timeout_seconds: float = DEFAULT_OPENROUTER_TIMEOUT_SECONDS,
        client_factory: Optional[Callable[[float], httpx.Client]] = None,
        app_referer: str = "https://voxpilot.local",
        app_title: str = "VoxPilot",
    ) -> None:
        self.base_url = (base_url or DEFAULT_OPENROUTER_BASE_URL).rstrip("/")
        self.default_timeout_seconds = max(1.0, float(default_timeout_seconds))
        self._client_factory = client_factory
        self.app_referer = app_referer
        self.app_title = app_title
        self._cached_models: Optional[List[ProviderModelInfo]] = None
        self._cache_expires_at: float = 0.0

    def _create_client(self, timeout_seconds: float) -> httpx.Client:
        timeout = max(1.0, float(timeout_seconds))
        if self._client_factory is not None:
            return self._client_factory(timeout)
        return httpx.Client(timeout=timeout)

    def _build_headers(self, api_key: Optional[str] = None) -> Dict[str, str]:
        headers: Dict[str, str] = {
            "Content-Type": "application/json",
            "HTTP-Referer": self.app_referer,
            "X-Title": self.app_title,
        }
        cleaned = (api_key or "").strip()
        if cleaned:
            headers["Authorization"] = f"Bearer {cleaned}"
        return headers

    @staticmethod
    def _extract_error_details(response: httpx.Response, api_key: str) -> tuple[str, str]:
        code = ""
        message = ""
        try:
            payload = response.json()
            err = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(err, dict):
                code = str(err.get("code") or err.get("type") or "").strip()
                message = str(err.get("message") or "").strip()
            elif isinstance(err, str):
                message = err.strip()
        except Exception:
            message = (response.text or "").strip()
        return code, sanitize_secret(message, api_key)[:320]

    def _raise_for_http_error(self, response: httpx.Response, api_key: str) -> None:
        status = response.status_code
        _code, detail = self._extract_error_details(response, api_key)
        lower_detail = detail.lower()

        if status in (401, 403):
            raise ProviderAuthenticationError(
                "OpenRouter authentication failed. Check that your API key is valid and active."
            )
        if status == 402:
            raise ProviderUnavailableError(
                "OpenRouter insufficient credits. Top up your OpenRouter balance or switch API keys."
            )
        if status == 429:
            raise ProviderUnavailableError(
                "OpenRouter rate limit reached. Please wait a moment and try again."
            )
        if status in (400, 404):
            if "model" in lower_detail and ("not found" in lower_detail or "invalid" in lower_detail or "no endpoints" in lower_detail):
                raise ProviderConfigurationError(
                    f"Invalid or unavailable OpenRouter model ID: {detail}"
                )
            if "response_format" in lower_detail or "json" in lower_detail or "unsupported" in lower_detail or "not support" in lower_detail:
                raise ProviderConfigurationError(
                    f"Selected OpenRouter model does not support the requested capability: {detail}"
                )
            msg = detail or f"OpenRouter rejected the request (HTTP {status})."
            raise ProviderConfigurationError(msg)
        if status >= 500:
            raise ProviderUnavailableError(
                f"OpenRouter service is temporarily unavailable (HTTP {status})."
            )
        raise AIProviderError(
            f"OpenRouter request failed (HTTP {status}): {detail or 'Unexpected response.'}"
        )

    @staticmethod
    def _parse_model_entry(item: Dict[str, Any]) -> Optional[ProviderModelInfo]:
        model_id = str(item.get("id") or "").strip()
        if not model_id:
            return None
        name = str(item.get("name") or model_id).strip() or model_id
        raw_ctx = item.get("context_length")
        context_length = int(raw_ctx) if isinstance(raw_ctx, (int, float)) and raw_ctx > 0 else None

        desc_raw = item.get("description")
        description = str(desc_raw).strip()[:220] if isinstance(desc_raw, str) and desc_raw.strip() else None

        supported_params = item.get("supported_parameters")
        params_set = (
            {str(p).lower() for p in supported_params if isinstance(p, str)}
            if isinstance(supported_params, list)
            else set()
        )
        supports_tools = "tools" in params_set or "tool_choice" in params_set
        supports_structured = (
            "structured_outputs" in params_set
            or "response_format" in params_set
            or not params_set
        )

        arch = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
        modality = str(arch.get("modality") or "").lower()
        input_modalities = arch.get("input_modalities") if isinstance(arch.get("input_modalities"), list) else []
        supports_vision = (
            "image" in modality.split("->")[0]
            or any(str(m).lower() == "image" for m in input_modalities)
        )

        raw_pricing = item.get("pricing") if isinstance(item.get("pricing"), dict) else None
        pricing: Optional[Dict[str, str]] = None
        if raw_pricing:
            parsed_pricing: Dict[str, str] = {}
            for key in ("prompt", "completion"):
                val = raw_pricing.get(key)
                if val is not None and str(val).strip():
                    parsed_pricing[key] = str(val).strip()
            if parsed_pricing:
                pricing = parsed_pricing

        return ProviderModelInfo(
            id=model_id,
            name=name,
            context_length=context_length,
            supports_tools=supports_tools,
            supports_vision=supports_vision,
            description=description,
            supports_structured_output=supports_structured,
            pricing=pricing,
        )

    def list_models(self) -> List[ProviderModelInfo]:
        """Return cached OpenRouter catalogue if available, else offline starter models."""
        if self._cached_models is not None:
            return list(self._cached_models)
        return list(STARTER_OPENROUTER_MODELS)

    def discover_models(
        self,
        api_key: Optional[str] = None,
        timeout_seconds: float = 15.0,
        force_refresh: bool = False,
    ) -> List[ProviderModelInfo]:
        """Fetch live model catalogue from OpenRouter GET /api/v1/models."""
        now = time.monotonic()
        if (
            not force_refresh
            and self._client_factory is None
            and self._cached_models is not None
            and now < self._cache_expires_at
        ):
            return list(self._cached_models)

        cleaned_key = (api_key or "").strip()
        headers = self._build_headers(cleaned_key or None)
        try:
            with self._create_client(timeout_seconds) as client:
                response = client.get(f"{self.base_url}/models", headers=headers)
        except httpx.HTTPError as exc:
            logger.debug(
                "OpenRouter model catalogue unavailable; using cached/starter list: %s",
                sanitize_secret(str(exc), cleaned_key),
            )
            return self.list_models()

        if response.status_code >= 400:
            if response.status_code in (401, 403):
                self._raise_for_http_error(response, cleaned_key)
            return self.list_models()

        try:
            payload = response.json()
        except Exception:
            return self.list_models()

        raw_items = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw_items, list):
            return self.list_models()

        parsed: List[ProviderModelInfo] = []
        for entry in raw_items:
            if isinstance(entry, dict):
                info = self._parse_model_entry(entry)
                if info is not None:
                    parsed.append(info)

        if not parsed:
            return self.list_models()

        parsed.sort(key=lambda m: m.name.lower())
        if self._client_factory is None:
            self._cached_models = parsed
            self._cache_expires_at = now + CATALOGUE_CACHE_TTL_SECONDS
        return list(parsed)

    def validate_credential(
        self,
        api_key: str,
        model: Optional[str] = None,
        timeout_seconds: float = 15.0,
    ) -> ProviderHealth:
        """Explicitly validate an OpenRouter API key against GET /api/v1/auth/key."""
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise ProviderNotConfiguredError("No OpenRouter API key is configured.")

        target_model = (model or DEFAULT_OPENROUTER_MODEL).strip() or DEFAULT_OPENROUTER_MODEL
        headers = self._build_headers(cleaned_key)
        t0 = time.monotonic()
        try:
            with self._create_client(timeout_seconds) as client:
                response = client.get(f"{self.base_url}/auth/key", headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"OpenRouter connection validation timed out after {timeout_seconds:.0f}s."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"Unable to reach OpenRouter API: {sanitize_secret(str(exc), cleaned_key)}"
            ) from exc

        latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
        if response.status_code >= 400:
            self._raise_for_http_error(response, cleaned_key)

        return ProviderHealth(
            provider_id=PROVIDER_BYOK,
            available=True,
            configured=True,
            status="ready",
            reason="OpenRouter API key validated successfully.",
            active_model=target_model,
            latency_ms=latency_ms,
        )

    def generate(
        self,
        request: AIProviderRequest,
        api_key: str,
        model: Optional[str] = None,
    ) -> AIProviderResponse:
        """Execute a chat completion against OpenRouter (supports any manual model ID)."""
        stop_mgr = get_shared_emergency_stop_manager()
        if stop_mgr.is_emergency_stop_active():
            raise ProviderCancelledError("Emergency stop is active; OpenRouter request cancelled.")

        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise ProviderNotConfiguredError("No OpenRouter API key is configured for this profile.")

        if not request.messages:
            raise ProviderConfigurationError("AIProviderRequest.messages cannot be empty.")

        target_model = (request.model or model or DEFAULT_OPENROUTER_MODEL).strip() or DEFAULT_OPENROUTER_MODEL
        timeout_seconds = max(1.0, float(request.timeout_seconds or self.default_timeout_seconds))

        messages: List[Dict[str, str]] = [
            {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
            for m in request.messages
        ]

        body: Dict[str, Any] = {
            "model": target_model,
            "messages": messages,
        }
        if request.temperature is not None:
            body["temperature"] = float(request.temperature)
        if request.max_tokens is not None:
            body["max_tokens"] = int(request.max_tokens)
        if request.structured_schema is not None:
            body["response_format"] = {"type": "json_object"}

        headers = self._build_headers(cleaned_key)

        try:
            with self._create_client(timeout_seconds) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"OpenRouter request timed out after {timeout_seconds:.0f}s."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"OpenRouter network error: {sanitize_secret(str(exc), cleaned_key)}"
            ) from exc

        if stop_mgr.is_emergency_stop_active():
            raise ProviderCancelledError("Emergency stop triggered during OpenRouter request.")

        if response.status_code >= 400:
            self._raise_for_http_error(response, cleaned_key)

        try:
            data = response.json()
        except Exception as exc:
            raise AIProviderError("OpenRouter returned an invalid JSON response.") from exc

        if isinstance(data, dict) and data.get("error"):
            err_obj = data["error"]
            err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
            raise AIProviderError(
                f"OpenRouter returned an error: {sanitize_secret(str(err_msg), cleaned_key)[:300]}"
            )

        choices = data.get("choices") if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            raise AIProviderError("OpenRouter response contained no completion choices.")

        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise AIProviderError("OpenRouter response message content was empty or malformed.")

        raw_usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        usage: Dict[str, int] = {}
        for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
            if isinstance(raw_usage.get(k), int):
                usage[k] = raw_usage[k]

        resolved_model = str(data.get("model") or target_model)
        finish_reason = str(choices[0].get("finish_reason") or "stop")

        return AIProviderResponse(
            content=content,
            provider_id=PROVIDER_BYOK,
            model=resolved_model,
            finish_reason=finish_reason,
            usage=usage,
        )
