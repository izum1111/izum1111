"""
Music, skills, and artistic development tracker.

Tracks Phrolova's repertoire, skill levels, practice progress,
music-mood affect vectors, and artistic milestones.
"""

from __future__ import annotations

import random
from typing import Any

from .storage import JsonStore, stable_id

DEFAULT_REPERTOIRE = [
    {
        "id": "rep_bach_partita_1",
        "composer": "巴赫",
        "name": "B小调第一无伴奏组曲 BWV 1002",
        "kind": "solo_violin",
        "mastery": 0.82,
    },
    {
        "id": "rep_bach_chaconne",
        "composer": "巴赫",
        "name": "D小调恰空 BWV 1004",
        "kind": "solo_violin",
        "mastery": 0.65,
    },
    {
        "id": "rep_mozart_concerto_3",
        "composer": "莫扎特",
        "name": "G大调第三协奏曲 K.216",
        "kind": "concerto",
        "mastery": 0.7,
    },
    {
        "id": "rep_prokofiev_sonata_1",
        "composer": "普罗科菲耶夫",
        "name": "F小调第一奏鸣曲 Op.80",
        "kind": "chamber",
        "mastery": 0.35,
    },
    {
        "id": "rep_beethoven_spring",
        "composer": "贝多芬",
        "name": "F大调春天奏鸣曲 Op.24",
        "kind": "chamber",
        "mastery": 0.6,
    },
    {
        "id": "rep_debussy_clair",
        "composer": "德彪西",
        "name": "月光",
        "kind": "violin_piano",
        "mastery": 0.78,
    },
]

PRACTICE_NOTES = [
    "今天练的是音阶和换把，第三把位还是不够干净",
    "练了一上午巴赫，那个双音段落需要更多左手放松",
    "莫扎特的华彩段试着换了一种处理，不完美但手感对了一次",
    "普罗科菲耶夫那段快板今天跑下来了，速度还差一点",
    "练琴的时候脑子里一直在想别的事。停下来喝了杯水再继续",
    "翻出一首很久没拉的曲子，谱子还在，手指还记得一部分",
    "今天没有练新东西，只把旧曲子过了一遍，像整理房间一样",
]

# Task 16: Affect vectors per piece
PIECE_AFFECT_VECTORS: dict[str, dict[str, float]] = {
    "rep_bach_chaconne": {"serious": 0.6, "nostalgia": 0.3, "energy": 0.2},
    "rep_mozart_concerto_3": {"light": 0.5, "energy": 0.4, "warmth": 0.3},
    "rep_beethoven_spring": {"warmth": 0.5, "light": 0.4, "calm": 0.3},
    "rep_debussy_clair": {"calm": 0.6, "nostalgia": 0.4, "sorrow": 0.2},
    "rep_prokofiev_sonata_1": {"energy": 0.5, "tension": 0.4, "serious": 0.3},
    "rep_bach_partita_1": {"calm": 0.4, "energy": 0.3, "warmth": 0.2},
}


class MusicManager:
    """Tracks repertoire, skills, practice, and artistic development."""

    INITIAL_SKILLS = {
        "violin_skill": 62,
        "conducting_skill": 55,
        "teaching_skill": 48,
        "music_theory": 70,
        "improvisation": 30,
    }

    def __init__(self, store: JsonStore):
        self.store = store

    def ensure_defaults(self) -> None:
        existing = self.store.read_json("music", "repertoire.json", default=None)
        if not existing:
            self.store.write_json("music", "repertoire.json", data=DEFAULT_REPERTOIRE)
        self.store.ensure_json("music", "practice_log.json", default=[])
        self.store.ensure_json("music", "milestones.json", default=[])
        self.store.ensure_json(
            "music", "skills.json", default=dict(self.INITIAL_SKILLS)
        )

    # ── Repertoire ──

    def repertoire(self) -> list[dict]:
        return self.store.read_json("music", "repertoire.json", default=[])

    def update_mastery(self, piece_id: str, delta: float) -> None:
        rep = self.repertoire()
        for piece in rep:
            if piece["id"] == piece_id:
                piece["mastery"] = max(0.0, min(1.0, piece["mastery"] + delta))
                break
        self.store.write_json("music", "repertoire.json", data=rep)

    def add_practice_note(self, date: str, note: str = "") -> str:
        if not note:
            rng = random.Random(stable_id("practice", date))
            note = rng.choice(PRACTICE_NOTES)
        log = self.store.read_json("music", "practice_log.json", default=[])
        log.append(
            {"date": date, "note": note, "id": stable_id("practice", date, note)}
        )
        self.store.write_json("music", "practice_log.json", data=log[-180:])
        return note

    def add_milestone(self, date: str, kind: str, title: str, text: str) -> None:
        milestones = self.store.read_json("music", "milestones.json", default=[])
        milestones.append(
            {
                "id": stable_id("milestone", date, kind, title),
                "date": date,
                "kind": kind,
                "title": title,
                "text": text,
            }
        )
        self.store.write_json("music", "milestones.json", data=milestones[-120:])

    def daily_practice_segment(self, date: str) -> str:
        rng = random.Random(stable_id("practice_seg", date))
        rep = self.repertoire()
        if rep:
            piece = rng.choice(rep)
            return f"练了{piece['composer']}的{piece['name']}，{self._mastery_hint(piece['mastery'], rng)}"
        return "练了一会儿琴，没有特别盯着某首曲子"

    def context_block(self, date: str) -> str:
        rep = self.repertoire()
        skills = self.skills()
        highlights = [p for p in rep if 0.6 <= p.get("mastery", 0) < 0.85]
        target = ""
        if highlights:
            p = highlights[hash(date) % len(highlights)]
            target = f"曲目{p['name']}最近在练，已有一定基础但不完美。"
        skill_line = (
            "技能: " + ", ".join(f"{k}={v}" for k, v in skills.items())
            if skills
            else ""
        )
        return f"当前曲目库{len(rep)}首。{target}" + (
            f"\n{skill_line}" if skill_line else ""
        )

    # ── Task 8: 技能系统 ──

    def skills(self) -> dict[str, int]:
        return self.store.read_json(
            "music", "skills.json", default=dict(self.INITIAL_SKILLS)
        )

    def update_skill(self, skill_name: str, delta: float) -> float:
        skills = self.skills()
        current = float(skills.get(skill_name, 0))
        new_val = max(0, min(100, current + delta))
        skills[skill_name] = round(new_val, 1)
        self.store.write_json("music", "skills.json", data=skills)

        # 长期不练降级保护
        return new_val

    def skill_decay(self, days_idle: int) -> dict[str, float]:
        """长时间不练习，技能缓慢下降（不低于初始值的80%）。"""
        if days_idle <= 7:
            return {}
        skills = self.skills()
        decays = {}
        for name, initial in self.INITIAL_SKILLS.items():
            current = skills.get(name, initial)
            floor = initial * 0.8
            if current > floor and days_idle > 7:
                decay = round(min(0.1 * (days_idle - 7), current - floor), 2)
                if decay > 0:
                    skills[name] = round(current - decay, 1)
                    decays[name] = -decay
        if decays:
            self.store.write_json("music", "skills.json", data=skills)
        return decays

    def skill_milestone_check(self, skills: dict[str, int]) -> list[str]:
        """检查技能里程碑解锁。"""
        unlocked = []
        threshold_map = {
            ("violin_skill", 70): "独奏会解锁：技能达到70，可以接独奏演出",
            ("conducting_skill", 65): "正式指挥解锁：技能达到65，可以接正式指挥替班",
            ("violin_skill", 50): "基础稳定：小提琴技能超过50，教学课收入+5%",
            ("improvisation", 50): "即兴入门：即兴超过50，可以接即兴伴奏工作",
        }
        for (skill, threshold), msg in threshold_map.items():
            if skills.get(skill, 0) >= threshold:
                unlocked.append(msg)
        return unlocked

    # ── Task 16: 音乐-心情联动 ──

    def affect_vector(self, piece_id: str) -> dict[str, float]:
        return PIECE_AFFECT_VECTORS.get(piece_id, {"calm": 0.2, "energy": 0.2})

    def daily_affect_from_music(self, date: str) -> dict[str, float]:
        """从当天练习的曲目推导情绪影响向量。"""
        rep = self.repertoire()
        if not rep:
            return {"calm": 0.1, "energy": 0.1}
        rng = random.Random(stable_id("music_affect", date))
        chosen = rng.choice(rep)
        vec = self.affect_vector(chosen["id"])
        mastery = float(chosen.get("mastery", 0.5))
        # 熟练度越高，正向情绪越强
        decay = 0.5 + mastery * 0.5
        return {k: round(v * decay, 3) for k, v in vec.items()}

    @staticmethod
    def _mastery_hint(mastery: float, rng: random.Random) -> str:
        if mastery >= 0.8:
            return rng.choice(
                ["已经很熟了，可以闭着眼睛拉", "基本稳定，只是偶尔想换一种处理"]
            )
        if mastery >= 0.6:
            return rng.choice(
                ["还在打磨，有些段落已经顺了", "大部分过了，个别地方还会卡"]
            )
        if mastery >= 0.4:
            return rng.choice(
                ["还在摸谱阶段，速度上不去", "读谱阶段，音准和节奏分开在过"]
            )
        return rng.choice(["刚翻开，完全是一首新曲子", "还在认音的阶段，不熟"])
