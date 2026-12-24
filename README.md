# LLM Release Gate

Step 1 is a standalone Python runner for synthetic TriageFlow cases. It validates
JSONL datasets and scores output shape, category and each extraction field.
The deterministic fake target runs without credentials or network access.

```powershell
python -m release_gate datasets/heldout-v1.jsonl --commit (git rev-parse HEAD)
```

Pass `--output report.json` to create a new JSON report. Reports include the dataset
version and hash, target and scorer versions, and per-case scores and timing.
Fake runs are labelled as simulated. Timing measures the local fake implementation.
The fake does not use model tokens or produce actual cost data.

Each line declares `dataset_version`, a unique `id`, `input` with `sender`,
`subject` and `body`, an `expected` category and five nullable fields, `tags`
and a Boolean `critical` flag. Keep `datasets/heldout-v1.jsonl` out of prompt tuning.
Field scores use exact matching after normalization of case and whitespace.
An invalid output fails schema and label scores. A target failure marks the run
incomplete. A complete report means scoring finished. Baseline comparisons and
release decisions arrive in Step 2.

```powershell
python -m pip install -e '.[dev]'
python -m ruff check .
python -m mypy release_gate
python -m pytest -q
```

## Step 2 gate

```powershell
python -m release_gate datasets/heldout-v1.jsonl --rules gate.yaml --baseline baselines/heldout-v1.json --commit (git rev-parse HEAD)
```

The gate reports PASS (0), FAIL (1), or INCOMPLETE (2). It checks the dataset
version and hash, scorer version, exact case IDs and available results before
comparing quality. A critical case fails when its schema, category, or a field
check fails. Changes are listed by case ID and check.

Sales-lead recall uses labelled sales leads. Field accuracy averages all five
fields for labelled sales and support cases, including null expectations.
Thresholds compare exact ratios in percentage points. The cost warning compares
run totals and the latency warning compares nearest-rank p95. A warning metric is
unavailable when any contributing measurement is missing.

The initial baseline is a synthetic reference built from the dataset labels and
has no measured cost or latency. Review it with this change. Change it only
through a reviewed pull request. The Step 1 fake intentionally remains unchanged,
so the included gate demo reports FAIL for observable seed regressions. It runs
offline. Review [FLOW.md](FLOW.md) for the gate contract. GitHub enforcement is
added in Step 3.
