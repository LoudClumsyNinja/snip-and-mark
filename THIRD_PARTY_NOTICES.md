# Third-Party Open-Source Notices

Snip & Mark is licensed under the MIT License (see `LICENSE`) and includes/dynamically links against the following open-source software:

## PySide6 / Qt 6 & shiboken6 (v6.12.0)
- **License:** GNU Lesser General Public License v3.0 (LGPLv3) and GNU General Public License v3.0 (GPLv3)
- **Full License Texts:**
  - LGPLv3: https://www.gnu.org/licenses/lgpl-3.0.txt (https://www.gnu.org/licenses/lgpl-3.0.html)
  - GPLv3: https://www.gnu.org/licenses/gpl-3.0.txt (https://www.gnu.org/licenses/gpl-3.0.html)
- **Exact Source Code (v6.12.0):**
  - PySide6 & shiboken6 v6.12.0: https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.12.0 and https://pypi.org/project/PySide6/6.12.0/
  - Qt 6.12.0 source archives: https://download.qt.io/official_releases/qt/6.12/6.12.0/single/ and https://code.qt.io/cgit/qt/
- **Bundled Shared Libraries & Plugins (`_internal\PySide6\` and `_internal\shiboken6\`):**
  - `PySide6`: `pyside6.abi3.dll`, `Qt6Core.dll`, `Qt6Gui.dll`, `Qt6Widgets.dll`, `Qt6Network.dll`, `Qt6OpenGL.dll`, `Qt6Pdf.dll`, `Qt6Qml.dll`, `Qt6QmlMeta.dll`, `Qt6QmlModels.dll`, `Qt6QmlWorkerScript.dll`, `Qt6Quick.dll`, `Qt6Svg.dll`, `Qt6VirtualKeyboard.dll`, `opengl32sw.dll`, `QtCore.pyd`, `QtGui.pyd`, `QtWidgets.pyd`, `QtNetwork.pyd`, and plugins under `_internal\PySide6\plugins\` (`platforms\`, `styles\`, `imageformats\`, `iconengines\`, `tls\`, `networkinformation\`, `platforminputcontexts\`, `generic\`).
  - `shiboken6`: `shiboken6.abi3.dll`, `Shiboken.pyd`.
- **LGPLv3 Section 4(d) Relinking / Library Replacement & Written Offer Notice:**
  - Snip & Mark is distributed as a `--onedir` package dynamically linking unmodified PySide6, shiboken6, and Qt 6 shared libraries so users may inspect, modify, or replace those shared libraries with compatible versions as permitted under LGPLv3 Section 4(d). Modification of the LGPL-covered libraries and reverse engineering for debugging such modifications are permitted to the extent required by LGPLv3.
  - A copy of the corresponding source code for the PySide6/shiboken6/Qt 6 libraries used in this build is available via the official Qt/PyPI links above, or upon written request to `briankpaine@gmail.com`.

## Python (v3.12)
- **License:** Python Software Foundation License Version 2 (PSF-2.0)
- **Source & Info:** https://www.python.org/

## Pillow (v13.0.0)
- **License:** MIT-CMU / Historical Permission Notice and Disclaimer (HPND)
- **Source & Info:** https://python-pillow.org/

## comtypes (v1.5.0)
- **License:** MIT License
- **Source & Info:** https://github.com/enthought/comtypes

## PyWinRT (`winrt-runtime`, `winrt-Windows.Foundation`, `winrt-Windows.Services.Store`)
- **License:** MIT License
- **Source & Info:** https://github.com/pywinrt/pywinrt
