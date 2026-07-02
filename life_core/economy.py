"""Economy system: balance, ledgers, wealth bands, budgets, and spending pressure.

The economy manager is authoritative for money.  Narrative memory can mention
money, but only ledger entries and WorldState balance decide the actual value.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .config import BASE_BALANCE, COMFORT_BALANCE, SAFETY_RESERVE, WEALTHY_BALANCE
from .models import LedgerEntry, WorldState
from .storage import JsonStore, stable_id
from ..plugin_settings import as_float, get_path


class EconomyManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("economy")

    def economy_config(self) -> dict[str, float]:
        settings = self.store.read_json("settings.json", default={})
        runtime = (
            settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
        )
        economy = runtime.get("economy", {}) if isinstance(runtime, dict) else {}
        return {
            "base_balance": as_float(
                get_path(economy, "base_balance", BASE_BALANCE), BASE_BALANCE
            ),
            "comfort_balance": max(
                1.0,
                as_float(
                    get_path(economy, "comfort_balance", COMFORT_BALANCE),
                    COMFORT_BALANCE,
                ),
            ),
            "safety_reserve": max(
                0.0,
                as_float(
                    get_path(economy, "safety_reserve", SAFETY_RESERVE), SAFETY_RESERVE
                ),
            ),
            "wealthy_balance": max(
                1.0,
                as_float(
                    get_path(economy, "wealthy_balance", WEALTHY_BALANCE),
                    WEALTHY_BALANCE,
                ),
            ),
        }

    def ensure_defaults(self) -> None:
        cfg = self.economy_config()
        default_state = WorldState()
        default_state.balance = cfg["base_balance"]
        default_state.budgets["reserve"] = cfg["safety_reserve"]
        self.store.ensure_json("state.json", default=default_state.to_dict())
        self.store.ensure_json("economy", "ledger.json", default=[])
        self.store.ensure_json("economy", "monthly_summary.json", default={})
        budgets = self.store.ensure_json(
            "economy",
            "budgets.json",
            default={
                "living": 35_000,
                "art": 25_000,
                "travel": 15_000,
                "reserve": cfg["safety_reserve"],
                "goals": 0,
                "note": "心理账户，不是银行账户。用于影响消费倾向。",
            },
        )
        if isinstance(budgets, dict) and "鎴" in str(budgets.get("note", "")):
            budgets["note"] = "心理账户，不是银行账户。用于影响消费倾向。"
            self.store.write_json("economy", "budgets.json", data=budgets)

    def load_state(self) -> WorldState:
        self.ensure_defaults()
        return WorldState.from_dict(self.store.read_json("state.json", default={}))

    def save_state(self, state: WorldState) -> None:
        state.financial_security = self.compute_financial_security(state)
        state.spending_temperature = self.compute_spending_temperature(state)
        state.work_pressure = self.compute_work_pressure(state)
        self.store.write_json("state.json", data=state.to_dict())

    def wealth_band(self, balance: float | None = None) -> str:
        if balance is None:
            balance = self.load_state().balance
        cfg = self.economy_config()
        base = max(1.0, cfg["base_balance"])
        comfort = max(1.0, cfg["comfort_balance"])
        wealthy = max(comfort * 1.35, cfg["wealthy_balance"])
        bands = [
            ("贫穷", 0, base * 0.10),
            ("紧张", base * 0.10, base * 0.30),
            ("谨慎", base * 0.30, comfort * 0.80),
            ("正常", comfort * 0.80, comfort * 1.30),
            ("宽裕", comfort * 1.30, wealthy),
            ("富有", wealthy, float("inf")),
        ]
        for name, low, high in bands:
            if low <= balance < high:
                return name
        return "贫穷"

    def compute_financial_security(self, state: WorldState) -> float:
        comfort_balance = self.economy_config()["comfort_balance"]
        reserve_ratio = min(1.0, max(0.0, state.balance / max(1, comfort_balance)))
        fatigue_penalty = min(0.18, state.work_fatigue * 0.18)
        goal_lock = min(0.08, float(state.flags.get("goal_pressure", 0)) * 0.12)
        security = (
            reserve_ratio * 0.82
            + state.reputation * 0.12
            + state.network_strength * 0.06
        )
        return round(max(0.0, min(1.0, security - fatigue_penalty - goal_lock)), 3)

    def compute_spending_temperature(self, state: WorldState) -> float:
        band = self.wealth_band(state.balance)
        base = {
            "贫穷": 0.08,
            "紧张": 0.16,
            "谨慎": 0.28,
            "正常": 0.44,
            "宽裕": 0.62,
            "富有": 0.78,
        }.get(band, 0.44)
        if state.flags.get("goal_pressure"):
            base -= min(0.22, float(state.flags["goal_pressure"]) * 0.22)
        if (
            state.work_fatigue > 0.7
            and state.balance > self.economy_config()["comfort_balance"]
        ):
            base += 0.08
        return round(max(0.02, min(0.95, base)), 3)

    def compute_work_pressure(self, state: WorldState) -> float:
        comfort_balance = self.economy_config()["comfort_balance"]
        deficit = max(0.0, (comfort_balance - state.balance) / comfort_balance)
        pressure = deficit * 0.78 + max(0.0, 0.45 - state.financial_security) * 0.22
        if state.work_fatigue > 0.75:
            pressure *= 0.65
        return round(max(0.0, min(1.0, pressure)), 3)

    def ledger(self) -> list[LedgerEntry]:
        self.ensure_defaults()
        return [
            LedgerEntry.from_dict(row)
            for row in self.store.read_json("economy", "ledger.json", default=[])
            if isinstance(row, dict)
        ]

    def ledger_for_date(self, date: str) -> list[LedgerEntry]:
        return [entry for entry in self.ledger() if entry.date == date]

    def add_ledger_entry(
        self,
        date: str,
        entry_type: str,
        category: str,
        amount: float,
        source: str,
        description: str,
        entry_id: str | None = None,
        mood_hint: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> tuple[LedgerEntry, bool]:
        self.ensure_defaults()
        entry_id = entry_id or stable_id(
            date, entry_type, category, amount, source, description
        )
        entry = LedgerEntry(
            id=entry_id,
            date=date,
            type=entry_type,
            category=category,
            amount=round(float(amount), 2),
            source=source,
            description=description,
            mood_hint=mood_hint,
            metadata=metadata or {},
        )
        if not self.store.append_unique_list_item(
            "economy", "ledger.json", item=entry.to_dict(), key="id"
        ):
            return entry, False

        state = self.load_state()
        state.balance = round(state.balance + entry.amount, 2)
        self.save_state(state)
        self._update_monthly_summary(entry)
        return entry, True

    def _update_monthly_summary(self, entry: LedgerEntry) -> None:
        month = entry.date[:7]
        data = self.store.read_json("economy", "monthly_summary.json", default={})
        summary = data.setdefault(month, {"income": 0, "expense": 0, "by_category": {}})
        if entry.amount >= 0:
            summary["income"] = round(summary.get("income", 0) + entry.amount, 2)
        else:
            summary["expense"] = round(summary.get("expense", 0) + abs(entry.amount), 2)
        by_cat = summary.setdefault("by_category", {})
        by_cat[entry.category] = round(by_cat.get(entry.category, 0) + entry.amount, 2)
        data[month] = summary
        self.store.write_json("economy", "monthly_summary.json", data=data)

    def _safety_reserve(self) -> float:
        return self.economy_config()["safety_reserve"]

    def apply_daily_baseline(
        self, date: str, lifestyle_hint: str = ""
    ) -> list[LedgerEntry]:
        state = self.load_state()
        band = self.wealth_band(state.balance)
        entries: list[LedgerEntry] = []

        if band in ("贫穷", "紧张"):
            meals = [
                ("food_breakfast", -8, "便利店饭团和热茶"),
                ("food_dinner", -26, "泡面或炒饭，少放一点肉"),
            ]
            transport = ("transport", -3, "能走路就走路，只补一段公交")
        elif band == "谨慎":
            meals = [
                ("food_breakfast", -16, "简单早餐"),
                ("food_dinner", -48, "普通晚饭，没有加甜点"),
            ]
            transport = ("transport", -8, "地铁往返")
        elif band in ("正常", "宽裕"):
            meals = [
                ("food_breakfast", -24, "咖啡和面包"),
                ("food_dinner", -86, "三菜一汤，慢慢吃完"),
            ]
            transport = ("transport", -18, "地铁加一段打车")
        else:
            meals = [
                ("food_breakfast", -38, "咖啡和热餐"),
                ("food_dinner", -220, "想和泉去餐厅吃牛排"),
            ]
            transport = ("transport", -60, "出门时直接叫车")

        # 极度贫穷保护：余额低于警戒线的 30% 时，基线消费减半。
        safety = self._safety_reserve()
        if state.balance < safety * 0.3:
            meals = [
                (key, round(amount * 0.5), desc + "（极度节俭模式）")
                for key, amount, desc in meals
            ]
            transport = ("transport", 0, "极度节俭：走路代替一切交通")

        for key, amount, desc in meals:
            entry, created = self.add_ledger_entry(
                date=date,
                entry_type="expense",
                category="food",
                amount=amount,
                source="daily_baseline",
                description=desc if not lifestyle_hint else f"{desc}。{lifestyle_hint}",
                entry_id=f"{date}_{key}",
            )
            if created:
                entries.append(entry)

        key, amount, desc = transport
        if amount != 0:
            entry, created = self.add_ledger_entry(
                date=date,
                entry_type="expense",
                category="transport",
                amount=amount,
                source="daily_baseline",
                description=desc,
                entry_id=f"{date}_{key}",
            )
            if created:
                entries.append(entry)
        return entries

    def context_for_prompt(self, date: str | None = None) -> dict[str, Any]:
        state = self.load_state()
        band = self.wealth_band(state.balance)
        date_entries = self.ledger_for_date(date) if date else []
        recent_entries = self.ledger()[-10:]
        pressure = self.compute_work_pressure(state)
        if band in ("贫穷", "紧张"):
            spending_hint = "明显收缩消费，能走路就不打车，必要时增加短期高价值工作。"
        elif band in ("宽裕", "富有"):
            spending_hint = (
                "更愿意购买舒适、演出、旅行和艺术相关体验，但仍会被目标物约束。"
            )
        else:
            spending_hint = "普通生活，偶尔改善饮食或交通，但不连续挥霍。"
        return {
            "balance": round(state.balance, 2),
            "wealth_band": band,
            "financial_security": state.financial_security,
            "spending_temperature": state.spending_temperature,
            "work_pressure": pressure,
            "spending_hint": spending_hint,
            "today_ledger": [x.to_dict() for x in date_entries],
            "recent_ledger": [x.to_dict() for x in recent_entries],
        }

    def human_summary(self, date: str | None = None) -> str:
        ctx = self.context_for_prompt(date)
        lines = [
            f"当前余额约 {ctx['balance']:.0f} 元，财富状态：{ctx['wealth_band']}。",
            f"安全感 {ctx['financial_security']:.2f}，消费温度 {ctx['spending_temperature']:.2f}，工作压力 {ctx['work_pressure']:.2f}。",
            ctx["spending_hint"],
        ]
        if ctx["today_ledger"]:
            changes = []
            for item in ctx["today_ledger"][-5:]:
                changes.append(f"{item['amount']:+.0f} {item['description']}")
            lines.append("今日流水：" + "；".join(changes))
        return "\n".join(lines)

    def migrate_legacy_balance(self, balance: float | None = None) -> WorldState:
        state = self.load_state()
        if balance is not None:
            state.balance = balance
        elif not state.current_date:
            state.balance = self.economy_config()["base_balance"]
        state.current_date = state.current_date or datetime.now().strftime("%Y-%m-%d")
        self.save_state(state)
        return state

    # ═══════════════════════════════════════════
    # Task 25: 消费可视化
    # ═══════════════════════════════════════════

    def consumption_summary(self, date: str, days: int = 30) -> dict:
        """月度消费摘要（按类别分）。"""
        ledger = self.ledger()
        summary = {}
        for entry in ledger:
            if not hasattr(entry, "amount") or entry.amount >= 0:
                continue
            cat = getattr(entry, "category", "other") or "other"
            summary[cat] = summary.get(cat, 0) + abs(entry.amount)
        total = round(sum(summary.values()), 2)
        top_cat = max(summary, key=summary.get) if summary else "none"
        by_cat = {
            k: round(v, 2) for k, v in sorted(summary.items(), key=lambda x: -x[1])
        }
        # Human-readable prompt block
        text_parts = []
        if total > 0 and top_cat != "none":
            text_parts.append(
                f"本周消费共{total:.0f}元，最多花在{top_cat}上（{by_cat.get(top_cat, 0):.0f}元）。"
            )
            if total > 2000:
                text_parts.append("看到账单时心里紧了一下。")
            elif total < 500:
                text_parts.append("这周花得不多，记账的时候没有太大感觉。")
        return {
            "period": f"{days}天",
            "total": total,
            "by_category": by_cat,
            "top_category": top_cat,
            "text": " ".join(text_parts) if text_parts else "",
        }
