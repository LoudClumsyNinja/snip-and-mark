# Snip & Mark

A Windows desktop snipping and editable vector markup tool with fast hotkey capture, inline annotation, and always-on-top screen pinning.

## Features

- **System Tray + Global Hotkey Capture** (default `Ctrl+Alt+A`, customizable in Settings):
  - Multi-monitor DPI-aware frozen screen overlay with crosshair guides, physical pixel dimension badge, and **4x magnifier loupe** with live `#RRGGBB` color readout.
- **Editable Vector Markups**:
  - **Callout (`Q`)**: Arrowhead + elbow leader + auto-sizing comment box. Click or drag to place; drag the box independently while keeping arrowheads pinned; right-click to add/remove extra leader arrows.
  - **Revision Cloud (`C`) & Cloud+ (`K`)**: Outward-scalloped revision clouds and Cloud+ (cloud connected via elbow leader to an editable comment box).
  - **Highlight Infill on Shapes & Clouds**: Toggle **Fill** + **Highlight** (true Multiply blend mode so dark text underneath stays crisp) and toggle **Border** off for borderless highlight shapes.
  - **Vector Shapes & Lines**: Rectangle (`R`), Ellipse (`E`), Arrow (`A`), Line (`L`), Polyline (`N`), Freehand Pen (`P`), True Highlighter (`H`), Text Box (`T`).
  - **Auto-Numbered Sequence Pins (`S`)**: Stamps `1, 2, 3...` circular badges (double-click to edit, adjustable counter).
  - **Blur / Pixelate / Redact (`B`)**: Live pixelation, Gaussian blur, or solid redaction that updates automatically if moved or resized.
- **Per-Tool Persistent Defaults**:
  - Customize stroke, fill, highlight mode, font, arrow size, or blur strength in the Properties Bar and click **Set as Default** (or right-click any markup -> *Set as Default for ...*).
- **Auto-Expanding Overflow Canvas**:
  - Place callouts outside the screenshot edges; exported/copied images automatically expand only the overflowing sides with your chosen Margin Background (`White`, `Transparent`, or `Dark`).
- **Pin to Screen (`Ctrl+P`)**:
  - Float annotated snips always-on-top; scroll to scale, `Ctrl+Scroll` to adjust opacity, right-click to **Edit Markups in Editor** with all vector items intact.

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
| `Ctrl+Alt+A` | Global capture snip (configurable in Settings) |
| `V` | Select / Edit handles & move |
| `Q` | Callout (Arrow + Comment) |
| `C` / `K` | Revision Cloud / Cloud+ |
| `A` / `L` / `N` | Arrow / Line / Polyline |
| `R` / `E` | Rectangle / Ellipse |
| `H` / `P` | Highlighter / Freehand Pen |
| `T` / `S` / `B` | Text Box / Sequence Pin / Blur & Redact |
| `Ctrl+C` | Copy annotated image to clipboard |
| `Ctrl+S` | Save PNG / JPEG |
| `Ctrl+P` | Pin floating snip to screen |
| `Ctrl+D` / `Alt+Drag` | Duplicate selected markup(s) |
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
