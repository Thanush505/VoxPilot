"""
VoxPilot - Phase 8E: Advanced AI Provider Manager, OpenRouter, Multi-Key & Custom Provider Tests.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine

from backend.agent.intent import IntentRecognizer
from backend.agent.llm import OllamaLLM
from backend.agent.planner import AgentPlanner
from backend.ai.browser_research import BrowserResearchService
from backend.ai.email_assistant import CredentialStorageError, DPAPICredentialStore, EmailAssistantService
from backend.ai.file_assistant import FileAssistantService
from backend.ai.providers import (
    AIProviderRegistry,
    AIProviderRequest,
    CustomOpenAICompatibleAdapter,
    DEFAULT_OPENROUTER_BASE_URL,
    OpenAIBYOKAdapter,
    OpenRouterBYOKAdapter,
    PROVIDER_BYOK,
    PROVIDER_LOCAL,
    ProviderAuthenticationError,
    ProviderCancelledError,
    ProviderConfigurationError,
    ProviderNotConfiguredError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    WindowsDPAPIProviderCredentialStore,
    assert_no_plaintext_secrets,
    mask_api_key,
    run_provider_chat,
    sanitize_secret,
    validate_custom_headers,
    validate_custom_provider_url,
)
from backend.ai.vision import OllamaVisionProvider
from backend.automation.emergency_stop import get_shared_emergency_stop_manager
from backend.database.models import ProfileProviderConfigRecord
from backend.main import app


@pytest.fixture(autouse=True)
def _reset_emergency_stop():
    mgr = get_shared_emergency_stop_manager()
    mgr.reset_emergency_stop()
    yield
    mgr.reset_emergency_stop()


def _make_registry(
    tmp_path: Path,
    *,
    openai_handler=None,
    openrouter_handler=None,
    custom_handler=None,
) -> AIProviderRegistry:
    db_path = tmp_path / "phase8e_test.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    cred_store = WindowsDPAPIProviderCredentialStore(storage_dir=tmp_path / "creds")
    return AIProviderRegistry(
        engine=engine,
        credential_store=cred_store,
        openai_adapter=(
            OpenAIBYOKAdapter(
                client_factory=lambda t: httpx.Client(transport=httpx.MockTransport(openai_handler), timeout=t)
            )
            if openai_handler
            else OpenAIBYOKAdapter()
        ),
        openrouter_adapter=(
            OpenRouterBYOKAdapter(
                client_factory=lambda t: httpx.Client(transport=httpx.MockTransport(openrouter_handler), timeout=t)
            )
            if openrouter_handler
            else OpenRouterBYOKAdapter()
        ),
        custom_openai_adapter=(
            CustomOpenAICompatibleAdapter(
                client_factory=lambda t: httpx.Client(transport=httpx.MockTransport(custom_handler), timeout=t)
            )
            if custom_handler
            else CustomOpenAICompatibleAdapter()
        ),
    )


def test_mask_api_key_and_no_plaintext_secret_guards():
    assert mask_api_key("sk-or-v1-1234567890abcdef") == "sk-or-••••••••cdef"
    assert mask_api_key("sk-ant-api03-abcdef9876") == "sk-ant-••••••••9876"
    assert mask_api_key("AIzaSyTestGemini123456") == "AIza••••••••3456"
    assert mask_api_key("short") == "••••••••"
    assert "1234567890" not in mask_api_key("sk-or-v1-1234567890abcdef")

    for bad_cfg in (
        {"byok_model": "sk-or-v1-secretkey12345"},
        {"byok_model": "Bearer supersecrettoken1234"},
        {"api_key": "raw-value"},
    ):
        with pytest.raises(ProviderConfigurationError):
            assert_no_plaintext_secrets(bad_cfg)


def test_multi_key_dpapi_encryption_isolation_and_failure(tmp_path: Path):
    store = WindowsDPAPIProviderCredentialStore(storage_dir=tmp_path / "creds")
    k1 = "sk-or-personal-111122223333"
    k2 = "sk-or-development-444455556666"

    ref1 = store.store_credential("work", "openrouter", k1, key_id="key_personal")
    ref2 = store.store_credential("work", "openrouter", k2, key_id="key_dev")
    assert ref1 == "byok:work:openrouter:key_personal"
    assert ref2 == "byok:work:openrouter:key_dev"

    # Encrypted blobs contain zero plaintext
    for p in (tmp_path / "creds").glob("*.dpapi.json"):
        raw = p.read_text(encoding="utf-8")
        assert k1 not in raw
        assert k2 not in raw

    assert store.resolve_credential("work", ref1, expected_vendor="openrouter") == k1
    assert store.resolve_credential("work", ref2, expected_vendor="openrouter") == k2

    # Cross-profile and cross-vendor isolation
    with pytest.raises(ProviderConfigurationError, match="Cross-profile"):
        store.resolve_credential("personal", ref1, expected_vendor="openrouter")
    with pytest.raises(ProviderConfigurationError, match="Cross-vendor"):
        store.resolve_credential("work", ref1, expected_vendor="openai")
    assert store.has_credential("work", ref1, expected_vendor="openai") is False
    assert store.delete_credential("work", ref1, expected_vendor="openai") is False

    # Encrypted secret map for custom headers
    hdr_ref = store.store_secret_map("work", "openai_compatible", {"X-Tenant": "tenant-secret-99"})
    raw_hdr_blob = (tmp_path / "creds" / "byok_work_openai_compatible_headers.dpapi.json").read_text(encoding="utf-8")
    assert "tenant-secret-99" not in raw_hdr_blob
    assert store.resolve_secret_map("work", hdr_ref, expected_vendor="openai_compatible") == {
        "X-Tenant": "tenant-secret-99"
    }

    # Broken DPAPI fails closed
    class _Broken:
        def protect_secret(self, _s: str) -> str:
            raise CredentialStorageError("DPAPI fail")

        def unprotect_secret(self, _s: str) -> str:
            raise CredentialStorageError("DPAPI decrypt fail")

    broken = WindowsDPAPIProviderCredentialStore(storage_dir=tmp_path / "broken", dpapi_backend=_Broken())
    with pytest.raises(ProviderConfigurationError, match="Windows DPAPI"):
        broken.store_credential("default", "openrouter", k1, key_id="k1")


def test_openrouter_auth_catalogue_manual_model_and_errors():
    secret = "sk-or-v1-validkey1234567890"
    seen_models = []

    def _handler(req: httpx.Request) -> httpx.Response:
        assert str(req.url).startswith(DEFAULT_OPENROUTER_BASE_URL)
        assert req.headers["Authorization"] == f"Bearer {secret}"
        assert req.headers["X-Title"] == "VoxPilot"
        if req.url.path.endswith("/auth/key"):
            return httpx.Response(200, json={"data": {"label": "Test Key"}})
        if req.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "openai/gpt-4.1",
                            "name": "OpenAI: GPT-4.1",
                            "context_length": 1047576,
                            "description": "Flagship reasoning model",
                            "supported_parameters": ["tools", "response_format"],
                            "architecture": {"modality": "text+image->text", "input_modalities": ["text", "image"]},
                            "pricing": {"prompt": "0.000002", "completion": "0.000008"},
                        }
                    ]
                },
            )
        if req.url.path.endswith("/chat/completions"):
            body = json.loads(req.content.decode("utf-8"))
            seen_models.append(body["model"])
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "choices": [{"message": {"content": f"OpenRouter reply for {body['model']}"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12},
                },
            )
        return httpx.Response(404)

    adapter = OpenRouterBYOKAdapter(
        client_factory=lambda t: httpx.Client(transport=httpx.MockTransport(_handler), timeout=t)
    )
    health = adapter.validate_credential(secret, model="openai/gpt-4.1")
    assert health.available is True
    assert health.status == "ready"

    models = adapter.discover_models(api_key=secret, force_refresh=True)
    assert len(models) == 1
    assert models[0].id == "openai/gpt-4.1"
    assert models[0].supports_vision is True
    assert models[0].supports_tools is True
    assert models[0].pricing == {"prompt": "0.000002", "completion": "0.000008"}

    # Manual unlisted model ID works even though not in catalogue
    resp = adapter.generate(
        AIProviderRequest(messages=[{"role": "user", "content": "hi"}], model="vendor/unlisted-custom-model:free"),
        api_key=secret,
    )
    assert resp.content == "OpenRouter reply for vendor/unlisted-custom-model:free"
    assert seen_models == ["vendor/unlisted-custom-model:free"]

    # Error normalization without leaking secrets
    for status, body, exc_cls, match_str in (
        (401, {"error": {"message": f"Bad key {secret}"}}, ProviderAuthenticationError, "authentication"),
        (402, {"error": {"message": "Insufficient credits"}}, ProviderUnavailableError, "credits"),
        (429, {"error": {"message": "Rate limit exceeded"}}, ProviderUnavailableError, "rate limit"),
        (404, {"error": {"message": "Model not found: bad/model"}}, ProviderConfigurationError, "model"),
        (400, {"error": {"message": "response_format unsupported by model"}}, ProviderConfigurationError, "capability"),
        (503, {"error": {"message": "Down"}}, ProviderUnavailableError, "unavailable"),
    ):
        err_adapter = OpenRouterBYOKAdapter(
            client_factory=lambda t, s=status, b=body: httpx.Client(
                transport=httpx.MockTransport(lambda _r: httpx.Response(s, json=b)), timeout=t
            )
        )
        with pytest.raises(exc_cls, match=match_str) as ei:
            err_adapter.generate(AIProviderRequest(messages=[{"role": "user", "content": "hi"}]), api_key=secret)
        assert secret not in str(ei.value)

    # Timeout & network error
    timeout_adapter = OpenRouterBYOKAdapter(
        client_factory=lambda t: httpx.Client(
            transport=httpx.MockTransport(lambda _r: (_ for _ in ()).throw(httpx.ReadTimeout("timeout"))), timeout=t
        )
    )
    with pytest.raises(ProviderTimeoutError):
        timeout_adapter.generate(AIProviderRequest(messages=[{"role": "user", "content": "hi"}]), api_key=secret)

    # Emergency stop cancels request
    get_shared_emergency_stop_manager().trigger_emergency_stop(reason="test")
    with pytest.raises(ProviderCancelledError):
        adapter.generate(AIProviderRequest(messages=[{"role": "user", "content": "hi"}]), api_key=secret)


def test_multi_key_lifecycle_switching_default_disable_delete_and_favorites(tmp_path: Path):
    used_auth_headers = []
    personal_key = "sk-or-personal-aaaa1111"
    dev_key = "sk-or-devkey-bbbb2222"
    backup_key = "sk-or-backup-cccc3333"
    invalid_key = "sk-or-invalid-dddd4444"

    def _or_handler(req: httpx.Request) -> httpx.Response:
        auth = req.headers.get("Authorization", "")
        if req.url.path.endswith("/auth/key"):
            if invalid_key in auth:
                return httpx.Response(401, json={"error": {"message": f"Invalid key {invalid_key}"}})
            return httpx.Response(200, json={"data": {"label": "ok"}})
        used_auth_headers.append(auth)
        return httpx.Response(
            200,
            json={"model": "openai/gpt-4.1", "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]},
        )

    reg = _make_registry(tmp_path, openrouter_handler=_or_handler)

    # Add 3 named keys — never auto-activates BYOK
    r1 = reg.add_byok_key("openrouter", name="Personal Key", api_key=personal_key, set_default=True, validate=True, model="openai/gpt-4.1")
    r2 = reg.add_byok_key("openrouter", name="Development Key", api_key=dev_key, set_default=False, validate=True)
    r3 = reg.add_byok_key("openrouter", name="Backup Key", api_key=backup_key, set_default=False, validate=False)
    assert reg.get_profile_config()["active_provider_id"] == PROVIDER_LOCAL
    assert personal_key not in json.dumps(r1)
    assert dev_key not in json.dumps(r2)
    assert backup_key not in json.dumps(r3)

    k1_id = r1["key"]["id"]
    k2_id = r2["key"]["id"]
    k3_id = r3["key"]["id"]

    # Activate OpenRouter explicitly -> uses Personal Key (default/active)
    reg.select_provider(PROVIDER_BYOK, config={"byok_vendor": "openrouter"})
    with patch("backend.ai.providers.runtime.get_shared_provider_registry", return_value=reg):
        assert run_provider_chat([{"role": "user", "content": "hi"}]) == "OK"
    assert used_auth_headers[-1] == f"Bearer {personal_key}"

    # Switch to Development Key -> runtime sends Development Key
    reg.select_byok_key("openrouter", k2_id)
    with patch("backend.ai.providers.runtime.get_shared_provider_registry", return_value=reg):
        assert run_provider_chat([{"role": "user", "content": "hi"}]) == "OK"
    assert used_auth_headers[-1] == f"Bearer {dev_key}"

    # Set Development Key as default
    def_res = reg.set_default_byok_key("openrouter", k2_id)
    assert def_res["key"]["is_default"] is True

    # Disable active key -> blocks generation (no silent fallback to another key or Ollama!)
    reg.update_byok_key("openrouter", k2_id, enabled=False)
    with patch("backend.ai.providers.runtime.get_shared_provider_registry", return_value=reg):
        with pytest.raises(ProviderNotConfiguredError, match="disabled"):
            run_provider_chat([{"role": "user", "content": "hi"}])

    # Re-enable Development Key and replace Backup Key with invalid key -> validate marks invalid without leaking
    reg.update_byok_key("openrouter", k2_id, enabled=True)
    reg.update_byok_key("openrouter", k3_id, name="Invalid Backup", api_key=invalid_key, validate=False)
    with pytest.raises(ProviderAuthenticationError) as ei:
        reg.validate_byok_key("openrouter", k3_id)
    assert invalid_key not in str(ei.value)
    keys_after = {k["id"]: k for k in reg.list_byok_keys("openrouter")}
    assert keys_after[k3_id]["validation_status"] == "invalid"
    assert invalid_key not in json.dumps(keys_after)

    # Favourites & recents + manual model ID entry
    reg.set_byok_vendor_model("openrouter", model="custom/unlisted-model-v2")
    fav_res = reg.set_byok_favorite_model("openrouter", model="custom/unlisted-model-v2", favorite=True)
    assert "custom/unlisted-model-v2" in fav_res["favorite_models"]
    vendors = {v["vendor"]: v for v in reg.list_byok_vendors()}
    assert "custom/unlisted-model-v2" in vendors["openrouter"]["recent_models"]
    assert "custom/unlisted-model-v2" in vendors["openrouter"]["favorite_models"]

    # Delete keys progressively -> promotes remaining enabled key, then reverts to Local on last delete
    reg.delete_byok_key("openrouter", k2_id)
    assert reg.get_profile_config()["active_provider_id"] == PROVIDER_BYOK
    reg.delete_byok_key("openrouter", k1_id)
    last_del = reg.delete_byok_key("openrouter", k3_id)
    assert last_del["remaining_keys"] == 0
    assert last_del["profile_config"]["active_provider_id"] == PROVIDER_LOCAL


def test_custom_provider_url_security_encrypted_headers_and_generation(tmp_path: Path):
    # Unsafe URLs blocked by default
    for bad_url in (
        "http://api.example.com/v1",
        "https://localhost:8000/v1",
        "https://127.0.0.1/v1",
        "https://10.0.0.5/v1",
        "https://192.168.1.20/v1",
        "https://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
        "https://user:pass@api.example.com/v1",
    ):
        with pytest.raises(ProviderConfigurationError):
            validate_custom_provider_url(bad_url, allow_private_network=False)

    # Private LAN allowed ONLY with explicit opt-in; metadata IP still blocked
    assert validate_custom_provider_url("http://192.168.1.20:8080/v1/", allow_private_network=True) == "http://192.168.1.20:8080/v1"
    with pytest.raises(ProviderConfigurationError, match="link-local"):
        validate_custom_provider_url("http://169.254.169.254/v1", allow_private_network=True)

    # Header validation
    with pytest.raises(ProviderConfigurationError):
        validate_custom_headers({"Host": "evil.com"})
    with pytest.raises(ProviderConfigurationError):
        validate_custom_headers({"X-Bad": "val\r\nInjected: 1"})

    seen_headers = {}
    api_key = "custom-secret-token-xyz999"
    hdr_secret = "org-header-secret-777"

    def _custom_handler(req: httpx.Request) -> httpx.Response:
        seen_headers.update(dict(req.headers))
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "my-custom-llm"}]})
        return httpx.Response(
            200,
            json={"model": "my-custom-llm", "choices": [{"message": {"content": "Custom gateway OK"}, "finish_reason": "stop"}]},
        )

    reg = _make_registry(tmp_path, custom_handler=_custom_handler)
    res = reg.configure_custom_openai_provider(
        display_name="My Gateway",
        base_url="https://gateway.example.org/v1",
        allow_private_network=False,
        custom_headers={"X-Org-Key": hdr_secret},
        supports_structured_output=True,
        model="my-custom-llm",
    )
    assert res["custom_config"]["display_name"] == "My Gateway"
    assert res["custom_config"]["header_names"] == ["X-Org-Key"]
    assert hdr_secret not in json.dumps(res)

    reg.add_byok_key("openai_compatible", name="Gateway Main", api_key=api_key, set_default=True, validate=True)
    reg.select_provider(PROVIDER_BYOK, config={"byok_vendor": "openai_compatible"})

    with patch("backend.ai.providers.runtime.get_shared_provider_registry", return_value=reg):
        out = run_provider_chat([{"role": "user", "content": "hi"}], json_mode=True)
        assert out == "Custom gateway OK"

    assert seen_headers.get("authorization") == f"Bearer {api_key}"
    assert seen_headers.get("x-org-key") == hdr_secret

    # Secret sanitization includes custom header values
    assert hdr_secret not in sanitize_secret(f"err {hdr_secret}", api_key, extra_secrets=[hdr_secret])


def test_openrouter_runtime_integration_across_agent_and_assistants(tmp_path: Path):
    secret = "sk-or-v1-runtime-integ-123456"

    def _handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/auth/key"):
            return httpx.Response(200, json={"data": {}})
        body = json.loads(req.content.decode("utf-8"))
        sys_prompt = body["messages"][0]["content"].lower()
        if "steps" in sys_prompt:
            content = json.dumps({
                "steps": [
                    {
                        "action": "open_application",
                        "parameters": {"application_name": "notepad"},
                        "description": "Open Notepad",
                        "requires_confirmation": False,
                    }
                ]
            })
        elif "intent" in sys_prompt and "classify" in sys_prompt:
            content = json.dumps({"intent": "open_application", "confidence": 0.91, "reason": "Open app"})
        elif "subject" in sys_prompt and "body" in sys_prompt:
            content = json.dumps({"subject": "OR Sync", "body": "OpenRouter draft body"})
        else:
            content = "OpenRouter runtime answer"
        return httpx.Response(
            200,
            json={"model": body["model"], "choices": [{"message": {"content": content}, "finish_reason": "stop"}]},
        )

    reg = _make_registry(tmp_path, openrouter_handler=_handler)
    reg.add_byok_key("openrouter", name="Main", api_key=secret, set_default=True, validate=True, model="openai/gpt-4.1")
    reg.select_provider(PROVIDER_BYOK, config={"byok_vendor": "openrouter"})

    with patch("backend.ai.providers.runtime.get_shared_provider_registry", return_value=reg), \
         patch("backend.ai.vision.ollama.chat") as mock_vision_ollama:
        # LangGraph / LLM
        llm = OllamaLLM(model="qwen3:4b")
        assert llm.generate_contextual_response("Hello") == "OpenRouter runtime answer"

        # IntentRecognizer & AgentPlanner
        intent = IntentRecognizer().recognize_intent("Please do that task with the app")
        assert intent["intent"] == "open_application"
        plan = AgentPlanner().create_plan("Coordinate launching my workspace", "open_application")
        assert plan["steps"][0]["action"] == "open_application"

        # File Assistant grounded LLM
        file_svc = FileAssistantService(project_root=tmp_path)
        fa_res = file_svc._run_grounded_llm("Summarize carefully", "Sample text", [], "summarize")
        assert fa_res["success"] is True
        assert fa_res["message"] == "OpenRouter runtime answer"

        # Browser Research Assistant
        browser_svc = BrowserResearchService()
        assert isinstance(browser_svc, BrowserResearchService)
        assert run_provider_chat([{"role": "user", "content": "Summarize research"}]) == "OpenRouter runtime answer"

        # Email Assistant
        email_svc = EmailAssistantService(credential_store=DPAPICredentialStore(storage_dir=tmp_path / "email"))
        draft = email_svc.generate_draft(profile_id="default", instruction="Draft a sync email", to=["a@example.com"])
        assert draft["success"] is True
        assert draft["draft"]["subject"] == "OR Sync"

        # Vision refuses unsupported external provider cleanly without calling Ollama
        vis = OllamaVisionProvider().analyze_image("ZmFrZQ==", "What is this?")
        assert vis.available is False
        assert vis.status == "unsupported_capability"
        mock_vision_ollama.assert_not_called()


def test_fastapi_advanced_provider_manager_endpoints_and_non_disclosure(tmp_path: Path):
    secret = "sk-or-v1-fastapi-secret-55556666"
    hdr_val = "hdr-secret-abc-999"

    reg = _make_registry(
        tmp_path,
        openrouter_handler=lambda r: (
            httpx.Response(200, json={"data": {}})
            if r.url.path.endswith("/auth/key")
            else httpx.Response(200, json={"data": [{"id": "openai/gpt-4.1", "name": "GPT-4.1"}]})
        ),
        custom_handler=lambda _r: httpx.Response(200, json={"data": [{"id": "my-model"}]}),
    )
    client = TestClient(app)
    fake_hw = SimpleNamespace(ollama=SimpleNamespace(reachable=True))

    with patch("backend.api.providers.get_shared_provider_registry", return_value=reg), \
         patch("backend.ai.providers.local_ollama.get_shared_hardware_monitor") as mock_hm, \
         patch("backend.ai.providers.local_ollama.get_shared_model_manager") as mock_mm:
        mock_hm.return_value.get_hardware_snapshot.return_value = fake_hw
        mock_mm.return_value.list_installed_models.return_value = [SimpleNamespace(name="qwen3:4b")]

        r_add = client.post(
            "/api/providers/byok/openrouter/keys",
            json={
                "name": "Personal Key",
                "api_key": secret,
                "set_default": True,
                "validate_connection": True,
                "model": "openai/gpt-4.1",
            },
        )
        assert r_add.status_code == 200
        assert secret not in r_add.text
        assert "credential_ref" not in r_add.text
        key_id = r_add.json()["key"]["id"]

        # List, validate, favourite, update, select, delete
        r_list = client.get("/api/providers/byok/openrouter/keys")
        assert r_list.status_code == 200
        assert len(r_list.json()["keys"]) == 1
        assert secret not in r_list.text

        r_val = client.post(f"/api/providers/byok/openrouter/keys/{key_id}/validate", json={})
        assert r_val.status_code == 200
        assert r_val.json()["valid"] is True

        r_fav = client.post(
            "/api/providers/byok/openrouter/favorites",
            json={"model": "openai/gpt-4.1", "favorite": True},
        )
        assert r_fav.status_code == 200
        assert "openai/gpt-4.1" in r_fav.json()["favorite_models"]

        r_patch = client.patch(
            f"/api/providers/byok/openrouter/keys/{key_id}",
            json={"name": "Renamed Key", "enabled": True},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["key"]["name"] == "Renamed Key"

        # Custom provider settings endpoint
        r_cp = client.post(
            "/api/providers/byok/openai_compatible/settings",
            json={
                "display_name": "Test GW",
                "base_url": "https://gw.example.com/v1",
                "allow_private_network": False,
                "custom_headers": {"X-Auth-Extra": hdr_val},
            },
        )
        assert r_cp.status_code == 200
        assert hdr_val not in r_cp.text
        assert "headers_credential_ref" not in r_cp.text

        # SQLite config never contains plaintext secrets
        with Session(reg._get_engine()) as session:
            rec = session.get(ProfileProviderConfigRecord, "default")
            assert rec is not None
            assert secret not in (rec.config_json or "")
            assert hdr_val not in (rec.config_json or "")

        # Public GET /api/providers never exposes secrets or credential refs
        r_all = client.get("/api/providers")
        assert r_all.status_code == 200
        assert secret not in r_all.text
        assert hdr_val not in r_all.text
        assert "credential_ref" not in r_all.text

        r_del = client.delete(f"/api/providers/byok/openrouter/keys/{key_id}")
        assert r_del.status_code == 200
        assert r_del.json()["remaining_keys"] == 0
