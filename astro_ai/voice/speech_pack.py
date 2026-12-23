"""The big speech files, fetched once on first use instead of being shipped in the installer.

Every file is pinned to an exact revision and hash. "small" runs on any PC; the accurate model
and NVIDIA's cuBLAS are only fetched when the PC has an NVIDIA GPU.
"""
from __future__ import annotations

import logging
import site
import sys
import zipfile
from pathlib import Path
from typing import Callable

from ..config import data_dir, local_model_dir
from ..core.download import fetch

log = logging.getLogger(__name__)

MODELS: dict[str, tuple[str, list[tuple[str, int, str]]]] = {
    "small": ("Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120", [
        ("config.json", 2370, "e5047537059bd8f182d9ca64c470201585015187"),
        ("tokenizer.json", 2203239, "7818adb6de9fa3064d3ff81226fdd675be1f6344"),
        ("vocabulary.txt", 459861, "c9074644d9d1205686f16d411564729461324b75"),
        ("model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671")]),
    "large-v3-turbo": ("dropbox-dash/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", [
        ("config.json", 2263, "0351d1d6870005e865747b781b5d7c23ea0459cd"),
        ("preprocessor_config.json", 340, "931c77a740890c46365c7ae0c9d350ba3cca908f"),
        ("tokenizer.json", 2710337, "17456db595adc78a973f97d69d8cb50bc87c0b1c"),
        ("vocabulary.json", 1068114, "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
        ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da")]),
}
CUBLAS = ("https://files.pythonhosted.org/packages/20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/"
          "nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl", 553162896,
          "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661")
CUBLAS_DLLS = ("cublas64_12.dll", "cublasLt64_12.dll")


def cuda_dir() -> Path:
    return data_dir() / "cuda"


def cuda_dirs() -> list[Path]:
    """Folders holding NVIDIA's libraries: the pip wheels of a source install, or our download."""
    roots = [Path(p) for p in site.getsitepackages()] + [Path(sys.prefix) / "Lib" / "site-packages"]
    found = [d for root in roots for d in (root / "nvidia").glob("*/bin")]
    return list(dict.fromkeys(found + ([cuda_dir()] if cuda_dir().is_dir() else [])))


def has_cuda_libs() -> bool:
    return any((d / CUBLAS_DLLS[0]).is_file() and (d / CUBLAS_DLLS[1]).is_file() for d in cuda_dirs())


def ensure_model(name: str, progress: Callable[[int], None] | None = None, cancel=None) -> None:
    """progress(percent). Models without a pin (chosen by hand) are left to faster-whisper."""
    if name not in MODELS or local_model_dir(name):
        return
    base, files = MODELS[name]
    folder = data_dir() / "models" / f"faster-whisper-{name}"
    total, done = sum(size for _, size, _ in files), 0
    for fname, size, digest in files:     # model.bin comes last: it marks the folder as complete
        start = done
        fetch(f"https://huggingface.co/{base}/{fname}", folder / fname, digest,
              (lambda n, s=start: progress(int((s + n) * 100 / total))) if progress else None, cancel)
        done += size
    log.info("speech model %s downloaded", name)


def ensure_cuda(progress: Callable[[int], None] | None = None, cancel=None) -> None:
    if has_cuda_libs():
        return
    url, size, digest = CUBLAS
    wheel = fetch(url, cuda_dir().parent / "downloads" / "cublas.whl", digest,
                  (lambda n: progress(int(n * 100 / size))) if progress else None, cancel)
    tmp = data_dir() / "cuda.part"
    tmp.mkdir(exist_ok=True)
    with zipfile.ZipFile(wheel) as z:
        for info in z.infolist():
            name = Path(info.filename).name
            if name in CUBLAS_DLLS or "license" in name.lower():
                with z.open(info) as src, (tmp / name).open("wb") as dst:
                    while chunk := src.read(1 << 20):
                        dst.write(chunk)
    tmp.rename(cuda_dir())
    wheel.unlink(missing_ok=True)
    log.info("NVIDIA libraries ready")
