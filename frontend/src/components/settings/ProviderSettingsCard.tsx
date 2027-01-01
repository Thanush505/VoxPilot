import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Cloud,
  Cpu,
  Eye,
  EyeOff,
  Globe,
  KeyRound,
  Lock,
  Pencil,
  Plus,
  Power,
  RefreshCw,
  Search,
  Server,
  ShieldCheck,
  Sparkles,
  Star,
  Trash2,
  X,
  Zap,
} from 'lucide-react';
import apiClient from '../../api/client';
import type {
  AIProviderModelInfo,
  BYOKApiKeyMetadata,
  BYOKVendorId,
  BYOKVendorStatus,
  ProfileProviderConfig,
} from '../../api/types';
import { useOptionalAICore } from '../../context/AICoreContext';
import { StatusPill } from '../ui/DesignSystem';

interface ProviderSettingsCardProps {
  isBackendConnected: boolean;
}

type SelectedTarget = 'local' | BYOKVendorId;
type ConfigTab = 'model' | 'keys' | 'settings';

const DEFAULT_VENDORS: BYOKVendorStatus[] = [
  {
    vendor: 'openai',
    display_name: 'OpenAI',
    configured: false,
    is_active: false,
    selected_model: 'gpt-4o-mini',
    capabilities: { streaming: false, structured_output: true, tool_calling: false, vision: false, local_only: false },
    models: [
      { id: 'gpt-4o-mini', name: 'GPT-4o mini', context_length: 128000, supports_tools: false, supports_vision: false },
      { id: 'gpt-4o', name: 'GPT-4o', context_length: 128000, supports_tools: false, supports_vision: false },
      { id: 'gpt-4.1-mini', name: 'GPT-4.1 mini', context_length: 1047576, supports_tools: false, supports_vision: false },
      { id: 'gpt-4.1', name: 'GPT-4.1', context_length: 1047576, supports_tools: false, supports_vision: false },
      { id: 'o4-mini', name: 'o4-mini', context_length: 200000, supports_tools: false, supports_vision: false },
    ],
    key_count: 0,
    enabled_key_count: 0,
    keys: [],
    connection_status: 'not_configured',
    favorite_models: [],
    recent_models: [],
    base_url: 'https://api.openai.com/v1',
  },
  {
    vendor: 'anthropic',
    display_name: 'Anthropic Claude',
    configured: false,
    is_active: false,
    selected_model: 'claude-sonnet-4-20250514',
    capabilities: { streaming: false, structured_output: false, tool_calling: false, vision: false, local_only: false },
    models: [
      { id: 'claude-sonnet-4-20250514', name: 'Claude Sonnet 4', supports_tools: false, supports_vision: false },
      { id: 'claude-3-7-sonnet-latest', name: 'Claude 3.7 Sonnet', supports_tools: false, supports_vision: false },
      { id: 'claude-3-5-haiku-latest', name: 'Claude 3.5 Haiku', supports_tools: false, supports_vision: false },
    ],
    key_count: 0,
    enabled_key_count: 0,
    keys: [],
    connection_status: 'not_configured',
    favorite_models: [],
    recent_models: [],
    base_url: 'https://api.anthropic.com/v1',
  },
  {
    vendor: 'google',
    display_name: 'Google Gemini',
    configured: false,
    is_active: false,
    selected_model: 'gemini-2.5-flash',
    capabilities: { streaming: false, structured_output: true, tool_calling: false, vision: false, local_only: false },
    models: [
      { id: 'gemini-2.5-flash', name: 'Gemini 2.5 Flash', supports_tools: false, supports_vision: false },
      { id: 'gemini-2.5-pro', name: 'Gemini 2.5 Pro', supports_tools: false, supports_vision: false },
      { id: 'gemini-2.0-flash', name: 'Gemini 2.0 Flash', supports_tools: false, supports_vision: false },
    ],
    key_count: 0,
    enabled_key_count: 0,
    keys: [],
    connection_status: 'not_configured',
    favorite_models: [],
    recent_models: [],
    base_url: 'https://generativelanguage.googleapis.com/v1beta',
  },
  {
    vendor: 'openrouter',
    display_name: 'OpenRouter',
    configured: false,
    is_active: false,
    selected_model: 'openai/gpt-4.1',
    capabilities: { streaming: false, structured_output: true, tool_calling: false, vision: false, local_only: false },
    models: [
      { id: 'openai/gpt-4.1', name: 'OpenAI: GPT-4.1', context_length: 1047576, supports_tools: false, supports_vision: false },
      { id: 'openai/gpt-4o-mini', name: 'OpenAI: GPT-4o mini', context_length: 128000, supports_tools: false, supports_vision: false },
      { id: 'anthropic/claude-3.7-sonnet', name: 'Anthropic: Claude 3.7 Sonnet', context_length: 200000, supports_tools: false, supports_vision: false },
      { id: 'google/gemini-2.5-flash', name: 'Google: Gemini 2.5 Flash', context_length: 1048576, supports_tools: false, supports_vision: false },
    ],
    key_count: 0,
    enabled_key_count: 0,
    keys: [],
    connection_status: 'not_configured',
    favorite_models: [],
    recent_models: [],
    base_url: 'https://openrouter.ai/api/v1',
  },
  {
    vendor: 'openai_compatible',
    display_name: 'Custom OpenAI-Compatible',
    configured: false,
    is_active: false,
    selected_model: 'gpt-4o-mini',
    capabilities: { streaming: false, structured_output: true, tool_calling: false, vision: false, local_only: false },
    models: [],
    key_count: 0,
    enabled_key_count: 0,
    keys: [],
    connection_status: 'not_configured',
    favorite_models: [],
    recent_models: [],
    base_url: '',
    custom_config: {
      display_name: 'Custom OpenAI-Compatible',
      base_url: '',
      allow_private_network: false,
      header_names: [],
      has_custom_headers: false,
      supports_structured_output: true,
    },
  },
];

const VENDOR_KEY_PLACEHOLDERS: Record<BYOKVendorId, string> = {
  openai: 'sk-...',
  anthropic: 'sk-ant-...',
  google: 'AIza...',
  openrouter: 'sk-or-...',
  openai_compatible: 'Enter API key...',
};

const VENDOR_SHORT_LABELS: Record<BYOKVendorId, string> = {
  openai: 'OpenAI',
  anthropic: 'Anthropic Claude',
  google: 'Google Gemini',
  openrouter: 'OpenRouter',
  openai_compatible: 'Custom OpenAI-Compatible',
};

function renderVendorIcon(vendor: BYOKVendorId) {
  switch (vendor) {
    case 'openai':
      return <Sparkles size={15} />;
    case 'anthropic':
      return <Bot size={15} />;
    case 'google':
      return <Zap size={15} />;
    case 'openrouter':
      return <Globe size={15} />;
    case 'openai_compatible':
      return <Server size={15} />;
  }
}

function formatContext(ctx?: number | null): string {
  if (!ctx || ctx <= 0) return '';
  if (ctx >= 1_000_000) return `${(ctx / 1_000_000).toFixed(ctx % 1_000_000 === 0 ? 0 : 1)}M ctx`;
  if (ctx >= 1000) return `${Math.round(ctx / 1000)}K ctx`;
  return `${ctx} ctx`;
}

function formatTimestamp(iso?: string | null): string {
  if (!iso) return 'Never';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 'Never';
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function connectionStatusPill(status?: string): { variant: 'success' | 'danger' | 'neutral' | 'accent'; label: string } {
  switch (status) {
    case 'valid':
      return { variant: 'success', label: 'Connected' };
    case 'invalid':
      return { variant: 'danger', label: 'Auth Error' };
    case 'configured':
      return { variant: 'accent', label: 'Configured' };
    default:
      return { variant: 'neutral', label: 'Not configured' };
  }
}

export const ProviderSettingsCard: React.FC<ProviderSettingsCardProps> = ({
  isBackendConnected,
}) => {
  const aiCore = useOptionalAICore();

  const [activeConfig, setActiveConfig] = useState<ProfileProviderConfig | null>(null);
  const [vendors, setVendors] = useState<BYOKVendorStatus[]>(DEFAULT_VENDORS);
  const [selectedTarget, setSelectedTarget] = useState<SelectedTarget>('openrouter');
  const [activeTab, setActiveTab] = useState<ConfigTab>('model');

  // Model selector state
  const [modelSearch, setModelSearch] = useState('');
  const [manualModelInput, setManualModelInput] = useState('');
  const [discoveredModels, setDiscoveredModels] = useState<
    Partial<Record<BYOKVendorId, AIProviderModelInfo[]>>
  >({});

  // Multi-key form & row state
  const [showAddKeyForm, setShowAddKeyForm] = useState(false);
  const [newKeyName, setNewKeyName] = useState('');
  const [newKeySecret, setNewKeySecret] = useState('');
  const [showNewKeySecret, setShowNewKeySecret] = useState(false);
  const [newKeySetDefault, setNewKeySetDefault] = useState(true);
  const [newKeyValidate, setNewKeyValidate] = useState(true);
  const [revealedKeyIds, setRevealedKeyIds] = useState<Record<string, boolean>>({});
  const [editingKeyId, setEditingKeyId] = useState<string | null>(null);
  const [editKeyName, setEditKeyName] = useState('');
  const [editKeySecret, setEditKeySecret] = useState('');
  const [showEditKeySecret, setShowEditKeySecret] = useState(false);
  const [confirmDeleteKeyId, setConfirmDeleteKeyId] = useState<string | null>(null);

  // Custom OpenAI-compatible settings state
  const [customDisplayName, setCustomDisplayName] = useState('Custom OpenAI-Compatible');
  const [customBaseUrl, setCustomBaseUrl] = useState('');
  const [customAllowPrivate, setCustomAllowPrivate] = useState(false);
  const [customStructuredOutput, setCustomStructuredOutput] = useState(true);
  const [customHeaderPairs, setCustomHeaderPairs] = useState<Array<{ key: string; value: string }>>([]);

  // Loading & feedback
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [validating, setValidating] = useState(false);
  const [refreshingModels, setRefreshingModels] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const loadProviderState = useCallback(async () => {
    if (!isBackendConnected) return;
    setLoading(true);
    try {
      const [listRes, activeRes] = await Promise.all([
        apiClient.getProviders(),
        apiClient.getActiveProvider(),
      ]);
      if (listRes.ok && listRes.data?.byok_vendors && listRes.data.byok_vendors.length > 0) {
        const merged = DEFAULT_VENDORS.map((def) => {
          const live = listRes.data!.byok_vendors!.find((v) => v.vendor === def.vendor);
          return live ? { ...def, ...live } : def;
        });
        setVendors(merged);

        const custom = merged.find((v) => v.vendor === 'openai_compatible')?.custom_config;
        if (custom) {
          setCustomDisplayName(custom.display_name || 'Custom OpenAI-Compatible');
          setCustomBaseUrl(custom.base_url || '');
          setCustomAllowPrivate(Boolean(custom.allow_private_network));
          setCustomStructuredOutput(Boolean(custom.supports_structured_output));
        }
      }
      if (activeRes.ok && activeRes.data) {
        setActiveConfig(activeRes.data.profile_config);
      }
    } finally {
      setLoading(false);
    }
  }, [isBackendConnected]);

  useEffect(() => {
    loadProviderState();
  }, [loadProviderState]);

  const currentVendorId: BYOKVendorId | null = selectedTarget === 'local' ? null : selectedTarget;
  const selectedVendorStatus =
    (currentVendorId ? vendors.find((v) => v.vendor === currentVendorId) : null) ||
    DEFAULT_VENDORS[0];

  const displayNameForVendor = (v: BYOKVendorStatus) =>
    v.vendor === 'openai_compatible'
      ? v.custom_config?.display_name || v.display_name || VENDOR_SHORT_LABELS.openai_compatible
      : VENDOR_SHORT_LABELS[v.vendor] || v.display_name;

  useEffect(() => {
    if (currentVendorId) {
      setManualModelInput(selectedVendorStatus.selected_model || '');
    }
  }, [currentVendorId, selectedVendorStatus.selected_model]);

  const availableModels = useMemo(() => {
    if (!currentVendorId) return [];
    const list =
      discoveredModels[currentVendorId] && discoveredModels[currentVendorId]!.length > 0
        ? discoveredModels[currentVendorId]!
        : selectedVendorStatus.models;
    return list || [];
  }, [currentVendorId, discoveredModels, selectedVendorStatus.models]);

  const filteredModels = useMemo(() => {
    const q = modelSearch.trim().toLowerCase();
    if (!q) return availableModels;
    return availableModels.filter(
      (m) =>
        m.id.toLowerCase().includes(q) ||
        m.name.toLowerCase().includes(q) ||
        (m.description || '').toLowerCase().includes(q)
    );
  }, [availableModels, modelSearch]);

  const selectedModelInfo = useMemo(() => {
    return availableModels.find((m) => m.id === selectedVendorStatus.selected_model) || null;
  }, [availableModels, selectedVendorStatus.selected_model]);

  const favoriteModels = selectedVendorStatus.favorite_models || [];
  const recentModels = selectedVendorStatus.recent_models || [];
  const savedKeys: BYOKApiKeyMetadata[] = selectedVendorStatus.keys || [];

  const handleSelectCard = (target: SelectedTarget) => {
    setSelectedTarget(target);
    setFeedback(null);
    setModelSearch('');
    setConfirmDeleteKeyId(null);
    setEditingKeyId(null);
    setShowAddKeyForm(false);
    if (target === 'openai_compatible') {
      const custom = vendors.find((v) => v.vendor === 'openai_compatible');
      if (!custom?.custom_config?.base_url) {
        setActiveTab('settings');
        return;
      }
    }
    if (target !== 'local') {
      const v = vendors.find((item) => item.vendor === target);
      if ((v?.key_count ?? 0) === 0 && target !== 'openai_compatible') {
        setShowAddKeyForm(true);
      }
      setActiveTab('model');
    }
  };

  const handleActivateLocal = async () => {
    setFeedback(null);
    setSwitching(true);
    try {
      const res = await apiClient.selectProvider('local');
      if (res.ok && res.data) {
        setActiveConfig(res.data.profile_config);
        await loadProviderState();
        void aiCore?.refreshActiveProvider();
        setFeedback({
          type: 'success',
          text: `Switched active provider to Local Ollama (${res.data.profile_config.local_model}).`,
        });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not switch to Local Ollama.' });
      }
    } finally {
      setSwitching(false);
    }
  };

  const handleActivateVendor = async (vendor: BYOKVendorId) => {
    setFeedback(null);
    setSwitching(true);
    try {
      const vStatus = vendors.find((v) => v.vendor === vendor);
      const res = await apiClient.selectProvider('byok', {
        byok_vendor: vendor,
        byok_model: vStatus?.selected_model,
      });
      if (res.ok && res.data) {
        setActiveConfig(res.data.profile_config);
        await loadProviderState();
        void aiCore?.refreshActiveProvider();
        setFeedback({
          type: 'success',
          text: `Activated ${vStatus ? displayNameForVendor(vStatus) : VENDOR_SHORT_LABELS[vendor]} (${
            res.data.profile_config.byok_model || vStatus?.selected_model
          }).`,
        });
      } else {
        setFeedback({
          type: 'error',
          text: res.error || `Could not activate ${VENDOR_SHORT_LABELS[vendor]}.`,
        });
      }
    } finally {
      setSwitching(false);
    }
  };

  const handleApplyModel = async (modelId: string) => {
    if (!currentVendorId || !isBackendConnected) return;
    const trimmed = modelId.trim();
    if (!trimmed) {
      setFeedback({ type: 'error', text: 'Please enter a valid model ID.' });
      return;
    }
    setFeedback(null);
    setBusy(true);
    try {
      const res = await apiClient.setBYOKVendorModel(currentVendorId, trimmed);
      if (res.ok && res.data) {
        setActiveConfig(res.data.profile_config);
        setManualModelInput(trimmed);
        await loadProviderState();
        void aiCore?.refreshActiveProvider();
        setFeedback({
          type: 'success',
          text: `${displayNameForVendor(selectedVendorStatus)} model set to ${trimmed}.`,
        });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not update selected model.' });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleToggleFavorite = async (modelId: string) => {
    if (!currentVendorId || !isBackendConnected || !modelId.trim()) return;
    const isFav = favoriteModels.includes(modelId);
    const res = await apiClient.setBYOKFavoriteModel(currentVendorId, modelId, !isFav);
    if (res.ok) {
      await loadProviderState();
    } else {
      setFeedback({ type: 'error', text: res.error || 'Could not update favourites.' });
    }
  };

  const handleRefreshModels = async () => {
    if (!currentVendorId) return;
    setFeedback(null);
    setRefreshingModels(true);
    try {
      const res = await apiClient.getBYOKVendorModels(currentVendorId, true);
      if (res.ok && res.data?.models) {
        setDiscoveredModels((prev) => ({
          ...prev,
          [currentVendorId]: res.data!.models,
        }));
        setFeedback({
          type: 'success',
          text: `Loaded ${res.data.models.length} models from ${displayNameForVendor(selectedVendorStatus)}.`,
        });
      } else {
        setFeedback({
          type: 'error',
          text: res.error || `Could not refresh models for ${displayNameForVendor(selectedVendorStatus)}.`,
        });
      }
    } finally {
      setRefreshingModels(false);
    }
  };

  const handleValidateActive = async () => {
    if (!currentVendorId) return;
    setFeedback(null);
    setValidating(true);
    try {
      const res = await apiClient.validateBYOKVendor(currentVendorId, {
        model: selectedVendorStatus.selected_model,
      });
      await loadProviderState();
      if (res.ok && res.data) {
        setFeedback({
          type: 'success',
          text: `${displayNameForVendor(selectedVendorStatus)} connection verified (${
            res.data.health.active_model || selectedVendorStatus.selected_model
          }${res.data.health.latency_ms ? `, ${Math.round(res.data.health.latency_ms)} ms` : ''}).`,
        });
      } else {
        setFeedback({
          type: 'error',
          text: res.error || `${displayNameForVendor(selectedVendorStatus)} validation failed.`,
        });
      }
    } finally {
      setValidating(false);
    }
  };

  const handleAddKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentVendorId) return;
    const trimmedName = newKeyName.trim();
    const trimmedSecret = newKeySecret.trim();
    if (!trimmedName) {
      setFeedback({ type: 'error', text: 'Please enter a custom name for this API key.' });
      return;
    }
    if (!trimmedSecret) {
      setFeedback({ type: 'error', text: 'Please enter the API key secret.' });
      return;
    }
    setFeedback(null);
    setBusy(true);
    try {
      const res = await apiClient.addBYOKKey(currentVendorId, {
        name: trimmedName,
        api_key: trimmedSecret,
        set_default: newKeySetDefault,
        validate_connection: newKeyValidate,
        model: selectedVendorStatus.selected_model,
      });
      if (res.ok && res.data) {
        setNewKeyName('');
        setNewKeySecret('');
        setShowNewKeySecret(false);
        setShowAddKeyForm(false);
        setActiveConfig(res.data.profile_config);
        await loadProviderState();
        void aiCore?.refreshActiveProvider();
        setFeedback({
          type: 'success',
          text: `Saved encrypted key "${res.data.key.name}" under ${displayNameForVendor(selectedVendorStatus)}${
            res.data.validated ? ' and verified connection.' : '.'
          }`,
        });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not save API key.' });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleSelectKey = async (keyId: string) => {
    if (!currentVendorId) return;
    setFeedback(null);
    setBusy(true);
    try {
      const res = await apiClient.selectBYOKKey(currentVendorId, keyId);
      if (res.ok && res.data) {
        await loadProviderState();
        void aiCore?.refreshActiveProvider();
        setFeedback({ type: 'success', text: `Switched active key to "${res.data.key.name}".` });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not switch API key.' });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleSetDefaultKey = async (keyId: string) => {
    if (!currentVendorId) return;
    setFeedback(null);
    setBusy(true);
    try {
      const res = await apiClient.setDefaultBYOKKey(currentVendorId, keyId);
      if (res.ok && res.data) {
        await loadProviderState();
        setFeedback({ type: 'success', text: `"${res.data.key.name}" is now the default key.` });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not update default key.' });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleToggleKeyEnabled = async (key: BYOKApiKeyMetadata) => {
    if (!currentVendorId) return;
    setFeedback(null);
    setBusy(true);
    try {
      const res = await apiClient.updateBYOKKey(currentVendorId, key.id, {
        enabled: !key.enabled,
      });
      if (res.ok && res.data) {
        await loadProviderState();
        void aiCore?.refreshActiveProvider();
        setFeedback({
          type: 'success',
          text: `"${res.data.key.name}" ${res.data.key.enabled ? 'enabled' : 'disabled'}.`,
        });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not update key status.' });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleSaveKeyEdit = async (keyId: string) => {
    if (!currentVendorId) return;
    if (!editKeyName.trim()) {
      setFeedback({ type: 'error', text: 'API key name cannot be empty.' });
      return;
    }
    setFeedback(null);
    setBusy(true);
    try {
      const res = await apiClient.updateBYOKKey(currentVendorId, keyId, {
        name: editKeyName.trim(),
        api_key: editKeySecret.trim() || undefined,
        validate_connection: Boolean(editKeySecret.trim()),
        model: selectedVendorStatus.selected_model,
      });
      if (res.ok && res.data) {
        setEditingKeyId(null);
        setEditKeySecret('');
        setShowEditKeySecret(false);
        await loadProviderState();
        void aiCore?.refreshActiveProvider();
        setFeedback({ type: 'success', text: `Updated key "${res.data.key.name}".` });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not update API key.' });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleValidateSingleKey = async (key: BYOKApiKeyMetadata) => {
    if (!currentVendorId) return;
    setFeedback(null);
    setBusy(true);
    try {
      const res = await apiClient.validateBYOKKey(currentVendorId, key.id, {
        model: selectedVendorStatus.selected_model,
      });
      await loadProviderState();
      if (res.ok && res.data) {
        setFeedback({
          type: 'success',
          text: `Key "${key.name}" verified (${
            res.data.health.latency_ms ? `${Math.round(res.data.health.latency_ms)} ms` : 'OK'
          }).`,
        });
      } else {
        setFeedback({ type: 'error', text: res.error || `Validation failed for "${key.name}".` });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteKey = async (key: BYOKApiKeyMetadata) => {
    if (!currentVendorId) return;
    setFeedback(null);
    setBusy(true);
    try {
      const res = await apiClient.deleteBYOKKey(currentVendorId, key.id);
      setConfirmDeleteKeyId(null);
      if (res.ok && res.data) {
        setActiveConfig(res.data.profile_config);
        await loadProviderState();
        void aiCore?.refreshActiveProvider();
        setFeedback({
          type: 'success',
          text: `Deleted key "${key.name}".${
            res.data.remaining_keys === 0 && res.data.profile_config.active_provider_id === 'local'
              ? ' Reverted to Local Ollama.'
              : ''
          }`,
        });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not delete API key.' });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleSaveCustomSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);
    setBusy(true);
    try {
      const headersObj: Record<string, string> = {};
      for (const pair of customHeaderPairs) {
        if (pair.key.trim()) {
          headersObj[pair.key.trim()] = pair.value.trim();
        }
      }
      const res = await apiClient.updateCustomProviderSettings({
        display_name: customDisplayName.trim() || 'Custom OpenAI-Compatible',
        base_url: customBaseUrl.trim(),
        allow_private_network: customAllowPrivate,
        supports_structured_output: customStructuredOutput,
        custom_headers: Object.keys(headersObj).length > 0 ? headersObj : undefined,
      });
      if (res.ok && res.data) {
        setCustomHeaderPairs([]);
        await loadProviderState();
        void aiCore?.refreshActiveProvider();
        setFeedback({
          type: 'success',
          text: 'Saved custom provider settings securely.',
        });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not save custom provider settings.' });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleClearCustomHeaders = async () => {
    setFeedback(null);
    setBusy(true);
    try {
      const res = await apiClient.updateCustomProviderSettings({ clear_custom_headers: true });
      if (res.ok) {
        setCustomHeaderPairs([]);
        await loadProviderState();
        setFeedback({ type: 'success', text: 'Cleared encrypted custom headers.' });
      } else {
        setFeedback({ type: 'error', text: res.error || 'Could not clear custom headers.' });
      }
    } finally {
      setBusy(false);
    }
  };

  const currentProviderId = activeConfig?.active_provider_id || 'local';
  const activeVendorId =
    currentProviderId === 'byok'
      ? ((activeConfig?.byok_vendor as BYOKVendorId | undefined) || 'openai')
      : null;

  const activeVendorObj = activeVendorId
    ? vendors.find((v) => v.vendor === activeVendorId)
    : null;

  return (
    <section
      className="settings-card vp-provider-stack"
      data-testid="provider-settings-card"
    >
      {/* Header */}
      <div className="vp-provider-section-header">
        <div className="settings-card-title-row">
          <div className="vp-page-icon-badge" style={{ width: 40, height: 40 }}>
            <KeyRound size={18} />
          </div>
          <div>
            <h2 className="vp-provider-title">AI Provider Manager &amp; BYOK Credentials</h2>
            <p className="vp-provider-subtext">
              Manage Local Ollama, OpenAI, Anthropic Claude, Google Gemini, OpenRouter, and custom OpenAI-compatible endpoints with multi-key DPAPI storage.
            </p>
          </div>
        </div>

        <StatusPill
          variant={currentProviderId === 'byok' ? 'success' : 'accent'}
          icon={<Cpu size={13} />}
          testId="provider-active-pill"
        >
          Active:{' '}
          {currentProviderId === 'byok' && activeVendorId
            ? `${activeVendorObj ? displayNameForVendor(activeVendorObj) : VENDOR_SHORT_LABELS[activeVendorId]} (${
                activeConfig?.byok_model || activeVendorObj?.selected_model || 'configured'
              })`
            : `Local Ollama (${activeConfig?.local_model || 'qwen3:4b'})`}
        </StatusPill>
      </div>

      {/* Security & Privacy Notice */}
      <div className="memory-privacy-notice">
        <ShieldCheck size={16} />
        <span>
          All API keys and custom headers are encrypted locally with Windows DPAPI per profile and never stored in plaintext or browser storage.
          Prompts and context are sent externally only when you explicitly activate a provider, and VoxPilot never silently falls back between providers.
        </span>
      </div>

      {/* 6-Provider Selection Grid */}
      <div
        className="vp-provider-selector-grid"
        role="group"
        aria-label="AI Providers"
        data-testid="provider-cards-grid"
      >
        {/* 1. Local Ollama */}
        <button
          type="button"
          onClick={() => handleSelectCard('local')}
          className={`vp-provider-option-btn ${
            selectedTarget === 'local' ? 'is-selected' : ''
          } ${currentProviderId === 'local' ? 'is-live' : ''}`}
          data-testid="provider-card-local"
        >
          <div className="vp-provider-card-top">
            <span className="vp-provider-card-name">
              <Cpu size={15} />
              <span>Local Ollama</span>
            </span>
            {currentProviderId === 'local' ? (
              <StatusPill variant="accent">Active</StatusPill>
            ) : (
              <StatusPill variant="neutral">Local</StatusPill>
            )}
          </div>
          <div className="vp-provider-card-model">
            {activeConfig?.local_model || 'qwen3:4b'}
          </div>
          <div className="vp-provider-card-meta">
            <span>No key required</span>
            <span>On-device</span>
          </div>
        </button>

        {/* 2–6. OpenAI, Anthropic, Google Gemini, OpenRouter, Custom OpenAI-Compatible */}
        {vendors.map((v) => {
          const isEditing = selectedTarget === v.vendor;
          const status = connectionStatusPill(v.connection_status);
          const keyCount = v.key_count ?? 0;
          return (
            <button
              key={v.vendor}
              type="button"
              onClick={() => handleSelectCard(v.vendor)}
              className={`vp-provider-option-btn ${isEditing ? 'is-selected' : ''} ${
                v.is_active ? 'is-live' : ''
              }`}
              data-testid={`provider-card-${v.vendor}`}
            >
              <div className="vp-provider-card-top">
                <span className="vp-provider-card-name">
                  {renderVendorIcon(v.vendor)}
                  <span className="vp-provider-card-title-text">{displayNameForVendor(v)}</span>
                </span>
                {v.is_active ? (
                  <StatusPill variant="success">Active</StatusPill>
                ) : (
                  <StatusPill variant={status.variant}>{status.label}</StatusPill>
                )}
              </div>
              <div className="vp-provider-card-model" title={v.selected_model}>
                {v.configured || keyCount > 0 ? v.selected_model : 'Not configured'}
              </div>
              <div className="vp-provider-card-meta">
                <span>
                  {keyCount} {keyCount === 1 ? 'key' : 'keys'}
                </span>
                <span>{v.vendor === 'openrouter' ? 'openrouter.ai' : v.vendor === 'openai_compatible' ? (v.base_url ? 'Custom URL' : 'Needs URL') : status.label}</span>
              </div>
            </button>
          );
        })}
      </div>

      {/* Coming soon subtle footer line */}
      <div className="vp-provider-cloud-note">
        <Cloud size={14} />
        <span>
          <strong>VoxPilot Cloud:</strong> Managed service coming soon (unavailable in this local-first build). Voice STT &amp; TTS always remain 100% local.
        </span>
      </div>

      {/* Local Ollama Configuration Panel */}
      {selectedTarget === 'local' ? (
        <div className="vp-provider-section-card" data-testid="provider-panel-local">
          <div className="vp-provider-section-header">
            <div>
              <h3 className="vp-provider-panel-heading">
                <Cpu size={15} />
                <span>Local Ollama Configuration</span>
                {currentProviderId === 'local' && <StatusPill variant="accent">Active</StatusPill>}
              </h3>
              <p className="vp-provider-subtext">
                Runs completely offline on your hardware. Default model: <strong>{activeConfig?.local_model || 'qwen3:4b'}</strong>.
              </p>
            </div>
            {currentProviderId !== 'local' && (
              <button
                type="button"
                onClick={handleActivateLocal}
                disabled={!isBackendConnected || switching || loading}
                className="vp-btn-primary"
                data-testid="activate-local-btn"
              >
                <Power size={14} />
                <span>{switching ? 'Switching...' : 'Activate Local Ollama'}</span>
              </button>
            )}
          </div>
          <div className="vp-provider-capabilities">
            <div className="vp-cap-tile"><span className="vp-cap-label">Privacy</span><span className="vp-cap-val">Local Only</span></div>
            <div className="vp-cap-tile"><span className="vp-cap-label">Structured JSON</span><span className="vp-cap-val">Supported</span></div>
            <div className="vp-cap-tile"><span className="vp-cap-label">Voice STT / TTS</span><span className="vp-cap-val">Local</span></div>
            <div className="vp-cap-tile"><span className="vp-cap-label">Vision</span><span className="vp-cap-val">If Installed</span></div>
            <div className="vp-cap-tile"><span className="vp-cap-label">API Key</span><span className="vp-cap-val">Not Needed</span></div>
          </div>
        </div>
      ) : (
        /* External BYOK / OpenRouter / Custom Configuration Panel */
        <div className="vp-provider-section-card" data-testid={`provider-panel-${currentVendorId}`}>
          <div className="vp-provider-section-header">
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <div className="vp-provider-panel-heading">
                <Lock size={14} />
                <span>{displayNameForVendor(selectedVendorStatus)} Configuration</span>
                <StatusPill variant={connectionStatusPill(selectedVendorStatus.connection_status).variant}>
                  {connectionStatusPill(selectedVendorStatus.connection_status).label}
                </StatusPill>
              </div>
              <div className="vp-provider-subtext">
                {selectedVendorStatus.base_url
                  ? `Endpoint: ${selectedVendorStatus.base_url}`
                  : 'Set a Base URL in Provider Settings before connecting.'}
                {selectedVendorStatus.last_validated_at
                  ? ` • Last verified ${formatTimestamp(selectedVendorStatus.last_validated_at)}`
                  : ''}
              </div>
            </div>

            <div className="vp-provider-actions-row">
              {selectedVendorStatus.configured && !selectedVendorStatus.is_active && (
                <button
                  type="button"
                  onClick={() => currentVendorId && handleActivateVendor(currentVendorId)}
                  disabled={!isBackendConnected || switching || busy}
                  className="vp-btn-primary"
                  data-testid={`activate-vendor-${currentVendorId}`}
                >
                  <Power size={14} />
                  <span>{switching ? 'Activating...' : `Activate ${displayNameForVendor(selectedVendorStatus)}`}</span>
                </button>
              )}
              {selectedVendorStatus.is_active && (
                <button
                  type="button"
                  onClick={handleActivateLocal}
                  disabled={!isBackendConnected || switching || busy}
                  className="vp-btn-secondary"
                >
                  <span>Switch to Local Ollama</span>
                </button>
              )}
              {selectedVendorStatus.configured && (
                <button
                  type="button"
                  onClick={handleValidateActive}
                  disabled={!isBackendConnected || validating || busy}
                  className="vp-btn-secondary"
                  data-testid="test-provider-connection-btn"
                >
                  <RefreshCw size={13} className={validating ? 'animate-spin' : ''} />
                  <span>{validating ? 'Testing...' : 'Test Connection'}</span>
                </button>
              )}
            </div>
          </div>

          {/* Sub-Tabs */}
          <div className="vp-vendor-tabs" role="tablist" aria-label="Provider configuration sections">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'model'}
              onClick={() => setActiveTab('model')}
              className={`vp-vendor-tab ${activeTab === 'model' ? 'is-active' : ''}`}
              data-testid="provider-tab-model"
            >
              <Sparkles size={13} />
              <span>Model &amp; Connection</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'keys'}
              onClick={() => setActiveTab('keys')}
              className={`vp-vendor-tab ${activeTab === 'keys' ? 'is-active' : ''}`}
              data-testid="provider-tab-keys"
            >
              <KeyRound size={13} />
              <span>API Keys ({selectedVendorStatus.key_count ?? 0})</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'settings'}
              onClick={() => setActiveTab('settings')}
              className={`vp-vendor-tab ${activeTab === 'settings' ? 'is-active' : ''}`}
              data-testid="provider-tab-settings"
            >
              <Server size={13} />
              <span>Provider Settings</span>
            </button>
          </div>

          {/* TAB 1: Model Selection & Connection */}
          {activeTab === 'model' && (
            <div className="vp-provider-tab-body">
              {/* Selected Model Summary */}
              <div className="vp-selected-model-banner">
                <div style={{ minWidth: 0 }}>
                  <div className="vp-provider-stat-label">Selected Model</div>
                  <div className="vp-selected-model-id">
                    {selectedVendorStatus.selected_model}
                  </div>
                  {selectedModelInfo && (
                    <div className="vp-provider-subtext" style={{ marginTop: 2 }}>
                      {selectedModelInfo.name}
                      {selectedModelInfo.context_length
                        ? ` • ${formatContext(selectedModelInfo.context_length)}`
                        : ''}
                      {selectedModelInfo.supports_vision ? ' • Vision capable (disabled in BYOK)' : ''}
                      {selectedModelInfo.supports_tools ? ' • Tool metadata' : ''}
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => handleToggleFavorite(selectedVendorStatus.selected_model)}
                  disabled={!isBackendConnected || busy}
                  className={`vp-btn-secondary ${
                    favoriteModels.includes(selectedVendorStatus.selected_model) ? 'is-favorited' : ''
                  }`}
                  title={
                    favoriteModels.includes(selectedVendorStatus.selected_model)
                      ? 'Remove from favourites'
                      : 'Save to favourites'
                  }
                >
                  <Star
                    size={13}
                    fill={
                      favoriteModels.includes(selectedVendorStatus.selected_model)
                        ? 'currentColor'
                        : 'none'
                    }
                  />
                  <span>
                    {favoriteModels.includes(selectedVendorStatus.selected_model)
                      ? 'Favourited'
                      : 'Favourite'}
                  </span>
                </button>
              </div>

              {/* Manual Model ID Entry */}
              <div className="vp-provider-field">
                <label htmlFor="manual-model-id-input">
                  Manual Model ID Entry (works for unlisted or custom models)
                </label>
                <div className="vp-inline-input-row">
                  <input
                    id="manual-model-id-input"
                    type="text"
                    value={manualModelInput}
                    onChange={(e) => setManualModelInput(e.target.value)}
                    placeholder={
                      currentVendorId === 'openrouter'
                        ? 'e.g. openai/gpt-4.1 or anthropic/claude-3.7-sonnet'
                        : 'Enter model ID...'
                    }
                    className="vp-provider-input"
                    spellCheck={false}
                    data-testid="manual-model-id-input"
                  />
                  <button
                    type="button"
                    onClick={() => handleApplyModel(manualModelInput)}
                    disabled={!isBackendConnected || busy || !manualModelInput.trim()}
                    className="vp-btn-primary"
                    data-testid="apply-manual-model-btn"
                  >
                    Apply Model
                  </button>
                </div>
              </div>

              {/* Favourites & Recently Used Chips */}
              {(favoriteModels.length > 0 || recentModels.length > 0) && (
                <div className="vp-model-chip-groups">
                  {favoriteModels.length > 0 && (
                    <div className="vp-chip-group">
                      <span className="vp-chip-label">Favourites:</span>
                      <div className="vp-chip-list">
                        {favoriteModels.map((mid) => (
                          <button
                            key={mid}
                            type="button"
                            onClick={() => handleApplyModel(mid)}
                            className={`vp-model-chip ${
                              selectedVendorStatus.selected_model === mid ? 'is-selected' : ''
                            }`}
                          >
                            <Star size={11} fill="currentColor" />
                            <span>{mid}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                  {recentModels.length > 0 && (
                    <div className="vp-chip-group">
                      <span className="vp-chip-label">Recent:</span>
                      <div className="vp-chip-list">
                        {recentModels.slice(0, 6).map((mid) => (
                          <button
                            key={mid}
                            type="button"
                            onClick={() => handleApplyModel(mid)}
                            className={`vp-model-chip ${
                              selectedVendorStatus.selected_model === mid ? 'is-selected' : ''
                            }`}
                          >
                            <span>{mid}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Searchable Model Catalogue */}
              <div className="vp-catalogue-box">
                <div className="vp-catalogue-toolbar">
                  <div className="vp-search-wrap">
                    <Search size={14} className="vp-search-icon" />
                    <input
                      type="text"
                      value={modelSearch}
                      onChange={(e) => setModelSearch(e.target.value)}
                      placeholder="Search available models..."
                      className="vp-provider-input vp-search-input"
                      data-testid="model-search-input"
                    />
                  </div>
                  <button
                    type="button"
                    onClick={handleRefreshModels}
                    disabled={!isBackendConnected || refreshingModels || busy}
                    className="vp-btn-secondary"
                    data-testid="refresh-models-btn"
                  >
                    <RefreshCw size={13} className={refreshingModels ? 'animate-spin' : ''} />
                    <span>{refreshingModels ? 'Refreshing...' : 'Refresh Catalogue'}</span>
                  </button>
                </div>

                {filteredModels.length === 0 ? (
                  <div className="vp-empty-hint">
                    {availableModels.length === 0
                      ? 'No catalogue models loaded yet. Enter a model ID manually above or click Refresh Catalogue.'
                      : `No models match "${modelSearch}". You can still enter it manually above.`}
                  </div>
                ) : (
                  <div className="vp-model-list" role="listbox" aria-label="Available models">
                    {filteredModels.slice(0, 80).map((m) => {
                      const isSelected = selectedVendorStatus.selected_model === m.id;
                      const isFav = favoriteModels.includes(m.id);
                      return (
                        <div
                          key={m.id}
                          className={`vp-model-row ${isSelected ? 'is-selected' : ''}`}
                        >
                          <button
                            type="button"
                            onClick={() => handleApplyModel(m.id)}
                            disabled={!isBackendConnected || busy}
                            className="vp-model-row-main"
                          >
                            <div className="vp-model-row-title">
                              <span>{m.name}</span>
                              {isSelected && <StatusPill variant="accent">Selected</StatusPill>}
                            </div>
                            <div className="vp-model-row-meta">
                              <code>{m.id}</code>
                              {m.context_length ? <span>{formatContext(m.context_length)}</span> : null}
                              {m.supports_vision ? <span className="vp-meta-tag">Vision</span> : null}
                              {m.supports_tools ? <span className="vp-meta-tag">Tools</span> : null}
                              {m.pricing?.prompt ? (
                                <span className="vp-meta-tag">${m.pricing.prompt}/tok</span>
                              ) : null}
                            </div>
                          </button>
                          <button
                            type="button"
                            onClick={() => handleToggleFavorite(m.id)}
                            disabled={!isBackendConnected || busy}
                            className={`vp-icon-btn ${isFav ? 'is-favorited' : ''}`}
                            aria-label={isFav ? `Unfavourite ${m.id}` : `Favourite ${m.id}`}
                          >
                            <Star size={14} fill={isFav ? 'currentColor' : 'none'} />
                          </button>
                        </div>
                      );
                    })}
                    {filteredModels.length > 80 && (
                      <div className="vp-empty-hint">
                        Showing first 80 of {filteredModels.length} matches. Narrow your search to see more.
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 2: Multi-Key API Key Manager */}
          {activeTab === 'keys' && (
            <div className="vp-provider-tab-body" data-testid="api-key-manager">
              <div className="vp-provider-section-header">
                <div className="vp-provider-subtext" style={{ marginTop: 0 }}>
                  Store multiple named API keys per provider. Keys are DPAPI-encrypted locally and never revealed in full.
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setShowAddKeyForm((v) => !v);
                    setNewKeySetDefault(savedKeys.length === 0);
                  }}
                  className="vp-btn-primary"
                  data-testid="toggle-add-key-btn"
                >
                  <Plus size={14} />
                  <span>{showAddKeyForm ? 'Close Form' : 'Add API Key'}</span>
                </button>
              </div>

              {showAddKeyForm && (
                <form onSubmit={handleAddKey} className="vp-key-form" data-testid="add-key-form">
                  <div className="vp-provider-form-grid">
                    <div className="vp-provider-field">
                      <label htmlFor="new-key-name">Key Name</label>
                      <input
                        id="new-key-name"
                        type="text"
                        value={newKeyName}
                        onChange={(e) => setNewKeyName(e.target.value)}
                        placeholder="e.g. Personal Key, Development Key, Backup Key"
                        className="vp-provider-input"
                        maxLength={64}
                      />
                    </div>
                    <div className="vp-provider-field">
                      <label htmlFor="new-key-secret">API Key</label>
                      <div style={{ position: 'relative' }}>
                        <input
                          id="new-key-secret"
                          type={showNewKeySecret ? 'text' : 'password'}
                          value={newKeySecret}
                          onChange={(e) => setNewKeySecret(e.target.value)}
                          placeholder={VENDOR_KEY_PLACEHOLDERS[selectedVendorStatus.vendor]}
                          autoComplete="off"
                          spellCheck={false}
                          className="vp-provider-input"
                          style={{ paddingRight: 36 }}
                        />
                        <button
                          type="button"
                          onClick={() => setShowNewKeySecret((v) => !v)}
                          aria-label={showNewKeySecret ? 'Hide API key input' : 'Show API key input'}
                          className="vp-input-eye-btn"
                        >
                          {showNewKeySecret ? <EyeOff size={15} /> : <Eye size={15} />}
                        </button>
                      </div>
                    </div>
                  </div>
                  <div className="vp-checkbox-row">
                    <label>
                      <input
                        type="checkbox"
                        checked={newKeySetDefault}
                        onChange={(e) => setNewKeySetDefault(e.target.checked)}
                      />
                      <span>Set as default key</span>
                    </label>
                    <label>
                      <input
                        type="checkbox"
                        checked={newKeyValidate}
                        onChange={(e) => setNewKeyValidate(e.target.checked)}
                      />
                      <span>Validate connection before saving</span>
                    </label>
                  </div>
                  <div className="vp-provider-actions-row">
                    <button type="submit" disabled={!isBackendConnected || busy} className="vp-btn-primary">
                      <KeyRound size={13} />
                      <span>{busy ? 'Saving...' : 'Encrypt & Save Key'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setShowAddKeyForm(false);
                        setNewKeyName('');
                        setNewKeySecret('');
                        setShowNewKeySecret(false);
                      }}
                      className="vp-btn-secondary"
                    >
                      Cancel
                    </button>
                  </div>
                </form>
              )}

              {savedKeys.length === 0 ? (
                <div className="vp-empty-hint">
                  No API keys saved for {displayNameForVendor(selectedVendorStatus)} yet. Click <strong>Add API Key</strong> to save your first DPAPI-encrypted key.
                </div>
              ) : (
                <div className="vp-key-list">
                  {savedKeys.map((k) => {
                    const isRevealed = Boolean(revealedKeyIds[k.id]);
                    const isEditingRow = editingKeyId === k.id;
                    const isConfirmingDel = confirmDeleteKeyId === k.id;
                    const vPill =
                      k.validation_status === 'valid'
                        ? { variant: 'success' as const, label: 'Valid' }
                        : k.validation_status === 'invalid'
                          ? { variant: 'danger' as const, label: 'Invalid' }
                          : { variant: 'neutral' as const, label: 'Untested' };

                    return (
                      <div
                        key={k.id}
                        className={`vp-key-row ${!k.enabled ? 'is-disabled' : ''} ${
                          k.is_active ? 'is-active' : ''
                        }`}
                        data-testid={`key-row-${k.id}`}
                      >
                        {isEditingRow ? (
                          <div className="vp-key-edit-box">
                            <div className="vp-provider-form-grid">
                              <div className="vp-provider-field">
                                <label>Key Name</label>
                                <input
                                  type="text"
                                  value={editKeyName}
                                  onChange={(e) => setEditKeyName(e.target.value)}
                                  className="vp-provider-input"
                                />
                              </div>
                              <div className="vp-provider-field">
                                <label>Replace API Key (optional)</label>
                                <div style={{ position: 'relative' }}>
                                  <input
                                    type={showEditKeySecret ? 'text' : 'password'}
                                    value={editKeySecret}
                                    onChange={(e) => setEditKeySecret(e.target.value)}
                                    placeholder="Leave blank to keep existing key"
                                    className="vp-provider-input"
                                    style={{ paddingRight: 36 }}
                                  />
                                  <button
                                    type="button"
                                    onClick={() => setShowEditKeySecret((v) => !v)}
                                    aria-label="Toggle secret visibility"
                                    className="vp-input-eye-btn"
                                  >
                                    {showEditKeySecret ? <EyeOff size={14} /> : <Eye size={14} />}
                                  </button>
                                </div>
                              </div>
                            </div>
                            <div className="vp-provider-actions-row">
                              <button
                                type="button"
                                onClick={() => handleSaveKeyEdit(k.id)}
                                disabled={busy}
                                className="vp-btn-primary"
                              >
                                Save Changes
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingKeyId(null);
                                  setEditKeySecret('');
                                }}
                                className="vp-btn-secondary"
                              >
                                Cancel
                              </button>
                            </div>
                          </div>
                        ) : (
                          <>
                            <div className="vp-key-row-info">
                              <div className="vp-key-row-title">
                                <strong>{k.name}</strong>
                                {k.is_default && <StatusPill variant="accent">Default</StatusPill>}
                                {k.is_active && <StatusPill variant="success">Active</StatusPill>}
                                {!k.enabled && <StatusPill variant="warning">Disabled</StatusPill>}
                                <StatusPill variant={vPill.variant}>{vPill.label}</StatusPill>
                              </div>
                              <div className="vp-key-row-meta">
                                <code className="vp-masked-key">
                                  {isRevealed ? k.masked_key : '••••••••••••••••'}
                                </code>
                                <button
                                  type="button"
                                  onClick={() =>
                                    setRevealedKeyIds((prev) => ({ ...prev, [k.id]: !prev[k.id] }))
                                  }
                                  className="vp-link-btn"
                                  aria-label={isRevealed ? 'Hide masked identifier' : 'Reveal masked identifier'}
                                >
                                  {isRevealed ? <EyeOff size={12} /> : <Eye size={12} />}
                                  <span>{isRevealed ? 'Hide' : 'Reveal ID'}</span>
                                </button>
                                <span>Validated: {formatTimestamp(k.last_validated_at)}</span>
                              </div>
                              {k.last_error && (
                                <div className="vp-key-error-text">{k.last_error}</div>
                              )}
                            </div>

                            <div className="vp-key-row-actions">
                              {k.enabled && !k.is_active && (
                                <button
                                  type="button"
                                  onClick={() => handleSelectKey(k.id)}
                                  disabled={busy}
                                  className="vp-btn-secondary"
                                >
                                  Use
                                </button>
                              )}
                              {k.enabled && !k.is_default && (
                                <button
                                  type="button"
                                  onClick={() => handleSetDefaultKey(k.id)}
                                  disabled={busy}
                                  className="vp-btn-secondary"
                                >
                                  Default
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => handleValidateSingleKey(k)}
                                disabled={busy}
                                className="vp-btn-secondary"
                                title="Validate key"
                              >
                                Validate
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingKeyId(k.id);
                                  setEditKeyName(k.name);
                                  setEditKeySecret('');
                                  setConfirmDeleteKeyId(null);
                                }}
                                disabled={busy}
                                className="vp-icon-btn"
                                aria-label={`Edit ${k.name}`}
                              >
                                <Pencil size={13} />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleToggleKeyEnabled(k)}
                                disabled={busy}
                                className="vp-icon-btn"
                                aria-label={k.enabled ? `Disable ${k.name}` : `Enable ${k.name}`}
                                title={k.enabled ? 'Disable key' : 'Enable key'}
                              >
                                <Power size={13} />
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteKeyId(k.id)}
                                disabled={busy}
                                className="vp-icon-btn is-danger"
                                aria-label={`Delete ${k.name}`}
                              >
                                <Trash2 size={13} />
                              </button>
                            </div>
                          </>
                        )}

                        {isConfirmingDel && (
                          <div className="settings-alert warning vp-key-confirm-bar">
                            <span>
                              Permanently delete DPAPI-encrypted key <strong>{k.name}</strong>?
                            </span>
                            <div className="vp-provider-actions-row">
                              <button
                                type="button"
                                onClick={() => handleDeleteKey(k)}
                                disabled={busy}
                                className="vp-btn-danger"
                              >
                                Confirm Delete
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteKeyId(null)}
                                className="vp-btn-secondary"
                              >
                                Cancel
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* TAB 3: Provider Settings */}
          {activeTab === 'settings' && (
            <div className="vp-provider-tab-body" data-testid="provider-settings-tab-body">
              {currentVendorId === 'openai_compatible' ? (
                <form onSubmit={handleSaveCustomSettings} className="vp-provider-stack">
                  <div className="vp-provider-form-grid">
                    <div className="vp-provider-field">
                      <label htmlFor="custom-display-name">Display Name</label>
                      <input
                        id="custom-display-name"
                        type="text"
                        value={customDisplayName}
                        onChange={(e) => setCustomDisplayName(e.target.value)}
                        placeholder="e.g. Groq / Together / My Gateway"
                        className="vp-provider-input"
                        maxLength={64}
                      />
                    </div>
                    <div className="vp-provider-field">
                      <label htmlFor="custom-base-url">Base URL</label>
                      <input
                        id="custom-base-url"
                        type="url"
                        value={customBaseUrl}
                        onChange={(e) => setCustomBaseUrl(e.target.value)}
                        placeholder="https://api.example.com/v1"
                        className="vp-provider-input"
                        spellCheck={false}
                      />
                    </div>
                  </div>

                  <div className="vp-checkbox-row" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 8 }}>
                    <label>
                      <input
                        type="checkbox"
                        checked={customAllowPrivate}
                        onChange={(e) => setCustomAllowPrivate(e.target.checked)}
                      />
                      <span>
                        Allow local / private-network URL (explicit opt-in; cloud metadata IPs remain blocked)
                      </span>
                    </label>
                    <label>
                      <input
                        type="checkbox"
                        checked={customStructuredOutput}
                        onChange={(e) => setCustomStructuredOutput(e.target.checked)}
                      />
                      <span>Endpoint supports OpenAI-style structured JSON output</span>
                    </label>
                  </div>

                  <div className="vp-provider-field">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <label>
                        Custom Headers (DPAPI-encrypted on save)
                      </label>
                      <div className="vp-provider-actions-row">
                        <button
                          type="button"
                          onClick={() =>
                            setCustomHeaderPairs((prev) => [...prev, { key: '', value: '' }])
                          }
                          className="vp-link-btn"
                        >
                          <Plus size={12} />
                          <span>Add Header</span>
                        </button>
                        {selectedVendorStatus.custom_config?.has_custom_headers && (
                          <button
                            type="button"
                            onClick={handleClearCustomHeaders}
                            disabled={busy}
                            className="vp-link-btn is-danger"
                          >
                            Clear Saved Headers
                          </button>
                        )}
                      </div>
                    </div>

                    {selectedVendorStatus.custom_config?.header_names &&
                      selectedVendorStatus.custom_config.header_names.length > 0 && (
                        <div className="vp-provider-subtext">
                          Stored encrypted headers:{' '}
                          {selectedVendorStatus.custom_config.header_names.join(', ')}
                        </div>
                      )}

                    {customHeaderPairs.map((pair, idx) => (
                      <div key={idx} className="vp-header-pair-row">
                        <input
                          type="text"
                          value={pair.key}
                          onChange={(e) =>
                            setCustomHeaderPairs((prev) =>
                              prev.map((item, i) =>
                                i === idx ? { ...item, key: e.target.value } : item
                              )
                            )
                          }
                          placeholder="Header name (e.g. X-Org-Id)"
                          className="vp-provider-input"
                        />
                        <input
                          type="password"
                          value={pair.value}
                          onChange={(e) =>
                            setCustomHeaderPairs((prev) =>
                              prev.map((item, i) =>
                                i === idx ? { ...item, value: e.target.value } : item
                              )
                            )
                          }
                          placeholder="Header value"
                          className="vp-provider-input"
                          autoComplete="off"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            setCustomHeaderPairs((prev) => prev.filter((_, i) => i !== idx))
                          }
                          className="vp-icon-btn is-danger"
                          aria-label="Remove header"
                        >
                          <X size={14} />
                        </button>
                      </div>
                    ))}
                  </div>

                  <div className="vp-provider-actions-row">
                    <button type="submit" disabled={!isBackendConnected || busy} className="vp-btn-primary">
                      <span>{busy ? 'Saving...' : 'Save Custom Provider Settings'}</span>
                    </button>
                  </div>
                </form>
              ) : (
                <div className="vp-provider-stack">
                  <div className="vp-provider-summary-grid">
                    <div className="vp-provider-stat-box">
                      <span className="vp-provider-stat-label">API Endpoint</span>
                      <span className="vp-provider-stat-value" style={{ fontSize: 12.5, wordBreak: 'break-all' }}>
                        {selectedVendorStatus.base_url}
                      </span>
                    </div>
                    <div className="vp-provider-stat-box">
                      <span className="vp-provider-stat-label">Saved Keys</span>
                      <span className="vp-provider-stat-value">
                        {selectedVendorStatus.enabled_key_count ?? 0} enabled / {selectedVendorStatus.key_count ?? 0} total
                      </span>
                    </div>
                  </div>
                </div>
              )}

              <div className="vp-provider-capabilities">
                <div className="vp-cap-tile">
                  <span className="vp-cap-label">Text Generation</span>
                  <span className="vp-cap-val">Supported</span>
                </div>
                <div className="vp-cap-tile">
                  <span className="vp-cap-label">Structured JSON</span>
                  <span className="vp-cap-val">
                    {selectedVendorStatus.capabilities.structured_output ? 'Supported' : 'Unsupported'}
                  </span>
                </div>
                <div className="vp-cap-tile">
                  <span className="vp-cap-label">Streaming</span>
                  <span className="vp-cap-val">Disabled</span>
                </div>
                <div className="vp-cap-tile">
                  <span className="vp-cap-label">Vision</span>
                  <span className="vp-cap-val">Disabled</span>
                </div>
                <div className="vp-cap-tile">
                  <span className="vp-cap-label">Silent Fallback</span>
                  <span className="vp-cap-val">Never</span>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {feedback && (
        <div
          role="status"
          className={`settings-alert ${feedback.type === 'success' ? 'success' : 'error'}`}
        >
          {feedback.type === 'success' ? (
            <CheckCircle2 size={16} />
          ) : (
            <AlertTriangle size={16} />
          )}
          <span>{feedback.text}</span>
        </div>
      )}
    </section>
  );
};

export default ProviderSettingsCard;
