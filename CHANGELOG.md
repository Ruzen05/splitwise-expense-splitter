# Changelog

## 0.1.0 - 2026-12-08

- Initial release of `splitwise-expense-splitter`.
- Added cent-exact EQUAL, EXACT, and PERCENTAGE expense splitting engines with zero-penny drift.
- Added greedy minimum-transfer debt simplification (`simplify_debts`) and settlement recording.
- Added SQLite persistence, category breakdown SVG charts, Rich CLI (`split-settle`), and FastAPI group ledger UI.
