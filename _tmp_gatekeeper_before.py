"""
gatekeeper.py — Stage 1: 前置关卡

在小模型决策之前，用廉价规则快速过滤/加权消息。
这是 wakepro 的精简版，去掉复杂的相似度/情感分析，保留核心：

关卡决策返回一个 GateResult，包含：
- verdict: PASS / BLOCK / FORCE_REPLY
  PASS        → 继续进入小模型决策
  BLOCK       → 直接放弃（命令、黑名单、自己消息等）
  FORCE_REPLY → 强制回复（被@、被叫名字），跳过小模型直接唤醒
- modifiers: dict，传给小模型的倾向修正（高频降低欲望、低精力降低欲望等）
- reason: 人类可读原因（日志用）
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from .config import GatekeeperConfig, EnergyConfig
from .keywords import KeywordManager
from .state import StateManager


class Verdict(Enum):
    BLOCK = "block"  # 放弃，不回复
    PASS = "pass"  # 继续，进小模型决策
    FORCE_REPLY = "force_reply"  # 强制回复（被@/被叫），跳过小模型


@dataclass
class GateResult:
    """前置关卡的判定结果"""

    verdict: Verdict = Verdict.PASS
    reason: str = ""
    # 倾向修正，传给 judge 用。key 如 "high_freq"/"low_energy"/"bored"/"just_off_cooldown"
    modifiers: dict[str, float] = field(default_factory=dict)
    # 唤醒后给主模型的提示（如"被@了，必须回应"），空字符串=无
    wake_hint: str = ""


class Gatekeeper:
    """前置关卡主类"""

    def __init__(
        self,
        gate_cfg: GatekeeperConfig,
        energy_cfg: EnergyConfig,
        state_mgr: StateManager,
        keyword_mgr: KeywordManager | None = None,
    ):
        self.cfg = gate_cfg
        self.energy_cfg = energy_cfg
        self.state_mgr = state_mgr
        self.keyword_mgr = keyword_mgr
        # bot 自己的名字集合（用于"被叫名字"检测），由 main.py 注入
        self.bot_names: set[str] = set()

    def set_bot_names(self, names: list[str]) -> None:
        """设置用于"被叫名字"检测的称呼集合"""
        self.bot_names = {n.strip().lower() for n in names if n and n.strip()}
        logger.info(f"[proactive] bot 名字检测集合: {self.bot_names}")

    def evaluate(self, event: AstrMessageEvent) -> GateResult:
        """
        评估一条群消息。返回 GateResult。

        注意：这里不做异步 I/O，全部基于内存状态判断。
        """
        now = time.time()
        umo = event.unified_msg_origin
        sender_id = str(event.get_sender_id() or "")

        # ---------- 1. 硬过滤（直接放弃）----------

        # 自己的消息
        if event.get_sender_id() == event.get_self_id():
            return GateResult(Verdict.BLOCK, "bot自己的消息")

        # 空消息（napcat 偶尔发空）
        outline = event.get_message_outline()
        if not outline or not str(outline).strip():
            return GateResult(Verdict.BLOCK, "空消息")

        # 先取本条消息之前的"上次活跃时间"（用于无聊检测：判断群里静默了多久）
        state = self.state_mgr.get(umo)
        prev_active_time = state.last_active_time
        prev_sender_id = state.last_sender_id
        prev_sender_time = state.last_sender_msg_time

        # 记录群活跃（高频检测、精力恢复都用）
        self.state_mgr.record_activity(umo, now, sender_id=sender_id)

        msg_text = (event.message_str or "").lower()
        keyword_match = self.keyword_mgr.match(msg_text) if self.keyword_mgr else None
        keyword_category = keyword_match[0] if keyword_match else ""
        keyword_value = keyword_match[1] if keyword_match else ""
        banter_value = ""
        banter_block_value = ""
        if self.keyword_mgr:
            banter_value = self.keyword_mgr.match_category(
                msg_text, "banter_patterns"
            ) or self.keyword_mgr.match_category(msg_text, "banter_keywords")
            banter_block_value = self.keyword_mgr.match_category(
                msg_text, "banter_block_keywords"
            )

        if keyword_category == "ignore_keywords":
            return GateResult(
                Verdict.BLOCK,
                f"命中沉默关键词({keyword_value})",
            )

        # ---------- 2. 强制回复条件 ----------

        # 被 @（AstrBot 核心已解析，这里直接读）
        if getattr(event, "is_at_or_wake_command", False):
            return GateResult(
                Verdict.FORCE_REPLY,
                "被@",
                wake_hint="你被@了，需要回应对方。",
            )

        # 被叫名字（文本里出现"弗洛洛"等称呼）
        if (
            keyword_category == "direct_names"
            or self.bot_names
            and any(name in msg_text for name in self.bot_names)
        ):
            return GateResult(
                Verdict.FORCE_REPLY,
                "被叫名字",
                wake_hint="有人在群里叫你的名字，自然地回应一下。",
            )

        # ---------- 3. 静默/冷却类硬条件 ----------

        # 冷却期内（连续回复达上限后的强制休息）
        if state.cooldown_until > now:
            return GateResult(
                Verdict.BLOCK, f"冷却中(还剩{int(state.cooldown_until - now)}s)"
            )

        # 最短回复间隔
        if self.cfg.min_reply_interval > 0 and state.last_reply_time > 0:
            elapsed = now - state.last_reply_time
            if elapsed < self.cfg.min_reply_interval:
                return GateResult(
                    Verdict.BLOCK,
                    f"回复间隔过短({elapsed:.1f}s<{self.cfg.min_reply_interval}s)",
                )

        # Same sender bursts are usually message continuation, not separate turns.
        if (
            self.cfg.debounce_seconds > 0
            and sender_id
            and prev_sender_id == sender_id
            and prev_sender_time > 0
            and now - prev_sender_time < self.cfg.debounce_seconds
            and keyword_category != "topic_keywords"
            and not (self.cfg.enable_banter and banter_value)
        ):
            return GateResult(
                Verdict.BLOCK,
                f"同人去抖({now - prev_sender_time:.1f}s<{self.cfg.debounce_seconds}s)",
            )

        # ---------- 4. 倾向修正（不阻断，传给小模型加权）----------

        modifiers: dict[str, float] = {}

        # 高频聊天检测：30秒内>8条 → 大幅降低欲望（不是不回复）
        recent = state.recent_msg_times
        window_start = now - self.cfg.high_freq_window
        recent_count = sum(1 for t in recent if t >= window_start)
        if recent_count >= self.cfg.high_freq_threshold:
            # 越热闹越降欲望，但保留回复可能
            modifiers["high_freq"] = 1.0
            logger.debug(
                f"[proactive] 高频检测命中: {recent_count}条/{self.cfg.high_freq_window}s"
            )

        # 精力过低 → 降低欲望（被@已在前面的 FORCE_REPLY 处理，到这里的都不是@）
        self.state_mgr.refresh_energy(umo, now)
        if state.energy < self.energy_cfg.low_threshold:
            modifiers["low_energy"] = 1.0

        # 连续回复过多 → 降低欲望（接近上限时就开始收敛）
        if state.consecutive_replies >= self.cfg.max_consecutive_replies - 1:
            modifiers["near_reply_cap"] = 1.0

        banter_allowed = False
        banter_block_reason = ""
        if self.cfg.enable_banter and banter_value:
            if banter_block_value:
                banter_block_reason = f"调侃安全禁区({banter_block_value})"
            else:
                banter_allowed, banter_block_reason = self.state_mgr.can_banter(
                    umo,
                    self.cfg.banter_cooldown_seconds,
                    self.cfg.banter_window_seconds,
                    self.cfg.banter_max_per_window,
                    now,
                )

        # 无聊触发：群静默很久后有人说话，概率性接话
        can_bored_trigger = (
            not self.cfg.strict_addressing or self.cfg.allow_bored_without_signal
        )
        if can_bored_trigger and self.cfg.bored_minutes > 0 and prev_active_time > 0:
            silent_for = now - prev_active_time
            if silent_for > self.cfg.bored_minutes * 60:
                import random

                if random.random() < self.cfg.bored_probability:
                    modifiers["bored"] = 1.0
                    return GateResult(
                        Verdict.PASS,
                        f"无聊触发(静默{int(silent_for / 60)}min)",
                        modifiers=modifiers,
                        wake_hint="群里安静了好一会儿，有人说话了，可以自然地接一句。",
                    )

        if keyword_category == "topic_keywords":
            modifiers["topic_match"] = 1.0
            wake_hint = (
                "当前消息提到和你相关的话题，但未必是在叫你；先判断是否自然接话。"
            )
            if banter_allowed:
                modifiers["banter_candidate"] = 1.0
                wake_hint = (
                    "当前消息既提到和你相关的话题，也像轻微调侃候选；"
                    "只有气氛轻松、安全、不打扰时才接。"
                )
            return GateResult(
                Verdict.PASS,
                f"命中相关话题({keyword_value})",
                modifiers=modifiers,
                wake_hint=wake_hint,
            )

        if self.cfg.enable_banter and banter_value:
            if not banter_allowed:
                return GateResult(
                    Verdict.BLOCK, banter_block_reason or "调侃候选被抑制"
                )
            modifiers["banter_candidate"] = 1.0
            return GateResult(
                Verdict.PASS,
                f"命中调侃候选({banter_value})",
                modifiers=modifiers,
                wake_hint=(
                    "这是一次轻微调侃候选。只调侃行为、态度或逻辑，"
                    "不碰外貌、身体、家庭、经济、心理状态和真正痛处；不稳就沉默。"
                ),
            )

        if self.cfg.strict_addressing:
            return GateResult(Verdict.BLOCK, "未指向弗洛洛")

        return GateResult(Verdict.PASS, "通过前置关卡", modifiers=modifiers)
