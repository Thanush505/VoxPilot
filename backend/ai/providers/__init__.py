"""VoxPilot Three-Mode AI Provider Package (Phases 8A–8E)."""

from backend.ai.providers.base import (
    AIProvider,
    AIProviderError,
    AIProviderRequest,
    AIProviderResponse,
    CredentialStoreInterface,
    PROVIDER_BYOK,
    PROVIDER_LOCAL,
    PROVIDER_VOXPILOT_CLOUD,
    ProviderAuthenticationError,
    ProviderCancelledError,
    ProviderCapabilities,
    ProviderConfigurationError,
    ProviderHealth,
    ProviderModelInfo,
    ProviderNotConfiguredError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    VALID_PROVIDER_IDS,
    assert_no_plaintext_secrets,
)
from backend.ai.providers.anthropic_adapter import AnthropicBYOKAdapter, DEFAULT_ANTHROPIC_MODEL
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
from backend.ai.providers.gemini_adapter import DEFAULT_GEMINI_MODEL, GeminiBYOKAdapter
from backend.ai.providers.local_ollama import LocalOllamaProvider
from backend.ai.providers.openai_adapter import DEFAULT_OPENAI_MODEL, OpenAIBYOKAdapter
from backend.ai.providers.openrouter_adapter import (
    DEFAULT_OPENROUTER_BASE_URL,
    DEFAULT_OPENROUTER_MODEL,
    OpenRouterBYOKAdapter,
)
from backend.ai.providers.placeholders import BYOKProvider, CONFIGURABLE_BYOK_VENDORS, VoxPilotCloudProvider
from backend.ai.providers.registry import AIProviderRegistry, get_shared_provider_registry
from backend.ai.providers.runtime import resolve_runtime_provider, run_provider_chat

__all__ = [
    "AIProvider",
    "AIProviderError",
    "AIProviderRegistry",
    "AIProviderRequest",
    "AIProviderResponse",
    "AnthropicBYOKAdapter",
    "BYOKProvider",
    "CONFIGURABLE_BYOK_VENDORS",
    "CredentialStoreInterface",
    "CustomOpenAICompatibleAdapter",
    "DEFAULT_ANTHROPIC_MODEL",
    "DEFAULT_CUSTOM_DISPLAY_NAME",
    "DEFAULT_CUSTOM_MODEL",
    "DEFAULT_GEMINI_MODEL",
    "DEFAULT_OPENAI_MODEL",
    "DEFAULT_OPENROUTER_BASE_URL",
    "DEFAULT_OPENROUTER_MODEL",
    "GeminiBYOKAdapter",
    "LocalOllamaProvider",
    "OpenAIBYOKAdapter",
    "OpenRouterBYOKAdapter",
    "PROVIDER_BYOK",
    "PROVIDER_LOCAL",
    "PROVIDER_VOXPILOT_CLOUD",
    "ProviderAuthenticationError",
    "ProviderCancelledError",
    "ProviderCapabilities",
    "ProviderConfigurationError",
    "ProviderHealth",
    "ProviderModelInfo",
    "ProviderNotConfiguredError",
    "ProviderTimeoutError",
    "ProviderUnavailableError",
    "VALID_PROVIDER_IDS",
    "VoxPilotCloudProvider",
    "WindowsDPAPIProviderCredentialStore",
    "assert_no_plaintext_secrets",
    "get_shared_provider_registry",
    "mask_api_key",
    "resolve_runtime_provider",
    "run_provider_chat",
    "sanitize_secret",
    "validate_custom_headers",
    "validate_custom_provider_url",
]
