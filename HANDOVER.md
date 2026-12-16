# Project Handover - Snip & Mark (`v1.1.0`)

**Updated:** December 16, 2026  
**Repository:** https://github.com/LoudClumsyNinja/snip-and-mark (`main` branch, tag `v1.0.0` at `7fa67bd`)  
**Microsoft Store Listing:** https://apps.microsoft.com/detail/9MXX4GD0S53C (`Store ID: 9MXX4GD0S53C`, Publisher: `Cyrenic Systems`)

---

## 1. Current Release Status

- **`v1.0.0` (LIVE in Microsoft Store):** Passed certification and published on `12/14/2026` (`CyrenicSystems.SnipMark`, `Version="1.0.0.0"`, LGPLv3 `--onedir` `.msix`, `38.89 MiB`). Tagged on GitHub as `v1.0.0`.
- **`v1.1.0` (Prepared for Store Submission 2):**
  - Added **Copy & Email Snip (`Ctrl+M`)** across `InlineToolBar`, `EditorWindow`, and `PinWindow` (`src/snip_and_mark/platform/win_email.py`), with PNG/JPEG format selection in **Customize App** (`SettingsDialog`) and right-click quick toggle on the Email button.
  - Added **Edit Last Snip & Recent Snips (Last 20)** (`src/snip_and_mark/config/history.py`): automatically caches the last 20 completed snips with full editable vector markups locally under `%APPDATA%\SnipAndMark\history\`, accessible from System Tray (`Edit Last Snip` / `Recent Snips`), the `?` menu, and the right-hand thumbnail panel inside `EditorWindow`.
  - Supports Classic Outlook (`/c ipm.note /a`), Thunderbird (`-compose`), New Outlook (`X-Unsent: 1` `.eml` via `ShellExecuteExW` ProgId dispatch), generic `.eml` desktop mail apps, and browser webmail (`mailto:` + Explorer file highlight + clipboard image).
  - Updated defaults & keyboard flow: default global hotkey is now ``Ctrl+` `` (with `Suggested HotKeys:` excluding `PrintScreen`), Windows startup defaults to enabled (unpackaged + `AppxManifest.xml` `StartupTask`), `Esc` now steps cleanly in 3 presses (exit text -> Select `V` -> Copy & exit), and `F2` toggles inline text editing on selected text markups like Excel.
  - Updated all Microsoft Store screenshots (including zoomed toolbar tour with `Email (Ctrl+M)` and `+ Leader` on Properties Bar) and built `dist\SnipAndMark_1.1.0.0_x64.msix`.
  - Enabled snipping directly over `EditorWindow` ("Edit Last Snip") and nested **snip-a-snip** capture (`SnipSessionController` stack up to 3 levels with Properties Bar & Toolbar auto-highlight rects, resume on cancel, clean teardown on finish).
  - Automated test suite: `57/57` tests passing (`.\.venv\Scripts\python.exe -m pytest -v`).

---

## 2. Live External Resources & Microsoft Store IDs

| Resource | Status | Value / URL |
|---|---|---|
| **Microsoft Store Listing** | Live (`v1.0.0`) | `https://apps.microsoft.com/detail/9MXX4GD0S53C` (`ms-windows-store://pdp/?productid=9MXX4GD0S53C`) |
| **Package Identity** | Wired in `AppxManifest.xml` | `Name="CyrenicSystems.SnipMark"`, `Publisher="CN=4E31A5B0-65EB-467C-9630-895C10858E65"`, `PublisherDisplayName="Cyrenic Systems"` |
| **Tip Jar ($3 / $2.99)** | Draft Complete (`Not submitted`) | `snip_mark_tip_3` / Store ID `9NXTM999XNG8` |
| **Tip Jar ($5 / $4.99)** | Draft Complete (`Not submitted`) | `snip_mark_tip_5` / Store ID `9P5GFNCZ7H69` |
| **Tip Jar ($10 / $9.99)** | Draft Complete (`Not submitted`) | `snip_mark_tip_10` / Store ID `9PKQ9XNSCMVC` |
| **GitHub Repo (Public)** | Live | `https://github.com/LoudClumsyNinja/snip-and-mark` |
| **Live Privacy Policy URL** | Live | `https://github.com/LoudClumsyNinja/snip-and-mark/blob/main/PRIVACY.md` |
| **Suggestion Form** | Live | `https://docs.google.com/forms/d/e/1FAIpQLSeje8gIcHunuRAAYfR3KuU4fuqZLwO3nGU1NM7WxDbgMZrRnQ/viewform` |
| **Issue Report Form** | Live | `https://docs.google.com/forms/d/e/1FAIpQLSdTtsToWCS_HNjuCTYR-L6qnOIfTENMZCKGzocShiXcdTQ7Aw/viewform` |
| **Support Email** | Live | `briankpaine@gmail.com` |
| **Ugift 529 Code** | Live (0% fee) | `P9K-40S` (`https://www.ugift529.com/`) |

---

## 3. Remaining Owner-Only Store Items

1. **Submit `v1.1.0` (`Submission 2`)**: Review and click **Submit to the Store** on `Submission 2` in Microsoft Partner Center once ready.
2. **Assign Payout & Tax Profile for Tip Jar Add-ons**: Once the new **Cyrenic Systems** business checking account is open, go to Partner Center **Account settings -> Payout and tax profile assignment** (`/assign`), link the completed U.S. **Tax profile** (`Seller: 97710290`) and new business **Payment profile** (`USD`), and then click **Submit to the Store** on the 3 already-completed Tip Jar add-on drafts (`9NXTM999XNG8`, `9P5GFNCZ7H69`, `9PKQ9XNSCMVC`).

---

## 4. Build & Release Commands (Windows PowerShell)

```powershell
# Run full automated test suite
.\.venv\Scripts\python.exe -m pytest -v

# Build LGPLv3 --onedir dist + unsigned .msix for Partner Center upload
.\packaging\build_msix.ps1

# Launch locally on desktop (never run from isolated agent shells)
& "c:\Projects\AntiGravity\Snip and Mark\.venv\Scripts\pythonw.exe" "c:\Projects\AntiGravity\Snip and Mark\run.py"
```
