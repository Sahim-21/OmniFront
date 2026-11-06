"""Writes THIRD_PARTY_NOTICES.txt for the OmniRAG installer.

Most open-source licences (MIT, BSD, Apache-2.0) require shipping their copyright and licence text
with the product. This lists, with licence texts read from the packages themselves:
  - the AI models OmniRAG downloads and uses, and the bundled Ollama engine (written below)
  - every Python package in the backend's environment (minus build and test tools)
  - every JavaScript package the screens are built from (production dependencies)
  - every Rust crate in OmniRAG.exe

  backend/.venv/Scripts/python desktop/notices.py <output file>
Run with the backend's Python so it sees the packages that get bundled. build_desktop.py calls it.
"""

import importlib.metadata as metadata
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"
BUILD_ONLY = {"pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "pefile", "pywin32-ctypes",
              "pytest", "pluggy", "iniconfig", "pip", "setuptools", "wheel"}
LICENCE_NAMES = ("LICENSE", "LICENCE", "COPYING", "NOTICE", "COPYRIGHT")
RULE = "=" * 78

MODELS = """\
AI MODELS (downloaded from Ollama's model library during setup; not included in the installer)

  Ministral 3 3B (low tier)          Mistral AI          Apache-2.0
    https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512
  Qwen2.5 7B Instruct (medium tier)  Alibaba Cloud       Apache-2.0
    https://huggingface.co/Qwen/Qwen2.5-7B-Instruct
  Qwen2.5 14B Instruct (high tier)   Alibaba Cloud       Apache-2.0
    https://huggingface.co/Qwen/Qwen2.5-14B-Instruct
  nomic-embed-text (search model)    Nomic AI            Apache-2.0
    https://huggingface.co/nomic-ai/nomic-embed-text-v1.5
  Whisper base.en (voice dictation)  OpenAI              MIT
    https://github.com/openai/whisper ; converted for CTranslate2 by SYSTRAN
    (https://huggingface.co/Systran/faster-whisper-base.en, MIT)
"""

BUNDLED = """\
BUNDLED PROGRAMS (in the "ollama" folder of the installation)

  Ollama 0.40.14                     MIT                 https://github.com/ollama/ollama
    Copyright (c) Ollama
  llama.cpp / ggml (inside Ollama)   MIT                 https://github.com/ggml-org/llama.cpp
    Copyright (c) 2023-2024 The ggml authors
  NVIDIA CUDA runtime libraries (cudart, cuBLAS, cuBLASLt; inside Ollama)
    Redistributed under the NVIDIA CUDA Toolkit End User License Agreement,
    https://docs.nvidia.com/cuda/eula/

  MIT License text for Ollama and llama.cpp/ggml:

    Permission is hereby granted, free of charge, to any person obtaining a copy of this
    software and associated documentation files (the "Software"), to deal in the Software
    without restriction, including without limitation the rights to use, copy, modify, merge,
    publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons
    to whom the Software is furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all copies or
    substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED,
    INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR
    PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE
    FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
    OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
    DEALINGS IN THE SOFTWARE.
"""


def read_texts(paths):
    out = []
    for path in paths:
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if text and text not in out:
            out.append(text)
    return out


# Official texts for packages that state a licence but don't ship its file.
SPDX = {"mit": "MIT", "mit license": "MIT", "apache 2.0": "Apache-2.0", "apache-2.0": "Apache-2.0",
        "apache software license": "Apache-2.0", "bsd-3-clause": "BSD-3-Clause", "mpl-2.0": "MPL-2.0"}


def entry(name, version, licence, texts):
    head = f"{name} {version}".strip() + f"  --  {licence or 'licence not stated by the package'}"
    if texts:
        body = "\n\n".join(texts)
    else:
        ids = [SPDX.get(part.strip().lower()) for part in str(licence or "").replace(" OR ", "/").split("/")]
        links = [f"https://spdx.org/licenses/{i}.html" for i in ids if i]
        body = ("The package doesn't include its licence file. Licence text: " + ", ".join(links)
                if links else "(No licence file included in the package; see its project page.)")
    return f"{head}\n{'-' * len(head)}\n{body}\n"


def python_packages():
    seen, entries = set(), []
    for dist in sorted(metadata.distributions(), key=lambda d: (d.metadata["Name"] or "").lower()):
        name = dist.metadata["Name"] or "?"
        key = name.lower().replace("_", "-")
        if key in BUILD_ONLY or key in seen:
            continue
        seen.add(key)
        licence = (dist.metadata.get("License-Expression") or "").strip()
        if not licence:
            raw = (dist.metadata.get("License") or "").strip()
            licence = raw if raw and len(raw) < 80 else ""
        if not licence:
            classes = [c.split("::")[-1].strip() for c in dist.metadata.get_all("Classifier") or [] if c.startswith("License ::")]
            licence = ", ".join(classes)
        files = [dist.locate_file(f) for f in dist.files or []
                 if any(n in Path(str(f)).name.upper() for n in LICENCE_NAMES)]
        entries.append(entry(name, dist.version, licence, read_texts(files)))
    return entries


def js_packages():
    node_modules = ROOT / "node_modules"
    root = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    todo, seen, entries = list(root.get("dependencies", {})), set(), []
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        folder = node_modules / name
        try:
            pkg = json.loads((folder / "package.json").read_text(encoding="utf-8"))
        except OSError:
            continue
        todo.extend(pkg.get("dependencies", {}))
        licence = pkg.get("license")
        if isinstance(licence, dict):
            licence = licence.get("type")
        files = [p for p in folder.iterdir() if p.is_file() and any(p.name.upper().startswith(n) for n in LICENCE_NAMES)]
        entries.append((name.lower(), entry(name, pkg.get("version", ""), licence, read_texts(sorted(files)))))
    return [e for _, e in sorted(entries)]


def rust_crates():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + os.pathsep + env.get("PATH", "")
    meta = json.loads(subprocess.run(
        ["cargo", "metadata", "--format-version", "1", "--filter-platform", "x86_64-pc-windows-msvc"],
        cwd=DESKTOP / "src-tauri", env=env, capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    packages = {p["id"]: p for p in meta["packages"]}
    nodes = {n["id"]: n for n in meta["resolve"]["nodes"]}
    root = meta["resolve"]["root"]
    # Crates compiled into OmniRAG.exe: follow normal (not build-only or dev) dependencies.
    todo, keep = [root], set()
    while todo:
        node = nodes[todo.pop()]
        for dep in node["deps"]:
            if any(k["kind"] is None for k in dep["dep_kinds"]) and dep["pkg"] not in keep:
                keep.add(dep["pkg"])
                todo.append(dep["pkg"])
    entries = []
    for pid in sorted(keep, key=lambda i: packages[i]["name"]):
        pkg = packages[pid]
        folder = Path(pkg["manifest_path"]).parent
        files = sorted(p for p in folder.iterdir() if p.is_file() and any(p.name.upper().startswith(n) for n in LICENCE_NAMES))
        entries.append(entry(pkg["name"], pkg["version"], pkg.get("license") or pkg.get("license_file"), read_texts(files)))
    return entries


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("THIRD_PARTY_NOTICES.txt")
    py, js, rs = python_packages(), js_packages(), rust_crates()
    parts = [
        "OmniRAG - third-party notices\n\n"
        "OmniRAG includes or uses the software and AI models listed below. Each remains under its own\n"
        "licence, reproduced here as its authors require. The IEEE COSMIC 2025 domain pack contains\n"
        "excerpts of papers from those proceedings; copyright remains with their authors and IEEE.\n",
        MODELS, BUNDLED,
        f"PYTHON PACKAGES IN THE BACKEND ({len(py)})\n", *py,
        f"JAVASCRIPT PACKAGES IN THE SCREENS ({len(js)})\n", *js,
        f"RUST CRATES IN OmniRAG.exe ({len(rs)})\n", *rs,
    ]
    out.write_text(("\n" + RULE + "\n\n").join(parts), encoding="utf-8")
    print(f"Wrote {out}: {len(py)} Python, {len(js)} JavaScript, {len(rs)} Rust entries, "
          f"{out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
