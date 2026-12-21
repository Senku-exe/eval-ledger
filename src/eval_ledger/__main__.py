"""Allow invocation via `python -m eval_ledger`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
