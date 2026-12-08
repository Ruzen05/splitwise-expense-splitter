"""FastAPI REST & dashboard app for splitwise-expense-splitter."""

from __future__ import annotations

import html
import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from splitwise_expense_splitter.config import load_settings
from splitwise_expense_splitter.models import (
    ExpenseCreate,
    ExpenseRecord,
    GroupBalanceSummary,
    GroupCreate,
    GroupRecord,
    SettlementCreate,
    SettlementRecord,
)
from splitwise_expense_splitter.services.storage import ExpenseStore


def create_app(db_path: Path | str | None = None) -> FastAPI:
    """Create the FastAPI app backed by `ExpenseStore`."""
    settings = load_settings(db_path=db_path)
    store = ExpenseStore(settings.db_path)
    app = FastAPI(title="Splitwise Expense Splitter", version="0.1.0")
    app.state.store = store

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/groups", response_model=list[GroupRecord])
    def api_list_groups() -> list[GroupRecord]:
        return store.list_groups()

    @app.post("/api/groups", response_model=GroupRecord, status_code=201)
    def api_create_group(payload: GroupCreate) -> GroupRecord:
        try:
            return store.create_group(payload)
        except (ValueError, sqlite3.IntegrityError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/groups/{group_id}/summary", response_model=GroupBalanceSummary)
    def api_group_summary(group_id: int) -> GroupBalanceSummary:
        try:
            return store.get_summary(group_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/groups/{group_id}/expenses", response_model=ExpenseRecord, status_code=201)
    def api_add_expense(group_id: int, payload: ExpenseCreate) -> ExpenseRecord:
        try:
            return store.add_expense(group_id, payload)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/groups/{group_id}/expenses", response_model=list[ExpenseRecord])
    def api_list_expenses(group_id: int) -> list[ExpenseRecord]:
        try:
            return store.list_expenses(group_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post(
        "/api/groups/{group_id}/settlements", response_model=SettlementRecord, status_code=201
    )
    def api_add_settlement(group_id: int, payload: SettlementCreate) -> SettlementRecord:
        try:
            return store.record_settlement(group_id, payload)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/", response_class=HTMLResponse)
    def dashboard() -> str:
        groups = store.list_groups()
        cards: list[str] = []
        for g in groups:
            summary = store.get_summary(g.id)
            transfers_html = "".join(
                f"<li><strong>{html.escape(t.from_member)}</strong> pays "
                f"<strong>{html.escape(t.to_member)}</strong>: "
                f"{html.escape(summary.currency)} {t.amount:.2f}</li>"
                for t in summary.transfers
            )
            if not transfers_html:
                transfers_html = "<li>All settled!</li>"
            cards.append(
                f"<section><h2>{html.escape(g.name)} ({html.escape(g.currency)})</h2>"
                f"<p>Total spent: {summary.total_spent_cents / 100:.2f}</p>"
                f"<ul>{transfers_html}</ul></section>"
            )
        body = "".join(cards) or "<p>No expense groups yet. Create one via CLI or API.</p>"
        return (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<title>Expense Splitter</title></head><body>"
            "<h1>Splitwise Expense Splitter</h1>"
            f"{body}</body></html>"
        )

    return app
