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
has no measured cost or latency. Change the reviewed baseline only through
a reviewed pull request. Review [FLOW.md](FLOW.md) for the gate contract.

The original fake only classified subjects. The subjects of `lead-2` and
`support-2` are vague, so both came back as `other` with empty fields. The lead
requests a quote in the body. The support sender asks for help with an existing
order and says `today`, which indicates urgency. The default fake now reads those
body signals when the subject is unclear and extracts urgency for leads and
support. The default run passes the approved baseline.

Use the original subject-only behavior to demo a blocked release locally.
The command exits with code 1 and reports both regressions.

```powershell
python -m release_gate datasets/heldout-v1.jsonl --rules gate.yaml --baseline baselines/heldout-v1.json --target broken
```

## Step 3 GitHub pull-request check

The pull-request workflow evaluates the proposed merge with the deterministic
fake target. It reads the baseline and threshold YAML from the exact base commit. Changes to either file in the PR
take effect for later runs after review and merge. The job fails on both
`FAIL` and `INCOMPLETE`. Open the PR's **Checks** tab and select **LLM Release
Gate** to see the summary. Download `release-gate-report` under the workflow
run's **Artifacts** for the complete JSON, including on failure.

### Publish and require the check

1. Create an empty GitHub repository for **LLM Release Gate**. From this repo
   in PowerShell, use its clone URL and push the reviewed local branch.

   ```powershell
   $releaseGateRemote = Read-Host 'GitHub clone URL for LLM Release Gate'
   git remote add origin $releaseGateRemote
   git push --set-upstream origin main
   ```

2. Create a smoke PR against `main` and inspect the check. The default fake
   should pass against the approved baseline and populate the summary and artifact.

   ```powershell
   git switch -c codex/gate-smoke
   git commit --allow-empty -m "Exercise the LLM release check"
   git push --set-upstream origin codex/gate-smoke
   gh pr create --base main --head codex/gate-smoke --title "Exercise the LLM release check" --body "Verify the passing gate summary and JSON artifact."
   ```

3. After **LLM Release Gate** has passed on a candidate in the repository,
   open **Settings → Branches → Add classic branch protection rule**. Set the
   branch pattern to `main`. Enable **Require a pull request before merging**
   and **Require status checks to pass before merging**. Select
   **LLM Release Gate** with **GitHub Actions** as the source, enable
   **Require branches to be up to date before merging** and **Do not allow
   bypassing the above settings**, then save. GitHub's
   picker needs a successful run within the past seven days.
   [Branch protection](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/managing-a-branch-protection-rule)
   [Required check troubleshooting](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)
4. Manually review changes to `.github/workflows/` and `release_gate/`
   (including the runner and scorers), plus the dataset and base policy files.
   A PR can still change the workflow, runner, or scorers that execute on its
   merge commit. Loading the baseline and YAML from the base commit protects
   those policy inputs. A green check alone is insufficient to approve changes
   to the code that runs or scores it.
