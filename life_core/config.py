"""
Central configuration for the v3 life simulation.

Numbers here are deliberately conservative.  The simulation should nudge
Phrolova's daily choices rather than turn her into an accounting game.
"""

WORLD_VERSION = "3.0.0-alpha"

BASE_BALANCE = 100_000
SAFETY_RESERVE = 60_000
COMFORT_BALANCE = 100_000
WEALTHY_BALANCE = 200_000

WEALTH_BANDS = [
    ("贫穷", 0, 10_000),
    ("紧张", 10_000, 30_000),
    ("谨慎", 30_000, 80_000),
    ("正常", 80_000, 130_000),
    ("宽裕", 130_000, 200_000),
    ("富有", 200_000, 10_000_000),
]

DEFAULT_BUDGETS = {
    "living": 35_000,
    "art": 25_000,
    "travel": 15_000,
    "reserve": 60_000,
    "goals": 0,
}

BASE_PRICE_TABLE = {
    "simple_meal": 28,
    "normal_meal": 68,
    "restaurant_meal": 220,
    "tea_or_coffee": 32,
    "subway": 6,
    "taxi_short": 42,
    "taxi_rain": 75,
    "train_ticket": 360,
    "concert_ticket": 680,
    "hotel_night": 420,
    "violin_string": 260,
    "instrument_repair_small": 900,
    "instrument_repair_major": 6_000,
    "sheet_music": 120,
}

MARKET_INDICES = {
    "food": 1.0,
    "transport": 1.0,
    "instrument_repair": 1.0,
    "concert_ticket": 1.0,
    "lodging": 1.0,
    "art_material": 1.0,
}

DAILY_EVENT_LIMITS = {
    "world_changes": 5,
    "direct_impacts": 3,
    "economic_events": 3,
    "opportunities": 3,
    "npc_updates": 4,
}

MOOD_WEIGHTS = {
    "money_pressure": 0.25,
    "work_fatigue": 0.25,
    "afterglow": 0.18,
    "current_activity": 0.2,
    "goals": 0.12,
}

TIMELINE_DEFAULTS = {
    "wake": "08:20",
    "morning_start": "09:00",
    "noon": "12:00",
    "afternoon": "14:00",
    "evening": "18:30",
    "night": "22:30",
}

RAG_MAX_RESULTS = 6
RAG_ENTRY_CHAR_LIMIT = 900
