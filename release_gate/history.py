import hashlib
import json
import os
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import psycopg
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from release_gate.fake import BrokenFakeTarget, FakeTarget
from release_gate.gate import compare, load_rules, validate_report
from release_gate.runner import SCORER_VERSION, Dataset, evaluate, load_dataset

DATASET_FILES = ("heldout-v1.jsonl", "development-v2.jsonl", "heldout-v2.jsonl")
FAKE_MODELS = {"fake-triage", "fake-triage-broken"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS history_datasets (
    version text PRIMARY KEY,
    digest text NOT NULL,
    details jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS history_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    digest text NOT NULL UNIQUE,
    dataset_version text NOT NULL REFERENCES history_datasets(version),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    report jsonb NOT NULL,
    baseline jsonb
);
CREATE INDEX IF NOT EXISTS history_runs_dataset_idx ON history_runs(dataset_version, id DESC);
"""


class RunUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report: dict[str, Any]
    baseline: dict[str, Any] | None = None


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def dataset_details(dataset: Dataset) -> dict[str, Any]:
    return {
        "version": dataset.version, "sha256": dataset.sha256, "synthetic": True,
        "case_count": len(dataset.cases), "critical_count": sum(case.critical for case in dataset.cases),
        "tags": dict(Counter(tag for case in dataset.cases for tag in case.tags).most_common()),
        "cases": [
            {"id": case.id, "subject": case.input.subject, "category": case.expected.category,
             "tags": list(case.tags), "critical": case.critical}
            for case in dataset.cases
        ],
    }


def snapshot(baseline: dict[str, Any] | None) -> dict[str, Any]:
    if baseline is None:
        return {}
    return {row["id"]: row["output"] for row in baseline["cases"]}


def run_summary(row: dict[str, Any]) -> dict[str, Any]:
    report = row["report"]
    gate = report.get("gate") or {}
    cases = report["cases"]
    return {
        "id": row["id"], "recorded_at": row["recorded_at"], "dataset_version": row["dataset_version"],
        "commit": report.get("commit"), "model": report["model"], "prompt_version": report.get("prompt_version"),
        "scorer_version": report["scorer_version"], "demo": True, "decision": gate.get("decision", "UNGATED"),
        "case_count": len(cases), "expected_case_count": report.get("expected_case_count", len(cases)),
        "regression_count": len(gate.get("regressions", [])), "metrics": gate.get("metrics") or {},
    }


class History:
    def __init__(self, database_url: str, root: Path) -> None:
        self.database_url = database_url
        self.root = root
        self.datasets = {dataset.version: dataset for dataset in (
            load_dataset(root / "datasets" / name) for name in DATASET_FILES
        )}
        baseline = json.loads((root / "baselines" / "heldout-v1.json").read_text(encoding="utf-8"))
        self.demo_baseline: dict[str, Any] = baseline
        validate_report(self.datasets["heldout-v1"], baseline, "baseline")

    def connect(self) -> psycopg.Connection[dict[str, Any]]:
        return psycopg.connect(self.database_url, row_factory=dict_row, connect_timeout=5)

    def initialize(self, seed: bool) -> None:
        with self.connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(614097)")
            connection.execute(SCHEMA)
            for dataset in self.datasets.values():
                row = connection.execute(
                    "INSERT INTO history_datasets (version, digest, details) VALUES (%s, %s, %s) "
                    "ON CONFLICT (version) DO NOTHING RETURNING digest",
                    (dataset.version, dataset.sha256, Jsonb(dataset_details(dataset))),
                ).fetchone()
                if row is None:
                    current = connection.execute(
                        "SELECT digest FROM history_datasets WHERE version = %s", (dataset.version,)
                    ).fetchone()
                    if current is None or current["digest"] != dataset.sha256:
                        raise ValueError(f"Dataset {dataset.version} changed without a version bump")
            if seed and connection.execute("SELECT id FROM history_runs LIMIT 1").fetchone() is None:
                dataset = self.datasets["heldout-v1"]
                rules = load_rules(self.root / "gate.yaml")
                approved = validate_report(dataset, self.demo_baseline, "baseline")
                for target in (FakeTarget(), BrokenFakeTarget(), FakeTarget()):
                    report = evaluate(dataset, target)
                    observed = validate_report(dataset, report, "candidate")
                    report["gate"] = compare(dataset, approved, observed, rules)
                    self.insert(connection, RunUpload(report=report, baseline=self.demo_baseline))

    def insert(self, connection: psycopg.Connection[dict[str, Any]], upload: RunUpload) -> dict[str, Any]:
        report = {**upload.report}
        version = report.get("dataset_version")
        dataset = self.datasets.get(version) if isinstance(version, str) else None
        if (report.get("simulated_outputs") is not True or report.get("model") not in FAKE_MODELS):
            raise ValueError("History currently accepts fake-target demo runs only")
        if (dataset is None or report.get("dataset_sha256") != dataset.sha256
                or report.get("report_version") != 1 or report.get("scorer_version") != SCORER_VERSION):
            raise ValueError("Run metadata does not match a registered dataset and scorer")
        gate = report.get("gate")
        status = report.get("status")
        if status not in {"complete", "incomplete"} or (
            gate is not None and (not isinstance(gate, dict) or gate.get("decision") not in {"PASS", "FAIL", "INCOMPLETE"})
        ) or (gate is not None and (gate["decision"] == "INCOMPLETE") != (status == "incomplete")):
            raise ValueError("Invalid run decision")
        cases = report.get("cases")
        if not isinstance(cases, list):
            raise ValueError("Run case results are required")
        known_ids = {case.id for case in dataset.cases}
        seen = set()
        for case in cases:
            case_id = case.get("id") if isinstance(case, dict) else None
            if not isinstance(case_id, str) or case_id not in known_ids or case_id in seen:
                raise ValueError("Unknown or duplicate run case ID")
            seen.add(case_id)
        if status == "complete":
            validate_report(dataset, report, "run")
        elif gate is None:
            report["gate"] = {"decision": "INCOMPLETE", "blocking_rules": ["Run incomplete"], "warnings": [], "regressions": []}
        baseline = upload.baseline
        if baseline is None and version == "heldout-v1":
            baseline = self.demo_baseline
        if baseline is not None:
            if baseline.get("simulated_outputs") is not True:
                raise ValueError("Demo runs require a demo baseline")
            validate_report(dataset, baseline, "baseline")
        report["expected_case_count"] = len(dataset.cases)
        output = snapshot(baseline)
        digest = hashlib.sha256(canonical({"report": report, "baseline": output})).hexdigest()
        row = connection.execute(
            "INSERT INTO history_runs (digest, dataset_version, report, baseline) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (digest) DO UPDATE SET digest = excluded.digest RETURNING *",
            (digest, version, Jsonb(report), Jsonb(output)),
        ).fetchone()
        if row is None:
            raise RuntimeError("Run could not be recorded")
        return run_summary(row)

    def runs(self, limit: int) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute("SELECT * FROM history_runs ORDER BY id DESC LIMIT %s", (limit,)).fetchall()
        return [run_summary(row) for row in rows]

    def run(self, run_id: int) -> dict[str, Any]:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM history_runs WHERE id = %s", (run_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Run not found")
        return {**run_summary(row), "report": row["report"], "baseline_outputs": row["baseline"] or {}}

    def dataset_rows(self, version: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT details, (SELECT count(*) FROM history_runs r WHERE r.dataset_version = d.version) AS run_count "
                "FROM history_datasets d WHERE (%s::text IS NULL OR d.version = %s) ORDER BY d.version",
                (version, version),
            ).fetchall()
        results = [{**row["details"], "run_count": row["run_count"]} for row in rows]
        if version is None:
            for item in results:
                item.pop("cases", None)
        return results


def create_app(database_url: str | None = None, *, root: Path | None = None, seed: bool | None = None) -> FastAPI:
    project_root = root or Path(os.environ.get("PROJECT_ROOT", "."))
    history = History(database_url or os.environ.get("DATABASE_URL", ""), project_root)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        history.initialize(seed if seed is not None else os.getenv("SEED_DEMO", "true").lower() == "true")
        yield

    app = FastAPI(title="LLM Release Gate History", lifespan=lifespan)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        with history.connect() as connection:
            connection.execute("SELECT 1")
        return {"status": "ok", "data_mode": "demo"}

    @app.get("/api/runs")
    def runs(limit: int = Query(default=100, ge=1, le=100)) -> list[dict[str, Any]]:
        return history.runs(limit)

    @app.post("/api/runs", status_code=201)
    def import_run(upload: RunUpload) -> dict[str, Any]:
        try:
            with history.connect() as connection:
                return history.insert(connection, upload)
        except (TypeError, ValueError) as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/api/runs/{run_id}")
    def run(run_id: int) -> dict[str, Any]:
        return history.run(run_id)

    @app.get("/api/datasets")
    def datasets() -> list[dict[str, Any]]:
        return history.dataset_rows()

    @app.get("/api/datasets/{version}")
    def dataset(version: str) -> dict[str, Any]:
        rows = history.dataset_rows(version)
        if not rows:
            raise HTTPException(404, "Dataset not found")
        return rows[0]

    static = Path(os.environ.get("DASHBOARD_DIST", "frontend/dist"))
    if (static / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def dashboard(path: str) -> FileResponse:
            if path == "api" or path.startswith("api/"):
                raise HTTPException(404, "API route not found")
            return FileResponse(static / "index.html")

    return app
