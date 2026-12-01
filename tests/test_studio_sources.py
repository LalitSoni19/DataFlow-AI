"""Check the studio's additional source formats with deterministic fixtures."""
import io
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import HTTPException, UploadFile

from dataflow_ai.api.routes import studio
from dataflow_ai.settings import Settings


def scoped(tmp_path):
    settings = Settings.from_environment(tmp_path).workspace("test", "source-check")
    return SimpleNamespace(state=SimpleNamespace(workspace_settings=settings),
                           app=SimpleNamespace(state=SimpleNamespace(settings=settings)))


def test_parquet_round_trip(tmp_path):
    req = scoped(tmp_path)
    buf = io.BytesIO()
    pq.write_table(pa.table({"order_id":["1"],"order_date":["2026-04-01"],"amount":[39.5],"currency":["USD"]}),buf)
    buf.seek(0)
    ticket = studio.preview(req,[UploadFile(buf,filename="sales.parquet")])["ticket"]
    assert studio.publish(ticket,req)["accepted"] == 1
    overview = studio.overview(req)
    assert overview["kpis"]["total_revenue"] == 39.5
    from uuid import UUID
    assert studio.restore(UUID(overview["history"][0]),req)["accepted"] == 1
    assert studio.overview(req)["kpis"]["total_revenue"] == 39.5


def test_remote_preview_publishes_exact_snapshot(tmp_path, monkeypatch):
    req = scoped(tmp_path)
    monkeypatch.setenv("DATAFLOW_STUDIO_SOURCE_HOSTS","sales.example")
    def fake(self,url,dataset,run_id,**kwargs):
        assert not self.follow_redirects
        return self.lake.store_bytes(dataset=dataset, source_type="api",source_uri=url,
                    content=b'[{"order_id":"B1","order_date":"2026-04-01","amount":22,"currency":"USD"}]',
                    extension="json",run_id=run_id,row_count=1)
    monkeypatch.setattr(studio.ApiIngestor,"ingest",fake)
    with pytest.raises(HTTPException):
        studio.preview_url(studio.RemoteSource(url="https://unregistered.example/orders"),req)
    review = studio.preview_url(studio.RemoteSource(url="https://sales.example/orders"),req)
    assert studio.publish(review["ticket"],req)["accepted"] == 1
    assert studio.overview(req)["kpis"]["total_revenue"] == 22
