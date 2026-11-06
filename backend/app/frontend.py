"""Serves the built screens from the backend, so the installed app is one local program.

API routes are registered first and always win. Any other GET returns a real file from the build
folder if there is one (scripts, styles, icons), otherwise index.html so the screens' own routes
(/login, /) work after a refresh.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse


def mount_frontend(app: FastAPI, build_dir: Path) -> None:
    root = Path(build_dir).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"No built screens in {root}: run `npm run build` first.")

    @app.get("/{path:path}", include_in_schema=False)
    def screens(path: str):
        if path:
            wanted = (root / path).resolve()
            # Never serve anything outside the build folder (e.g. /../config).
            if wanted.is_relative_to(root) and wanted.is_file():
                return FileResponse(wanted)
            # A missing script or style is a real 404, not the page.
            if Path(path).suffix:
                raise HTTPException(status_code=404)
        # The page itself must never be cached, or an updated app could load old scripts.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
