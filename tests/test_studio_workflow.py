"""The redesigned dashboard must use the same warehouse and isolation rules."""
from pathlib import Path
import importlib.util

from fastapi.testclient import TestClient


def test_review_publish_query_restore_and_session_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_PROJECT_ROOT", str(tmp_path))
    path = Path(__file__).resolve().parents[1] / "scripts" / "run_studio.py"
    spec = importlib.util.spec_from_file_location("local_preview", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = module.local_app(tmp_path)
    with TestClient(app) as a, TestClient(app) as b:
        page = a.get("/studio/")
        assert page.status_code == 200
        assert "style-src" in page.headers["content-security-policy"]
        assert not a.get("/api/privacy/capabilities").json()["manage_customers"]
        assert not a.get("/api/studio/overview").json()["ready"]
        body = b"order_id,order_date,amount,currency,status,category\nA1,2026-04-01,70,USD,paid,Home\nA2,2026-04-02,30,USD,paid,Home\n"
        review = a.post("/api/studio/preview", files={"files": ("sales.csv", body)})
        assert review.status_code == 200, review.text
        ticket = review.json()["ticket"]
        url = "/api/studio/publish/" + ticket
        assert b.post(url).status_code == 409
        assert a.post(url).json()["accepted"] == 2
        assert a.post(url).status_code == 409
        overview = a.get("/api/studio/overview").json()
        assert overview["kpis"]["total_revenue"] == 100
        query = overview["templates"]["Revenue by Category (flex_sales_reporting)"]
        category = a.post("/api/studio/query", json={"sql":query, "limit":1})
        assert category.json()["rows"] == [{"category":"Home", "total_revenue":100}]
        assert not b.get("/api/studio/overview").json()["ready"]
        assert a.post("/api/studio/query",json={"sql":"SELECT SUM(revenue) AS revenue FROM analytics.flex_sales_reporting"}).json()["rows"] == [{"revenue":100}]
        assert a.get("/api/reports/monthly?month=2026-04").status_code == 200
        restore = "/api/studio/restore/" + overview["history"][0]
        assert b.post(restore).status_code == 404
        assert a.post(restore).json()["accepted"] == 2
        assert len(a.get("/api/studio/overview").json()["history"]) == 2
