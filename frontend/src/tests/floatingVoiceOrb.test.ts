import { describe, expect, it, vi, beforeEach } from 'vitest';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import FloatingVoiceOrb, { normalizeOrbState } from '../components/voice/FloatingVoiceOrb';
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
  });
});
