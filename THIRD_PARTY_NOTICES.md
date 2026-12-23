# Third-party software

Shipped in the installer:

| Component | Licence |
|---|---|
| Python 3.12 | PSF-2.0 |
| Qt 6 and PySide6 (dynamically linked, replaceable in `python\Lib\site-packages\PySide6`) | LGPL-3.0 |
| faster-whisper, CTranslate2 | MIT |
| PyAV with FFmpeg libraries | BSD-3-Clause; FFmpeg LGPL/GPL |
| ONNX Runtime | MIT |
| NumPy | BSD-3-Clause |
| httpx, httpcore, h11, RapidFuzz, sounddevice / PortAudio, comtypes, pycaw, PyWinRT, screen-brightness-control | BSD / MIT |
| edge-tts | LGPL-3.0 |
| pywin32 | PSF-style |
| psutil | BSD-3-Clause |
| yt-dlp | Unlicense |
| uiautomation, huggingface_hub, tokenizers | Apache-2.0 |
| Space Grotesk, Inter, IBM Plex Sans Arabic | SIL OFL 1.1 |

Each Python package's own licence text is in its `*.dist-info` folder under `python\Lib\site-packages`.

Downloaded on the user's PC from the official source, not redistributed here:

| Component | Licence |
|---|---|
| [OpenRGB](https://openrgb.org) 1.1 | GPL-2.0-or-later |
| [PawnIO](https://pawnio.eu) 2.2.0 | GPL-2.0 with exceptions |
| Whisper `small` and `large-v3-turbo` models (CTranslate2 format) | MIT |
| NVIDIA cuBLAS 12 (NVIDIA GPUs only) | NVIDIA CUDA EULA |

The Lian Li hub driver (`astro_ai/rgb/slinf.py`) follows the protocol documented in OpenRGB's GPL source.
Product names belong to their owners; this project is not affiliated with any of them.
