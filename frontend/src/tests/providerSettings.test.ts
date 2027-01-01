import { describe, it, expect, vi, beforeEach } from 'vitest';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import apiClient from '../api/client';
import ProviderSettingsCard from '../components/settings/ProviderSettingsCard';

describe('Phase 8B–8E AI Provider Manager & BYOK API Client', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls provider list, active provider, BYOK configure, validate, select, and delete endpoints', async () => {
    const mockPayload = {
      profile_config: {
        profile_id: 'default',
        active_provider_id: 'local',
        local_model: 'qwen3:4b',
        byok_vendor: 'openai',
        byok_model: 'gpt-4o-mini',
        has_byok_credential: true,
      },
      health: {
        provider_id: 'local',
        available: true,
        configured: true,
        status: 'ready',
        active_model: 'qwen3:4b',
      },
      capabilities: {
        streaming: false,
        structured_output: false,
        tool_calling: false,
        vision: false,
        local_only: true,
      },
    };
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      text: async () => JSON.stringify(mockPayload),
      json: async () => mockPayload,
    });

    vi.stubGlobal('fetch', fetchMock);

    const activeRes = await apiClient.getActiveProvider();
    expect(activeRes.ok).toBe(true);
    expect(activeRes.data?.profile_config.active_provider_id).toBe('local');
    expect(activeRes.data?.profile_config.has_byok_credential).toBe(true);

    await apiClient.configureOpenAIBYOK({
      api_key: 'sk-test-123456',
      model: 'gpt-4o-mini',
      validate_connection: true,
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openai/configure'),
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.selectProvider('byok');
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/select'),
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.removeOpenAIBYOKCredentials();
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openai/credentials'),
      expect.objectContaining({ method: 'DELETE' })
    );

    await apiClient.configureBYOKVendor('anthropic', {
      api_key: 'sk-ant-test-123456',
      model: 'claude-sonnet-4-20250514',
      validate_connection: true,
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/anthropic/configure'),
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.configureBYOKVendor('google', {
      api_key: 'AIzaSyTestGemini123456',
      model: 'gemini-2.5-flash',
      validate_connection: true,
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/google/configure'),
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.getBYOKVendorModels('google', true);
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/google/models?refresh=true'),
      expect.any(Object)
    );
  });

  it('exposes OpenRouter, multi-key management, favourites, and custom provider API methods', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      text: async () => JSON.stringify({ ok: true }),
      json: async () => ({ ok: true }),
    });
    vi.stubGlobal('fetch', fetchMock);

    await apiClient.listBYOKKeys('openrouter');
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openrouter/keys'),
      expect.any(Object)
    );

    await apiClient.addBYOKKey('openrouter', {
      name: 'Personal Key',
      api_key: 'sk-or-test-1234567890',
      set_default: true,
      validate_connection: true,
      model: 'openai/gpt-4.1',
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openrouter/keys'),
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.updateBYOKKey('openrouter', 'key_1', {
      name: 'Dev Key',
      enabled: false,
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openrouter/keys/key_1'),
      expect.objectContaining({ method: 'PATCH' })
    );

    await apiClient.selectBYOKKey('openrouter', 'key_1');
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openrouter/keys/key_1/select'),
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.setDefaultBYOKKey('openrouter', 'key_1');
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openrouter/keys/key_1/default'),
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.validateBYOKKey('openrouter', 'key_1', { model: 'openai/gpt-4.1' });
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openrouter/keys/key_1/validate'),
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.deleteBYOKKey('openrouter', 'key_1');
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openrouter/keys/key_1'),
      expect.objectContaining({ method: 'DELETE' })
    );

    await apiClient.setBYOKFavoriteModel('openrouter', 'anthropic/claude-3.7-sonnet', true);
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openrouter/favorites'),
      expect.objectContaining({ method: 'POST' })
    );

    await apiClient.updateCustomProviderSettings({
      display_name: 'My Gateway',
      base_url: 'https://llm.example.com/v1',
      allow_private_network: false,
      custom_headers: { 'X-Org': 'org-1' },
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/providers/byok/openai_compatible/settings'),
      expect.objectContaining({ method: 'POST' })
    );
  });

  it('renders all 6 providers, model search/manual entry, and tab controls without exposing secrets', () => {
    const html = renderToStaticMarkup(
      React.createElement(ProviderSettingsCard, { isBackendConnected: true })
    );
    expect(html).toContain('data-testid="provider-settings-card"');
    expect(html).toContain('Local Ollama');
    expect(html).toContain('OpenAI');
    expect(html).toContain('Anthropic Claude');
    expect(html).toContain('Google Gemini');
    expect(html).toContain('OpenRouter');
    expect(html).toContain('Custom OpenAI-Compatible');
    expect(html).toContain('data-testid="provider-tab-model"');
    expect(html).toContain('data-testid="provider-tab-keys"');
    expect(html).toContain('data-testid="provider-tab-settings"');
    expect(html).toContain('data-testid="manual-model-id-input"');
    expect(html).toContain('data-testid="model-search-input"');
    expect(html).toContain('VoxPilot Cloud');
    expect(html).not.toContain('sk-or-test');
    expect(html).not.toContain('sk-ant-test');
  });
});
