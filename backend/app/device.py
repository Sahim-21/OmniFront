"""Reads this PC's hardware: RAM, CPU threads, NVIDIA graphics memory and free disk space."""

import functools
import re
import shutil
import subprocess
import sys
from pathlib import Path

import psutil

GIB = 1024 ** 3


@functools.lru_cache(maxsize=1)
def nvidia_gpu():
    """The NVIDIA card with the most memory as {name, vramGB}, or None.

    Other cards (AMD, Intel) are not detected yet; the recommendation then uses RAM only.
    """
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    cards = []
    for line in out.strip().splitlines():
        name, _, mib = line.rpartition(",")
        try:
            cards.append({"name": name.strip(), "vramGB": round(int(mib.strip()) / 1024, 1)})
        except ValueError:
            continue
    return max(cards, key=lambda c: c["vramGB"]) if cards else None


@functools.lru_cache(maxsize=1)
def nvidia_info():
    """The NVIDIA card (see nvidia_gpu) plus its driver version and the newest CUDA version that
    driver supports, e.g. {name, vramGB, driver: "576.02", cuda: "12.9"}, or None."""
    gpu = nvidia_gpu()
    exe = shutil.which("nvidia-smi")
    if not gpu or not exe:
        return None
    try:
        out = subprocess.run(
            [exe], capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        out = ""
    driver = re.search(r"Driver Version:\s*([\d.]+)", out)
    cuda = re.search(r"CUDA Version:\s*(\d+\.\d+)", out)
    return {**gpu, "driver": driver.group(1) if driver else None, "cuda": cuda.group(1) if cuda else None}


def disk_free_gb(path: Path):
    """Free space on the drive that holds `path` (or its nearest existing parent)."""
    path = Path(path)
    while not path.exists() and path.parent != path:
        path = path.parent
    try:
        return round(shutil.disk_usage(path).free / GIB, 1)
    except OSError:
        return None


def probe(models_dir: Path):
    mem = psutil.virtual_memory()
    return {
        "ramGB": round(mem.total / GIB, 1),
        "ramAvailableGB": round(mem.available / GIB, 1),
        "cores": psutil.cpu_count(),
        "physicalCores": psutil.cpu_count(logical=False),
        "gpu": nvidia_gpu(),
        "diskFreeGB": disk_free_gb(models_dir),
    }
