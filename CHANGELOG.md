# VoxPilot — Changelog

All notable changes to the VoxPilot project will be documented in this file.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [0.5.6] - 2027-01-01

### Added
- **Advanced AI Provider Manager & OpenRouter Integration:** Upgraded the AI Providers & BYOK Credentials page into a 6-provider manager supporting **Local Ollama** (default), **OpenAI**, **Anthropic Claude**, **Google Gemini**, **OpenRouter** (`https://openrouter.ai/api/v1`), and **Custom OpenAI-Compatible** endpoints.
  - Live OpenRouter authentication check (`/auth/key`), cached model catalogue discovery (`/models` with pricing, context length, and capability tags), manual unlisted model ID entry, favourites, and recently used models.
  - Custom OpenAI-Compatible provider with display name, strict SSRF/URL validation (`validate_custom_provider_url` requiring HTTPS and blocking local/private/metadata IPs by default, with explicit opt-in for trusted private LAN endpoints while continuing to block link-local/metadata ranges), and DPAPI-encrypted custom HTTP headers.
- **Multiple API Keys Per Provider:** Added a per-provider DPAPI-encrypted API Key Manager (`byok:<profile>:<vendor>:<key_id>`) with automatic migration for legacy 3-part blobs, custom key names, default/active key switching, individual key validation persistence, disable/re-enable (blocking generation without silent fallback), on-demand masked ID reveal, and confirmed deletion.

### Fixed
- **Floating Voice Orb Compact Rendering, DWM Shaping & DPI Scaling:** Switched away from broken `transparent=True` / `shadow=False` PyWebView WinForms behavior and logical-pixel `CreateRoundRectRgn` clipping to native Windows 11 DWM rounded corners (`DWMWCP_ROUND`) and drop shadows (`shadow=True`, `transparent=False`, `DWMSBT_NONE`), per-monitor DPI scaling (`GetDpiForMonitor`), 64-bit-safe atomic Win32 `SetWindowPos` bounds (`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST`), PID-scoped HWND resolution, and redesigned compact (`228×60`) and expanded (`308×296`) dark-themed UI.

### Changed
- **Always-on Display & Settings UI Refinements:** Added live Always-on Display and voice-state status pills, refined toggle controls, and updated dashboard/applications page formatting.

---

## [0.5.5] - 2026-11-19

### Added
- **Global Floating Voice Orb:** Compact, frameless, always-on-top, non-focus-stealing PyWebView companion orb (`Ctrl + Shift + V`) with Win32 `WS_EX_NOACTIVATE` / `WS_EX_TOOLWINDOW` / `WS_EX_TOPMOST` support, multi-monitor work-area positioning, real-time voice states (`idle`, `starting`, `listening`, `processing`, `planning`, `executing`, `speaking`, `error`) synchronized with confirmed microphone capture, compact status popover (`Stop Voice`, `Hide Orb`, corner selector), and Settings UI preferences.
- **Natural-Language Desktop File Creation & Folder Discovery:** Shared Windows Known Folder (`SHGetKnownFolderPath`) resolution (`desktop`, `downloads`, `documents`, `pictures`, `OneDrive`-redirected folders), safe default filenames (`New Text Document.txt`, `new_file.py`, `index.html`, etc.) with non-overwriting unique naming, and verified natural-language folder discovery (`"List files in my Major Project folder."`) with disambiguation and clarification prompts.

### Changed
- **Clean Application Launch Messages:** Removed internal PIDs from user-facing launch confirmations (`"<App> launched successfully."`) while preserving PID internally for process tracking and diagnostics.
- **Agent Control Dashboard UI Polish:** Improved card alignment, hardware telemetry progress bars, Ollama runtime healthy/unreachable clarity, specialist hub responsive breakpoints, and bottom scroll padding across `1920×1080`, `1440×900`, `1280×820`, `1024×768`, and narrow desktop widths.

---

## [0.5.4] - 2026-11-16

### Release Overview
VoxPilot `v0.5.4` graduates VoxPilot from a localhost web application to a native, console-free Windows 11 desktop application packaged with Microsoft Edge WebView2, multi-provider AI orchestration (Local Ollama + OpenAI / Anthropic Claude / Google Gemini BYOK), redesigned UI/UX with audio-reactive AI Core telemetry, SQLite online backup & recovery, and a verified Inno Setup installer + GitHub updater pipeline.

### Major Features
- **Native Windows 11 Desktop Shell (Stage B):** PyWebView + Microsoft Edge WebView2 native window (`console=False` Windows GUI executable) backed by an in-process managed Uvicorn/FastAPI server, Windows Named Mutex single-instance guard, and foreground window activation.
- **Multi-Provider AI Core & BYOK Support (Phase 8D):** Preserves Local Ollama (`qwen3:4b`) as the default local-first provider and adds full OpenAI, Anthropic Claude, and Google Gemini BYOK adapters with per-profile provider selection, model discovery, and Windows DPAPI-encrypted credential storage.
- **UI/UX Redesign & AI Core Telemetry (Stage C.5):** Unified glassmorphic theme system (`dark` / `light` + accent palette), redesigned Dashboard, Agent workspace, Settings, and an interactive audio-reactive AI Core waveform visualizer.

### AI Core & Voice Improvements
- Real-time voice mode integration with microphone/focus tracking, `Ctrl + Shift + V` global voice toggle, and `Ctrl + Alt + Escape` global emergency stop.
- Improved `AudioRecorder` hardware release and `VoiceService` focus/minimize handling without duplicate hotkey registrations.

### Desktop Experience & Windows Integration (Stage C)
- Canonical Windows `AppUserModelID` (`VoxPilotTeam.VoxPilot.DesktopAgent.0.5.4`) unified across process identity, toast notifications (`HKCU\Software\Classes\AppUserModelId`), Start Menu shortcuts, and desktop shortcuts.
- Active/inactive window focus tracking integrated with notification activity suppression.

### Security & Privacy
- Per-launch cryptographic desktop session token injected directly into WebView2 DOM (`window.__VOXPILOT_DESKTOP_TOKEN__`) and stripped immediately by `client.ts`; unauthenticated HTTP requests to protected endpoints are rejected (`401`/`403`).
- Strict loopback binding (`127.0.0.1`), origin validation, DPAPI-encrypted credentials, secret log redaction, and explicit user confirmation gates for email/destructive actions and updates.

### Persistence & Recovery (Stage D)
- Strict separation between read-only application binaries (`%LOCALAPPDATA%\Programs\VoxPilot`) and writable user data (`%LOCALAPPDATA%\VoxPilot\`).
- Consistent SQLite Online Backup & Recovery (`DatabaseBackupManager`) with SHA-256 manifest verification, `PRAGMA integrity_check`, and non-destructive opt-in restore.

### Packaging, Installation & Updater Improvements (Stages E–F)
- Console-free PyInstaller standalone bundle (`dist\VoxPilot\VoxPilot.exe`) bundling WebView2, Python.NET, Piper TTS, Playwright driver, and Vite production assets.
- Per-user Inno Setup installer (`VoxPilot-Setup.exe`, `PrivilegesRequired=lowest`) preserving `%LOCALAPPDATA%\VoxPilot` across upgrades and silent/interactive uninstalls.
- Integrated `UpdateService.trigger_install()` with `DatabaseBackupManager` pre-update snapshots and graceful `DesktopShellController.request_shutdown()`.

### Bug Fixes
- Fixed updater shutdown handoff so `DesktopShellController.request_shutdown()` cleanly tears down WebView2, Uvicorn, voice hotkeys, and the single-instance mutex before external installer execution.
- Fixed Start Menu shortcut targets (`install_browser.bat`, `README.txt`) and silent-uninstall dialog guard in `installer/VoxPilot.iss`.
- Fixed `UpdateService` test thread isolation (`VoxPilotUpdateShutdown` cleanup).

### Known Limitations
- **Local Ollama Dependency:** Default local LLM agent planning requires Ollama running locally on `http://127.0.0.1:11434` with `qwen3:4b` (unless a BYOK cloud provider is configured).
- **WebView2 Runtime Requirement:** Requires Microsoft Edge WebView2 Runtime (pre-installed on Windows 11).
- **Unsigned Binaries:** `VoxPilot.exe` and `VoxPilot-Setup.exe` are currently unsigned (no Authenticode certificate installed), so Windows SmartScreen may display an "Unknown publisher" prompt on first run; verify hashes against `SHA256SUMS.txt`.

### Installation Instructions
1. Download `VoxPilot-Setup.exe` and `SHA256SUMS.txt` from the GitHub Release.
2. Verify checksum: `(Get-FileHash VoxPilot-Setup.exe -Algorithm SHA256).Hash` matches `SHA256SUMS.txt`.
3. Run `VoxPilot-Setup.exe` (installs per-user into `%LOCALAPPDATA%\Programs\VoxPilot` without Admin elevation).

---

## [Unreleased] - 2026-11-11

### Added
- In-App Software Update System (Phase 1 — Application-Side Update Functionality):
  - Created centralized version authority [`VERSION`](./VERSION) (`0.5.0`) and [`backend/version.py`](./backend/version.py) with strict SemVer 2.0.0 parsing, comparison (`compare_versions`, `is_newer_version`), and invalid version rejection (`InvalidVersionError`).
  - Implemented [`backend/updater/update_service.py`](./backend/updater/update_service.py) (`UpdateService`, `UpdateSettingsManager`, `discover_github_repo`, `validate_download_url`, `validate_installer_filename`, `extract_sha256_from_text`, `inspect_authenticode_signature`) and [`backend/updater/updater_runner.py`](./backend/updater/updater_runner.py) (`execute_external_update`, `generate_powershell_updater_script`).
  - Added FastAPI update and version routes in [`backend/api/updates.py`](./backend/api/updates.py) mounted under both `/api` and `/agent` (`/api/version`, `/api/updates/check`, `/api/updates/status`, `/api/updates/download`, `/api/updates/cancel`, `/api/updates/dismiss`, `/api/updates/settings`, `/api/updates/install`).
  - Added dashboard Update Notification Banner and explicit Installation Confirmation Modal in [`frontend/src/components/updates/UpdateNotificationBanner.tsx`](./frontend/src/components/updates/UpdateNotificationBanner.tsx) and Software Updates & Version Management section in [`frontend/src/pages/SettingsPage.tsx`](./frontend/src/pages/SettingsPage.tsx).
  - Added 39 backend & updater tests in [`tests/test_update_system.py`](./tests/test_update_system.py) and 9 frontend Vitest tests in [`frontend/src/tests/updateSystem.test.ts`](./frontend/src/tests/updateSystem.test.ts) (total automated test suite: 724 tests passing).
  - Rebuilt standalone distribution (`dist/VoxPilot/VoxPilot.exe`, 31,857,586 bytes / 30.38 MB, SHA-256: `E6DF5681D895E861A02AEC0075D3CAAC7AFE91D1179263E851C17E8A9F2F53AC`) and Windows installer (`installer/Output/VoxPilot-Setup.exe`, 233,384,613 bytes / 222.57 MB, SHA-256: `17D7B0C40E3B3542C709B5A0DCF24B083841DC9E56852C85FB185BC9B9AAD79B`).
- Complete Application Icon Replacement and Official Branding:
  - Generated multi-resolution Windows `.ico` ([`assets/icons/voxpilot.ico`](./assets/icons/voxpilot.ico) containing 16x16, 24x24, 32x32, 48x48, 64x64, 128x128, and 256x256 frames) and high-resolution `.png` assets (`16x16` through `1024x1024`) from the authoritative uploaded VoxPilot icon via [`scripts/generate_icons.py`](./scripts/generate_icons.py).
  - Created Windows PE version resource file [`assets/version_info.txt`](./assets/version_info.txt) (`CompanyName: VoxPilot Team`, `FileDescription: VoxPilot — Personal AI Desktop Control Agent`, `ProductVersion: 0.5.0`) and embedded both `voxpilot.ico` and `version_info.txt` into `VoxPilot.exe` via [`VoxPilot.spec`](./VoxPilot.spec).
  - Updated [`launcher.py`](./launcher.py) and [`backend/paths.py`](./backend/paths.py) (`get_app_icon_path()`) to set Windows 11 `AppUserModelID` (`VoxPilotTeam.VoxPilot.DesktopAgent.0.5.0`) and runtime `WM_SETICON` window icons.
  - Replaced default `/vite.svg` placeholder in [`frontend/index.html`](./frontend/index.html) and `frontend/public/` with `/favicon.ico`, `/favicon-32x32.png`, `/favicon-16x16.png`, `/apple-touch-icon.png`, `/voxpilot-logo.png`, and `/voxpilot-icon-512.png`, and updated [`Sidebar.tsx`](./frontend/src/components/layout/Sidebar.tsx) and [`Header.tsx`](./frontend/src/components/layout/Header.tsx) to display the official VoxPilot icon.
  - Updated [`installer/VoxPilot.iss`](./installer/VoxPilot.iss) with `SetupIconFile`, `WizardSmallImageFile`, version info metadata, and explicit `IconFilename` and `AppUserModelID` bindings for Start Menu, Desktop, and Uninstaller shortcuts.
  - Rebuilt standalone distribution (`dist/VoxPilot/VoxPilot.exe`, 31,812,066 bytes / 30.34 MB, SHA-256: `7C54D4CB1D090620B8F8298A6B916DC9D885545631C66E2F34D1C8F5D989073C`) and Windows installer (`installer/Output/VoxPilot-Setup.exe`, 233,334,015 bytes / 222.52 MB, SHA-256: `0036BC257FABCA414E9F0AA0B5A91554C04C292272B09A9D04FE50154285DAE0`) with all 42 `backend.*` modules explicitly listed in `VoxPilot.spec` `hiddenimports` and verified via live `/agent/execute` planning smoke tests.
- Voice Mode Integration and Customizable Global Keyboard Shortcut:
  - Implemented `VoiceHotkeyListener` ([`backend/voice/hotkey.py`](./backend/voice/hotkey.py)) using Win32 `RegisterHotKey` (`HOTKEY_ID_VOICE_MODE = 2`, default `Ctrl+Shift+V`) on a dedicated background message loop thread (`GetMessageW`) with `MOD_NOREPEAT` + software debounce, dynamic `update_shortcut()` with automatic rollback on `WinError 1409` conflict, strict reservation blocking `Ctrl+Alt+Escape`, and clean `WM_QUIT` + `UnregisterHotKey` shutdown.
  - Implemented `VoiceSettingsManager` and `VoiceService` ([`backend/voice/voice_service.py`](./backend/voice/voice_service.py)) persisting settings in `%LOCALAPPDATA%\VoxPilot\config\voice_settings.json` and orchestrating multi-turn voice mode (`idle`, `listening`, `transcribing`, `processing`, `speaking`, `error`) over the existing `VoicePipeline`, `AudioRecorder`, `SpeechToText`, `TextToSpeech`, `StreamingVAD`, and `VoxPilotAgent`.
  - Updated `AudioRecorder` ([`backend/voice/audio_recorder.py`](./backend/voice/audio_recorder.py)) with `is_recording`, `cancel()`, and 100ms `stop_event` polling so stopping/cancelling voice mode releases microphone hardware immediately.
  - Updated `VoicePipeline` ([`backend/voice/voice_pipeline.py`](./backend/voice/voice_pipeline.py)) with `stop_listening()`, `stop_speaking()`, automatic cleanup of temporary generated TTS WAV files (`cleanup_temp_file=True`), and expanded voice exit phrases (`"stop listening"`, `"exit voice mode"`, `"stop voice mode"`).
  - Added FastAPI voice endpoints in [`backend/api/agent.py`](./backend/api/agent.py): `/agent/voice/status`, `/agent/voice/start`, `/agent/voice/stop`, `/agent/voice/toggle`, `/agent/voice/config`, `/agent/voice/shortcut`, `/agent/voice/microphones`, `/agent/voice/microphones/test`, and `/agent/voice/voices`.
  - Added Voice Mode controls, live recording indicator, phase status banner, `Stop Voice` button, and real-time voice transcript/response polling in [`frontend/src/pages/AgentPage.tsx`](./frontend/src/pages/AgentPage.tsx) and [`frontend/src/components/agent/ChatInput.tsx`](./frontend/src/components/agent/ChatInput.tsx).
  - Created [`frontend/src/pages/SettingsPage.tsx`](./frontend/src/pages/SettingsPage.tsx) and [`frontend/src/utils/shortcutUtils.ts`](./frontend/src/utils/shortcutUtils.ts) with interactive global shortcut key capture, `Ctrl+Alt+Escape` protection, microphone device selector, privacy-preserving in-memory `Test Microphone` check, Piper TTS toggle & voice selector, and Faster-Whisper / Streaming VAD status cards.
  - Fixed frontend initial health check race condition in [`frontend/src/hooks/useBackendHealth.ts`](./frontend/src/hooks/useBackendHealth.ts) and [`frontend/src/App.tsx`](./frontend/src/App.tsx) so `AgentPage` never falsely reports `"Backend disconnected"`.
  - Added 20 backend tests in [`tests/test_voice_mode_and_shortcut.py`](./tests/test_voice_mode_and_shortcut.py) and 6 frontend tests in [`frontend/src/tests/voiceAndSettings.test.ts`](./frontend/src/tests/voiceAndSettings.test.ts).
  - Rebuilt standalone PyInstaller distribution (`dist/VoxPilot/VoxPilot.exe`) and Inno Setup Windows installer (`installer/Output/VoxPilot-Setup.exe`, SHA-256: `82E3358735672ECDEF5104AC2951FDD6DB91E6428BDA33A96BBD3F5CA0B6F666`).
- Critical Agent Planning Bug Fix:
  - Fixed LLM tool parameter generation and multi-step command decomposition in [`backend/agent/planner.py`](./backend/agent/planner.py) and [`backend/agent/tool_registry.py`](./backend/agent/tool_registry.py) with 32 regression tests in [`tests/test_planner_bugfixes.py`](./tests/test_planner_bugfixes.py).
- Phase 7 Step 3: Windows Installer and First-Run Distribution Validation (Inno Setup 6):
  - Created Inno Setup script [`installer/VoxPilot.iss`](./installer/VoxPilot.iss) compiling standalone PyInstaller distribution into `installer/Output/VoxPilot-Setup.exe` (~230.7 MB).
  - Configured lowest-privilege per-user installation (`PrivilegesRequired=lowest`) targeting `%LOCALAPPDATA%\Programs\VoxPilot`, eliminating administrator elevation requirements and UAC interruptions.
  - Authored pre-installation informational notice [`installer/INSTALL_NOTICE.txt`](./installer/INSTALL_NOTICE.txt) detailing data retention, Ollama setup, Playwright browser installation, speech models, and Emergency Stop hotkey.
  - Implemented standalone browser installation tool [`install_browser.bat`](./install_browser.bat) and `VoxPilot.exe --install-browser` flag executing bundled Playwright Node runtime (`node.exe` with `cli.js install chromium`) into `%LOCALAPPDATA%\ms-playwright` without needing Python or Node.js on end-user machines.
  - Implemented single-instance detection in [`launcher.py`](./launcher.py) using fast HTTP `/health` probe; focuses/opens existing browser dashboard at `http://127.0.0.1:8000/` and exits gracefully with code 0 instead of crashing on rebind.
  - Added non-blocking dependency pre-flight checks in `launcher.py` verifying presence of Ollama `qwen3:4b` model and Faster-Whisper base model.
  - Established persistent user data safety invariant: application binaries are isolated in `%LOCALAPPDATA%\Programs\VoxPilot`, while user state (`voxpilot.db`, logs, audit exports, screenshots) resides in `%LOCALAPPDATA%\VoxPilot`; upgrades and uninstalls leave user data 100% intact.
  - Added Windows uninstaller callback in `VoxPilot.iss` presenting an informational message advising the user where their persistent task data is retained.
  - Authored automated end-to-end installer test suite [`scripts/verify_installer.py`](./scripts/verify_installer.py) verifying silent install into directories with spaces, installed file/shortcut verification, live daemon startup on port 8003, user database persistence, upgrade over existing installation, and silent uninstaller data retention invariant.
  - Computed and verified cryptographic checksum for installer: `A47B5220D7C4BE15983FDBDF34E2177C47640C6964AA9FAFA29D9B0367B5CF57`.
  - Created runtime path abstraction module [`backend/paths.py`](./backend/paths.py) resolving bundle vs dev environments (`is_frozen()`, `get_bundle_dir()`, `get_executable_dir()`, `get_user_data_dir()`, `get_database_path()`, `get_log_dir()`, `get_export_dir()`, `get_config_dir()`, `get_voice_temp_dir()`, `get_frontend_dist_dir()`, `get_piper_model_path()`).
  - Implemented standalone daemon entrypoint [`launcher.py`](./launcher.py) with dual console and file logging to `%LOCALAPPDATA%\VoxPilot\logs\voxpilot.log`, pre-flight dependency diagnostics (Ollama, Piper TTS, Playwright Chromium), interactive CLI banner, and optional automatic browser opening.
  - Implemented single-port full-stack hosting in [`backend/main.py`](./backend/main.py), mounting `/assets` and providing dual-mode root handling (HTML for browsers, JSON for automated tests/API clients) with client-side SPA routing fallback.
  - Authored PyInstaller specification [`VoxPilot.spec`](./VoxPilot.spec) configuring one-folder distribution bundling compiled React frontend (`frontend/dist`), Piper ONNX voice models, and Playwright node drivers into `dist/VoxPilot/`.
  - Authored PyInstaller hook [`hooks/hook-webrtcvad.py`](./hooks/hook-webrtcvad.py) providing compatibility with Windows `webrtcvad-wheels`.
  - Created standalone distribution README [`README_DIST.txt`](./README_DIST.txt) and copied to `dist/VoxPilot/README.txt`.
  - Created end-to-end distribution and relocation verification script [`scripts/verify_distribution.py`](./scripts/verify_distribution.py) testing in-place execution, database persistence, and isolated execution from `%TEMP%`.
  - Created 16 unit tests in [`tests/test_paths.py`](./tests/test_paths.py) verifying dev/frozen paths, directory provisioning, and environment variable overrides.
  - Updated `backend/database/connection.py`, `backend/database/audit_export.py`, `backend/automation/file_manager.py`, and `backend/voice/voice_pipeline.py` to route all persistence cleanly to `%LOCALAPPDATA%\VoxPilot`.

### Added
- Phase 7 Step 1: Full-System Integration Testing and Security Audit:
  - Architecture Integration & Execution Verification:
    - Audited full execution flow: React frontend (`frontend/src/`) -> FastAPI REST backend (`backend/api/agent.py`) -> LangGraph agent (`backend/agent/graph.py`) -> Intent recognition & planner (`backend/agent/planner.py`) -> Tool Registry (`backend/agent/tool_registry.py`) -> Tool Executor (`backend/agent/tool_executor.py`) -> Win32/Playwright Controllers (`backend/automation/`) -> SQLite database (`backend/database/`) -> React UI state.
    - Audited voice pipeline loop parity: Audio capture -> Streaming VAD -> Speech-to-Text (Faster-Whisper) -> LangGraph agent (`process_request`) -> Text-to-Speech (Piper TTS) -> Audio playback.
  - End-to-End Workflow Verification: Verified all 10 core system workflows:
    - Workflow A: General conversational queries (pure LLM response, zero tool execution).
    - Workflow B: Single application launch (Notepad safely launched, allowlist enforced).
    - Workflow C: Multi-step app control (Launch, foreground focus check, chunked typing, window screenshot).
    - Workflow D: Filesystem discovery & inspection (`list_directory`, `search_files`, `get_file_metadata` within approved root directories).
    - Workflow E: Follow-up pronoun and ordinal resolution ("minimize it", "delete the first file" resolved via `ConversationContextManager`).
    - Workflow F: Safe browser automation (Playwright headless Chromium, ephemeral context, domain resolution, SSRF blocking, DOM extraction).
    - Workflow G: Confirmation-required destructive actions (`delete_file`, `delete_folder`, consequential browser actions requiring cryptographic single-use tokens).
    - Workflow H: Global emergency stop & safe reset (`Ctrl+Alt+Escape` Win32 hotkey, immediate modifier/button release, fail-closed latching, 409 rejection on active operations).
    - Workflow I: Rate limiting & resource budgets (sliding-window request limits, duration budget, step budget, tool-call budgets).
    - Workflow J: Audit trail browsing & safe export (sanitized JSON/CSV generation in `data/exports`, path traversal guards, safe browser blob download).
  - Security Trust Boundary Audit:
    - Cryptographic confirmation tokens: 256-bit entropy (`secrets.token_urlsafe(32)`), single-use consumption (`validate_and_consume`), SHA-256 parameter hash binding, 300s TTL. Excluded from `ToolRegistry` to prevent LLM self-approval. Zero token leakage in speech, logs, exports, or DOM.
    - Localhost boundary disclosure: Bound strictly to `127.0.0.1`. CORS and `Origin` validation protect against browser CSRF attacks (e.g. malicious sites calling localhost APIs), but does not authenticate the human operator against other local processes or multiple OS user accounts.
    - Emergency Stop: Fail-closed latching, Win32 `RegisterHotKey` message loop, `release_system_inputs()` releases Ctrl/Alt/Shift/Win and mouse buttons. Safe reset strictly enforces zero active operations.
  - Progress Reporting Protocol Clarification:
    - Investigated progress mechanism: Confirmed that agent execution uses asynchronous HTTP POST request-response (`POST /agent/execute`), with the frontend managing state rendering and visual message streams. There are NO WebSockets or Server-Sent Events (SSE). UI container naming (`.messages-stream-container`) represents UI message layout, not network streaming.
  - Test Suite Reconciliation:
    - Pytest non-live: 569 passed (561 backend unit/integration tests + 8 Playwright browser integration tests in `tests/test_frontend_browser.py`).
    - Pytest live: 3 passed (Notepad launch, Notepad window management, Playwright browser lifecycle).
    - Vitest frontend: 29 passed.
    - Total unique tests: 601 passed, 0 failed.

### Fixed
- Fixed missing `SQLModel` import in `backend/database/repository.py` causing swallowed `NameError` during sync table metadata creation (`SQLModel.metadata.create_all`).
- Corrected documentation in `README.md` which previously claimed WebSockets backend support when all endpoints use standard REST HTTP.

### Added
- Phase 6 Step 3: Automation Monitoring, Audit Logs, and Frontend Integration Testing:
  - Automation Monitoring Page ([`frontend/src/pages/AutomationPage.tsx`](./frontend/src/pages/AutomationPage.tsx)):
    - Real-time telemetry monitoring for desktop automation controllers (Keyboard, Mouse, Window, Browser, Filesystem).
    - Truthful "Status unavailable" reporting for internal controllers without unauthenticated public polling routes.
    - Integrated with global emergency-stop status and active background operation tracking.
    - Category-filtered tool allowlist display from `GET /agent/tools` identifying consequential operations requiring human confirmation.
    - Strict read-only safety guardrails: zero direct keyboard, mouse, or shell command buttons exposed to the browser.
  - Audit Logs & Sanitized Export Archive ([`frontend/src/pages/AuditLogsPage.tsx`](./frontend/src/pages/AuditLogsPage.tsx)):
    - Persistent execution audit log browser with status, conversation, date range, and text search filters.
    - Detailed audit record inspection drawer with plan steps, tool results, and verified credential scrubbing.
    - Export trigger form for structured JSON and flattened CSV with custom filename validation (blocking path traversal like `../`).
    - Overwrite protection requiring explicit confirmation checkbox to prevent accidental file overwrites.
    - Safe browser blob download handling: streams from `GET /agent/audit/exports/{id}/download`, creates temporary Object URLs, schedules immediate cleanup, and never auto-executes downloaded files.
  - Backend API Endpoints & Client:
    - Added `GET /agent/audit/exports` and `GET /agent/audit/exports/{id}/download` in [`backend/api/agent.py`](./backend/api/agent.py) with CSRF Origin validation, canonical export directory containment, and `Content-Disposition` header exposure.
    - Added `list_exports()` in [`backend/database/audit_export.py`](./backend/database/audit_export.py).
    - Extended `frontend/src/api/client.ts` with `exportAuditTrail()`, `getAuditExportStatus()`, `listAuditExports()`, and `downloadAuditExport()`.
  - Navigation Activation:
    - Activated `Automation` and `Audit Logs` in `navTypes.tsx` and `App.tsx`.
    - `Settings` cleanly designated as planned for future configuration.
  - Test Suites:
    - Vitest unit & component test suite expanded from 14 to 29 tests across all pages and safety invariants.
    - End-to-end browser integration suite in [`tests/test_frontend_browser.py`](./tests/test_frontend_browser.py) verifying 8 mandatory scenarios using headless Chromium.
    - Added 4 REST API download and listing tests in [`tests/test_audit_export.py`](./tests/test_audit_export.py).
    - Total test suite: 569 non-live backend + 3 live + 29 frontend Vitest = 601 passing tests.
- Phase 6 Step 2: AI Agent Chat, Execution History, Confirmations, and Safety Controls:
  - Interactive AI Agent Console ([`frontend/src/pages/AgentPage.tsx`](./frontend/src/pages/AgentPage.tsx)):
    - Integrated natural language command dispatching to `POST /agent/execute`.
    - Multiturn conversation sessions stored in SQLite with live session switching and fresh session creation (`ConversationList.tsx`).
    - Chat message stream distinguishing user commands, agent responses, executed step badges, and confirmation notices (`ChatMessage.tsx`).
    - Input area with multiline support, Enter-to-send, and duplicate submission prevention (`ChatInput.tsx`).
    - Real-time execution progression banner (`ExecutionProgress.tsx`) reflecting true backend statuses (`pending`, `planning`, `executing`, `confirmation_required`, `completed`, `failed`, `cancelled`, `rate_limited`).
  - Execution History & Step Telemetry ([`frontend/src/pages/ExecutionsPage.tsx`](./frontend/src/pages/ExecutionsPage.tsx)):
    - Comprehensive execution history browser querying persistent SQLite records across sessions (`ExecutionList.tsx`).
    - Status filtering (`all`, `completed`, `failed`, `cancelled`, `confirmation_required`, `rate_limited`).
    - Step-by-step execution inspection modal (`ExecutionDetails.tsx`) and expandable step output viewer (`ExecutionStep.tsx`) with sensitive parameter redaction.
  - Human-in-the-Loop Confirmation Center ([`frontend/src/pages/ConfirmationsPage.tsx`](./frontend/src/pages/ConfirmationsPage.tsx)):
    - Queue discovering pending consequential actions across executions (`ConfirmationCard.tsx`).
    - Explicit approval and rejection modal dialogs (`ConfirmationDialog.tsx`) bound to cryptographic tokens, supporting optional rejection reasons.
    - Transparent development security notice banner documenting the localhost trust boundary.
    - Zero token leakage, single-use token consumption, zero assistant self-approval.
  - Global Emergency Stop Safety Controls ([`frontend/src/components/safety/EmergencyStopPanel.tsx`](./frontend/src/components/safety/EmergencyStopPanel.tsx)):
    - Prominent Emergency Stop button integrated into the Dashboard and sidebar footer invoking `POST /agent/emergency-stop`.
    - Explicit safe reset confirmation modal (`ResetConfirmationDialog.tsx`) enforcing zero active operations before reset, handling HTTP 409 Conflict.
  - API Client Extensions ([`frontend/src/api/client.ts`](./frontend/src/api/client.ts)):
    - Added typed methods for `execute`, `getExecutionStatus`, `getConversationDetails`, `getConversationExecutions`, `getPendingConfirmation`, `approveConfirmation`, `rejectConfirmation`, `triggerEmergencyStop`, and `resetEmergencyStop`.
  - Navigation Activation: Activated Dashboard, AI Agent, Executions, and Confirmations sidebar items.
  - Automated Frontend Test Suite: Added Vitest (`npm test`); 14 unit and security tests passing in 574ms.
- Phase 6 Step 1: React + Vite Frontend Dashboard Foundation:
  - React + Vite + TypeScript application established in [`frontend/`](./frontend/):
    - Configured Vite 6, TypeScript 5.7, and ESLint 9 with strict type checking and zero compilation errors.
    - Added modular styling system ([`frontend/src/styles/globals.css`](./frontend/src/styles/globals.css), [`frontend/src/styles/dashboard.css`](./frontend/src/styles/dashboard.css)) supporting dark modern desktop-agent aesthetic, responsive layouts, subtle borders, and smooth transitions.
  - Centralized API Client ([`frontend/src/api/client.ts`](./frontend/src/api/client.ts)):
    - Integrated with environment variable `VITE_API_BASE_URL` (defaulting to `http://127.0.0.1:8000`).
    - Implemented typed methods for real backend endpoints: `getHealth()` (`/health`), `getRoot()` (`/`), `getEmergencyStopStatus()` (`/agent/emergency-stop/status`), `getConversations()` (`/agent/conversations`), and `getTools()` (`/agent/tools`).
    - Handled network errors, timeouts (configurable via `AbortController`), HTTP error statuses, and payload normalization.
  - Periodic Backend Health Polling ([`frontend/src/hooks/useBackendHealth.ts`](./frontend/src/hooks/useBackendHealth.ts)):
    - Polling interval set to 15s to track connection state (`connected`, `disconnected`, `checking`), service version, emergency-stop status, and manual refresh triggers.
  - Reusable Component Foundation:
    - Layout: `Header.tsx`, `Sidebar.tsx`, `AppLayout.tsx`, `navTypes.tsx`.
    - Dashboard: `StatusCard.tsx`, `BackendStatus.tsx`, `SystemOverview.tsx`, `RecentActivity.tsx`.
    - States: `LoadingState.tsx`, `ErrorState.tsx`, `EmptyState.tsx`, `UpcomingSection.tsx`.
  - Safety & Security Guardrails:
    - Host System Overview strictly presents a clear unavailable state, documenting that the backend's internal `get_system_info` tool is not exposed over unauthenticated REST.
    - Zero fake metrics or fabricated execution data.
    - Navigation strictly designates AI Agent, Executions, Confirmations, Automation, Audit Logs, and Settings as upcoming, preventing fake API calls or broken links.
  - Backend CORS Integration:
    - Added `CORSMiddleware` in [`backend/main.py`](./backend/main.py) restricted specifically to local development frontend origins (`http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:4173`, `http://127.0.0.1:4173`).
  - Frontend Verification:
    - `npm run lint`: 0 errors, 0 warnings.
    - `npm run typecheck`: 0 errors.
    - `npm run build`: built production bundle in 4.39s (177 kB JS, 13 kB CSS).
    - Backend regression suite: 557 non-live tests passing (0 failed).
- Phase 5 Step 2: Automation Rate Limiting, Safety Checkpoints, and Audit Trail Export:
  - Emergency Stop Safe Reset & Operator Recovery ([`backend/automation/emergency_stop.py`](./backend/automation/emergency_stop.py)):
    - Removed unrestricted `force=True` reset from normal operation; calling `reset_emergency_stop(force=True)` raises `UnsafeResetError`.
    - Standard `reset_emergency_stop()` strictly verifies that all tracked active operations have cleanly completed (`len(_active_operations) == 0`).
    - Implemented documented `operator_emergency_recovery()` requiring operator justification ($\ge 10$ chars), explicit enumeration of all confirmed terminated operations, and process PID termination validation via `psutil`. Never clears records merely due to elapsed time; never auto-resumes interrupted executions.
    - Added `@property def reset_at` exposing last reset timestamp.
    - Endpoints: `POST /agent/emergency-stop/reset` (safe reset only) and `POST /agent/emergency-stop/recover` (operator recovery) protected by localhost and CSRF Origin checks.
  - In-Process Sliding-Window Rate Limiter & Resource Budgets ([`backend/agent/rate_limiter.py`](./backend/agent/rate_limiter.py)):
    - `RateLimiterConfig` with defaults and environment variable overrides: requests/min (20), concurrent active executions (2), conversation requests/min (10), tool calls/execution (15), global tool calls/min (60), same-tool repetition/execution (5), plan step budget (10), execution duration budget (120s), browser navigations budget (5), downloads budget (3).
    - Reused canonical `MAX_REPLANS = 2` without duplication.
    - Thread-safe sliding-window implementation pruning expired timestamps older than 60s.
    - Rejections return structured `ExecutionResult(status="rate_limited", success=False)`.
  - Tool Executor Strict 7-Stage Safety Pipeline ([`backend/agent/tool_executor.py`](./backend/agent/tool_executor.py)):
    - Enforced strict 7-stage evaluation pipeline: (1) Emergency stop check, (2) Execution duration budget check, (3) Tool-call budget check, (4) Tool-specific rate limits, (5) Parameter validation, (6) Confirmation requirements, (7) Tool execution under active operation tracking.
    - Records tool call attempts in rate limiter to prevent spin loops.
  - LangGraph Safety Checkpoints ([`backend/agent/graph.py`](./backend/agent/graph.py) & [`backend/agent/state.py`](./backend/agent/state.py)):
    - Added `started_at` to `VoxPilotState`.
    - Pre-dispatch request rate limiting and concurrent slot acquisition/release in `process_request`.
    - Plan step count safety validation against `rate_limiter.config.max_steps`.
    - Mid-execution duration budget checkpoints in `execute_tool`.
    - Immediate execution halt upon receiving `rate_limited` status in `evaluate_result`, preserving completed steps without dynamic re-planning loops.
    - Duration budget checks in `_should_replan` preventing re-planning after duration exhaustion.
    - Pre-resumption duration and slot check in `resume_execution`.
  - Browser & Filesystem Safeguards:
    - `BrowserController` ([`backend/automation/browser_controller.py`](./backend/automation/browser_controller.py)): Enforced navigation count limit ($\le 5$) and download limit ($\le 3$) per session with automatic session counter resets.
    - `FileManager` ([`backend/automation/file_manager.py`](./backend/automation/file_manager.py)): Enforced `MAX_SEARCH_RESULTS = 100` and bounded directory scanning with `MAX_SEARCH_SCANNED_ITEMS = 1000`.
  - Audit Trail Export Subsystem ([`backend/database/audit_export.py`](./backend/database/audit_export.py) & [`backend/api/agent.py`](./backend/api/agent.py)):
    - `AuditExporter`: Queries persistent SQLite `ExecutionRecord` and `ExecutionStepRecord`.
    - Formats: Structured JSON and flattened CSV.
    - Sensitive credential scrubber: recursively redacts tokens, confirmation tokens, passwords, keys, secrets, and auth headers with `"[REDACTED]"`.
    - Destination directory containment: writes exclusively to approved `data/exports` directory, enforcing path traversal prevention.
    - Overwrite protection: raises `FileExistsError` unless `confirm_overwrite=True`.
    - Exported files are never opened, launched, or executed.
    - REST API: `POST /agent/audit/export` and `GET /agent/audit/exports/{export_id}/status`.
    - Reset, recovery, and audit export tools are strictly excluded from `ToolRegistry` (strictly inaccessible to LLM).
  - New Test Suites (38 new tests):
    - [`tests/test_emergency_stop_reset.py`](./tests/test_emergency_stop_reset.py) (9 tests)
    - [`tests/test_rate_limiter.py`](./tests/test_rate_limiter.py) (7 tests)
    - [`tests/test_execution_budgets.py`](./tests/test_execution_budgets.py) (7 tests)
    - [`tests/test_safety_checkpoints.py`](./tests/test_safety_checkpoints.py) (5 tests)
    - [`tests/test_audit_export.py`](./tests/test_audit_export.py) (10 tests)
    - [`tests/conftest.py`](./tests/conftest.py): Global autouse fixture resetting rate limiter and unlatching emergency stop cleanly between test cases.
  - Updated test totals to 557 unit/integration tests + 3 live hardware tests = 560 total passing (0 failed).
- Phase 5 Step 1: Global Emergency Stop and Safe Automation Cancellation:
  - Central Emergency Stop Manager ([`backend/automation/emergency_stop.py`](./backend/automation/emergency_stop.py)):
    - `EmergencyStopManager`: Thread-safe coordinator singleton providing latching state machine, trigger source (`hotkey`, `api`, `manual`), reason, and timestamp tracking.
    - Fail-Closed Active Operation Registry: Registers in-flight operations with `operation_id`, `execution_id`, `category`, `description`, `start_time`, `cancellation_requested`, `status`. Rejects new registrations with `EmergencyStopActiveError` when latched.
    - Safe Explicit Reset: `reset_emergency_stop()` validates that all active operations have reached a confirmed safe terminal state. Rejects reset with `UnsafeResetError` if operations are still running (unless `force=True`). Interrupted executions are never auto-resumed.
    - Cleanup Callback Dispatch: Allows subsystems to register teardown callbacks that run synchronously upon emergency stop trigger.
  - Windows Global Hotkey Listener (`Ctrl + Alt + Escape`):
    - `GlobalHotkeyListener`: Independent daemon thread running a native Win32 `RegisterHotKey` message loop (`GetMessageW` / `DispatchMessageW`).
    - Established message queue via `PeekMessageW(..., PM_NOREMOVE)` before registration.
    - Clean shutdown via `PostThreadMessageW(thread_id, WM_QUIT, 0, 0)` breaking the message loop without thread aborts.
    - Unregisters hotkey cleanly upon exit via `UnregisterHotKey`.
    - Integrated into FastAPI application lifespan in [`backend/main.py`](./backend/main.py).
  - Direct Win32 Hardware Input Cleanup:
    - `release_system_inputs()`: Dispatches immediate key-up events for Ctrl, Alt, Shift, LWin, RWin and button-up events for left, right, middle mouse buttons.
  - Automation Controller Cancellation Checkpoints:
    - [`backend/automation/keyboard_controller.py`](./backend/automation/keyboard_controller.py): Pre-execution checks and inter-chunk verification (every 50 chars). Aborts typing, calls `release_all_modifiers()`, and raises `EmergencyStopActiveError`. Added `release_all_modifiers()` method.
    - [`backend/automation/mouse_controller.py`](./backend/automation/mouse_controller.py): Pre-execution checks in `move_to`, `click`, and `scroll`. Added `release_all_buttons()` method.
    - [`backend/automation/browser_controller.py`](./backend/automation/browser_controller.py): Emergency cleanup callback cleanly terminates active Playwright sessions. Pre-execution checks in `start_session`, `navigate`, `click_element`, `enter_text`, `select_dropdown`, `scroll_page`, `navigate_history`, `capture_screenshot`, and `download_file`.
    - [`backend/agent/tool_executor.py`](./backend/agent/tool_executor.py): Active operation registration around `tool_def.func(...)`. Catches `EmergencyStopActiveError` and returns structured `ExecutionResult(status="cancelled")`.
  - LangGraph Workflow Cancellation:
    - Pre-execution rejection in `agent.process_request` and `agent.resume_execution`.
    - Latch checks in `recognize_intent`, `create_plan`, `validate_plan`, `execute_tool`, `evaluate_result`, and `replan_plan`.
    - Truthfully records completed steps before halt in `completed_steps`.
    - Prevents dynamic re-planning from running during emergency stop.
    - Response generation truthfully reports user-requested cancellation.
  - FastAPI REST Endpoints in [`backend/api/agent.py`](./backend/api/agent.py):
    - `POST /agent/emergency-stop`: Immediate trigger returning latch status.
    - `GET /agent/emergency-stop/status`: Status query returning latch status and active operations.
    - `POST /agent/emergency-stop/reset`: Explicit reset validating safe terminal state, returning HTTP 409 Conflict if active operations are running (unless `force=True`).
    - CSRF Origin protection enforced via `_verify_trusted_request`.
    - Emergency stop reset is strictly omitted from `ToolRegistry`.
  - Voice Pipeline Safeguards ([`backend/voice/voice_pipeline.py`](./backend/voice/voice_pipeline.py)):
    - Checks emergency stop state before processing commands. Informs user of active stop and refuses all commands until reset.
  - Comprehensive Test Suites:
    - [`tests/test_emergency_stop.py`](./tests/test_emergency_stop.py) (15 tests)
    - [`tests/test_emergency_stop_api.py`](./tests/test_emergency_stop_api.py) (7 tests)
    - [`tests/test_agent_cancellation.py`](./tests/test_agent_cancellation.py) (5 tests)
    - [`tests/test_emergency_stop_integration.py`](./tests/test_emergency_stop_integration.py) (12 tests)
  - Updated test totals to 519 unit/integration tests + 3 live hardware tests = 522 total passing (0 failed).

## [0.4.0] - 2026-11-10

### Added
- Phase 4 Step 3: Final Integration Audit, Confirmation Security, and End-to-End Verification:
  - Tool Registry Alignment:
    - Authoritative audit of `backend/agent/tool_registry.py` confirming 37 canonical tools, 11 aliases, and 2 pseudo-actions (`respond`, `ask_clarification`).
    - Normalized references to nonexistent file tools (`read_file`, `open_file`, `write_file`) to canonical `get_file_metadata`.
    - Confirmed 100% 1:1 mapping between `AgentPlanner.allowed_actions` (39 items) and canonical registry tools (0 unmapped actions).
  - Confirmation & Human Approval Trust Boundary Hardening:
    - Excluded approval and rejection operations from `ToolRegistry` (LLM cannot call or self-approve actions).
    - Blocked bypasses using LLM-supplied `confirmed=True` or `is_consequential=False` flags in parameters.
    - Bound approvals to execution ID, action type, and parameter hash via SHA-256 (`compute_action_hash`).
    - Enforced single-use token consumption (`validate_and_consume`), replay rejection (`ReplayedConfirmationError`), and expiration check (`ConfirmationExpiredError`).
    - Enforced localhost server binding (`127.0.0.1`) in `backend/main.py`.
    - Implemented CSRF browser defense via `_verify_trusted_request` in `backend/api/agent.py`, rejecting untrusted `Origin` headers on approval endpoints with HTTP 403 Forbidden.
    - Documented development trust boundary: Localhost HTTP approval represents a local desktop boundary; full cryptographic user authentication will be layered in Phase 6 with frontend integration.
  - Database Consistency, Pragmas, and Event Loop Non-Blocking:
    - Attached SQLAlchemy connection event listeners on `Engine` enforcing `PRAGMA foreign_keys = ON;` and `PRAGMA journal_mode = WAL;` across all connections.
    - Enforced relational integrity (orphan execution or step insertions raise `IntegrityError`).
    - Prevented asyncio event loop blocking by executing synchronous agent calls (`agent.process_request`, `agent.resume_execution`) off the main thread via `await anyio.to_thread.run_sync(...)`.
    - Verified dual sync/async engine parity on `data/voxpilot.db` and transaction rollback integrity.
  - Conversational Memory Stale Target Revalidation:
    - Added `is_window_alive` and `is_file_accessible` validators to `ConversationContextManager`.
    - Supported target revalidation evicting dead window HWNDs and deleted file paths, asking for clarification instead of operating on invalid handles.
    - Verified conversation isolation: Conversation B does not inherit Conversation A's window context and asks for clarification.
  - End-to-End Test Suites:
    - [`tests/test_confirmation_security.py`](./tests/test_confirmation_security.py) (14 tests): Verifies trust boundaries, anti-tampering, CSRF origin verification, replay rejection, token scrubbing, and localhost binding.
    - [`tests/test_database_concurrency.py`](./tests/test_database_concurrency.py) (8 tests): Verifies SQLite PRAGMAs, foreign key integrity, concurrent async tasks, rollback, and dual-engine parity.
    - [`tests/test_agent_integration.py`](./tests/test_agent_integration.py) (13 tests): Verifies the 13 specified end-to-end workflows across REST, LangGraph, tool execution, and voice pipeline.
  - Updated test totals to 480 unit/integration tests + 3 live hardware tests = 483 total passing (0 failed).
- Phase 4 Step 2: Persistent Memory, Contextual Reasoning, and Dynamic Re-Planning:
  - Created [`backend/database/models.py`](./backend/database/models.py):
    - Defined SQLModel entities `ConversationRecord`, `ExecutionRecord`, and `ExecutionStepRecord` with relationships, foreign keys, cascade rules, and query indexes.
    - Implemented `sanitize_dict_for_storage` and `serialize_sanitized_json` stripping passwords, tokens, API keys, and sensitive auth metadata.
  - Created [`backend/database/connection.py`](./backend/database/connection.py):
    - Configured async engine with `aiosqlite` and sync engine with standard `sqlite`.
    - Added project root path anchoring for `data/voxpilot.db` (CWD-independent) with environment overrides.
    - Added `init_db()`, `init_db_sync()`, `close_db()`, and test reset helpers.
  - Created [`backend/database/repository.py`](./backend/database/repository.py):
    - Implemented `DatabaseRepository` with both async and sync CRUD operations: `create_or_get_conversation`, `save_execution`, `save_execution_sync`, `record_execution_step`, `get_execution`, `list_conversations`, `list_executions_for_conversation`.
    - Automatic schema table creation on initialization.
  - Created [`backend/memory/context_manager.py`](./backend/memory/context_manager.py):
    - Implemented `ConversationContextManager` with sliding window bounds (`max_turns=5`).
    - Entity tracking for `active_window` (HWND, title, app name), `recent_files` (up to 10), `recent_urls` (up to 5), and `recent_application`.
    - Reference resolution (`resolve_references`) handling pronouns ("it", "the window", "that app") and ordinal file references ("first file", "second file").
    - Explicit ambiguity detection requesting clarification without guessing when multiple candidates exist.
    - Target revalidation against live OS state before executing follow-up actions.
    - Isolated memory namespaces by unique `conversation_id`.
  - Extended [`backend/agent/planner.py`](./backend/agent/planner.py) and [`backend/agent/graph.py`](./backend/agent/graph.py):
    - Extended `create_plan` with contextual memory injection.
    - Implemented `replan_from_results` for dynamic runtime plan adaptation:
      - Single file discovery binds path to subsequent operations.
      - Multiple file matches request clarification via `ask_clarification`.
      - Zero file matches replace actions with safe user notification.
      - Application launch binds runtime window HWND to subsequent typing/window management steps.
      - Intermediate failures safely abort dependent consequential actions.
    - Added `replan_plan` node and `_should_replan` conditional edge in LangGraph workflow.
    - Hard bounded re-planning loop at `MAX_REPLANS = 2`.
    - Preserved completed steps (`current_step = len(completed)`) to prevent duplicate execution of consequential actions.
    - Enforced full schema and confirmation re-validation on revised plans through `validate_plan`.
  - Security Trust Boundary Hardening:
    - Strictly eliminated confirmation tokens from assistant voice speech, text responses, LLM history, and SQLite persistence. Spoken output says only: *"VoxPilot needs your approval before performing this action. Please review the pending confirmation in the application."*
    - Enforced single-use token consumption (`validate_and_consume`) and parameter tamper detection excluding transient token metadata.
    - Rejected cross-execution approval attempts with HTTP 403 Forbidden.
  - Extended [`backend/api/agent.py`](./backend/api/agent.py) and [`backend/main.py`](./backend/main.py):
    - Added `GET /agent/conversations`, `GET /agent/conversations/{id}`, and `GET /agent/conversations/{id}/executions`.
    - Added database fallback for `GET /agent/status/{id}` when execution is evicted from memory.
    - Added FastAPI lifespan handler for async database initialization on application startup and disposal on shutdown.
  - Added Git exclusion in [`.gitignore`](./.gitignore) for `*.db`, `*.sqlite`, `*.sqlite3`, `data/`, and `backend/data/`.
  - Created comprehensive test suites:
    - [`tests/test_database.py`](./tests/test_database.py): 10 unit tests for models, repository async/sync CRUD, sanitization, and multi-session persistence.
    - [`tests/test_conversation_memory.py`](./tests/test_conversation_memory.py): 9 unit tests for sliding window bounds, pronoun resolution, ordinal references, ambiguity detection, conversation isolation, and target revalidation.
    - [`tests/test_dynamic_replanning.py`](./tests/test_dynamic_replanning.py): 8 unit tests for file discovery path binding, multi-match clarification, zero-match notification, HWND binding, failure aborts, schema rejection, `MAX_REPLANS` limit, and step preservation.
    - Extended [`tests/test_agent_api.py`](./tests/test_agent_api.py): Added database fallback and conversation management endpoint tests (13/13 passing).
  - Total automated test suite expanded to 445 unit/integration tests + 3 live tests = 448 automated tests (all passing).
- Phase 4 Step 1: LangGraph Agent Execution and Tool Integration:
  - Created [`backend/agent/tool_registry.py`](./backend/agent/tool_registry.py):
    - Centralized secure registry mapping approved action names to immutable `ToolDefinition` dataclasses.
    - Pydantic schema validation rejecting invalid arguments and prohibiting unknown/injected parameters (extra-parameter injection protection).
    - Natural language action aliases (`open_application`, `activate_window`, `press_keys`, `click`, `take_screenshot`, `search_web`, `browse`).
    - Backend confirmation policy determination (`check_confirmation_required`) stripping transient credentials to guarantee parameter hash tamper-detection integrity.
    - Custom exceptions: `ToolRegistryError`, `UnknownToolError`, `ToolArgumentValidationError`.
  - Created [`backend/agent/tool_executor.py`](./backend/agent/tool_executor.py):
    - Execution gateway enforcing the cryptographic confirmation trust boundary (`ConfirmationManager`).
    - LLM self-approval defense: hallucinated confirmation flags (`confirmed=True`, `is_consequential=False`) cannot bypass backend confirmation checkpoints.
    - Universally extracts structured execution results from both Pydantic models and dictionary outputs.
  - Created [`backend/tools/system.py`](./backend/tools/system.py):
    - Safe read-only system metrics tool (`get_system_info_tool`) using `psutil` and `platform`.
    - Returns OS platform, CPU percentage, and memory usage without shell commands or command-line invocation.
  - Extended [`backend/agent/state.py`](./backend/agent/state.py):
    - Added `current_step`, `current_action`, `current_execution_result`, `execution_results`, `completed_steps`, `failed_steps`, `pending_confirmation`, and `execution_id` to `VoxPilotState`.
  - Implemented [`backend/agent/graph.py`](./backend/agent/graph.py):
    - Compiled 6-node LangGraph `StateGraph(VoxPilotState)`: `recognize_intent`, `create_plan`, `validate_plan`, `execute_tool`, `evaluate_result`, and `generate_response`.
    - Sequential multi-step execution loop with immediate failure halt (no false successes).
    - Seamless execution resumption (`resume_execution`) from human approval without re-planning.
  - Created [`backend/api/agent.py`](./backend/api/agent.py) and [`backend/main.py`](./backend/main.py):
    - Safe FastAPI endpoints: `POST /agent/execute`, `GET /agent/status/{id}`, `GET /agent/confirmations/{id}`, `POST /agent/confirmations/{id}/approve`, `POST /agent/confirmations/{id}/reject`, `GET /agent/tools`, `GET /health`, and `GET /`.
    - Backed by thread-safe in-memory session store (`_EXECUTIONS`, `threading.Lock`).
  - Updated [`backend/voice/voice_pipeline.py`](./backend/voice/voice_pipeline.py):
    - Unified voice and REST agent invocation with dependency-injected `VoxPilotAgent`.
  - Created comprehensive test suites:
    - [`tests/test_tool_registry.py`](./tests/test_tool_registry.py): 10 unit tests for tool registration, alias resolution, unknown tool rejection, parameter validation, and confirmation checks.
    - [`tests/test_agent_execution.py`](./tests/test_agent_execution.py): 15 unit and integration tests for plan validation, tool execution loops, failure stops, confirmation pauses, adversarial bypass prevention, and execution resumption.
    - [`tests/test_agent_api.py`](./tests/test_agent_api.py): 11 integration tests covering health endpoints, execute, status, confirmation inspection, approval, rejection, token mismatch rejection, and tool enumeration.
  - Full project test suite grew to 416 unit tests + 3 live tests = 419 automated tests (all passing).
- Phase 3 Final Security Remediation and Safe Browser Automation:
  - Cryptographic confirmation trust boundary (`backend/automation/confirmation_manager.py`).
  - Safe Playwright Chromium browser automation (`backend/automation/browser_controller.py`, `backend/tools/browser.py`).
  - Safe browser file downloads with containment, executable blocking, and overwrite tokens.
  - SSRF protection with DNS pre-resolution and non-standard IP format rejection.
  - Filesystem management (`backend/automation/file_manager.py`, `backend/tools/files.py`).
  - Screenshot capture (`backend/automation/screenshot_controller.py`, `backend/tools/screenshots.py`).
  - Keyboard and mouse automation (`backend/automation/keyboard_controller.py`, `backend/automation/mouse_controller.py`).
  - Windows window management and application launching (`backend/automation/window_manager.py`, `backend/automation/application_launcher.py`).
- Integrated [`backend/voice/voice_pipeline.py`](./backend/voice/voice_pipeline.py) coordinating end-to-end microphone listening, Faster-Whisper recognition, and Piper TTS playback.
- Acquired Piper neural voice model weights: `models/piper/en_US-lessac-medium.onnx` and JSON configuration.
- Comprehensive update to [`README.md`](./README.md) covering full architecture, hardware specifications, current roadmap status, voice subsystem pipeline, and modular setup instructions.
- Implemented `backend/voice` subsystem:
  - [`backend/voice/audio_recorder.py`](./backend/voice/audio_recorder.py): Microphone capture, device discovery, fixed/streaming recording, and silence/energy VAD.
  - [`backend/voice/speech_to_text.py`](./backend/voice/speech_to_text.py): Faster-Whisper integration with audio preprocessing, INT8 CPU / FP16 CUDA support, and detailed segment transcription.
  - [`backend/voice/text_to_speech.py`](./backend/voice/text_to_speech.py): Piper TTS integration with ONNX runtime, auto-download for standard `en_US-lessac-medium` voice, sounddevice playback, and emergency stop.
  - [`backend/voice/__init__.py`](./backend/voice/__init__.py): Clean exports for `AudioRecorder`, `SpeechToText`, and `TextToSpeech`.
- Added [`pytest.ini`](./pytest.ini) configuring test paths, pythonpath, and asyncio fixture scope.
- Added [`tests/test_voice.py`](./tests/test_voice.py) covering device discovery, initialization, preprocessing, and WAV persistence (6/6 tests passing).
- Created [`PROJECT_MASTER_PROMPT.md`](./PROJECT_MASTER_PROMPT.md) as the primary project charter and source of truth.
- Created project tracking and governance documentation:
  - [`PROJECT_STATUS.md`](./PROJECT_STATUS.md)
  - [`TECHNICAL_DECISIONS.md`](./TECHNICAL_DECISIONS.md)
  - [`CHANGELOG.md`](./CHANGELOG.md)
  - [`TESTING.md`](./TESTING.md)
- Created modular requirements structure in `requirements/`:
  - `requirements/base.txt`
  - `requirements/ai.txt`
  - `requirements/voice.txt`
  - `requirements/automation.txt`
  - `requirements/development.txt`
  - Root `requirements.txt` linking all modules.
- Created baseline configuration template [`.env.example`](./.env.example).
- Created [`.gitignore`](./.gitignore) covering virtual environments, models, caches, and databases.
- Initial directory scaffolding for `backend/`, `frontend/`, `models/`, `tests/`, and `docs/`.

