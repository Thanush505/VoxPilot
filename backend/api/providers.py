"""
VoxPilot - Three-Mode AI Provider Foundation & Advanced BYOK API Endpoints (Phases 8A–8E)
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.ai.providers.base import (
    AIProviderError,
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderNotConfiguredError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from backend.ai.providers.credentials import sanitize_secret
from backend.ai.providers.registry import get_shared_provider_registry
from backend.api.agent import _verify_trusted_request

api_providers_router = APIRouter(prefix="/api/providers", tags=["providers"])
agent_providers_router = APIRouter(prefix="/agent/providers", tags=["providers"])


class ProviderConfigValidateRequest(BaseModel):
    provider_id: str = Field(..., min_length=1, max_length=64)
    config: Dict[str, Any] = Field(default_factory=dict)


class ProviderSelectRequest(BaseModel):
    provider_id: str = Field(..., min_length=1, max_length=64)
    config: Optional[Dict[str, Any]] = None


class BYOKConfigureRequest(BaseModel):
    api_key: str = Field(..., min_length=1, max_length=512)
    model: Optional[str] = Field(default=None, max_length=256)
    validate_connection: bool = True


class BYOKValidateRequest(BaseModel):
    api_key: Optional[str] = Field(default=None, max_length=512)
    model: Optional[str] = Field(default=None, max_length=256)


class BYOKModelRequest(BaseModel):
    model: str = Field(..., min_length=1, max_length=256)


class BYOKFavoriteModelRequest(BaseModel):
    model: str = Field(..., min_length=1, max_length=256)
    favorite: bool = True


class BYOKKeyCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    api_key: str = Field(..., min_length=1, max_length=512)
    set_default: bool = False
    validate_connection: bool = True
    model: Optional[str] = Field(default=None, max_length=256)


class BYOKKeyUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=64)
    api_key: Optional[str] = Field(default=None, max_length=512)
    enabled: Optional[bool] = None
    set_default: Optional[bool] = None
    validate_connection: bool = False
    model: Optional[str] = Field(default=None, max_length=256)


class CustomProviderSettingsRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=64)
    base_url: Optional[str] = Field(default=None, max_length=512)
    allow_private_network: Optional[bool] = None
    custom_headers: Optional[Dict[str, str]] = None
    clear_custom_headers: bool = False
    supports_structured_output: Optional[bool] = None
    model: Optional[str] = Field(default=None, max_length=256)


def _provider_error_response(exc: Exception) -> JSONResponse:
    msg = sanitize_secret(str(exc))
    if isinstance(exc, ProviderAuthenticationError):
        return JSONResponse(status_code=401, content={"detail": msg})
    if isinstance(exc, ProviderConfigurationError):
        return JSONResponse(status_code=422, content={"detail": msg})
    if isinstance(exc, ProviderTimeoutError):
        return JSONResponse(status_code=504, content={"detail": msg})
    if isinstance(exc, (ProviderUnavailableError, ProviderNotConfiguredError)):
        return JSONResponse(status_code=400, content={"detail": msg})
    if isinstance(exc, AIProviderError):
        return JSONResponse(status_code=400, content={"detail": msg})
    return JSONResponse(status_code=500, content={"detail": msg})


def _register_routes(r: APIRouter) -> None:
    @r.get("")
    async def list_providers(request: Request):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        return {
            "providers": reg.list_providers(),
            "byok_models": reg.list_byok_openai_models(),
            "byok_vendors": reg.list_byok_vendors(),
        }

    @r.get("/active")
    async def get_active_provider(request: Request):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        cfg = reg.get_profile_config()
        internal_cfg = reg._get_internal_profile_config()
        provider = reg.get_active_provider()
        caps = (
            provider.get_capabilities(internal_cfg)
            if hasattr(provider, "get_capabilities")
            else provider.capabilities
        )
        return {
            "profile_config": cfg,
            "health": provider.health_check(internal_cfg).to_dict(),
            "capabilities": caps.to_dict(),
        }

    @r.get("/byok/vendors")
    async def list_byok_vendors(request: Request):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        return {"vendors": reg.list_byok_vendors()}

    @r.post("/validate")
    async def validate_provider_config(request: Request, req: ProviderConfigValidateRequest):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.validate_provider_config(req.provider_id, req.config)
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/select")
    async def select_provider(request: Request, req: ProviderSelectRequest):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.select_provider(req.provider_id, config=req.config)
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/byok/openai_compatible/settings")
    async def update_custom_provider_settings(request: Request, req: CustomProviderSettingsRequest):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.configure_custom_openai_provider(
                display_name=req.display_name,
                base_url=req.base_url,
                allow_private_network=req.allow_private_network,
                custom_headers=req.custom_headers,
                clear_custom_headers=req.clear_custom_headers,
                supports_structured_output=req.supports_structured_output,
                model=req.model,
            )
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/byok/{vendor}/configure")
    async def configure_byok_vendor(request: Request, vendor: str, req: BYOKConfigureRequest):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.configure_byok_vendor(
                vendor,
                api_key=req.api_key,
                model=req.model,
                validate=req.validate_connection,
            )
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/byok/{vendor}/validate")
    async def validate_byok_vendor(request: Request, vendor: str, req: BYOKValidateRequest):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.validate_byok_connection(
                vendor=vendor,
                api_key=req.api_key,
                model=req.model,
            )
        except Exception as exc:
            return _provider_error_response(exc)

    @r.get("/byok/{vendor}/models")
    async def list_byok_vendor_models(request: Request, vendor: str, refresh: bool = False):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return {
                "vendor": vendor,
                "models": reg.discover_byok_vendor_models(vendor, use_remote=refresh),
            }
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/byok/{vendor}/model")
    async def set_byok_vendor_model(request: Request, vendor: str, req: BYOKModelRequest):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.set_byok_vendor_model(vendor, model=req.model)
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/byok/{vendor}/favorites")
    async def set_byok_favorite_model(request: Request, vendor: str, req: BYOKFavoriteModelRequest):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.set_byok_favorite_model(vendor, model=req.model, favorite=req.favorite)
        except Exception as exc:
            return _provider_error_response(exc)

    @r.get("/byok/{vendor}/keys")
    async def list_byok_keys(request: Request, vendor: str):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return {"vendor": vendor, "keys": reg.list_byok_keys(vendor)}
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/byok/{vendor}/keys")
    async def add_byok_key(request: Request, vendor: str, req: BYOKKeyCreateRequest):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.add_byok_key(
                vendor,
                name=req.name,
                api_key=req.api_key,
                set_default=req.set_default,
                validate=req.validate_connection,
                model=req.model,
            )
        except Exception as exc:
            return _provider_error_response(exc)

    @r.patch("/byok/{vendor}/keys/{key_id}")
    async def update_byok_key(request: Request, vendor: str, key_id: str, req: BYOKKeyUpdateRequest):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.update_byok_key(
                vendor,
                key_id,
                name=req.name,
                api_key=req.api_key,
                enabled=req.enabled,
                set_default=req.set_default,
                validate=req.validate_connection,
                model=req.model,
            )
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/byok/{vendor}/keys/{key_id}/select")
    async def select_byok_key(request: Request, vendor: str, key_id: str):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.select_byok_key(vendor, key_id)
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/byok/{vendor}/keys/{key_id}/default")
    async def set_default_byok_key(request: Request, vendor: str, key_id: str):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.set_default_byok_key(vendor, key_id)
        except Exception as exc:
            return _provider_error_response(exc)

    @r.post("/byok/{vendor}/keys/{key_id}/validate")
    async def validate_byok_key(
        request: Request,
        vendor: str,
        key_id: str,
        req: Optional[BYOKValidateRequest] = None,
    ):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.validate_byok_key(
                vendor,
                key_id,
                model=req.model if req is not None else None,
            )
        except Exception as exc:
            return _provider_error_response(exc)

    @r.delete("/byok/{vendor}/keys/{key_id}")
    async def delete_byok_key(request: Request, vendor: str, key_id: str):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.delete_byok_key(vendor, key_id)
        except Exception as exc:
            return _provider_error_response(exc)

    @r.delete("/byok/{vendor}/credentials")
    async def delete_byok_vendor_credentials(request: Request, vendor: str):
        _verify_trusted_request(request)
        reg = get_shared_provider_registry()
        try:
            return reg.remove_byok_credential(vendor=vendor)
        except Exception as exc:
            return _provider_error_response(exc)


_register_routes(api_providers_router)
_register_routes(agent_providers_router)
