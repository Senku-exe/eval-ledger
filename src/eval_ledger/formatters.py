"""Output formatters for terminal tables, Markdown PR summaries, and JSON."""

from __future__ import annotations

import csv
import io
import json
from typing import Sequence

from .core import ComparisonReport, RunSnapshot


def _fmt_num(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".") if abs(value) >= 1 else f"{value:.4g}"


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.2f}%"


def format_comparison_table(report: ComparisonReport) -> str:
    """Format a comparison report as a plain-text terminal table."""
    status = "REGRESSION DETECTED" if report.regressed else "PASS"
    lines = [
        f"eval-ledger comparison [{status}]",
        f"  suite     : {report.suite}",
        f"  baseline  : {report.baseline_run_id} (pass rate {report.baseline_pass_rate * 100:.1f}%)",
        f"  candidate : {report.candidate_run_id} (pass rate {report.candidate_pass_rate * 100:.1f}%)",
        "",
    ]
    if report.metrics:
        header = f"{'Metric':<24} {'Dir':<6} {'Baseline':>10} {'Candidate':>10} {'Delta':>10} {'Status':<8}"
        lines.append(header)
        lines.append("-" * len(header))
        for m in report.metrics:
            flag = "FAIL" if m.regressed else "OK"
            lines.append(
                f"{m.name:<24} {m.direction:<6} {_fmt_num(m.baseline_mean):>10} "
                f"{_fmt_num(m.candidate_mean):>10} {_fmt_pct(m.pct_change):>10} {flag:<8}"
            )
    if report.newly_failed:
        lines.append("")
        lines.append(f"Newly failing cases: {', '.join(report.newly_failed)}")
    if report.newly_passed:
        lines.append(f"Newly passing cases: {', '.join(report.newly_passed)}")
    if report.reasons:
        lines.append("")
        lines.append("Reasons:")
        for reason in report.reasons:
            lines.append(f"  - {reason}")
    return "\n".join(lines)


def format_comparison_markdown(report: ComparisonReport) -> str:
    """Format a comparison report as a GitHub-flavored Markdown PR summary."""
    badge = "FAIL (Regression Detected)" if report.regressed else "PASS"
    lines = [
        f"### eval-ledger: {badge}",
        "",
        f"- **Suite:** `{report.suite}`",
        f"- **Baseline → Candidate:** `{report.baseline_run_id}` → `{report.candidate_run_id}`",
        f"- **Pass Rate:** {report.baseline_pass_rate * 100:.1f}% → {report.candidate_pass_rate * 100:.1f}% "
        f"({report.pass_rate_delta * 100:+.1f} pp)",
        "",
    ]
    if report.metrics:
        lines.append("| Metric | Direction | Baseline | Candidate | Δ% | p95 (B → C) | Status |")
        lines.append("| :--- | :---: | ---: | ---: | ---: | :---: | :---: |")
        for m in report.metrics:
            flag = "REGRESSED" if m.regressed else "OK"
            lines.append(
                f"| `{m.name}` | {m.direction} | {_fmt_num(m.baseline_mean)} | "
                f"{_fmt_num(m.candidate_mean)} | {_fmt_pct(m.pct_change)} | "
                f"{_fmt_num(m.baseline_p95)} → {_fmt_num(m.candidate_p95)} | {flag} |"
            )
    if report.newly_failed:
        lines.append("")
        lines.append(f"**Newly failing cases:** {', '.join(f'`{c}`' for c in report.newly_failed)}")
    if report.newly_passed:
        lines.append(f"**Newly passing cases:** {', '.join(f'`{c}`' for c in report.newly_passed)}")
    return "\n".join(lines)


def format_comparison_json(report: ComparisonReport) -> str:
    """Format a comparison report as deterministic indented JSON."""
    return json.dumps(report.to_dict(), indent=2, sort_keys=True)


def format_comparison_csv(report: ComparisonReport) -> str:
    """Format metric comparison deltas as RFC 4180 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "metric",
            "direction",
            "baseline_mean",
            "candidate_mean",
            "delta",
            "pct_change",
            "baseline_p95",
            "candidate_p95",
            "regressed",
        ]
    )
    for m in report.metrics:
        writer.writerow(
            [
                m.name,
                m.direction,
                f"{m.baseline_mean:.6g}",
                f"{m.candidate_mean:.6g}",
                f"{m.delta:.6g}",
                "" if m.pct_change is None else f"{m.pct_change:.4f}",
                f"{m.baseline_p95:.6g}",
                f"{m.candidate_p95:.6g}",
                "true" if m.regressed else "false",
            ]
        )
    return buf.getvalue().rstrip("\n")


def format_history_table(entries: Sequence[RunSnapshot]) -> str:
    """Format ledger history as a concise table."""
    if not entries:
        return "Ledger is empty."
    header = f"{'#':>3}  {'Run ID':<22} {'Suite':<16} {'Pass':>10} {'Digest':<14} {'Timestamp'}"
    lines = [header, "-" * len(header)]
    for idx, entry in enumerate(entries, start=1):
        passed = f"{entry.passed_cases}/{entry.total_cases}"
        lines.append(
            f"{idx:>3}  {entry.run_id:<22} {entry.suite:<16} {passed:>10} "
            f"{entry.digest[:12]:<14} {entry.created_at}"
        )
    return "\n".join(lines)


def format_history_markdown(entries: Sequence[RunSnapshot]) -> str:
    """Format ledger history as a Markdown table."""
    if not entries:
        return "Ledger is empty."
    lines = [
        "| # | Run ID | Suite | Pass Rate | Digest | Timestamp |",
        "| ---: | :--- | :--- | ---: | :--- | :--- |",
    ]
    for idx, entry in enumerate(entries, start=1):
        lines.append(
            f"| {idx} | `{entry.run_id}` | `{entry.suite}` | "
            f"{entry.passed_cases}/{entry.total_cases} ({entry.pass_rate * 100:.1f}%) | "
            f"`{entry.digest[:12]}` | {entry.created_at} |"
        )
    return "\n".join(lines)


def format_history_json(entries: Sequence[RunSnapshot]) -> str:
    """Format ledger history as deterministic JSON."""
    payload = [
        {
            "run_id": e.run_id,
            "suite": e.suite,
            "created_at": e.created_at,
            "passed_cases": e.passed_cases,
            "total_cases": e.total_cases,
            "pass_rate": e.pass_rate,
            "prev_digest": e.prev_digest,
            "digest": e.digest,
        }
        for e in entries
    ]
    return json.dumps(payload, indent=2, sort_keys=True)


def format_history_csv(entries: Sequence[RunSnapshot]) -> str:
    """Format ledger history as RFC 4180 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["index", "run_id", "suite", "passed_cases", "total_cases", "pass_rate", "digest", "created_at"])
    for idx, entry in enumerate(entries, start=1):
        writer.writerow(
            [
                idx,
                entry.run_id,
                entry.suite,
                entry.passed_cases,
                entry.total_cases,
                f"{entry.pass_rate:.4f}",
                entry.digest,
                entry.created_at,
            ]
        )
    return buf.getvalue().rstrip("\n")
