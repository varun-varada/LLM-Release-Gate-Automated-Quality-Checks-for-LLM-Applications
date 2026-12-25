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

The workflow runs the fake target on the PR's merge candidate using the baseline
and threshold YAML from the exact base commit. Changes to either file in the PR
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

## Step 4 Groq evaluation

The default pull-request check continues to run the eight-case fake fixture.
That check exercises release-gate behavior. Its results say nothing about real
model quality.

Review the labels in the [60-case development split](datasets/development-v2.jsonl)
and the [40-case held-out split](datasets/heldout-v2.jsonl) before any live run.
Both splits use synthetic senders and cover all four categories. Use development
cases for prompt work and reserve held-out cases for evaluation.

The optional target uses Groq-hosted `openai/gpt-oss-20b`. Each request uses
strict schema output with local validation. The runner caps completions at 768
tokens, allows one retry for transient errors, and starts requests at least
10 seconds apart. The report records per-attempt latency, request outcomes, token
counts, known cost and any conservative reserves for attempts with unknown usage.
[Model limits and pricing](https://console.groq.com/docs/model/openai/gpt-oss-20b)
[Groq structured outputs](https://console.groq.com/docs/structured-outputs)

### Estimate before authorizing a run

```powershell
python -m release_gate datasets/heldout-v2.jsonl --target groq --estimate
```

The runner rejects requests above a conservative estimate of 4,000 input tokens
before sending them. It counts one token per UTF-8 byte of the exact request JSON,
including the prompt and schema, and adds 512 tokens for Groq's server-side
template. The completion cap remains 768. If provider-reported usage exceeds
either cap, the runner stops making new requests. The local budget uses the
published tariff and observed usage. Check pricing and quota before authorizing
a run. Provider charges can differ if pricing or account terms change.

The runner reserves the maximum estimated cost before each request, including
retries. It settles the reserve with provider-reported usage and keeps the full
reserve when usage is unknown. A budget shortfall marks the evaluation incomplete.
The approval flag is for an explicitly authorized run and limit.

```powershell
New-Item -ItemType Directory -Path reports -Force | Out-Null
$approvedBudget = Read-Host 'Approved spending ceiling in USD'
python -m release_gate datasets/heldout-v2.jsonl --target groq --no-cache --max-cost-usd $approvedBudget --approve-provider-calls --output reports/groq-heldout-v2.json
```

Set `GROQ_API_KEY` via a local secret manager or a private shell environment.
Keep the credential out of Git, reports, and chat. The ignored local cache is
keyed by provider endpoint, account partition, adapter and prompt versions,
and the canonical request (model, email, prompt, schema, and generation
settings). A cache hit makes no request. Use `--no-cache` for fresh evaluation.
Cached observations are excluded from aggregate cost and latency comparisons.

The first complete Groq report is a candidate baseline. A human must review it
and approve a separate Groq baseline through a pull request. Future comparisons
require the same provider and model, dataset and scorer. The existing fake
baseline stays in use for ordinary PRs.

### Manual CI setup

1. In **Settings → Environments**, create `groq-evaluation`. Limit deployment
   branches to `main`, add the GitHub repository owner as a **Required reviewer**,
   and enable **Prevent self-review** when a different maintainer dispatches.
2. Add `GROQ_API_KEY` only as an environment secret in `groq-evaluation`.
   This keeps the key confined to the approved job. Verify the reviewer and
   branch restrictions before adding the key.
3. Under **Actions → Groq evaluation (manual) → Run workflow**, select `main`
   and enter the approved USD ceiling. Leave the confirmation unchecked for an
   estimate-only run. For a live run, check it only after the labels and cost
   have been approved. The estimate job runs first without the secret. The live
   job waits for the repository owner, verifies that approval in GitHub's run history,
   bypasses cache, and uploads a report for review. Dispatch a new run to obtain
   a fresh approval. Fork PRs run the fake-only workflow.
   [GitHub environment approvals](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)

## Step 5 advisory reply judge

The [calibration sheet](calibration/replies-v1.csv) has 40 synthetic emails,
verified facts where applicable, and draft replies with blank score columns.
Read the [rubric](calibration/RUBRIC.md), then copy the sheet to
`reports/reply-quality-human.csv` and complete the last three columns before
viewing any judge outputs. Use a separate copy so the blind fixture stays intact.

Draft a separate set of simulated replies or estimate provider costs offline.

```powershell
New-Item -ItemType Directory -Path reports -Force | Out-Null
python -m release_gate.reply_quality draft --output reports/fake-replies.json
python -m release_gate.reply_quality draft --estimate
python -m release_gate.reply_quality judge --estimate
```

Groq drafting sees the email and verified facts. The judge also sees the
existing draft. It returns three validated integer ratings and a short
reason. A 40-reply judge run makes at most 80 calls, with a conservative
$0.07651840 ceiling at the published rates. The judge uses the existing request
caps, timeouts, and retry policy, and bypasses cache. [Groq pricing](https://console.groq.com/docs/model/openai/gpt-oss-20b)

After explicit approval of the judge run and its budget, set `GROQ_API_KEY`
privately and save the output to a separate file. Compare only once the
human labels are complete.

```powershell
$approvedJudgeLimit = Read-Host 'Approved judge spending ceiling in USD'
python -m release_gate.reply_quality judge --max-cost-usd $approvedJudgeLimit --approve-provider-calls --output reports/reply-quality-judgments.json
python -m release_gate.reply_quality compare --human-labels reports/reply-quality-human.csv --judgments reports/reply-quality-judgments.json --output reports/reply-quality-agreement.json
```

The comparison reports binary agreement, Cohen's kappa, exact agreement per
criterion, and false-pass and false-fail counts, rates, and case IDs. It
requires complete human labels and a matching, complete judge report.
The judge is advisory and is outside the pull-request merge check.
