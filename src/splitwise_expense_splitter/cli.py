"""Typer CLI for splitwise-expense-splitter."""

from __future__ import annotations

import json
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from splitwise_expense_splitter.config import load_settings
from splitwise_expense_splitter.models import (
    ExpenseCreate,
    GroupCreate,
    SettlementCreate,
    SplitType,
)
from splitwise_expense_splitter.services.storage import ExpenseStore
from splitwise_expense_splitter.web import create_app

app = typer.Typer(help="Splitwise-style group expense tracker and minimum-transfer settler.")
console = Console()


def _get_store(db: str | None) -> ExpenseStore:
    settings = load_settings(db_path=db)
    return ExpenseStore(settings.db_path)


@app.command("create-group")
def create_group(
    name: str = typer.Option(..., help="Group display name."),
    members: str = typer.Option(..., help="Comma-separated member names."),
    currency: str = typer.Option("USD", help="3-letter currency code."),
    db: str | None = typer.Option(None, help="Path to SQLite database."),
) -> None:
    """Create a new shared expense group."""
    store = _get_store(db)
    member_list = [m.strip() for m in members.split(",") if m.strip()]
    group = store.create_group(GroupCreate(name=name, currency=currency, members=member_list))
    console.print(
        f"[green]Created group #{group.id}[/green]: {group.name} "
        f"({', '.join(group.members)}) [{group.currency}]"
    )


@app.command("add-expense")
def add_expense(
    group_id: int = typer.Option(..., help="Target group ID."),
    description: str = typer.Option(..., help="Expense description."),
    paid_by: str = typer.Option(..., help="Member who paid."),
    amount: float = typer.Option(..., help="Total expense amount."),
    split_type: Annotated[
        SplitType, typer.Option(help="equal|exact|percent|shares")
    ] = SplitType.EQUAL,
    allocations: str | None = typer.Option(
        None, help='JSON object of member allocations, e.g. \'{"Alice": 60, "Bob": 40}\'.'
    ),
    db: str | None = typer.Option(None, help="Path to SQLite database."),
) -> None:
    """Add an expense to a group."""
    store = _get_store(db)
    parsed_alloc = json.loads(allocations) if allocations else None
    exp = store.add_expense(
        group_id,
        ExpenseCreate(
            description=description,
            paid_by=paid_by,
            amount=amount,
            split_type=split_type,
            allocations=parsed_alloc,
        ),
    )
    console.print(
        f"[green]Recorded expense #{exp.id}[/green]: {exp.description} "
        f"({exp.amount_cents / 100:.2f} paid by {exp.paid_by})"
    )


@app.command("settle")
def settle(
    group_id: int = typer.Option(..., help="Target group ID."),
    payer: str = typer.Option(..., help="Member paying back."),
    payee: str = typer.Option(..., help="Member receiving payment."),
    amount: float = typer.Option(..., help="Settlement amount."),
    db: str | None = typer.Option(None, help="Path to SQLite database."),
) -> None:
    """Record a direct settlement payment between two members."""
    store = _get_store(db)
    st = store.record_settlement(
        group_id, SettlementCreate(payer=payer, payee=payee, amount=amount)
    )
    console.print(
        f"[cyan]Recorded settlement #{st.id}[/cyan]: {st.payer} -> {st.payee} "
        f"({st.amount_cents / 100:.2f})"
    )


@app.command("balances")
def balances(
    group_id: int = typer.Option(..., help="Target group ID."),
    db: str | None = typer.Option(None, help="Path to SQLite database."),
) -> None:
    """Show net member balances and simplified settlement transfers."""
    store = _get_store(db)
    summary = store.get_summary(group_id)

    table = Table(title=f"{summary.group_name} Balances ({summary.currency})")
    table.add_column("Member")
    table.add_column("Net Balance", justify="right")
    for member, cents in sorted(summary.net_balances_cents.items()):
        table.add_row(member, f"{cents / 100:+.2f}")
    console.print(table)

    if summary.transfers:
        console.print("[bold]Suggested Transfers:[/bold]")
        for tr in summary.transfers:
            console.print(
                f"  {tr.from_member} -> {tr.to_member}: {summary.currency} {tr.amount:.2f}"
            )
    else:
        console.print("[green]All balances are settled.[/green]")


@app.command("serve")
def serve(
    host: str = typer.Option("127.0.0.1", help="Bind host."),
    port: int = typer.Option(8000, help="Bind port."),
    db: str | None = typer.Option(None, help="Path to SQLite database."),
) -> None:
    """Run the FastAPI dashboard and REST API."""
    uvicorn.run(create_app(db_path=db), host=host, port=port)
