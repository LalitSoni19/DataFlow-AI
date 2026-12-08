"""Workspace-scoped adapters for the browser dashboard."""
from __future__ import annotations

import json
import shutil
import time
import os
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from dataflow_ai.ai.sql_guard import SafeSQLExecutor
from dataflow_ai.api.routes.auth import require_role
from dataflow_ai.ingestion.flexible_sales import SUPPORTED_SALES_EXTENSIONS, SalesImportError, load_flexible_sales_files
from dataflow_ai.query_templates import query_templates
from dataflow_ai.pipeline import PipelineRunner
from dataflow_ai.ingestion import CURATED_SOURCE_FILES, ApiIngestor, RawDataLake
from dataflow_ai.visibility import DisplayPolicy, private_column, public_text
from dataflow_ai.warehouse.repository import WarehouseRepository

router = APIRouter(prefix="/api/studio", dependencies=[Depends(require_role("admin", "analyst"))])
MAX_FILE = 50 * 1024 * 1024


def scope(request):
    settings = getattr(request.state, "workspace_settings", None)
    if settings is None:
        raise HTTPException(403, "Sign in to a scoped workspace or start the local studio launcher.")
    return settings


@router.get("/overview")
def overview(request: Request, currency: str | None = None):
    settings = scope(request)
    repo = WarehouseRepository(settings, currency)
    repo.initialize()
    dataset = repo.fetch_all("SELECT mode FROM governance.active_sales_dataset LIMIT 1")
    ready = bool(dataset)
    base = {"ready": ready, "storage": "MotherDuck" if settings.is_cloud_database else "DuckDB"}
    if not ready:
        return base
    runs = repo.fetch_all("SELECT status, started_at, duration_seconds, accepted_rows, rejected_rows, quality_score FROM governance.pipeline_runs ORDER BY started_at DESC LIMIT 25")
    kpis = repo.kpi_overview()
    policy = DisplayPolicy(repo)
    return {**base, "kpis": kpis, "currency": kpis.get("currency", "INR"),
            "templates": query_templates(dataset[0]["mode"] == "flexible"),
            "products": policy.rows(repo.top_products(10)),
            "coverage": kpis.get("coverage", []), "trend": repo.monthly_trend(24)[::-1],
            "categories": policy.rows(repo.sales_by_category()), "runs": runs,
            "quality": repo.data_quality(), "tables": repo.table_metadata(), "months": repo.available_months(),
            "history": PipelineRunner(settings).completed_imports()}


class Query(BaseModel):
    sql: str = Field(min_length=1, max_length=12000)
    limit: int = Field(200, ge=1, le=1000)


class RemoteSource(BaseModel):
    url: str = Field(min_length=9, max_length=2048)
    token: str | None = Field(None, max_length=2048)


@router.post("/preview-url")
def preview_url(payload: RemoteSource, request: Request):
    scope(request)
    try:
        url = urlsplit(payload.url)
        port = url.port
    except ValueError as error:
        raise HTTPException(422, "Enter a valid HTTPS source URL.") from error
    allowed = {s.strip().lower() for s in os.getenv("DATAFLOW_STUDIO_SOURCE_HOSTS", "").split(",")}
    if url.scheme != "https" or url.username or url.password or port not in (None, 443) or url.hostname not in allowed:
        raise HTTPException(422, "Choose an HTTPS source host configured for this workspace.")
    with TemporaryDirectory() as directory:
        try:
            receipt = ApiIngestor(RawDataLake(Path(directory)), follow_redirects=False).ingest(
                payload.url, "snapshot", str(uuid4()), auth_token=payload.token)
            with Path(receipt.storage_path).open("rb") as content:
                return preview(request, [UploadFile(content, filename="snapshot.json")])
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(422, "Unable to retrieve or review this JSON source.") from error


@router.post("/query")
def query(payload: Query, request: Request, currency: str | None = None):
    repo = WarehouseRepository(scope(request), currency)
    policy = DisplayPolicy(repo)
    try:
        result = SafeSQLExecutor(repo, maximum_rows=payload.limit, display_policy=policy).execute(payload.sql)
        return {"rows": policy.rows(result.rows), "count": result.row_count}
    except Exception as error:
        raise HTTPException(400, "Choose an approved table and visible reporting fields.") from error


@router.post("/sample")
def sample(request: Request):
    summary = PipelineRunner(scope(request)).run_sample_pipeline()
    return {"accepted": summary.accepted_rows, "status": summary.status}


@router.post("/preview")
def preview(request: Request, files: list[UploadFile] = File(...), mapping: Annotated[str | None, Form(max_length=4096)] = None):
    if not 1 <= len(files) <= 10:
        raise HTTPException(422, "Choose one to ten files.")
    root = scope(request).data_dir / "reviews"
    root.mkdir(parents=True, exist_ok=True)
    for old in root.iterdir():
        if old.is_dir() and time.time() - old.stat().st_mtime > 86400:
            shutil.rmtree(old, ignore_errors=True)
    ticket = uuid4()
    folder = root / str(ticket)
    folder.mkdir()
    try:
        total = 0
        paths = []
        for upload in files:
            name = upload.filename or ""
            if (not name or Path(name).name != name or any(c in name for c in '/\\:') or
                    Path(name).suffix.lower() not in SUPPORTED_SALES_EXTENSIONS or
                    Path(name).is_reserved()):
                raise ValueError("Unsupported filename or file type.")
            path = folder / name
            written = 0
            with path.open("xb") as out:
                while chunk := upload.file.read(1 << 20):
                    written += len(chunk)
                    total += len(chunk)
                    if written > MAX_FILE or total > 2 * MAX_FILE:
                        raise ValueError("Import exceeds the size limit.")
                    out.write(chunk)
            paths.append(path)
        if set(CURATED_SOURCE_FILES).issubset(p.name for p in paths):
            return {"ticket": ticket, "model": "Curated order lines", "files": len(paths)}
        overrides = json.loads(mapping) if mapping else {}
        if not isinstance(overrides, dict):
            raise SalesImportError("Column mapping must specify header names.")
        profile = load_flexible_sales_files(paths, overrides=overrides).profile
        if overrides:
            (folder / ".column-map").write_text(json.dumps(overrides), encoding="utf8")
        return {"ticket": ticket, "model": "Sales export", "rows": profile.row_count,
                "rejected": profile.rejected_row_count, "warnings": len(profile.warnings),
                "notes": [public_text(note) for note in profile.warnings],
                "revenue_source": profile.semantic_mapping.get("revenue"),
                "mapping": {k: public_text(v) for k,v in profile.semantic_mapping.items() if v and not private_column(v)}}
    except SalesImportError as error:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(422, public_text(str(error))) from error
    except Exception as error:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(422, "Unable to preview these files. Check format, size and unique names.") from error


@router.post("/publish/{ticket}")
def publish(ticket: UUID, request: Request):
    settings = scope(request)
    folder = settings.data_dir / "reviews" / str(ticket)
    active = folder.with_suffix(".publishing")
    try:
        if time.time() - folder.stat().st_mtime > 86400:
            raise HTTPException(410, "Preview expired. Review the files again.")
        folder.rename(active)
    except (FileNotFoundError, FileExistsError) as error:
        raise HTTPException(409, "Preview unavailable or already published.") from error
    try:
        mapping = active / ".column-map"
        overrides = json.loads(mapping.read_text(encoding="utf8")) if mapping.exists() else None
        summary = PipelineRunner(settings).run_from_sources(active, overrides=overrides)
        return {"status": summary.status, "accepted": summary.accepted_rows, "rejected": summary.rejected_rows}
    finally:
        shutil.rmtree(active, ignore_errors=True)


@router.post("/restore/{run_id}")
def restore(run_id: UUID, request: Request):
    runner = PipelineRunner(scope(request))
    if str(run_id) not in runner.completed_imports():
        raise HTTPException(404, "Import unavailable.")
    summary = runner.restore_run(str(run_id))
    return {"status": summary.status, "accepted": summary.accepted_rows}
