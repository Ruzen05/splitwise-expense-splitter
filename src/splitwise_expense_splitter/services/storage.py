"""SQLite persistence layer for groups, shared expenses, and settlements."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from splitwise_expense_splitter.models import (
    ExpenseCreate,
    ExpenseRecord,
    GroupBalanceSummary,
    GroupCreate,
    GroupRecord,
    SettlementCreate,
    SettlementRecord,
    SplitType,
)
from splitwise_expense_splitter.services.splitter import (
    compute_net_balances,
    resolve_shares_cents,
    simplify_debts,
    to_cents,
)


class ExpenseStore:
    """Thread-safe SQLite store for splitwise groups and balances."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS groups (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    currency TEXT NOT NULL,
                    members_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                    description TEXT NOT NULL,
                    paid_by TEXT NOT NULL,
                    amount_cents INTEGER NOT NULL,
                    split_type TEXT NOT NULL,
                    shares_json TEXT NOT NULL,
                    category TEXT NOT NULL,
                    occurred_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settlements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                    payer TEXT NOT NULL,
                    payee TEXT NOT NULL,
                    amount_cents INTEGER NOT NULL,
                    note TEXT NOT NULL,
                    settled_at TEXT NOT NULL
                );
                """
            )

    def create_group(self, payload: GroupCreate) -> GroupRecord:
        members = [m.strip() for m in payload.members if m.strip()]
        deduped = list(dict.fromkeys(members))
        if len(deduped) < 2:
            raise ValueError("A group requires at least 2 distinct members")
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO groups (name, currency, members_json, created_at) VALUES (?, ?, ?, ?)",
                (payload.name.strip(), payload.currency.upper(), json.dumps(deduped), now),
            )
            group_id = int(cur.lastrowid)
        return GroupRecord(
            id=group_id,
            name=payload.name.strip(),
            currency=payload.currency.upper(),
            members=deduped,
            created_at=now,
        )

    def list_groups(self) -> list[GroupRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM groups ORDER BY id ASC").fetchall()
        return [
            GroupRecord(
                id=int(r["id"]),
                name=str(r["name"]),
                currency=str(r["currency"]),
                members=list(json.loads(str(r["members_json"]))),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def get_group(self, group_id: int) -> GroupRecord:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
        if row is None:
            raise KeyError(f"Group {group_id} not found")
        return GroupRecord(
            id=int(row["id"]),
            name=str(row["name"]),
            currency=str(row["currency"]),
            members=list(json.loads(str(row["members_json"]))),
            created_at=str(row["created_at"]),
        )

    def add_expense(self, group_id: int, payload: ExpenseCreate) -> ExpenseRecord:
        group = self.get_group(group_id)
        if payload.paid_by not in group.members:
            raise ValueError(f"Payer '{payload.paid_by}' is not a member of '{group.name}'")
        amount_cents = to_cents(payload.amount)
        shares = resolve_shares_cents(
            amount_cents=amount_cents,
            split_type=payload.split_type,
            group_members=group.members,
            participants=payload.participants,
            allocations=payload.allocations,
        )
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO expenses
                    (
                        group_id,
                        description,
                        paid_by,
                        amount_cents,
                        split_type,
                        shares_json,
                        category,
                        occurred_at
                    )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id,
                    payload.description.strip(),
                    payload.paid_by,
                    amount_cents,
                    payload.split_type.value,
                    json.dumps(shares),
                    payload.category,
                    payload.occurred_at,
                ),
            )
            exp_id = int(cur.lastrowid)
        return ExpenseRecord(
            id=exp_id,
            group_id=group_id,
            description=payload.description.strip(),
            paid_by=payload.paid_by,
            amount_cents=amount_cents,
            split_type=payload.split_type,
            shares_cents=shares,
            category=payload.category,
            occurred_at=payload.occurred_at,
        )

    def list_expenses(self, group_id: int) -> list[ExpenseRecord]:
        self.get_group(group_id)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM expenses WHERE group_id = ? ORDER BY id ASC", (group_id,)
            ).fetchall()
        return [
            ExpenseRecord(
                id=int(r["id"]),
                group_id=int(r["group_id"]),
                description=str(r["description"]),
                paid_by=str(r["paid_by"]),
                amount_cents=int(r["amount_cents"]),
                split_type=SplitType(str(r["split_type"])),
                shares_cents={k: int(v) for k, v in json.loads(str(r["shares_json"])).items()},
                category=str(r["category"]),
                occurred_at=str(r["occurred_at"]),
            )
            for r in rows
        ]

    def record_settlement(self, group_id: int, payload: SettlementCreate) -> SettlementRecord:
        group = self.get_group(group_id)
        if payload.payer not in group.members or payload.payee not in group.members:
            raise ValueError("Both payer and payee must be members of the group")
        if payload.payer == payload.payee:
            raise ValueError("Payer and payee cannot be the same member")
        amount_cents = to_cents(payload.amount)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO settlements (group_id, payer, payee, amount_cents, note, settled_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id,
                    payload.payer,
                    payload.payee,
                    amount_cents,
                    payload.note,
                    payload.settled_at,
                ),
            )
            sid = int(cur.lastrowid)
        return SettlementRecord(
            id=sid,
            group_id=group_id,
            payer=payload.payer,
            payee=payload.payee,
            amount_cents=amount_cents,
            note=payload.note,
            settled_at=payload.settled_at,
        )

    def list_settlements(self, group_id: int) -> list[SettlementRecord]:
        self.get_group(group_id)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM settlements WHERE group_id = ? ORDER BY id ASC", (group_id,)
            ).fetchall()
        return [
            SettlementRecord(
                id=int(r["id"]),
                group_id=int(r["group_id"]),
                payer=str(r["payer"]),
                payee=str(r["payee"]),
                amount_cents=int(r["amount_cents"]),
                note=str(r["note"]),
                settled_at=str(r["settled_at"]),
            )
            for r in rows
        ]

    def get_summary(self, group_id: int) -> GroupBalanceSummary:
        group = self.get_group(group_id)
        expenses = self.list_expenses(group_id)
        settlements = self.list_settlements(group_id)
        balances = compute_net_balances(group.members, expenses, settlements)
        transfers = simplify_debts(balances)
        total_spent = sum(exp.amount_cents for exp in expenses)
        return GroupBalanceSummary(
            group_id=group.id,
            group_name=group.name,
            currency=group.currency,
            total_spent_cents=total_spent,
            net_balances_cents=balances,
            transfers=transfers,
        )
