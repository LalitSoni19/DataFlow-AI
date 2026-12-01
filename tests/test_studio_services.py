"""Exercise real studio adapters directly on a network-independent DuckDB warehouse."""
import io
from types import SimpleNamespace
from uuid import UUID

from fastapi import HTTPException, UploadFile
import pytest

from dataflow_ai.api.routes import studio
from dataflow_ai.settings import Settings


def test_local_review_to_report(tmp_path):
    settings=Settings.from_environment(tmp_path)
    def request(user):
        return SimpleNamespace(state=SimpleNamespace(workspace_settings=settings.workspace("test",user)),
                               app=SimpleNamespace(state=SimpleNamespace(settings=settings)))
    alice,bob=request("alice"),request("bob")
    assert not studio.overview(alice)["ready"]
    payload=b"order_id,order_date,amount,currency,status,category\nA1,2026-04-01,70,USD,paid,Home\nA2,2026-04-02,30,USD,paid,Home\n"
    review=studio.preview(alice,[UploadFile(io.BytesIO(payload),filename="sales.csv")])
    ticket=review["ticket"]
    assert review["rows"] == 2
    with pytest.raises(HTTPException):
        studio.publish(ticket,bob)
    assert studio.publish(ticket,alice)["accepted"] == 2
    with pytest.raises(HTTPException):
        studio.publish(ticket,alice)
    report=studio.overview(alice)
    assert report["kpis"]["total_revenue"] == 100
    assert not studio.overview(bob)["ready"]
    query=studio.Query(sql="SELECT SUM(revenue) AS total FROM analytics.flex_sales_reporting")
    assert studio.query(query,alice)["rows"] == [{"total":100}]
    run=UUID(report["history"][0])
    with pytest.raises(HTTPException):
        studio.restore(run,bob)
    assert studio.restore(run,alice)["accepted"] == 2
    assert len(studio.overview(alice)["history"]) == 2
