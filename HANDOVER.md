# Project Handover — Snip & Mark (`v1.0.0`)

**Prepared:** November 29, 2026  
**Repository:** https://github.com/LoudClumsyNinja/snip-and-mark (`main` branch)  
**Purpose:** Everything a fresh agent on a new Windows 11 PC needs to pick up seamlessly and finish submitting **Snip & Mark** to the Microsoft Store.

---

## 1. Current Status Snapshot

- **Core App & Polish:** Feature-complete and post-audit hardened (`41/41` `pytest` tests passing in `0.97s`, **0** third-party competitor trademarks across the entire repo & Store PNGs).
- **Pre-Launch Swarm Audit Fixes Completed:**
  - Store badges (`packaging/msix/Assets/*.png`, including `.scale-100`/`.scale-200` and unplated taskbar target sizes) + multi-size `SnipAndMark.ico` fixed with `setPixelSize()` (zero text clipping).
  - LGPLv3 `--onedir` build script (`packaging/build_onedir.ps1`), root MIT `LICENSE`, expanded `THIRD_PARTY_NOTICES.md` (`PySide6` + `shiboken6` `v6.12.0` + DLL inventory + source links), and synced `pyproject.toml` (`1.0.0`).
  - Mixed-DPI multi-monitor capture/Pin alignment, `crop_rect` overflow export fix (no leaked surrounding desktop pixels), 64-bit Win32 GDI checks, `35 ms` UIA hover time budget, per-user single-instance `QLocalServer` + Win32 `CreateMutexW`, verified clipboard retry helper, scrollable `PropertiesBar`, and resilient offline logging (`qInstallMessageHandler` + `threading.excepthook`).
  - Inline text UX fixes: `4×2.5 px` box padding, `Alt+Z` tight box fit, wrap-safe resize guards, exact CSS fractional font-size scaling while editing inline, and **2-step `Esc`** after text edits.
  - College fund support UX: illustrated circular portrait (`src/snip_and_mark/ui/assets/zack.png`), zero `"Donate"` wording, zero age reference, preferred **Ugift (`P9K-40S`)**, and alternative **`$3` / `$5` / `$10` 1-click Tip Jar** integrated with PyWinRT `StoreContext` (`src/snip_and_mark/platform/win_store.py`).
- **External Setup Progress:**
  - **Step 1 (Google Forms):** Completed & published (`Anyone with the link`).
  - **Step 2 (GitHub Repo):** Completed & pushed to `LoudClumsyNinja/snip-and-mark` (`PRIVACY.md` & Releases URLs live and wired in `links.py`).
  - **Step 3 (Microsoft Partner Center):** Account registration & developer onboarding **completed**. User stopped right at `https://partner.microsoft.com/en-US/dashboard/apps-and-games/overview` (*Apps and games — Overview*) to switch to a new PC.

---

## 2. Live External Resources & Credentials Map

| Resource | Status | Value / URL |
|---|---|---|
| **GitHub Repo (Public)** | Live | `https://github.com/LoudClumsyNinja/snip-and-mark` (Owner: `LoudClumsyNinja`) |
| **Live Privacy Policy URL** | Live | `https://github.com/LoudClumsyNinja/snip-and-mark/blob/main/PRIVACY.md` |
| **GitHub Releases URL** | Live | `https://github.com/LoudClumsyNinja/snip-and-mark/releases` |
| **Suggestion Form** | Live (Anyone w/ link) | `https://docs.google.com/forms/d/e/1FAIpQLSeje8gIcHunuRAAYfR3KuU4fuqZLwO3nGU1NM7WxDbgMZrRnQ/viewform` |
| **Issue Report Form** | Live (Anyone w/ link) | `https://docs.google.com/forms/d/e/1FAIpQLSdTtsToWCS_HNjuCTYR-L6qnOIfTENMZCKGzocShiXcdTQ7Aw/viewform` |
| **Support Email** | Live | `briankpaine@gmail.com` |
| **Ugift 529 Code** | Live | `P9K-40S` (`https://www.ugift529.com/`) |
| **Partner Center Dashboard** | Ready for App Reserve | `https://partner.microsoft.com/en-US/dashboard/apps-and-games/overview` |

---

## 3. Remaining Placeholders (Only 5 Values Left!)

1. `packaging/msix/AppxManifest.xml` (lines 11–12, 18):
   - `Name="YOUR_PARTNER_CENTER_APP_IDENTITY"` → replace with Partner Center **Package/Identity/Name** (MSIX `makeappx.exe` rejects underscores).
   - `Publisher="CN=YOUR_PUBLISHER_ID"` → replace with Partner Center **Package/Identity/Publisher**.
   - Confirm `PublisherDisplayName="Brian Paine"` matches the Partner Center **Package/Properties/PublisherDisplayName**.
2. `src/snip_and_mark/config/links.py` (lines 24–26):
   - `STORE_TIP_3_ID = "YOUR_STORE_TIP_3_ID"` → `$3` Consumable Add-on Store ID from Partner Center.
   - `STORE_TIP_5_ID = "YOUR_STORE_TIP_5_ID"` → `$5` Consumable Add-on Store ID from Partner Center.
   - `STORE_TIP_10_ID = "YOUR_STORE_TIP_10_ID"` → `$10` Consumable Add-on Store ID from Partner Center.

---

## 4. Exact Step-by-Step Continuation Plan on the New PC

### Phase A: Local Bootstrap on New PC
```powershell
git clone https://github.com/LoudClumsyNinja/snip-and-mark.git
cd snip-and-mark
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest pyinstaller
.\.venv\Scripts\python.exe -m pytest -v
```
Install the **Windows 11 SDK** (provides `makeappx.exe` and Windows App Certification Kit / WACK — currently not installed on the old PC):
```powershell
winget install Microsoft.WindowsSDK.10.0.26100
```

### Phase B: Partner Center App Reservation & Tip Jar Add-Ons
On `https://partner.microsoft.com/en-US/dashboard/apps-and-games/overview`:
1. Click **New product → MSIX or PWA app**, reserve the name **`Snip & Mark`** (avoid third-party trademarks if picking an alternate).
2. Open **Product management → Product identity**, copy **Package/Identity/Name**, **Package/Identity/Publisher**, and **PublisherDisplayName**, and update `packaging/msix/AppxManifest.xml`.
3. Under the app's **Add-ons** section, create **3 Developer-managed Consumable Add-ons**:
   - `Tip Jar ($3)` (`snip_mark_tip_3`, price tier `$2.99` or `$3`, Developer-managed consumable)
   - `Tip Jar ($5)` (`snip_mark_tip_5`, price tier `$4.99` or `$5`, Developer-managed consumable)
   - `Tip Jar ($10)` (`snip_mark_tip_10`, price tier `$9.99` or `$10`, Developer-managed consumable)
   - Copy each generated Microsoft **Store ID** into `STORE_TIP_3_ID`, `STORE_TIP_5_ID`, `STORE_TIP_10_ID` in `src/snip_and_mark/config/links.py`.
   - Confirm the user's **Payout & Tax profile** in Partner Center is verified before publishing paid consumable add-ons.
4. *(Optional Enhancement)* Check `src/snip_and_mark/ui/help_dialogs.py` line ~190 (`Check for Updates`): consider wiring the reserved Store Product ID (`ms-windows-store://pdp/?productid=<APP_STORE_ID>`) instead of generic `ms-windows-store://updates` if desired, and optionally download/ship offline `LGPL-3.0.txt` & `GPL-3.0.txt` in `packaging\licenses\` copied by `build_onedir.ps1`.

### Phase C: Build `.msix`, Run WACK & Verify
1. Commit/verify code and run `.\.venv\Scripts\python.exe -m pytest -v` (`100%` pass).
2. Build unsigned Store `.msix` (Microsoft Store cloud-signs on upload, resolving Smart App Control for Store installs):
   ```powershell
   .\packaging\build_msix.ps1
   ```
   *(Verify PyInstaller bundles `winrt`, `PySide6`, `shiboken6`, `PIL`, `comtypes`, and `src\snip_and_mark\ui\assets\zack.png` cleanly by temporarily self-signing a test copy or running `dist\SnipAndMark\SnipAndMark.exe` and running **Windows App Cert Kit** (`appcertui.exe`).)*
3. Take clean high-DPI **Store Listing screenshots** (16:9 / 1366×768+ PNGs showing snip auto-highlight + 4× loupe, Callouts/Cloud+/Highlights in inline overlay, floating Pin zoom, and Support dialog).

### Phase D: Store Submission & Tag `v1.0.0`
1. In Partner Center Submission:
   - **Pricing & Availability:** **Free** (`$0.00`).
   - **Age Ratings:** Complete IARC questionnaire (utility tool, zero violence/sensitive content; note optional external links / in-app purchases).
   - **Properties & Policies:** Set **Privacy Policy URL** to `https://github.com/LoudClumsyNinja/snip-and-mark/blob/main/PRIVACY.md`. Fill the **Policy 10.8 / runFullTrust** reviewer notes clearly: explain Snip & Mark needs `runFullTrust` for global desktop capture + hotkey + UIA region detection + local `--onedir` Qt6 runtime, and that `Support Zack's College Fund` offers strictly voluntary support via an external 529 gifting platform (`Ugift529.com`) and optional Microsoft Store consumable add-ons with zero paywalled features.
   - **Packages:** Upload `packaging\SnipAndMark_1.0.0.0_x64.msix`.
   - **Store Listings:** Upload screenshots + description with **zero third-party competitor mentions**.
2. Submit for Store certification, and once approved/published, tag `v1.0.0` on GitHub (`git push`) with optional portable `.zip` release!

---

## 5. Key Decisions Log (Do Not Revisit Without Asking User)
- **Public MIT GitHub repo** (`LoudClumsyNinja/snip-and-mark`) chosen so `PRIVACY.md` and future Releases/Winget updates work publicly without 404s.
- **Keep old `.spec` files untouched?** Old `SnipAndMark*.spec` files in root are already `.gitignore`d (`.venv` & legacy `.exe` binaries were NOT pushed to GitHub). Only `packaging/build_onedir.ps1` (writing to `build/`) is used going forward.
- **No external cash-app links** (removed Ko-fi 404); only **Ugift (`P9K-40S`)** + **Microsoft Store Checkout `$3 / $5 / $10` Tip Jar** remain.
- **Zack branding** uses the custom illustrated portrait (`zack.png`) with zero `"Donate"` phrasing and zero age/birth-year details.
