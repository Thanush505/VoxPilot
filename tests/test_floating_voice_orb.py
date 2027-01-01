"""Tests for the Global Floating Voice Orb, shortcut sync, states, and multi-monitor placement."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from backend.automation.emergency_stop import get_shared_emergency_stop_manager
from backend.desktop.floating_orb import (
    FloatingOrbController,
    MonitorWorkArea,
    ORB_BACKGROUND_COLOR,
    ORB_COLLAPSED_SIZE,
    ORB_EXPANDED_SIZE,
    _hex_to_colorref,
    apply_no_activate_topmost_style,
    apply_orb_window_bounds,
    apply_rounded_window_shape,
    apply_window_opacity,
    clamp_rect_to_monitors,
    compute_eased_positions,
    compute_edge_snap_position,
    compute_orb_position,
    compute_orb_window_rect,
    scale_logical_size,
    show_window_no_activate,
)
from backend.desktop.shell import DesktopShellController
from backend.voice.audio_recorder import AudioRecorderError
from backend.voice.voice_service import (
    PHASE_ERROR,
    PHASE_EXECUTING,
    PHASE_IDLE,
    PHASE_LISTENING,
    PHASE_PLANNING,
    PHASE_PROCESSING,
    PHASE_SPEAKING,
    PHASE_STARTING,
    VoiceService,
    VoiceSettingsManager,
)


def _make_voice_service(tmp_path: Path, pipeline_mock: MagicMock) -> VoiceService:
    settings_mgr = VoiceSettingsManager(config_path=tmp_path / "voice_settings.json")
    return VoiceService(
        settings_manager=settings_mgr,
        pipeline=pipeline_mock,
        register_hotkey_on_init=False,
    )


class TestMultiMonitorAndPositioning:
    """Verify screen-corner and custom multi-monitor orb coordinate clamping."""

    def test_single_monitor_corners(self):
        mons = [MonitorWorkArea(index=0, left=0, top=0, right=1920, bottom=1040, is_primary=True)]
        w, h = ORB_COLLAPSED_SIZE
        assert compute_orb_position("top_left", w, h, monitors=mons) == (20, 20)
        assert compute_orb_position("top_right", w, h, monitors=mons) == (1920 - w - 20, 20)
        assert compute_orb_position("bottom_left", w, h, monitors=mons) == (20, 1040 - h - 20)
        assert compute_orb_position("bottom_right", w, h, monitors=mons) == (1920 - w - 20, 1040 - h - 20)

    def test_multi_monitor_negative_left_and_clamping(self):
        mons = [
            MonitorWorkArea(index=0, left=0, top=0, right=1920, bottom=1040, is_primary=True),
            MonitorWorkArea(index=1, left=-1920, top=0, right=0, bottom=1080, is_primary=False),
        ]
        w, h = ORB_COLLAPSED_SIZE
        x, y = compute_orb_position("custom", w, h, custom_x=-500, custom_y=200, monitors=mons)
        assert -1920 <= x <= -w
        assert y == 200

        # Out-of-bounds custom coordinate clamps cleanly inside nearest monitor
        cx, cy = compute_orb_position("custom", w, h, custom_x=9999, custom_y=9999, monitors=mons)
        assert cx == 1920 - w
        assert cy == 1040 - h


class TestFloatingOrbWindowController:
    """Verify always-on-top, no-focus, single-instance, and hide-without-stopping behavior."""

    def test_no_duplicate_orb_windows_and_frameless_topmost_flags(self):
        controller = FloatingOrbController()
        mock_webview = MagicMock()
        mock_win = MagicMock()
        mock_webview.create_window.return_value = mock_win

        win1 = controller.create_orb_window(mock_webview, "<html></html>", {"floating_orb_corner": "bottom_right"})
        win2 = controller.create_orb_window(mock_webview, "<html></html>", {"floating_orb_corner": "top_left"})

        assert win1 is mock_win
        assert win2 is mock_win
        assert mock_webview.create_window.call_count == 1

        kwargs = mock_webview.create_window.call_args.kwargs
        assert kwargs["frameless"] is True
        assert kwargs["on_top"] is True
        assert kwargs["transparent"] is False
        assert kwargs["shadow"] is True
        assert kwargs["focus"] is False
        assert kwargs["hidden"] is True
        assert kwargs["background_color"] == ORB_BACKGROUND_COLOR

        # Attaching another window is rejected while active
        assert controller.attach_window(MagicMock()) is False

    def test_win32_no_activate_style_and_show(self):
        if not hasattr(apply_no_activate_topmost_style, "__call__"):
            pytest.skip("Win32 helper unavailable")
        fake_user32 = MagicMock()
        fake_user32.GetWindowLongW.return_value = 0
        with patch("ctypes.windll", create=True) as mock_windll:
            mock_windll.user32 = fake_user32
            assert apply_no_activate_topmost_style(12345) is True
            assert show_window_no_activate(12345) is True
            assert fake_user32.SetWindowLongW.called
            assert fake_user32.ShowWindow.call_args[0] == (12345, 4)  # SW_SHOWNOACTIVATE

    def test_orb_hidden_while_voice_mode_remains_active(self, tmp_path):
        pipeline = MagicMock()
        pipeline.recorder = MagicMock()
        pipeline.tts = MagicMock()
        pipeline.tts.model_path = Path("en_US-lessac-medium.onnx")
        pipeline.current_conversation_id = "conv_orb"
        gate = threading.Event()

        def _listen(stop_event=None, on_capture_active=None):
            if on_capture_active:
                on_capture_active()
            gate.wait(timeout=2.0)
            return []

        pipeline.listen.side_effect = _listen

        svc = _make_voice_service(tmp_path, pipeline)
        orb = FloatingOrbController()
        mock_win = MagicMock()
        orb.attach_window(mock_win)
        svc.register_orb_listener(orb.sync_state)

        try:
            svc.start_voice_mode(source="hotkey:Ctrl+Shift+V")
            time.sleep(0.15)
            assert svc.is_active is True
            assert orb.is_visible is True

            # Hiding the orb must NOT stop voice mode
            svc.update_config({"floating_orb_visible": False})
            assert orb.is_visible is False
            assert svc.is_active is True
            assert mock_win.hide.called

            # Restoring orb shows it again
            svc.update_config({"floating_orb_visible": True})
            assert orb.is_visible is True
            assert svc.is_active is True
        finally:
            gate.set()
            svc.stop_voice_mode(reason="test cleanup")

    def test_panel_expand_resizes_window(self):
        orb = FloatingOrbController()
        win = MagicMock()
        orb.attach_window(win)
        with patch("backend.desktop.floating_orb.find_orb_window_hwnd", return_value=None):
            orb.sync_state("listening", True, {"floating_orb_enabled": True, "floating_orb_visible": True})
            orb.set_panel_expanded(True, {"floating_orb_corner": "bottom_right"})
            win.resize.assert_called_with(*ORB_EXPANDED_SIZE)
            orb.set_panel_expanded(False, {"floating_orb_corner": "bottom_right"})
            win.resize.assert_called_with(*ORB_COLLAPSED_SIZE)

    def test_panel_expand_uses_atomic_physical_bounds_when_hwnd_present(self):
        orb = FloatingOrbController()
        win = MagicMock()
        orb.attach_window(win)
        mon_150 = [MonitorWorkArea(index=0, left=0, top=0, right=2560, bottom=1392, is_primary=True, dpi=144)]
        with (
            patch("backend.desktop.floating_orb.find_orb_window_hwnd", return_value=77777),
            patch("backend.desktop.floating_orb.get_display_monitors", return_value=mon_150),
            patch("backend.desktop.floating_orb.apply_orb_window_bounds") as mock_bounds,
            patch("backend.desktop.floating_orb.apply_rounded_window_shape") as mock_shape,
        ):
            orb.sync_state("listening", True, {"floating_orb_enabled": True, "floating_orb_visible": True})
            exp_x, exp_y, exp_w, exp_h, _ = compute_orb_window_rect(
                "bottom_right", ORB_COLLAPSED_SIZE[0], ORB_COLLAPSED_SIZE[1], monitors=mon_150
            )
            mock_bounds.assert_called_with(77777, exp_x, exp_y, exp_w, exp_h, show=False)
            assert mock_shape.called

            orb.set_panel_expanded(True, {"floating_orb_corner": "bottom_right"})
            ex2, ey2, ew2, eh2, _ = compute_orb_window_rect(
                "bottom_right", ORB_EXPANDED_SIZE[0], ORB_EXPANDED_SIZE[1], monitors=mon_150
            )
            assert (ew2, eh2) == scale_logical_size(ORB_EXPANDED_SIZE, 1.5)
            mock_bounds.assert_called_with(77777, ex2, ey2, ew2, eh2, show=False)

    def test_always_on_display_enabled_vs_disabled_in_idle_and_listening(self):
        orb = FloatingOrbController()
        win = MagicMock()
        orb.attach_window(win)

        # Always-on Display disabled + voice inactive -> orb hidden
        orb.sync_state(
            "idle",
            False,
            {"floating_orb_enabled": True, "floating_orb_visible": True, "floating_orb_show_when_idle": False},
        )
        assert orb.is_visible is False

        # Always-on Display enabled + voice inactive -> orb visible
        orb.sync_state(
            "idle",
            False,
            {"floating_orb_enabled": True, "floating_orb_visible": True, "floating_orb_show_when_idle": True},
        )
        assert orb.is_visible is True

        # Always-on Display disabled + voice listening -> orb visible
        orb.sync_state(
            "listening",
            True,
            {"floating_orb_enabled": True, "floating_orb_visible": True, "floating_orb_show_when_idle": False},
        )
        assert orb.is_visible is True

    def test_win32_rounded_window_shape_applies_dwm_and_region(self):
        fake_user32 = MagicMock()
        fake_gdi32 = MagicMock()
        fake_dwmapi = MagicMock()
        with patch("ctypes.windll", create=True) as mock_windll:
            mock_windll.user32 = fake_user32
            mock_windll.gdi32 = fake_gdi32
            mock_windll.dwmapi = fake_dwmapi
            w, h = ORB_COLLAPSED_SIZE
            assert apply_rounded_window_shape(12345, w, h, border_color_hex="#10B981") is True
            # Legacy GDI region must be cleared (None) rather than replaced by CreateRoundRectRgn
            assert not fake_gdi32.CreateRoundRectRgn.called
            fake_user32.SetWindowRgn.assert_called_once_with(12345, None, True)
            dwm_attrs = {call.args[1]: call.args[2]._obj.value for call in fake_dwmapi.DwmSetWindowAttribute.call_args_list}
            assert dwm_attrs[2] == 2  # DWMWA_NCRENDERING_POLICY = DWMNCRP_ENABLED
            assert dwm_attrs[20] == 1  # DWMWA_USE_IMMERSIVE_DARK_MODE = 1
            assert dwm_attrs[33] == 2  # DWMWA_WINDOW_CORNER_PREFERENCE = DWMWCP_ROUND
            assert dwm_attrs[34] == _hex_to_colorref("#10B981")  # DWMWA_BORDER_COLOR
            assert dwm_attrs[35] == _hex_to_colorref(ORB_BACKGROUND_COLOR)  # DWMWA_CAPTION_COLOR
            assert dwm_attrs[38] == 1  # DWMWA_SYSTEMBACKDROP_TYPE = DWMSBT_NONE

    def test_hex_to_colorref_and_atomic_bounds(self):
        assert _hex_to_colorref("#0D1321") == 0x0021130D
        assert _hex_to_colorref("#10B981") == 0x0081B910

        fake_user32 = MagicMock()
        fake_user32.GetWindowLongW.return_value = 0
        fake_user32.SetWindowPos.return_value = True
        with patch("ctypes.windll", create=True) as mock_windll:
            mock_windll.user32 = fake_user32
            assert apply_orb_window_bounds(4242, 100, 200, 342, 90, show=False) is True
            call_args = fake_user32.SetWindowPos.call_args_list[-1].args
            assert call_args[0] == 4242
            assert getattr(call_args[1], "value", call_args[1]) in (-1, 0xFFFFFFFFFFFFFFFF, 0xFFFFFFFF)
            assert call_args[2:6] == (100, 200, 342, 90)
            assert call_args[6] & 0x0010  # SWP_NOACTIVATE
            assert not (call_args[6] & 0x0040)  # no SWP_SHOWWINDOW

            assert apply_orb_window_bounds(4242, 100, 200, 342, 90, show=True) is True
            show_args = fake_user32.SetWindowPos.call_args_list[-1].args
            assert show_args[6] & 0x0010  # SWP_NOACTIVATE
            assert show_args[6] & 0x0040  # SWP_SHOWWINDOW

    def test_compact_and_expanded_fit_across_resolutions_and_dpi(self):
        assert ORB_COLLAPSED_SIZE == (228, 60)
        assert ORB_EXPANDED_SIZE == (320, 356)
        for dpi in (96, 120, 144, 192):  # 100%, 125%, 150%, 200%
            for width, height in ((1280, 720), (1920, 1040), (2560, 1392), (3840, 2120)):
                mons = [
                    MonitorWorkArea(index=0, left=0, top=0, right=width, bottom=height, is_primary=True, dpi=dpi),
                    MonitorWorkArea(index=1, left=-1920, top=0, right=0, bottom=1040, is_primary=False, dpi=120),
                    MonitorWorkArea(index=2, left=width, top=120, right=width + 1920, bottom=1200, is_primary=False, dpi=96),
                ]
                for mon_idx, mon in enumerate(mons):
                    for w, h in (ORB_COLLAPSED_SIZE, ORB_EXPANDED_SIZE):
                        for corner in ("top_left", "top_right", "bottom_left", "bottom_right"):
                            x, y, phys_w, phys_h, resolved = compute_orb_window_rect(
                                corner, w, h, monitors=mons, monitor_index=mon_idx
                            )
                            assert resolved is mon
                            assert (phys_w, phys_h) == scale_logical_size((w, h), mon.scale)
                            assert mon.left <= x <= mon.right - phys_w
                            assert mon.top <= y <= mon.bottom - phys_h


class TestVoiceShortcutAndStateSync:
    """Verify hotkey toggle, starting->listening stream confirmation, errors, and shutdown."""

    def test_first_and_second_shortcut_press_and_starting_to_listening(self, tmp_path):
        pipeline = MagicMock()
        pipeline.recorder = MagicMock()
        pipeline.tts = MagicMock()
        pipeline.tts.model_path = Path("en_US-lessac-medium.onnx")
        pipeline.current_conversation_id = "conv_1"

        capture_gate = threading.Event()
        release_listen = threading.Event()
        observed_phases: list[tuple[str, bool]] = []

        def _listen(stop_event=None, on_capture_active=None):
            # Stay in 'starting' until capture_gate is released
            capture_gate.wait(timeout=2.0)
            if on_capture_active:
                on_capture_active()
            release_listen.wait(timeout=2.0)
            return []

        pipeline.listen.side_effect = _listen

        svc = _make_voice_service(tmp_path, pipeline)
        orb = FloatingOrbController()
        orb.attach_window(MagicMock())

        def _record(phase, is_active, settings):
            observed_phases.append((phase, is_active))
            orb.sync_state(phase, is_active, settings)

        svc.register_orb_listener(_record)

        try:
            # First press -> Starting immediately, NOT Listening until mic stream opens
            svc._on_global_hotkey_pressed("Ctrl+Shift+V")
            assert svc.is_active is True
            assert svc.phase == PHASE_STARTING
            assert orb.is_visible is True

            # Confirm mic capture active -> transitions to Listening
            capture_gate.set()
            deadline = time.time() + 2.0
            while svc.phase != PHASE_LISTENING and time.time() < deadline:
                time.sleep(0.02)
            assert svc.phase == PHASE_LISTENING

            # Second press -> toggles voice mode off and hides orb
            release_listen.set()
            svc._on_global_hotkey_pressed("Ctrl+Shift+V")
            assert svc.is_active is False
            assert svc.phase == PHASE_IDLE
            assert orb.is_visible is False
            assert (PHASE_STARTING, True) in observed_phases
            assert (PHASE_LISTENING, True) in observed_phases
            assert (PHASE_IDLE, False) in observed_phases
        finally:
            capture_gate.set()
            release_listen.set()
            svc.stop_voice_mode(reason="cleanup")

    def test_microphone_initialization_failure_sets_error_not_listening(self, tmp_path):
        pipeline = MagicMock()
        pipeline.recorder = MagicMock()
        pipeline.recorder.resolve_device.side_effect = AudioRecorderError("No microphone found")
        pipeline.tts = MagicMock()
        pipeline.tts.model_path = Path("en_US-lessac-medium.onnx")

        svc = _make_voice_service(tmp_path, pipeline)
        orb = FloatingOrbController()
        orb.attach_window(MagicMock())
        svc.register_orb_listener(orb.sync_state)

        status = svc.start_voice_mode(source="hotkey:Ctrl+Shift+V")
        assert status["is_active"] is False
        assert status["phase"] == PHASE_ERROR
        assert orb.is_visible is True  # Error state surfaces clearly to user

    def test_duplicate_worker_prevention(self, tmp_path):
        pipeline = MagicMock()
        pipeline.recorder = MagicMock()
        pipeline.tts = MagicMock()
        pipeline.tts.model_path = Path("en_US-lessac-medium.onnx")
        gate = threading.Event()
        pipeline.listen.side_effect = lambda stop_event=None, on_capture_active=None: (
            on_capture_active() if on_capture_active else None,
            gate.wait(timeout=2.0),
            [],
        )[-1]

        svc = _make_voice_service(tmp_path, pipeline)
        try:
            svc.start_voice_mode(source="hotkey:Ctrl+Shift+V")
            worker_1 = svc._worker_thread
            svc.start_voice_mode(source="hotkey:Ctrl+Shift+V")
            worker_2 = svc._worker_thread
            assert worker_1 is worker_2
        finally:
            gate.set()
            svc.stop_voice_mode(reason="cleanup")

    def test_emergency_stop_halts_voice_and_updates_orb(self, tmp_path):
        pipeline = MagicMock()
        pipeline.recorder = MagicMock()
        pipeline.tts = MagicMock()
        pipeline.tts.model_path = Path("en_US-lessac-medium.onnx")
        gate = threading.Event()
        pipeline.listen.side_effect = lambda stop_event=None, on_capture_active=None: (
            on_capture_active() if on_capture_active else None,
            gate.wait(timeout=2.0),
            [],
        )[-1]

        em = get_shared_emergency_stop_manager()
        if em.is_emergency_stop_active():
            em.reset_emergency_stop()

        svc = _make_voice_service(tmp_path, pipeline)
        orb = FloatingOrbController()
        orb.attach_window(MagicMock())
        svc.register_orb_listener(orb.sync_state)

        try:
            svc.start_voice_mode(source="hotkey:Ctrl+Shift+V")
            time.sleep(0.1)
            assert svc.is_active is True

            em.trigger_emergency_stop(reason="Test Ctrl+Alt+Escape", source="hotkey")
            gate.set()
            time.sleep(0.1)
            assert svc.is_active is False
            assert orb.is_visible is False
        finally:
            gate.set()
            if em.is_emergency_stop_active():
                em.reset_emergency_stop()
            svc.stop_voice_mode(reason="cleanup")

    def test_all_orb_state_transitions_and_shutdown_cleanup(self, tmp_path):
        pipeline = MagicMock()
        pipeline.recorder = MagicMock()
        pipeline.tts = MagicMock()
        pipeline.tts.model_path = Path("en_US-lessac-medium.onnx")

        svc = _make_voice_service(tmp_path, pipeline)
        svc._is_active = True
        for phase in (PHASE_STARTING, PHASE_LISTENING, PHASE_PROCESSING, PHASE_PLANNING, PHASE_EXECUTING, PHASE_SPEAKING, PHASE_ERROR):
            svc.set_phase(phase)
            assert svc.phase == phase

        # DesktopShellController.stop() destroys orb & VoiceService.shutdown() stops hotkey listener
        desktop = DesktopShellController(port=8765)
        mock_orb_win = MagicMock()
        desktop.orb_controller.attach_window(mock_orb_win)
        desktop.stop()
        assert mock_orb_win.destroy.called
        assert not desktop.orb_controller.has_window

        with patch.object(svc.hotkey_listener, "stop") as mock_stop_hk:
            svc.shutdown()
            assert mock_stop_hk.called


class TestDraggingSnappingOpacityAndPersistence:
    """Verify free dragging, negative/disconnected monitor recovery, edge snapping, opacity, and new settings."""

    def test_negative_above_and_disconnected_monitor_recovery(self):
        # Secondary monitor positioned above primary monitor (negative Y)
        mons_dual = [
            MonitorWorkArea(index=0, left=0, top=0, right=1920, bottom=1040, is_primary=True, dpi=96),
            MonitorWorkArea(index=1, left=-1920, top=-1080, right=0, bottom=0, is_primary=False, dpi=96),
        ]
        w, h = ORB_COLLAPSED_SIZE
        cx, cy, mon, recovered = clamp_rect_to_monitors(-1200, -500, w, h, monitors=mons_dual)
        assert recovered is False
        assert mon.index == 1
        assert cx == -1200 and cy == -500

        # Simulate disconnecting secondary monitor -> recovers cleanly onto primary monitor work area
        mons_single = [mons_dual[0]]
        rx, ry, rmon, was_rec = clamp_rect_to_monitors(-1200, -500, w, h, monitors=mons_single)
        assert was_rec is True
        assert rmon.is_primary is True
        assert 20 <= rx <= 1920 - w - 20
        assert 20 <= ry <= 1040 - h - 20

    def test_edge_snapping_and_eased_animation_positions(self):
        mon = MonitorWorkArea(index=0, left=0, top=0, right=1920, bottom=1040, is_primary=True, dpi=96)
        w, h = ORB_COLLAPSED_SIZE
        # Near left edge
        assert compute_edge_snap_position(100, 400, w, h, mon, margin=20) == (20, 400)
        # Near right edge
        assert compute_edge_snap_position(1650, 400, w, h, mon, margin=20) == (1920 - w - 20, 400)
        # Near top edge
        assert compute_edge_snap_position(900, 45, w, h, mon, margin=20) == (900, 20)
        # Near bottom edge
        assert compute_edge_snap_position(900, 950, w, h, mon, margin=20) == (900, 1040 - h - 20)

        steps = compute_eased_positions((100, 400), (20, 400), steps=10)
        assert len(steps) == 10
        assert steps[-1] == (20, 400)
        assert compute_eased_positions((100, 400), (20, 400), steps=1) == [(20, 400)]

    def test_apply_window_opacity_uses_layered_alpha_not_colorkey(self):
        fake_user32 = MagicMock()
        fake_user32.GetWindowLongW.return_value = 0
        fake_user32.SetLayeredWindowAttributes.return_value = True
        with patch("ctypes.windll", create=True) as mock_windll:
            mock_windll.user32 = fake_user32
            assert apply_window_opacity(9876, 0.80) is True
            ex_style = fake_user32.SetWindowLongW.call_args.args[2]
            assert ex_style & 0x00080000  # WS_EX_LAYERED
            assert ex_style & 0x08000000  # WS_EX_NOACTIVATE
            assert ex_style & 0x00000080  # WS_EX_TOOLWINDOW
            assert ex_style & 0x00000008  # WS_EX_TOPMOST
            call_args = fake_user32.SetLayeredWindowAttributes.call_args.args
            assert call_args[0] == 9876
            assert call_args[2] == int(round(0.80 * 255))
            assert call_args[3] == 0x02  # LWA_ALPHA only (no LWA_COLORKEY!)

    def test_drag_lifecycle_commits_position_and_respects_snap(self):
        orb = FloatingOrbController()
        orb.attach_window(MagicMock())
        committed = []
        orb.set_position_commit_callback(lambda x, y, c: committed.append((x, y, c)))
        mons = [MonitorWorkArea(index=0, left=0, top=0, right=1920, bottom=1040, is_primary=True, dpi=96)]

        with (
            patch("backend.desktop.floating_orb.find_orb_window_hwnd", return_value=55555),
            patch("backend.desktop.floating_orb.get_win32_cursor_pos", return_value=(520, 320)),
            patch("backend.desktop.floating_orb.get_win32_window_rect", return_value=(500, 300, 728, 360)),
            patch("backend.desktop.floating_orb.is_win32_lbutton_down", return_value=False),
            patch("backend.desktop.floating_orb.get_display_monitors", return_value=mons),
            patch("backend.desktop.floating_orb.apply_no_activate_topmost_style"),
            patch.object(orb, "_move_hwnd_no_activate"),
        ):
            start = orb.begin_drag({"floating_orb_snap_to_edge": True, "floating_orb_animations": False})
            assert start["dragging"] is True
            assert orb._drag_anchor_offset == (20, 20)  # Zero jump grab offset

            moved = orb.move_drag(120, 400)
            assert moved["x"] == 120 and moved["y"] == 400

            done = orb.end_drag({"floating_orb_snap_to_edge": True, "floating_orb_animations": False}, x=120, y=400)
            assert done["snapped"] is True
            assert done["x"] == 20 and done["y"] == 400
            assert done["corner"] == "custom"
            assert committed[-1] == (20, 400, "custom")

    def test_new_orb_settings_persist_across_restart(self, tmp_path: Path):
        cfg_file = tmp_path / "voice_settings.json"
        mgr1 = VoiceSettingsManager(config_path=cfg_file)
        mgr1.save({
            "floating_orb_snap_to_edge": True,
            "floating_orb_opacity": 0.82,
            "floating_orb_default_mode": "expanded",
            "floating_orb_dynamic_enabled": False,
            "floating_orb_live_visualization": False,
            "floating_orb_animation_intensity": "expressive",
            "floating_orb_respect_reduced_motion": False,
            "floating_orb_corner": "custom",
            "floating_orb_x": -400,
            "floating_orb_y": 150,
        })

        mgr2 = VoiceSettingsManager(config_path=cfg_file)
        s = mgr2.get_settings()
        assert s["floating_orb_snap_to_edge"] is True
        assert s["floating_orb_opacity"] == 0.82
        assert s["floating_orb_default_mode"] == "expanded"
        assert s["floating_orb_dynamic_enabled"] is False
        assert s["floating_orb_live_visualization"] is False
        assert s["floating_orb_animation_intensity"] == "expressive"
        assert s["floating_orb_respect_reduced_motion"] is False
        assert s["floating_orb_corner"] == "custom"
        assert s["floating_orb_x"] == -400
        assert s["floating_orb_y"] == 150

        # Invalid opacity clamps cleanly; invalid mode/intensity raises ValueError
        mgr2.save({"floating_orb_opacity": 0.1})
        assert mgr2.get_settings()["floating_orb_opacity"] == 0.55
        with pytest.raises(ValueError):
            mgr2.save({"floating_orb_default_mode": "huge"})
        with pytest.raises(ValueError):
            mgr2.save({"floating_orb_animation_intensity": "turbo"})

    def test_real_tts_telemetry_computation_and_inactive_zero_reset(self):
        import numpy as np
        from backend.voice.voice_pipeline import VoicePipeline

        pipe = object.__new__(VoicePipeline)
        pipe._tts_lock = threading.Lock()
        pipe._is_speaking = False
        pipe._tts_audio = None
        pipe._tts_sample_rate = 22050
        pipe._tts_started_monotonic = 0.0

        # Inactive TTS must report all zeros
        idle_tel = pipe.get_tts_telemetry()
        assert idle_tel["rms_level"] == 0.0
        assert idle_tel["is_speech"] is False
        assert all(v == 0.0 for v in idle_tel["bands"])

        # Active sine waveform produces real non-zero RMS and FFT bands
        t = np.linspace(0, 0.5, 11025, endpoint=False, dtype=np.float32)
        tone = 0.35 * np.sin(2.0 * np.pi * 440.0 * t)
        with pipe._tts_lock:
            pipe._tts_audio = tone
            pipe._tts_sample_rate = 22050
            pipe._tts_started_monotonic = time.monotonic()
            pipe._is_speaking = True
        active_tel = pipe.get_tts_telemetry()
        assert active_tel["rms_level"] > 0.1
        assert active_tel["is_speech"] is True
        assert max(active_tel["bands"]) > 0.1

        # stop_speaking resets telemetry immediately
        with patch("backend.voice.voice_pipeline.sd.stop"):
            pipe.stop_speaking()
        stopped_tel = pipe.get_tts_telemetry()
        assert pipe.is_speaking is False
        assert stopped_tel["rms_level"] == 0.0
        assert all(v == 0.0 for v in stopped_tel["bands"])

    def test_orb_drag_and_reset_fastapi_endpoints(self, tmp_path: Path):
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.desktop.shell import get_shared_desktop_controller, set_shared_desktop_controller

        pipeline = MagicMock()
        pipeline.recorder = MagicMock()
        pipeline.tts = MagicMock()
        pipeline.tts.model_path = Path("en_US-lessac-medium.onnx")
        svc = _make_voice_service(tmp_path, pipeline)

        desktop = DesktopShellController(port=8765)
        desktop.orb_controller.attach_window(MagicMock())
        prev_desktop = get_shared_desktop_controller()
        set_shared_desktop_controller(desktop)
        try:
            with (
                patch("backend.api.agent.get_shared_voice_service", return_value=svc),
                patch("backend.desktop.floating_orb.find_orb_window_hwnd", return_value=None),
                patch("backend.desktop.floating_orb.get_display_monitors", return_value=[
                    MonitorWorkArea(index=0, left=0, top=0, right=1920, bottom=1040, is_primary=True, dpi=96)
                ]),
            ):
                client = TestClient(app)
                auth_headers = {"X-VoxPilot-Desktop-Token": desktop.session_token}
                s_res = client.post("/agent/voice/orb/drag/start", headers=auth_headers)
                assert s_res.status_code == 200
                assert s_res.json()["dragging"] is True

                m_res = client.post("/agent/voice/orb/drag/move", json={"x": 420, "y": 260}, headers=auth_headers)
                assert m_res.status_code == 200
                assert m_res.json()["x"] == 420 and m_res.json()["y"] == 260

                e_res = client.post("/agent/voice/orb/drag/end", json={"x": 420, "y": 260}, headers=auth_headers)
                assert e_res.status_code == 200
                assert e_res.json()["corner"] == "custom"
                assert svc.settings_manager.get_settings()["floating_orb_x"] == 420

                p_res = client.post("/agent/voice/orb/panel", json={"expanded": True, "persist": True}, headers=auth_headers)
                assert p_res.status_code == 200
                assert svc.settings_manager.get_settings()["floating_orb_default_mode"] == "expanded"

                r_res = client.post("/agent/voice/orb/reset-position", headers=auth_headers)
                assert r_res.status_code == 200
                assert r_res.json()["settings"]["floating_orb_corner"] == "bottom_right"
                assert r_res.json()["settings"]["floating_orb_x"] is None
        finally:
            set_shared_desktop_controller(prev_desktop)
            desktop.stop()
