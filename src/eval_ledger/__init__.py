"""eval-ledger: Deterministic benchmark & agent eval regression tracking."""

from .core import (
    CaseResult,
    ComparisonReport,
    LedgerError,
    MetricDelta,
    RunSnapshot,
    append_ledger,
    compare_runs,
    compute_digest,
    load_config,
    load_ledger,
    load_run,
    verify_ledger,
)

__all__ = [
    "CaseResult",
    "ComparisonReport",
    "LedgerError",
    "MetricDelta",
    "RunSnapshot",
    "append_ledger",
    "compare_runs",
    "compute_digest",
    "load_config",
    "load_ledger",
    "load_run",
    "verify_ledger",
]
__version__ = "0.7.0"
