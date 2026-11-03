"""Start the backend on this computer only: python backend/run.py  (then open the frontend)."""

import argparse
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="OmniFront local backend")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true", help="restart on code changes (development)")
    args = parser.parse_args()
    # 127.0.0.1 only: the backend is never reachable from other machines.
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        app_dir=str(Path(__file__).resolve().parent),
        host="127.0.0.1",
        port=args.port,
        reload=args.reload,
    )
