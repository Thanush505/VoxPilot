"""
VoxPilot - Profile-Aware AI Provider Registry & Advanced Manager (Phases 8A–8E)
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlmodel import Session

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
    PROVIDER_LOCAL,
    ProviderConfigurationError,
    ProviderNotConfiguredError,
    ProviderUnavailableError,
    assert_no_plaintext_secrets,
)
from backend.ai.providers.credentials import (
    WindowsDPAPIProviderCredentialStore,
    mask_api_key,
    sanitize_secret,
)
from backend.ai.providers.custom_openai_adapter import (
    CustomOpenAICompatibleAdapter,
    DEFAULT_CUSTOM_DISPLAY_NAME,
    DEFAULT_CUSTOM_MODEL,
    validate_custom_headers,
    validate_custom_provider_url,
)
from backend.ai.providers.gemini_adapter import (
    DEFAULT_GEMINI_MODEL,
    GeminiBYOKAdapter,
)
from backend.ai.providers.local_ollama import LocalOllamaProvider
from backend.ai.providers.openai_adapter import DEFAULT_OPENAI_MODEL, OpenAIBYOKAdapter
from backend.ai.providers.openrouter_adapter import (
    DEFAULT_OPENROUTER_BASE_URL,
    DEFAULT_OPENROUTER_MODEL,
    OpenRouterBYOKAdapter,
)
from backend.ai.providers.placeholders import (
    BYOKProvider,
    CONFIGURABLE_BYOK_VENDORS,
    VoxPilotCloudProvider,
)
from backend.database.connection import get_sync_engine
from backend.database.models import ProfileProviderConfigRecord
from backend.profiles.service import get_shared_profile_service

_MAX_RECENT_MODELS = 8

_VENDOR_BASE_URLS: Dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "google": "https://generativelanguage.googleapis.com/v1beta",
    "openrouter": DEFAULT_OPENROUTER_BASE_URL,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AIProviderRegistry:
    """Registers AI providers and resolves profile-specific provider & multi-key state."""

    def __init__(
        self,
        engine=None,
        credential_store: Optional[CredentialStoreInterface] = None,
        openai_adapter: Optional[OpenAIBYOKAdapter] = None,
        anthropic_adapter: Optional[AnthropicBYOKAdapter] = None,
        gemini_adapter: Optional[GeminiBYOKAdapter] = None,
        openrouter_adapter: Optional[OpenRouterBYOKAdapter] = None,
        custom_openai_adapter: Optional[CustomOpenAICompatibleAdapter] = None,
    ) -> None:
        self._engine = engine
        self._lock = threading.RLock()
        self._providers: Dict[str, AIProvider] = {}
        self.credential_store: CredentialStoreInterface = (
            credential_store if credential_store is not None else WindowsDPAPIProviderCredentialStore()
        )
        self.openai_adapter: OpenAIBYOKAdapter = (
            openai_adapter if openai_adapter is not None else OpenAIBYOKAdapter()
        )
        self.anthropic_adapter: AnthropicBYOKAdapter = (
            anthropic_adapter if anthropic_adapter is not None else AnthropicBYOKAdapter()
        )
        self.gemini_adapter: GeminiBYOKAdapter = (
            gemini_adapter if gemini_adapter is not None else GeminiBYOKAdapter()
        )
        self.openrouter_adapter: OpenRouterBYOKAdapter = (
            openrouter_adapter if openrouter_adapter is not None else OpenRouterBYOKAdapter()
        )
        self.custom_openai_adapter: CustomOpenAICompatibleAdapter = (
            custom_openai_adapter if custom_openai_adapter is not None else CustomOpenAICompatibleAdapter()
        )
        self._byok_adapters: Dict[str, Any] = {
            "openai": self.openai_adapter,
            "anthropic": self.anthropic_adapter,
            "google": self.gemini_adapter,
            "openrouter": self.openrouter_adapter,
            "openai_compatible": self.custom_openai_adapter,
        }
        self._byok_default_models: Dict[str, str] = {
            "openai": DEFAULT_OPENAI_MODEL,
            "anthropic": DEFAULT_ANTHROPIC_MODEL,
            "google": DEFAULT_GEMINI_MODEL,
            "openrouter": DEFAULT_OPENROUTER_MODEL,
            "openai_compatible": DEFAULT_CUSTOM_MODEL,
        }
        self.register(LocalOllamaProvider())
        self.register(
            BYOKProvider(
                credential_store=self.credential_store,
                openai_adapter=self.openai_adapter,
                anthropic_adapter=self.anthropic_adapter,
                gemini_adapter=self.gemini_adapter,
                openrouter_adapter=self.openrouter_adapter,
                custom_openai_adapter=self.custom_openai_adapter,
            )
        )
        self.register(VoxPilotCloudProvider())

    def _get_engine(self):
        return self._engine if self._engine is not None else get_sync_engine()

    @staticmethod
    def _resolve_profile_id(profile_id: Optional[str] = None) -> str:
        if profile_id and profile_id.strip():
            return profile_id.strip()
        try:
            return get_shared_profile_service().get_active_profile_id() or "default"
        except Exception:
            return "default"

    def register(self, provider: AIProvider) -> None:
        with self._lock:
            self._providers[provider.provider_id] = provider

    def get_provider(self, provider_id: str) -> AIProvider:
        with self._lock:
            provider = self._providers.get(provider_id)
            if provider is None:
                raise ProviderConfigurationError(f"Unknown AI provider '{provider_id}'.")
            return provider

    @staticmethod
    def _load_extra_config(rec: ProfileProviderConfigRecord) -> Dict[str, Any]:
        try:
            data = json.loads(rec.config_json) if rec.config_json else {}
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _has_cred(self, profile_id: str, cred_ref: str, vendor: str) -> bool:
        if isinstance(self.credential_store, WindowsDPAPIProviderCredentialStore):
            return self.credential_store.has_credential(profile_id, cred_ref, expected_vendor=vendor)
        return self.credential_store.has_credential(profile_id, cred_ref)

    def _resolve_cred(self, profile_id: str, cred_ref: str, vendor: str) -> Optional[str]:
        if isinstance(self.credential_store, WindowsDPAPIProviderCredentialStore):
            return self.credential_store.resolve_credential(profile_id, cred_ref, expected_vendor=vendor)
        return self.credential_store.resolve_credential(profile_id, cred_ref)

    def _delete_cred(self, profile_id: str, cred_ref: str, vendor: str) -> bool:
        if isinstance(self.credential_store, WindowsDPAPIProviderCredentialStore):
            return self.credential_store.delete_credential(profile_id, cred_ref, expected_vendor=vendor)
        return self.credential_store.delete_credential(profile_id, cred_ref)

    def _get_custom_provider_internal(self, extra: Dict[str, Any]) -> Dict[str, Any]:
        cp_map = extra.get("custom_providers") if isinstance(extra.get("custom_providers"), dict) else {}
        raw = cp_map.get("openai_compatible") if isinstance(cp_map.get("openai_compatible"), dict) else {}
        return {
            "display_name": str(raw.get("display_name") or DEFAULT_CUSTOM_DISPLAY_NAME).strip() or DEFAULT_CUSTOM_DISPLAY_NAME,
            "base_url": str(raw.get("base_url") or "").strip(),
            "allow_private_network": bool(raw.get("allow_private_network", False)),
            "header_names": [str(h) for h in (raw.get("header_names") or []) if str(h).strip()],
            "headers_credential_ref": str(raw.get("headers_credential_ref") or "").strip() or None,
            "supports_structured_output": bool(raw.get("supports_structured_output", True)),
        }

    @staticmethod
    def _sanitize_custom_provider(cp_cfg: Dict[str, Any]) -> Dict[str, Any]:
        header_names = [str(h) for h in (cp_cfg.get("header_names") or []) if str(h).strip()]
        return {
            "display_name": str(cp_cfg.get("display_name") or DEFAULT_CUSTOM_DISPLAY_NAME).strip() or DEFAULT_CUSTOM_DISPLAY_NAME,
            "base_url": str(cp_cfg.get("base_url") or "").strip(),
            "allow_private_network": bool(cp_cfg.get("allow_private_network", False)),
            "header_names": header_names,
            "has_custom_headers": bool(cp_cfg.get("headers_credential_ref") or header_names),
            "supports_structured_output": bool(cp_cfg.get("supports_structured_output", True)),
        }

    def _resolve_custom_headers(self, profile_id: str, cp_internal: Dict[str, Any]) -> Dict[str, str]:
        headers_ref = cp_internal.get("headers_credential_ref")
        if not headers_ref:
            return {}
        if isinstance(self.credential_store, WindowsDPAPIProviderCredentialStore):
            if self.credential_store.has_credential(profile_id, headers_ref, expected_vendor="openai_compatible"):
                return self.credential_store.resolve_secret_map(
                    profile_id, headers_ref, expected_vendor="openai_compatible"
                )
        return {}

    def _ensure_vendor_state(
        self,
        profile_id: str,
        rec_extra: Dict[str, Any],
        vendor: str,
    ) -> Dict[str, Any]:
        vendors_cfg = rec_extra.setdefault("byok_vendors", {})
        entry = vendors_cfg.get(vendor)
        if not isinstance(entry, dict):
            entry = {}
            vendors_cfg[vendor] = entry

        if not entry.get("model"):
            entry["model"] = self._byok_default_models[vendor]
        if not isinstance(entry.get("favorite_models"), list):
            entry["favorite_models"] = []
        if not isinstance(entry.get("recent_models"), list):
            entry["recent_models"] = []
        if not isinstance(entry.get("keys"), list):
            entry["keys"] = []

        # Auto-migrate legacy 3-part DPAPI blob (`byok:<pid>:<vendor>`) transparently
        if not entry["keys"]:
            legacy_ref = WindowsDPAPIProviderCredentialStore.build_ref(profile_id, vendor)
            if self._has_cred(profile_id, legacy_ref, vendor):
                now = _now_iso()
                masked = "••••••••"
                try:
                    secret = self._resolve_cred(profile_id, legacy_ref, vendor)
                    if secret:
                        masked = mask_api_key(secret)
                except Exception:
                    pass
                entry["keys"].append({
                    "id": "legacy",
                    "name": "Primary Key",
                    "credential_ref": legacy_ref,
                    "masked_key": masked,
                    "enabled": True,
                    "is_default": True,
                    "validation_status": "unknown",
                    "last_validated_at": None,
                    "last_error": None,
                    "created_at": now,
                    "updated_at": now,
                })
                entry["default_key_id"] = "legacy"
                entry["active_key_id"] = "legacy"

        return entry

    def _resolve_active_key_entry(
        self,
        profile_id: str,
        rec_extra: Dict[str, Any],
        vendor: str,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str], bool]:
        """Return (active_entry, credential_ref, is_disabled) for a vendor."""
        state = self._ensure_vendor_state(profile_id, rec_extra, vendor)
        keys = [k for k in state.get("keys", []) if isinstance(k, dict)]
        if not keys:
            return None, None, False

        active_id = state.get("active_key_id")
        default_id = state.get("default_key_id")

        chosen: Optional[Dict[str, Any]] = None
        if active_id:
            chosen = next((k for k in keys if k.get("id") == active_id), None)
            if chosen is not None and not chosen.get("enabled", True):
                # Explicitly active key is disabled -> never silently fall back to another key
                return chosen, str(chosen.get("credential_ref") or ""), True

        if chosen is None and default_id:
            candidate = next((k for k in keys if k.get("id") == default_id and k.get("enabled", True)), None)
            if candidate is not None:
                chosen = candidate

        if chosen is None:
            chosen = next((k for k in keys if k.get("enabled", True)), None)

        if chosen is None:
            # All stored keys are disabled
            return keys[0], str(keys[0].get("credential_ref") or ""), True

        cred_ref = str(chosen.get("credential_ref") or "").strip() or None
        return chosen, cred_ref, False

    @staticmethod
    def _sanitize_key_entry(entry: Dict[str, Any], active_key_id: Optional[str]) -> Dict[str, Any]:
        key_id = str(entry.get("id") or "")
        return {
            "id": key_id,
            "name": str(entry.get("name") or "API Key"),
            "masked_key": str(entry.get("masked_key") or "••••••••"),
            "enabled": bool(entry.get("enabled", True)),
            "is_default": bool(entry.get("is_default", False)),
            "is_active": key_id == active_key_id,
            "validation_status": str(entry.get("validation_status") or "unknown"),
            "last_validated_at": entry.get("last_validated_at"),
            "last_error": entry.get("last_error"),
            "created_at": entry.get("created_at"),
            "updated_at": entry.get("updated_at"),
        }

    def _sync_active_vendor_columns(
        self,
        rec: ProfileProviderConfigRecord,
        profile_id: str,
        rec_extra: Dict[str, Any],
    ) -> None:
        if not rec.byok_vendor or rec.byok_vendor not in self._byok_adapters:
            return
        vendor = rec.byok_vendor
        state = self._ensure_vendor_state(profile_id, rec_extra, vendor)
        rec.byok_model = str(state.get("model") or self._byok_default_models[vendor])
        entry, cred_ref, is_disabled = self._resolve_active_key_entry(profile_id, rec_extra, vendor)
        if entry is not None and not is_disabled and cred_ref:
            rec.byok_credential_ref = cred_ref
        else:
            rec.byok_credential_ref = None

    def _get_internal_profile_config(self, profile_id: Optional[str] = None) -> Dict[str, Any]:
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                rec = ProfileProviderConfigRecord(profile_id=pid)
            raw_extra = self._load_extra_config(rec)
            data = rec.to_dict()
            data["byok_credential_ref"] = rec.byok_credential_ref
            data["byok_key_disabled"] = False
            data["custom_provider_internal"] = self._get_custom_provider_internal(raw_extra)

            if rec.byok_vendor and rec.byok_vendor in self._byok_adapters:
                entry, cred_ref, is_disabled = self._resolve_active_key_entry(pid, raw_extra, rec.byok_vendor)
                if entry is not None:
                    data["byok_key_disabled"] = is_disabled
                    data["byok_credential_ref"] = cred_ref
            return data

    def get_profile_config(self, profile_id: Optional[str] = None) -> Dict[str, Any]:
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                return ProfileProviderConfigRecord(profile_id=pid).to_dict()
            return rec.to_dict()

    def list_providers(self, profile_id: Optional[str] = None) -> List[Dict[str, Any]]:
        cfg = self._get_internal_profile_config(profile_id)
        active_id = cfg["active_provider_id"]
        result: List[Dict[str, Any]] = []
        with self._lock:
            providers = list(self._providers.values())
        for p in providers:
            health = p.health_check(cfg)
            models = [m.to_dict() for m in p.list_models(cfg)] if health.available else []
            caps = p.get_capabilities(cfg) if hasattr(p, "get_capabilities") else p.capabilities
            result.append({
                "provider_id": p.provider_id,
                "display_name": p.display_name,
                "is_active": p.provider_id == active_id,
                "capabilities": caps.to_dict(),
                "health": health.to_dict(),
                "models": models,
            })
        return result

    def validate_provider_config(
        self,
        provider_id: str,
        config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        assert_no_plaintext_secrets(config)
        provider = self.get_provider(provider_id)
        clean_cfg = provider.validate_config(config)
        health = provider.health_check(clean_cfg)
        return {
            "provider_id": provider_id,
            "valid": True,
            "normalized_config": clean_cfg,
            "health": health.to_dict(),
        }

    def _get_byok_adapter(self, vendor: str):
        norm = (vendor or "").strip().lower()
        adapter = self._byok_adapters.get(norm)
        if adapter is None:
            raise ProviderConfigurationError(
                f"Unsupported BYOK vendor '{vendor}'. Supported: {', '.join(CONFIGURABLE_BYOK_VENDORS)}."
            )
        return norm, adapter

    def _validate_vendor_secret(
        self,
        norm_vendor: str,
        adapter: Any,
        api_key: str,
        model: str,
        profile_id: str,
        rec_extra: Dict[str, Any],
    ):
        if norm_vendor == "openai_compatible":
            cp_internal = self._get_custom_provider_internal(rec_extra)
            base_url = cp_internal.get("base_url") or ""
            if not base_url:
                raise ProviderConfigurationError(
                    "Configure a Base URL for the Custom OpenAI-Compatible provider before validating."
                )
            custom_headers = self._resolve_custom_headers(profile_id, cp_internal)
            return adapter.validate_credential(
                api_key,
                model=model,
                base_url=base_url,
                custom_headers=custom_headers,
                allow_private_network=bool(cp_internal.get("allow_private_network", False)),
                display_name=cp_internal.get("display_name") or DEFAULT_CUSTOM_DISPLAY_NAME,
            )
        return adapter.validate_credential(api_key, model=model)

    def _push_recent_model(self, state: Dict[str, Any], model: str) -> None:
        cleaned = (model or "").strip()
        if not cleaned:
            return
        existing = [str(m) for m in (state.get("recent_models") or []) if str(m).strip() and str(m).strip() != cleaned]
        state["recent_models"] = [cleaned, *existing][:_MAX_RECENT_MODELS]

    def select_provider(
        self,
        provider_id: str,
        *,
        profile_id: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        assert_no_plaintext_secrets(config)
        pid = self._resolve_profile_id(profile_id)
        existing_cfg = self._get_internal_profile_config(pid)
        incoming = dict(config or {})

        if provider_id == PROVIDER_BYOK:
            with Session(self._get_engine()) as session:
                rec = session.get(ProfileProviderConfigRecord, pid)
                raw_extra = self._load_extra_config(rec) if rec is not None else {}
            target_vendor = str(
                incoming.get("byok_vendor")
                or incoming.get("vendor")
                or existing_cfg.get("byok_vendor")
                or "openai"
            ).strip().lower()
            norm_vendor, _adapter = self._get_byok_adapter(target_vendor)
            vendor_state = self._ensure_vendor_state(pid, raw_extra, norm_vendor)
            _entry, cred_ref, is_disabled = self._resolve_active_key_entry(pid, raw_extra, norm_vendor)
            target_model = (
                str(incoming.get("byok_model") or "").strip()
                or str(vendor_state.get("model") or "").strip()
                or (existing_cfg.get("byok_model") if existing_cfg.get("byok_vendor") == norm_vendor else None)
                or self._byok_default_models[norm_vendor]
            )
            incoming["byok_vendor"] = norm_vendor
            incoming["byok_model"] = target_model
            incoming["byok_credential_ref"] = cred_ref
            incoming["byok_key_disabled"] = is_disabled
            incoming["custom_provider_internal"] = self._get_custom_provider_internal(raw_extra)

        merged_cfg = {**existing_cfg, **incoming, "profile_id": pid}
        provider = self.get_provider(provider_id)
        clean_cfg = provider.validate_config(merged_cfg)
        health = provider.health_check({**merged_cfg, **clean_cfg})
        if not health.available:
            raise ProviderUnavailableError(
                health.reason or f"Provider '{provider_id}' is currently unavailable."
            )

        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                rec = ProfileProviderConfigRecord(profile_id=pid)
            rec.active_provider_id = provider_id
            if "local_model" in clean_cfg and clean_cfg["local_model"]:
                rec.local_model = clean_cfg["local_model"]
            if provider_id == PROVIDER_BYOK:
                rec_extra = self._load_extra_config(rec)
                if clean_cfg.get("byok_vendor"):
                    rec.byok_vendor = clean_cfg["byok_vendor"]
                    vstate = self._ensure_vendor_state(pid, rec_extra, rec.byok_vendor)
                    if clean_cfg.get("byok_model"):
                        vstate["model"] = clean_cfg["byok_model"]
                        self._push_recent_model(vstate, clean_cfg["byok_model"])
                    self._sync_active_vendor_columns(rec, pid, rec_extra)
                    rec.config_json = json.dumps(rec_extra)
            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            session.refresh(rec)
            return {
                "profile_config": rec.to_dict(),
                "health": health.to_dict(),
            }

    # ------------------------------------------------------------------
    # Multi-Key API Key Manager (Phase 8E)
    # ------------------------------------------------------------------

    def list_byok_keys(
        self,
        vendor: str,
        *,
        profile_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        norm_vendor, _adapter = self._get_byok_adapter(vendor)
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            rec_extra = self._load_extra_config(rec) if rec is not None else {}
        state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
        active_entry, _ref, _disabled = self._resolve_active_key_entry(pid, rec_extra, norm_vendor)
        active_id = str(active_entry.get("id")) if isinstance(active_entry, dict) else None
        return [
            self._sanitize_key_entry(k, active_id)
            for k in state.get("keys", [])
            if isinstance(k, dict)
        ]

    def add_byok_key(
        self,
        vendor: str,
        *,
        name: str,
        api_key: str,
        set_default: bool = False,
        validate: bool = True,
        model: Optional[str] = None,
        profile_id: Optional[str] = None,
        _force_key_id: Optional[str] = None,
        _use_legacy_ref: bool = False,
    ) -> Dict[str, Any]:
        """Encrypt and save a named API key under `vendor` without auto-activating BYOK."""
        norm_vendor, adapter = self._get_byok_adapter(vendor)
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise ProviderConfigurationError(f"{adapter.display_name} API key cannot be empty.")
        cleaned_name = (name or "").strip()[:64] or "API Key"

        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            rec_extra = self._load_extra_config(rec) if rec is not None else {}

        state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
        target_model = (
            (model or "").strip()
            or str(state.get("model") or "").strip()
            or self._byok_default_models[norm_vendor]
        )

        health = None
        if validate:
            health = self._validate_vendor_secret(
                norm_vendor, adapter, cleaned_key, target_model, pid, rec_extra
            )

        key_id = _force_key_id or f"key_{uuid.uuid4().hex[:10]}"
        if _use_legacy_ref:
            cred_ref = self.credential_store.store_credential(pid, norm_vendor, cleaned_key)
        elif isinstance(self.credential_store, WindowsDPAPIProviderCredentialStore):
            cred_ref = self.credential_store.store_credential(pid, norm_vendor, cleaned_key, key_id=key_id)
        else:
            cred_ref = self.credential_store.store_credential(pid, norm_vendor, cleaned_key)

        now = _now_iso()
        masked = mask_api_key(cleaned_key)

        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                rec = ProfileProviderConfigRecord(profile_id=pid, active_provider_id=PROVIDER_LOCAL)
            rec_extra = self._load_extra_config(rec)
            state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
            state["model"] = target_model
            self._push_recent_model(state, target_model)

            keys: List[Dict[str, Any]] = [k for k in state.get("keys", []) if isinstance(k, dict)]
            existing_idx = next((i for i, k in enumerate(keys) if k.get("id") == key_id), None)

            should_be_default = bool(set_default or not keys or (existing_idx is not None and keys[existing_idx].get("is_default")))
            if should_be_default:
                for k in keys:
                    k["is_default"] = False

            new_entry: Dict[str, Any] = {
                "id": key_id,
                "name": cleaned_name,
                "credential_ref": cred_ref,
                "masked_key": masked,
                "enabled": True,
                "is_default": should_be_default,
                "validation_status": "valid" if validate else "unknown",
                "last_validated_at": now if validate else None,
                "last_error": None,
                "created_at": keys[existing_idx].get("created_at", now) if existing_idx is not None else now,
                "updated_at": now,
            }
            if existing_idx is not None:
                keys[existing_idx] = new_entry
            else:
                keys.append(new_entry)
            state["keys"] = keys

            if should_be_default or not state.get("default_key_id"):
                state["default_key_id"] = key_id
            if not state.get("active_key_id") or should_be_default:
                state["active_key_id"] = key_id

            rec.config_json = json.dumps(rec_extra)

            # Update top-level BYOK pointer only if no other BYOK vendor is actively selected.
            if rec.active_provider_id != PROVIDER_BYOK or not rec.byok_vendor or rec.byok_vendor == norm_vendor:
                rec.byok_vendor = norm_vendor
                rec.byok_model = target_model
                rec.byok_credential_ref = cred_ref

            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            session.refresh(rec)
            cfg_dict = rec.to_dict()
            active_id = state.get("active_key_id")

        if health is None:
            health = self.get_provider(PROVIDER_BYOK).health_check({
                **self._get_internal_profile_config(pid),
                "byok_vendor": norm_vendor,
                "byok_model": target_model,
                "byok_credential_ref": cred_ref,
            })

        return {
            "profile_config": cfg_dict,
            "vendor": norm_vendor,
            "key": self._sanitize_key_entry(new_entry, active_id),
            "health": health.to_dict(),
            "validated": bool(validate),
        }

    def update_byok_key(
        self,
        vendor: str,
        key_id: str,
        *,
        name: Optional[str] = None,
        api_key: Optional[str] = None,
        enabled: Optional[bool] = None,
        set_default: Optional[bool] = None,
        validate: bool = False,
        model: Optional[str] = None,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Edit a saved API key's name, secret, enabled state, or default flag."""
        norm_vendor, adapter = self._get_byok_adapter(vendor)
        pid = self._resolve_profile_id(profile_id)
        cleaned_key = (api_key or "").strip() if api_key is not None else ""

        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                raise ProviderNotConfiguredError(f"No keys found for {adapter.display_name}.")
            rec_extra = self._load_extra_config(rec)
            state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
            keys = [k for k in state.get("keys", []) if isinstance(k, dict)]
            entry = next((k for k in keys if k.get("id") == key_id), None)
            if entry is None:
                raise ProviderNotConfiguredError(f"API key '{key_id}' not found for {adapter.display_name}.")

            target_model = (model or "").strip() or str(state.get("model") or self._byok_default_models[norm_vendor])
            now = _now_iso()

            if cleaned_key:
                if validate:
                    self._validate_vendor_secret(norm_vendor, adapter, cleaned_key, target_model, pid, rec_extra)
                # Preserve legacy 3-part ref when replacing the legacy key
                if entry.get("id") == "legacy" and entry.get("credential_ref") == WindowsDPAPIProviderCredentialStore.build_ref(pid, norm_vendor):
                    new_ref = self.credential_store.store_credential(pid, norm_vendor, cleaned_key)
                elif isinstance(self.credential_store, WindowsDPAPIProviderCredentialStore):
                    new_ref = self.credential_store.store_credential(pid, norm_vendor, cleaned_key, key_id=key_id)
                else:
                    new_ref = self.credential_store.store_credential(pid, norm_vendor, cleaned_key)
                entry["credential_ref"] = new_ref
                entry["masked_key"] = mask_api_key(cleaned_key)
                entry["validation_status"] = "valid" if validate else "unknown"
                entry["last_validated_at"] = now if validate else None
                entry["last_error"] = None

            if name is not None:
                cleaned_name = name.strip()[:64]
                if not cleaned_name:
                    raise ProviderConfigurationError("API key name cannot be empty.")
                entry["name"] = cleaned_name

            if enabled is not None:
                entry["enabled"] = bool(enabled)

            if set_default:
                if not entry.get("enabled", True):
                    raise ProviderConfigurationError("Cannot set a disabled API key as the default key.")
                for k in keys:
                    k["is_default"] = False
                entry["is_default"] = True
                state["default_key_id"] = key_id

            entry["updated_at"] = now
            state["keys"] = keys
            rec.config_json = json.dumps(rec_extra)
            self._sync_active_vendor_columns(rec, pid, rec_extra)
            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            session.refresh(rec)
            active_id = state.get("active_key_id")
            return {
                "profile_config": rec.to_dict(),
                "vendor": norm_vendor,
                "key": self._sanitize_key_entry(entry, active_id),
            }

    def select_byok_key(
        self,
        vendor: str,
        key_id: str,
        *,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Switch the active saved key used by `vendor`."""
        norm_vendor, adapter = self._get_byok_adapter(vendor)
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                raise ProviderNotConfiguredError(f"No keys found for {adapter.display_name}.")
            rec_extra = self._load_extra_config(rec)
            state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
            keys = [k for k in state.get("keys", []) if isinstance(k, dict)]
            entry = next((k for k in keys if k.get("id") == key_id), None)
            if entry is None:
                raise ProviderNotConfiguredError(f"API key '{key_id}' not found for {adapter.display_name}.")
            if not entry.get("enabled", True):
                raise ProviderConfigurationError("Cannot switch to a disabled API key. Enable it first.")
            state["active_key_id"] = key_id
            rec.config_json = json.dumps(rec_extra)
            self._sync_active_vendor_columns(rec, pid, rec_extra)
            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            session.refresh(rec)
            return {
                "profile_config": rec.to_dict(),
                "vendor": norm_vendor,
                "key": self._sanitize_key_entry(entry, key_id),
            }

    def set_default_byok_key(
        self,
        vendor: str,
        key_id: str,
        *,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self.update_byok_key(vendor, key_id, set_default=True, profile_id=profile_id)

    def validate_byok_key(
        self,
        vendor: str,
        key_id: str,
        *,
        model: Optional[str] = None,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Validate a specific saved API key and persist its status & timestamp."""
        norm_vendor, adapter = self._get_byok_adapter(vendor)
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                raise ProviderNotConfiguredError(f"No keys found for {adapter.display_name}.")
            rec_extra = self._load_extra_config(rec)
            state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
            keys = [k for k in state.get("keys", []) if isinstance(k, dict)]
            entry = next((k for k in keys if k.get("id") == key_id), None)
            if entry is None:
                raise ProviderNotConfiguredError(f"API key '{key_id}' not found for {adapter.display_name}.")
            cred_ref = str(entry.get("credential_ref") or "")
            target_model = (model or "").strip() or str(state.get("model") or self._byok_default_models[norm_vendor])

        secret = self._resolve_cred(pid, cred_ref, norm_vendor) or ""
        if not secret:
            raise ProviderNotConfiguredError(f"Stored secret for API key '{key_id}' is missing.")

        now = _now_iso()
        try:
            health = self._validate_vendor_secret(norm_vendor, adapter, secret, target_model, pid, rec_extra)
        except Exception as exc:
            sanitized_err = sanitize_secret(str(exc), secret)[:240]
            with Session(self._get_engine()) as session:
                rec = session.get(ProfileProviderConfigRecord, pid)
                if rec is not None:
                    rx = self._load_extra_config(rec)
                    st = self._ensure_vendor_state(pid, rx, norm_vendor)
                    for k in st.get("keys", []):
                        if isinstance(k, dict) and k.get("id") == key_id:
                            k["validation_status"] = "invalid"
                            k["last_validated_at"] = now
                            k["last_error"] = sanitized_err
                            k["updated_at"] = now
                    rec.config_json = json.dumps(rx)
                    rec.updated_at = datetime.now(timezone.utc)
                    session.add(rec)
                    session.commit()
            raise

        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                rec = ProfileProviderConfigRecord(profile_id=pid)
            rx = self._load_extra_config(rec)
            st = self._ensure_vendor_state(pid, rx, norm_vendor)
            updated_entry: Optional[Dict[str, Any]] = None
            for k in st.get("keys", []):
                if isinstance(k, dict) and k.get("id") == key_id:
                    k["validation_status"] = "valid"
                    k["last_validated_at"] = now
                    k["last_error"] = None
                    k["updated_at"] = now
                    updated_entry = k
            rec.config_json = json.dumps(rx)
            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            active_id = st.get("active_key_id")

        return {
            "provider_id": PROVIDER_BYOK,
            "vendor": norm_vendor,
            "valid": True,
            "key": self._sanitize_key_entry(updated_entry or {}, active_id) if updated_entry else None,
            "health": health.to_dict(),
        }

    def delete_byok_key(
        self,
        vendor: str,
        key_id: str,
        *,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Delete a single saved API key and cleanly promote a replacement or revert to Local AI."""
        norm_vendor, adapter = self._get_byok_adapter(vendor)
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                raise ProviderNotConfiguredError(f"No keys found for {adapter.display_name}.")
            rec_extra = self._load_extra_config(rec)
            state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
            keys = [k for k in state.get("keys", []) if isinstance(k, dict)]
            target = next((k for k in keys if k.get("id") == key_id), None)
            if target is None:
                raise ProviderNotConfiguredError(f"API key '{key_id}' not found for {adapter.display_name}.")

            cred_ref = str(target.get("credential_ref") or "")
            removed = self._delete_cred(pid, cred_ref, norm_vendor) if cred_ref else False
            remaining = [k for k in keys if k.get("id") != key_id]
            state["keys"] = remaining

            next_enabled = next((k for k in remaining if k.get("enabled", True)), None)
            if state.get("default_key_id") == key_id:
                for k in remaining:
                    k["is_default"] = False
                if next_enabled is not None:
                    next_enabled["is_default"] = True
                    state["default_key_id"] = next_enabled["id"]
                else:
                    state["default_key_id"] = None

            if state.get("active_key_id") == key_id:
                state["active_key_id"] = next_enabled["id"] if next_enabled is not None else None

            if not remaining:
                if rec.byok_vendor == norm_vendor:
                    rec.byok_credential_ref = None
                    rec.byok_vendor = None
                    rec.byok_model = None
                    if rec.active_provider_id == PROVIDER_BYOK:
                        rec.active_provider_id = PROVIDER_LOCAL
            else:
                if next_enabled is None and rec.byok_vendor == norm_vendor and rec.active_provider_id == PROVIDER_BYOK:
                    rec.byok_credential_ref = None
                else:
                    self._sync_active_vendor_columns(rec, pid, rec_extra)

            rec.config_json = json.dumps(rec_extra)
            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            session.refresh(rec)
            return {
                "profile_config": rec.to_dict(),
                "vendor": norm_vendor,
                "key_id": key_id,
                "removed": removed,
                "remaining_keys": len(remaining),
            }

    # ------------------------------------------------------------------
    # Legacy-Compatible Single-Key Helpers
    # ------------------------------------------------------------------

    def configure_byok_vendor(
        self,
        vendor: str,
        *,
        profile_id: Optional[str] = None,
        api_key: str,
        model: Optional[str] = None,
        validate: bool = True,
    ) -> Dict[str, Any]:
        """Encrypt & store a BYOK key using legacy ref `byok:<profile>:<vendor>` without auto-activating BYOK."""
        return self.add_byok_key(
            vendor,
            name="Primary Key",
            api_key=api_key,
            set_default=True,
            validate=validate,
            model=model,
            profile_id=profile_id,
            _force_key_id="legacy",
            _use_legacy_ref=True,
        )

    def configure_byok_openai(
        self,
        *,
        profile_id: Optional[str] = None,
        api_key: str,
        model: Optional[str] = None,
        validate: bool = True,
    ) -> Dict[str, Any]:
        return self.configure_byok_vendor(
            "openai",
            profile_id=profile_id,
            api_key=api_key,
            model=model,
            validate=validate,
        )

    def validate_byok_connection(
        self,
        *,
        vendor: Optional[str] = None,
        profile_id: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Explicitly validate either a supplied key or the vendor's active stored DPAPI key."""
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            rec_extra = self._load_extra_config(rec) if rec is not None else {}
            target_vendor = str(vendor or (rec.byok_vendor if rec else None) or "openai").strip().lower()

        norm_vendor, adapter = self._get_byok_adapter(target_vendor)
        state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
        target_model = (
            (model or "").strip()
            or str(state.get("model") or "").strip()
            or self._byok_default_models[norm_vendor]
        )

        secret = (api_key or "").strip()
        if not secret:
            entry, cred_ref, is_disabled = self._resolve_active_key_entry(pid, rec_extra, norm_vendor)
            if is_disabled:
                raise ProviderNotConfiguredError(
                    f"The active {adapter.display_name} API key is disabled. Enable it or select another key."
                )
            if not entry or not cred_ref or not self._has_cred(pid, cred_ref, norm_vendor):
                raise ProviderNotConfiguredError(
                    f"No {adapter.display_name} API key is stored for this profile."
                )
            return self.validate_byok_key(
                norm_vendor,
                str(entry["id"]),
                model=target_model,
                profile_id=pid,
            )

        health = self._validate_vendor_secret(norm_vendor, adapter, secret, target_model, pid, rec_extra)
        return {
            "provider_id": PROVIDER_BYOK,
            "vendor": norm_vendor,
            "valid": True,
            "health": health.to_dict(),
        }

    # ------------------------------------------------------------------
    # Model Selection, Favourites & Recents
    # ------------------------------------------------------------------

    def set_byok_vendor_model(
        self,
        vendor: str,
        *,
        profile_id: Optional[str] = None,
        model: str,
    ) -> Dict[str, Any]:
        """Update the selected model (supports any manual model ID) without changing active provider."""
        norm_vendor, adapter = self._get_byok_adapter(vendor)
        target_model = (model or "").strip()
        if not target_model:
            raise ProviderConfigurationError(f"{adapter.display_name} model name cannot be empty.")

        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                rec = ProfileProviderConfigRecord(profile_id=pid, active_provider_id=PROVIDER_LOCAL)
            rec_extra = self._load_extra_config(rec)
            state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
            state["model"] = target_model
            self._push_recent_model(state, target_model)
            rec.config_json = json.dumps(rec_extra)

            if not rec.byok_vendor or rec.byok_vendor == norm_vendor:
                rec.byok_vendor = norm_vendor
                rec.byok_model = target_model
            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            session.refresh(rec)
            return {
                "profile_config": rec.to_dict(),
                "vendor": norm_vendor,
                "model": target_model,
                "recent_models": list(state["recent_models"]),
            }

    def set_byok_favorite_model(
        self,
        vendor: str,
        *,
        model: str,
        favorite: bool,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Add or remove a favourite model ID under `vendor`."""
        norm_vendor, _adapter = self._get_byok_adapter(vendor)
        cleaned_model = (model or "").strip()
        if not cleaned_model:
            raise ProviderConfigurationError("Model ID cannot be empty.")

        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                rec = ProfileProviderConfigRecord(profile_id=pid, active_provider_id=PROVIDER_LOCAL)
            rec_extra = self._load_extra_config(rec)
            state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
            favs = [str(m) for m in (state.get("favorite_models") or []) if str(m).strip()]
            if favorite:
                if cleaned_model not in favs:
                    favs.append(cleaned_model)
            else:
                favs = [m for m in favs if m != cleaned_model]
            state["favorite_models"] = favs
            rec.config_json = json.dumps(rec_extra)
            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            session.refresh(rec)
            return {
                "vendor": norm_vendor,
                "model": cleaned_model,
                "favorite": bool(favorite),
                "favorite_models": favs,
            }

    def set_byok_openai_model(
        self,
        *,
        profile_id: Optional[str] = None,
        model: str,
    ) -> Dict[str, Any]:
        return self.set_byok_vendor_model("openai", profile_id=profile_id, model=model)

    def discover_byok_vendor_models(
        self,
        vendor: str,
        *,
        profile_id: Optional[str] = None,
        use_remote: bool = True,
    ) -> List[Dict[str, Any]]:
        norm_vendor, adapter = self._get_byok_adapter(vendor)
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            rec_extra = self._load_extra_config(rec) if rec is not None else {}

        _entry, cred_ref, is_disabled = self._resolve_active_key_entry(pid, rec_extra, norm_vendor)
        secret = ""
        if cred_ref and not is_disabled and self._has_cred(pid, cred_ref, norm_vendor):
            secret = self._resolve_cred(pid, cred_ref, norm_vendor) or ""

        if use_remote and norm_vendor == "openrouter":
            return [
                m.to_dict()
                for m in adapter.discover_models(api_key=secret or None, force_refresh=True)
            ]

        if use_remote and norm_vendor == "openai_compatible":
            cp_internal = self._get_custom_provider_internal(rec_extra)
            base_url = cp_internal.get("base_url") or ""
            if not base_url or not secret:
                return []
            custom_headers = self._resolve_custom_headers(pid, cp_internal)
            return [
                m.to_dict()
                for m in adapter.discover_models(
                    secret,
                    base_url=base_url,
                    custom_headers=custom_headers,
                    allow_private_network=bool(cp_internal.get("allow_private_network", False)),
                )
            ]

        if use_remote and hasattr(adapter, "discover_models") and secret:
            return [m.to_dict() for m in adapter.discover_models(secret)]

        return [m.to_dict() for m in adapter.list_models()]

    # ------------------------------------------------------------------
    # Custom OpenAI-Compatible Provider Configuration
    # ------------------------------------------------------------------

    def configure_custom_openai_provider(
        self,
        *,
        display_name: Optional[str] = None,
        base_url: Optional[str] = None,
        allow_private_network: Optional[bool] = None,
        custom_headers: Optional[Dict[str, str]] = None,
        clear_custom_headers: bool = False,
        supports_structured_output: Optional[bool] = None,
        model: Optional[str] = None,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Configure non-secret settings and DPAPI-encrypted custom headers for openai_compatible."""
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            if rec is None:
                rec = ProfileProviderConfigRecord(profile_id=pid, active_provider_id=PROVIDER_LOCAL)
            rec_extra = self._load_extra_config(rec)
            cp_map = rec_extra.setdefault("custom_providers", {})
            cp_cfg = cp_map.get("openai_compatible")
            if not isinstance(cp_cfg, dict):
                cp_cfg = {}
                cp_map["openai_compatible"] = cp_cfg

            next_allow_private = (
                bool(allow_private_network)
                if allow_private_network is not None
                else bool(cp_cfg.get("allow_private_network", False))
            )
            next_base_url = (
                validate_custom_provider_url(base_url, allow_private_network=next_allow_private)
                if base_url is not None and base_url.strip()
                else str(cp_cfg.get("base_url") or "").strip()
            )
            if base_url is not None and not base_url.strip():
                next_base_url = ""
            elif next_base_url:
                next_base_url = validate_custom_provider_url(
                    next_base_url, allow_private_network=next_allow_private
                )

            cp_cfg["allow_private_network"] = next_allow_private
            cp_cfg["base_url"] = next_base_url

            if display_name is not None:
                cleaned_name = display_name.strip()[:64]
                cp_cfg["display_name"] = cleaned_name or DEFAULT_CUSTOM_DISPLAY_NAME
            elif not cp_cfg.get("display_name"):
                cp_cfg["display_name"] = DEFAULT_CUSTOM_DISPLAY_NAME

            if supports_structured_output is not None:
                cp_cfg["supports_structured_output"] = bool(supports_structured_output)
            elif "supports_structured_output" not in cp_cfg:
                cp_cfg["supports_structured_output"] = True

            if clear_custom_headers:
                old_ref = cp_cfg.pop("headers_credential_ref", None)
                cp_cfg["header_names"] = []
                if old_ref:
                    self._delete_cred(pid, str(old_ref), "openai_compatible")
            elif custom_headers is not None:
                clean_headers = validate_custom_headers(custom_headers)
                if not clean_headers:
                    old_ref = cp_cfg.pop("headers_credential_ref", None)
                    cp_cfg["header_names"] = []
                    if old_ref:
                        self._delete_cred(pid, str(old_ref), "openai_compatible")
                else:
                    if isinstance(self.credential_store, WindowsDPAPIProviderCredentialStore):
                        hdr_ref = self.credential_store.store_secret_map(
                            pid, "openai_compatible", clean_headers, slot="headers"
                        )
                        cp_cfg["headers_credential_ref"] = hdr_ref
                    cp_cfg["header_names"] = list(clean_headers.keys())

            if model is not None and model.strip():
                state = self._ensure_vendor_state(pid, rec_extra, "openai_compatible")
                state["model"] = model.strip()
                self._push_recent_model(state, model.strip())
                if rec.byok_vendor == "openai_compatible":
                    rec.byok_model = model.strip()

            rec.config_json = json.dumps(rec_extra)
            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            session.refresh(rec)
            return {
                "profile_config": rec.to_dict(),
                "custom_config": self._sanitize_custom_provider(cp_cfg),
            }

    def list_byok_vendors(self, profile_id: Optional[str] = None) -> List[Dict[str, Any]]:
        pid = self._resolve_profile_id(profile_id)
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            cfg = rec.to_dict() if rec is not None else ProfileProviderConfigRecord(profile_id=pid).to_dict()
            raw_extra = self._load_extra_config(rec) if rec is not None else {}

        active_id = cfg.get("active_provider_id") or PROVIDER_LOCAL
        active_vendor = cfg.get("byok_vendor")

        vendors_out: List[Dict[str, Any]] = []
        for vendor in CONFIGURABLE_BYOK_VENDORS:
            adapter = self._byok_adapters[vendor]
            state = self._ensure_vendor_state(pid, raw_extra, vendor)
            keys_raw = [k for k in state.get("keys", []) if isinstance(k, dict)]
            active_entry, cred_ref, is_disabled = self._resolve_active_key_entry(pid, raw_extra, vendor)
            active_key_id = str(active_entry.get("id")) if isinstance(active_entry, dict) else None
            sanitized_keys = [self._sanitize_key_entry(k, active_key_id) for k in keys_raw]
            enabled_count = sum(1 for k in sanitized_keys if k["enabled"])

            has_valid_active_blob = bool(
                cred_ref and not is_disabled and self._has_cred(pid, cred_ref, vendor)
            )
            custom_config = None
            display_name = adapter.display_name
            base_url = _VENDOR_BASE_URLS.get(vendor, "")
            caps_dict = adapter.capabilities.to_dict()

            if vendor == "openai_compatible":
                cp_internal = self._get_custom_provider_internal(raw_extra)
                custom_config = self._sanitize_custom_provider(cp_internal)
                display_name = custom_config["display_name"]
                base_url = custom_config["base_url"]
                caps_dict["structured_output"] = custom_config["supports_structured_output"]
                configured = bool(has_valid_active_blob and base_url)
            else:
                configured = has_valid_active_blob

            if not configured:
                connection_status = "not_configured"
                last_validated_at = None
            elif active_entry is not None and active_entry.get("validation_status") == "valid":
                connection_status = "valid"
                last_validated_at = active_entry.get("last_validated_at")
            elif active_entry is not None and active_entry.get("validation_status") == "invalid":
                connection_status = "invalid"
                last_validated_at = active_entry.get("last_validated_at")
            else:
                connection_status = "configured"
                last_validated_at = active_entry.get("last_validated_at") if active_entry else None

            selected_model = (
                str(state.get("model") or "").strip()
                or (
                    str(cfg.get("byok_model") or "").strip()
                    if active_vendor == vendor
                    else ""
                )
                or self._byok_default_models[vendor]
            )

            vendors_out.append({
                "vendor": vendor,
                "display_name": display_name,
                "configured": configured,
                "is_active": active_id == PROVIDER_BYOK and active_vendor == vendor,
                "selected_model": selected_model,
                "capabilities": caps_dict,
                "models": [m.to_dict() for m in adapter.list_models()],
                "key_count": len(sanitized_keys),
                "enabled_key_count": enabled_count,
                "active_key_id": active_key_id,
                "default_key_id": state.get("default_key_id"),
                "keys": sanitized_keys,
                "connection_status": connection_status,
                "last_validated_at": last_validated_at,
                "favorite_models": [str(m) for m in (state.get("favorite_models") or []) if str(m).strip()],
                "recent_models": [str(m) for m in (state.get("recent_models") or []) if str(m).strip()],
                "base_url": base_url,
                "custom_config": custom_config,
            })
        return vendors_out

    def remove_byok_credential(
        self,
        *,
        profile_id: Optional[str] = None,
        vendor: str = "openai",
    ) -> Dict[str, Any]:
        """Delete ALL encrypted BYOK keys for `vendor` and revert to Local AI if active."""
        norm_vendor, _adapter = self._get_byok_adapter(vendor)
        pid = self._resolve_profile_id(profile_id)
        removed = False
        with Session(self._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, pid)
            rec_extra = self._load_extra_config(rec) if rec is not None else {}
            state = self._ensure_vendor_state(pid, rec_extra, norm_vendor)
            for k in state.get("keys", []):
                if isinstance(k, dict) and k.get("credential_ref"):
                    if self._delete_cred(pid, str(k["credential_ref"]), norm_vendor):
                        removed = True

            legacy_ref = WindowsDPAPIProviderCredentialStore.build_ref(pid, norm_vendor)
            if self._delete_cred(pid, legacy_ref, norm_vendor):
                removed = True

            if rec is None:
                return {
                    "profile_config": ProfileProviderConfigRecord(profile_id=pid).to_dict(),
                    "vendor": norm_vendor,
                    "removed": removed,
                }

            vendors_cfg = rec_extra.get("byok_vendors")
            if isinstance(vendors_cfg, dict) and norm_vendor in vendors_cfg:
                vendors_cfg.pop(norm_vendor, None)
            rec.config_json = json.dumps(rec_extra)

            if rec.byok_vendor == norm_vendor or rec.byok_credential_ref == legacy_ref:
                rec.byok_credential_ref = None
                rec.byok_vendor = None
                rec.byok_model = None
                if rec.active_provider_id == PROVIDER_BYOK:
                    rec.active_provider_id = PROVIDER_LOCAL

            rec.updated_at = datetime.now(timezone.utc)
            session.add(rec)
            session.commit()
            session.refresh(rec)
            return {
                "profile_config": rec.to_dict(),
                "vendor": norm_vendor,
                "removed": removed,
            }

    def list_byok_openai_models(self) -> List[Dict[str, Any]]:
        return [m.to_dict() for m in self.openai_adapter.list_models()]

    def get_active_provider(self, profile_id: Optional[str] = None) -> AIProvider:
        cfg = self.get_profile_config(profile_id)
        active_id = cfg.get("active_provider_id") or PROVIDER_LOCAL
        return self.get_provider(active_id)

    def generate(
        self,
        request: AIProviderRequest,
        *,
        profile_id: Optional[str] = None,
    ) -> AIProviderResponse:
        pid = self._resolve_profile_id(profile_id)
        cfg = self._get_internal_profile_config(pid)
        active_id = cfg.get("active_provider_id") or PROVIDER_LOCAL
        provider = self.get_provider(active_id)
        return provider.generate(request, config=cfg)


_shared_provider_registry: Optional[AIProviderRegistry] = None
_shared_provider_lock = threading.Lock()


def get_shared_provider_registry() -> AIProviderRegistry:
    global _shared_provider_registry
    with _shared_provider_lock:
        if _shared_provider_registry is None:
            _shared_provider_registry = AIProviderRegistry()
        return _shared_provider_registry
