import { describe, expect, it, vi, beforeEach } from 'vitest';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import FloatingVoiceOrb, {
  DRAG_THRESHOLD_PX,
  computeWaveformBars,
  isDragExceeded,
  normalizeOrbState,
} from '../components/voice/FloatingVoiceOrb';
import apiClient from '../api/client';

describe('FloatingVoiceOrb & API Client Integration', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders FloatingVoiceOrb compact pill markup cleanly with idle state and readable mic status', () => {
    const html = renderToStaticMarkup(React.createElement(FloatingVoiceOrb));
    expect(html).toContain('data-testid="floating-voice-orb"');
    expect(html).toContain('data-orb-state="idle"');
    expect(html).toContain('data-testid="floating-voice-orb-button"');
    expect(html).toContain('vp-floating-orb-surface');
    expect(html).toContain('vp-floating-orb-avatar');
    expect(html).toContain('vp-floating-orb-readout');
    expect(html).toContain('vp-floating-orb-mic-dot');
    expect(html).toContain('vp-floating-orb-mic-text');
    expect(html).toContain('vp-floating-orb-chevron');
    expect(html).toContain('Idle');
    expect(html).toContain('Mic Inactive');
  });

  it('normalizes voice phases accurately into orb visual states', () => {
    expect(normalizeOrbState('idle')).toBe('idle');
    expect(normalizeOrbState('starting')).toBe('starting');
    expect(normalizeOrbState('listening')).toBe('listening');
    expect(normalizeOrbState('processing')).toBe('processing');
    expect(normalizeOrbState('planning')).toBe('planning');
    expect(normalizeOrbState('executing')).toBe('executing');
    expect(normalizeOrbState('speaking')).toBe('speaking');
    expect(normalizeOrbState('error')).toBe('error');
    expect(normalizeOrbState('unknown_phase')).toBe('idle');
    expect(normalizeOrbState(undefined)).toBe('idle');
  });

  it('exposes orb show, hide, panel, and position API client methods', async () => {
    const reqSpy = vi
      .spyOn(apiClient as unknown as { request: (...args: unknown[]) => Promise<unknown> }, 'request')
      .mockResolvedValue({ ok: true, status: 200, data: {}, error: null });

    await apiClient.showFloatingOrb();
    expect(reqSpy).toHaveBeenCalledWith('/agent/voice/orb/show', { method: 'POST' }, 8000);

    await apiClient.hideFloatingOrb();
    expect(reqSpy).toHaveBeenCalledWith('/agent/voice/orb/hide', { method: 'POST' }, 8000);

    await apiClient.setFloatingOrbPanel(true);
    expect(reqSpy).toHaveBeenCalledWith(
      '/agent/voice/orb/panel',
      { method: 'POST', body: JSON.stringify({ expanded: true }) },
      5000
    );

    await apiClient.updateFloatingOrbPosition({ corner: 'top_left' });
    expect(reqSpy).toHaveBeenCalledWith(
      '/agent/voice/orb/position',
      { method: 'POST', body: JSON.stringify({ corner: 'top_left' }) },
      8000
    );

    await apiClient.startFloatingOrbDrag();
    expect(reqSpy).toHaveBeenCalledWith('/agent/voice/orb/drag/start', { method: 'POST' }, 5000);

    await apiClient.moveFloatingOrbDrag(320, 180);
    expect(reqSpy).toHaveBeenCalledWith(
      '/agent/voice/orb/drag/move',
      { method: 'POST', body: JSON.stringify({ x: 320, y: 180 }) },
      5000
    );

    await apiClient.endFloatingOrbDrag({ x: 320, y: 180 });
    expect(reqSpy).toHaveBeenCalledWith(
      '/agent/voice/orb/drag/end',
      { method: 'POST', body: JSON.stringify({ x: 320, y: 180 }) },
      8000
    );

    await apiClient.resetFloatingOrbPosition();
    expect(reqSpy).toHaveBeenCalledWith('/agent/voice/orb/reset-position', { method: 'POST' }, 8000);
  });

  it('distinguishes click vs drag accurately using movement threshold', () => {
    expect(DRAG_THRESHOLD_PX).toBe(6);
    expect(isDragExceeded(0, 0)).toBe(false);
    expect(isDragExceeded(3, 4)).toBe(false); // 5px < 6px -> click
    expect(isDragExceeded(6, 0)).toBe(true); // 6px >= 6px -> drag
    expect(isDragExceeded(-5, -5)).toBe(true);
  });

  it('enforces strict recording/speaking gating for dynamic orb states', () => {
    expect(normalizeOrbState('listening', { isRecording: false })).toBe('starting');
    expect(normalizeOrbState('listening', { isRecording: true })).toBe('listening');
    expect(normalizeOrbState('speaking', { isSpeaking: false })).toBe('processing');
    expect(normalizeOrbState('speaking', { isSpeaking: true })).toBe('speaking');
  });

  it('computes calm baseline and active FFT waveform bars accurately', () => {
    const idleBars = computeWaveformBars([0.8, 0.9], 0.5, false, 16);
    expect(idleBars).toHaveLength(16);
    expect(idleBars.every((b) => b === 0.08)).toBe(true);

    const silentActiveBars = computeWaveformBars([0, 0, 0, 0], 0, true, 16);
    expect(silentActiveBars.every((b) => b === 0.08)).toBe(true);

    const liveBars = computeWaveformBars([0.2, 0.6, 0.9, 0.4], 0.15, true, 16);
    expect(liveBars).toHaveLength(16);
    expect(Math.max(...liveBars)).toBeGreaterThan(0.8);
    expect(liveBars.every((b) => b >= 0.08 && b <= 1.0)).toBe(true);
  });
});
