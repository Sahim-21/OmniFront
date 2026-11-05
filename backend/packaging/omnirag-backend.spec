# PyInstaller recipe for omnirag-backend.exe (one folder). Build with:
#   backend/.venv/Scripts/python -m PyInstaller backend/packaging/omnirag-backend.spec \
#       --distpath E:/OmniRAG-build/dist --workpath E:/OmniRAG-build/work --noconfirm
# (D: is nearly full, so build output goes on E:.)

import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

backend = os.path.abspath(os.path.join(SPECPATH, ".."))

datas, binaries, hiddenimports = [], [], []
# These load DLLs, models or data files at runtime that static analysis can't see.
for package in ("faster_whisper", "ctranslate2", "onnxruntime", "av", "tokenizers"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h
# uvicorn picks its event loop and protocols by name; our own packages for completeness.
hiddenimports += collect_submodules("uvicorn") + collect_submodules("app") + collect_submodules("rag")

a = Analysis(
    [os.path.join(backend, "omnirag_backend.py")],
    pathex=[backend],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "tkinter", "tests", "eval", "tools", "IPython", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="omnirag-backend",
    console=False,          # no console window; the log goes to <data>/logs/backend.log
    upx=False,              # compressed binaries trip antivirus and Smart App Control
)
coll = COLLECT(exe, a.binaries, a.datas, name="omnirag-backend", upx=False)
