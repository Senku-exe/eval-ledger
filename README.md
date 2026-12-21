# eval-ledger

**Zero-dependency deterministic benchmark & agent eval regression ledger** built by [**Senku.exe**](https://github.com/Senku-exe).

Track scientific benchmarks, ML experiments, and LLM/agent evaluation runs in a **SHA-256 hash-chained JSONL ledger**, compare candidates against baselines in CI, and export clean **terminal**, **JSON**, or **GitHub PR Markdown** summaries.

## Features

- **Zero runtime dependencies** — pure Python `>=3.10` standard library.
- **Tamper-evident ledger** — each recorded snapshot links `prev_digest` → `digest` using canonical SHA-256 JSON serialization.
- **Smart regression detection** — automatically infers direction (`higher` for accuracy/F1/score, `lower` for `latency*`, `rmse`, `mae`, `loss`, `cost`, `*_ms`, etc.) with CLI overrides (`--higher-is-better`, `--lower-is-better`).
- **Case-level diffs** — highlights newly failing and newly passing benchmark cases alongside mean & `p95` deltas.
- **CI-native exit codes** — `0` (pass), `1` (regression detected), `2` (invalid input).

## Quick Start

```bash
pip install -e .

# Record a run into a hash-chained JSONL ledger
eval-ledger record examples/baseline.json --ledger runs.jsonl
eval-ledger record examples/candidate.json --ledger runs.jsonl

# Scaffold config, validate runs, inspect history, summarize, and verify integrity
eval-ledger init-config
eval-ledger validate examples/baseline.json examples/candidate.json
eval-ledger summary examples/baseline.json --format markdown
eval-ledger history runs.jsonl --suite speclab-agent-bench --format csv
eval-ledger list-suites runs.jsonl
eval-ledger export-junit examples/baseline.json --output report.xml
eval-ledger verify runs.jsonl

# Compare baseline vs candidate (terminal / markdown / json / csv)
eval-ledger compare examples/baseline.json examples/candidate.json --max-p95-regression-pct 10 --min-cases 4 --fail-on-missing-cases
eval-ledger diff-cases examples/baseline.json examples/candidate_regressed.json
eval-ledger compare --ledger runs.jsonl --suite speclab-agent-bench --format markdown
eval-ledger compare examples/baseline.json examples/candidate.json --config .eval-ledger.json
```

## GitHub Action Usage

```yaml
- uses: Senku-exe/eval-ledger@main
  with:
    baseline: examples/baseline.json
    candidate: examples/candidate.json
    max-regression-pct: "5.0"
```

## Run JSON Format

```json
{
  "run_id": "v1.0.0-baseline",
  "suite": "speclab-agent-bench",
  "created_at": "2026-12-20T10:00:00+00:00",
  "metadata": { "commit": "a1b2c3d" },
  "cases": [
    {
      "id": "baseline-removal-snr",
      "passed": true,
      "metrics": { "accuracy": 0.94, "latency_ms": 18.2, "rmse": 0.031 }
    }
  ]
}
```

## License

MIT — see [LICENSE](LICENSE).
