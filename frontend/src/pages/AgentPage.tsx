import React, { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import {
  Plus,
  RefreshCw,
  AlertTriangle,
  Mic,
  MicOff,
  FolderOpen,
  Globe,
  Mail,
  Monitor,
  Sparkles,
} from 'lucide-react';
import apiClient from '../api/client';
import {
  ChatMessage as ChatMessageType,
  ConversationInfo,
  ExecutionStatusResponse,
  ScreenCaptureResponse,
  VoiceStatusResponse,
  VoicePhase,
  EmailDraftItem,
  ActiveProviderResponse,
} from '../api/types';
import ChatMessage from '../components/agent/ChatMessage';
import ChatInput from '../components/agent/ChatInput';
import ConversationList from '../components/agent/ConversationList';
import ExecutionProgress from '../components/agent/ExecutionProgress';
import EmailDraftPanel from '../components/agent/EmailDraftPanel';
import EmptyState from '../components/common/EmptyState';
import { useAICore } from '../context/AICoreContext';
import { AIOrb } from '../components/aicore/AIOrb';
import { AudioReactiveWaveform } from '../components/aicore/AudioReactiveWaveform';
import { StatusPill } from '../components/ui/DesignSystem';

export type AgentSpecialistMode = 'all' | 'voice' | 'files' | 'research' | 'email' | 'screen';

interface SpecialistModeConfig {
  id: AgentSpecialistMode;
  label: string;
  description: string;
  prompts: string[];
}

const SPECIALIST_MODES: SpecialistModeConfig[] = [
  {
    id: 'all',
    label: 'All Capabilities',
    description: 'Unified LangGraph agent with system automation, files, research, email, and voice.',
    prompts: [
      'Check system hardware status',
      'List running applications',
      'Open Notepad and type a summary',
    ],
  },
  {
    id: 'voice',
    label: 'Voice Assistant',
    description: 'Hands-free Faster-Whisper STT, Streaming VAD, Push-to-Talk, and Piper TTS playback.',
    prompts: [
      'Check microphone and voice readiness',
      'Summarize my current tasks aloud',
      'Open Calculator by voice command',
    ],
  },
  {
    id: 'files',
    label: 'File Assistant',
    description: 'Safe workspace-scoped file inspection, summarization, organization, and creation.',
    prompts: [
      'List files in my Documents folder',
      'Summarize workspace README.md key points',
      'Create a structured meeting notes text file in Documents',
    ],
  },
  {
    id: 'research',
    label: 'Browser Research',
    description: 'Structured web research, page synthesis, and verifiable URL citations.',
    prompts: [
      'Research Python 3.13 key improvements and summarize',
      'Search web for Windows 11 productivity shortcuts',
      'Summarize https://github.com/Thanush505/VoxPilot',
    ],
  },
  {
    id: 'email',
    label: 'Email Assistant',
    description: 'Read unread inbox threads safely and compose editable drafts with explicit send approval.',
    prompts: [
      'Summarize my unread emails cleanly',
      'Draft an email replying to the latest thread',
      'Check inbox for urgent messages',
    ],
  },
  {
    id: 'screen',
    label: 'Screen Vision',
    description: 'On-demand ephemeral desktop capture analysis with automatic scrubbing after use.',
    prompts: [
      'What application is currently active on my screen?',
      'Summarize visible text or errors on screen',
      'Suggest next step for what I am viewing',
    ],
  },
];

interface AgentPageProps {
  onNavigateToConfirmations: () => void;
  isBackendConnected: boolean;
  initialSpecialistMode?: AgentSpecialistMode;
  initialPrompt?: string | null;
  onConsumeInitialPrompt?: () => void;
}

export const AgentPage: React.FC<AgentPageProps> = ({
  onNavigateToConfirmations,
  isBackendConnected,
  initialSpecialistMode = 'all',
  initialPrompt = null,
  onConsumeInitialPrompt,
}) => {
  const [specialistMode, setSpecialistMode] = useState<AgentSpecialistMode>(initialSpecialistMode);
  const {
    coreState,
    coreLabel,
    audioTelemetry,
    isWindowVisible,
    setAgentExecutionPhase,
  } = useAICore();
  const [conversations, setConversations] = useState<ConversationInfo[]>([]);
  const [currentConversationId, setCurrentConversationId] = useState<string | null>(null);
  const [activeEmailDraft, setActiveEmailDraft] = useState<EmailDraftItem | null>(null);
  const [conversationMessages, setConversationMessages] = useState<Record<string, ChatMessageType[]>>({});
  const [activeExecution, setActiveExecution] = useState<ExecutionStatusResponse | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isSessionsLoading, setIsSessionsLoading] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Ephemeral On-Demand Screen Awareness State
  const [capturedScreen, setCapturedScreen] = useState<ScreenCaptureResponse | null>(null);
  const [isCapturingScreen, setIsCapturingScreen] = useState<boolean>(false);
  const [showCaptureConfirm, setShowCaptureConfirm] = useState<boolean>(false);
  const [captureError, setCaptureError] = useState<string | null>(null);
  const [isAnalyzingScreen, setIsAnalyzingScreen] = useState<boolean>(false);

  // Voice Mode State
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatusResponse | null>(null);
  const [activeProvider, setActiveProvider] = useState<ActiveProviderResponse | null>(null);
  const lastEventIdRef = useRef<number>(0);
  const currentConvRef = useRef<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    currentConvRef.current = currentConversationId;
  }, [currentConversationId]);

  useEffect(() => {
    if (!isBackendConnected) return;
    let cancelled = false;
    apiClient.getActiveProvider().then((res) => {
      if (!cancelled && res.ok && res.data) {
        setActiveProvider(res.data);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [isBackendConnected]);

  const activeMessages = useMemo(() => {
    return currentConversationId
      ? conversationMessages[currentConversationId] || []
      : conversationMessages['__new__'] || [];
  }, [currentConversationId, conversationMessages]);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [activeMessages, isLoading, voiceStatus?.phase]);

  // Load conversation sessions
  const loadConversations = useCallback(async () => {
    if (!isBackendConnected) return;
    setIsSessionsLoading(true);
    try {
      const res = await apiClient.getConversations(20, 0);
      if (res.ok && res.data) {
        setConversations(res.data);
      }
    } catch (err: unknown) {
      console.error('Failed to load conversations:', err);
    } finally {
      setIsSessionsLoading(false);
    }
  }, [isBackendConnected]);

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  // Synchronize Voice Mode state and incoming transcription/response events
  const pollVoiceStatus = useCallback(async () => {
    if (!isBackendConnected) return;
    try {
      const res = await apiClient.getVoiceStatus(lastEventIdRef.current);
      if (res.ok && res.data) {
        const statusData = res.data;
        setVoiceStatus(statusData);

        if (statusData.events && statusData.events.length > 0) {
          let shouldReloadSessions = false;

          statusData.events.forEach((ev) => {
            if (ev.event_id <= lastEventIdRef.current) return;
            lastEventIdRef.current = ev.event_id;

            if (ev.type === 'transcription' && ev.text) {
              const targetKey = ev.conversation_id || currentConvRef.current || '__new__';
              if (ev.conversation_id && !currentConvRef.current) {
                currentConvRef.current = ev.conversation_id;
                setCurrentConversationId(ev.conversation_id);
              }
              const userVoiceMsg: ChatMessageType = {
                id: `voice-user-${ev.event_id}`,
                sender: 'user',
                text: ev.text,
                timestamp: new Date(ev.timestamp * 1000),
                isVoice: true,
              };
              setConversationMessages((prev) => ({
                ...prev,
                [targetKey]: [...(prev[targetKey] || []), userVoiceMsg],
              }));
            } else if (ev.type === 'agent_response') {
              const exec = ev.execution || null;
              if (exec) {
                setActiveExecution(exec);
              }
              const newConvId = exec?.conversation_id || ev.conversation_id || currentConvRef.current;
              const prevKey = currentConvRef.current || '__new__';
              const targetKey = newConvId || prevKey;

              if (newConvId && newConvId !== currentConvRef.current) {
                currentConvRef.current = newConvId;
                setCurrentConversationId(newConvId);
              }

              const agentVoiceMsg: ChatMessageType = {
                id: `voice-agent-${ev.event_id}`,
                sender: 'agent',
                text:
                  ev.response ||
                  exec?.response ||
                  (exec?.execution_status === 'confirmation_required'
                    ? 'A consequential action requires your approval before continuing.'
                    : exec?.error
                      ? `Execution failed: ${exec.error}`
                      : 'Voice command processed.'),
                timestamp: new Date(ev.timestamp * 1000),
                executionId: exec?.execution_id,
                status: exec?.execution_status,
                plan: exec?.plan,
                completedSteps: exec?.completed_steps,
                error: exec?.error,
                pendingConfirmation: exec?.pending_confirmation,
                isVoice: true,
              };

              setConversationMessages((prev) => {
                const existing = prev[targetKey] || prev[prevKey] || [];
                if (newConvId && prevKey === '__new__' && prev['__new__']) {
                  const updated = { ...prev };
                  delete updated['__new__'];
                  updated[newConvId] = [...existing, agentVoiceMsg];
                  return updated;
                }
                return {
                  ...prev,
                  [targetKey]: [...existing, agentVoiceMsg],
                };
              });

              shouldReloadSessions = true;
            }
          });

          if (shouldReloadSessions) {
            loadConversations();
          }
        }
      }
    } catch {
      // Ignore transient polling error
    }
  }, [isBackendConnected, loadConversations]);

  useEffect(() => {
    pollVoiceStatus();
    const intervalMs = voiceStatus?.is_active ? 1000 : 2500;
    const timer = setInterval(pollVoiceStatus, intervalMs);
    return () => clearInterval(timer);
  }, [pollVoiceStatus, voiceStatus?.is_active]);

  const handleToggleVoiceMode = async () => {
    setErrorMsg(null);
    const res = await apiClient.toggleVoiceMode(currentConversationId || undefined);
    if (res.ok && res.data) {
      setVoiceStatus(res.data);
      if (res.data.latest_event_id > lastEventIdRef.current) {
        await pollVoiceStatus();
      }
    } else if (res.error) {
      setErrorMsg(res.error);
    }
  };

  const handleCancelVoiceMode = async () => {
    const res = await apiClient.stopVoiceMode('Cancelled by user from Agent chat');
    if (res.ok && res.data) {
      setVoiceStatus(res.data);
    }
  };

  const handleStartPtt = async () => {
    setErrorMsg(null);
    const res = await apiClient.startPushToTalk(currentConversationId || undefined);
    if (res.ok && res.data) {
      setVoiceStatus(res.data);
    } else if (res.error) {
      setErrorMsg(res.error);
    }
  };

  const handleStopPtt = async () => {
    const res = await apiClient.stopPushToTalk();
    if (res.ok && res.data) {
      setVoiceStatus(res.data);
      if (res.data.latest_event_id > lastEventIdRef.current) {
        await pollVoiceStatus();
      }
    } else if (res.error) {
      setErrorMsg(res.error);
    }
  };

  const handleInterruptVoice = async () => {
    const res = await apiClient.interruptVoice('Interrupted by user from Agent chat');
    if (res.ok && res.data) {
      setVoiceStatus(res.data);
    }
  };

  const handleToggleWakeWord = async () => {
    setErrorMsg(null);
    const currentEnabled = Boolean(
      voiceStatus?.wake_word_enabled ?? voiceStatus?.settings?.wake_word_enabled
    );
    const res = await apiClient.updateVoiceConfig({ wake_word_enabled: !currentEnabled });
    if (res.ok && res.data) {
      setVoiceStatus(res.data);
    } else if (res.error) {
      setErrorMsg(res.error);
    }
  };

  // When switching conversations, load previous executions for that session if not already in memory
  const handleSelectConversation = async (conversationId: string) => {
    setCurrentConversationId(conversationId);
    setErrorMsg(null);
    setActiveExecution(null);

    if (conversationMessages[conversationId] && conversationMessages[conversationId].length > 0) {
      return;
    }

    try {
      const res = await apiClient.getConversationExecutions(conversationId);
      if (res.ok && res.data && res.data.length > 0) {
        const loadedMessages: ChatMessageType[] = [];
        res.data.forEach((exec) => {
          loadedMessages.push({
            id: `${exec.execution_id}-user`,
            sender: 'user',
            text: exec.user_input,
            timestamp: new Date(),
            executionId: exec.execution_id,
          });
          loadedMessages.push({
            id: `${exec.execution_id}-agent`,
            sender: 'agent',
            text: exec.response || (exec.error ? `Error: ${exec.error}` : 'Execution completed.'),
            timestamp: new Date(),
            executionId: exec.execution_id,
            status: exec.execution_status,
            plan: exec.plan,
            completedSteps: exec.completed_steps,
            error: exec.error,
            pendingConfirmation: exec.pending_confirmation,
          });
        });

        setConversationMessages((prev) => ({
          ...prev,
          [conversationId]: loadedMessages,
        }));
      }
    } catch (err: unknown) {
      console.error('Failed to load conversation executions:', err);
    }
  };

  const handleRequestScreenCapture = () => {
    setCaptureError(null);
    setShowCaptureConfirm((prev) => !prev);
  };

  const handleCancelScreenCapture = () => {
    setShowCaptureConfirm(false);
    setCaptureError(null);
  };

  const handleConfirmScreenCapture = async () => {
    if (isCapturingScreen) return;
    setIsCapturingScreen(true);
    setCaptureError(null);

    try {
      const res = await apiClient.captureScreen(true);
      if (res.ok && res.data) {
        setCapturedScreen(res.data);
        setShowCaptureConfirm(false);
      } else {
        setCaptureError(res.error || 'Failed to capture primary display.');
      }
    } catch (err: unknown) {
      setCaptureError(err instanceof Error ? err.message : 'Screen capture failed.');
    } finally {
      setIsCapturingScreen(false);
    }
  };

  const handleRemoveScreenCapture = async () => {
    const existing = capturedScreen;
    setCapturedScreen(null);
    setCaptureError(null);
    if (existing?.capture_id) {
      await apiClient.deleteScreenCapture(existing.capture_id, existing.profile_id).catch(() => { });
    }
  };

  const handleNewConversation = () => {
    setCurrentConversationId(null);
    setActiveExecution(null);
    setErrorMsg(null);
    setShowCaptureConfirm(false);
  };

  // Handle sending a new text message
  const handleSendMessage = async (userInput: string) => {
    if (!userInput.trim() || isLoading) return;

    setErrorMsg(null);
    setCaptureError(null);
    setShowCaptureConfirm(false);
    const sessionKey = currentConversationId || '__new__';
    const attachedCapture = capturedScreen;

    const userMsg: ChatMessageType = {
      id: `user-${Date.now()}`,
      sender: 'user',
      text: attachedCapture ? `[Screen Attached] ${userInput}` : userInput,
      timestamp: new Date(),
    };

    setConversationMessages((prev) => ({
      ...prev,
      [sessionKey]: [...(prev[sessionKey] || []), userMsg],
    }));

    setIsLoading(true);
    setIsAnalyzingScreen(Boolean(attachedCapture));
    setAgentExecutionPhase(
      'thinking',
      attachedCapture ? 'Analyzing captured screen context...' : `Processing "${userInput.slice(0, 48)}"...`
    );
    if (attachedCapture) {
      setCapturedScreen(null);
    }

    try {
      const res = await apiClient.execute(
        userInput,
        currentConversationId || undefined,
        undefined,
        attachedCapture?.capture_id
      );

      if (res.ok && res.data) {
        const exec = res.data;
        setActiveExecution(exec);
        if (exec.execution_status === 'failed' || exec.execution_status === 'cancelled' || exec.execution_status === 'rate_limited') {
          setAgentExecutionPhase('error', exec.error || 'Execution stopped or failed.');
        } else if (exec.execution_status === 'confirmation_required') {
          setAgentExecutionPhase('planning', 'Waiting for operator approval...');
        } else {
          setAgentExecutionPhase('completed', 'Response ready.');
        }
        const maybeDraft = (exec.execution_results?.[0] as { draft?: EmailDraftItem } | undefined)?.draft;
        if (maybeDraft) {
          setActiveEmailDraft(maybeDraft);
        }

        const newConvId = exec.conversation_id || currentConversationId;
        if (newConvId && newConvId !== currentConversationId) {
          setCurrentConversationId(newConvId);
        }

        const agentMsg: ChatMessageType = {
          id: `agent-${exec.execution_id}`,
          sender: 'agent',
          text:
            exec.response ||
            (exec.execution_status === 'confirmation_required'
              ? 'A consequential action requires your approval before continuing.'
              : exec.execution_status === 'cancelled'
                ? 'Execution was cancelled by emergency stop.'
                : exec.execution_status === 'rate_limited'
                  ? 'Request halted: Execution budget or rate limit reached.'
                  : exec.error
                    ? `Execution failed: ${exec.error}`
                    : 'Execution completed successfully.'),
          timestamp: new Date(),
          executionId: exec.execution_id,
          status: exec.execution_status,
          plan: exec.plan,
          completedSteps: exec.completed_steps,
          error: exec.error,
          pendingConfirmation: exec.pending_confirmation,
        };

        const targetKey = newConvId || sessionKey;

        setConversationMessages((prev) => {
          const existing = prev[sessionKey] || [];
          if (newConvId && sessionKey === '__new__') {
            const updated = { ...prev };
            delete updated['__new__'];
            updated[newConvId] = [...existing, agentMsg];
            return updated;
          }
          return {
            ...prev,
            [targetKey]: [...existing, agentMsg],
          };
        });

        loadConversations();
      } else {
        const errorText = res.error || 'Failed to execute command.';
        setErrorMsg(errorText);
        setAgentExecutionPhase('error', errorText);

        const errorMsgObj: ChatMessageType = {
          id: `error-${Date.now()}`,
          sender: 'agent',
          text: `Command error: ${errorText}`,
          timestamp: new Date(),
          status: 'failed',
          error: errorText,
        };

        setConversationMessages((prev) => ({
          ...prev,
          [sessionKey]: [...(prev[sessionKey] || []), errorMsgObj],
        }));
      }
    } catch (err: unknown) {
      const errorText = err instanceof Error ? err.message : 'Unknown execution failure.';
      setErrorMsg(errorText);
      setAgentExecutionPhase('error', errorText);

      const errorMsgObj: ChatMessageType = {
        id: `error-${Date.now()}`,
        sender: 'agent',
        text: `Execution error: ${errorText}`,
        timestamp: new Date(),
        status: 'failed',
        error: errorText,
      };

      setConversationMessages((prev) => ({
        ...prev,
        [sessionKey]: [...(prev[sessionKey] || []), errorMsgObj],
      }));
    } finally {
      setIsLoading(false);
      setIsAnalyzingScreen(false);
    }
  };

  useEffect(() => {
    setSpecialistMode(initialSpecialistMode);
  }, [initialSpecialistMode]);

  useEffect(() => {
    if (initialPrompt && initialPrompt.trim() && isBackendConnected && !isLoading) {
      const toSend = initialPrompt;
      onConsumeInitialPrompt?.();
      void handleSendMessage(toSend);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialPrompt, isBackendConnected]);

  const activeSpecialist =
    SPECIALIST_MODES.find((m) => m.id === specialistMode) || SPECIALIST_MODES[0];

  const isVoiceActive = voiceStatus?.is_active ?? false;
  const voicePhase: VoicePhase = voiceStatus?.phase ?? 'idle';
  const isRecording = voiceStatus?.is_recording ?? false;
  const voiceShortcut = voiceStatus?.shortcut_status?.shortcut || voiceStatus?.settings?.shortcut || 'Ctrl+Shift+V';
  const voiceError = voiceStatus?.last_error || null;

  const renderModeIcon = (modeId: AgentSpecialistMode) => {
    switch (modeId) {
      case 'voice':
        return <Mic size={13} />;
      case 'files':
        return <FolderOpen size={13} />;
      case 'research':
        return <Globe size={13} />;
      case 'email':
        return <Mail size={13} />;
      case 'screen':
        return <Monitor size={13} />;
      default:
        return <Sparkles size={13} />;
    }
  };

  return (
    <div className="agent-page-layout">
      {/* Sessions Sidebar Panel */}
      <ConversationList
        conversations={conversations}
        currentConversationId={currentConversationId}
        onSelectConversation={handleSelectConversation}
        onNewConversation={handleNewConversation}
        isLoading={isSessionsLoading}
      />

      {/* Main Chat & Progression View */}
      <div className="chat-main-area">
        {/* Specialist Workspace Mode Selector */}
        <div className="vp-mode-tabs-bar" data-testid="agent-specialist-mode-bar">
          <div className="vp-mode-tabs-list" role="tablist" aria-label="Specialist Workspace Modes">
            {SPECIALIST_MODES.map((m) => (
              <button
                key={m.id}
                type="button"
                role="tab"
                aria-selected={specialistMode === m.id}
                data-testid={`agent-mode-${m.id}`}
                className={`vp-mode-tab-btn ${specialistMode === m.id ? 'is-active' : ''}`}
                onClick={() => setSpecialistMode(m.id)}
              >
                {renderModeIcon(m.id)}
                <span>{m.label}</span>
              </button>
            ))}
          </div>
          <StatusPill
            variant={coreState === 'error' ? 'danger' : coreState === 'listening' ? 'success' : 'accent'}
            showDot
            testId="agent-ai-core-pill"
          >
            AI Core: {coreLabel}
          </StatusPill>
        </div>

        {/* Chat Header Toolbar */}
        <div className="chat-header-bar">
          <div className="chat-header-info">
            <AIOrb
              state={coreState}
              size="sm"
              rmsLevel={audioTelemetry.rms_level}
              isWindowVisible={isWindowVisible}
              onClick={handleToggleVoiceMode}
              ariaLabel="AI Core Orb — Toggle Voice Mode"
            />
            <div>
              <h2 className="chat-session-title">
                {currentConversationId
                  ? `Session ${currentConversationId.slice(0, 8)}...`
                  : 'New Conversation Session'}
              </h2>
              <span className="chat-session-subtitle">
                {activeProvider?.profile_config?.active_provider_id === 'byok' ? (
                  <>
                    BYOK (
                    {activeProvider.profile_config.byok_vendor === 'anthropic'
                      ? 'Anthropic Claude'
                      : activeProvider.profile_config.byok_vendor === 'google'
                        ? 'Google Gemini'
                        : activeProvider.profile_config.byok_vendor === 'openrouter'
                          ? 'OpenRouter'
                          : activeProvider.profile_config.byok_vendor === 'openai_compatible'
                            ? ((activeProvider.profile_config.config?.custom_providers as
                                | Record<string, { display_name?: string }>
                                | undefined)?.openai_compatible?.display_name || 'Custom API')
                            : 'OpenAI'}{' '}
                    • {activeProvider.profile_config.byok_model || 'default'}) •{' '}
                    <span className="vp-inline-badge vp-inline-badge--accent">
                      External AI
                    </span>
                    {!activeProvider.health?.available && (
                      <span className="vp-inline-badge" style={{ color: 'var(--status-danger)' }}>
                        {' '}• {activeProvider.health?.reason || 'Unavailable'}
                      </span>
                    )}
                    {!activeProvider.capabilities?.vision && ' • Vision unsupported'}
                  </>
                ) : (
                  <>
                    Local AI ({activeProvider?.profile_config?.local_model || 'qwen3:4b'}) • Voice Shortcut:{' '}
                    {voiceShortcut}
                  </>
                )}
              </span>
            </div>
          </div>

          <div className="chat-header-actions">
            <button
              className={`refresh-btn ${isVoiceActive ? 'voice-header-btn-active' : ''}`}
              onClick={handleToggleVoiceMode}
              disabled={!isBackendConnected && !isVoiceActive}
              title={
                isVoiceActive
                  ? `Stop Voice Mode (${voiceShortcut})`
                  : `Start Voice Mode (${voiceShortcut})`
              }
              type="button"
            >
              {isVoiceActive ? <MicOff size={14} /> : <Mic size={14} />}
              <span>{isVoiceActive ? `Voice Active (${voicePhase})` : 'Voice Mode'}</span>
            </button>
            <button
              className="refresh-btn"
              onClick={handleNewConversation}
              title="Start a new isolated conversation"
              type="button"
            >
              <Plus size={14} />
              <span>New Session</span>
            </button>
            <button
              className="refresh-btn"
              onClick={loadConversations}
              disabled={isSessionsLoading}
              title="Reload conversation history"
              type="button"
            >
              <RefreshCw size={14} className={isSessionsLoading ? 'animate-spin' : ''} />
            </button>
          </div>
        </div>

        {/* Dedicated Voice / Specialist Contextual Dock */}
        {(specialistMode !== 'all' || isVoiceActive || isRecording || voiceStatus?.is_ptt_active) && (
          <div className="vp-specialist-banner" data-testid={`specialist-panel-${specialistMode}`}>
            <div style={{ flex: 1, minWidth: 240 }}>
              <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)' }}>
                {activeSpecialist.label}
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>
                {activeSpecialist.description}
              </div>
              {specialistMode !== 'voice' && (
                <div className="vp-specialist-prompts" style={{ marginTop: 8 }}>
                  {activeSpecialist.prompts.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      className="vp-chip-btn"
                      disabled={!isBackendConnected || isLoading}
                      onClick={() => handleSendMessage(prompt)}
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {(specialistMode === 'voice' || isVoiceActive || isRecording || voiceStatus?.is_ptt_active) && (
              <div style={{ minWidth: 260, flex: '0 1 340px' }}>
                <AudioReactiveWaveform
                  telemetry={audioTelemetry}
                  isWindowVisible={isWindowVisible}
                  compact
                />
              </div>
            )}
          </div>
        )}

        {/* In-Flight Execution Progress Tracker */}
        {activeExecution && (
          <div className="chat-progress-banner">
            <ExecutionProgress execution={activeExecution} showDetails={true} />
          </div>
        )}

        {/* Messages Stream Container */}
        <div className="messages-stream-container">
          {!isBackendConnected && (
            <div className="chat-offline-banner">
              <AlertTriangle size={15} />
              <span>Backend disconnected. Ensure FastAPI is running on {apiClient.getBaseUrl()}.</span>
            </div>
          )}

          {activeMessages.length === 0 ? (
            <div className="agent-empty-workspace">
              <EmptyState
                icon={
                  <AIOrb
                    state={coreState}
                    size="md"
                    rmsLevel={audioTelemetry.rms_level}
                    isWindowVisible={isWindowVisible}
                  />
                }
                title={`VoxPilot ${activeSpecialist.label}`}
                description={`${activeSpecialist.description} Press ${voiceShortcut} anywhere in Windows to talk hands-free.`}
              />
              <div className="agent-quick-prompts" aria-label="Suggested commands">
                {activeSpecialist.prompts.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="agent-quick-prompt-chip"
                    disabled={!isBackendConnected || isLoading}
                    onClick={() => handleSendMessage(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            activeMessages.map((msg) => (
              <ChatMessage
                key={msg.id}
                message={msg}
                onNavigateToConfirmations={onNavigateToConfirmations}
              />
            ))
          )}

          {(isLoading || voicePhase === 'processing') && (
            <div className="chat-thinking-indicator">
              <div className="pulse-dots">
                <span />
                <span />
                <span />
              </div>
              <span className="thinking-text">
                {isAnalyzingScreen
                  ? 'Analyzing captured screen context locally...'
                  : 'VoxPilot is recognizing intent, planning, and executing tools...'}
              </span>
            </div>
          )}

          {errorMsg && (
            <div className="chat-error-banner">
              <AlertTriangle size={15} />
              <span>{errorMsg}</span>
            </div>
          )}

          {activeEmailDraft && (
            <EmailDraftPanel
              draft={activeEmailDraft}
              profileId={activeEmailDraft.profile_id}
              onDraftUpdated={(updated) => setActiveEmailDraft(updated)}
              onSent={() => setActiveEmailDraft(null)}
            />
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Chat Input Bar */}
        <div className="chat-input-container">
          <ChatInput
            onSendMessage={handleSendMessage}
            isLoading={isLoading}
            disabled={!isBackendConnected}
            isVoiceActive={isVoiceActive}
            voicePhase={voicePhase}
            isRecording={isRecording}
            isPttActive={Boolean(voiceStatus?.is_ptt_active)}
            wakeWordEnabled={Boolean(
              voiceStatus?.wake_word_enabled ?? voiceStatus?.settings?.wake_word_enabled
            )}
            voiceShortcut={voiceShortcut}
            voiceError={voiceError}
            lastTranscript={voiceStatus?.last_transcript || null}
            onToggleVoice={handleToggleVoiceMode}
            onCancelVoice={handleCancelVoiceMode}
            onStartPtt={handleStartPtt}
            onStopPtt={handleStopPtt}
            onInterruptVoice={handleInterruptVoice}
            onToggleWakeWord={handleToggleWakeWord}
            capturedScreen={capturedScreen}
            isCapturingScreen={isCapturingScreen}
            showCaptureConfirm={showCaptureConfirm}
            captureError={captureError}
            onRequestScreenCapture={handleRequestScreenCapture}
            onConfirmScreenCapture={handleConfirmScreenCapture}
            onCancelScreenCapture={handleCancelScreenCapture}
            onRemoveScreenCapture={handleRemoveScreenCapture}
          />
        </div>
      </div>
    </div>
  );
};

export default AgentPage;
