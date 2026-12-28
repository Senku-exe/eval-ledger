# Architecture — `eval-ledger`

> Zero-dependency deterministic benchmark & agent eval regression ledger for CI and reproducible research.

## Package Layout

- `src/eval_ledger/` — Zero-dependency core implementation and CLI entry point (`eval-ledger`).
- `tests/` — Standard-library `unittest` suite covering core logic and edge cases.
- `.github/workflows/ci.yml` — SHA-pinned Python 3.10–3.14 test matrix.
- `.github/workflows/security.yml` — AST security, secret scan, workflow policy & CycloneDX 1.5 SBOM.

## Design Invariants

1. **Zero Runtime Dependencies:** Uses only the Python standard library for auditable, fast CI execution.
2. **Determinism:** Identical inputs yield reproducible outputs across platforms and Python versions.
3. **Security First:** Explicit least-privilege Actions, private disclosure, and tamper-evident provenance artifacts.
