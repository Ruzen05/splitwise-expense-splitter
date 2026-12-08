# Splitwise Expense Splitter

[![CI](https://github.com/Ruzen05/splitwise-expense-splitter/actions/workflows/ci.yml/badge.svg)](https://github.com/Ruzen05/splitwise-expense-splitter/actions/workflows/ci.yml)

A Splitwise-style group expense tracker and minimum-transfer debt settlement tool with integer-cent precision, SQLite persistence, a FastAPI dashboard/API, and a Rich CLI.

## Architecture

```mermaid
flowchart LR
    CLI[Typer CLI / FastAPI API] --> Store[ExpenseStore SQLite]
    CLI --> Splitter[Share Resolver: Equal / Exact / Percent / Shares]
    Store --> Balances[Net Balance Engine]
    Balances --> Simplifier[Greedy Min-Cash-Flow Simplifier]
    Simplifier --> Transfers[Minimal Settlement Plan]
```

## Features

- **Integer-cent precision** (`Decimal` -> cents) with deterministic remainder distribution.
- **Four split modes**: `equal`, `exact`, `percent`, and `shares`.
- **Debt simplification**: Greedy min-cash-flow matching reduces $O(N^2)$ pairwise debts to at most $N - 1$ transfers.
- **Manual settlement tracking**: Record repayments and verify zeroed net balances.
- **CLI & REST Dashboard**: Manage groups via `split-settle` CLI or FastAPI endpoints (`/api/groups`, `/api/groups/{id}/expenses`, `/api/groups/{id}/settlements`, `/api/groups/{id}/summary`).

## Quickstart

```bash
uv sync --dev
uv run split-settle create-group --name "Goa Trip" --members "Alice,Bob,Carol" --currency USD
uv run split-settle add-expense --group-id 1 --description "Hotel" --paid-by Alice --amount 90
uv run split-settle balances --group-id 1
```

## Development

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
```

## License

MIT
