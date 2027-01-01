import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Mic,
  MicOff,
  Square,
  EyeOff,
  Sparkles,
  AlertTriangle,
  Volume2,
  BrainCircuit,
  Compass,
  Play,
  ChevronDown,
  ChevronUp,
  RotateCcw,
  Magnet,
  GripHorizontal,
} from 'lucide-react';
import apiClient from '../../api/client';
import type { FloatingOrbIntensity, VoiceStatusResponse } from '../../api/types';

export type OrbVisualState =
  | 'idle'
  | 'starting'
  | 'listening'
  | 'processing'
  | 'planning'
  | 'executing'
  | 'speaking'
  | 'error';

export const DRAG_THRESHOLD_PX = 6;
export const WAVEFORM_BAR_COUNT = 16;

export function isDragExceeded(
  dx: number,
  dy: number,
  threshold: number = DRAG_THRESHOLD_PX
): boolean {
  return Math.hypot(dx, dy) >= threshold;
}

export function normalizeOrbState(
  phase?: string,
  opts?: { isRecording?: boolean; isSpeaking?: boolean }
): OrbVisualState {
  switch ((phase || '').toLowerCase()) {
    case 'starting':
      return 'starting';
    case 'listening':
      if (opts?.isRecording === false) return 'starting';
      return 'listening';
    case 'transcribing':
    case 'processing':
      return 'processing';
    case 'planning':
      return 'planning';
    case 'executing':
      return 'executing';
    case 'speaking':
      if (opts?.isSpeaking === false) return 'processing';
      return 'speaking';
    case 'error':
      return 'error';
    default:
      return 'idle';
  }
}

export function computeWaveformBars(
  bands: number[] | undefined,
  rms: number,
  active: boolean,
  barCount: number = WAVEFORM_BAR_COUNT
): number[] {
  const safeCount = Math.max(1, barCount);
  if (!active) {
    return Array.from({ length: safeCount }, () => 0.08);
  }
  const safeRms = Math.min(1, Math.max(0, Number.isFinite(rms) ? rms : 0));
  const hasBands = Array.isArray(bands) && bands.length > 0;
  const result: number[] = [];
  for (let i = 0; i < safeCount; i++) {
    let sample = 0;
    if (hasBands) {
      const idx = Math.min(bands!.length - 1, Math.floor((i / safeCount) * bands!.length));
      const raw = Number(bands![idx]);
      sample = Number.isFinite(raw) ? Math.min(1, Math.max(0, raw)) : 0;
    } else {
      const centerDist = Math.abs(i - (safeCount - 1) / 2) / Math.max(1, (safeCount - 1) / 2);
      sample = Math.min(1, safeRms * 5.2 * (1 - centerDist * 0.45));
    }
    const blended = Math.max(sample, safeRms * 2.2);
    // Keep calm minimal baseline during silence while scaling cleanly during speech
    const height = blended < 0.03 ? 0.08 : Math.min(1, 0.1 + blended * 0.9);
    result.push(Number(height.toFixed(3)));
  }
  return result;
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

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReduced(Boolean(mq.matches));
    update();
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', update);
      return () => mq.removeEventListener('change', update);
    }
    return undefined;
  }, []);
  return reduced;
}

export const FloatingVoiceOrb: React.FC = () => {
  const [status, setStatus] = useState<VoiceStatusResponse | null>(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [defaultModeApplied, setDefaultModeApplied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const systemReducedMotion = usePrefersReducedMotion();

  const dragRef = useRef<{
    active: boolean;
    pointerId: number | null;
    startX: number;
    startY: number;
    moved: boolean;
  }>({ active: false, pointerId: null, startX: 0, startY: 0, moved: false });
  const suppressClickRef = useRef(false);

  useEffect(() => {
    document.documentElement.classList.add('vp-orb-window');
    document.body.classList.add('vp-orb-window');
    return () => {
      document.documentElement.classList.remove('vp-orb-window');
      document.body.classList.remove('vp-orb-window');
    };
  }, []);

  const isAudioStreaming = Boolean(
    status?.is_recording || status?.is_speaking || status?.audio_telemetry?.active
  );
  const isVoiceActive = Boolean(status?.is_active);
  const liveVizSetting = status?.settings?.floating_orb_live_visualization !== false;

  useEffect(() => {
    let mounted = true;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const res = await apiClient.getVoiceStatus();
        if (mounted && res.ok && res.data) {
          setStatus(res.data);
          if (!defaultModeApplied) {
            const pref = res.data.settings?.floating_orb_default_mode;
            if (pref === 'expanded' || pref === 'compact') {
              setPanelOpen(pref === 'expanded');
            }
            setDefaultModeApplied(true);
          }
        }
      } catch {
        // Ignore transient startup polling failures
      } finally {
        if (mounted) {
          const delay = isAudioStreaming && liveVizSetting ? 125 : isVoiceActive ? 350 : 1000;
          timer = window.setTimeout(poll, delay);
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
  }, [defaultModeApplied, isAudioStreaming, isVoiceActive, liveVizSetting]);

  const rawRec = status ? Boolean(status.is_recording) : undefined;
  const rawSpeak = status ? Boolean(status.is_speaking ?? status.audio_telemetry?.mode === 'tts') : undefined;
  const visualState = normalizeOrbState(status?.phase, {
    isRecording: rawRec,
    isSpeaking: rawSpeak,
  });

  const isActive = Boolean(status?.is_active);
  const micActive = Boolean(status?.is_recording);
  const ttsActive = Boolean(status?.is_speaking || (status?.audio_telemetry?.mode === 'tts' && status?.audio_telemetry?.active));
  const audioActive = micActive || ttsActive;
  const rms = Math.min(1, Math.max(0, Number(status?.audio_telemetry?.rms_level ?? 0)));
  const isSpeech = Boolean(status?.audio_telemetry?.is_speech);
  const bands = status?.audio_telemetry?.bands;

  const settings = status?.settings;
  const dynamicEnabled = settings?.floating_orb_dynamic_enabled !== false;
  const liveVizEnabled = settings?.floating_orb_live_visualization !== false;
  const respectReducedMotion = settings?.floating_orb_respect_reduced_motion !== false;
  const animationsSetting = settings?.floating_orb_animations !== false;
  const animationsEnabled =
    animationsSetting && dynamicEnabled && !(respectReducedMotion && systemReducedMotion);
  const intensity: FloatingOrbIntensity =
    settings?.floating_orb_animation_intensity === 'subtle' ||
    settings?.floating_orb_animation_intensity === 'expressive'
      ? settings.floating_orb_animation_intensity
      : 'balanced';

  const snapEnabled = Boolean(settings?.floating_orb_snap_to_edge);
  const activeCorner = settings?.floating_orb_corner || 'bottom_right';
  const shortcut = settings?.shortcut || 'Ctrl+Shift+V';
  const meta = STATE_META[visualState];

  const intensityMultiplier = intensity === 'subtle' ? 0.5 : intensity === 'expressive' ? 1.35 : 1.0;

  const orbScale = useMemo(() => {
    if (!animationsEnabled || !liveVizEnabled || !audioActive) return 1;
    return 1 + Math.min(0.11, rms * 0.28 * intensityMultiplier);
  }, [animationsEnabled, audioActive, intensityMultiplier, liveVizEnabled, rms]);

  const orbGlowStrength = useMemo(() => {
    if (!animationsEnabled || !liveVizEnabled || !audioActive) return 0;
    return Math.min(1, rms * 3.8 * intensityMultiplier);
  }, [animationsEnabled, audioActive, intensityMultiplier, liveVizEnabled, rms]);

  const waveformBars = useMemo(
    () =>
      computeWaveformBars(
        bands,
        rms,
        liveVizEnabled && audioActive && !(respectReducedMotion && systemReducedMotion && !animationsSetting),
        WAVEFORM_BAR_COUNT
      ),
    [animationsSetting, audioActive, bands, liveVizEnabled, respectReducedMotion, rms, systemReducedMotion]
  );

  const miniBars = useMemo(
    () => computeWaveformBars(bands, rms, liveVizEnabled && audioActive, 5),
    [audioActive, bands, liveVizEnabled, rms]
  );

  const activityLabel = useMemo(() => {
    if (visualState === 'error') return 'Audio Error';
    if (ttsActive) return isSpeech ? 'TTS Audio Active' : 'TTS Output';
    if (micActive) return isSpeech ? 'Speech Detected' : 'Listening — Calm';
    return 'Audio Inactive';
  }, [isSpeech, micActive, ttsActive, visualState]);

  const refreshStatus = async () => {
    try {
      const res = await apiClient.getVoiceStatus();
      if (res.ok && res.data) setStatus(res.data);
    } catch {
      // ignore transient error
    }
  };

  const togglePanel = async () => {
    const next = !panelOpen;
    setPanelOpen(next);
    try {
      await apiClient.setFloatingOrbPanel(next, true);
    } catch {
      // Ignore outside desktop shell
    }
  };

  const handleHeaderPointerDown = (e: React.PointerEvent<HTMLElement>) => {
    if (e.button !== 0) return;
    const target = e.target as HTMLElement | null;
    if (target?.closest('[data-no-drag="true"]')) return;
    dragRef.current = {
      active: true,
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      moved: false,
    };
    suppressClickRef.current = false;
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // Ignore synthetic events in tests
    }
  };

  const handleHeaderPointerMove = (e: React.PointerEvent<HTMLElement>) => {
    const d = dragRef.current;
    if (!d.active || d.pointerId !== e.pointerId) return;
    const dx = e.clientX - d.startX;
    const dy = e.clientY - d.startY;
    if (!d.moved && isDragExceeded(dx, dy, DRAG_THRESHOLD_PX)) {
      d.moved = true;
      suppressClickRef.current = true;
      setIsDragging(true);
      apiClient.startFloatingOrbDrag().catch(() => {});
    }
  };

  const finishPointerInteraction = async (e: React.PointerEvent<HTMLElement>) => {
    const d = dragRef.current;
    if (!d.active || (d.pointerId !== null && d.pointerId !== e.pointerId)) return;
    const wasMoved = d.moved;
    dragRef.current = { active: false, pointerId: null, startX: 0, startY: 0, moved: false };
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {
      // Ignore
    }
    if (wasMoved) {
      setIsDragging(false);
      await apiClient.endFloatingOrbDrag().catch(() => {});
      await refreshStatus();
      window.setTimeout(() => {
        suppressClickRef.current = false;
      }, 120);
    }
  };

  const handleTriggerClick = () => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      return;
    }
    togglePanel();
  };

  const handleStopVoice = async () => {
    setBusy(true);
    try {
      const res = await apiClient.stopVoiceMode('Stopped from floating orb');
      if (res.ok && res.data) {
        setStatus(res.data);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleHideOrb = async () => {
    setBusy(true);
    try {
      await apiClient.hideFloatingOrb();
    } finally {
      setBusy(false);
    }
  };

  const handleCornerChange = async (corner: string) => {
    await apiClient.updateFloatingOrbPosition({ corner, x: undefined, y: undefined });
    await refreshStatus();
  };

  const handleResetPosition = async () => {
    await apiClient.resetFloatingOrbPosition();
    await refreshStatus();
  };

  const handleToggleSnap = async () => {
    await apiClient.updateVoiceConfig({ floating_orb_snap_to_edge: !snapEnabled });
    await refreshStatus();
  };

  const renderIcon = () => {
    switch (visualState) {
      case 'listening':
        return <Mic size={16} />;
      case 'speaking':
        return <Volume2 size={16} />;
      case 'processing':
        return <BrainCircuit size={16} />;
      case 'planning':
        return <Compass size={16} />;
      case 'executing':
        return <Play size={15} />;
      case 'error':
        return <AlertTriangle size={16} />;
      default:
        return <Sparkles size={16} />;
    }
  };

  const orbStyle = useMemo<React.CSSProperties>(() => {
    const s: React.CSSProperties = {
      transform: `scale(${orbScale.toFixed(3)})`,
    };
    if (orbGlowStrength > 0.02) {
      const spread = Math.round(10 + orbGlowStrength * 12);
      const alpha = (0.36 + orbGlowStrength * 0.42).toFixed(2);
      const color = visualState === 'speaking' ? `rgba(245, 158, 11, ${alpha})` : `rgba(20, 184, 166, ${alpha})`;
      s.boxShadow = `0 0 ${spread}px ${color}`;
    }
    return s;
  }, [orbGlowStrength, orbScale, visualState]);

  const effectiveVisualClass = dynamicEnabled ? visualState : 'idle';

  return (
    <div
      className={`vp-floating-orb-shell ${panelOpen ? 'is-expanded' : 'is-compact'} ${
        animationsEnabled ? `vp-orb-intensity--${intensity}` : 'vp-floating-orb-shell--static'
      } ${isDragging ? 'is-dragging' : ''} ${dynamicEnabled ? '' : 'is-dynamic-off'}`}
      data-orb-state={visualState}
      data-orb-mode={panelOpen ? 'expanded' : 'compact'}
      data-orb-dragging={String(isDragging)}
      data-orb-dynamic={String(dynamicEnabled)}
      data-orb-intensity={intensity}
      data-testid="floating-voice-orb"
    >
      <div className={`vp-floating-orb-surface vp-floating-orb-surface--${effectiveVisualClass}`}>
        <div
          className="vp-floating-orb-header"
          onPointerDown={handleHeaderPointerDown}
          onPointerMove={handleHeaderPointerMove}
          onPointerUp={finishPointerInteraction}
          onPointerCancel={finishPointerInteraction}
          data-testid="floating-orb-drag-handle"
        >
          <button
            type="button"
            className="vp-floating-orb-trigger"
            onClick={handleTriggerClick}
            title={`VoxPilot Voice: ${meta.label} (${shortcut}) — Click to ${panelOpen ? 'collapse' : 'expand'}, drag to move`}
            aria-label={`VoxPilot Voice Orb — ${meta.label}`}
            aria-expanded={panelOpen}
            data-testid="floating-voice-orb-button"
          >
            <span
              className={`vp-floating-orb-avatar vp-floating-orb-btn--${effectiveVisualClass}`}
              style={orbStyle}
              aria-hidden="true"
            >
              <span className="vp-floating-orb-ring" />
              {visualState === 'planning' && dynamicEnabled && (
                <span className="vp-floating-orb-orbit" />
              )}
              <span className="vp-floating-orb-core">{renderIcon()}</span>
            </span>

            <span className="vp-floating-orb-readout">
              <span className="vp-floating-orb-state-row">
                <span className="vp-floating-orb-state-label">{meta.label}</span>
                {!panelOpen && liveVizEnabled && audioActive && (
                  <span className={`vp-floating-orb-mini-bars ${ttsActive ? 'is-tts' : 'is-mic'}`} aria-hidden="true">
                    {miniBars.map((val, idx) => (
                      <span
                        key={idx}
                        className="vp-floating-orb-mini-bar"
                        style={{ transform: `scaleY(${val.toFixed(3)})` }}
                      />
                    ))}
                  </span>
                )}
              </span>
              <span className={`vp-floating-orb-mic-inline ${micActive ? 'is-live' : ttsActive ? 'is-tts' : ''}`}>
                <span className="vp-floating-orb-mic-dot" aria-hidden="true" />
                {micActive ? <Mic size={11} aria-hidden="true" /> : ttsActive ? <Volume2 size={11} aria-hidden="true" /> : <MicOff size={11} aria-hidden="true" />}
                <span className="vp-floating-orb-mic-text">{meta.micHint}</span>
              </span>
            </span>

            <span className="vp-floating-orb-grip" aria-hidden="true">
              <GripHorizontal size={12} />
            </span>

            <span className="vp-floating-orb-chevron" aria-hidden="true">
              {panelOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
            </span>
          </button>
        </div>

        {panelOpen && (
          <div className="vp-floating-orb-panel" data-testid="floating-voice-orb-panel">
            <div className="vp-floating-orb-panel-header">
              <span className={`vp-floating-orb-badge vp-floating-orb-badge--${effectiveVisualClass}`}>
                {meta.label}
              </span>
              <span className={`vp-floating-orb-mic ${micActive ? 'is-live' : ttsActive ? 'is-tts' : ''}`}>
                {micActive ? <Mic size={12} /> : ttsActive ? <Volume2 size={12} /> : <MicOff size={12} />}
                <span>{activityLabel}</span>
              </span>
            </div>

            <p className="vp-floating-orb-panel-detail">
              {visualState === 'error' && status?.last_error ? status.last_error : meta.detail}
            </p>

            <div
              className={`vp-floating-orb-waveform ${audioActive && liveVizEnabled ? 'is-active' : ''} ${ttsActive ? 'is-tts' : micActive ? 'is-mic' : ''}`}
              aria-label="Live voice waveform"
              data-testid="floating-orb-waveform"
            >
              {waveformBars.map((bar, idx) => (
                <span
                  key={idx}
                  className="vp-floating-orb-wave-bar"
                  style={{ transform: `scaleY(${bar.toFixed(3)})` }}
                />
              ))}
            </div>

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
                  data-no-drag="true"
                  className={`vp-floating-orb-corner-btn ${activeCorner === key ? 'is-selected' : ''}`}
                  onClick={() => handleCornerChange(key)}
                >
                  {short}
                </button>
              ))}
            </div>

            <div className="vp-floating-orb-util-row">
              <button
                type="button"
                data-no-drag="true"
                className={`vp-floating-orb-util-btn ${snapEnabled ? 'is-active' : ''}`}
                onClick={handleToggleSnap}
                title="Toggle snapping to nearest screen edge after dragging"
                data-testid="floating-orb-snap-toggle"
              >
                <Magnet size={11} />
                <span>{snapEnabled ? 'Snap: On' : 'Snap: Off'}</span>
              </button>
              <button
                type="button"
                data-no-drag="true"
                className="vp-floating-orb-util-btn"
                onClick={handleResetPosition}
                title="Reset orb to primary monitor bottom-right"
                data-testid="floating-orb-reset-position"
              >
                <RotateCcw size={11} />
                <span>Reset Pos</span>
              </button>
            </div>

            <div className="vp-floating-orb-panel-actions">
              {isActive && (
                <button
                  type="button"
                  data-no-drag="true"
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
                data-no-drag="true"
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
