"""Build astro_ai/ui/assets/app-icon.ico from app-icon.svg (all Windows sizes).

Run:  python tools/make_icon.py
ICO entries hold PNG data (supported since Windows Vista), rendered by Qt.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "astro_ai" / "ui" / "assets"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def render_png(svg: Path, size: int) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(str(svg)).render(p)
    p.end()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def build_ico(images: list[tuple[int, bytes]]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        s = 0 if size >= 256 else size  # 0 means 256 in the ICO directory
        entries += struct.pack("<BBBBHHII", s, s, 0, 0, 1, 32, len(png), offset)
        blobs += png
        offset += len(png)
    return header + entries + blobs


def main() -> int:
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication(sys.argv)  # noqa: F841  (Qt needs an app for painting)
    svg = ASSETS / "app-icon.svg"
    images = [(s, render_png(svg, s)) for s in SIZES]
    (ASSETS / "app-icon.ico").write_bytes(build_ico(images))
    (ASSETS / "app-icon-256.png").write_bytes(images[-1][1])
    print("wrote", ASSETS / "app-icon.ico")
    return 0


if __name__ == "__main__":
    sys.exit(main())
