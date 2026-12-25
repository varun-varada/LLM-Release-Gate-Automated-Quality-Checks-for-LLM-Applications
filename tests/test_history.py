import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from release_gate.fake import FakeTarget
from release_gate.history import create_app
from release_gate.runner import evaluate, load_dataset

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def database() -> Iterator[str]:
    raw = os.getenv("TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL history tests")
    schema = f"history_test_{uuid4().hex}"
    with psycopg.connect(raw, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            yield make_conninfo(raw, options=f"-csearch_path={schema}")
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_postgres_startup_demo_runs_and_restart(database: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "")
    with TestClient(create_app(database, root=ROOT, seed=True)) as client:
        assert client.get("/api/health").json() == {"status": "ok", "data_mode": "demo"}
        runs = client.get("/api/runs").json()
        assert [run["decision"] for run in runs] == ["PASS", "FAIL", "PASS"]
        assert all(run["demo"] and run["metrics"]["cost_usd"]["candidate"] is None for run in runs)
        fail = client.get(f"/api/runs/{runs[1]['id']}").json()
        assert [row["id"] for row in fail["report"]["gate"]["regressions"]] == ["lead-2", "support-2"]
        assert fail["baseline_outputs"]["lead-2"]["category"] == "sales_lead"
        assert client.get("/api/runs/100").status_code == 404
        datasets = {item["version"]: item for item in client.get("/api/datasets").json()}
        assert datasets["development-v2"]["case_count"] == 60
        assert datasets["heldout-v2"]["run_count"] == 0
        assert datasets["heldout-v1"]["run_count"] == 3
        heldout = client.get("/api/datasets/heldout-v1").json()
        assert any(row["id"] == "lead-2" and row["critical"] for row in heldout["cases"])
        assert client.get("/api/datasets/unknown").status_code == 404
    with TestClient(create_app(database, root=ROOT, seed=True)) as restarted:
        assert restarted.get("/api/runs").json() == runs


def test_import_is_idempotent_and_accepts_demo_only(database: str) -> None:
    source = load_dataset(ROOT / "datasets" / "heldout-v1.jsonl")
    report = evaluate(source, FakeTarget(), "demo-test")
    with TestClient(create_app(database, root=ROOT, seed=False)) as client:
        assert client.get("/api/runs").json() == []
        first = client.post("/api/runs", json={"report": report})
        repeated = client.post("/api/runs", json={"report": report})
        assert first.status_code == repeated.status_code == 201
        assert first.json() == repeated.json()
        assert first.json()["decision"] == "UNGATED"
        assert len(client.get("/api/runs").json()) == 1
        invalid = {**report, "simulated_outputs": False}
        assert client.post("/api/runs", json={"report": invalid}).status_code == 422
        assert client.post("/api/runs", json={"report": {**report, "dataset_sha256": "different"}}).status_code == 422


def test_incomplete_demo_run_keeps_pending_metrics(database: str) -> None:
    source = load_dataset(ROOT / "datasets" / "heldout-v1.jsonl")
    report = evaluate(source, FakeTarget())
    report.update(status="incomplete", cases=[])
    with TestClient(create_app(database, root=ROOT, seed=False)) as client:
        stored = client.post("/api/runs", json={"report": report})
        assert stored.status_code == 201
        body = stored.json()
        assert body["decision"] == "INCOMPLETE"
        assert body["expected_case_count"] == 8
        assert body["metrics"] == {}
