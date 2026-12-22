"""Unit tests for eval-ledger core, ledger integrity, formatters, and CLI."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eval_ledger.cli import main
from eval_ledger.core import (
    LedgerError,
    append_ledger,
    compare_runs,
    infer_direction,
    load_config,
    load_ledger,
    load_run,
    parse_run,
    percentile,
    verify_ledger,
)
from eval_ledger.formatters import format_comparison_markdown, format_comparison_table

EXAMPLES = ROOT / "examples"


class TestCoreStatsAndValidation(unittest.TestCase):
    def test_percentile_interpolation(self) -> None:
        self.assertEqual(percentile([42.0], 0.95), 42.0)
        self.assertAlmostEqual(percentile([10.0, 20.0, 30.0, 40.0], 0.5), 25.0)
        self.assertAlmostEqual(percentile([10.0, 20.0, 30.0, 40.0], 0.95), 38.5)
        with self.assertRaises(LedgerError):
            percentile([], 0.95)

    def test_infer_direction_defaults_and_overrides(self) -> None:
        self.assertEqual(infer_direction("accuracy"), "higher")
        self.assertEqual(infer_direction("latency_ms"), "lower")
        self.assertEqual(infer_direction("rmse"), "lower")
        self.assertEqual(infer_direction("custom_loss"), "lower")
        self.assertEqual(infer_direction("latency_ms", higher_is_better=["latency_ms"]), "higher")
        self.assertEqual(infer_direction("score", lower_is_better=["score"]), "lower")

    def test_parse_run_rejects_invalid_inputs(self) -> None:
        with self.assertRaises(LedgerError):
            parse_run({"run_id": "", "cases": []})
        with self.assertRaises(LedgerError):
            parse_run(
                {
                    "run_id": "r1",
                    "cases": [
                        {"id": "c1", "passed": True, "metrics": {"x": 1}},
                        {"id": "c1", "passed": False, "metrics": {"x": 2}},
                    ],
                }
            )
        with self.assertRaises(LedgerError):
            parse_run(
                {
                    "run_id": "r1",
                    "cases": [{"id": "c1", "passed": True, "metrics": {"x": float("nan")}}],
                }
            )


class TestLedgerChaining(unittest.TestCase):
    def test_append_and_verify_chain(self) -> None:
        baseline = load_run(EXAMPLES / "baseline.json")
        candidate = load_run(EXAMPLES / "candidate.json")
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / "runs.jsonl"
            s1 = append_ledger(ledger_path, baseline)
            s2 = append_ledger(ledger_path, candidate)
            self.assertEqual(s2.prev_digest, s1.digest)
            ok, errors = verify_ledger(ledger_path)
            self.assertTrue(ok, msg=errors)
            self.assertEqual(len(load_ledger(ledger_path)), 2)

            # Tamper with a single metric inside the first entry.
            lines = ledger_path.read_text(encoding="utf-8").splitlines()
            first = json.loads(lines[0])
            first["cases"][0]["metrics"]["accuracy"] = 0.99
            lines[0] = json.dumps(first)
            ledger_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            ok_after, errors_after = verify_ledger(ledger_path)
            self.assertFalse(ok_after)
            self.assertTrue(any("digest mismatch" in err for err in errors_after))


class TestComparisonAndFormatting(unittest.TestCase):
    def test_improvement_passes(self) -> None:
        baseline = load_run(EXAMPLES / "baseline.json")
        candidate = load_run(EXAMPLES / "candidate.json")
        report = compare_runs(baseline, candidate, max_regression_pct=5.0)
        self.assertFalse(report.regressed)
        self.assertEqual(report.newly_failed, ())
        self.assertEqual(report.newly_passed, ("citation-grounding",))
        md = format_comparison_markdown(report)
        self.assertIn("### eval-ledger: PASS", md)
        self.assertIn("`citation-grounding`", md)

    def test_regression_detected(self) -> None:
        baseline = load_run(EXAMPLES / "baseline.json")
        regressed = load_run(EXAMPLES / "candidate_regressed.json")
        report = compare_runs(baseline, regressed, max_regression_pct=5.0)
        self.assertTrue(report.regressed)
        self.assertIn("peak-detect-raman", report.newly_failed)
        table = format_comparison_table(report)
        self.assertIn("REGRESSION DETECTED", table)
        self.assertIn("FAIL", table)

    def test_min_pass_rate_threshold(self) -> None:
        baseline = load_run(EXAMPLES / "baseline.json")
        candidate = load_run(EXAMPLES / "candidate.json")
        report = compare_runs(baseline, candidate, min_pass_rate=1.0)
        self.assertFalse(report.regressed)
        strict = compare_runs(baseline, load_run(EXAMPLES / "candidate_regressed.json"), min_pass_rate=0.8)
        self.assertTrue(strict.regressed)
        self.assertTrue(any("below threshold" in r for r in strict.reasons))


class TestCLI(unittest.TestCase):
    def test_cli_record_history_verify_and_compare(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = str(Path(tmp) / "eval.jsonl")

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["record", str(EXAMPLES / "baseline.json"), "--ledger", ledger_path])
            self.assertEqual(code, 0)
            self.assertIn("Recorded v1.0.0-baseline", out.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["verify", ledger_path])
            self.assertEqual(code, 0)
            self.assertIn("OK: verified 1 chained ledger entry", out.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["history", ledger_path])
            self.assertEqual(code, 0)
            self.assertIn("v1.0.0-baseline", out.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["history", ledger_path, "--format", "markdown"])
            self.assertEqual(code, 0)
            self.assertIn("| `v1.0.0-baseline` |", out.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["history", ledger_path, "--format", "json"])
            self.assertEqual(code, 0)
            hist_payload = json.loads(out.getvalue())
            self.assertEqual(len(hist_payload), 1)
            self.assertEqual(hist_payload[0]["run_id"], "v1.0.0-baseline")

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "compare",
                        str(EXAMPLES / "baseline.json"),
                        str(EXAMPLES / "candidate.json"),
                        "--format",
                        "json",
                    ]
                )
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertFalse(payload["regressed"])

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "compare",
                        str(EXAMPLES / "baseline.json"),
                        str(EXAMPLES / "candidate_regressed.json"),
                        "--format",
                        "markdown",
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("FAIL (Regression Detected)", out.getvalue())

            err = io.StringIO()
            with redirect_stderr(err):
                code = main(["compare", str(Path(tmp) / "missing.json"), str(EXAMPLES / "candidate.json")])
            self.assertEqual(code, 2)
            self.assertIn("error:", err.getvalue())

    def test_config_file_defaults_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / ".eval-ledger.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "max_regression_pct": 1.0,
                        "min_pass_rate": 0.9,
                        "fail_on_new_failures": True,
                        "lower_is_better": ["rmse"],
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_config(cfg_path)
            self.assertEqual(cfg["max_regression_pct"], 1.0)
            self.assertEqual(cfg["min_pass_rate"], 0.9)

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "compare",
                        str(EXAMPLES / "baseline.json"),
                        str(EXAMPLES / "candidate_regressed.json"),
                        "--config",
                        str(cfg_path),
                    ]
                )
            self.assertEqual(code, 1)

            bad_cfg = Path(tmp) / "bad.json"
            bad_cfg.write_text(json.dumps({"unknown_flag": 123}), encoding="utf-8")
            with self.assertRaises(LedgerError):
                load_config(bad_cfg)

    def test_validate_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "validate",
                        str(EXAMPLES / "baseline.json"),
                        str(EXAMPLES / "candidate.json"),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn("VALID:", out.getvalue())

            bad = Path(tmp) / "bad_run.json"
            bad.write_text(json.dumps({"run_id": "bad", "cases": []}), encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(["validate", str(bad)])
            self.assertEqual(code, 2)
            self.assertIn("INVALID:", err.getvalue())

    def test_csv_export_formats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = str(Path(tmp) / "csv_eval.jsonl")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["record", str(EXAMPLES / "baseline.json"), "--ledger", ledger_path]), 0)

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["history", ledger_path, "--format", "csv"])
            self.assertEqual(code, 0)
            lines = out.getvalue().strip().splitlines()
            self.assertEqual(lines[0], "index,run_id,suite,passed_cases,total_cases,pass_rate,digest,created_at")
            self.assertIn("v1.0.0-baseline", lines[1])

            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "compare",
                        str(EXAMPLES / "baseline.json"),
                        str(EXAMPLES / "candidate.json"),
                        "--format",
                        "csv",
                    ]
                )
            self.assertEqual(code, 0)
            cmp_lines = out.getvalue().strip().splitlines()
            self.assertTrue(cmp_lines[0].startswith("metric,direction,baseline_mean"))
            self.assertTrue(any(line.startswith("accuracy,higher,") for line in cmp_lines[1:]))

    def test_summary_command(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["summary", str(EXAMPLES / "baseline.json")]), 0)
        self.assertIn("eval-ledger summary: v1.0.0-baseline", out.getvalue())
        self.assertIn("accuracy", out.getvalue())

        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["summary", str(EXAMPLES / "candidate.json"), "--format", "markdown"]), 0)
        self.assertIn("### eval-ledger summary: `v1.1.0-candidate`", out.getvalue())

        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["summary", str(EXAMPLES / "candidate.json"), "--format", "json"]), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["pass_rate"], 1.0)
        self.assertIn("rmse", data["metrics"])

    def test_compare_ledger_latest_two(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = str(Path(tmp) / "latest.jsonl")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["record", str(EXAMPLES / "baseline.json"), "--ledger", ledger_path]), 0)
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(main(["compare", "--ledger", ledger_path]), 2)
            self.assertIn("at least 2", err.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["record", str(EXAMPLES / "candidate.json"), "--ledger", ledger_path]), 0)

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["compare", "--ledger", ledger_path]), 0)
            self.assertIn("v1.0.0-baseline", out.getvalue())
            self.assertIn("v1.1.0-candidate", out.getvalue())

    def test_suite_filter_on_history_and_compare(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = str(Path(tmp) / "multi_suite.jsonl")
            other_path = Path(tmp) / "other_suite.json"
            other_data = json.loads((EXAMPLES / "baseline.json").read_text(encoding="utf-8"))
            other_data["run_id"] = "other-run-1"
            other_data["suite"] = "other-suite"
            other_path.write_text(json.dumps(other_data), encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["record", str(EXAMPLES / "baseline.json"), "--ledger", ledger_path]), 0)
                self.assertEqual(main(["record", str(other_path), "--ledger", ledger_path]), 0)
                self.assertEqual(main(["record", str(EXAMPLES / "candidate.json"), "--ledger", ledger_path]), 0)

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["history", ledger_path, "--suite", "other-suite"]), 0)
            self.assertIn("other-run-1", out.getvalue())
            self.assertNotIn("v1.0.0-baseline", out.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["compare", "--ledger", ledger_path, "--suite", "speclab-agent-bench"]), 0)
            self.assertIn("v1.0.0-baseline", out.getvalue())
            self.assertIn("v1.1.0-candidate", out.getvalue())

    def test_diff_cases_command(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(
                main(["diff-cases", str(EXAMPLES / "baseline.json"), str(EXAMPLES / "candidate_regressed.json")]),
                0,
            )
        self.assertIn("peak-detect-raman", out.getvalue())
        self.assertIn("REGRESSED", out.getvalue())

        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(
                main(["diff-cases", str(EXAMPLES / "baseline.json"), str(EXAMPLES / "candidate.json"), "--format", "json"]),
                0,
            )
        data = json.loads(out.getvalue())
        changes = {row["id"]: row["change"] for row in data["cases"]}
        self.assertEqual(changes["citation-grounding"], "fixed")

    def test_max_p95_regression_guard(self) -> None:
        base = parse_run(
            {
                "run_id": "b",
                "cases": [
                    {"id": "c1", "passed": True, "metrics": {"latency_ms": 10}},
                    {"id": "c2", "passed": True, "metrics": {"latency_ms": 10}},
                    {"id": "c3", "passed": True, "metrics": {"latency_ms": 10}},
                ],
            }
        )
        cand = parse_run(
            {
                "run_id": "c",
                "cases": [
                    {"id": "c1", "passed": True, "metrics": {"latency_ms": 5}},
                    {"id": "c2", "passed": True, "metrics": {"latency_ms": 5}},
                    {"id": "c3", "passed": True, "metrics": {"latency_ms": 20}},
                ],
            }
        )
        # Mean is unchanged (10.0), so mean-only passes while p95 guard catches tail spike!
        self.assertFalse(compare_runs(base, cand, max_regression_pct=5.0).regressed)
        strict = compare_runs(base, cand, max_regression_pct=5.0, max_p95_regression_pct=10.0)
        self.assertTrue(strict.regressed)
        self.assertTrue(any("p95 increased" in r for r in strict.reasons))

    def test_init_config_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / ".eval-ledger.json"
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["init-config", "--output", str(dest)]), 0)
            self.assertTrue(dest.exists())
            cfg = load_config(dest)
            self.assertEqual(cfg["max_regression_pct"], 5.0)
            self.assertEqual(cfg["max_p95_regression_pct"], 10.0)

            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(main(["init-config", "--output", str(dest)]), 2)
            self.assertIn("already exists", err.getvalue())

            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["init-config", "--output", str(dest), "--force"]), 0)

    def test_export_junit_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "report.xml"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["export-junit", str(EXAMPLES / "baseline.json"), "--output", str(dest)]), 0)
            xml = dest.read_text(encoding="utf-8")
            self.assertIn('<testsuite name="speclab-agent-bench" tests="4" failures="1"', xml)
            self.assertIn('name="citation-grounding"', xml)

    def test_min_cases_guard(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["compare", str(EXAMPLES / "baseline.json"), str(EXAMPLES / "candidate.json"), "--min-cases", "10"])
        self.assertEqual(code, 2)
        self.assertIn("--min-cases 10", err.getvalue())

    def test_list_suites_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = str(Path(tmp) / "suites.jsonl")
            other_path = Path(tmp) / "alpha.json"
            other_data = json.loads((EXAMPLES / "baseline.json").read_text(encoding="utf-8"))
            other_data["run_id"] = "alpha-1"
            other_data["suite"] = "alpha-bench"
            other_path.write_text(json.dumps(other_data), encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["record", str(EXAMPLES / "baseline.json"), "--ledger", ledger_path]), 0)
                self.assertEqual(main(["record", str(other_path), "--ledger", ledger_path]), 0)
                self.assertEqual(main(["record", str(EXAMPLES / "candidate.json"), "--ledger", ledger_path]), 0)

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["list-suites", ledger_path]), 0)
            self.assertEqual(
                out.getvalue().strip().splitlines(),
                ["alpha-bench (1 run)", "speclab-agent-bench (2 runs)"],
            )
            out_j = io.StringIO()
            with redirect_stdout(out_j):
                self.assertEqual(main(["list-suites", ledger_path, "--format", "json"]), 0)
            self.assertEqual(json.loads(out_j.getvalue()), {"alpha-bench": 1, "speclab-agent-bench": 2})

    def test_fail_on_missing_cases_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            truncated = Path(tmp) / "truncated.json"
            data = json.loads((EXAMPLES / "candidate.json").read_text(encoding="utf-8"))
            data["cases"] = data["cases"][:2]
            truncated.write_text(json.dumps(data), encoding="utf-8")

            err = io.StringIO()
            with redirect_stderr(err):
                code = main(
                    ["compare", str(EXAMPLES / "baseline.json"), str(truncated), "--fail-on-missing-cases"]
                )
            self.assertEqual(code, 2)
            self.assertIn("missing baseline case(s)", err.getvalue())

    def test_record_quiet_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = str(Path(tmp) / "quiet.jsonl")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["record", str(EXAMPLES / "baseline.json"), "--ledger", ledger_path, "--quiet"]), 0)
            self.assertEqual(out.getvalue(), "")
            out_c = io.StringIO()
            with redirect_stdout(out_c):
                self.assertEqual(main(["count", ledger_path]), 0)
            self.assertEqual(out_c.getvalue().strip(), "1")

    def test_history_limit_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = str(Path(tmp) / "lim.jsonl")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["record", str(EXAMPLES / "baseline.json"), "--ledger", ledger_path]), 0)
                self.assertEqual(main(["record", str(EXAMPLES / "candidate.json"), "--ledger", ledger_path]), 0)
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["history", ledger_path, "--limit", "1", "--format", "json"]), 0)
            rows = json.loads(out.getvalue())
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["run_id"], "v1.1.0-candidate")
            out_v = io.StringIO()
            with redirect_stdout(out_v):
                self.assertEqual(main(["verify", ledger_path, "--format", "json"]), 0)
            self.assertTrue(json.loads(out_v.getvalue())["ok"])

    def test_cases_command(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["cases", str(EXAMPLES / "baseline.json")]), 0)
        self.assertIn("baseline-removal-snr", out.getvalue())
        out_j = io.StringIO()
        with redirect_stdout(out_j):
            self.assertEqual(main(["cases", str(EXAMPLES / "baseline.json"), "--format", "json"]), 0)
        self.assertEqual(len(json.loads(out_j.getvalue())), 4)

    def test_metrics_command(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["metrics", str(EXAMPLES / "baseline.json")]), 0)
        self.assertEqual(out.getvalue().strip().splitlines(), ["accuracy", "latency_ms", "rmse"])
        out_j = io.StringIO()
        with redirect_stdout(out_j):
            self.assertEqual(main(["metrics", str(EXAMPLES / "baseline.json"), "--format", "json"]), 0)
        self.assertEqual(json.loads(out_j.getvalue()), ["accuracy", "latency_ms", "rmse"])

    def test_pass_rate_command(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["pass-rate", str(EXAMPLES / "baseline.json")]), 0)
        self.assertEqual(out.getvalue().strip(), "0.7500")

    def test_version_flag(self) -> None:
        out = io.StringIO()
        with self.assertRaises(SystemExit) as ctx, redirect_stdout(out):
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("eval-ledger", out.getvalue())

    def test_latest_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = str(Path(tmp) / "lat.jsonl")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["record", str(EXAMPLES / "baseline.json"), "--ledger", ledger_path]), 0)
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["latest", ledger_path, "--format", "json"]), 0)
            self.assertEqual(json.loads(out.getvalue())["run_id"], "v1.0.0-baseline")


if __name__ == "__main__":
    unittest.main()
