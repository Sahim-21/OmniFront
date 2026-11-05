"""Builds the packaged backend folder that the installer ships:

    <out>/dist/omnirag-backend/
        omnirag-backend.exe (+ libraries)
        frontend/            the built screens (npm run build)
        domains/<id>/        domain packs shipped with the installer (IEEE)
        BUILD_INFO.txt

  backend/.venv/Scripts/python backend/packaging/build_backend.py --channel test \\
      --domains E:/OmniFront-71-data/domains --out E:/OmniRAG-build

Channels: "test" builds also trust the development licence key (activate with the dev portal);
"release" builds trust only the portal's production key and refuse to build without one.
"""

import argparse
import datetime
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
BUILD_KEYS = BACKEND / "app" / "_build_keys.py"
SPEC = BACKEND / "packaging" / "omnirag-backend.spec"


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def write_build_keys(channel):
    sys.path.insert(0, str(BACKEND))
    from app.licence import DEV_KEYS, PRODUCTION_KEYS
    if channel == "release":
        if not PRODUCTION_KEYS:
            sys.exit("Release build refused: PRODUCTION_KEYS in backend/app/licence.py is empty "
                     "(add the licence portal's public key first).")
        trusted = {}
    else:
        trusted = dict(DEV_KEYS)
    BUILD_KEYS.write_text(
        f'"""Written by build_backend.py ({channel} build). Public keys only. Never committed."""\n'
        f"TRUSTED = {trusted!r}\n",
        encoding="utf-8",
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--channel", choices=("test", "release"), default="test")
    ap.add_argument("--domains", type=Path, required=True, help="folder of domain packs to ship (e.g. one with ieee/)")
    ap.add_argument("--out", type=Path, default=Path("E:/OmniRAG-build"))
    args = ap.parse_args()

    if not (args.domains / "ieee" / "domain.json").is_file():
        sys.exit(f"No IEEE domain pack in {args.domains} (expected ieee/domain.json).")

    write_build_keys(args.channel)
    try:
        run(["npm", "run", "build"], cwd=ROOT, shell=True)
        run([sys.executable, "-m", "PyInstaller", str(SPEC), "--noconfirm",
             "--distpath", str(args.out / "dist"), "--workpath", str(args.out / "work")])
    finally:
        BUILD_KEYS.unlink(missing_ok=True)

    app_dir = args.out / "dist" / "omnirag-backend"
    for name, source in (("frontend", ROOT / "dist"), ("domains", args.domains)):
        target = app_dir / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    (app_dir / "BUILD_INFO.txt").write_text(
        f"channel: {args.channel}\ncommit: {commit}\nbuilt: {datetime.datetime.now().isoformat(timespec='seconds')}\n",
        encoding="utf-8",
    )
    print(f"\nBuilt {app_dir} ({args.channel} build, commit {commit})")


if __name__ == "__main__":
    main()
