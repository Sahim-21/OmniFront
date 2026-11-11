"""Builds the OmniRAG Windows installer (Tauri + NSIS) from the parts built before it:

  1. the packaged backend      backend/packaging/build_backend.py  -> <out>/dist/omnirag-backend
  2. Ollama, unzipped from its official Windows release           -> <out>/ollama
  3. this script: stages Ollama (without CUDA 13, see below) and runs `tauri build`

  backend/.venv/Scripts/python desktop/build_desktop.py --out E:/OmniRAG-build

Everything large (Rust's build output, the staged files, the installer) goes in --out on E:,
because D: is nearly full. The installer ends up in
  <out>/cargo-target/release/bundle/nsis/OmniRAG_<version>_x64-setup.exe

Ollama: we ship its processor libraries, Vulkan (AMD/Intel/NVIDIA cards) and CUDA 12 (NVIDIA;
works with older drivers too). CUDA 13 (~0.9 GB, newest drivers only) is left out: Ollama falls back
to CUDA 12, and it keeps the installer under NSIS's ~2 GB size limit.

Two variants (--gpu-packs):
  bundled   (default) the installer above, GPU files inside. Nothing to download.
  download  the SMALL installer: Ollama without CUDA and Vulkan; the installer makes a folder link
            for the CUDA 12 files, and the app downloads them only on PCs with a suitable NVIDIA
            card (backend/app/gpu.py). Also builds <out>/gpu-packs/cuda_v12.zip (what gets
            downloaded) and ships its fixed size/checksum as <install>/ollama/gpu-pack.json.

  backend/.venv/Scripts/python desktop/build_desktop.py --out E:/OmniRAG-build-gpu --gpu-packs download --ollama-dir E:/OmniRAG-build/ollama
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

DESKTOP = Path(__file__).resolve().parent
LEAVE_OUT = {"cuda_v13"}
LEAVE_OUT_DOWNLOAD = {"cuda_v12", "cuda_v13", "vulkan"}     # the small installer: GPU files come later
# Tauri wants bundle paths relative to src-tauri, which can't reach another drive. A directory
# junction (no space used) makes the staging folder on E: appear inside src-tauri.
STAGING_LINK = DESKTOP / "src-tauri" / "staging"


def link_staging(stage: Path):
    if STAGING_LINK.exists() or STAGING_LINK.is_symlink():
        if STAGING_LINK.resolve() == stage.resolve():
            return
        os.rmdir(STAGING_LINK)              # removes only the junction, never its target
    subprocess.run(["cmd", "/c", "mklink", "/J", str(STAGING_LINK), str(stage)], check=True, capture_output=True)


def stage_ollama(source: Path, target: Path, leave_out=LEAVE_OUT):
    if not (source / "ollama.exe").is_file():
        sys.exit(f"No ollama.exe in {source}. Unzip ollama-windows-amd64.zip there first.")
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target, ignore=lambda folder, names: [n for n in names if n in leave_out])
    size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
    print(f"Staged Ollama in {target} ({size / 1e9:.2f} GB, without {', '.join(sorted(leave_out))})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("E:/OmniRAG-build"))
    ap.add_argument("--gpu-packs", choices=("bundled", "download"), default="bundled")
    ap.add_argument("--ollama-dir", type=Path, default=None, help="unzipped Ollama release (default: <out>/ollama)")
    args = ap.parse_args()
    out = args.out.resolve()

    backend = out / "dist" / "omnirag-backend"
    if not (backend / "omnirag-backend.exe").is_file():
        sys.exit(f"No packaged backend in {backend}. Run backend/packaging/build_backend.py first.")
    for needed in ("frontend", "domains"):
        if not (backend / needed).is_dir():
            sys.exit(f"The packaged backend has no {needed}/ folder; rebuild it with build_backend.py.")

    stage = out / "stage"
    stage.mkdir(parents=True, exist_ok=True)
    ollama_src = (args.ollama_dir or out / "ollama").resolve()
    download = args.gpu_packs == "download"
    stage_ollama(ollama_src, stage / "ollama", LEAVE_OUT_DOWNLOAD if download else LEAVE_OUT)
    if download:
        sys.path.insert(0, str(DESKTOP))
        from make_gpu_packs import build_pack
        pin = build_pack(ollama_src, out / "gpu-packs")
        (stage / "ollama" / "gpu-pack.json").write_text(json.dumps(pin, indent=2), encoding="utf-8")
    if (stage / "backend").exists():
        shutil.rmtree(stage / "backend")
    shutil.copytree(backend, stage / "backend")
    # Licence texts of every bundled package, model and program (required by their licences).
    subprocess.run([sys.executable, str(DESKTOP / "notices.py"), str(stage / "THIRD_PARTY_NOTICES.txt")], check=True)
    link_staging(stage)

    # The bundle's big parts come from the staging folder (kept out of the repo's tauri.conf.json).
    override = {"bundle": {"resources": {
        "staging/backend/": "backend/",
        "staging/ollama/": "ollama/",
        "staging/THIRD_PARTY_NOTICES.txt": "THIRD_PARTY_NOTICES.txt",
    }}}
    if download:        # the hooks that also create the GPU folder link
        override["bundle"]["windows"] = {"nsis": {"installerHooks": "windows/hooks-gpu.nsh"}}
    override_file = out / "tauri.build.json"
    override_file.write_text(json.dumps(override, indent=2), encoding="utf-8")

    env = dict(os.environ, CARGO_TARGET_DIR=str(out / "cargo-target"))
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + os.pathsep + env.get("PATH", "")
    cmd = ["npx", "tauri", "build", "--config", str(override_file)]
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=DESKTOP, env=env, check=True, shell=True)

    for setup in sorted((out / "cargo-target" / "release" / "bundle" / "nsis").glob("*-setup.exe")):
        print(f"\nInstaller: {setup} ({setup.stat().st_size / 1e9:.2f} GB)")
        if download:
            copy = out / "OmniRAG_x64-setup-gpu-download.exe"
            shutil.copy2(setup, copy)
            print(f"Copy: {copy}\nGPU pack to hand out with it: {out / 'gpu-packs' / 'cuda_v12.zip'}")


if __name__ == "__main__":
    main()
