"""Core data structures, statistics, hashing, and regression comparison."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

DEFAULT_LOWER_IS_BETTER_PREFIXES = (
    "latency",
    "duration",
    "time",
    "error",
    "loss",
    "mae",
    "rmse",
    "mse",
    "cost",
    "p50",
    "p90",
    "p95",
    "p99",
    "memory",
    "cpu",
    "tokens",
)

GENESIS_DIGEST = "0" * 64


class LedgerError(ValueError):
    """Raised when a run file or ledger JSONL fails validation."""


@dataclass(frozen=True)
class CaseResult:
    """Single benchmark/evaluation test case result."""

    case_id: str
    passed: bool
    metrics: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.case_id,
            "passed": self.passed,
            "metrics": dict(sorted(self.metrics.items())),
        }


@dataclass(frozen=True)
class RunSnapshot:
    """Normalized benchmark run snapshot suitable for hashing and ledger storage."""

    run_id: str
    suite: str
    created_at: str
    metadata: dict[str, Any]
    cases: tuple[CaseResult, ...]
    prev_digest: str = GENESIS_DIGEST
    digest: str = ""

    @property
    def total_cases(self) -> int:
        return len(self.cases)

    @property
    def passed_cases(self) -> int:
        return sum(1 for c in self.cases if c.passed)

    @property
    def pass_rate(self) -> float:
        if not self.cases:
            return 0.0
        return self.passed_cases / self.total_cases

    def metric_values(self) -> dict[str, list[float]]:
        values: dict[str, list[float]] = {}
        for case in self.cases:
            for key, val in case.metrics.items():
                values.setdefault(key, []).append(val)
        return values

    def summary_stats(self) -> dict[str, dict[str, float]]:
        stats_map: dict[str, dict[str, float]] = {}
        for key, vals in sorted(self.metric_values().items()):
            ordered = sorted(vals)
            stats_map[key] = {
                "count": float(len(ordered)),
                "mean": statistics.fmean(ordered),
                "median": statistics.median(ordered),
                "p95": percentile(ordered, 0.95),
                "min": ordered[0],
                "max": ordered[-1],
            }
        return stats_map

    def payload_dict(self) -> dict[str, Any]:
        """Canonical dict excluding the self-referential digest field."""
        return {
            "run_id": self.run_id,
            "suite": self.suite,
            "created_at": self.created_at,
            "metadata": self.metadata,
            "cases": [c.to_dict() for c in sorted(self.cases, key=lambda item: item.case_id)],
            "prev_digest": self.prev_digest,
        }

    def to_dict(self) -> dict[str, Any]:
        data = self.payload_dict()
        data["digest"] = self.digest or compute_digest(data)
        return data


@dataclass(frozen=True)
class MetricDelta:
    """Comparison outcome for a single numeric metric."""

    name: str
    direction: str  # "higher" or "lower"
    baseline_mean: float
    candidate_mean: float
    delta: float
    pct_change: float | None
    baseline_p95: float
    candidate_p95: float
    regressed: bool
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "direction": self.direction,
            "baseline_mean": self.baseline_mean,
            "candidate_mean": self.candidate_mean,
            "delta": self.delta,
            "pct_change": self.pct_change,
            "baseline_p95": self.baseline_p95,
            "candidate_p95": self.candidate_p95,
            "regressed": self.regressed,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class ComparisonReport:
    """Full comparison between a baseline run and a candidate run."""

    suite: str
    baseline_run_id: str
    candidate_run_id: str
    baseline_pass_rate: float
    candidate_pass_rate: float
    pass_rate_delta: float
    newly_failed: tuple[str, ...]
    newly_passed: tuple[str, ...]
    metrics: tuple[MetricDelta, ...]
    regressed: bool
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite": self.suite,
            "baseline_run_id": self.baseline_run_id,
            "candidate_run_id": self.candidate_run_id,
            "baseline_pass_rate": self.baseline_pass_rate,
            "candidate_pass_rate": self.candidate_pass_rate,
            "pass_rate_delta": self.pass_rate_delta,
            "newly_failed": list(self.newly_failed),
            "newly_passed": list(self.newly_passed),
            "metrics": [m.to_dict() for m in self.metrics],
            "regressed": self.regressed,
            "reasons": list(self.reasons),
        }


def percentile(sorted_values: list[float], q: float) -> float:
    """Linearly interpolated percentile for a non-empty pre-sorted list."""
    if not sorted_values:
        raise LedgerError("Cannot compute percentile of empty sequence.")
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (len(sorted_values) - 1) * q
    low = math.floor(pos)
    high = math.ceil(pos)
    if low == high:
        return sorted_values[low]
    weight = pos - low
    return sorted_values[low] * (1.0 - weight) + sorted_values[high] * weight


def compute_digest(payload: Mapping[str, Any]) -> str:
    """Return deterministic SHA-256 hex digest of a canonical JSON payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_number(value: Any, context: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LedgerError(f"{context} must be a finite number, got {type(value).__name__}.")
    result = float(value)
    if not math.isfinite(result):
        raise LedgerError(f"{context} must be finite, got {value!r}.")
    return result


def parse_run(raw: Mapping[str, Any], *, source: str = "input") -> RunSnapshot:
    """Parse and validate a raw dict into a RunSnapshot."""
    if not isinstance(raw, Mapping):
        raise LedgerError(f"{source}: expected a JSON object.")

    run_id = raw.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip():
        raise LedgerError(f"{source}: 'run_id' must be a non-empty string.")

    suite = raw.get("suite", "default")
    if not isinstance(suite, str) or not suite.strip():
        raise LedgerError(f"{source}: 'suite' must be a non-empty string.")

    created_at = raw.get("created_at") or datetime.now(timezone.utc).isoformat()
    if not isinstance(created_at, str):
        raise LedgerError(f"{source}: 'created_at' must be an ISO-8601 string.")

    metadata = raw.get("metadata", {})
    if not isinstance(metadata, Mapping):
        raise LedgerError(f"{source}: 'metadata' must be an object.")

    raw_cases = raw.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise LedgerError(f"{source}: 'cases' must be a non-empty list.")

    cases: list[CaseResult] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_cases):
        if not isinstance(item, Mapping):
            raise LedgerError(f"{source}: cases[{idx}] must be an object.")
        case_id = item.get("id")
        if not isinstance(case_id, str) or not case_id.strip():
            raise LedgerError(f"{source}: cases[{idx}].id must be a non-empty string.")
        if case_id in seen_ids:
            raise LedgerError(f"{source}: duplicate case id {case_id!r}.")
        seen_ids.add(case_id)

        passed = item.get("passed")
        if not isinstance(passed, bool):
            raise LedgerError(f"{source}: cases[{idx}].passed must be a boolean.")

        raw_metrics = item.get("metrics", {})
        if not isinstance(raw_metrics, Mapping):
            raise LedgerError(f"{source}: cases[{idx}].metrics must be an object.")

        metrics = {
            str(k): _validate_number(v, f"{source}: cases[{idx}].metrics.{k}")
            for k, v in raw_metrics.items()
        }
        cases.append(CaseResult(case_id=case_id, passed=passed, metrics=metrics))

    prev_digest = raw.get("prev_digest", GENESIS_DIGEST)
    if not isinstance(prev_digest, str) or len(prev_digest) != 64:
        raise LedgerError(f"{source}: 'prev_digest' must be a 64-character hex string.")

    digest = raw.get("digest", "")
    if not isinstance(digest, str):
        raise LedgerError(f"{source}: 'digest' must be a string.")

    return RunSnapshot(
        run_id=run_id.strip(),
        suite=suite.strip(),
        created_at=created_at,
        metadata=dict(metadata),
        cases=tuple(cases),
        prev_digest=prev_digest,
        digest=digest,
    )


def load_run(path: str | Path) -> RunSnapshot:
    """Load and validate a single benchmark run JSON file."""
    file_path = Path(path)
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise LedgerError(f"Run file not found: {file_path}") from exc
    except json.JSONDecodeError as exc:
        raise LedgerError(f"{file_path}: invalid JSON ({exc}).") from exc
    return parse_run(data, source=str(file_path))


def load_config(path: str | Path) -> dict[str, Any]:
    """Load and validate an eval-ledger JSON configuration file."""
    file_path = Path(path)
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise LedgerError(f"Config file not found: {file_path}") from exc
    except json.JSONDecodeError as exc:
        raise LedgerError(f"{file_path}: invalid JSON ({exc}).") from exc

    if not isinstance(raw, Mapping):
        raise LedgerError(f"{file_path}: config must be a JSON object.")

    allowed = {
        "max_regression_pct",
        "max_p95_regression_pct",
        "min_pass_rate",
        "fail_on_new_failures",
        "higher_is_better",
        "lower_is_better",
    }
    unknown = sorted(set(raw.keys()) - allowed)
    if unknown:
        raise LedgerError(f"{file_path}: unknown config key(s): {', '.join(unknown)}.")

    config: dict[str, Any] = {}
    if "max_regression_pct" in raw:
        val = _validate_number(raw["max_regression_pct"], f"{file_path}: max_regression_pct")
        if val < 0:
            raise LedgerError(f"{file_path}: max_regression_pct must be non-negative.")
        config["max_regression_pct"] = val
    if "max_p95_regression_pct" in raw and raw["max_p95_regression_pct"] is not None:
        val = _validate_number(raw["max_p95_regression_pct"], f"{file_path}: max_p95_regression_pct")
        if val < 0:
            raise LedgerError(f"{file_path}: max_p95_regression_pct must be non-negative.")
        config["max_p95_regression_pct"] = val
    if "min_pass_rate" in raw and raw["min_pass_rate"] is not None:
        val = _validate_number(raw["min_pass_rate"], f"{file_path}: min_pass_rate")
        if not (0.0 <= val <= 1.0):
            raise LedgerError(f"{file_path}: min_pass_rate must be between 0.0 and 1.0.")
        config["min_pass_rate"] = val
    if "fail_on_new_failures" in raw:
        if not isinstance(raw["fail_on_new_failures"], bool):
            raise LedgerError(f"{file_path}: fail_on_new_failures must be a boolean.")
        config["fail_on_new_failures"] = raw["fail_on_new_failures"]
    for key in ("higher_is_better", "lower_is_better"):
        if key in raw:
            val = raw[key]
            if not isinstance(val, list) or not all(isinstance(item, str) for item in val):
                raise LedgerError(f"{file_path}: {key} must be a list of strings.")
            config[key] = list(val)
    return config


def load_ledger(path: str | Path) -> list[RunSnapshot]:
    """Load all RunSnapshots from a JSONL ledger file."""
    file_path = Path(path)
    if not file_path.exists():
        return []
    entries: list[RunSnapshot] = []
    for line_no, line in enumerate(file_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LedgerError(f"{file_path}:{line_no}: invalid JSON ({exc}).") from exc
        entries.append(parse_run(raw, source=f"{file_path}:{line_no}"))
    return entries


def append_ledger(ledger_path: str | Path, snapshot: RunSnapshot) -> RunSnapshot:
    """Append a run snapshot to a hash-chained JSONL ledger and return the sealed entry."""
    path = Path(ledger_path)
    existing = load_ledger(path)
    prev_digest = existing[-1].digest if existing else GENESIS_DIGEST
    if existing and not prev_digest:
        raise LedgerError(f"{path}: last entry is missing a digest.")

    unsigned = RunSnapshot(
        run_id=snapshot.run_id,
        suite=snapshot.suite,
        created_at=snapshot.created_at,
        metadata=snapshot.metadata,
        cases=snapshot.cases,
        prev_digest=prev_digest,
    )
    sealed_digest = compute_digest(unsigned.payload_dict())
    sealed = RunSnapshot(
        run_id=unsigned.run_id,
        suite=unsigned.suite,
        created_at=unsigned.created_at,
        metadata=unsigned.metadata,
        cases=unsigned.cases,
        prev_digest=prev_digest,
        digest=sealed_digest,
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(sealed.to_dict(), sort_keys=True, ensure_ascii=True) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)
    return sealed


def verify_ledger(ledger_path: str | Path) -> tuple[bool, list[str]]:
    """Verify hash-chain integrity of every entry in a JSONL ledger."""
    path = Path(ledger_path)
    if not path.exists():
        return False, [f"Ledger file not found: {path}"]
    try:
        entries = load_ledger(path)
    except LedgerError as exc:
        return False, [str(exc)]

    errors: list[str] = []
    expected_prev = GENESIS_DIGEST
    for idx, entry in enumerate(entries, start=1):
        if entry.prev_digest != expected_prev:
            errors.append(
                f"Entry #{idx} ({entry.run_id}): prev_digest mismatch "
                f"(expected {expected_prev[:12]}..., got {entry.prev_digest[:12]}...)."
            )
        recomputed = compute_digest(entry.payload_dict())
        if entry.digest != recomputed:
            errors.append(
                f"Entry #{idx} ({entry.run_id}): digest mismatch "
                f"(expected {recomputed[:12]}..., got {entry.digest[:12]}...)."
            )
        expected_prev = entry.digest
    return len(errors) == 0, errors


def infer_direction(
    metric_name: str,
    *,
    higher_is_better: Iterable[str] = (),
    lower_is_better: Iterable[str] = (),
) -> str:
    """Determine whether higher or lower values are better for a metric."""
    if metric_name in set(higher_is_better):
        return "higher"
    if metric_name in set(lower_is_better):
        return "lower"
    lowered = metric_name.lower()
    if lowered.startswith(DEFAULT_LOWER_IS_BETTER_PREFIXES) or lowered.endswith(
        ("_ms", "_s", "_sec", "_error", "_loss")
    ):
        return "lower"
    return "higher"


def compare_runs(
    baseline: RunSnapshot,
    candidate: RunSnapshot,
    *,
    max_regression_pct: float = 5.0,
    max_p95_regression_pct: float | None = None,
    min_pass_rate: float | None = None,
    fail_on_new_failures: bool = True,
    higher_is_better: Iterable[str] = (),
    lower_is_better: Iterable[str] = (),
) -> ComparisonReport:
    """Compare candidate against baseline and flag regressions."""
    if max_regression_pct < 0:
        raise LedgerError("max_regression_pct must be non-negative.")
    if max_p95_regression_pct is not None and max_p95_regression_pct < 0:
        raise LedgerError("max_p95_regression_pct must be non-negative.")

    base_cases = {c.case_id: c.passed for c in baseline.cases}
    cand_cases = {c.case_id: c.passed for c in candidate.cases}
    common_ids = sorted(set(base_cases) & set(cand_cases))
    newly_failed = tuple(cid for cid in common_ids if base_cases[cid] and not cand_cases[cid])
    newly_passed = tuple(cid for cid in common_ids if not base_cases[cid] and cand_cases[cid])

    base_stats = baseline.summary_stats()
    cand_stats = candidate.summary_stats()
    all_metrics = sorted(set(base_stats) & set(cand_stats))

    higher_set = set(higher_is_better)
    lower_set = set(lower_is_better)

    deltas: list[MetricDelta] = []
    reasons: list[str] = []

    if fail_on_new_failures and newly_failed:
        reasons.append(f"{len(newly_failed)} previously passing case(s) now fail: {', '.join(newly_failed)}")

    if min_pass_rate is not None and candidate.pass_rate < min_pass_rate:
        reasons.append(
            f"Candidate pass rate {candidate.pass_rate * 100:.1f}% is below threshold "
            f"{min_pass_rate * 100:.1f}%."
        )

    for name in all_metrics:
        direction = infer_direction(name, higher_is_better=higher_set, lower_is_better=lower_set)
        b_mean = base_stats[name]["mean"]
        c_mean = cand_stats[name]["mean"]
        delta = c_mean - b_mean
        pct_change = None if b_mean == 0.0 else (delta / abs(b_mean)) * 100.0

        regressed = False
        reason = ""
        if pct_change is not None:
            if direction == "higher" and pct_change < -max_regression_pct:
                regressed = True
                reason = f"{name} dropped {abs(pct_change):.2f}% (limit {max_regression_pct:.2f}%)"
            elif direction == "lower" and pct_change > max_regression_pct:
                regressed = True
                reason = f"{name} increased {pct_change:.2f}% (limit {max_regression_pct:.2f}%)"
        elif direction == "higher" and c_mean < b_mean:
            regressed = True
            reason = f"{name} dropped from 0.0 to {c_mean:.4g}"
        elif direction == "lower" and c_mean > b_mean:
            regressed = True
            reason = f"{name} increased from 0.0 to {c_mean:.4g}"

        b_p95 = base_stats[name]["p95"]
        c_p95 = cand_stats[name]["p95"]
        if max_p95_regression_pct is not None and b_p95 != 0.0:
            p95_pct = ((c_p95 - b_p95) / abs(b_p95)) * 100.0
            if direction == "higher" and p95_pct < -max_p95_regression_pct:
                regressed = True
                p95_msg = f"{name} p95 dropped {abs(p95_pct):.2f}% (limit {max_p95_regression_pct:.2f}%)"
                reason = f"{reason}; {p95_msg}" if reason else p95_msg
            elif direction == "lower" and p95_pct > max_p95_regression_pct:
                regressed = True
                p95_msg = f"{name} p95 increased {p95_pct:.2f}% (limit {max_p95_regression_pct:.2f}%)"
                reason = f"{reason}; {p95_msg}" if reason else p95_msg

        if regressed:
            reasons.append(reason)

        deltas.append(
            MetricDelta(
                name=name,
                direction=direction,
                baseline_mean=b_mean,
                candidate_mean=c_mean,
                delta=delta,
                pct_change=pct_change,
                baseline_p95=b_p95,
                candidate_p95=c_p95,
                regressed=regressed,
                reason=reason,
            )
        )

    return ComparisonReport(
        suite=candidate.suite,
        baseline_run_id=baseline.run_id,
        candidate_run_id=candidate.run_id,
        baseline_pass_rate=baseline.pass_rate,
        candidate_pass_rate=candidate.pass_rate,
        pass_rate_delta=candidate.pass_rate - baseline.pass_rate,
        newly_failed=newly_failed,
        newly_passed=newly_passed,
        metrics=tuple(deltas),
        regressed=bool(reasons),
        reasons=tuple(reasons),
    )
