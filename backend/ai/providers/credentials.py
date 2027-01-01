"""Encrypted BYOK credential storage using Windows DPAPI (Phases 8B–8E)."""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, Optional

from backend.ai.email_assistant import CredentialStorageError, DPAPICredentialStore
from backend.ai.providers.base import (
    CredentialStoreInterface,
    ProviderConfigurationError,
)
from backend.paths import get_credentials_dir

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[^a-zA-Z0-9_\-]")
_SECRET_PATTERN = re.compile(
    r"(?:\b(?:sk-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{12,}|"
    r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b|"
    r"\b(?:x-voxpilot-desktop-token|x-api-key|x-goog-api-key|authorization)\s*[:=]\s*(?:Bearer\s+)?[^\s,;\"']+|"
    r"\bBearer\s+[A-Za-z0-9_\-\.~+/]+=*)",
    re.IGNORECASE,
)

_KNOWN_KEY_PREFIXES = ("sk-proj-", "sk-ant-", "sk-or-", "AIza", "sk-")


def mask_api_key(secret: str) -> str:
    """Return a non-sensitive masked display identifier for an API key.

    Never returns the complete secret. Preserves short recognized prefixes and
    trailing characters so users can distinguish multiple saved keys safely.
    """
    cleaned = (secret or "").strip()
    if not cleaned:
        return "••••••••"
    if len(cleaned) <= 6:
        return "••••••••"
    if len(cleaned) < 12:
        return f"••••••••{cleaned[-2:]}"

    prefix = ""
    for candidate in _KNOWN_KEY_PREFIXES:
        if cleaned.startswith(candidate):
            prefix = candidate[:7]
            break
    if not prefix:
        prefix = cleaned[:4]
    return f"{prefix}••••••••{cleaned[-4:]}"


def sanitize_secret(
    text: str,
    secret: Optional[str] = None,
    extra_secrets: Optional[Iterable[str]] = None,
) -> str:
    """Redact API keys, Bearer tokens, or header secrets from error strings and log messages."""
    cleaned = str(text or "")
    if secret and len(secret) >= 4:
        cleaned = cleaned.replace(secret, "[REDACTED]")
    if extra_secrets:
        for item in extra_secrets:
            if item and len(str(item)) >= 4:
                cleaned = cleaned.replace(str(item), "[REDACTED]")
    cleaned = _SECRET_PATTERN.sub("[REDACTED]", cleaned)
    return cleaned


class SecretRedactingLogFilter(logging.Filter):
    """Logging filter that redacts API keys, session tokens, and secrets before emission."""

    @staticmethod
    def _clean(value: str) -> str:
        from backend.database.models import scrub_text_secrets

        return sanitize_secret(scrub_text_secrets(value))

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._clean(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: self._clean(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    self._clean(a) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


def _safe_token(value: str, fallback: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return fallback
    return _TOKEN_RE.sub("_", raw)


class WindowsDPAPIProviderCredentialStore(CredentialStoreInterface):
    """Stores profile- and vendor-isolated BYOK secrets encrypted via Windows DPAPI.

    Supports both legacy single-key references (`byok:<profile>:<vendor>`) and
    multi-key references (`byok:<profile>:<vendor>:<key_id>`). Encrypted blobs
    are written outside SQLite and outside ordinary provider config JSON.
    """

    def __init__(
        self,
        storage_dir: Optional[Path] = None,
        dpapi_backend: Optional[DPAPICredentialStore] = None,
    ) -> None:
        if storage_dir is not None:
            self.storage_dir = Path(storage_dir)
        else:
            self.storage_dir = get_credentials_dir()
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._dpapi = dpapi_backend or DPAPICredentialStore(storage_dir=self.storage_dir)

    @staticmethod
    def build_ref(profile_id: str, vendor: str, key_id: Optional[str] = None) -> str:
        safe_profile = _safe_token(profile_id, "default")
        safe_vendor = _safe_token(vendor.lower(), "openai")
        if key_id is not None and str(key_id).strip():
            safe_key_id = _safe_token(str(key_id), "key")
            return f"byok:{safe_profile}:{safe_vendor}:{safe_key_id}"
        return f"byok:{safe_profile}:{safe_vendor}"

    def _blob_path(self, profile_id: str, vendor: str, key_id: Optional[str] = None) -> Path:
        safe_profile = _safe_token(profile_id, "default")
        safe_vendor = _safe_token(vendor.lower(), "openai")
        if key_id is not None and str(key_id).strip():
            safe_key_id = _safe_token(str(key_id), "key")
            return self.storage_dir / f"byok_{safe_profile}_{safe_vendor}_{safe_key_id}.dpapi.json"
        return self.storage_dir / f"byok_{safe_profile}_{safe_vendor}.dpapi.json"

    @staticmethod
    def _parse_ref(credential_ref: str) -> Optional[tuple[str, str, Optional[str]]]:
        raw = (credential_ref or "").strip()
        parts = raw.split(":")
        if len(parts) == 3 and parts[0] == "byok" and parts[1] and parts[2]:
            return parts[1], parts[2], None
        if len(parts) == 4 and parts[0] == "byok" and parts[1] and parts[2] and parts[3]:
            return parts[1], parts[2], parts[3]
        return None

    def _verify_ref_ownership(
        self,
        profile_id: str,
        credential_ref: str,
        expected_vendor: Optional[str] = None,
    ) -> Optional[tuple[str, str, Optional[str]]]:
        parsed = self._parse_ref(credential_ref)
        if parsed is None:
            return None
        ref_profile, ref_vendor, ref_key_id = parsed
        if ref_profile != _safe_token(profile_id, "default"):
            return None
        if expected_vendor is not None and ref_vendor != _safe_token(expected_vendor.lower(), "openai"):
            return None
        return ref_profile, ref_vendor, ref_key_id

    def store_credential(
        self,
        profile_id: str,
        vendor: str,
        secret: str,
        key_id: Optional[str] = None,
    ) -> str:
        cleaned_secret = (secret or "").strip()
        if not cleaned_secret:
            raise ProviderConfigurationError("API key cannot be empty.")

        safe_profile = _safe_token(profile_id, "default")
        safe_vendor = _safe_token(vendor.lower(), "openai")
        safe_key_id = _safe_token(str(key_id), "key") if key_id is not None and str(key_id).strip() else None
        ref = self.build_ref(safe_profile, safe_vendor, safe_key_id)

        try:
            protected_b64 = self._dpapi.protect_secret(cleaned_secret)
        except CredentialStorageError as exc:
            raise ProviderConfigurationError(
                f"Failed to encrypt credential with Windows DPAPI: {sanitize_secret(str(exc), cleaned_secret)}"
            ) from exc

        payload = {
            "version": 2 if safe_key_id else 1,
            "profile_id": safe_profile,
            "vendor": safe_vendor,
            "key_id": safe_key_id,
            "credential_ref": ref,
            "dpapi_ciphertext": protected_b64,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        path = self._blob_path(safe_profile, safe_vendor, safe_key_id)
        tmp_path = path.with_suffix(".dpapi.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp_path, path)
        logger.info("Stored DPAPI-encrypted BYOK credential ref='%s' for profile='%s'", ref, safe_profile)
        return ref

    def has_credential(
        self,
        profile_id: str,
        credential_ref: str,
        expected_vendor: Optional[str] = None,
    ) -> bool:
        verified = self._verify_ref_ownership(profile_id, credential_ref, expected_vendor=expected_vendor)
        if verified is None:
            return False
        ref_profile, ref_vendor, ref_key_id = verified
        path = self._blob_path(ref_profile, ref_vendor, ref_key_id)
        if not path.is_file():
            return False
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return False
        return (
            bool(data.get("dpapi_ciphertext"))
            and data.get("profile_id") == ref_profile
            and data.get("vendor") == ref_vendor
        )

    def resolve_credential(
        self,
        profile_id: str,
        credential_ref: str,
        expected_vendor: Optional[str] = None,
    ) -> Optional[str]:
        parsed = self._parse_ref(credential_ref)
        if parsed is None:
            return None
        ref_profile, ref_vendor, ref_key_id = parsed
        safe_profile = _safe_token(profile_id, "default")
        if ref_profile != safe_profile:
            raise ProviderConfigurationError("Cross-profile credential access denied.")
        if expected_vendor is not None and ref_vendor != _safe_token(expected_vendor.lower(), "openai"):
            raise ProviderConfigurationError("Cross-vendor credential access denied.")

        path = self._blob_path(ref_profile, ref_vendor, ref_key_id)
        if not path.is_file():
            return None

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ProviderConfigurationError(
                f"Stored credential metadata is unreadable for profile '{safe_profile}'."
            ) from exc

        if data.get("profile_id") != safe_profile or data.get("vendor") != ref_vendor:
            raise ProviderConfigurationError("Credential ownership mismatch.")

        ciphertext = data.get("dpapi_ciphertext")
        if not isinstance(ciphertext, str) or not ciphertext.strip():
            raise ProviderConfigurationError("Stored DPAPI credential payload is empty or invalid.")

        try:
            secret = self._dpapi.unprotect_secret(ciphertext)
        except CredentialStorageError as exc:
            raise ProviderConfigurationError(
                f"Unable to decrypt stored BYOK credential via Windows DPAPI: {exc}"
            ) from exc

        if not secret or not secret.strip():
            raise ProviderConfigurationError("Decrypted BYOK credential is empty.")
        return secret.strip()

    def delete_credential(
        self,
        profile_id: str,
        credential_ref: str,
        expected_vendor: Optional[str] = None,
    ) -> bool:
        verified = self._verify_ref_ownership(profile_id, credential_ref, expected_vendor=expected_vendor)
        if verified is None:
            return False
        ref_profile, ref_vendor, ref_key_id = verified
        path = self._blob_path(ref_profile, ref_vendor, ref_key_id)
        if not path.is_file():
            return False
        try:
            path.unlink()
            logger.info("Deleted BYOK credential ref='%s' for profile='%s'", credential_ref, ref_profile)
            return True
        except OSError as exc:
            raise ProviderConfigurationError(f"Failed to delete stored credential: {exc}") from exc

    def store_secret_map(
        self,
        profile_id: str,
        vendor: str,
        values: Dict[str, str],
        slot: str = "headers",
    ) -> str:
        """Encrypt a key/value map (e.g. custom HTTP headers) via Windows DPAPI."""
        serialized = json.dumps(values, separators=(",", ":"))
        return self.store_credential(profile_id, vendor, serialized, key_id=slot)

    def resolve_secret_map(
        self,
        profile_id: str,
        credential_ref: str,
        expected_vendor: Optional[str] = None,
    ) -> Dict[str, str]:
        """Decrypt a previously stored secret map, returning an empty dict if missing."""
        raw = self.resolve_credential(profile_id, credential_ref, expected_vendor=expected_vendor)
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except Exception as exc:
            raise ProviderConfigurationError("Stored encrypted header payload is malformed.") from exc
        if not isinstance(parsed, dict):
            raise ProviderConfigurationError("Stored encrypted header payload is invalid.")
        return {str(k): str(v) for k, v in parsed.items()}
