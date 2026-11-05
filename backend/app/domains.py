"""Domains: the knowledge an OmniRAG install can answer from (the IEEE papers today).

A domain pack is a folder holding a `domain.json` and the search index it names:

    domains/ieee/
        domain.json         {"id": "ieee", "name": "IEEE COSMIC 2025", "version": 1,
                             "description": "...", "index": "rag_index.sqlite",
                             "embed_model": "nomic-embed-text", "suggestions": ["..."]}
        rag_index.sqlite

Packs are looked for in the data folder (downloaded later) and then in the install folder (shipped
with the installer); the first folder with a given id wins. If no IEEE pack exists, IEEE comes
from the older single-file setting (`rag_index_path`), so existing setups keep working.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import APIRouter, Depends, Request

from .auth import current_user
from .licensing import domain_allowed

log = logging.getLogger(__name__)
router = APIRouter()

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")

IEEE_ID = "ieee"
IEEE_NAME = "IEEE COSMIC 2025"
IEEE_DESCRIPTION = "Answers questions about the IEEE COSMIC 2025 papers and your own documents, with citations."
IEEE_SUGGESTIONS = (
    "Which classifiers does HeartGuard combine in its hard voting ensemble?",
    "Which papers use YOLO, and what do they detect?",
)


@dataclass(frozen=True)
class Domain:
    id: str
    name: str
    description: str
    index_path: Path
    version: int = 1
    embed_model: str = "nomic-embed-text"
    suggestions: tuple = field(default_factory=tuple)
    source: str = "pack"        # "pack" (a domain folder) or "built-in" (the older single-file setting)

    @property
    def installed(self):
        return self.index_path.is_file()


def read_pack(folder: Path) -> Domain:
    """Reads one domain folder; raises ValueError with a readable reason if it's not a valid pack."""
    try:
        info = json.loads((folder / "domain.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"unreadable domain.json: {exc}") from exc
    if not isinstance(info, dict):
        raise ValueError("domain.json must be an object")
    domain_id = str(info.get("id", ""))
    if not ID_RE.match(domain_id):
        raise ValueError(f"invalid id {domain_id!r}")
    if domain_id != folder.name:
        raise ValueError(f"id {domain_id!r} doesn't match the folder name {folder.name!r}")
    index = str(info.get("index") or "rag_index.sqlite")
    index_path = (folder / index).resolve()
    if not index_path.is_relative_to(folder.resolve()):
        raise ValueError("index must be inside the domain folder")
    name = str(info.get("name") or "").strip()
    if not name:
        raise ValueError("name is missing")
    return Domain(
        id=domain_id,
        name=name,
        description=str(info.get("description") or "").strip(),
        index_path=index_path,
        version=int(info.get("version") or 1),
        embed_model=str(info.get("embed_model") or "nomic-embed-text"),
        suggestions=tuple(str(s) for s in info.get("suggestions") or ())[:4],
    )


def load_domains(folders, legacy_ieee_index: Path) -> list:
    """All domains, IEEE first. Broken packs are logged and skipped, never fatal."""
    found = {}
    for base in folders:
        if not base or not Path(base).is_dir():
            continue
        for folder in sorted(Path(base).iterdir()):
            if not (folder / "domain.json").is_file() or folder.name in found:
                continue
            try:
                found[folder.name] = read_pack(folder)
            except ValueError as exc:
                log.warning("skipping domain pack %s: %s", folder, exc)
    if IEEE_ID not in found:
        found[IEEE_ID] = Domain(IEEE_ID, IEEE_NAME, IEEE_DESCRIPTION, Path(legacy_ieee_index),
                                suggestions=IEEE_SUGGESTIONS, source="built-in")
    return sorted(found.values(), key=lambda d: (d.id != IEEE_ID, d.name.lower()))


def domain_out(d: Domain, licensed=True):
    return {
        "id": d.id,
        "name": d.name,
        "description": d.description,
        "version": d.version,
        "installed": d.installed,
        "suggestions": list(d.suggestions),
        "licensed": licensed,
    }


@router.get("/domains")
def list_domains(request: Request, user=Depends(current_user)):
    state = request.app.state
    return {"domains": [domain_out(d, domain_allowed(state, d.id)) for d in state.domains]}
