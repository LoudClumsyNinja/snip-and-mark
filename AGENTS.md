# Repository Instructions — Snip & Mark

**Snip & Mark** (`v1.0.0`) is a 100% free, 100% offline Windows 11 screen snipping, editable vector markup, and always-on-top pinning application built with Python 3.12, PySide6 (`v6.12.0`), Pillow, `comtypes`, and PyWinRT (`winrt-Windows.Services.Store`).

---

## Non-Negotiable Project Rules

1. **Zero Third-Party Trademarks**
   - Never mention any third-party competitor app or company names anywhere in source code, UI text, docstrings, comments, docs, packaging manifests, or Store assets.
   - Always use generic descriptive terminology: *Callout (`Q`)*, *Revision Cloud (`C`)*, *Cloud+ (`K`)*, *Highlight Infill*, *Editable Vector Markups*, *Pin to Screen (`Ctrl+P`)*.

2. **LGPLv3 & Open-Source Packaging (`PySide6` / `Qt 6`)**
   - Always build distributables in **`--onedir` mode** via `packaging\build_onedir.ps1` (so Qt6/PySide6/shiboken6 DLLs stay dynamically linked per LGPLv3), **never** `--onefile`.
   - Keep `LICENSE`, `PRIVACY.md`, and `THIRD_PARTY_NOTICES.md` bundled in `dist\SnipAndMark\`, and ensure `src\snip_and_mark\ui\assets` is passed via `--add-data` so the bundled illustration ships cleanly.

3. **Strict Terminology & Support Dialog Rules (`DonateDialog` in `src/snip_and_mark/ui/help_dialogs.py`)**
   - Do **not** use the word `"Donate"` or `"Donation"` in any user-facing copy, menus, dialogs, or Store text — use **"Support"**, **"Contribute"**, **"Gift"**, or **"Tip Jar"**.
   - Keep the illustrated portrait `src/snip_and_mark/ui/assets/zack.png` (framed to preserve his curls). Do **not** switch back to a live photograph, and do **not** mention Zack's age or birth year.
   - Always preserve **both** voluntary support paths (with zero gated features):
     1. *Preferred (0% fee)*: Direct 529 contribution via **Ugift** (`P9K-40S` -> `https://www.ugift529.com/`).
     2. *Alternative*: 1-click **`$3 Tip` / `$5 Tip` / `$10 Tip`** consumable add-ons via Microsoft Store Checkout (`src/snip_and_mark/platform/win_store.py`).

4. **100% Offline & Zero Telemetry**
   - Make zero background network requests. Store settings (`%APPDATA%\SnipAndMark\settings.json`) and local crash logs (`%APPDATA%\SnipAndMark\logs\app.log`) strictly on disk. Diagnostics copied by `ReportIssueDialog` must never include screenshots, clipboard data, or PII.

5. **Windows 11 Smart App Control**
   - Never advise disabling Windows 11 Smart App Control. For local development and testing on Windows 11, run directly via `.\.venv\Scripts\pythonw.exe run.py`. Production distribution relies on Microsoft Store cloud signing of the `.msix`.

6. **Preserved UX & Canvas Invariants**
   - **Default Global Hotkey & Startup**: `Ctrl+`` (customizable in `WelcomeDialog` and `SettingsDialog` under `Suggested HotKeys:`; `Esc` cancels key capture cleanly; Windows Startup defaults to enabled for both unpackaged and MSIX installs).
   - **Overlay & Properties**: Unified Win32 `BitBlt` multi-monitor overlay (`SetWindowPos` physical bounds, Win32 per-monitor DPI mapping, spatially pruned `IUIAutomation` element detection with `35 ms` budget + `Tab` toggle), `InlineToolBar`, and `PropertiesBar` (`QFrame` with `WA_StyledBackground=True` matching the dark slate toolbar theme and horizontal scroll on narrow screens).
   - **Text & Comment Boxes (`T`, `Q`, `K`)**: Tight padding (`TEXT_PAD_X = 4.0`, `TEXT_PAD_Y = 2.5`), `Alt+Z` tight auto-fit, wrap-safe handle resizing (`resize_text_box_with_wrap_guard` auto-grows height when narrowed), exact zoomed fractional CSS font matching (`_apply_inline_editor_style`) to prevent inline editing font jumps, **`F2` Excel-style toggle** to enter/exit inline text editing on a selected text markup, and **3-step progressive `Esc`** from inline text editing (1st `Esc` commits text & keeps markup + active tool selected; 2nd `Esc` deselects & switches straight to `SELECT`; 3rd `Esc` copies snip to clipboard & exits overlay).
   - **Reopening Onboarding**: `"Welcome Guide..."` is directly accessible from both the System Tray right-click menu, the `?` hover/click menu, and `pythonw.exe run.py --welcome`.

---

## Development & Build Commands (Windows PowerShell)

```powershell
# 1. Fresh environment setup (Python 3.12 recommended)
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest pyinstaller

# 2. Run automated test suite
.\.venv\Scripts\python.exe -m pytest -v

# 3. Launch app locally (tray-first; add --welcome to show Welcome Guide immediately)
.\.venv\Scripts\pythonw.exe run.py

# 4. Regenerate Microsoft Store tiles & SnipAndMark.ico
.\.venv\Scripts\python.exe packaging\generate_store_assets.py

# 5. Build LGPLv3 --onedir dist + unsigned .msix (requires Windows 10/11 SDK makeappx.exe)
.\packaging\build_msix.ps1
```

---

## Codebase Map

| Path | Purpose |
|---|---|
| `run.py` / `src/snip_and_mark/app.py` | Tray-first app controller, single-instance pipe + Win32 mutex, hotkey, pin manager, support menu dispatch |
| `src/snip_and_mark/config/` | `links.py` (URLs, Ugift `P9K-40S`, Store Tip IDs), `settings.py`, `style.py` (14 tools + defaults), `logger.py` (offline rotating log + clipboard retry helper) |
| `src/snip_and_mark/platform/` | `win_hotkey.py`, `win_startup.py` (HKCU Run + MSIX check), `win_store.py` (PyWinRT `StoreContext` + `IInitializeWithWindow` consumable tip checkout) |
| `src/snip_and_mark/capture/` | `screen_capture.py` (Win32 `BitBlt` + per-monitor DPI), `uia_detect.py` (`IUIAutomation` hit-testing), `snip_overlay.py` (cross-monitor overlay + 8-handle resize) |
| `src/snip_and_mark/canvas/` | `scene.py`, `view.py`, `geometry.py`, `commands.py`, `items/` (`base.py`, `shapes.py`, `lines.py`, `freehand.py`, `text_items.py`, `callout.py`, `blur.py`) |
| `src/snip_and_mark/ui/` | `theme.py`, `icons.py`, `inline_toolbar.py`, `properties_bar.py`, `pin_window.py`, `editor_window.py`, `help_menu.py`, `help_dialogs.py`, `settings_dialog.py`, `welcome_dialog.py`, `assets/zack.png` |
| `packaging/` | `generate_store_assets.py`, `build_onedir.ps1`, `build_msix.ps1`, `msix/AppxManifest.xml`, `msix/Assets/` |
| `tests/` | `test_geometry.py`, `test_help_and_dialogs.py`, `test_scene_and_items.py`, `test_settings.py`, `test_ui_and_interactions.py` |
