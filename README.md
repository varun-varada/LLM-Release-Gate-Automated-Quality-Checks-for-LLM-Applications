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
