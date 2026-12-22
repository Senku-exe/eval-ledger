"""Command-line interface for eval-ledger."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .core import (
    LedgerError,
    append_ledger,
    compare_runs,
    load_config,
    load_ledger,
    load_run,
    verify_ledger,
)
from .formatters import (
    format_case_diff_json,
    format_case_diff_table,
    format_comparison_csv,
    format_comparison_json,
    format_comparison_markdown,
    format_comparison_table,
    format_history_csv,
    format_history_json,
    format_history_markdown,
    format_history_table,
    format_run_junit_xml,
    format_run_summary_json,
    format_run_summary_markdown,
    format_run_summary_table,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eval-ledger",
        description="Zero-dependency deterministic benchmark & eval regression ledger.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record", help="Validate and append a run snapshot to a hash-chained ledger.")
    rec.add_argument("run_file", help="Path to run JSON file.")
    rec.add_argument("--ledger", required=True, help="Path to JSONL ledger file.")
    rec.add_argument("--quiet", action="store_true", help="Suppress confirmation output.")

    cmp_p = sub.add_parser("compare", help="Compare a candidate run against a baseline run.")
    cmp_p.add_argument("baseline", nargs="?", default=None, help="Path to baseline run JSON file.")
    cmp_p.add_argument("candidate", nargs="?", default=None, help="Path to candidate run JSON file.")
    cmp_p.add_argument("--ledger", default=None, help="Compare the last two recorded entries in a JSONL ledger.")
    cmp_p.add_argument("--suite", default=None, help="Filter --ledger entries to a specific suite name.")
    cmp_p.add_argument("--max-regression-pct", type=float, default=None, help="Allowed regression %% (default: 5.0).")
    cmp_p.add_argument("--max-p95-regression-pct", type=float, default=None, help="Allowed p95 tail regression %%.")
    cmp_p.add_argument("--min-pass-rate", type=float, default=None, help="Minimum required pass rate (0.0–1.0).")
    cmp_p.add_argument("--min-cases", type=int, default=None, help="Fail if candidate has fewer than N cases.")
    cmp_p.add_argument("--fail-on-missing-cases", action="store_true", help="Fail if any baseline case is missing from candidate.")
    cmp_p.add_argument("--allow-new-failures", action="store_true", help="Do not fail solely on newly failing cases.")
    cmp_p.add_argument("--higher-is-better", action="append", default=[], help="Force metric direction: higher.")
    cmp_p.add_argument("--lower-is-better", action="append", default=[], help="Force metric direction: lower.")
    cmp_p.add_argument("--config", default=None, help="Path to JSON config file with comparison defaults.")
    cmp_p.add_argument("--format", choices=("table", "markdown", "json", "csv"), default="table", help="Output format.")

    hist = sub.add_parser("history", help="Display recorded entries in a ledger.")
    hist.add_argument("ledger", help="Path to JSONL ledger file.")
    hist.add_argument("--suite", default=None, help="Filter ledger entries to a specific suite name.")
    hist.add_argument("--limit", type=int, default=None, help="Show only the last N ledger entries.")
    hist.add_argument("--format", choices=("table", "markdown", "json", "csv"), default="table", help="Output format.")

    ver = sub.add_parser("verify", help="Verify SHA-256 chain integrity of a ledger.")
    ver.add_argument("ledger", help="Path to JSONL ledger file.")
    ver.add_argument("--format", choices=("text", "json"), default="text", help="Output format.")

    val = sub.add_parser("validate", help="Validate one or more run JSON files without recording them.")
    val.add_argument("run_files", nargs="+", help="Paths to run JSON files.")

    summ = sub.add_parser("summary", help="Print aggregate per-metric statistics for a run JSON file.")
    summ.add_argument("run_file", help="Path to run JSON file.")
    summ.add_argument("--format", choices=("table", "markdown", "json"), default="table", help="Output format.")

    diff_p = sub.add_parser("diff-cases", help="Compare pass/fail status case by case between two runs.")
    diff_p.add_argument("baseline", help="Path to baseline run JSON file.")
    diff_p.add_argument("candidate", help="Path to candidate run JSON file.")
    diff_p.add_argument("--format", choices=("table", "json"), default="table", help="Output format.")

    init_p = sub.add_parser("init-config", help="Write a starter .eval-ledger.json configuration file.")
    init_p.add_argument("--output", default=".eval-ledger.json", help="Destination path (default: .eval-ledger.json).")
    init_p.add_argument("--force", action="store_true", help="Overwrite an existing config file.")

    junit_p = sub.add_parser("export-junit", help="Export a run JSON snapshot as JUnit XML.")
    junit_p.add_argument("run_file", help="Path to run JSON file.")
    junit_p.add_argument("--output", default=None, help="Optional XML output path (defaults to stdout).")

    suites_p = sub.add_parser("list-suites", help="List unique benchmark suites recorded in a ledger.")
    suites_p.add_argument("ledger", help="Path to JSONL ledger file.")
    suites_p.add_argument("--format", choices=("text", "json"), default="text", help="Output format.")

    cnt_p = sub.add_parser("count", help="Print the number of recorded entries in a ledger.")
    cnt_p.add_argument("ledger", help="Path to JSONL ledger file.")
    cnt_p.add_argument("--suite", default=None, help="Filter to a specific suite name.")

    cases_p = sub.add_parser("cases", help="List sorted case IDs in a run JSON file.")
    cases_p.add_argument("run_file", help="Path to run JSON file.")
    cases_p.add_argument("--format", choices=("text", "json"), default="text", help="Output format.")

    metrics_p = sub.add_parser("metrics", help="List sorted numeric metric names in a run JSON file.")
    metrics_p.add_argument("run_file", help="Path to run JSON file.")
    metrics_p.add_argument("--format", choices=("text", "json"), default="text", help="Output format.")

    pr_p = sub.add_parser("pass-rate", help="Print the pass rate (0.0-1.0) of a run JSON file.")
    pr_p.add_argument("run_file", help="Path to run JSON file.")

    latest_p = sub.add_parser("latest", help="Print metadata for the latest recorded run in a ledger.")
    latest_p.add_argument("ledger", help="Path to JSONL ledger file.")
    latest_p.add_argument("--format", choices=("text", "json"), default="text", help="Output format.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "record":
            snap = load_run(args.run_file)
            sealed = append_ledger(args.ledger, snap)
            if not args.quiet:
                print(
                    f"Recorded {sealed.run_id} ({sealed.passed_cases}/{sealed.total_cases} passed) "
                    f"-> {args.ledger} [digest: {sealed.digest[:12]}]"
                )
            return 0

        if args.command == "compare":
            cfg = load_config(args.config) if args.config else {}
            if args.ledger:
                if args.baseline or args.candidate:
                    raise LedgerError("Cannot combine --ledger with positional baseline/candidate paths.")
                entries = load_ledger(args.ledger)
                if args.suite:
                    entries = [e for e in entries if e.suite == args.suite]
                if len(entries) < 2:
                    raise LedgerError(f"{args.ledger}: need at least 2 recorded entries to compare.")
                baseline, candidate = entries[-2], entries[-1]
            else:
                if not args.baseline or not args.candidate:
                    raise LedgerError("Provide both baseline and candidate run files, or pass --ledger.")
                baseline = load_run(args.baseline)
                candidate = load_run(args.candidate)
            if args.min_cases is not None and candidate.total_cases < args.min_cases:
                raise LedgerError(
                    f"Candidate run has {candidate.total_cases} case(s), below --min-cases {args.min_cases}."
                )
            if args.fail_on_missing_cases:
                missing_cases = sorted({c.case_id for c in baseline.cases} - {c.case_id for c in candidate.cases})
                if missing_cases:
                    raise LedgerError(
                        f"Candidate run is missing baseline case(s): {', '.join(missing_cases)}."
                    )
            max_reg = args.max_regression_pct if args.max_regression_pct is not None else cfg.get("max_regression_pct", 5.0)
            max_p95 = args.max_p95_regression_pct if args.max_p95_regression_pct is not None else cfg.get("max_p95_regression_pct")
            min_pr = args.min_pass_rate if args.min_pass_rate is not None else cfg.get("min_pass_rate")
            fail_new = False if args.allow_new_failures else cfg.get("fail_on_new_failures", True)
            higher = list(cfg.get("higher_is_better", [])) + list(args.higher_is_better)
            lower = list(cfg.get("lower_is_better", [])) + list(args.lower_is_better)
            report = compare_runs(
                baseline,
                candidate,
                max_regression_pct=max_reg,
                max_p95_regression_pct=max_p95,
                min_pass_rate=min_pr,
                fail_on_new_failures=fail_new,
                higher_is_better=higher,
                lower_is_better=lower,
            )
            if args.format == "markdown":
                print(format_comparison_markdown(report))
            elif args.format == "json":
                print(format_comparison_json(report))
            elif args.format == "csv":
                print(format_comparison_csv(report))
            else:
                print(format_comparison_table(report))
            return 1 if report.regressed else 0

        if args.command == "history":
            entries = load_ledger(args.ledger)
            if args.suite:
                entries = [e for e in entries if e.suite == args.suite]
            if args.limit is not None:
                n = max(0, args.limit)
                entries = entries[-n:] if n else []
            if args.format == "markdown":
                print(format_history_markdown(entries))
            elif args.format == "json":
                print(format_history_json(entries))
            elif args.format == "csv":
                print(format_history_csv(entries))
            else:
                print(format_history_table(entries))
            return 0

        if args.command == "verify":
            ok, errors = verify_ledger(args.ledger)
            entries = load_ledger(args.ledger) if ok else []
            if args.format == "json":
                print(json.dumps({"ok": ok, "entries": len(entries), "errors": errors}, indent=2, sort_keys=True))
                return 0 if ok else 1
            if ok:
                print(f"OK: verified {len(entries)} chained ledger entr{'y' if len(entries) == 1 else 'ies'}.")
                return 0
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1

        if args.command == "validate":
            failed = 0
            for file_arg in args.run_files:
                try:
                    snap = load_run(file_arg)
                except LedgerError as exc:
                    print(f"INVALID: {file_arg}: {exc}", file=sys.stderr)
                    failed += 1
                else:
                    print(f"VALID: {file_arg} ({snap.run_id}, {snap.passed_cases}/{snap.total_cases} passed)")
            return 2 if failed else 0

        if args.command == "summary":
            snap = load_run(args.run_file)
            if args.format == "markdown":
                print(format_run_summary_markdown(snap))
            elif args.format == "json":
                print(format_run_summary_json(snap))
            else:
                print(format_run_summary_table(snap))
            return 0

        if args.command == "diff-cases":
            baseline = load_run(args.baseline)
            candidate = load_run(args.candidate)
            if args.format == "json":
                print(format_case_diff_json(baseline, candidate))
            else:
                print(format_case_diff_table(baseline, candidate))
            return 0

        if args.command == "init-config":
            dest = Path(args.output)
            if dest.exists() and not args.force:
                raise LedgerError(f"{dest} already exists. Pass --force to overwrite.")
            starter = {
                "max_regression_pct": 5.0,
                "max_p95_regression_pct": 10.0,
                "min_pass_rate": 0.9,
                "fail_on_new_failures": True,
                "higher_is_better": [],
                "lower_is_better": [],
            }
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(starter, indent=2) + "\n", encoding="utf-8")
            print(f"Wrote starter config -> {dest}")
            return 0

        if args.command == "export-junit":
            snap = load_run(args.run_file)
            xml_text = format_run_junit_xml(snap)
            if args.output:
                Path(args.output).write_text(xml_text + "\n", encoding="utf-8")
                print(f"Wrote JUnit XML -> {args.output}")
            else:
                print(xml_text)
            return 0

        if args.command == "list-suites":
            entries = load_ledger(args.ledger)
            counts: dict[str, int] = {}
            for entry in entries:
                counts[entry.suite] = counts.get(entry.suite, 0) + 1
            if args.format == "json":
                print(json.dumps(dict(sorted(counts.items())), indent=2, sort_keys=True))
            elif not counts:
                print("Ledger is empty.")
            else:
                for suite_name in sorted(counts):
                    print(f"{suite_name} ({counts[suite_name]} run{'s' if counts[suite_name] != 1 else ''})")
            return 0

        if args.command == "count":
            entries = load_ledger(args.ledger)
            if args.suite:
                entries = [e for e in entries if e.suite == args.suite]
            print(len(entries))
            return 0

        if args.command == "cases":
            snap = load_run(args.run_file)
            ids = sorted(c.case_id for c in snap.cases)
            if args.format == "json":
                print(json.dumps(ids, indent=2))
            else:
                for cid in ids:
                    print(cid)
            return 0

        if args.command == "metrics":
            snap = load_run(args.run_file)
            names = sorted(snap.summary_stats())
            if args.format == "json":
                print(json.dumps(names, indent=2))
            else:
                for name in names:
                    print(name)
            return 0

        if args.command == "pass-rate":
            snap = load_run(args.run_file)
            print(f"{snap.pass_rate:.4f}")
            return 0

        if args.command == "latest":
            entries = load_ledger(args.ledger)
            if not entries:
                raise LedgerError(f"{args.ledger}: ledger is empty.")
            last = entries[-1]
            if args.format == "json":
                print(
                    json.dumps(
                        {
                            "run_id": last.run_id,
                            "suite": last.suite,
                            "pass_rate": last.pass_rate,
                            "digest": last.digest,
                        },
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(f"{last.run_id} ({last.suite}) pass_rate={last.pass_rate:.4f} digest={last.digest[:12]}")
            return 0

    except LedgerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return 2
