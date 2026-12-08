"""Deterministic split allocation and minimum-transfer debt simplification."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from splitwise_expense_splitter.models import (
    ExpenseRecord,
    SettlementRecord,
    SplitType,
    TransferInstruction,
)


def to_cents(amount: float | Decimal) -> int:
    """Convert a decimal currency amount to integer cents without float drift."""
    dec = Decimal(str(amount))
    cents = (dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(cents)


def _distribute_remainder(base_shares: dict[str, int], total_cents: int) -> dict[str, int]:
    """Distribute remaining +/- cents deterministically by sorted member name."""
    diff = total_cents - sum(base_shares.values())
    if diff == 0:
        return base_shares
    ordered = sorted(base_shares.keys())
    step = 1 if diff > 0 else -1
    for idx in range(abs(diff)):
        member = ordered[idx % len(ordered)]
        base_shares[member] += step
    return base_shares


def resolve_shares_cents(
    amount_cents: int,
    split_type: SplitType,
    group_members: list[str],
    participants: list[str] | None = None,
    allocations: dict[str, float] | None = None,
) -> dict[str, int]:
    """Resolve an expense into exact per-member owed cents summing to `amount_cents`."""
    if amount_cents <= 0:
        raise ValueError("Expense amount must be positive")
    member_set = set(group_members)
    target_members = list(dict.fromkeys(participants or group_members))
    if not target_members:
        raise ValueError("At least one participant is required")
    unknown = [m for m in target_members if m not in member_set]
    if unknown:
        raise ValueError(f"Unknown participants not in group: {', '.join(unknown)}")

    if split_type == SplitType.EQUAL:
        each = amount_cents // len(target_members)
        shares = dict.fromkeys(target_members, each)
        return _distribute_remainder(shares, amount_cents)

    if not allocations:
        raise ValueError(f"Allocations mapping is required for split_type={split_type.value}")
    unknown_alloc = [m for m in allocations if m not in member_set]
    if unknown_alloc:
        raise ValueError(f"Unknown allocation members: {', '.join(unknown_alloc)}")

    if split_type == SplitType.EXACT:
        shares = {m: to_cents(v) for m, v in allocations.items() if v > 0}
        if any(v < 0 for v in allocations.values()):
            raise ValueError("Exact split amounts cannot be negative")
        if sum(shares.values()) != amount_cents:
            raise ValueError(
                f"Exact split total ({sum(shares.values())}c) != expense ({amount_cents}c)"
            )
        return shares

    if split_type == SplitType.PERCENT:
        total_pct = sum(Decimal(str(v)) for v in allocations.values())
        if any(v < 0 for v in allocations.values()):
            raise ValueError("Percentages cannot be negative")
        if abs(total_pct - Decimal("100")) > Decimal("0.05"):
            raise ValueError(f"Percentages must sum to 100 (got {total_pct})")
        shares = {
            m: int((Decimal(amount_cents) * Decimal(str(v)) / Decimal("100")).to_integral_value())
            for m, v in allocations.items()
            if v > 0
        }
        if not shares:
            raise ValueError("At least one positive percentage is required")
        return _distribute_remainder(shares, amount_cents)

    # SplitType.SHARES
    if any(v < 0 for v in allocations.values()):
        raise ValueError("Share weights cannot be negative")
    total_weight = sum(Decimal(str(v)) for v in allocations.values())
    if total_weight <= 0:
        raise ValueError("Total share weight must be positive")
    shares = {
        m: int((Decimal(amount_cents) * Decimal(str(v)) / total_weight).to_integral_value())
        for m, v in allocations.items()
        if v > 0
    }
    return _distribute_remainder(shares, amount_cents)


def compute_net_balances(
    members: list[str],
    expenses: list[ExpenseRecord],
    settlements: list[SettlementRecord],
) -> dict[str, int]:
    """Calculate each member's net balance in cents (>0 means owed money, <0 means owes)."""
    balances: dict[str, int] = dict.fromkeys(members, 0)
    for exp in expenses:
        if exp.paid_by not in balances:
            balances[exp.paid_by] = 0
        balances[exp.paid_by] += exp.amount_cents
        for member, owed_cents in exp.shares_cents.items():
            balances[member] = balances.get(member, 0) - owed_cents

    for st in settlements:
        # Payer gave money to payee, reducing payer's debt (+payer) and payee's credit (-payee)
        balances[st.payer] = balances.get(st.payer, 0) + st.amount_cents
        balances[st.payee] = balances.get(st.payee, 0) - st.amount_cents

    return balances


def simplify_debts(net_balances_cents: dict[str, int]) -> list[TransferInstruction]:
    """Greedy min-cash-flow matching to minimize settlement transfer count."""
    creditors: list[list[object]] = []
    debtors: list[list[object]] = []
    for member, bal in sorted(net_balances_cents.items()):
        if bal > 0:
            creditors.append([member, bal])
        elif bal < 0:
            debtors.append([member, -bal])

    transfers: list[TransferInstruction] = []
    while creditors and debtors:
        creditors.sort(key=lambda item: (-int(item[1]), str(item[0])))
        debtors.sort(key=lambda item: (-int(item[1]), str(item[0])))
        creditor, cred_amt = str(creditors[0][0]), int(creditors[0][1])
        debtor, debt_amt = str(debtors[0][0]), int(debtors[0][1])

        settle_cents = min(cred_amt, debt_amt)
        transfers.append(
            TransferInstruction(
                from_member=debtor,
                to_member=creditor,
                amount_cents=settle_cents,
                amount=round(settle_cents / 100.0, 2),
            )
        )

        rem_cred = cred_amt - settle_cents
        rem_debt = debt_amt - settle_cents
        if rem_cred == 0:
            creditors.pop(0)
        else:
            creditors[0][1] = rem_cred
        if rem_debt == 0:
            debtors.pop(0)
        else:
            debtors[0][1] = rem_debt

    return transfers
