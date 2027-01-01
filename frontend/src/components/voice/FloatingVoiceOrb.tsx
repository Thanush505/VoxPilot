import React, { useEffect, useMemo, useState } from 'react';
import {
  Mic,
  MicOff,
  Square,
  EyeOff,
  Sparkles,
  AlertTriangle,
  Volume2,
  BrainCircuit,
  Play,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import apiClient from '../../api/client';
import type { VoiceStatusResponse } from '../../api/types';

export type OrbVisualState =
  | 'idle'
  | 'starting'
  | 'listening'
  | 'processing'
  | 'planning'
  | 'executing'
  | 'speaking'
  | 'error';

export function normalizeOrbState(phase?: string): OrbVisualState {
  switch ((phase || '').toLowerCase()) {
    case 'starting':
      return 'starting';
    case 'listening':
      return 'listening';
    case 'transcribing':
    case 'processing':
      return 'processing';
    case 'planning':
      return 'planning';
    case 'executing':
      return 'executing';
    case 'speaking':
      return 'speaking';
    case 'error':
      return 'error';
    default:
      return 'idle';
  }
}

const STATE_META: Record<OrbVisualState, { label: string; detail: string; micHint: string }> = {
  idle: {
    label: 'Idle',
    detail: 'Voice assistant is inactive.',
    micHint: 'Mic Inactive',
  },
  starting: {
    label: 'Starting',
    detail: 'Initializing microphone stream...',
    micHint: 'Mic Initializing',
  },
  listening: {
    label: 'Listening',
    detail: 'Microphone is active and capturing speech.',
    micHint: 'Mic Active',
  },
  processing: {
    label: 'Processing',
    detail: 'Speech is being interpreted by the AI.',
    micHint: 'Processing Audio',
  },
  planning: {
    label: 'Planning',
    detail: 'Agent is planning the next desktop action.',
    micHint: 'Mic Standby',
  },
  executing: {
    label: 'Executing',
    detail: 'Running approved desktop action.',
    micHint: 'Mic Standby',
  },
  speaking: {
    label: 'Speaking',
    detail: 'VoxPilot is responding through speech.',
    micHint: 'Audio Output',
  },
  error: {
    label: 'Error',
    detail: 'Microphone or voice subsystem error.',
    micHint: 'Mic Error',
  },
};

export const FloatingVoiceOrb: React.FC = () => {
  const [status, setStatus] = useState<VoiceStatusResponse | null>(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    document.documentElement.classList.add('vp-orb-window');
    document.body.classList.add('vp-orb-window');
    return () => {
      document.documentElement.classList.remove('vp-orb-window');
      document.body.classList.remove('vp-orb-window');
    };
  }, []);

  useEffect(() => {
    let mounted = true;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const res = await apiClient.getVoiceStatus();
        if (mounted && res.ok && res.data) {
          setStatus(res.data);
        }
      } catch {
        // Ignore transient startup polling failures
      } finally {
        if (mounted) {
          const active = Boolean(status?.is_active);
          timer = window.setTimeout(poll, active ? 350 : 1000);
        }
      }
    };

    poll();
    const onToken = () => {
      poll();
    };
    window.addEventListener('voxpilot:token-ready', onToken);
    return () => {
      mounted = false;
      if (timer) window.clearTimeout(timer);
      window.removeEventListener('voxpilot:token-ready', onToken);
    };
  }, [status?.is_active]);

  const visualState = normalizeOrbState(status?.phase);
  const isActive = Boolean(status?.is_active);
  const micActive = Boolean(status?.is_recording || visualState === 'listening');
  const rms = Math.min(1, Math.max(0, Number(status?.audio_telemetry?.rms_level ?? 0)));
  const animationsEnabled = status?.settings?.floating_orb_animations !== false;
  const activeCorner = status?.settings?.floating_orb_corner || 'bottom_right';
  const shortcut = status?.settings?.shortcut || 'Ctrl+Shift+V';
  const meta = STATE_META[visualState];

  const orbScale = useMemo(() => {
    if (!animationsEnabled || visualState !== 'listening') return 1;
    return 1 + Math.min(0.08, rms * 0.22);
  }, [animationsEnabled, rms, visualState]);

  const togglePanel = async () => {
    const next = !panelOpen;
    if (next) {
      try {
        await apiClient.setFloatingOrbPanel(true);
      } catch {
        // Ignore outside desktop shell
      }
      setPanelOpen(true);
    } else {
      setPanelOpen(false);
      try {
        await apiClient.setFloatingOrbPanel(false);
      } catch {
        // Ignore outside desktop shell
      }
    }
  };

  const handleStopVoice = async () => {
    setBusy(true);
    try {
      const res = await apiClient.stopVoiceMode('Stopped from floating orb');
      if (res.ok && res.data) {
        setStatus(res.data);
      }
      setPanelOpen(false);
      await apiClient.setFloatingOrbPanel(false).catch(() => { });
    } finally {
      setBusy(false);
    }
  };

  const handleHideOrb = async () => {
    setBusy(true);
    try {
      setPanelOpen(false);
      await apiClient.setFloatingOrbPanel(false).catch(() => { });
      await apiClient.hideFloatingOrb();
    } finally {
      setBusy(false);
    }
  };

  const handleCornerChange = async (corner: string) => {
    await apiClient.updateFloatingOrbPosition({ corner });
    const res = await apiClient.getVoiceStatus();
    if (res.ok && res.data) setStatus(res.data);
  };

  const renderIcon = () => {
    switch (visualState) {
      case 'listening':
        return <Mic size={16} />;
      case 'speaking':
        return <Volume2 size={16} />;
      case 'processing':
      case 'planning':
        return <BrainCircuit size={16} />;
      case 'executing':
        return <Play size={15} />;
      case 'error':
        return <AlertTriangle size={16} />;
      default:
        return <Sparkles size={16} />;
    }
  };

  return (
    <div
      className={`vp-floating-orb-shell ${panelOpen ? 'is-expanded' : 'is-compact'} ${animationsEnabled ? '' : 'vp-floating-orb-shell--static'
        }`}
      data-orb-state={visualState}
      data-testid="floating-voice-orb"
    >
      <div className={`vp-floating-orb-surface vp-floating-orb-surface--${visualState}`}>
        <button
          type="button"
          className="vp-floating-orb-trigger"
          onClick={togglePanel}
          title={`VoxPilot Voice: ${meta.label} (${shortcut})`}
          aria-label={`VoxPilot Voice Orb — ${meta.label}`}
          aria-expanded={panelOpen}
          data-testid="floating-voice-orb-button"
        >
          <span
            className={`vp-floating-orb-avatar vp-floating-orb-btn--${visualState}`}
            style={{ transform: `scale(${orbScale.toFixed(3)})` }}
            aria-hidden="true"
          >
            <span className="vp-floating-orb-ring" />
            <span className="vp-floating-orb-core">{renderIcon()}</span>
          </span>

          <span className="vp-floating-orb-readout">
            <span className="vp-floating-orb-state-label">{meta.label}</span>
            <span className={`vp-floating-orb-mic-inline ${micActive ? 'is-live' : ''}`}>
              <span className="vp-floating-orb-mic-dot" aria-hidden="true" />
              {micActive ? <Mic size={11} aria-hidden="true" /> : <MicOff size={11} aria-hidden="true" />}
              <span className="vp-floating-orb-mic-text">{meta.micHint}</span>
            </span>
          </span>

          <span className="vp-floating-orb-chevron" aria-hidden="true">
            {panelOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
          </span>
        </button>

        {panelOpen && (
          <div className="vp-floating-orb-panel" data-testid="floating-voice-orb-panel">
            <div className="vp-floating-orb-panel-header">
              <span className={`vp-floating-orb-badge vp-floating-orb-badge--${visualState}`}>
                {meta.label}
              </span>
              <span className={`vp-floating-orb-mic ${micActive ? 'is-live' : ''}`}>
                {micActive ? <Mic size={12} /> : <MicOff size={12} />}
                <span>{micActive ? 'Mic Active' : 'Mic Inactive'}</span>
              </span>
            </div>

            <p className="vp-floating-orb-panel-detail">
              {visualState === 'error' && status?.last_error ? status.last_error : meta.detail}
            </p>

            {visualState === 'listening' && (
              <div className="vp-floating-orb-meter" aria-hidden="true">
                <div
                  className="vp-floating-orb-meter-fill"
                  style={{ width: `${Math.max(8, Math.round(rms * 100))}%` }}
                />
              </div>
            )}

            <div className="vp-floating-orb-meta-row">
              <span>Shortcut</span>
              <code>{shortcut}</code>
            </div>

            <div className="vp-floating-orb-corners" aria-label="Orb screen corner">
              {([
                ['top_left', 'TL'],
                ['top_right', 'TR'],
                ['bottom_left', 'BL'],
                ['bottom_right', 'BR'],
              ] as const).map(([key, short]) => (
                <button
                  key={key}
                  type="button"
                  className={`vp-floating-orb-corner-btn ${activeCorner === key ? 'is-selected' : ''}`}
                  onClick={() => handleCornerChange(key)}
                >
                  {short}
                </button>
              ))}
            </div>

            <div className="vp-floating-orb-panel-actions">
              {isActive && (
                <button
                  type="button"
                  className="vp-floating-orb-action-stop"
                  onClick={handleStopVoice}
                  disabled={busy}
                  data-testid="floating-orb-stop-voice"
                >
                  <Square size={12} />
                  <span>Stop Voice</span>
                </button>
              )}
              <button
                type="button"
                className="vp-floating-orb-action-hide"
                onClick={handleHideOrb}
                disabled={busy}
                data-testid="floating-orb-hide"
              >
                <EyeOff size={12} />
                <span>Hide Orb</span>
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default FloatingVoiceOrb;
