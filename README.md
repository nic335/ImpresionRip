# ImpresionRip

Professional fabric printing image processor for DTF/UV-DTF workflows. Built for the **Procolored VF13 Pro Panda** and compatible printers.

## Features

### Core Processing
- **Side-by-side preview** - Original and processed views with synchronized pan/zoom
- **Color to Transparency** - Select colors to make transparent with tolerance, feathering, and eyedropper
- **Advanced Halftone/Screening** - Round dots, lines, cross-hatch, Bayer, FM stochastic with multiple algorithms (AM, FM, Hybrid, Error Diffusion)
- **White Ink Underbase** - Dual channel (W1/W2) with choke/spread (VF13 Pro: W1=invaginate 0.20mm, W2=extend 0.20mm)
- **Ink Limiting** - Per-channel limits + total ink limit, UCR/GCR black generation
- **Linearization** - Per-channel calibration curves
- **ICC Color Management** - Profile loading, soft proofing, gamut warning
- **Image Enhancement** - Unsharp mask (edge-aware), bilateral/NLM noise reduction

### Production Features
- **Layout & Nesting** - Auto-nesting, step & repeat (grid/brick/hex), registration marks, bleed
- **Project Files** - Single `.irip` file with embedded image (base64) + all settings
- **Export** - PNG with transparency, channel separations (TIFF), print-ready PDF
- **Printer Profiles** - Built-in VF13 Pro Panda, F13 Pro presets with workflow wizard

### Workflow
- **Guided Setup Wizard** - 5-step printer configuration (Printer → ICC → White Ink → Resolution → Review)
- **Undo/Redo** - Full filter chain history
- **Presets** - Save/load filter, screening, and layout presets
- **Keyboard Shortcuts** - Professional workflow efficiency

## Installation

### 1. Install Python and Git (once)

You need **Python 3.10+** and **Git**. If you don't have them, run this in a Command Prompt or PowerShell, then close and reopen the window:

```cmd
winget install -e --id Python.Python.3.12 && winget install -e --id Git.Git
```

(Or download them from [python.org](https://www.python.org/downloads/) — tick **"Add python.exe to PATH"** — and [git-scm.com](https://git-scm.com/download/win).)

### 2. Download ImpresionRip and install its requirements

Open a **Command Prompt** in the folder where you want ImpresionRip (e.g. your Desktop) and run this one line:

```cmd
git clone https://github.com/nic335/ImpresionRip && cd ImpresionRip && python -m pip install -r requirements.txt
```

Git may ask you to sign in to GitHub the first time.

<details>
<summary>Same thing step by step (works in PowerShell too)</summary>

```cmd
git clone https://github.com/nic335/ImpresionRip
cd ImpresionRip
python -m pip install -r requirements.txt
```
</details>

### 3. Run it

Double-click **`start.bat`** in the `ImpresionRip` folder, or from a command line in that folder:

```cmd
python -m impresionrip.main
```

### Experimental modern interface (Qt)

A new interface is being built alongside the classic one: one big canvas with a
draggable **before | after** divider, dockable Filters and History panels, dark/light theme.
Double-click **`start_qt.bat`**, or:

```cmd
python -m impresionrip.qt_ui
```

Shortcuts: `B` / `S` / `A` before / split / after, `V` cycle, `G` preview on garment color,
`Ctrl+0` fit, `Ctrl+1` 100%, wheel to zoom, drag to pan, `Esc` stop picking colors.

### Updating

Double-click **`update.bat`** (runs `git pull`). If an update adds new requirements, run the install again:

```cmd
python -m pip install -r requirements.txt
```

### Requirements
- Python 3.10+
- dearpygui >= 1.11.0
- pillow >= 10.0.0
- numpy >= 1.24.0
- imageio >= 2.31.0
- colour-science >= 0.3.16
- networkx >= 3.2
- scikit-image >= 0.21.0
- scipy >= 1.11.0

### Optional (AI Background Removal)
```cmd
python -m pip install rembg onnxruntime
```

## Quick Start

1. **Launch** the application
2. **Open an image** (File → Open Image or Ctrl+O)
3. **Run the VF13 Pro Panda Wizard** (Printer → VF13 Pro Panda Setup)
4. **Adjust filters** in the right panel:
   - Color Transparency: Click "Eyedropper" then click on image to remove background
   - Halftone: Add CMYK preset, adjust LPI/angle
   - White Ink: Verify W1/W2 choke/spread settings
5. **Export** as PNG with transparency (File → Export PNG or Ctrl+E)

## VF13 Pro Panda Optimized Settings

The built-in profile includes:

| Setting | Value |
|---------|-------|
| Print Width | 300mm (11.8") |
| Resolution | 720×1440 DPI (16-pass) / 1440×1440 DPI (8-pass) |
| Ink Channels | C, M, Y, K, W1, W2, V1–V6 |
| Print Sequence | W1 → W2 → C → M → Y → K → V1–V6 |
| White Choke | W1: Invaginate 0.20mm |
| White Spread | W2: Extend 0.20mm |
| Screening | Hybrid, 85 LPI, CMYK angles |
| Ink Limits | Total 300%, W1/W2 80%, Varnish 50% |

## Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| Ctrl+N | New image |
| Ctrl+O | Open image |
| Ctrl+S | Save project |
| Ctrl+Shift+O | Open project |
| Ctrl+E | Export PNG |
| Ctrl+Z / Ctrl+Y | Undo / Redo |
| Space + Drag | Pan view |
| Mouse Wheel | Zoom |
| Middle Click + Drag | Pan |

## Project Structure

```
ImpresionRip/
├── src/
│   ├── main.py                 # Entry point
│   ├── ui/                     # Dear PyGui UI
│   │   ├── main_window.py      # Main application window
│   │   ├── image_view.py       # Pan/zoom image views
│   │   ├── controls.py         # Filter control panels
│   │   ├── project_dialog.py   # File dialogs & workflow wizard
│   │   └── layout_view.py      # Nesting/layout view
│   ├── core/                   # Core processing
│   │   ├── image_model.py      # Image data model
│   │   ├── project.py          # Project I/O (.irip)
│   │   ├── filters/            # Image filters
│   │   ├── color_management.py # ICC profiles
│   │   ├── printer_profiles.py # Printer presets
│   │   ├── layout.py           # Nesting engine
│   │   └── export.py           # Export functions
│   └── utils/                  # Utilities
├── resources/
│   └── printer_presets/        # Printer JSON profiles
├── tests/                      # Unit tests
└── requirements.txt
```

## Building Executable

```bash
pip install pyinstaller
pyinstaller build.spec
```

Output: `dist/ImpresionRip.exe`

## Testing

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

## License

MIT License - See LICENSE file for details.

## Support

- Issues: https://github.com/nic335/ImpresionRip/issues
- Procolored VF13 Pro Support: https://support.procolored.com/

---

*Designed for professional DTF/UV-DTF printing workflows*