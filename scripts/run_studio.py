"""Start the isolated local studio with per-browser DuckDB workspaces."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from dataflow_ai.settings import Settings


def local_app(directory: Path, *, ai_settings: Settings | None = None):
    # Supply a fresh root before importing the API module's default app.
    os.environ["DATAFLOW_PROJECT_ROOT"] = str(directory)
    from dataflow_ai.api.main import create_app
    from dataflow_ai.api.routes.auth import get_current_user, UserSession

    settings = Settings(project_root=ROOT, data_dir=directory, raw_dir=directory/"raw",
        processed_dir=directory/"processed", quarantine_dir=directory/"quarantine",
        sample_dir=directory/"sample", warehouse_dir=directory/"warehouse",
        database_path=directory/"warehouse"/"dataflow.duckdb", logs_dir=directory/"logs")
    if ai_settings is not None:
        settings = replace(
            settings,
            llm_base_url=ai_settings.llm_base_url,
            llm_api_key=ai_settings.llm_api_key,
            llm_model=ai_settings.llm_model,
            llm_fallback_models=ai_settings.llm_fallback_models,
            llm_timeout_seconds=ai_settings.llm_timeout_seconds,
            llm_max_retries=ai_settings.llm_max_retries,
            ollama_base_url=ai_settings.ollama_base_url,
            ollama_model=ai_settings.ollama_model,
            ai_synthesize_insights=ai_settings.ai_synthesize_insights,
        )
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
        if request.url.path.startswith("/studio/"):
            response.headers["Cache-Control"] = "no-cache"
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
    frontend = ROOT / "frontend"
    assets = StaticFiles(directory=frontend / "src")
    app.mount("/studio/src", assets, name="studio-assets")

    @app.get("/studio/assets/{revision}/{path:path}", include_in_schema=False)
    async def versioned_asset(revision: str, path: str, request: Request):
        return await assets.get_response(path, request.scope)

    @app.get("/studio/", include_in_schema=False)
    def dashboard():
        # Relative JS and CSS imports inherit the same revision directory.
        digest = sha256()
        for path in sorted((frontend / "src").rglob("*")):
            if path.is_file() and path.suffix in {".js", ".css"}:
                digest.update(path.relative_to(frontend).as_posix().encode())
                digest.update(sha256(path.read_bytes()).digest())
        html = (frontend / "preview.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("./src/", f"./assets/{digest.hexdigest()[:16]}/"))

    return app


if __name__ == "__main__":
    import argparse
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--offline", action="store_true", help="Use only built-in warehouse queries.")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="dataflow-studio-") as directory:
        print(f"Local studio: http://127.0.0.1:{args.port}/studio/", flush=True)
        ai_settings = None if args.offline else Settings.from_environment(ROOT)
        uvicorn.run(local_app(Path(directory), ai_settings=ai_settings), host="127.0.0.1", port=args.port)
