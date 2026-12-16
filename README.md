# Snip & Mark

A 100% free, 100% offline Windows desktop snipping and editable vector markup tool with fast hotkey capture, inline annotation, one-click Copy & Email, and always-on-top screen pinning.

**Microsoft Store:** [Download Snip & Mark on Microsoft Store](https://apps.microsoft.com/detail/9MXX4GD0S53C)

## Features

- **System Tray + Global Hotkey Capture** (default ``Ctrl+` ``, customizable in Settings, auto-starts with Windows by default):
  - Multi-monitor DPI-aware frozen screen overlay with crosshair guides, physical pixel dimension badge, and **4x magnifier loupe** with live `#RRGGBB` color readout.
  - Moveable floating toolbar and properties bar (drag the left grip anywhere; double-click to reset).
- **Editable Vector Markups**:
  - **Callout (`Q`) & Text Box (`T`)**: Arrowhead + elbow leader + auto-sizing comment box, interactive multi-leader arrows (`+ Leader` / `- Leader`), Left/Center/Right text alignment, up to `144 pt` font size, and free rotation on Text Boxes (`Shift` snaps in 15° steps).
  - **Revision Cloud (`C`) & Cloud+ (`K`)**: Outward-scalloped revision clouds and Cloud+ (cloud connected via elbow leader to an editable comment box).
  - **Highlight Infill on Shapes & Clouds**: Toggle **Fill** + **Highlight** (true Multiply blend mode so dark text underneath stays crisp) and toggle **Border** off for borderless highlight shapes.
  - **Vector Shapes & Lines**: Rectangle (`R`), Ellipse (`E`), Arrow (`A`), Line (`L`), Polyline (`N`), Freehand Pen (`P`), True Highlighter (`H`).
  - **Auto-Numbered Sequence Pins (`S`)**: Stamps `1, 2, 3...` circular badges (double-click to edit, adjustable counter).
  - **Blur / Pixelate / Redact (`B`)**: Live pixelation, Gaussian blur, or solid redaction that updates automatically if moved or resized.
  - **Fast Editing Workflow**: `Ctrl+Drag` duplicates any markup in place, `Shift+Drag` locks movement strictly horizontal or vertical (toggleable mid-drag), `F2` toggles inline text editing on any selected text box or callout (like Excel), and `Esc` steps cleanly out of text editing -> Select (`V`) -> Copy & exit.
- **Per-Tool Persistent Defaults**:
  - Customize stroke, fill, highlight mode, font, arrow size, or blur strength in the Properties Bar and click **Set as Default** (or right-click any markup -> *Set as Default for ...*).
- **Auto-Expanding Overflow Canvas**:
  - Place callouts outside the screenshot edges; exported/copied images automatically expand only the overflowing sides with your chosen Margin Background (`White`, `Transparent`, or `Dark`).
- **Copy & Email Snip (`Ctrl+M`)**:
  - One click copies your annotated snip to the clipboard, saves a clean PNG or JPEG copy, and opens a new draft email in your default Windows email app with the snip attached (right-click the Email button or open Customize App to choose PNG vs. JPEG).
- **Edit Last Snip & Recent Snips (Last 20)**:
  - Every completed snip (Copy, Save, Email, or Pin) saves its editable vector markups locally (up to the last 20 snips). Right-click the System Tray icon (`Edit Last Snip` or `Recent Snips`) or click `? -> Edit Last Snip / Recent Snips...` anytime to modify existing markups or add new ones without re-snipping.
- **Pin to Screen (`Ctrl+P`)**:
  - Float annotated snips always-on-top right in place; scroll to scale (`10%` to `400%`), `Ctrl+Scroll` to adjust opacity, right-click to **Edit Markups in Editor** with all vector items intact.

## Quick Start

```powershell
.\.venv\Scripts\python.exe run.py
```

Or run as a module:

```powershell
$env:PYTHONPATH="src"; .\.venv\Scripts\python.exe -m snip_and_mark
```

## Shortcuts

| Shortcut | Action |
|---|---|
| ``Ctrl+` `` | Global capture snip (configurable in Settings) |
| `V` / `Esc` | Select / Edit handles & move (`Esc`: exit text -> Select -> Copy & exit) |
| `F2` | Enter or exit inline text editing on selected text box / callout |
| `Q` | Callout (Arrow + Comment) |
| `C` / `K` | Revision Cloud / Cloud+ |
| `A` / `L` / `N` | Arrow / Line / Polyline |
| `R` / `E` | Rectangle / Ellipse |
| `H` / `P` | Highlighter / Freehand Pen |
| `T` / `S` / `B` | Text Box / Sequence Pin / Blur & Redact |
| `Ctrl+C` | Copy annotated image to clipboard |
| `Ctrl+S` | Save PNG / JPEG |
| `Ctrl+M` | Copy snip & attach PNG/JPEG to a new draft email |
| `Ctrl+P` | Pin floating snip to screen |
| `Ctrl+Drag` / `Ctrl+D` | Duplicate markup(s) (hold `Shift` to lock horizontal/vertical) |
| `Shift+Drag` | Move selected markup(s) straight horizontally or vertically |
| `Alt+Z` | Fit selected text / comment box tightly to text |
| `Ctrl+Z` / `Ctrl+Y` | Undo / Redo |
| `Arrow` / `Shift+Arrow` | Nudge selected markup(s) by 1 px / 10 px |
| `Space+Drag` / `Ctrl+Wheel` | Pan / Zoom canvas |

## Running Tests

```powershell
$env:QT_QPA_PLATFORM="offscreen"
.\.venv\Scripts\python.exe -m pytest -v
```

## Packaging & Distribution (`--onedir` & MSIX)

Build the LGPLv3-friendly `--onedir` distribution (dynamically linking PySide6/Qt 6 shared libraries, generating the `.ico` and Microsoft Store assets, bundling `zack.png`, and copying `LICENSE`, `PRIVACY.md`, and `THIRD_PARTY_NOTICES.md`):

```powershell
.\packaging\build_onedir.ps1
```

Build an unsigned Microsoft Store `.msix` package (requires Windows 10/11 SDK `makeappx.exe` and real Partner Center Identity/Publisher values in `packaging\msix\AppxManifest.xml`):

```powershell
.\packaging\build_msix.ps1
```
