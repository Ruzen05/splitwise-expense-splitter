"""Tests for split resolution, debt simplification, CLI, and FastAPI endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from splitwise_expense_splitter.cli import app as cli_app
from splitwise_expense_splitter.models import GroupCreate, SplitType
from splitwise_expense_splitter.services.splitter import resolve_shares_cents, simplify_debts
from splitwise_expense_splitter.services.storage import ExpenseStore
from splitwise_expense_splitter.web import create_app


def test_split_modes_and_remainder_precision() -> None:
    equal_shares = resolve_shares_cents(100, SplitType.EQUAL, ["Alice", "Bob", "Carol"])
    assert sum(equal_shares.values()) == 100
    assert equal_shares == {"Alice": 34, "Bob": 33, "Carol": 33}

    pct_shares = resolve_shares_cents(
        1000,
        SplitType.PERCENT,
        ["Alice", "Bob"],
        allocations={"Alice": 70, "Bob": 30},
    )
    assert pct_shares == {"Alice": 700, "Bob": 300}

    weight_shares = resolve_shares_cents(
        900,
        SplitType.SHARES,
        ["Alice", "Bob"],
        allocations={"Alice": 2, "Bob": 1},
    )
    assert weight_shares == {"Alice": 600, "Bob": 300}


def test_debt_simplification_minimizes_transfers() -> None:
    balances = {"Alice": 3000, "Bob": -1000, "Carol": -2000}
    transfers = simplify_debts(balances)
    assert len(transfers) == 2
    assert sum(t.amount_cents for t in transfers) == 3000
    assert all(t.to_member == "Alice" for t in transfers)


def test_cli_and_api_end_to_end(tmp_path: Path) -> None:
    db_file = tmp_path / "split.db"
    runner = CliRunner()

    res_group = runner.invoke(
        cli_app,
        [
            "create-group",
            "--name",
            "Weekend",
            "--members",
            "Alice,Bob,Carol",
            "--currency",
            "USD",
            "--db",
            str(db_file),
        ],
    )
    assert res_group.exit_code == 0, res_group.output

    res_exp = runner.invoke(
        cli_app,
        [
            "add-expense",
            "--group-id",
            "1",
            "--description",
            "Dinner",
            "--paid-by",
            "Alice",
            "--amount",
            "90",
            "--db",
            str(db_file),
        ],
    )
    assert res_exp.exit_code == 0, res_exp.output

    res_bal = runner.invoke(cli_app, ["balances", "--group-id", "1", "--db", str(db_file)])
    assert res_bal.exit_code == 0, res_bal.output
    norm = " ".join(res_bal.output.split())
    assert "Bob -> Alice: USD 30.00" in norm

    client = TestClient(create_app(db_path=db_file))
    assert client.get("/health").json() == {"status": "ok"}

    settlement = client.post(
        "/api/groups/1/settlements",
        json={"payer": "Bob", "payee": "Alice", "amount": 30.0},
    )
    assert settlement.status_code == 201
    summary = client.get("/api/groups/1/summary").json()
    assert summary["net_balances_cents"]["Bob"] == 0
    assert len(summary["transfers"]) == 1

    store = ExpenseStore(db_file)
    try:
        store.create_group(GroupCreate(name="Solo", members=["OnlyOne"]))
        raised = False
    except Exception:
        raised = True
    assert raised
