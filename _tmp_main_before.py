"""
main.py — proactive 插件主入口

弗洛洛的群聊主动回复引擎。一个插件取代 wakepro + heartflow + spectrecore。

数据流：
1. 群消息进入 → event_message_type 钩子（priority 极高，最先跑）
2. Gatekeeper 前置关卡：过滤垃圾、检测@/叫名字、高频/精力修正
3. Judge 小模型决策：silent / meme_only / text
4. 若 text/meme_only → 设置 is_at_or_wake_command=True，让 AstrBot 走正常管道
   （这样 livingmemory 注入记忆、life_sim 注入心境、meme_manager 处理 &&tag&& 全部自动生效）
5. AirReader 在 on_decorating_result 拦截 <NO_RESPONSE>

关键设计：
- 不自己调 LLM 生成回复，而是唤醒 AstrBot 管道，复用所有现有插件
- 群消息历史完全依赖 livingmemory，本插件不存任何消息
- 只存"群状态"（精力/计数）到 JSON，跨重启保留
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.event.filter import EventMessageType
from astrbot.api.star import Context, Star, StarTools, register
from quart import request

from .air_reader import AirReaderMixin
from .config import ProactiveConfig
from .gatekeeper import Gatekeeper, Verdict
from .judge import Judge
from .keywords import KeywordManager, KeywordSet
from .state import StateManager
from .utils import ACTION_MEME_ONLY, ACTION_SILENT


PLUGIN_NAME = "astrbot_plugin_proactive"
PAGE_API_PREFIX = f"/{PLUGIN_NAME}/page"


@register(
    "astrbot_plugin_proactive",
    "fuluoluo",
    "弗洛洛的群聊主动回复引擎：前置关卡 + 小模型决策 + 读空气",
    "0.1.0",
    "",
)
class ProactivePlugin(Star, AirReaderMixin):
    """
    proactive 插件主类。
    继承 AirReaderMixin 获得 on_decorating_result 的 <NO_RESPONSE> 拦截。
    """

    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        self.context = context
        self.raw_config = config or {}

        # 解析配置
        self.cfg = ProactiveConfig.from_dict(self.raw_config)

        # 数据目录 + 状态文件路径
        data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
        data_dir.mkdir(parents=True, exist_ok=True)
        state_path = data_dir / "group_states.json"

        self.keyword_mgr = KeywordManager(
            data_dir / "keywords.json",
            KeywordSet(
                direct_names=self.cfg.keywords.direct_names,
                topic_keywords=self.cfg.keywords.topic_keywords,
                ignore_keywords=self.cfg.keywords.ignore_keywords,
                banter_keywords=self.cfg.keywords.banter_keywords,
                banter_patterns=self.cfg.keywords.banter_patterns,
                banter_block_keywords=self.cfg.keywords.banter_block_keywords,
            ),
        )
        self.keyword_mgr.load()

        # 状态管理器（落盘）
        self.state_mgr = StateManager(state_path, self.cfg.energy)
        self.state_mgr.load()

        # 前置关卡
        self.gatekeeper = Gatekeeper(
            self.cfg.gatekeeper,
            self.cfg.energy,
            self.state_mgr,
            self.keyword_mgr,
        )

        # 小模型决策器
        self.judge = Judge(context, self.cfg.judge, self.cfg.energy, self.state_mgr)
        self.judge.set_provider_id(self.cfg.judge_provider_id)

        self.gatekeeper.set_bot_names(self.keyword_mgr.to_dict()["direct_names"])
        self._register_page_api_if_available()

        # 启动后台落盘
        self._init_task = asyncio.create_task(self._async_init())

        logger.info(
            f"[proactive] 插件已加载 | enable={self.cfg.enable_proactive} | "
            f"judge_model={'配置' if self.cfg.judge_provider_id else '未配置(默认silent)'}"
        )

    def _register_page_api_if_available(self) -> None:
        if not hasattr(self.context, "register_web_api"):
            return
        register_api = self.context.register_web_api
        register_api(
            f"{PAGE_API_PREFIX}/keywords",
            self._api_keywords,
            ["GET", "POST"],
            "Proactive keyword settings",
        )
        register_api(
            f"{PAGE_API_PREFIX}/status",
            self._api_status,
            ["GET"],
            "Proactive status",
        )

    async def _async_init(self) -> None:
        """异步初始化：启动落盘循环"""
        try:
            await self.state_mgr.start_flush_loop(interval=30)
        except Exception as e:
            logger.error(f"[proactive] 异步初始化失败: {e}")

    # ==================== 核心：群消息处理 ====================

    @filter.event_message_type(EventMessageType.GROUP_MESSAGE, priority=99999)
    async def on_group_message(self, event: AstrMessageEvent):
        """
        群消息主入口。priority=99999 让它最先执行。

        注意：这个钩子只负责"决定是否唤醒"，不负责生成回复。
        生成交给 AstrBot 核心管道（唤醒后自动走）。
        """
        # 总开关
        if not self.cfg.enable_proactive:
            return

        umo = event.unified_msg_origin

        # 会话级白/黑名单
        if not self.cfg.is_session_allowed(umo):
            return

        try:
            # ---- Stage 1: 前置关卡 ----
            gate = self.gatekeeper.evaluate(event)

            if gate.verdict == Verdict.BLOCK:
                logger.debug(f"[proactive] 关卡拦截: {gate.reason}")
                return

            if gate.verdict == Verdict.FORCE_REPLY:
                # 被@/被叫名字，直接唤醒，跳过小模型
                logger.info(f"[proactive] 强制回复: {gate.reason}")
                await self._wake_bot(event, gate.wake_hint, is_meme=False)
                return

            # ---- Stage 3: 小模型决策 ----
            result = await self.judge.decide(event, gate)

            if result.action == ACTION_SILENT:
                self.state_mgr.record_silence(umo)
                logger.debug(f"[proactive] 沉默: {result.reason}")
                return

            # text 或 meme_only → 唤醒
            await self._wake_bot(
                event,
                wake_hint=result.wake_hint,
                is_meme=(result.action == ACTION_MEME_ONLY),
                is_banter=bool(gate.modifiers.get("banter_candidate")),
            )

        except Exception as e:
            logger.error(f"[proactive] 消息处理异常: {e}", exc_info=True)

    async def _wake_bot(
        self,
        event: AstrMessageEvent,
        wake_hint: str,
        is_meme: bool,
        is_banter: bool = False,
    ) -> None:
        """
        唤醒 bot：设置 is_at_or_wake_command=True，
        让 AstrBot 走正常 LLM 管道。

        wake_hint 通过 set_extra 传给主模型（由 on_llm_request 钩子注入，
        但本插件不实现 on_llm_request，所以 hint 暂时只用于日志）。
        """
        umo = event.unified_msg_origin
        event.is_at_or_wake_command = True

        # 标记来源，供其他插件/调试识别
        event.set_extra("proactive_triggered", True)
        event.set_extra("proactive_action", "meme_only" if is_meme else "text")
        event.set_extra("proactive_trigger_type", "banter" if is_banter else "normal")
        if wake_hint:
            event.set_extra("proactive_wake_hint", wake_hint)

        # 记录精力消耗 + 连续计数
        if is_banter:
            self.state_mgr.record_banter(umo)
        self.state_mgr.record_reply(umo, is_meme=is_meme)

        # 连续回复达上限 → 强制冷却一会（60-180秒）
        state = self.state_mgr.get(umo)
        if state.consecutive_replies >= self.cfg.gatekeeper.max_consecutive_replies:
            import random

            cooldown = random.randint(60, 180)
            self.state_mgr.force_cooldown(umo, cooldown)
            logger.info(
                f"[proactive] 连续回复{state.consecutive_replies}次达上限，"
                f"冷却 {cooldown}s"
            )

        logger.info(
            f"[proactive] 唤醒 bot | action={'meme_only' if is_meme else 'text'} | "
            f"type={'banter' if is_banter else 'normal'} | "
            f"energy={state.energy:.0f} | hint={wake_hint[:30]}"
        )

    # ==================== on_llm_request: 注入唤醒提示 ====================

    @filter.on_llm_request()
    async def on_llm_request(self, event: AstrMessageEvent, req):
        """
        如果是 proactive 触发的唤醒，把唤醒提示注入到 prompt。
        这样主模型知道"我是主动想说话的，不是被直接@的"。
        """
        hint = event.get_extra("proactive_wake_hint")
        if not hint:
            return
        try:
            # 追加到用户消息前面，不碰 system_prompt
            existing = getattr(req, "prompt", "") or ""
            req.prompt = f"〔情境提示：{hint}〕\n\n{existing}"
            logger.debug(f"[proactive] 注入唤醒提示: {hint[:40]}")
        except Exception as e:
            logger.debug(f"[proactive] 注入唤醒提示失败: {e}")

    # ==================== 命令组 ====================

    @filter.command_group("proactive", alias={"pro"})
    def proactive_group(self):
        """proactive 插件命令组，前缀 /proactive 或 /pro"""
        pass

    @proactive_group.command("status", alias={"状态"})
    async def cmd_status(self, event: AstrMessageEvent):
        """查看 proactive 运行状态"""
        umo = event.unified_msg_origin
        state = self.state_mgr.get(umo)
        all_status = self.state_mgr.get_all_status()

        lines = [
            "🎬 Proactive 群聊引擎状态",
            "━━━━━━━━━━━━━━━━",
            f"总开关: {'✅开启' if self.cfg.enable_proactive else '❌关闭'}",
            f"小模型: {self.cfg.judge_provider_id or '(未配置)'}",
            "",
            f"📊 本群状态 [{umo[:30]}...]",
            f"  精力: {state.energy:.1f}/{self.cfg.energy.max}",
            f"  连续未回复: {state.unanswered_count}",
            f"  连续已回复: {state.consecutive_replies}",
            f"  调侃窗口: {len(state.recent_banter_times)}/{self.cfg.gatekeeper.banter_max_per_window}",
            f"  总主动回复: {state.total_replies}",
            f"  总沉默次数: {state.total_silences}",
            "",
            f"🌐 全局: 共 {len(all_status)} 个群在追踪",
        ]
        yield event.plain_result("\n".join(lines))

    @filter.permission_type(filter.PermissionType.ADMIN)
    @proactive_group.command("on")
    async def cmd_on(self, event: AstrMessageEvent):
        """开启 proactive"""
        self.cfg.enable_proactive = True
        self.raw_config["enable_proactive"] = True
        yield event.plain_result("✅ proactive 已开启")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @proactive_group.command("off")
    async def cmd_off(self, event: AstrMessageEvent):
        """关闭 proactive"""
        self.cfg.enable_proactive = False
        self.raw_config["enable_proactive"] = False
        yield event.plain_result("❌ proactive 已关闭（被@仍由核心处理）")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @proactive_group.command("reset", alias={"重置"})
    async def cmd_reset(self, event: AstrMessageEvent):
        """重置本群状态（精力/计数）"""
        umo = event.unified_msg_origin
        from .state import GroupState

        self.state_mgr._states[umo] = GroupState(energy=self.cfg.energy.initial)
        self.state_mgr.mark_dirty()
        await self.state_mgr.flush()
        yield event.plain_result("✅ 本群 proactive 状态已重置")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @proactive_group.command("names", alias={"称呼"})
    async def cmd_names(self, event: AstrMessageEvent, names: str = ""):
        """查看/设置 bot 称呼检测词（用空格分隔）"""
        if not names.strip():
            current = ", ".join(self.keyword_mgr.to_dict()["direct_names"]) or "(无)"
            yield event.plain_result(
                f"当前称呼检测词: {current}\n设置示例: /pro names 弗洛洛 洛洛 flo"
            )
            return
        name_list = [n.strip() for n in names.split() if n.strip()]
        self.keyword_mgr.update_category("direct_names", name_list)
        self.gatekeeper.set_bot_names(self.keyword_mgr.to_dict()["direct_names"])
        yield event.plain_result(f"✅ 称呼检测词已更新: {', '.join(name_list)}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @proactive_group.command("keywords", alias={"关键词"})
    async def cmd_keywords(self, event: AstrMessageEvent):
        """查看关键词配置"""
        data = self.keyword_mgr.to_dict()
        yield event.plain_result(
            "Proactive 关键词\n"
            f"direct_names: {', '.join(data['direct_names']) or '(空)'}\n"
            f"topic_keywords: {', '.join(data['topic_keywords']) or '(空)'}\n"
            f"ignore_keywords: {', '.join(data['ignore_keywords']) or '(空)'}\n"
            f"banter_keywords: {', '.join(data['banter_keywords']) or '(空)'}\n"
            f"banter_patterns: {', '.join(data['banter_patterns']) or '(空)'}\n"
            f"banter_block_keywords: {', '.join(data['banter_block_keywords']) or '(空)'}"
        )

    @filter.permission_type(filter.PermissionType.ADMIN)
    @proactive_group.command("energy", alias={"精力"})
    async def cmd_energy(self, event: AstrMessageEvent, value: float = -1):
        """查看/手动设置本群精力"""
        umo = event.unified_msg_origin
        state = self.state_mgr.get(umo)
        if value < 0:
            yield event.plain_result(
                f"本群精力: {state.energy:.1f}/{self.cfg.energy.max}\n"
                f"设置示例: /pro energy 80"
            )
            return
        state.energy = max(0, min(self.cfg.energy.max, value))
        self.state_mgr.mark_dirty()
        yield event.plain_result(f"✅ 精力已设为 {state.energy:.1f}")

    @proactive_group.command("help", alias={"帮助"})
    async def cmd_help(self, event: AstrMessageEvent):
        """查看帮助"""
        help_text = (
            "🎬 Proactive 群聊引擎 · 帮助\n"
            "━━━━━━━━━━━━━━━━\n"
            "前缀: /proactive 或 /pro\n\n"
            "命令:\n"
            "  status  状态 - 查看运行状态\n"
            "  on/off       - 开关引擎\n"
            "  reset  重置  - 重置本群精力/计数\n"
            "  energy 精力  - 查看/设置精力\n"
            "  names  称呼  - 查看/设置称呼检测词\n"
            "  keywords 关键词 - 查看关键词\n"
            "  help   帮助  - 本帮助\n\n"
            "工作原理:\n"
            "  群消息 → 前置关卡 → 小模型决策(silent/meme/text)\n"
            "  → 唤醒主模型 → 读空气拦截<NO_RESPONSE>\n"
            "  群历史由 livingmemory 提供，本插件只存群状态。"
        )
        yield event.plain_result(help_text)

    # ==================== Page API ====================

    async def _api_keywords(self):
        if request.method == "GET":
            return self._ok(self.keyword_mgr.to_dict())
        try:
            payload = await request.get_json(force=True, silent=True)
            if not isinstance(payload, dict):
                return self._error("请求体必须是 JSON 对象")
            updated = self.keyword_mgr.update(payload)
            self.gatekeeper.set_bot_names(updated.direct_names)
            return self._ok(updated.to_dict())
        except Exception as e:
            logger.warning(f"[proactive] 更新关键词失败: {e}")
            return self._error(str(e))

    async def _api_status(self):
        return self._ok(
            {
                "enabled": self.cfg.enable_proactive,
                "judge_provider_id": self.cfg.judge_provider_id,
                "strict_addressing": self.cfg.gatekeeper.strict_addressing,
                "states": self.state_mgr.get_all_status(),
            }
        )

    @staticmethod
    def _ok(data: Any = None) -> dict[str, Any]:
        return {"status": "ok", "data": data}

    @staticmethod
    def _error(message: str) -> dict[str, Any]:
        return {"status": "error", "message": str(message)}

    # ==================== 生命周期 ====================

    async def terminate(self):
        """插件卸载时：刷盘 + 停后台任务"""
        logger.info("[proactive] 插件正在停止...")
        try:
            await self.state_mgr.stop()
        except Exception as e:
            logger.error(f"[proactive] 停止异常: {e}")
        logger.info("[proactive] 插件已停止")
