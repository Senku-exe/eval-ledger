# Contributing to eval-ledger

Thanks for contributing to **Senku.exe / eval-ledger**!

## Development Setup

`eval-ledger` has **zero runtime dependencies** and uses Python's standard library (`>=3.10`):

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

## Guidelines

1. Keep runtime dependencies at zero (standard library only).
2. Add unit tests in `tests/test_eval_ledger.py` for any new behavior or edge case.
3. Preserve deterministic output ordering and canonical SHA-256 ledger digests.
4. Keep pull requests focused and concise.
