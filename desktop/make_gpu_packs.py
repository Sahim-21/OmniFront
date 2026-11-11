"""Builds the downloadable NVIDIA GPU pack for the small ("download") installer.

  python desktop/make_gpu_packs.py --ollama E:/OmniRAG-build/ollama --out E:/OmniRAG-build-gpu/gpu-packs

Takes Ollama's lib/ollama/cuda_v12 folder, zips its files (at the zip's root), and writes:
  <out>/cuda_v12.zip      the file the app downloads (host this, or give it to testers on a stick)
  <out>/manifest.json     a human-readable description (the app doesn't read it)
and returns the "pin" the installer ships as <install>/ollama/gpu-pack.json: size, SHA-256 and the
Ollama version, so the app only accepts exactly this file.
"""

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

PACK = "cuda_v12"


def ollama_version(exe: Path) -> str:
    """Asks the bundled ollama.exe which version it is, by starting it briefly on a spare port."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{port}", OLLAMA_MODELS=tempfile.mkdtemp(prefix="omnirag-ver-"))
    proc = subprocess.Popen([str(exe), "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=2) as resp:
                    return json.load(resp)["version"]
            except OSError:
                time.sleep(0.5)
    finally:
        proc.kill()
    sys.exit(f"Couldn't read the version of {exe}")


def build_pack(ollama_dir: Path, out: Path) -> dict:
    source = ollama_dir / "lib" / "ollama" / PACK
    if not (source / "ggml-cuda.dll").is_file():
        sys.exit(f"{source} has no ggml-cuda.dll. Point --ollama at the unzipped Ollama release folder.")
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{PACK}.zip"
    unpacked = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(p for p in source.rglob("*") if p.is_file()):
            z.write(f, f.relative_to(source).as_posix())
            unpacked += f.stat().st_size
    digest = hashlib.sha256()
    with open(target, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    pin = {
        "pack": PACK, "file": target.name, "bytes": target.stat().st_size, "unpackedBytes": unpacked,
        "sha256": digest.hexdigest(), "ollama": ollama_version(ollama_dir / "ollama.exe"),
    }
    (out / "manifest.json").write_text(json.dumps({"version": 1, "packs": {PACK: pin}}, indent=2), encoding="utf-8")
    print(f"GPU pack: {target} ({pin['bytes'] / 1e6:.0f} MB zipped, {unpacked / 1e6:.0f} MB unpacked, Ollama {pin['ollama']})")
    return pin


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ollama", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    print(json.dumps(build_pack(args.ollama, args.out), indent=2))
