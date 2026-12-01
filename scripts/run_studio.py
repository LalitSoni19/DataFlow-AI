"""Start the isolated local studio with per-browser DuckDB workspaces."""
from pathlib import Path
from uuid import uuid4
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fastapi import Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from dataflow_ai.settings import Settings


def local_app(directory: Path):
    # Supply a fresh root before importing the API module's default app.
    os.environ["DATAFLOW_PROJECT_ROOT"] = str(directory)
    from dataflow_ai.api.main import create_app
    from dataflow_ai.api.routes.auth import get_current_user, UserSession

    settings = Settings(project_root=ROOT, data_dir=directory, raw_dir=directory/"raw",
        processed_dir=directory/"processed", quarantine_dir=directory/"quarantine",
        sample_dir=directory/"sample", warehouse_dir=directory/"warehouse",
        database_path=directory/"warehouse"/"dataflow.duckdb", logs_dir=directory/"logs")
    app = create_app(settings)
    sessions = set()

    @app.middleware("http")
    async def browser_session(request: Request, call_next):
        key = request.cookies.get("studio_local")
        fresh = key not in sessions
        if fresh:
            key = uuid4().hex
            sessions.add(key)
        request.state.local_subject = key
        response = await call_next(request)
        if request.url.path == "/studio/":
            response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'"
        if fresh:
            response.set_cookie("studio_local", key, httponly=True, samesite="strict")
        return response

    def local_user(request: Request):
        subject = request.state.local_subject
        request.state.workspace_settings = settings.workspace("local-studio", subject)
        return UserSession(subject, "analyst", "", 0)

    app.dependency_overrides[get_current_user] = local_user
    app.mount("/studio/src", StaticFiles(directory=ROOT/"frontend"/"src"), name="studio-assets")

    @app.get("/studio/", include_in_schema=False)
    def dashboard():
        return FileResponse(ROOT/"frontend"/"preview.html")

    return app


if __name__ == "__main__":
    import argparse
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8011)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="dataflow-studio-") as directory:
        print(f"Local studio: http://127.0.0.1:{args.port}/studio/", flush=True)
        uvicorn.run(local_app(Path(directory)), host="127.0.0.1", port=args.port)
