"""Custom OpenAI-Compatible BYOK Provider Adapter with URL & Header Security (Phase 8E)."""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
import time
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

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
from backend.automation.browser_controller import is_private_or_restricted_ip
from backend.automation.emergency_stop import get_shared_emergency_stop_manager

logger = logging.getLogger(__name__)

DEFAULT_CUSTOM_DISPLAY_NAME = "Custom OpenAI-Compatible"
DEFAULT_CUSTOM_MODEL = "gpt-4o-mini"
DEFAULT_CUSTOM_TIMEOUT_SECONDS = 45.0

_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9\-]{1,64}$")
_FORBIDDEN_HEADERS = frozenset({"host", "content-length", "transfer-encoding"})
_MAX_CUSTOM_HEADERS = 20


def validate_custom_provider_url(
    raw_url: str,
    *,
    allow_private_network: bool = False,
) -> str:
    """Validate a custom OpenAI-compatible base URL against SSRF / unsafe destinations.

    - Rejects empty strings, control characters, embedded credentials, and non-HTTP(S) schemes.
    - By default (`allow_private_network=False`), requires HTTPS and blocks localhost,
      `.local`/`.internal`, loopback, RFC1918 private, link-local, multicast, and reserved IPs.
    - Even with `allow_private_network=True`, cloud metadata / link-local ranges
      (169.254.0.0/16, fe80::/10) remain blocked.
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ProviderConfigurationError("Custom provider base URL cannot be empty.")
    if any(ord(ch) < 32 or ch == " " for ch in cleaned):
        raise ProviderConfigurationError("Custom provider base URL contains invalid whitespace or control characters.")

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ProviderConfigurationError(
            "Custom provider base URL must use https:// (or http:// only when local/private network access is explicitly approved)."
        )
    if parsed.username is not None or parsed.password is not None:
        raise ProviderConfigurationError("Embedded credentials in custom provider base URL are not allowed.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise ProviderConfigurationError("Custom provider base URL must include a valid hostname.")

    if not allow_private_network and scheme != "https":
        raise ProviderConfigurationError(
            "Custom provider base URL must use HTTPS unless local/private network access is explicitly approved."
        )

    # Reject localhost / internal hostnames unless explicitly allowed
    if not allow_private_network:
        if (
            hostname == "localhost"
            or hostname.endswith(".localhost")
            or hostname.endswith(".local")
            or hostname.endswith(".internal")
        ):
            raise ProviderConfigurationError(
                f"Blocked local/private destination '{hostname}'. Enable the explicit private-network opt-in only if you trust this endpoint."
            )

    def _check_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
        if ip_obj.is_link_local or (
            isinstance(ip_obj, ipaddress.IPv6Address)
            and ip_obj.ipv4_mapped is not None
            and ip_obj.ipv4_mapped.is_link_local
        ):
            raise ProviderConfigurationError(
                f"Blocked link-local/metadata IP address '{ip_obj}' for security."
            )
        if not allow_private_network and is_private_or_restricted_ip(ip_obj):
            raise ProviderConfigurationError(
                f"Blocked private/loopback IP destination '{ip_obj}'. Enable the explicit private-network opt-in only if you trust this endpoint."
            )

    # Direct IP literal check
    unbracketed = hostname.strip("[]")
    is_literal_ip = False
    try:
        ip_obj = ipaddress.ip_address(unbracketed)
        is_literal_ip = True
        _check_ip(ip_obj)
    except ValueError:
        pass

    # Best-effort DNS resolution check for non-literal hostnames
    if not is_literal_ip:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or (443 if scheme == "https" else 80))
            for _family, _type, _proto, _canon, sockaddr in infos:
                ip_str = sockaddr[0]
                try:
                    resolved_ip = ipaddress.ip_address(ip_str)
                except ValueError:
                    continue
                _check_ip(resolved_ip)
        except socket.gaierror:
            # Offline/unresolvable hostnames still fail cleanly at request time
            pass

    return cleaned.rstrip("/")


def validate_custom_headers(headers: Optional[Dict[str, str]]) -> Dict[str, str]:
    """Validate optional custom HTTP headers for a custom OpenAI-compatible provider."""
    if not headers:
        return {}
    if len(headers) > _MAX_CUSTOM_HEADERS:
        raise ProviderConfigurationError(
            f"Too many custom headers (maximum {_MAX_CUSTOM_HEADERS})."
        )
    cleaned: Dict[str, str] = {}
    for raw_name, raw_value in headers.items():
        name = str(raw_name or "").strip()
        value = str(raw_value or "").strip()
        if not name:
            continue
        if "\r" in name or "\n" in name or "\r" in value or "\n" in value:
            raise ProviderConfigurationError("Custom header names and values must not contain line breaks.")
        if not _HEADER_NAME_RE.match(name):
            raise ProviderConfigurationError(f"Invalid custom header name '{name}'.")
        if name.lower() in _FORBIDDEN_HEADERS:
            raise ProviderConfigurationError(f"Custom header '{name}' is not allowed.")
        cleaned[name] = value
    return cleaned


class CustomOpenAICompatibleAdapter:
    """Adapter for user-configured OpenAI-compatible chat-completion endpoints."""

    vendor = "openai_compatible"
    display_name = DEFAULT_CUSTOM_DISPLAY_NAME
    capabilities = ProviderCapabilities(
        streaming=False,
        structured_output=True,
        tool_calling=False,
        vision=False,
        local_only=False,
    )

    def __init__(
        self,
        default_timeout_seconds: float = DEFAULT_CUSTOM_TIMEOUT_SECONDS,
        client_factory: Optional[Callable[[float], httpx.Client]] = None,
    ) -> None:
        self.default_timeout_seconds = max(1.0, float(default_timeout_seconds))
        self._client_factory = client_factory

    def _create_client(self, timeout_seconds: float) -> httpx.Client:
        timeout = max(1.0, float(timeout_seconds))
        if self._client_factory is not None:
            return self._client_factory(timeout)
        return httpx.Client(timeout=timeout)

    @staticmethod
    def _build_headers(api_key: str, custom_headers: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers: Dict[str, str] = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key.strip()}",
        }
        if custom_headers:
            for k, v in validate_custom_headers(custom_headers).items():
                headers[k] = v
        return headers

    @staticmethod
    def _extract_error_details(
        response: httpx.Response,
        api_key: str,
        extra_secrets: Optional[List[str]] = None,
    ) -> str:
        message = ""
        try:
            payload = response.json()
            err = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(err, dict):
                message = str(err.get("message") or err.get("code") or "").strip()
            elif isinstance(err, str):
                message = err.strip()
        except Exception:
            message = (response.text or "").strip()
        return sanitize_secret(message, api_key, extra_secrets=extra_secrets)[:320]

    def _raise_for_http_error(
        self,
        response: httpx.Response,
        api_key: str,
        label: str,
        extra_secrets: Optional[List[str]] = None,
    ) -> None:
        status = response.status_code
        detail = self._extract_error_details(response, api_key, extra_secrets=extra_secrets)

        if status in (401, 403):
            raise ProviderAuthenticationError(
                f"{label} authentication failed. Check that your API key and custom headers are valid."
            )
        if status == 402:
            raise ProviderUnavailableError(
                f"{label} rejected the request due to insufficient credits or billing limits."
            )
        if status == 429:
            raise ProviderUnavailableError(
                f"{label} rate limit reached. Please wait a moment and try again."
            )
        if status in (400, 404):
            msg = detail or f"{label} rejected the request (HTTP {status})."
            raise ProviderConfigurationError(msg)
        if status >= 500:
            raise ProviderUnavailableError(
                f"{label} service is temporarily unavailable (HTTP {status})."
            )
        raise AIProviderError(
            f"{label} request failed (HTTP {status}): {detail or 'Unexpected response.'}"
        )

    def list_models(self) -> List[ProviderModelInfo]:
        """Custom endpoints have no hardcoded model list; users enter IDs manually or refresh."""
        return []

    def discover_models(
        self,
        api_key: str,
        *,
        base_url: str = "",
        custom_headers: Optional[Dict[str, str]] = None,
        allow_private_network: bool = False,
        timeout_seconds: float = 15.0,
    ) -> List[ProviderModelInfo]:
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise ProviderNotConfiguredError("No API key is configured for the custom provider.")
        safe_base = validate_custom_provider_url(base_url, allow_private_network=allow_private_network)
        safe_headers = validate_custom_headers(custom_headers)
        extra_secrets = list(safe_headers.values())
        headers = self._build_headers(cleaned_key, safe_headers)

        try:
            with self._create_client(timeout_seconds) as client:
                response = client.get(f"{safe_base}/models", headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"Custom provider model listing timed out after {timeout_seconds:.0f}s."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"Unable to reach custom provider: {sanitize_secret(str(exc), cleaned_key, extra_secrets=extra_secrets)}"
            ) from exc

        if response.status_code >= 400:
            self._raise_for_http_error(response, cleaned_key, self.display_name, extra_secrets=extra_secrets)

        try:
            payload = response.json()
        except Exception as exc:
            raise AIProviderError("Custom provider returned invalid JSON from /models.") from exc

        items = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            return []

        models: List[ProviderModelInfo] = []
        for entry in items:
            if not isinstance(entry, dict):
                continue
            mid = str(entry.get("id") or "").strip()
            if not mid:
                continue
            mname = str(entry.get("name") or mid).strip() or mid
            raw_ctx = entry.get("context_length")
            ctx = int(raw_ctx) if isinstance(raw_ctx, (int, float)) and raw_ctx > 0 else None
            models.append(ProviderModelInfo(id=mid, name=mname, context_length=ctx))
        return models

    def validate_credential(
        self,
        api_key: str,
        model: Optional[str] = None,
        timeout_seconds: float = 15.0,
        *,
        base_url: str = "",
        custom_headers: Optional[Dict[str, str]] = None,
        allow_private_network: bool = False,
        display_name: Optional[str] = None,
    ) -> ProviderHealth:
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise ProviderNotConfiguredError("No API key is configured for the custom provider.")

        label = (display_name or self.display_name).strip() or self.display_name
        safe_base = validate_custom_provider_url(base_url, allow_private_network=allow_private_network)
        safe_headers = validate_custom_headers(custom_headers)
        extra_secrets = list(safe_headers.values())
        target_model = (model or DEFAULT_CUSTOM_MODEL).strip() or DEFAULT_CUSTOM_MODEL
        headers = self._build_headers(cleaned_key, safe_headers)

        t0 = time.monotonic()
        try:
            with self._create_client(timeout_seconds) as client:
                response = client.get(f"{safe_base}/models", headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"{label} validation timed out after {timeout_seconds:.0f}s."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"Unable to reach {label}: {sanitize_secret(str(exc), cleaned_key, extra_secrets=extra_secrets)}"
            ) from exc

        latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
        if response.status_code >= 400:
            self._raise_for_http_error(response, cleaned_key, label, extra_secrets=extra_secrets)

        return ProviderHealth(
            provider_id=PROVIDER_BYOK,
            available=True,
            configured=True,
            status="ready",
            reason=f"{label} API key validated successfully.",
            active_model=target_model,
            latency_ms=latency_ms,
        )

    def generate(
        self,
        request: AIProviderRequest,
        api_key: str,
        model: Optional[str] = None,
        *,
        base_url: str = "",
        custom_headers: Optional[Dict[str, str]] = None,
        allow_private_network: bool = False,
        supports_structured_output: bool = True,
        display_name: Optional[str] = None,
    ) -> AIProviderResponse:
        stop_mgr = get_shared_emergency_stop_manager()
        label = (display_name or self.display_name).strip() or self.display_name
        if stop_mgr.is_emergency_stop_active():
            raise ProviderCancelledError(f"Emergency stop is active; {label} request cancelled.")

        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise ProviderNotConfiguredError(f"No API key is configured for {label}.")

        if not request.messages:
            raise ProviderConfigurationError("AIProviderRequest.messages cannot be empty.")

        if request.structured_schema is not None and not supports_structured_output:
            raise ProviderConfigurationError(
                f"{label} is configured with structured JSON output disabled."
            )

        safe_base = validate_custom_provider_url(base_url, allow_private_network=allow_private_network)
        safe_headers = validate_custom_headers(custom_headers)
        extra_secrets = list(safe_headers.values())
        target_model = (request.model or model or DEFAULT_CUSTOM_MODEL).strip() or DEFAULT_CUSTOM_MODEL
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

        headers = self._build_headers(cleaned_key, safe_headers)

        try:
            with self._create_client(timeout_seconds) as client:
                response = client.post(
                    f"{safe_base}/chat/completions",
                    headers=headers,
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"{label} request timed out after {timeout_seconds:.0f}s."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"{label} network error: {sanitize_secret(str(exc), cleaned_key, extra_secrets=extra_secrets)}"
            ) from exc

        if stop_mgr.is_emergency_stop_active():
            raise ProviderCancelledError(f"Emergency stop triggered during {label} request.")

        if response.status_code >= 400:
            self._raise_for_http_error(response, cleaned_key, label, extra_secrets=extra_secrets)

        try:
            data = response.json()
        except Exception as exc:
            raise AIProviderError(f"{label} returned an invalid JSON response.") from exc

        choices = data.get("choices") if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            raise AIProviderError(f"{label} response contained no completion choices.")

        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise AIProviderError(f"{label} response message content was empty or malformed.")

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
