"""
群名片管理模块。

根据日历/日记推荐群名片，并通过 aiocqhttp/OneBot 修改机器人在群里的
群名片。所有手动和自动尝试都会写入 data/nickname_log.json，便于前端诊断。
"""

from __future__ import annotations

import os
import json
import hashlib
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_platform_adapter import (
    AiocqhttpAdapter,
)


PHASE_NICKNAMES = {
    # === 今天有事件 ===
    "准备": "弗洛洛 | 演奏准备中",
    "演出": "弗洛洛 | 正在演奏",
    "收尾": "弗洛洛 | 散场余韵",
    "出发": "弗洛洛 | 即将启程",
    "赶路": "弗洛洛 | 巡演路上",
    "抵达": "弗洛洛 | 刚到新城市",
    "创作": "弗洛洛 | 创作勿扰",
    "录制": "弗洛洛 | 录制中",
    "备课": "弗洛洛 | 备课中",
    "授课": "弗洛洛 | 今日教学",
    "结课": "弗洛洛 | 下课了",
    "放空": "弗洛洛 | 休憩中",
    "轻量工作": "弗洛洛 | 轻度工作中",
    "整理": "弗洛洛 | 整理乐谱",
    "数位化": "弗洛洛 | 翻录旧磁带",
    "前夕": "弗洛洛 | 等待节日",
    "节日": "弗洛洛 | 节日中",
    "节后": "弗洛洛 | 节日余味",
    "路程": "弗洛洛 | 在路上",
    "终点": "弗洛洛 | 抵达终点",
    "返程沉思": "弗洛洛 | 归途沉思",
    "安顿": "弗洛洛 | 安顿工作室",
    "准备恢复": "弗洛洛 | 休整完毕",
    "事件": "弗洛洛 | 今日外出",
    "日常": "弗洛洛",
}

NICKNAME_TOMORROW = "弗洛洛 | 期待明日"
NICKNAME_YESTERDAY_AFTERGLOW = "弗洛洛 | 昨日余韵"
DEFAULT_GROUP_ID = "562065857"
LOG_LIMIT = 80
DEFAULT_CANDIDATE_COUNT = 10
DEFAULT_MAX_LENGTH = 24
DEFAULT_AVOID_REPEAT_DAYS = 7


class NicknameManager:
    def __init__(
        self,
        context,
        calendar_manager,
        diary_generator,
        data_dir: str | os.PathLike | None = None,
    ):
        self.context = context
        self.calendar_manager = calendar_manager
        self.diary_generator = diary_generator
        self.data_dir = Path(data_dir or Path(__file__).parent / "data")
        self.log_path = self.data_dir / "nickname_log.json"
        self.styles_path = self.data_dir / "nickname_styles.json"
        self.nickname_group_id = DEFAULT_GROUP_ID
        self.enabled = True
        self.platform_id = ""
        self.candidate_count = DEFAULT_CANDIDATE_COUNT
        self.max_length = DEFAULT_MAX_LENGTH
        self.avoid_repeat_days = DEFAULT_AVOID_REPEAT_DAYS

    def apply_config(self, config: dict[str, Any] | None) -> None:
        nickname_cfg = (config or {}).get("nickname", {})
        if not isinstance(nickname_cfg, dict):
            nickname_cfg = {}
        self.enabled = bool(nickname_cfg.get("enabled", True))
        self.nickname_group_id = str(
            nickname_cfg.get("group_id") or self.nickname_group_id or DEFAULT_GROUP_ID
        ).strip()
        self.platform_id = str(nickname_cfg.get("platform_id") or "").strip()
        self.candidate_count = self._int_in_range(
            nickname_cfg.get("candidate_count", self.candidate_count),
            DEFAULT_CANDIDATE_COUNT,
            3,
            30,
        )
        self.max_length = self._int_in_range(
            nickname_cfg.get("max_length", self.max_length),
            DEFAULT_MAX_LENGTH,
            8,
            60,
        )
        self.avoid_repeat_days = self._int_in_range(
            nickname_cfg.get("avoid_repeat_days", self.avoid_repeat_days),
            DEFAULT_AVOID_REPEAT_DAYS,
            0,
            60,
        )

    async def update_nickname(self) -> dict[str, Any]:
        """从日历/日记推荐名片并立即应用。"""
        if not self.enabled:
            result = {
                "ok": False,
                "error": "nickname_disabled",
                "message": "群名片自动更新已关闭",
            }
            self._append_log({**result, "source": "auto", "nickname": ""})
            return result

        today = datetime.now().strftime("%Y-%m-%d")
        recommendation = self.recommend(today)
        nickname = recommendation.get("nickname") or ""
        if self._auto_done_today(today, self.nickname_group_id, nickname):
            return {
                "ok": True,
                "skipped": True,
                "reason": "auto_done_today",
                "message": "今日群名片已自动更新过，跳过重复提交",
                "recommendation": recommendation,
            }
        if not nickname:
            result = {
                "ok": False,
                "error": "empty_recommendation",
                "message": "没有可用的推荐名片",
            }
            self._append_log({**result, "source": "auto", "nickname": ""})
            return result
        return await self.apply_nickname(nickname, source="auto")

    def recommend(self, today: str | None = None) -> dict[str, Any]:
        today = today or datetime.now().strftime("%Y-%m-%d")
        candidates = self.generate_candidates(today=today, limit=self.candidate_count)
        selected = candidates[0] if candidates else {}
        nickname = selected.get("nickname") or ""
        reason = selected.get("reason") or ""
        if not nickname:
            nickname, reason = self._pick_legacy_nickname(today)
        return {
            "nickname": nickname or "",
            "reason": reason,
            "date": today,
            "candidates": candidates,
        }

    def generate_candidates(
        self, today: str | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        today = today or datetime.now().strftime("%Y-%m-%d")
        styles = self._load_styles()
        rules = styles.get("rules", {}) if isinstance(styles.get("rules"), dict) else {}
        limit = self._int_in_range(limit, self.candidate_count, 1, 50)
        max_length = self._int_in_range(
            rules.get("max_length", self.max_length), self.max_length, 8, 60
        )
        avoid_days = self._int_in_range(
            rules.get("avoid_repeat_days", self.avoid_repeat_days),
            self.avoid_repeat_days,
            0,
            60,
        )
        context = self._nickname_context(today)
        seed = self._stable_seed(today, context)
        rng = random.Random(seed)
        recent = self._recent_nicknames(avoid_days)
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()

        def add_candidate(
            nickname: str,
            source: str,
            reason: str,
            score: float,
            tags: list[str] | None = None,
        ):
            nick = self._clean_nickname(nickname, max_length=max_length)
            if not nick or nick in seen or nick in recent:
                return
            seen.add(nick)
            rows.append(
                {
                    "id": self._stable_short_id(today, source, nick),
                    "nickname": nick,
                    "source": source,
                    "reason": reason,
                    "score": round(float(score), 4),
                    "tags": tags or [],
                }
            )

        for nick in styles.get("handpicked", []) or []:
            add_candidate(str(nick), "handpicked", "精选马甲模板", 1.35, ["handpicked"])

        templates = list(styles.get("templates", []) or [])
        rng.shuffle(templates)
        for tpl in templates:
            if not isinstance(tpl, dict):
                continue
            fmt = str(tpl.get("format") or "").strip()
            if not fmt:
                continue
            tags = [str(x) for x in (tpl.get("tags") or []) if x]
            base_score = float(tpl.get("weight", 1.0) or 1.0)
            score = base_score + self._context_score(tags, context)
            for _ in range(2):
                values = self._template_values(styles, context, rng)
                add_candidate(
                    self._render_template(fmt, values),
                    str(tpl.get("id") or "template"),
                    self._candidate_reason(tags, context),
                    score + rng.random() * 0.04,
                    tags,
                )

        if len(rows) < limit:
            legacy, reason = self._pick_legacy_nickname(today)
            add_candidate(
                legacy or "弗洛洛 | 灵魂缓冲中", "legacy", reason, 0.5, ["legacy"]
            )

        rows.sort(key=lambda x: x.get("score", 0), reverse=True)
        return rows[:limit]

    def _pick_legacy_nickname(self, today: str) -> tuple[str | None, str]:
        ev = self.calendar_manager.get_active_event_for_injection(today)
        if ev:
            phase = ev.get("phase", "")
            if phase in PHASE_NICKNAMES:
                return PHASE_NICKNAMES[phase], f"今日日历阶段: {phase}"

        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        tomorrow_ev = self.calendar_manager.get_active_event_for_injection(tomorrow)
        if tomorrow_ev:
            return NICKNAME_TOMORROW, "明日存在日程事件"

        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        entry = self.diary_generator.get_entry(yesterday)
        if entry:
            return NICKNAME_YESTERDAY_AFTERGLOW, "昨日日记存在"

        return PHASE_NICKNAMES.get("日常", "弗洛洛"), "默认日常名片"

    def _load_styles(self) -> dict[str, Any]:
        fallback = {
            "rules": {
                "max_length": self.max_length,
                "candidate_count": self.candidate_count,
                "avoid_repeat_days": self.avoid_repeat_days,
            },
            "word_banks": {
                "system_state": ["灵魂缓冲中", "今日低功耗", "状态不明"],
                "low_power": ["灵魂待机", "省电模式"],
                "edition": ["旧梦版", "看似在线版"],
                "jp_adj": ["残響", "薄明", "静寂"],
            },
            "templates": [
                {
                    "id": "pipe_buffer",
                    "format": "{name} | {system_state}",
                    "weight": 1.0,
                    "tags": ["system"],
                },
                {
                    "id": "edition",
                    "format": "{name}({edition})",
                    "weight": 1.0,
                    "tags": ["edition"],
                },
                {
                    "id": "jp_adj",
                    "format": "{jp_adj}の{name}",
                    "weight": 1.0,
                    "tags": ["japanese"],
                },
            ],
            "handpicked": [
                "弗洛洛 | 灵魂缓冲中",
                "弗洛洛 - 今日低功耗",
                "弗洛洛(旧梦版)",
            ],
        }
        data = self._read_json_file(self.styles_path)
        if not isinstance(data, dict):
            return fallback
        out = {**fallback, **data}
        if not isinstance(out.get("rules"), dict):
            out["rules"] = fallback["rules"]
        if not isinstance(out.get("word_banks"), dict):
            out["word_banks"] = fallback["word_banks"]
        if not isinstance(out.get("templates"), list):
            out["templates"] = fallback["templates"]
        if not isinstance(out.get("handpicked"), list):
            out["handpicked"] = fallback["handpicked"]
        return out

    def _nickname_context(self, today: str) -> dict[str, Any]:
        current = self._read_json_file(
            self.data_dir / "world" / "current_snapshot.json"
        )
        if not isinstance(current, dict):
            current = {}
        mood_state = (
            current.get("mood_state")
            if isinstance(current.get("mood_state"), dict)
            else {}
        )
        affect = (
            current.get("affect_context")
            if isinstance(current.get("affect_context"), dict)
            else {}
        )
        highlight = self._highlight_context(today)

        event = {}
        try:
            event = self.calendar_manager.get_active_event_for_injection(today) or {}
        except Exception:
            event = {}
        if not isinstance(event, dict):
            event = {}

        yesterday_entry = None
        try:
            date_obj = datetime.strptime(today, "%Y-%m-%d")
        except ValueError:
            date_obj = datetime.now()
        try:
            yesterday = (date_obj - timedelta(days=1)).strftime("%Y-%m-%d")
            yesterday_entry = self.diary_generator.get_entry(yesterday)
        except Exception:
            yesterday_entry = None

        goals = current.get("active_goals") or current.get("goals_in_focus") or []
        if not isinstance(goals, list):
            goals = []
        return {
            "date": today,
            "location": str(current.get("location") or ""),
            "activity": str(current.get("activity") or ""),
            "mood": str(
                mood_state.get("base_mood")
                or mood_state.get("surface_mood")
                or affect.get("dominant_label")
                or event.get("mood")
                or ""
            ),
            "energy": self._float_value(
                current.get("energy", mood_state.get("energy")), 0.5
            ),
            "work_fatigue": self._float_value(
                current.get("work_fatigue", mood_state.get("work_fatigue")), 0.0
            ),
            "financial_pressure": self._float_value(
                current.get("financial_pressure"), 0.0
            ),
            "event_phase": str(event.get("phase") or event.get("name") or ""),
            "event_name": str(event.get("name") or event.get("title") or ""),
            "has_diary_afterglow": bool(yesterday_entry),
            "has_highlight": bool(highlight),
            "highlight": highlight,
            "goal_text": self._clip(
                " ".join(
                    str(g.get("name") or g.get("title") or g) for g in goals[:3] if g
                ),
                80,
            ),
        }

    def _highlight_context(self, today: str) -> dict[str, Any]:
        data = self._read_json_file(
            self.data_dir / "world" / "interesting_highlights.json"
        )
        items = []
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            items = data["items"]
        elif isinstance(data, list):
            items = data
        for item in items:
            if not isinstance(item, dict) or item.get("date") != today:
                continue
            highlights = (
                item.get("highlights")
                if isinstance(item.get("highlights"), list)
                else []
            )
            first = next((h for h in highlights if isinstance(h, dict)), {})
            return {
                "score": self._float_value(item.get("score"), 0.0),
                "summary": str(item.get("summary") or ""),
                "talk_angle": str(
                    item.get("talk_angle") or first.get("talk_angle") or ""
                ),
                "title": str(first.get("title") or ""),
                "type": str(first.get("type") or ""),
                "detail": str(first.get("detail") or ""),
            }
        return {}

    def _template_values(
        self, styles: dict[str, Any], context: dict[str, Any], rng: random.Random
    ) -> dict[str, str]:
        banks = (
            styles.get("word_banks", {})
            if isinstance(styles.get("word_banks"), dict)
            else {}
        )

        def pick(bank_name: str, extra: list[str] | None = None) -> str:
            values = []
            if extra:
                values.extend(str(x) for x in extra if str(x).strip())
            raw = banks.get(bank_name, [])
            if isinstance(raw, list):
                values.extend(str(x) for x in raw if str(x).strip())
            return rng.choice(values) if values else ""

        highlight = (
            context.get("highlight")
            if isinstance(context.get("highlight"), dict)
            else {}
        )
        activity = self._short_label(context.get("activity"), 8)
        location = self._short_label(context.get("location"), 8)
        mood = self._short_label(context.get("mood"), 6)
        system_extra = []
        low_extra = []
        dream_extra = []
        scene_extra = []
        activity_extra = []
        if context.get("energy", 0.5) < 0.4 or context.get("work_fatigue", 0.0) > 0.55:
            system_extra.extend(["今日低功耗", "灵魂待机", "缓慢营业"])
            low_extra.extend(["今日低功耗", "电量不足", "刚刚恢复响应"])
        if highlight:
            title = self._short_label(
                highlight.get("title") or highlight.get("summary"), 10
            )
            if title:
                dream_extra.extend([f"{title}余温", f"{title}存档"])
                activity_extra.append(f"刚从{title}回来")
        if activity:
            activity_extra.append(activity)
            scene_extra.append(activity)
        if location:
            scene_extra.append(location)
        if context.get("event_phase"):
            system_extra.append(str(context.get("event_phase")))
        return {
            "name": "弗洛洛",
            "jp_adj": pick("jp_adj"),
            "edition": pick("edition"),
            "system_state": pick("system_state", system_extra),
            "low_power": pick("low_power", low_extra),
            "dream": pick("dream", dream_extra),
            "scene": pick("scene", scene_extra),
            "activity_word": pick("activity_word", activity_extra),
            "mood_word": pick("mood_word", [mood] if mood else None),
        }

    def _render_template(self, template: str, values: dict[str, str]) -> str:
        rendered = template
        for key, value in values.items():
            rendered = rendered.replace("{" + key + "}", value)
        return rendered

    def _context_score(self, tags: list[str], context: dict[str, Any]) -> float:
        tagset = set(tags or [])
        score = 0.0
        if {"low_power", "system"} & tagset and (
            context.get("energy", 0.5) < 0.55 or context.get("work_fatigue", 0.0) > 0.35
        ):
            score += 0.18
        if {"dream", "poetic", "memory"} & tagset and (
            context.get("has_highlight") or context.get("has_diary_afterglow")
        ):
            score += 0.14
        if "activity" in tagset and context.get("activity"):
            score += 0.12
        if "scene" in tagset and (context.get("location") or context.get("activity")):
            score += 0.1
        if "japanese" in tagset:
            score += 0.04
        if "handpicked" in tagset:
            score += 0.08
        return score

    def _candidate_reason(self, tags: list[str], context: dict[str, Any]) -> str:
        tagset = set(tags or [])
        highlight = (
            context.get("highlight")
            if isinstance(context.get("highlight"), dict)
            else {}
        )
        if highlight and {"dream", "poetic", "memory", "activity"} & tagset:
            return "来自今日有趣高亮"
        if "activity" in tagset and context.get("activity"):
            return "来自当前状态: " + self._clip(context.get("activity"), 18)
        if "scene" in tagset and (context.get("location") or context.get("activity")):
            return "来自场景状态"
        if {"low_power", "system"} & tagset and (
            context.get("energy", 0.5) < 0.55 or context.get("work_fatigue", 0.0) > 0.35
        ):
            return "来自低能量/疲劳状态"
        if context.get("event_phase"):
            return "来自日程阶段: " + self._clip(context.get("event_phase"), 16)
        return "来自精选模板库"

    def _recent_nicknames(self, days: int) -> set[str]:
        if days <= 0:
            return set()
        cutoff = datetime.now() - timedelta(days=days)
        rows = self._read_log().get("entries", [])
        recent = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            ts = str(row.get("updated_at") or "")
            try:
                dt = datetime.fromisoformat(ts)
            except ValueError:
                dt = None
            if dt is not None and dt < cutoff:
                continue
            nick = str(row.get("nickname") or "").strip()
            if nick:
                recent.add(nick)
        return recent

    def _auto_done_today(
        self, today: str, group_id: str | int | None, nickname: str = ""
    ) -> bool:
        group_id = str(group_id or "").strip()
        nickname = str(nickname or "").strip()
        for row in self._read_log().get("entries", []):
            if not isinstance(row, dict):
                continue
            if not row.get("ok") or row.get("source") != "auto":
                continue
            if group_id and str(row.get("group_id") or "").strip() != group_id:
                continue
            if nickname and str(row.get("nickname") or "").strip() != nickname:
                continue
            if str(row.get("updated_at") or "").startswith(today):
                return True
        return False

    def _clean_nickname(self, nickname: str, max_length: int) -> str:
        nickname = " ".join(str(nickname or "").split()).strip()
        if not nickname or "{" in nickname or "}" in nickname:
            return ""
        bad_fragments = ["[]", "()", "【】", "「」", "||", "--"]
        if any(fragment in nickname for fragment in bad_fragments):
            return ""
        if len(nickname) < 2 or len(nickname) > max_length:
            return ""
        return nickname

    def _read_json_file(self, path: Path) -> Any:
        if not path.exists():
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _int_in_range(
        self, value: Any, default: int, min_value: int, max_value: int
    ) -> int:
        try:
            number = int(float(value))
        except (TypeError, ValueError):
            number = default
        return max(min_value, min(max_value, number))

    def _float_value(self, value: Any, default: float = 0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _stable_seed(self, today: str, context: dict[str, Any]) -> int:
        highlight = (
            context.get("highlight")
            if isinstance(context.get("highlight"), dict)
            else {}
        )
        raw = json.dumps(
            {
                "date": today,
                "mood": context.get("mood"),
                "activity": context.get("activity"),
                "phase": context.get("event_phase"),
                "highlight": highlight.get("title") or highlight.get("summary"),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return int(hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12], 16)

    def _stable_short_id(self, *parts: Any, length: int = 12) -> str:
        raw = "|".join(str(part) for part in parts)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:length]

    def _short_label(self, value: Any, limit: int) -> str:
        text = " ".join(str(value or "").split()).strip()
        if not text:
            return ""
        for sep in ("，", "。", ",", ".", "；", ";", "、"):
            if sep in text:
                text = text.split(sep, 1)[0]
        return self._clip(text, limit)

    def _clip(self, value: Any, limit: int) -> str:
        text = " ".join(str(value or "").split()).strip()
        if len(text) <= limit:
            return text
        return text[: max(1, limit - 1)] + "…"

    async def apply_nickname(
        self,
        nickname: str,
        group_id: str | int | None = None,
        platform_id: str | None = None,
        source: str = "manual",
    ) -> dict[str, Any]:
        nickname = " ".join(str(nickname or "").split()).strip()
        group_id_str = str(group_id or self.nickname_group_id or "").strip()
        platform_id = str(platform_id or self.platform_id or "").strip()

        if not nickname:
            result = {
                "ok": False,
                "error": "empty_nickname",
                "message": "群名片不能为空",
            }
            self._append_log(
                {
                    **result,
                    "source": source,
                    "nickname": nickname,
                    "group_id": group_id_str,
                }
            )
            return result
        if len(nickname) > 60:
            result = {
                "ok": False,
                "error": "nickname_too_long",
                "message": "群名片过长，建议不超过 60 个字符",
            }
            self._append_log(
                {
                    **result,
                    "source": source,
                    "nickname": nickname,
                    "group_id": group_id_str,
                }
            )
            return result
        try:
            group_id_int = int(group_id_str)
        except (TypeError, ValueError):
            result = {
                "ok": False,
                "error": "invalid_group_id",
                "message": "群号必须是数字",
            }
            self._append_log(
                {
                    **result,
                    "source": source,
                    "nickname": nickname,
                    "group_id": group_id_str,
                }
            )
            return result

        platform = self._resolve_aiocqhttp_platform(platform_id)
        if not platform:
            result = {
                "ok": False,
                "error": "aiocqhttp_not_found",
                "message": "未找到 aiocqhttp/OneBot 平台实例，无法修改 QQ 群名片",
                "platforms": self.list_platforms(),
            }
            self._append_log(
                {
                    **result,
                    "source": source,
                    "nickname": nickname,
                    "group_id": group_id_str,
                }
            )
            return result

        platform_meta = self._platform_meta(platform)
        try:
            client = platform.get_client()
            if not client:
                raise RuntimeError(
                    "AiocqhttpAdapter.get_client() returned empty client"
                )

            login_info = await self._call_onebot(client, "get_login_info")
            self_id = int((login_info or {}).get("user_id") or 0)
            if not self_id:
                raise RuntimeError(f"get_login_info 未返回有效 user_id: {login_info!r}")

            await self._set_group_card(client, group_id_int, self_id, nickname)
            verify = await self._verify_group_card(
                client, group_id_int, self_id, nickname
            )
            result = {
                "ok": True,
                "nickname": nickname,
                "group_id": str(group_id_int),
                "user_id": str(self_id),
                "source": source,
                "platform": platform_meta,
                "verify": verify,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "message": "群名片已提交到 OneBot set_group_card"
                + (
                    ""
                    if verify.get("verified") is not False
                    else "，但读回结果暂未匹配目标名片"
                ),
            }
            logger.info(
                f"[nickname] 群名片已更新: group={group_id_int} user={self_id} card={nickname}"
            )
            self._append_log(result)
            return result
        except Exception as exc:
            message = str(exc) or exc.__class__.__name__
            result = {
                "ok": False,
                "error": "set_group_card_failed",
                "message": message,
                "nickname": nickname,
                "group_id": str(group_id_int),
                "source": source,
                "platform": platform_meta,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
            }
            logger.warning(f"[nickname] 更新群名片失败: {message}")
            self._append_log(result)
            return result

    async def _set_group_card(
        self, client, group_id: int, user_id: int, nickname: str
    ) -> Any:
        if hasattr(client, "set_group_card"):
            return await client.set_group_card(
                group_id=group_id, user_id=user_id, card=nickname
            )
        return await self._call_onebot(
            client,
            "set_group_card",
            group_id=group_id,
            user_id=user_id,
            card=nickname,
        )

    async def _verify_group_card(
        self, client, group_id: int, user_id: int, nickname: str
    ) -> dict[str, Any]:
        try:
            info = await self._call_onebot(
                client,
                "get_group_member_info",
                group_id=group_id,
                user_id=user_id,
                no_cache=True,
            )
            if isinstance(info, dict) and isinstance(info.get("data"), dict):
                info = info["data"]
            if not isinstance(info, dict):
                return {
                    "checked": False,
                    "reason": "unexpected_member_info",
                    "raw": repr(info)[:200],
                }
            card = str(info.get("card") or "")
            nick = str(info.get("nickname") or "")
            return {
                "checked": True,
                "verified": card == nickname,
                "card": card,
                "nickname": nick,
            }
        except Exception as exc:
            return {"checked": False, "reason": str(exc) or exc.__class__.__name__}

    async def _call_onebot(self, client, action: str, **params) -> Any:
        if hasattr(client, "call_action"):
            return await client.call_action(action, **params)
        api = getattr(client, "api", None)
        if api is not None:
            method = getattr(api, action, None)
            if callable(method):
                return await method(**params)
            call_action = getattr(api, "call_action", None)
            if callable(call_action):
                return await call_action(action, **params)
        raise RuntimeError(f"OneBot client does not support action: {action}")

    def status(self) -> dict[str, Any]:
        log = self._read_log()
        entries = log.get("entries", [])
        recommendation = self.recommend()
        return {
            "ok": True,
            "enabled": self.enabled,
            "group_id": self.nickname_group_id,
            "platform_id": self.platform_id,
            "recommendation": recommendation,
            "candidates": recommendation.get("candidates", []),
            "platforms": self.list_platforms(),
            "entries": entries,
            "last": entries[0] if entries else None,
        }

    def list_platforms(self) -> list[dict[str, Any]]:
        return [self._platform_meta(platform) for platform in self._platforms()]

    def _resolve_aiocqhttp_platform(self, platform_id: str = ""):
        platforms = self._platforms()
        if platform_id:
            for platform in platforms:
                meta = self._platform_meta(platform)
                if meta.get("id") == platform_id or meta.get("name") == platform_id:
                    if self._is_aiocqhttp(platform):
                        return platform
                    return None
        for platform in platforms:
            if self._is_aiocqhttp(platform):
                return platform
        return None

    def _is_aiocqhttp(self, platform) -> bool:
        if isinstance(platform, AiocqhttpAdapter):
            return True
        meta = self._platform_meta(platform)
        name = f"{meta.get('name', '')} {meta.get('id', '')} {meta.get('class', '')}".lower()
        return "aiocqhttp" in name or "onebot" in name

    def _platforms(self) -> list[Any]:
        manager = getattr(self.context, "platform_manager", None)
        if manager is None:
            return []
        getter = getattr(manager, "get_insts", None)
        if callable(getter):
            try:
                return list(getter() or [])
            except Exception:
                pass
        return list(getattr(manager, "platform_insts", []) or [])

    def _platform_meta(self, platform) -> dict[str, Any]:
        try:
            meta = platform.meta()
        except Exception:
            meta = None
        return {
            "id": str(getattr(meta, "id", "") or ""),
            "name": str(getattr(meta, "name", "") or ""),
            "class": platform.__class__.__name__,
            "aiocqhttp": self._is_aiocqhttp_meta(platform, meta),
        }

    def _is_aiocqhttp_meta(self, platform, meta) -> bool:
        if isinstance(platform, AiocqhttpAdapter):
            return True
        text = f"{getattr(meta, 'id', '')} {getattr(meta, 'name', '')} {platform.__class__.__name__}".lower()
        return "aiocqhttp" in text or "onebot" in text

    def _read_log(self) -> dict[str, Any]:
        if not self.log_path.exists():
            return {"entries": []}
        try:
            with open(self.log_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("entries"), list):
                return data
        except Exception:
            logger.warning("[nickname] 读取 nickname_log.json 失败，将重建日志")
        return {"entries": []}

    def _append_log(self, entry: dict[str, Any]) -> None:
        data = self._read_log()
        row = {
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            **entry,
        }
        data["entries"] = [row] + list(data.get("entries", []))[: LOG_LIMIT - 1]
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.log_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(str(tmp), str(self.log_path))
