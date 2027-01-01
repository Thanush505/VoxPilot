"""
VoxPilot - BYOK & VoxPilot Cloud Provider Adapters (Phases 8A–8E)

BYOKProvider integrates encrypted DPAPI credential resolution and vendor adapters
for OpenAI, Anthropic Claude, Google Gemini, OpenRouter, and Custom
OpenAI-compatible endpoints. VoxPilotCloudProvider remains an honest unavailable
placeholder until managed cloud integration.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.ai.providers.anthropic_adapter import (
    AnthropicBYOKAdapter,
    DEFAULT_ANTHROPIC_MODEL,
)
from backend.ai.providers.base import (
    AIProvider,
    AIProviderRequest,
    AIProviderResponse,
    CredentialStoreInterface,
    PROVIDER_BYOK,
    PROVIDER_VOXPILOT_CLOUD,
    ProviderCapabilities,
    ProviderConfigurationError,
    ProviderHealth,
    ProviderModelInfo,
    ProviderNotConfiguredError,
    assert_no_plaintext_secrets,
)
from backend.ai.providers.credentials import WindowsDPAPIProviderCredentialStore
from backend.ai.providers.custom_openai_adapter import (
    CustomOpenAICompatibleAdapter,
    DEFAULT_CUSTOM_DISPLAY_NAME,
    DEFAULT_CUSTOM_MODEL,
    validate_custom_provider_url,
)
from backend.ai.providers.gemini_adapter import (
    DEFAULT_GEMINI_MODEL,
    GeminiBYOKAdapter,
)
from backend.ai.providers.openai_adapter import DEFAULT_OPENAI_MODEL, OpenAIBYOKAdapter
from backend.ai.providers.openrouter_adapter import (
    DEFAULT_OPENROUTER_MODEL,
    OpenRouterBYOKAdapter,
)

SUPPORTED_BYOK_VENDORS = ("openai", "anthropic", "google", "openrouter", "openai_compatible")
CONFIGURABLE_BYOK_VENDORS = ("openai", "anthropic", "google", "openrouter", "openai_compatible")


class BYOKProvider(AIProvider):
    """Bring-Your-Own-Key provider adapter (OpenAI, Anthropic, Gemini, OpenRouter, Custom)."""

    provider_id = PROVIDER_BYOK
    display_name = "BYOK (Bring Your Own Key)"
    capabilities = ProviderCapabilities(
        streaming=False,
        structured_output=True,
        tool_calling=False,
        vision=False,
        local_only=False,
    )

    def __init__(
        self,
        credential_store: Optional[CredentialStoreInterface] = None,
        openai_adapter: Optional[OpenAIBYOKAdapter] = None,
        anthropic_adapter: Optional[AnthropicBYOKAdapter] = None,
        gemini_adapter: Optional[GeminiBYOKAdapter] = None,
        openrouter_adapter: Optional[OpenRouterBYOKAdapter] = None,
        custom_openai_adapter: Optional[CustomOpenAICompatibleAdapter] = None,
    ) -> None:
        self._credential_store = credential_store
        self._openai_adapter = openai_adapter or OpenAIBYOKAdapter()
        self._anthropic_adapter = anthropic_adapter or AnthropicBYOKAdapter()
        self._gemini_adapter = gemini_adapter or GeminiBYOKAdapter()
        self._openrouter_adapter = openrouter_adapter or OpenRouterBYOKAdapter()
        self._custom_openai_adapter = custom_openai_adapter or CustomOpenAICompatibleAdapter()
        self._adapters: Dict[str, Any] = {
            "openai": self._openai_adapter,
            "anthropic": self._anthropic_adapter,
            "google": self._gemini_adapter,
            "openrouter": self._openrouter_adapter,
            "openai_compatible": self._custom_openai_adapter,
        }
        self._default_models: Dict[str, str] = {
            "openai": DEFAULT_OPENAI_MODEL,
            "anthropic": DEFAULT_ANTHROPIC_MODEL,
            "google": DEFAULT_GEMINI_MODEL,
            "openrouter": DEFAULT_OPENROUTER_MODEL,
            "openai_compatible": DEFAULT_CUSTOM_MODEL,
        }

    def get_vendor_adapter(self, vendor: str):
        return self._adapters.get((vendor or "").strip().lower())

    def _has_cred(self, profile_id: str, cred_ref: str, vendor: str) -> bool:
        if self._credential_store is None:
            return False
        if isinstance(self._credential_store, WindowsDPAPIProviderCredentialStore):
            return self._credential_store.has_credential(profile_id, cred_ref, expected_vendor=vendor)
        return self._credential_store.has_credential(profile_id, cred_ref)

    def _resolve_cred(self, profile_id: str, cred_ref: str, vendor: str) -> Optional[str]:
        if self._credential_store is None:
            return None
        if isinstance(self._credential_store, WindowsDPAPIProviderCredentialStore):
            return self._credential_store.resolve_credential(profile_id, cred_ref, expected_vendor=vendor)
        return self._credential_store.resolve_credential(profile_id, cred_ref)

    @staticmethod
    def _extract_custom_provider_cfg(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        if not config:
            return {}
        internal = config.get("custom_provider_internal")
        if isinstance(internal, dict):
            return internal
        extra = config.get("config")
        if isinstance(extra, dict):
            cp_map = extra.get("custom_providers")
            if isinstance(cp_map, dict) and isinstance(cp_map.get("openai_compatible"), dict):
                return cp_map["openai_compatible"]
        return {}

    def get_capabilities(self, config: Optional[Dict[str, Any]] = None) -> ProviderCapabilities:
        clean = self.validate_config(config)
        vendor = clean.get("byok_vendor")
        if vendor == "openai_compatible":
            cp = self._extract_custom_provider_cfg(config)
            structured = bool(cp.get("supports_structured_output", True))
            return ProviderCapabilities(
                streaming=False,
                structured_output=structured,
                tool_calling=False,
                vision=False,
                local_only=False,
            )
        adapter = self._adapters.get(vendor or "")
        if adapter is not None:
            return adapter.capabilities
        return self.capabilities

    def validate_config(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        assert_no_plaintext_secrets(config)
        cfg = dict(config or {})
        vendor = cfg.get("byok_vendor") or cfg.get("vendor")
        if vendor is not None:
            vendor_str = str(vendor).strip().lower()
            if vendor_str and vendor_str not in SUPPORTED_BYOK_VENDORS:
                raise ProviderConfigurationError(
                    f"Unsupported BYOK vendor '{vendor}'. Supported: {', '.join(SUPPORTED_BYOK_VENDORS)}."
                )
        else:
            vendor_str = None
        return {
            "byok_vendor": vendor_str or None,
            "byok_model": str(cfg["byok_model"]).strip() if cfg.get("byok_model") else None,
            "byok_credential_ref": str(cfg["byok_credential_ref"]).strip() if cfg.get("byok_credential_ref") else None,
        }

    def health_check(self, config: Optional[Dict[str, Any]] = None) -> ProviderHealth:
        clean = self.validate_config(config)
        vendor = clean.get("byok_vendor")
        cred_ref = clean.get("byok_credential_ref")
        profile_id = str((config or {}).get("profile_id") or "default").strip() or "default"
        model = clean.get("byok_model") or self._default_models.get(vendor or "")
        key_disabled = bool((config or {}).get("byok_key_disabled", False))

        if not vendor:
            return ProviderHealth(
                provider_id=self.provider_id,
                available=False,
                configured=False,
                status="not_configured",
                reason="No BYOK vendor or encrypted credential is configured for this profile.",
                active_model=model,
            )

        adapter = self._adapters.get(vendor)
        if adapter is None:
            return ProviderHealth(
                provider_id=self.provider_id,
                available=False,
                configured=False,
                status="not_configured",
                reason=f"BYOK vendor '{vendor}' is not yet implemented.",
                active_model=model,
            )

        if vendor == "openai_compatible":
            cp = self._extract_custom_provider_cfg(config)
            base_url = str(cp.get("base_url") or "").strip()
            allow_private = bool(cp.get("allow_private_network", False))
            if not base_url:
                return ProviderHealth(
                    provider_id=self.provider_id,
                    available=False,
                    configured=False,
                    status="not_configured",
                    reason="Custom OpenAI-compatible provider base URL is not configured.",
                    active_model=model,
                )
            try:
                validate_custom_provider_url(base_url, allow_private_network=allow_private)
            except ProviderConfigurationError as exc:
                return ProviderHealth(
                    provider_id=self.provider_id,
                    available=False,
                    configured=False,
                    status="error",
                    reason=str(exc),
                    active_model=model,
                )

        if key_disabled:
            return ProviderHealth(
                provider_id=self.provider_id,
                available=False,
                configured=False,
                status="not_configured",
                reason=f"The active {adapter.display_name} API key is disabled. Enable it or select another saved key.",
                active_model=model,
            )

        if not cred_ref or not self._has_cred(profile_id, cred_ref, vendor):
            return ProviderHealth(
                provider_id=self.provider_id,
                available=False,
                configured=False,
                status="not_configured",
                reason=f"Encrypted {adapter.display_name} API key is missing for this profile.",
                active_model=model,
            )

        display_label = adapter.display_name
        if vendor == "openai_compatible":
            cp = self._extract_custom_provider_cfg(config)
            display_label = str(cp.get("display_name") or DEFAULT_CUSTOM_DISPLAY_NAME).strip() or DEFAULT_CUSTOM_DISPLAY_NAME

        return ProviderHealth(
            provider_id=self.provider_id,
            available=True,
            configured=True,
            status="ready",
            reason=f"{display_label} credential configured.",
            active_model=model,
        )

    def list_models(self, config: Optional[Dict[str, Any]] = None) -> List[ProviderModelInfo]:
        clean = self.validate_config(config)
        vendor = clean.get("byok_vendor")
        if vendor is None:
            return self._openai_adapter.list_models()
        adapter = self._adapters.get(vendor)
        if adapter is not None:
            return adapter.list_models()
        return []

    def generate(
        self,
        request: AIProviderRequest,
        config: Optional[Dict[str, Any]] = None,
    ) -> AIProviderResponse:
        clean = self.validate_config(config)
        vendor = clean.get("byok_vendor")
        cred_ref = clean.get("byok_credential_ref")
        profile_id = str((config or {}).get("profile_id") or "default").strip() or "default"
        key_disabled = bool((config or {}).get("byok_key_disabled", False))

        if not vendor or self._credential_store is None:
            raise ProviderNotConfiguredError(
                "BYOK provider is not configured with an encrypted credential for this profile."
            )
        adapter = self._adapters.get(vendor)
        if adapter is None:
            raise ProviderNotConfiguredError(
                f"BYOK vendor '{vendor}' is not yet supported."
            )

        if key_disabled:
            raise ProviderNotConfiguredError(
                f"The active {adapter.display_name} API key is disabled. Enable it or switch to another saved key."
            )

        if not cred_ref:
            raise ProviderNotConfiguredError(
                f"No encrypted {adapter.display_name} API key is configured for this profile."
            )

        api_key = self._resolve_cred(profile_id, cred_ref, vendor)
        if not api_key:
            raise ProviderNotConfiguredError(
                f"Encrypted {adapter.display_name} API key is missing for this profile."
            )

        if vendor == "openai_compatible":
            cp = self._extract_custom_provider_cfg(config)
            base_url = str(cp.get("base_url") or "").strip()
            allow_private = bool(cp.get("allow_private_network", False))
            supports_structured = bool(cp.get("supports_structured_output", True))
            display_name = str(cp.get("display_name") or DEFAULT_CUSTOM_DISPLAY_NAME).strip() or DEFAULT_CUSTOM_DISPLAY_NAME
            custom_headers: Dict[str, str] = {}
            headers_ref = cp.get("headers_credential_ref")
            if (
                headers_ref
                and isinstance(self._credential_store, WindowsDPAPIProviderCredentialStore)
                and self._credential_store.has_credential(profile_id, str(headers_ref), expected_vendor=vendor)
            ):
                custom_headers = self._credential_store.resolve_secret_map(
                    profile_id, str(headers_ref), expected_vendor=vendor
                )
            return adapter.generate(
                request,
                api_key=api_key,
                model=clean.get("byok_model"),
                base_url=base_url,
                custom_headers=custom_headers,
                allow_private_network=allow_private,
                supports_structured_output=supports_structured,
                display_name=display_name,
            )

        return adapter.generate(
            request,
            api_key=api_key,
            model=clean.get("byok_model"),
        )


class VoxPilotCloudProvider(AIProvider):
    """Managed VoxPilot Cloud provider placeholder (explicitly unavailable in Phase 8A)."""

    provider_id = PROVIDER_VOXPILOT_CLOUD
    display_name = "VoxPilot Cloud"
    capabilities = ProviderCapabilities(
        streaming=True,
        structured_output=True,
        tool_calling=True,
        vision=True,
        local_only=False,
    )

    def validate_config(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        assert_no_plaintext_secrets(config)
        cfg = dict(config or {})
        tier = str(cfg["cloud_tier"]).strip() if cfg.get("cloud_tier") else None
        return {"cloud_tier": tier}

    def health_check(self, config: Optional[Dict[str, Any]] = None) -> ProviderHealth:
        return ProviderHealth(
            provider_id=self.provider_id,
            available=False,
            configured=False,
            status="unavailable",
            reason="VoxPilot Cloud managed service is not yet available in this local-first build.",
            active_model=None,
        )

    def list_models(self, config: Optional[Dict[str, Any]] = None) -> List[ProviderModelInfo]:
        return []

    def generate(
        self,
        request: AIProviderRequest,
        config: Optional[Dict[str, Any]] = None,
    ) -> AIProviderResponse:
        raise ProviderNotConfiguredError(
            "VoxPilot Cloud is not available in Phase 8A."
        )
