"""
state.py — 群状态管理 + JSON 落盘

负责：
- 每个群（session）的运行时状态：精力值、上次回复时间、连续回复计数等
- 这些状态必须跨重启保留（和历史缓冲不同，历史缓冲交给 livingmemory）
- 内存字典 + 异步定时落盘到 JSON 文件

设计原则：
- 读取全程走内存（O(1)）
- 写入内存立即生效，落盘是异步的（每 N 秒刷一次 + 关键变更立即刷）
- 重启后从 JSON 恢复
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from astrbot.api import logger

from .config import EnergyConfig


@dataclass
class GroupState:
    """单个群/会话的运行时状态"""

    # 精力值：影响回复欲望。高=活跃，低=安静
    energy: float = 80.0
    # 上次主动回复的时间戳（用于计算间隔、精力恢复量）
    last_reply_time: float = 0.0
    # 群最后活跃时间戳（最近一条消息的时间）
    last_active_time: float = 0.0
    # 连续未回复计数（弗洛洛连续几条没回了）
    unanswered_count: int = 0
    # 连续回复计数（弗洛洛连续主动回复了几条，达上限要休息）
    consecutive_replies: int = 0
    # 上次被强制休息到何时（时间戳），在此之前不主动回（除非@）
    cooldown_until: float = 0.0
    # Last accepted banter reply timestamp.
    last_banter_time: float = 0.0
    # Recent accepted banter timestamps for rate limiting.
    recent_banter_times: list = field(default_factory=list)
    # 最近若干条消息的时间戳列表，用于高频检测
    recent_msg_times: list = field(default_factory=list)
    # Last human sender seen in this session, used by debounce.
    last_sender_id: str = ""
    # Last human message timestamp for debounce.
    last_sender_msg_time: float = 0.0
    # 统计：总主动回复次数（调试/状态查看用）
    total_replies: int = 0
    # 统计：总沉默次数
    total_silences: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "GroupState":
        """从 dict 恢复，忽略未知字段，补充缺失字段的默认值"""
        if not d or not isinstance(d, dict):
            return cls()
        # 只取 dataclass 已知字段
        known = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in d.items() if k in known}
        return cls(**filtered)


class StateManager:
    """
    群状态管理器（单例风格，由 main.py 持有）。

    - 内存存储：{umo: GroupState}
    - 落盘：单 JSON 文件，包含所有群状态
    """

    def __init__(self, data_path: str | Path, energy_cfg: EnergyConfig):
        """
        Args:
            data_path: JSON 文件绝对路径
            energy_cfg: 精力系统配置（用于初始化新群的 energy 和恢复计算）
        """
        self._data_path = Path(data_path)
        self._energy_cfg = energy_cfg
        self._states: dict[str, GroupState] = {}
        self._lock = asyncio.Lock()
        self._dirty = False  # 是否有未落盘的变更
        self._flush_task: asyncio.Task | None = None

    # ==================== 生命周期 ====================

    def load(self) -> None:
        """从磁盘加载状态（同步，在插件初始化时调用一次）"""
        try:
            if not self._data_path.exists():
                logger.info(f"[proactive] 状态文件不存在，将新建: {self._data_path}")
                return
            data = json.loads(self._data_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                logger.warning("[proactive] 状态文件格式异常，忽略")
                return
            for umo, state_dict in data.items():
                self._states[umo] = GroupState.from_dict(state_dict)
            logger.info(
                f"[proactive] 已加载 {len(self._states)} 个群的状态: {self._data_path}"
            )
        except Exception as e:
            logger.error(f"[proactive] 加载状态失败: {e}")

    async def start_flush_loop(self, interval: int = 30) -> None:
        """启动后台定时落盘任务（每 interval 秒刷一次）"""
        self._flush_task = asyncio.create_task(self._flush_loop(interval))

    async def _flush_loop(self, interval: int) -> None:
        while True:
            try:
                await asyncio.sleep(interval)
                await self.flush()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[proactive] 落盘循环异常: {e}")

    async def flush(self) -> None:
        """立即把内存状态写到磁盘（如果 dirty）"""
        async with self._lock:
            if not self._dirty:
                return
            self._dirty = False
            snapshot = {umo: s.to_dict() for umo, s in self._states.items()}
        # 写文件放在锁外，避免阻塞其他读取
        try:
            self._data_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self._data_path.with_suffix(self._data_path.suffix + ".tmp")
            tmp_path.write_text(
                json.dumps(snapshot, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp_path.replace(self._data_path)
        except Exception as e:
            logger.error(f"[proactive] 落盘失败: {e}")

    async def stop(self) -> None:
        """停止：取消定时任务 + 最后刷一次盘"""
        if self._flush_task and not self._flush_task.done():
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass
        await self.flush()
        logger.info("[proactive] 状态管理器已停止")

    # ==================== 读写 API ====================

    def get(self, umo: str) -> GroupState:
        """
        获取某群的状态。不存在则用默认精力值创建。
        注意：这是同步方法，因为纯内存读取无并发问题。写入标记 dirty。
        """
        state = self._states.get(umo)
        if state is None:
            state = GroupState(energy=self._energy_cfg.initial)
            self._states[umo] = state
            self._dirty = True
        return state

    def mark_dirty(self) -> None:
        """标记有变更需要落盘"""
        self._dirty = True

    # ==================== 业务方法 ====================

    def refresh_energy(self, umo: str, now: float | None = None) -> float:
        """
        根据距离上次活跃的时间差，恢复精力。
        在每次判断前调用。返回当前精力值。
        """
        now = now or time.time()
        state = self.get(umo)
        if state.last_active_time > 0:
            minutes_passed = (now - state.last_reply_time) / 60.0
            if minutes_passed > 0:
                recovered = minutes_passed * self._energy_cfg.recovery_per_min
                state.energy = min(self._energy_cfg.max, state.energy + recovered)
        return state.energy

    def consume_energy(self, umo: str, is_meme: bool = False) -> None:
        """回复后消耗精力"""
        state = self.get(umo)
        cost = self._energy_cfg.meme_cost if is_meme else self._energy_cfg.text_cost
        state.energy = max(0.0, state.energy - cost)
        state.last_reply_time = time.time()
        self._dirty = True

    def record_reply(self, umo: str, is_meme: bool = False) -> None:
        """记录一次主动回复"""
        state = self.get(umo)
        self.consume_energy(umo, is_meme)
        state.consecutive_replies += 1
        state.unanswered_count = 0
        state.total_replies += 1
        self._dirty = True

    def can_banter(
        self,
        umo: str,
        cooldown_seconds: int,
        window_seconds: int,
        max_per_window: int,
        now: float | None = None,
    ) -> tuple[bool, str]:
        """Return whether a banter candidate can pass rate limits."""
        now = now or time.time()
        state = self.get(umo)
        if cooldown_seconds > 0 and state.last_banter_time > 0:
            elapsed = now - state.last_banter_time
            if elapsed < cooldown_seconds:
                return False, f"调侃冷却中({elapsed:.1f}s<{cooldown_seconds}s)"

        if window_seconds > 0 and max_per_window > 0:
            cutoff = now - window_seconds
            state.recent_banter_times = [
                t for t in state.recent_banter_times if t >= cutoff
            ]
            if len(state.recent_banter_times) >= max_per_window:
                return (
                    False,
                    f"调侃窗口已满({len(state.recent_banter_times)}/{max_per_window})",
                )
        return True, ""

    def record_banter(self, umo: str, now: float | None = None) -> None:
        """Record an accepted banter reply."""
        now = now or time.time()
        state = self.get(umo)
        state.last_banter_time = now
        state.recent_banter_times.append(now)
        cutoff = now - 3600
        state.recent_banter_times = [
            t for t in state.recent_banter_times if t >= cutoff
        ]
        self._dirty = True

    def record_silence(self, umo: str) -> None:
        """记录一次沉默（选择不回复）"""
        state = self.get(umo)
        state.unanswered_count += 1
        state.consecutive_replies = 0
        state.total_silences += 1
        self._dirty = True

    def record_activity(
        self, umo: str, now: float | None = None, sender_id: str = ""
    ) -> None:
        """记录群内一条新消息（更新活跃时间 + 高频检测窗口）"""
        now = now or time.time()
        state = self.get(umo)
        state.last_active_time = now
        if sender_id:
            state.last_sender_id = str(sender_id)
            state.last_sender_msg_time = now
        state.recent_msg_times.append(now)
        # 保留最近 60 秒的时间戳（够高频检测用）
        cutoff = now - 60
        state.recent_msg_times = [t for t in state.recent_msg_times if t >= cutoff]
        self._dirty = True

    def force_cooldown(self, umo: str, seconds: int) -> None:
        """强制休息一段时间（连续回复达上限时调用）"""
        state = self.get(umo)
        state.cooldown_until = time.time() + seconds
        self._dirty = True

    def get_all_status(self) -> dict[str, dict]:
        """获取所有群的状态摘要（供 /proactive status 命令用）"""
        return {umo: s.to_dict() for umo, s in self._states.items()}
