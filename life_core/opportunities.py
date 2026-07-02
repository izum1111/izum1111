"""
Limited-time opportunities such as concert tickets, freelance work, travel, or
instrument reservations.
"""

from __future__ import annotations

from .clock import LifeClock
from .models import Opportunity, WorldState
from .storage import JsonStore, stable_id


class OpportunityManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.clock = LifeClock()
        self.store.ensure_dir("opportunities")

    def ensure_defaults(self) -> None:
        self.store.ensure_json("opportunities", "active.json", default=[])
        self.store.ensure_json("opportunities", "expired.json", default=[])
        self.store.ensure_json("opportunities", "accepted.json", default=[])
        self.store.ensure_json("opportunities", "declined.json", default=[])

    def active(self, date: str | None = None) -> list[Opportunity]:
        self.ensure_defaults()
        date = date or self.clock.today()
        self.expire_old(date)
        return [
            Opportunity.from_dict(row)
            for row in self.store.read_json("opportunities", "active.json", default=[])
            if isinstance(row, dict) and row.get("status", "active") == "active"
        ]

    def add(self, opportunity: Opportunity) -> bool:
        self.ensure_defaults()
        return self.store.append_unique_list_item(
            "opportunities", "active.json", item=opportunity.to_dict(), key="id"
        )

    def resolve_active(self, opportunity_id: str) -> Opportunity | None:
        opportunity_id = (opportunity_id or "").strip()
        if not opportunity_id:
            return None
        matches = [
            row
            for row in self.store.read_json("opportunities", "active.json", default=[])
            if isinstance(row, dict)
            and str(row.get("id", "")).startswith(opportunity_id)
        ]
        if len(matches) != 1:
            return None
        return Opportunity.from_dict(matches[0])

    def create(
        self,
        date: str,
        title: str,
        kind: str,
        days_valid: int = 3,
        cost: float = 0.0,
        income: float = 0.0,
        fatigue: float = 0.0,
        desire: float = 0.5,
        pressure: float = 0.0,
        source: str = "",
        description: str = "",
        metadata: dict | None = None,
    ) -> Opportunity:
        opportunity = Opportunity(
            id=stable_id("opp", date, title, kind),
            title=title,
            kind=kind,
            starts_at=date,
            expires_at=LifeClock.add_days(date, days_valid),
            cost=cost,
            income=income,
            fatigue=fatigue,
            desire=desire,
            pressure=pressure,
            source=source,
            description=description,
            metadata=metadata or {},
        )
        self.add(opportunity)
        return opportunity

    def expire_old(self, date: str) -> list[Opportunity]:
        self.ensure_defaults()
        active_rows = self.store.read_json("opportunities", "active.json", default=[])
        still_active = []
        expired = []
        for row in active_rows:
            if not isinstance(row, dict):
                continue
            expires_at = row.get("expires_at", "")
            if expires_at and expires_at < date:
                row["status"] = "expired"
                expired.append(row)
            else:
                still_active.append(row)
        if expired:
            self.store.write_json("opportunities", "active.json", data=still_active)
            current = self.store.read_json("opportunities", "expired.json", default=[])
            current.extend(expired)
            self.store.write_json("opportunities", "expired.json", data=current)
        return [Opportunity.from_dict(x) for x in expired]

    def accept(
        self, date: str, opportunity_id: str, note: str = ""
    ) -> Opportunity | None:
        target = self.resolve_active(opportunity_id)
        if not target:
            return None
        active_rows = self.store.read_json("opportunities", "active.json", default=[])
        remaining = []
        accepted = None
        for row in active_rows:
            if not isinstance(row, dict):
                continue
            if row.get("id") == target.id:
                row["status"] = "accepted"
                row["accepted_at"] = date
                row["accept_note"] = note
                accepted = row
            else:
                remaining.append(row)
        if accepted:
            self.store.write_json("opportunities", "active.json", data=remaining)
            current = self.store.read_json("opportunities", "accepted.json", default=[])
            current.append(accepted)
            self.store.write_json("opportunities", "accepted.json", data=current)
            return Opportunity.from_dict(accepted)
        return None

    def decline(
        self, date: str, opportunity_id: str, note: str = ""
    ) -> Opportunity | None:
        target = self.resolve_active(opportunity_id)
        if not target:
            return None
        active_rows = self.store.read_json("opportunities", "active.json", default=[])
        remaining = []
        declined = None
        for row in active_rows:
            if not isinstance(row, dict):
                continue
            if row.get("id") == target.id:
                row["status"] = "declined"
                row["declined_at"] = date
                row["decline_note"] = note
                declined = row
            else:
                remaining.append(row)
        if declined:
            self.store.write_json("opportunities", "active.json", data=remaining)
            current = self.store.read_json("opportunities", "declined.json", default=[])
            current.append(declined)
            self.store.write_json("opportunities", "declined.json", data=current)
            return Opportunity.from_dict(declined)
        return None

    def ranked_for_state(
        self, state: WorldState, date: str | None = None, limit: int = 4
    ) -> list[Opportunity]:
        items = self.active(date)

        def score(opp: Opportunity) -> float:
            money_need = max(0.0, 0.55 - state.financial_security)
            work_penalty = state.work_fatigue * opp.fatigue
            affordability_penalty = 0.0
            if opp.cost > 0 and state.balance < opp.cost * 2:
                affordability_penalty = 0.25
            return (
                opp.desire * 0.4
                + opp.pressure * 0.2
                + (opp.income / 10_000) * money_need
                - (opp.cost / 20_000) * max(0.0, 0.45 - state.spending_temperature)
                - work_penalty
                - affordability_penalty
            )

        items.sort(key=score, reverse=True)
        return items[:limit]

    def context_for_prompt(self, state: WorldState, date: str | None = None) -> str:
        items = self.ranked_for_state(state, date)
        if not items:
            return "暂时没有特别需要决定的限时机会。"
        lines = ["限时机会："]
        for opp in items:
            money = ""
            if opp.cost:
                money = f"花费约 {opp.cost:.0f} 元"
            if opp.income:
                money = f"收入约 {opp.income:.0f} 元"
            lines.append(
                f"- {opp.title}（{opp.kind}，{money}，截止 {opp.expires_at}）：{opp.description}"
            )
        return "\n".join(lines)
