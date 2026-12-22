# Changelog

All notable changes to **eval-ledger** are documented in this file.

## [0.7.0] - 2026-12-23

### Added
- `count`, `cases`, `metrics`, `pass-rate`, and `latest` subcommands.
- `--limit N` on `history`, `--format json` on `verify`/`cases`/`metrics`, and `--version` flag.

## [0.6.0] - 2026-12-22

### Added
- `--format json` output on `eval-ledger list-suites`.
- `--quiet` flag on `eval-ledger record`.
- `SECURITY.md` policy and SPDX `pyproject.toml` metadata.

## [0.5.0] - 2026-12-21

### Added
- `eval-ledger export-junit <run_file> [--output PATH]` for JUnit XML CI reports.
- `--min-cases N` guard on `eval-ledger compare`.
- `eval-ledger list-suites <runs.jsonl>` listing suites and run counts.
- `--fail-on-missing-cases` guard rejecting candidate runs that drop baseline cases.

## [0.4.0] - 2026-12-21

### Added
- `--suite` filter on `history` and `compare --ledger` for multi-suite ledgers.
- `eval-ledger diff-cases <baseline> <candidate> --format {table,json}` for per-case status diffs.
- `--max-p95-regression-pct` tail-latency regression guard in `compare_runs()`, config files, and CLI.
- `eval-ledger init-config [--output PATH] [--force]` to scaffold `.eval-ledger.json`.

## [0.3.0] - 2026-12-21

### Added
- RFC 4180 CSV export (`--format csv`) on both `history` and `compare`.
- `eval-ledger summary <run_file> --format {table,markdown,json}` for per-metric aggregate stats (`mean`, `median`, `p95`, `min`, `max`).
- `eval-ledger compare --ledger <runs.jsonl>` to compare the last two recorded snapshots directly.

## [0.2.0] - 2026-12-21

### Added
- `eval-ledger history --format {table,markdown,json}` (`format_history_markdown` and `format_history_json`).
- `load_config()` and `--config` flag on `eval-ledger compare` for shared `.eval-ledger.json` defaults.
- Composite GitHub Action (`action.yml`) writing Markdown summaries to `GITHUB_STEP_SUMMARY` and exposing a `regressed` output.
- `eval-ledger validate <run_file...>` command for pre-flight run JSON validation.

## [0.1.0] - 2026-12-21

### Added
- Initial zero-dependency Python CLI and library (`record`, `compare`, `history`, `verify`).
- Canonical SHA-256 hash-chained JSONL ledger integrity verification.
- Automatic metric direction inference, `p95` deltas, and `table` / `markdown` / `json` comparison formatters.
- GitHub Actions CI across Python 3.10, 3.12, and 3.13.
