"""
弗洛洛模拟生活插件 - AstrBot 插件主入口 v2.1.0
功能：
1. 每日日记自动生成（LLM驱动）
2. 变量库管理
3. 上下文注入（加权压缩对话历史 + 日记摘要）
4. LLM 工具：write_phrolova_diary / recall_diary
5. v3 当前生活状态注入：根据世界快照推导地点、活动、心情和私下想法
6. 群昵称管理：根据日程自动更新 bot 群昵称
"""

import os
import asyncio
import time
from datetime import datetime, timedelta

from astrbot.api.star import Context, Star, register
from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.provider import ProviderRequest
from astrbot.api import logger

from .var_libs import VarLibManager
from .diary_generator import DiaryGenerator
from .context_manager import ContextManager
from .schedule_manager import ScheduleManager
from .calendar_manager import CalendarManager
from .nickname_manager import NicknameManager
from .pages_api import register_all_api
from .life_core.system import LifeCoreSystem
from .life_core.proactivity_loop import ProactivityLoop
from .interesting_highlights import InterestingHighlightsManager
from .npc_soulmap import NPCSoulMapManager
from .plugin_settings import as_float, as_int, deep_merge, get_path, normalize_config


@register("phrolova_life_sim", "Phrolova", "弗洛洛的真实生活模拟与残响日记", "2.4.0")
class PhrolovaLifeSim(Star):
    """弗洛洛模拟生活插件"""

    def __init__(self, context: Context, config=None):
        super().__init__(context)
        self.config = config
        self.plugin_config = normalize_config(config)

        self.data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        os.makedirs(self.data_dir, exist_ok=True)

        self.var_libs = VarLibManager(self.data_dir)
        self.diary_generator = DiaryGenerator(
            self.var_libs,
            os.path.join(self.data_dir, "diary"),
            context,
        )
        self._diary_generation_lock = asyncio.Lock()
        self.context_manager = ContextManager(
            os.path.join(self.data_dir, "context"),
            self.diary_generator,
        )
        self.interesting_highlights = InterestingHighlightsManager(
            self.data_dir,
            context,
        )
        self.npc_soulmap = NPCSoulMapManager(self.data_dir)

        self.calendar_manager = CalendarManager(self.data_dir)
        self.schedule_manager = ScheduleManager(
            self.data_dir, calendar_manager=self.calendar_manager
        )

        # 群昵称管理只读日历/日记，不再依赖早期情绪链路。
        self.nickname_manager = NicknameManager(
            context,
            self.calendar_manager,
            self.diary_generator,
            self.data_dir,
        )
        self.nickname_manager.apply_config(self.plugin_config)

        # v3 闭合世界核心：聊天状态和日记事实的唯一主线。
        self.life_core = None
        try:
            self.life_core = LifeCoreSystem(
                os.path.join(self.data_dir, "world"),
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts"),
                context,
                calendar_manager=self.calendar_manager,
            )
            self.life_core.apply_runtime_config(self.plugin_config)
            self.life_core.ensure_defaults()
            if getattr(self.life_core, "npc_diary", None) is not None:
                self.life_core.npc_diary.diary_gen = self.diary_generator
            logger.info("弗洛洛 v3 世界核心初始化完成")
        except Exception as exc:
            logger.error(f"弗洛洛 v3 世界核心初始化失败，将跳过: {exc}", exc_info=True)

        # 思考时间模式
        self.thinking_mode = False
        self._last_thinking_report = None
        self.thinking_end_time = 0
        self._thinking_task = None

        # 主动回复（Task 5）
        self._casual_reply_sent_dates: set[str] = set()
        self._casual_reply_enabled = True
        # Pending proactive contexts keyed by session_id, consumed by the external proactive-message plugin.
        self._pending_proactive_by_group: dict[str, list[dict] | dict] = {}
        self._proactive_bridge_events: list[dict] = []
        # 记录每个群最近收到消息的时间，用于选择“最近活跃群”
        self._last_group_message_time: dict[str, float] = {}
        self._last_session_id: str = ""
        self.proactivity_loop = None
        # Maximum lifetime for queued proactive contexts, in seconds.
        self._proactive_context_ttl: int = 86400
        self._proactive_context_max_per_session: int = 8

        # 注册 AstrBot Pages API（如果支持）
        if hasattr(context, "register_web_api"):
            try:
                register_all_api(self, logger)
                logger.info("弗洛洛模拟生活插件 Pages API 已注册")
            except Exception as exc:
                logger.error(f"Pages API 注册失败: {exc}", exc_info=True)

        logger.info("弗洛洛模拟生活插件初始化完成")

    def config_value(self, path: str, default=None):
        return get_path(self.plugin_config, path, default)

    def get_runtime_config(self) -> dict:
        self.plugin_config = normalize_config(self.plugin_config)
        return self.plugin_config

    def update_runtime_config(self, patch: dict | None) -> dict:
        self.plugin_config = normalize_config(
            deep_merge(self.plugin_config, patch or {})
        )
        self._persist_plugin_config()
        if self.life_core:
            self.life_core.apply_runtime_config(self.plugin_config)
        if getattr(self, "proactivity_loop", None):
            self.proactivity_loop.interval_minutes = as_int(
                self.config_value("proactivity.interval_minutes", 30),
                30,
            )
        if hasattr(self, "nickname_manager"):
            self.nickname_manager.apply_config(self.plugin_config)
        return self.plugin_config

    def _persist_plugin_config(self) -> bool:
        if self.config is None:
            return False
        saved = False
        for key, value in self.plugin_config.items():
            try:
                self.config[key] = value
                saved = True
                continue
            except Exception:
                pass
            raw = getattr(self.config, "config", None)
            if isinstance(raw, dict):
                raw[key] = value
                saved = True
        if saved and hasattr(self.config, "save_config"):
            try:
                self.config.save_config()
            except Exception as exc:
                logger.warning(f"弗洛洛配置保存失败: {exc}")
        return saved

    # ==================== 生命周期 ====================

    async def on_startup(self):
        logger.info("弗洛洛模拟生活插件启动")
        if self.life_core:
            try:
                today = datetime.now().strftime("%Y-%m-%d")
                tick_days = as_int(self.config_value("startup.startup_tick_days", 2), 2)
                tick_days = max(0, min(7, tick_days))
                for offset in range(tick_days - 1, -1, -1):
                    date_arg = (datetime.now() - timedelta(days=offset)).strftime(
                        "%Y-%m-%d"
                    )
                    self.life_core.tick_and_simulate(date_arg)
                try:
                    provider = self.context.get_using_provider()
                    auto_result = await self.life_core.auto_llm_tick_if_enabled(
                        provider, today
                    )
                    if auto_result.get("ran"):
                        logger.info("弗洛洛 v3 自动 LLM 世界推进已完成")
                except Exception as exc:
                    logger.warning(f"弗洛洛 v3 自动 LLM 世界推进跳过: {exc}")
                if self.config_value("startup.sync_livingmemory_on_startup", True):
                    sync_limit = as_int(
                        self.config_value("startup.livingmemory_sync_limit", 20), 20
                    )
                    await self.life_core.sync_livingmemory(
                        limit=max(1, min(100, sync_limit))
                    )
                logger.info("弗洛洛 v3 世界核心已完成启动推进")
            except Exception as exc:
                logger.warning(f"弗洛洛 v3 世界启动推进失败: {exc}")

        if self.config_value("startup.generate_yesterday_diary_on_startup", True):
            yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
            existing = self.diary_generator.get_entry(yesterday)
            if not existing:
                await self._generate_diary_entry(yesterday)
                logger.info(f"已自动生成昨日日记: {yesterday}")

        # 自动定期存档
        try:
            auto_backup_days = as_int(
                self.config_value("backup.auto_backup_interval_days", 7), 7
            )
            if auto_backup_days > 0:
                backup_dir = os.path.join(self.data_dir, "world", "backups")
                existing = []
                if os.path.isdir(backup_dir):
                    for fn in sorted(os.listdir(backup_dir)):
                        if fn.endswith(".zip") and fn.startswith("auto_"):
                            existing.append(fn)
                if (
                    not existing
                    or self._days_since_backup(existing) >= auto_backup_days
                ):
                    if self.life_core:
                        result = self.life_core.create_backup(note="自动定期存档")
                        if result.get("ok"):
                            # Cleanup: keep only 10 auto backups
                            existing.append(os.path.basename(result.get("path", "")))
                            while len(existing) > 10:
                                old = os.path.join(backup_dir, existing.pop(0))
                                if os.path.exists(old):
                                    os.remove(old)
        except Exception:
            pass

    @filter.on_astrbot_loaded()
    async def on_loaded(self):
        """AstrBot 完全加载后：同步群昵称并启动主动性心跳。"""
        await self.nickname_manager.update_nickname()
        if self.life_core and self.config_value("proactivity.enable_heartbeat", True):
            self.proactivity_loop = ProactivityLoop(
                life_core=self.life_core,
                plugin=self,
                config_value_fn=self.config_value,
            )
            await self.proactivity_loop.start()
            logger.info("[phrolova] 主动性心跳循环已启动")

    @filter.on_plugin_unloaded()
    async def on_unloaded(self):
        loop = getattr(self, "proactivity_loop", None)
        if loop:
            await loop.stop()
            logger.info("[phrolova] 主动性心跳循环已停止")

    @filter.on_llm_request()
    async def on_llm_request(self, event: AstrMessageEvent, req: ProviderRequest):
        """每次 LLM 请求前注入可见性过滤后的世界事实表层。"""
        if not self.life_core or not self.config_value(
            "world_core.enable_current_state_injection", True
        ):
            return
        try:
            self._capture_npc_soulmap_from_event(event)

            message = str(getattr(event, "message_str", "") or "")
            role = self._resolve_visibility_role(event)
            block = self.life_core.build_context_surface(
                message=message,
                role=role,
                level=str(self.config_value("world_core.chat_context_level", "auto")),
            )
            current = self.life_core.current_state.get()
            tone = current.tone_guidance or "回复克制、准确。"
            if block:
                block += f"\n回复语气：{tone}"

            speaker = self._speaker_relationship_prompt(event)
            if speaker:
                block = f"{block}\n{speaker}" if block else speaker

            if block:
                req.prompt = (req.prompt or "") + "\n\n" + block
        except Exception as exc:
            logger.warning(f"状态注入失败 (LLM将继续但缺少上下文): {exc}")

    def _resolve_visibility_role(self, event: AstrMessageEvent) -> str:
        """Resolve visibility role for world facts injected into this request."""
        _, sender_ids = self._event_sender_identity(event)
        owner_ids = {
            str(item)
            for item in (self.config_value("visibility.owner_user_ids", []) or [])
            if str(item)
        }
        friend_ids = {
            str(item)
            for item in (self.config_value("visibility.friend_user_ids", []) or [])
            if str(item)
        }
        if owner_ids and any(sender_id in owner_ids for sender_id in sender_ids):
            return "owner"
        if friend_ids and any(sender_id in friend_ids for sender_id in sender_ids):
            return "friend"
        session_id = event.get_session_id() if hasattr(event, "get_session_id") else ""
        is_group = (
            bool(session_id)
            and isinstance(session_id, str)
            and ("GroupMessage" in session_id or "GuildMessage" in session_id)
        )
        default_path = (
            "visibility.default_group_role"
            if is_group
            else "visibility.default_private_role"
        )
        role = str(
            self.config_value(default_path, "group_member" if is_group else "owner")
        )
        if role not in {"owner", "friend", "group_member", "admin", "public"}:
            role = "group_member" if is_group else "owner"
        return role

    def _event_sender_identity(self, event: AstrMessageEvent) -> tuple[str, list[str]]:
        sender_name = ""
        sender_ids: list[str] = []
        try:
            if hasattr(event, "get_sender_name"):
                sender_name = str(event.get_sender_name() or "")
        except Exception:
            sender_name = ""

        for attr in ("get_sender_id", "get_user_id"):
            try:
                if hasattr(event, attr):
                    value = getattr(event, attr)()
                    if value is not None:
                        sender_ids.append(str(value))
            except Exception:
                pass
        for attr in ("sender_id", "user_id"):
            try:
                value = getattr(event, attr, None)
                if value is not None:
                    sender_ids.append(str(value))
            except Exception:
                pass
        return sender_name, list(dict.fromkeys(sender_ids))

    def _capture_npc_soulmap_from_event(self, event: AstrMessageEvent) -> None:
        if not self.config_value("npc_soulmap.enabled", True) or not self.config_value(
            "npc_soulmap.auto_capture_enabled", True
        ):
            return
        if not hasattr(self, "npc_soulmap") or not self.life_core:
            return
        message = str(getattr(event, "message_str", "") or "").strip()
        if not message:
            return
        sender_name, sender_ids = self._event_sender_identity(event)
        npc = self._resolve_speaker_npc(sender_name, sender_ids)
        if not npc:
            return
        try:
            min_score = as_float(self.config_value("npc_soulmap.min_score", 0.55), 0.55)
            max_items = as_int(
                self.config_value("npc_soulmap.max_items_per_npc", 24), 24
            )
            result = self.npc_soulmap.auto_capture(
                npc,
                message,
                min_score=max(0.0, min(1.0, min_score)),
                max_items=max(1, min(200, max_items)),
                source="chat",
            )
            if result.get("ok"):
                logger.info(
                    f"NPCSoulMap 已记录 {getattr(npc, 'name', '')}: {result.get('item_id')}"
                )
        except Exception as exc:
            logger.warning(f"NPCSoulMap 自动记录失败: {exc}")

    def _speaker_relationship_prompt(self, event: AstrMessageEvent) -> str:
        sender_name, sender_ids = self._event_sender_identity(event)

        # 优先从 life_core 动态匹配 NPC 档案
        npc = self._resolve_speaker_npc(sender_name, sender_ids)
        if npc:
            return self._format_npc_speaker_prompt(npc)

        # 兜底：当 life_core 不可用时仍保留泉的硬编码规则
        if sender_name == "泉" or "1249274500" in sender_ids:
            return (
                "[当前对话对象]\n"
                "正在和泉说话。泉是青梅竹马和重要朋友，id 是 1249274500。"
                "对泉可以更熟一点、更松一点，也可以轻轻接他的玩笑或提醒他别装没事；"
                "不要撒娇化，不要每句话都叫名字。"
            )
        return ""

    def _resolve_speaker_npc(self, sender_name: str, sender_ids: list[str]):
        """根据 sender_name / sender_ids 从 life_core 中匹配 NPC。"""
        if not self.life_core or not hasattr(self.life_core, "npcs"):
            return None
        try:
            npcs = self.life_core.npcs.npcs()
        except Exception:
            return None

        # 1. 优先按 user_id 精确匹配
        for npc in npcs:
            meta = npc.metadata or {}
            user_id = str(meta.get("user_id") or "")
            if user_id and user_id in sender_ids:
                return npc

        # 2. 按 address_names 或 name 匹配
        if sender_name:
            for npc in npcs:
                meta = npc.metadata or {}
                address_names = [str(n) for n in meta.get("address_names", [])]
                if sender_name in address_names or sender_name == npc.name:
                    return npc

        return None

    def _format_npc_speaker_prompt(self, npc) -> str:
        """根据 NPC 档案生成 [当前对话对象] 提示。"""
        meta = npc.metadata or {}
        user_id = meta.get("user_id", "")
        address_names = [str(n) for n in meta.get("address_names", []) if str(n)]
        default_name = address_names[0] if address_names else npc.name

        lines = [
            "[当前对话对象]",
            f"正在和 {default_name} 说话。",
        ]
        if user_id:
            lines.append(f"id 是 {user_id}。")
        lines.append(f"角色: {npc.role}。")

        # 关系亲密度提示
        if npc.relationship >= 0.7:
            rel_hint = "关系很亲近，可以更放松、更熟络地说话。"
        elif npc.relationship >= 0.4:
            rel_hint = "关系不错，可以自然交谈，保持礼貌但不用太拘谨。"
        elif npc.relationship >= 0.1:
            rel_hint = "关系一般，保持礼貌距离，不要太自来熟。"
        else:
            rel_hint = "关系较浅，语气保持客气、克制。"
        lines.append(rel_hint)

        # 称呼建议（越靠前越常用）
        if len(address_names) > 1:
            primary = address_names[0]
            advanced = "、".join(address_names[1:])
            lines.append(
                f"称呼建议：优先用「{primary}」；关系亲近或气氛轻松时才可用「{advanced}」。"
            )

        # 档案里的亲密度备注
        closeness = meta.get("closeness_note", "")
        if closeness:
            lines.append(closeness)

        if self.config_value("npc_soulmap.enabled", True) and hasattr(
            self, "npc_soulmap"
        ):
            try:
                prompt_limit = as_int(
                    self.config_value("npc_soulmap.prompt_limit", 6), 6
                )
                min_score = as_float(
                    self.config_value("npc_soulmap.min_score", 0.55), 0.55
                )
                soulmap_block = self.npc_soulmap.format_prompt_context(
                    npc.id,
                    limit=max(1, min(20, prompt_limit)),
                    min_score=max(0.0, min(1.0, min_score)),
                )
                if soulmap_block:
                    lines.append(soulmap_block)
            except Exception as exc:
                logger.warning(f"NPCSoulMap prompt 注入失败: {exc}")

        return "\n".join(lines)

    def _build_npc_name_map(self) -> dict[str, str]:
        """构建 NPC 官方名 -> 群聊常用称呼(address_names[0]) 的映射。"""
        if not self.life_core or not hasattr(self.life_core, "npcs"):
            return {}
        try:
            npcs = self.life_core.npcs.npcs()
        except Exception:
            return {}

        name_map: dict[str, str] = {}
        for npc in npcs:
            if not npc.name:
                continue
            meta = npc.metadata or {}
            address_names = [str(n) for n in meta.get("address_names", []) if str(n)]
            if address_names:
                name_map[npc.name] = address_names[0]
        return name_map

    def normalize_npc_names_in_text(self, text: str) -> str:
        """将文本中的 NPC 官方名替换为群聊常用称呼（仅限主要 NPC）。"""
        if not text:
            return text
        name_map = self._build_npc_name_map()
        if not name_map:
            return text
        # 按名字长度降序，避免短名误替换长名里的子串
        for canonical in sorted(name_map, key=len, reverse=True):
            text = text.replace(canonical, name_map[canonical])
        return text

    # ==================== LLM 工具 ====================

    @filter.llm_tool(name="write_phrolova_diary")
    async def write_phrolova_diary(self, event: AstrMessageEvent):
        """生成弗洛洛的昨日生活日记。每次启动或需要回顾生活时调用。返回日记全文。"""
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        entry = self.diary_generator.get_entry(yesterday)
        if entry:
            return entry

    @filter.llm_tool(name="recall_diary")
    async def recall_diary(self, event: AstrMessageEvent):
        """搜索弗洛洛的历史日记。调用此工具来回忆过去的生活经历。返回匹配的日记内容。"""
        message = event.message_str.strip() if hasattr(event, "message_str") else ""
        parts = message.split() if message else []

        if len(parts) >= 2 and self._is_date(parts[1]):
            entry = self.diary_generator.get_entry(parts[1])
            if entry:
                return f"[{entry.date}]\n{entry.content}"
            return f"没有找到{parts[1]}的日记"

        if len(parts) >= 2:
            keyword = " ".join(parts[1:])
        else:
            keyword = "弗洛洛"

        results = self.diary_generator.search_diary(keyword)
        if not results:
            return "没有任何日记记录"
        return "\n\n---\n\n".join(f"[{e.date}]\n{e.content[:300]}" for e in results[:3])

    def _is_date(self, s: str) -> bool:
        try:
            datetime.strptime(s, "%Y-%m-%d")
            return True
        except ValueError:
            return False

    # ==================== 消息处理 ====================

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        # 思考模式：静默，不回复
        if self.thinking_mode:
            return

        # 思考结束后的第一次对话：输出思考报告
        if self._last_thinking_report:
            report = self._last_thinking_report
            self._last_thinking_report = None
            yield event.plain_result(report)

        message_text = (
            event.message_str.strip() if hasattr(event, "message_str") else ""
        )
        user_name = (
            event.get_sender_name() if hasattr(event, "get_sender_name") else None
        )

        # 记录群聊最近活跃时间，用于日记后主动上下文选择目标群
        session_id = event.get_session_id() if hasattr(event, "get_session_id") else ""
        if session_id:
            self._last_session_id = session_id
        is_group_message = (
            bool(session_id)
            and isinstance(session_id, str)
            and ("GroupMessage" in session_id or "GuildMessage" in session_id)
        )
        if is_group_message:
            self._last_group_message_time[session_id] = time.time()

        self.context_manager.add_user_message(message_text, user_name=user_name)

        ctx = getattr(event, "session_context", None)
        if not isinstance(ctx, dict):
            try:
                event.session_context = {}
            except Exception:
                pass
            ctx = event.session_context

        if isinstance(ctx, dict):
            diary_summary = self._get_recent_diary_summary()
            if diary_summary:
                ctx["diary_context"] = diary_summary
                history = ctx.setdefault("history", [])
                replaced = False
                for i, msg in enumerate(history):
                    if (
                        isinstance(msg, dict)
                        and msg.get("role") == "system"
                        and "【近日生活】" in str(msg.get("content", ""))
                    ):
                        history[i] = {"role": "system", "content": diary_summary}
                        replaced = True
                        break
                if not replaced:
                    history.append({"role": "system", "content": diary_summary})

        result = await self._dispatch_command(message_text, event)
        if result:
            # 群聊 outgoing 消息中，把 NPC 官方名统一替换为常用称呼
            if is_group_message and isinstance(result, str):
                result = self.normalize_npc_names_in_text(result)
            yield event.plain_result(result)

    def _inject_diary_to_context(self, event: AstrMessageEvent):
        """立即把最近日记摘要注入当前 session_context，让 LLM 在本轮对话中就能看到"""
        summary = self._get_recent_diary_summary()
        if not summary:
            return
        ctx = getattr(event, "session_context", None)
        if not isinstance(ctx, dict):
            try:
                event.session_context = {}
            except Exception:
                return
            ctx = event.session_context
        if isinstance(ctx, dict):
            history = ctx.setdefault("history", [])
            for i, msg in enumerate(history):
                if (
                    isinstance(msg, dict)
                    and msg.get("role") == "system"
                    and "【近日生活】" in str(msg.get("content", ""))
                ):
                    history[i] = {"role": "system", "content": summary}
                    return
            history.append({"role": "system", "content": summary})

    def _get_recent_diary_summary(self):
        entries = self.diary_generator.get_recent_entries(2)
        if not entries:
            return ""
        parts = []
        for e in entries:
            c = e.content[:150] + "…" if len(e.content) > 150 else e.content
            parts.append(f"[{e.date}] {c}")
        return "【近日生活】\n" + "\n".join(parts)

    async def _dispatch_command(self, message: str, event: AstrMessageEvent):
        handlers = {
            "日记今天": self._cmd_diary_today,
            "日记昨天": self._cmd_diary_yesterday,
            "日记日期": self._cmd_diary_date,
            "日记批量": self._cmd_diary_batch,
            "日记读取": self._cmd_diary_read,
            "日记搜索": self._cmd_diary_search,
            "变量列表": self._cmd_var_list,
            "变量查看": self._cmd_var_show,
            "变量添加": self._cmd_var_add,
            "变量删除": self._cmd_var_remove,
            "变量编辑": self._cmd_var_edit,
            "变量搜索": self._cmd_var_search,
            "变量创建": self._cmd_var_create,
            "上下文查看": self._cmd_context_show,
            "上下文统计": self._cmd_context_stats,
            "上下文清理": self._cmd_context_clear,
            "上下文注入": self._cmd_context_inject,
            "添加人名": self._cmd_add_chat_person,
            "世界记忆同步": self._cmd_world_memory_sync,
            "世界日记生成": self._cmd_world_diary_generate,
            "世界日记上下文": self._cmd_world_diary_context,
            "世界规划日程": self._cmd_world_plan_calendar,
            "世界选择列表": self._cmd_world_choices,
            "世界选择": self._cmd_world_resolve_choice,
            "世界事件": self._cmd_world_events,
            "世界时间线": self._cmd_world_timeline,
            "时间线": self._cmd_world_timeline,
            "主动候选": self._cmd_world_proactive_candidates,
            "主动审计": self._cmd_world_proactive_audit,
            "Token统计": self._cmd_world_token_usage,
            "token统计": self._cmd_world_token_usage,
            "世界总结": self._cmd_world_summary,
            "世界维护": self._cmd_world_maintain,
            "世界健康": self._cmd_world_health,
            "世界备份": self._cmd_world_backup,
            "世界快照": self._cmd_world_snapshot,
            "世界自动LLM": self._cmd_world_auto_llm,
            "世界LLM推进": self._cmd_world_llm_tick,
            "世界推进": self._cmd_world_tick,
            "世界状态": self._cmd_world_status,
            "当前状态": self._cmd_world_current,
            "机会列表": self._cmd_world_opportunities,
            "机会接受": self._cmd_world_accept_opportunity,
            "机会放弃": self._cmd_world_decline_opportunity,
            "财富流水": self._cmd_world_ledger,
            "财富状态": self._cmd_world_economy,
            "日程生成": self._cmd_schedule_generate,
            "日程列表": self._cmd_schedule_list,
            "日程查看": self._cmd_schedule_view,
            "日程删除": self._cmd_schedule_delete,
            "日程模板": self._cmd_schedule_templates,
            "日历周": self._cmd_calendar_week,
            "日历": self._cmd_calendar,
            "事件添加": self._cmd_calendar_add,
            "事件删除": self._cmd_calendar_remove,
            "今日日程": self._cmd_calendar_today,
            "事件库": self._cmd_event_library,
            "事件详情": self._cmd_event_detail,
            "日程添加": self._cmd_event_generate,
            "目标放弃": self._cmd_goal_abandon,
            "思考时间": self._cmd_thinking_time,
            "弗洛洛帮助": self._cmd_help,
            # ── NPC分世界 新命令 ──
            "地图": self._cmd_npc_map,
            "地图格子": self._cmd_npc_cell,
            "添加建筑": self._cmd_npc_add_building,
            "重要NPC列表": self._cmd_npc_list,
            "添加重要NPC": self._cmd_npc_add,
            "NPC档案": self._cmd_npc_profile,
            "NPC日记": self._cmd_npc_diary_read,
            "NPC开关": self._cmd_npc_toggle,
            "注入联合大纲": self._cmd_npc_joint_outline,
            "注入大纲": self._cmd_npc_outline_today,
            "注入明日大纲": self._cmd_npc_outline_tomorrow,
            "查看大纲": self._cmd_npc_outline_view,
            "清除大纲": self._cmd_npc_outline_clear,
            "事件库": self._cmd_event_library,
            "活动库": self._cmd_activity_lib,
            "今天去找": self._cmd_npc_meet,
            # ── 用户参与 ──
            "建议": self._cmd_user_suggestion,
            "我建议": self._cmd_user_suggestion,
            "送": self._cmd_user_gift,
            "礼物": self._cmd_user_gift,
            "预设": self._cmd_preset,
            "世界读档": self._cmd_world_restore,
            "世界导出": self._cmd_world_export,
        }
        for prefix, handler in handlers.items():
            if message.startswith(prefix):
                return await handler(event)
        return None

    # ==================== 日记指令 ====================

    async def _generate_diary_entry(
        self, date: str, overwrite_world_snapshot: bool = False
    ):
        """Generate a diary from the v3 world context."""
        lock = getattr(self, "_diary_generation_lock", None)
        if lock is None:
            lock = asyncio.Lock()
            self._diary_generation_lock = lock
        if lock.locked():
            raise RuntimeError("日记正在生成中，请等待当前请求完成。")
        await lock.acquire()
        try:
            if not self.config_value("world_core.use_v3_diary_generation", True):
                logger.warning(
                    "world_core.use_v3_diary_generation=false 已被忽略；旧随机日记生成器已删除，继续使用 v3 世界日记生成。"
                )
            if self.life_core:
                try:
                    self.life_core.tick_and_simulate(
                        date,
                        force_simulation=overwrite_world_snapshot,
                    )
                    snapshot = self.life_core.simulator.run(
                        date,
                        force=overwrite_world_snapshot,
                    )
                    prompt = self.life_core.prompts.build_diary_prompt(
                        snapshot,
                        weather_block=self.life_core.weather.context_block(date),
                        season_block=self.life_core.seasons.context_block(date),
                        calendar_block=self.life_core.calendar.context_block(date),
                        bgm_block=getattr(
                            self.life_core.music, "context_block", lambda d: ""
                        )(date),
                        consumption_block=(
                            self.life_core.economy.consumption_summary(date) or {}
                        ).get("text", "")
                        if hasattr(self.life_core.economy, "consumption_summary")
                        else "",
                    )
                    entry = await self.diary_generator.generate_diary_from_prompt(
                        date=date,
                        prompt=prompt,
                        metadata={
                            "world_balance": snapshot.world_state.balance,
                            "world_security": snapshot.world_state.financial_security,
                            "world_mood": snapshot.mood_state.base_mood,
                            "world_snapshot": f"data/world/daily_snapshots/{date}.json",
                        },
                    )
                    highlights = await self._generate_interesting_highlights_for_entry(
                        entry,
                        date,
                        snapshot,
                    )
                    self._record_world_diary_written(date, entry)
                    await self._maybe_update_nickname_after_diary(date)
                    await self._maybe_send_casual_reply(entry, date, highlights)
                    sync_limit = as_int(
                        self.config_value("startup.livingmemory_sync_limit", 20), 20
                    )
                    if sync_limit > 0:
                        try:
                            await self.life_core.sync_livingmemory(
                                limit=max(1, min(100, sync_limit))
                            )
                        except Exception as exc:
                            logger.warning(
                                f"[phrolova] 日记生成后 LivingMemory 同步失败: {exc}",
                                exc_info=True,
                            )
                    return entry
                except Exception as exc:
                    logger.warning(f"v3 世界日记生成失败: {exc}", exc_info=True)
                    raise RuntimeError(f"v3 世界日记生成失败：{exc}") from exc
            raise RuntimeError("v3 世界核心不可用，已禁止使用旧随机日记生成器。")
        finally:
            lock.release()

    def _record_world_diary_written(self, date: str, entry) -> None:
        if not self.life_core or entry is None:
            return
        try:
            content = str(getattr(entry, "content", "") or "")
            self.life_core.record_diary_written(date, content)
            prompt_estimate = (
                getattr(entry, "metadata", {}) if hasattr(entry, "metadata") else {}
            )
            self.life_core.token_budget.record(
                task="diary_generation",
                provider_id="astrbot_provider",
                prompt=str(prompt_estimate)[:4000],
                completion=content,
                success=True,
            )
        except Exception as exc:
            logger.warning(f"[phrolova] 日记世界事件记录失败: {exc}")

    async def _maybe_update_nickname_after_diary(self, date: str):
        if not self.config_value("nickname.enabled", True):
            return
        manager = getattr(self, "nickname_manager", None)
        if manager is None or not hasattr(manager, "update_nickname"):
            return
        try:
            result = await manager.update_nickname()
            if result and not result.get("ok"):
                logger.warning(
                    f"[nickname] 日记生成后更新群名片失败: {result.get('message') or result.get('error')}"
                )
        except Exception as exc:
            logger.warning(f"[nickname] 日记生成后更新群名片异常: {exc}")

    # ── 主动回复（Task 5） ──

    async def _generate_interesting_highlights_for_entry(
        self,
        entry,
        date: str,
        snapshot=None,
    ) -> dict | None:
        if not self.config_value("automation.interesting_highlights_enabled", True):
            return None
        manager = getattr(self, "interesting_highlights", None)
        if manager is None:
            return None
        try:
            threshold = float(
                self.config_value("automation.interesting_highlights_min_score", 0.62)
            )
        except (TypeError, ValueError):
            threshold = 0.62
        max_items = as_int(
            self.config_value("automation.interesting_highlights_max_items", 5),
            5,
        )
        try:
            return await manager.generate(
                date=date,
                diary_content=getattr(entry, "content", "") or "",
                snapshot=snapshot,
                threshold=threshold,
                max_items=max_items,
            )
        except Exception as exc:
            logger.warning(f"[phrolova] 日记高亮生成失败: {exc}", exc_info=True)
            return None

    def _highlight_passes_threshold(self, highlights: dict | None) -> bool:
        if not isinstance(highlights, dict):
            return False
        try:
            threshold = float(
                self.config_value("automation.interesting_highlights_min_score", 0.62)
            )
        except (TypeError, ValueError):
            threshold = 0.62
        try:
            score = float(highlights.get("score", 0) or 0)
        except (TypeError, ValueError):
            score = 0.0
        items = highlights.get("highlights") or []
        return bool(
            highlights.get("pass_threshold", score >= threshold)
            and score >= threshold
            and isinstance(items, list)
            and len(items) > 0
        )

    async def _maybe_send_casual_reply(
        self,
        entry,
        date: str,
        highlights: dict | None = None,
    ) -> None:
        """日记生成后，条件满足时将主动上下文入队，等待外部插件调度发送。"""
        if not self._casual_reply_enabled:
            return
        if not self.config_value("automation.send_casual_reply_after_diary", True):
            return
        if date in self._casual_reply_sent_dates:
            return
        hour = datetime.now().hour
        if hour < 8 or hour >= 23:
            return
        if not entry or not entry.content:
            return
        if self.config_value("automation.interesting_highlights_enabled", True):
            if highlights is None:
                manager = getattr(self, "interesting_highlights", None)
                if manager is not None:
                    highlights = manager.get(date)
            if not self._highlight_passes_threshold(highlights):
                score = (
                    highlights.get("score", 0) if isinstance(highlights, dict) else 0
                )
                logger.info(
                    f"[phrolova] 日记高亮评分不足，跳过主动上下文入队: {date} score={score}"
                )
                return
        excerpt = self._extract_diary_interesting_excerpt(entry.content)
        if not excerpt:
            return
        target_session_id = self._recent_groups(max_age=3600)
        if not target_session_id:
            logger.info("[phrolova] 无最近活跃群，跳过主动上下文入队")
            return
        queued = self.queue_pending_proactive_context(
            target_session_id,
            {
                "diary_excerpt": excerpt,
                "diary_date": date,
                "interesting_highlights": highlights
                if isinstance(highlights, dict)
                else None,
                "created_at": time.time(),
                "source": "diary_highlight",
            },
        )
        if not queued.get("queued"):
            logger.info(
                f"[phrolova] 主动上下文入队失败: {queued.get('reason', '')} "
                f"(diary {date})"
            )
            return
        self._casual_reply_sent_dates.add(date)
        logger.info(
            f"[phrolova] 主动上下文已入队: {target_session_id[:40]}... (diary {date})"
        )

    def queue_pending_proactive_context(
        self,
        session_id: str,
        item: dict,
        *,
        replace: bool = False,
    ) -> dict:
        """Queue one proactive context without overwriting other producers."""
        session_id = str(session_id or "").strip()
        if not session_id:
            self._record_proactive_bridge_event(
                "queue_rejected", "", {"reason": "empty_session_id"}
            )
            return {"queued": False, "reason": "empty_session_id"}
        if not isinstance(item, dict):
            self._record_proactive_bridge_event(
                "queue_rejected", session_id, {"reason": "invalid_item"}
            )
            return {"queued": False, "reason": "invalid_item"}

        now = time.time()
        item = dict(item)
        item.setdefault("created_at", now)
        item.setdefault("source", "")
        item.setdefault("priority", self._proactive_context_priority(item))
        item["_queue_key"] = self._proactive_context_key(item)

        queue = self._normalize_proactive_context_queue(session_id, now=now)
        existing_index = next(
            (
                index
                for index, queued_item in enumerate(queue)
                if queued_item.get("_queue_key") == item["_queue_key"]
            ),
            None,
        )
        if existing_index is not None:
            if not replace:
                self._record_proactive_bridge_event(
                    "queue_duplicate",
                    session_id,
                    {
                        "source": item.get("source", ""),
                        "queue_key": item.get("_queue_key", ""),
                        "queue_count": len(queue),
                    },
                )
                return {
                    "queued": True,
                    "duplicate": True,
                    "reason": "already_pending",
                    "queue_count": len(queue),
                }
            queue[existing_index] = item
        else:
            queue.append(item)

        queue.sort(
            key=lambda queued_item: (
                -float(queued_item.get("priority", 0) or 0),
                float(queued_item.get("created_at", now) or now),
            )
        )
        dropped = None
        max_items = max(1, int(self._proactive_context_max_per_session or 1))
        if len(queue) > max_items:
            dropped = queue.pop()

        self._pending_proactive_by_group[session_id] = queue
        result = {"queued": True, "queue_count": len(queue)}
        if dropped:
            result["dropped_source"] = dropped.get("source", "")
        self._record_proactive_bridge_event(
            "queued",
            session_id,
            {
                "source": item.get("source", ""),
                "queue_key": item.get("_queue_key", ""),
                "queue_count": len(queue),
                "dropped_source": result.get("dropped_source", ""),
            },
        )
        return result

    def pending_proactive_context_count(self) -> int:
        """Return the number of live queued contexts across all sessions."""
        now = time.time()
        total = 0
        for session_id in list(self._pending_proactive_by_group):
            total += len(self._normalize_proactive_context_queue(session_id, now=now))
        return total

    def proactive_context_diagnostics(self, limit: int = 40) -> dict:
        """Return queue diagnostics for the external proactive-message bridge.

        Args:
            limit: Maximum number of recent bridge events to include.

        Returns:
            Diagnostic payload containing live queue snapshots and recent events.
        """
        now = time.time()
        sessions = []
        total = 0
        for session_id in list(self._pending_proactive_by_group):
            queue = self._normalize_proactive_context_queue(session_id, now=now)
            if not queue:
                continue
            total += len(queue)
            sessions.append(
                {
                    "session_id": session_id,
                    "count": len(queue),
                    "items": [
                        {
                            "source": item.get("source", ""),
                            "queue_key": item.get("_queue_key", ""),
                            "priority": item.get("priority", 0),
                            "created_at": item.get("created_at", 0),
                            "age_seconds": max(
                                0, int(now - float(item.get("created_at", now) or now))
                            ),
                            "diary_date": item.get("diary_date", "")
                            or item.get("date", ""),
                            "has_excerpt": bool(item.get("diary_excerpt")),
                            "has_notification": isinstance(
                                item.get("notification"), dict
                            ),
                            "has_candidate": isinstance(item.get("candidate"), dict),
                        }
                        for item in queue
                    ],
                }
            )
        sessions.sort(key=lambda item: item["session_id"])
        limit = max(1, min(int(limit or 40), 200))
        return {
            "ok": True,
            "plugin_loaded": True,
            "queue_total": total,
            "ttl_seconds": self._proactive_context_ttl,
            "max_per_session": self._proactive_context_max_per_session,
            "sessions": sessions,
            "recent_events": self._proactive_bridge_events[-limit:][::-1],
        }

    def _record_proactive_bridge_event(
        self, stage: str, session_id: str, details: dict | None = None
    ) -> None:
        """Append a compact proactive bridge event for console diagnostics.

        Args:
            stage: Human-readable stage name.
            session_id: Target AstrBot session id.
            details: Optional structured metadata for this stage.
        """
        event = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "stage": str(stage or "unknown"),
            "session_id": str(session_id or ""),
            "details": details or {},
        }
        self._proactive_bridge_events.append(event)
        if len(self._proactive_bridge_events) > 200:
            self._proactive_bridge_events = self._proactive_bridge_events[-200:]

    def _normalize_proactive_context_queue(
        self, session_id: str, *, now: float | None = None
    ) -> list[dict]:
        now = now or time.time()
        raw = self._pending_proactive_by_group.get(session_id)
        if not raw:
            self._pending_proactive_by_group.pop(session_id, None)
            return []
        if isinstance(raw, list):
            queue = [dict(item) for item in raw if isinstance(item, dict)]
        elif isinstance(raw, dict):
            queue = [dict(raw)]
        else:
            queue = []

        live: list[dict] = []
        seen: set[str] = set()
        for item in queue:
            created_at = float(item.get("created_at", 0) or 0)
            if created_at and now - created_at > self._proactive_context_ttl:
                continue
            item.setdefault("priority", self._proactive_context_priority(item))
            key = str(item.get("_queue_key") or self._proactive_context_key(item))
            item["_queue_key"] = key
            if key in seen:
                continue
            seen.add(key)
            live.append(item)

        live.sort(
            key=lambda item: (
                -float(item.get("priority", 0) or 0),
                float(item.get("created_at", now) or now),
            )
        )
        if live:
            self._pending_proactive_by_group[session_id] = live
        else:
            self._pending_proactive_by_group.pop(session_id, None)
        return live

    def _proactive_context_priority(self, item: dict) -> int:
        source = str(item.get("source") or "")
        priorities = {
            "diary_highlight": 100,
            "notification_bridge": 85,
            "proactive_candidate": 75,
            "proactivity_loop": 40,
            "daily_share": 40,
        }
        return priorities.get(source, 50)

    def _proactive_context_key(self, item: dict) -> str:
        source = str(item.get("source") or "unknown")
        candidate = item.get("candidate")
        notification = item.get("notification")
        if isinstance(candidate, dict) and candidate.get("id"):
            return f"{source}:candidate:{candidate.get('id')}"
        if isinstance(notification, dict) and notification.get("id"):
            return f"{source}:notification:{notification.get('id')}"
        for field in ("diary_date", "date"):
            if item.get(field):
                return f"{source}:{field}:{item.get(field)}"
        return f"{source}:created:{item.get('created_at', '')}"

    def _recent_groups(self, max_age: int = 3600) -> str | None:
        """获取最近活跃的群 session_id（支持 GroupMessage / GuildMessage）。"""
        try:
            sessions = []
            if hasattr(self, "context") and hasattr(self.context, "get_all_sessions"):
                sessions = self.context.get_all_sessions() or []
            group_sessions = [
                s
                for s in sessions
                if isinstance(s, str) and ("GroupMessage" in s or "GuildMessage" in s)
            ]
            if not group_sessions:
                return None
            now = time.time()
            recent = [
                s
                for s in group_sessions
                if now - self._last_group_message_time.get(s, 0) <= max_age
            ]
            if not recent:
                recent = group_sessions[:1]
            recent.sort(
                key=lambda s: self._last_group_message_time.get(s, 0), reverse=True
            )
            return recent[0] if recent else None
        except Exception:
            return None

    def _extract_diary_interesting_excerpt(
        self, diary_content: str, max_chars: int = 300
    ) -> str:
        """从日记中提取一段'有趣的'内容摘要。

        Phase 1 实现：取日记前 max_chars 字符并清理空白。
        后续可替换为 LLM 摘要 / 关键词定位 / 随机段落等更复杂的策略。
        """
        if not diary_content:
            return ""
        cleaned = " ".join(diary_content.split())
        return cleaned[:max_chars]

    def has_pending_proactive(self, session_id: str) -> bool:
        """外部插件查询：指定 session 是否有等待消费的主动上下文。"""
        return bool(self._normalize_proactive_context_queue(str(session_id or "")))

    def consume_pending_proactive_context(self, session_id: str) -> dict | None:
        """外部插件消费：返回并移除指定 session 的主动上下文。

        返回 dict: {"diary_excerpt": str, "diary_date": str,
        "interesting_highlights": dict | None, "name_map": dict}
        无内容或已过期时返回 None。
        """
        session_id = str(session_id or "")
        queue = self._normalize_proactive_context_queue(session_id)
        if not queue:
            self._record_proactive_bridge_event(
                "consume_empty", session_id, {"reason": "no_live_items"}
            )
            return None
        item = queue.pop(0)
        if queue:
            self._pending_proactive_by_group[session_id] = queue
        else:
            self._pending_proactive_by_group.pop(session_id, None)
        if time.time() - item.get("created_at", 0) > self._proactive_context_ttl:
            self._record_proactive_bridge_event(
                "consume_expired",
                session_id,
                {
                    "source": item.get("source", ""),
                    "queue_key": item.get("_queue_key", ""),
                },
            )
            return None
        self._record_proactive_bridge_event(
            "consumed",
            session_id,
            {
                "source": item.get("source", ""),
                "queue_key": item.get("_queue_key", ""),
                "remaining": len(queue),
            },
        )
        return {
            "diary_excerpt": item.get("diary_excerpt", ""),
            "diary_date": item.get("diary_date", ""),
            "interesting_highlights": item.get("interesting_highlights"),
            "name_map": self._build_npc_name_map(),
            "source": item.get("source", ""),
            "notification": item.get("notification"),
            "candidate": item.get("candidate"),
            "world_event_ids": item.get("world_event_ids", []),
            "review": item.get("review"),
        }

    def build_npc_name_map(self) -> dict[str, str]:
        return self._build_npc_name_map()

    def _diary_mood_injection(self) -> str:
        today = datetime.now().strftime("%Y-%m-%d")
        entry = self.diary_generator.get_entry(today)
        if not entry or not entry.content:
            return ""
        return "你刚写完今天的日记。现在心情是写完后那种状态——不是复述日记内容，而是日记留在嘴边的一点余味。"

    @filter.command("主动回复")
    async def _cmd_casual_reply(self, event: AstrMessageEvent):
        """开启/关闭日记后的主动上下文入队（由外部主动消息插件调度发送）。"""
        text = event.message_str.strip()
        if "开" in text or "on" in text.lower():
            self._casual_reply_enabled = True
            self.plugin_config.setdefault("automation", {})[
                "send_casual_reply_after_diary"
            ] = True
            self._persist_plugin_config()
            yield event.plain_result(
                "✅ 主动回复已开启（日记生成后会将上下文入队，等待外部插件调度）"
            )
        elif "关" in text or "off" in text.lower():
            self._casual_reply_enabled = False
            self.plugin_config.setdefault("automation", {})[
                "send_casual_reply_after_diary"
            ] = False
            self._persist_plugin_config()
            yield event.plain_result("❌ 主动回复已关闭")
        else:
            queue_count = self.pending_proactive_context_count()
            yield event.plain_result(
                f"主动回复当前: {'开启' if self._casual_reply_enabled else '关闭'}\n"
                f"今日已入队: {len(self._casual_reply_sent_dates)} 条\n"
                f"待消费队列: {queue_count} 条\n"
                "用法: 主动回复 开/关"
            )

    async def _cmd_diary_today(self, event: AstrMessageEvent):
        today = datetime.now().strftime("%Y-%m-%d")
        entry = self.diary_generator.get_entry(today)
        if entry:
            self._inject_diary_to_context(event)
            return f"今天的日记:\n\n{entry.content}"
        entry = await self._generate_diary_entry(today)
        self._inject_diary_to_context(event)
        return f"已生成今天的日记:\n\n{entry.content}"

    async def _cmd_diary_yesterday(self, event: AstrMessageEvent):
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        entry = self.diary_generator.get_entry(yesterday)
        if entry:
            self._inject_diary_to_context(event)
            return f"昨天的日记:\n\n{entry.content}"
        entry = await self._generate_diary_entry(yesterday)
        self._inject_diary_to_context(event)
        return f"已生成昨天的日记:\n\n{entry.content}"

    async def _cmd_diary_date(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        if len(parts) < 2:
            return "请指定日期，格式: 日记日期 2024-01-01"
        date_str = parts[1]
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return "日期格式错误，请使用 YYYY-MM-DD"
        entry = self.diary_generator.get_entry(date_str)
        if entry:
            self._inject_diary_to_context(event)
            return f"{date_str}的日记:\n\n{entry.content}"
        entry = await self._generate_diary_entry(date_str)
        self._inject_diary_to_context(event)
        return f"已生成{date_str}的日记:\n\n{entry.content}"

    async def _cmd_diary_batch(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        if len(parts) < 2:
            return "请指定天数，格式: 日记批量 30"
        try:
            days = int(parts[1])
        except ValueError:
            return "天数必须是数字"
        if days > 365:
            return "最多生成365天的日记"
        if days < 1:
            return "天数必须大于0"
        entries = []
        start = datetime.now() - timedelta(days=days)
        for i in range(days):
            date_arg = (start + timedelta(days=i)).strftime("%Y-%m-%d")
            entries.append(await self._generate_diary_entry(date_arg))
        return (
            f"已批量生成{len(entries)}天日记，{entries[0].date} 到 {entries[-1].date}"
        )

    async def _cmd_diary_read(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        if len(parts) < 2:
            entries = self.diary_generator.get_recent_entries(3)
            if not entries:
                return "还没有任何日记"
            r = "\n\n---\n\n".join(f"[{e.date}]\n{e.content}" for e in entries)
            return f"最近日记:\n\n{r}"
        entry = self.diary_generator.get_entry(parts[1])
        if not entry:
            return f"没有找到{parts[1]}的日记"
        return f"[{entry.date}]\n{entry.content}"

    async def _cmd_diary_search(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split(maxsplit=1)
        if len(parts) < 2:
            return "格式: 日记搜索 关键词"
        results = self.diary_generator.search_diary(parts[1])
        if not results:
            return f"没有找到包含「{parts[1]}」的日记"
        r = "\n\n---\n\n".join(
            f"[{e.date}]\n{e.content[:150]}…"
            if len(e.content) > 150
            else f"[{e.date}]\n{e.content}"
            for e in results[:5]
        )
        return f"找到{len(results)}条，显示前5条:\n\n{r}"

    # ==================== 变量库指令 ====================

    async def _cmd_var_list(self, event: AstrMessageEvent):
        libs = self.var_libs.list_libs()
        if not libs:
            return "没有任何变量库"
        r = "变量库列表:\n"
        for name, count in libs.items():
            r += f"  {name}: {count}条\n"
        return r

    async def _cmd_var_show(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        if len(parts) < 2:
            return "格式: 变量查看 库名 [页码]"
        lib = self.var_libs.get_lib(parts[1])
        if not lib:
            return f"变量库「{parts[1]}」不存在"
        items = lib.list_all()
        if not items:
            return f"变量库「{parts[1]}」为空"
        page = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 1
        ps = 20
        start = (page - 1) * ps
        display = items[start : start + ps]
        r = f"变量库「{parts[1]}」(共{len(items)}条，第{page}页):\n"
        for i, item in enumerate(display, start=start):
            r += f"  [{i}] {item.get('value', '')}"
            if item.get("desc"):
                r += f" - {item['desc']}"
            r += "\n"
        total = (len(items) + ps - 1) // ps
        r += f"\n共{total}页"
        return r

    async def _cmd_var_add(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split(maxsplit=2)
        if len(parts) < 3:
            return "格式: 变量添加 库名 值|描述"
        content = parts[2]
        v, d = (content.split("|", 1) + [""])[:2]
        lib = self.var_libs.get_lib(parts[1]) or self.var_libs.create_lib(parts[1])
        idx = lib.add({"value": v.strip(), "desc": d.strip()})
        return f"已添加「{parts[1]}」[{idx}]: {v.strip()}"

    async def _cmd_var_remove(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        if len(parts) < 3:
            return "格式: 变量删除 库名 索引"
        lib = self.var_libs.get_lib(parts[1])
        if not lib:
            return f"变量库「{parts[1]}」不存在"
        try:
            idx = int(parts[2])
        except ValueError:
            return "索引必须是数字"
        item = lib.get(idx)
        if not item:
            return f"索引{idx}不存在"
        return (
            f"已删除[{idx}]: {item.get('value', '')}" if lib.remove(idx) else "删除失败"
        )

    async def _cmd_var_edit(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split(maxsplit=3)
        if len(parts) < 4:
            return "格式: 变量编辑 库名 索引 值|描述"
        lib = self.var_libs.get_lib(parts[1])
        if not lib:
            return f"变量库「{parts[1]}」不存在"
        try:
            idx = int(parts[2])
        except ValueError:
            return "索引必须是数字"
        v, d = (parts[3].split("|", 1) + [""])[:2]
        item = {"value": v.strip(), "desc": d.strip()}
        return (
            f"已编辑[{idx}]: {v.strip()}" if lib.edit(idx, item) else f"索引{idx}不存在"
        )

    async def _cmd_var_search(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split(maxsplit=2)
        if len(parts) < 3:
            return "格式: 变量搜索 库名 关键词"
        lib = self.var_libs.get_lib(parts[1])
        if not lib:
            return f"变量库「{parts[1]}」不存在"
        results = lib.search(parts[2])
        if not results:
            return f"没有找到包含「{parts[2]}」的项"
        r = f"搜索结果:\n"
        for item in results[:20]:
            r += f"  {item.get('value', '')}"
            if item.get("desc"):
                r += f" - {item['desc']}"
            r += "\n"
        return r

    async def _cmd_var_create(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        if len(parts) < 2:
            return "格式: 变量创建 库名"
        if self.var_libs.get_lib(parts[1]):
            return f"变量库「{parts[1]}」已存在"
        self.var_libs.create_lib(parts[1])
        return f"已创建变量库「{parts[1]}」"

    # ==================== 上下文指令 ====================

    async def _cmd_context_show(self, event: AstrMessageEvent):
        ctx = self.context_manager.build_injection_context()
        if not ctx:
            return "当前没有任何上下文"
        return f"当前上下文:\n\n{ctx[:500]}"

    async def _cmd_context_stats(self, event: AstrMessageEvent):
        s = self.context_manager.get_stats()
        return (
            f"上下文统计:\n"
            f"  对话总数: {s['total_conversations']}\n"
            f"  最近层: {s['recent_tier']}条\n"
            f"  中间层: {s['medium_tier']}条\n"
            f"  远期层: {s['old_tier']}条\n"
            f"  日记: {s['diary_count']}篇"
        )

    async def _cmd_context_clear(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        keep = 30
        if len(parts) >= 2 and parts[1].isdigit():
            keep = int(parts[1])
        self.context_manager.clear_old_conversations(keep_days=keep)
        return f"已清理{keep}天前的对话记录"

    async def _cmd_context_inject(self, event: AstrMessageEvent):
        p = self.context_manager.get_injection_prompt()
        return f"注入的上下文:\n\n{p[:800]}" if p else "无注入内容"

    # ==================== 其他 ====================

    async def _cmd_add_chat_person(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split(maxsplit=1)
        if len(parts) < 2:
            return "格式: 添加人名 名字|描述"
        v, d = (parts[1].split("|", 1) + [""])[:2]
        lib = self.var_libs.get_lib("names")
        if lib:
            lib.add({"value": v.strip(), "type": "chat_person", "desc": d.strip()})
            return f"已添加人名「{v.strip()}」"
        return "人名变量库不存在"

    # ==================== v3 世界核心指令 ====================

    def _life_core_ready(self) -> bool:
        return self.life_core is not None

    async def _cmd_world_status(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        state = self.life_core.economy.load_state()
        band = self.life_core.economy.wealth_band(state.balance)
        goals = self.life_core.goals.focus_goals(state, limit=3)
        opps = self.life_core.opportunities.ranked_for_state(state, limit=3)
        cons = self.life_core.consequences.active()[:3]
        lines = [
            "弗洛洛 v3 世界状态:",
            f"  日期: {state.current_date or '未记录'} | last_tick: {state.last_world_tick or '无'}",
            f"  余额: {state.balance:.0f} 元 ({band})",
            f"  安全感: {state.financial_security:.2f} | 消费温度: {state.spending_temperature:.2f} | 工作压力: {state.work_pressure:.2f}",
            f"  工作疲劳: {state.work_fatigue:.2f} | 自由需求: {state.autonomy_need:.2f} | 声誉: {state.reputation:.2f}",
        ]
        if goals:
            lines.append(
                "  目标: " + "；".join(f"{g.name}({g.price:.0f})" for g in goals)
            )
        if opps:
            lines.append("  机会: " + "；".join(o.title for o in opps))
        if cons:
            lines.append("  余韵: " + "；".join(c.text for c in cons))
        return "\n".join(lines)

    async def _cmd_world_current(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        date_arg = None
        time_arg = None
        for arg in parts[1:]:
            if len(arg) == 10 and arg.count("-") == 2:
                date_arg = arg
            elif ":" in arg:
                time_arg = arg
        current = self.life_core.current_state.get(date=date_arg, time_str=time_arg)
        lines = [
            f"{current.now}",
            f"地点: {current.location}",
            f"正在做: {current.activity}",
            f"公开状态: {current.public_status}",
            f"心情: {current.mood_state.base_mood} / 表面 {current.mood_state.surface_mood}",
            f"隐藏情绪: {current.mood_state.hidden_mood or '无明显'}",
            f"情绪惯性: {(current.affect_context or {}).get('summary', '无明显')}",
            f"精力: {current.energy:.2f} | 经济压力: {current.financial_pressure:.2f} | 工作疲劳: {current.work_fatigue:.2f}",
            f"语气: {current.tone_guidance}",
            f"私下想法: {current.private_thought}",
        ]
        if current.active_goals:
            lines.append(
                "目标: " + "；".join(g.get("name", "") for g in current.active_goals)
            )
        if current.active_opportunities:
            lines.append(
                "机会: "
                + "；".join(o.get("title", "") for o in current.active_opportunities)
            )
        return "\n".join(lines)

    async def _cmd_world_events(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        date_arg = ""
        source = ""
        role = self._resolve_visibility_role(event)
        min_importance = None
        for part in parts[1:]:
            if self._is_date(part):
                date_arg = part
            elif part.startswith("source="):
                source = part.split("=", 1)[1].strip()
            elif part.startswith("role="):
                role = part.split("=", 1)[1].strip()
            elif part.startswith("min="):
                try:
                    min_importance = float(part.split("=", 1)[1])
                except ValueError:
                    min_importance = None
        rows = self.life_core.world_events.list_events(
            date=date_arg,
            source=source,
            min_importance=min_importance,
            role=role,
            limit=12,
        )
        if not rows:
            return "暂无可见世界事件"
        title = f"世界事件 {date_arg or '最近'} ({role})"
        lines = [title + ":"]
        for row in rows[:12]:
            lines.append(
                f"  {row.get('date', '')} {row.get('time', '')} [{row.get('source', '')}] "
                f"{row.get('title', '')} / {row.get('sensitivity', '')}"
            )
            summary = " ".join(str(row.get("summary", "")).split())
            if summary:
                lines.append(f"    {summary[:160]}")
        return "\n".join(lines)

    async def _cmd_world_timeline(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        message = event.message_str.strip()
        parts = message.split(maxsplit=2)
        role = self._resolve_visibility_role(event)
        date_arg = ""
        query = message
        if len(parts) >= 2 and self._is_date(parts[1]):
            date_arg = parts[1]
            query = parts[2] if len(parts) >= 3 else ""
        rows = self.life_core.self_timeline.query(
            query,
            date=date_arg,
            role=role,
            limit=12,
        )
        if not rows:
            return "没有检索到可见时间线证据；不要硬编，先推进世界或生成日记。"
        lines = [f"时间线 {date_arg or '自动匹配'} ({role}):"]
        for row in rows[:12]:
            when = " ".join(
                part
                for part in (row.get("date", ""), row.get("start_time", ""))
                if part
            )
            lines.append(
                f"  {when or '-'} [{row.get('source', '')}] {row.get('title', '')}"
            )
            summary = " ".join(str(row.get("summary", "")).split())
            if summary:
                lines.append(f"    {summary[:160]}")
        return "\n".join(lines)

    async def _cmd_world_proactive_candidates(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        status = parts[1] if len(parts) >= 2 else ""
        if status in {"全部", "all"}:
            status = ""
            include_inactive = True
        else:
            include_inactive = False
        rows = self.life_core.proactive_candidates.list(
            status=status,
            limit=12,
            include_inactive=include_inactive,
        )
        if not rows:
            return "暂无主动候选"
        lines = ["主动候选:"]
        for row in rows[:12]:
            review = (
                row.get("review", {}) if isinstance(row.get("review"), dict) else {}
            )
            lines.append(
                f"  [{row.get('id', '')[:8]}] {row.get('status', '')} "
                f"{row.get('title', '')} score={review.get('local_score', '-')}"
            )
            seed = " ".join(str(row.get("message_seed", "")).split())
            if seed:
                lines.append(f"    {seed[:160]}")
        return "\n".join(lines)

    async def _cmd_world_proactive_audit(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        rows = self.life_core.proactive_audit.recent(12)
        if not rows:
            return "暂无主动审计日志"
        lines = ["主动审计:"]
        for row in rows[:12]:
            cand = (
                row.get("candidate", {})
                if isinstance(row.get("candidate"), dict)
                else {}
            )
            lines.append(
                f"  {row.get('date', '')} {row.get('time', '')} "
                f"{row.get('action', '')}: {cand.get('title', '')} / {row.get('reason', '')}"
            )
        return "\n".join(lines)

    async def _cmd_world_token_usage(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        summary = self.life_core.token_budget.summary(days=7)
        lines = [
            f"Token 今日总量: {summary.get('today_total', 0)}",
            "按任务:",
        ]
        by_task = (
            summary.get("by_task", {})
            if isinstance(summary.get("by_task"), dict)
            else {}
        )
        for task, bucket in sorted(
            by_task.items(),
            key=lambda item: int((item[1] or {}).get("total_tokens", 0) or 0),
            reverse=True,
        )[:8]:
            lines.append(
                f"  {task}: {bucket.get('total_tokens', 0)} tokens / {bucket.get('calls', 0)} calls"
            )
        return "\n".join(lines)

    async def _cmd_world_economy(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        today = datetime.now().strftime("%Y-%m-%d")
        return self.life_core.economy.human_summary(today)

    async def _cmd_world_ledger(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        date_arg = parts[1] if len(parts) >= 2 else ""
        rows = (
            self.life_core.economy.ledger_for_date(date_arg)
            if date_arg
            else self.life_core.economy.ledger()[-12:]
        )
        if not rows:
            return "暂无财富流水"
        rows = sorted(rows, key=lambda x: (x.date, x.id), reverse=True)
        lines = [f"财富流水{' ' + date_arg if date_arg else ' 最近12条'}:"]
        for item in rows[:20]:
            lines.append(
                f"  {item.date} {item.amount:+.0f} [{item.category}] {item.description}"
            )
        return "\n".join(lines)

    async def _cmd_world_opportunities(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        status = parts[1] if len(parts) >= 2 else "active"
        if status in ("当前", "可用"):
            status = "active"
        if status in ("已接受", "接受"):
            status = "accepted"
        if status in ("已放弃", "放弃"):
            status = "declined"
        items = self.life_core.opportunity_choices(status=status)
        if not items:
            return f"暂无{status}机会"
        labels = {
            "active": "当前机会",
            "accepted": "已接受机会",
            "declined": "已放弃机会",
            "expired": "已过期机会",
        }
        lines = [f"{labels.get(status, status)}:"]
        for item in items[:20]:
            money = []
            if item.get("income"):
                money.append(f"收入 {float(item.get('income', 0)):.0f}")
            if item.get("cost"):
                money.append(f"花费 {float(item.get('cost', 0)):.0f}")
            money_text = " / ".join(money) if money else "无直接金钱变化"
            lines.append(
                f"  [{str(item.get('id', ''))[:8]}] {item.get('title', '')} "
                f"({item.get('kind', '')}, {money_text}, 截止 {item.get('expires_at', '-')})"
            )
            if item.get("description"):
                lines.append(f"    {item.get('description')}")
        return "\n".join(lines)

    async def _cmd_world_accept_opportunity(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split(maxsplit=2)
        if len(parts) < 2:
            return "格式: 机会接受 机会ID [备注]\n先用 机会列表 查看可用机会"
        note = parts[2] if len(parts) >= 3 else ""
        result = self.life_core.accept_opportunity(parts[1], note=note)
        if not result.get("ok"):
            return "没有找到唯一匹配的机会。请用 机会列表 查看 ID，至少输入能唯一匹配的前几位。"
        opp = result["opportunity"]
        ledger = result.get("ledger_entries", [])
        lines = [f"已接受机会: {opp.get('title', '')}"]
        if ledger:
            lines.append("财富变化:")
            for item in ledger:
                lines.append(
                    f"  {item.get('amount', 0):+.0f} [{item.get('category', '')}] {item.get('description', '')}"
                )
        lines.append(f"余韵: {result.get('consequence', '')}")
        return "\n".join(lines)

    async def _cmd_world_decline_opportunity(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split(maxsplit=2)
        if len(parts) < 2:
            return "格式: 机会放弃 机会ID [备注]\n先用 机会列表 查看可用机会"
        note = parts[2] if len(parts) >= 3 else ""
        result = self.life_core.decline_opportunity(parts[1], note=note)
        if not result.get("ok"):
            return "没有找到唯一匹配的机会。请用 机会列表 查看 ID，至少输入能唯一匹配的前几位。"
        opp = result["opportunity"]
        return (
            f"已放弃机会: {opp.get('title', '')}\n余韵: {result.get('consequence', '')}"
        )

    async def _cmd_world_tick(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        date_arg = parts[1] if len(parts) >= 2 else datetime.now().strftime("%Y-%m-%d")
        try:
            datetime.strptime(date_arg, "%Y-%m-%d")
        except ValueError:
            return "格式: 世界推进 [YYYY-MM-DD]"
        tick, snapshot = self.life_core.tick_and_simulate(
            date_arg, force_simulation=True
        )
        sync = await self.life_core.sync_livingmemory(limit=20)
        return (
            f"已推进 v3 世界: {date_arg}\n"
            f"  tick: {'跳过' if tick.get('skipped') else '完成'}\n"
            f"  时间线: {len(snapshot.timeline)}段 | 流水: {len(snapshot.money_changes)}条 | 日记素材: {len(snapshot.diary_seeds)}条\n"
            f"  LivingMemory: {'可用' if sync.get('available') else '不可用'}，同步 {sync.get('synced', 0)} 条"
        )

    async def _cmd_world_llm_tick(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        date_arg = datetime.now().strftime("%Y-%m-%d")
        force = False
        for part in parts[1:]:
            if part in ("覆盖", "重跑", "force"):
                force = True
            elif len(part) == 10 and part.count("-") == 2:
                date_arg = part
        try:
            datetime.strptime(date_arg, "%Y-%m-%d")
        except ValueError:
            return "格式: 世界LLM推进 [YYYY-MM-DD] [覆盖]"

        provider = self.context.get_using_provider()
        tick, snapshot, raw = await self.life_core.tick_with_llm(
            provider,
            date=date_arg,
            force=force,
            force_simulation=True,
        )
        sync = await self.life_core.sync_livingmemory(limit=30)
        raw_preview = raw.strip().replace("\r", "")
        if len(raw_preview) > 800:
            raw_preview = raw_preview[:800] + "..."
        return (
            f"已执行 LLM 世界推进: {date_arg}\n"
            f"  tick: {'跳过' if tick.get('skipped') else '完成'}"
            f"{' (' + tick.get('reason', '') + ')' if tick.get('skipped') else ''}\n"
            f"  时间线: {len(snapshot.timeline)}段 | 流水: {len(snapshot.money_changes)}条 | RAG: {len(snapshot.rag_refs)}条\n"
            f"  LivingMemory: {'可用' if sync.get('available') else '不可用'}，同步 {sync.get('synced', 0)} 条\n\n"
            f"LLM 原始输出预览:\n{raw_preview}"
        )

    async def _cmd_world_choices(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        choices = self.life_core.pending_event_choices()
        if not choices:
            return "当前没有待处理的世界选择"
        lines = ["待处理世界选择:"]
        for choice in choices[:12]:
            lines.append(f"  [{choice.get('id', '')[:8]}] {choice.get('title', '')}")
            if choice.get("description"):
                lines.append(f"    {choice.get('description')}")
            opts = []
            for option in choice.get("options", []):
                opts.append(f"{option.get('id')}: {option.get('label')}")
            if opts:
                lines.append("    选项: " + "；".join(opts))
        lines.append("使用: 世界选择 选择ID 选项ID")
        return "\n".join(lines)

    async def _cmd_world_resolve_choice(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split(maxsplit=3)
        if len(parts) < 3:
            return "格式: 世界选择 选择ID 选项ID\n先用 世界选择列表 查看待处理选择"
        result = self.life_core.resolve_event_choice(parts[1], parts[2])
        if not result.get("ok"):
            reason = result.get("reason", "unknown")
            if reason == "option_not_found" and result.get("choice"):
                options = "；".join(
                    o.get("id", "") for o in result["choice"].get("options", [])
                )
                return f"选项不存在。可用选项: {options}"
            return "没有找到唯一匹配的选择。请用 世界选择列表 查看 ID。"
        option = result["option"]
        record = result["record"]
        return (
            f"已处理世界选择: {option.get('label', parts[2])}\n"
            f"结果: {record.get('description', '')}"
        )

    async def _cmd_world_plan_calendar(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        date_arg = datetime.now().strftime("%Y-%m-%d")
        days = 14
        write = False
        for part in parts[1:]:
            if part in ("写入", "落日历", "应用"):
                write = True
            elif len(part) == 10 and part.count("-") == 2:
                date_arg = part
            elif part.isdigit():
                days = int(part)
        try:
            datetime.strptime(date_arg, "%Y-%m-%d")
        except ValueError:
            return "格式: 世界规划日程 [YYYY-MM-DD] [天数] [写入]"
        if write:
            result = self.life_core.apply_future_calendar_plan(
                self.calendar_manager, date_arg, days
            )
            lines = [
                f"已按 v3 世界状态规划日程: 计划 {result['planned']} 条，写入 {len(result['added'])} 条，跳过 {len(result['skipped'])} 条"
            ]
            for item in result["added"][:12]:
                lines.append(
                    f"  {item['date']} {item['name']} - {item.get('description', '')}"
                )
            return "\n".join(lines)
        plan = self.life_core.build_future_calendar_plan(date_arg, days)
        if not plan:
            return "当前状态下没有需要主动写入日历的规划建议"
        lines = [f"v3 日程规划预览 {date_arg} 起 {days} 天:"]
        for item in plan[:20]:
            lines.append(
                f"  {item['date']} {item['name']} ({item['type']}) - {item.get('description', '')}"
            )
        lines.append("确认写入请使用: 世界规划日程 日期 天数 写入")
        return "\n".join(lines)

    async def _cmd_world_summary(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        digest = self.life_core.world_digest()
        state = digest.get("state", {})
        lines = [
            "v3 世界总结:",
            f"  日期: {state.get('date', '')} | 余额: {float(state.get('balance', 0)):.0f}",
            f"  安全感: {state.get('financial_security', 0)} | 消费温度: {state.get('spending_temperature', 0)} | 工作压力: {state.get('work_pressure', 0)} | 疲劳: {state.get('work_fatigue', 0)}",
            f"  机会计数: {digest.get('opportunity_counts', {})}",
            f"  待处理选择: {len(digest.get('pending_choices', []))}",
        ]
        fatigue = digest.get("fatigue", {})
        if fatigue:
            lines.append(
                f"  休息债: {fatigue.get('rest_debt', 0)} | 连续工作: {fatigue.get('work_streak', 0)}"
            )
        lifecycle = digest.get("goals_lifecycle", {}).get("recent_transitions", [])
        if lifecycle:
            last = lifecycle[-1]
            lines.append(
                f"  最近目标变化: {last.get('name', '')} {last.get('from', '')}->{last.get('to', '')}"
            )
        if digest.get("recent_world_history"):
            lines.append("近期世界历史:")
            lines.append(str(digest["recent_world_history"])[:900])
        return "\n".join(lines)

    async def _cmd_world_maintain(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        result = self.life_core.maintain_world()
        rag = result.get("rag", {})
        fatigue = result.get("fatigue", {})
        goals = result.get("goals", {})
        lines = [
            f"v3 世界维护完成: {result.get('date', '')}",
            f"  RAG: {'已压缩' if rag.get('compacted') else '未压缩'} | {rag.get('before', rag.get('count', 0))} -> {rag.get('after', rag.get('count', 0))}",
            f"  摘要类型数: {len(result.get('summaries', {}))}",
            f"  休息债: {fatigue.get('rest_debt', 0)} | 连续工作: {fatigue.get('work_streak', 0)} | 上次恢复: {fatigue.get('last_recovery_date', '')}",
            f"  活跃目标: {len(goals.get('active', []))} | 最近目标变化: {len(goals.get('recent_transitions', []))}",
        ]
        return "\n".join(lines)

    async def _cmd_world_health(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        repair = any(part in ("修复", "repair", "fix") for part in parts[1:])
        result = self.life_core.health_check(repair=repair)
        summary = result.get("summary", {})
        counts = result.get("counts", {})
        lines = [
            f"v3 世界健康检查: {'通过' if result.get('ok') else '需要处理'}",
            f"  检查文件: {result.get('files_checked', 0)} | 错误: {summary.get('errors', 0)} | 警告: {summary.get('warnings', 0)}",
            f"  修复: {summary.get('repairs', 0)} | 备份: {summary.get('backups', 0)}",
            (
                "  数据量: "
                f"事件 {counts.get('events', 0)} / 工作 {counts.get('work_templates', 0)} / "
                f"目标 {counts.get('goal_templates', 0)} / NPC {counts.get('npcs', 0)} / "
                f"RAG {counts.get('rag_entries', 0)}"
            ),
        ]
        issues = result.get("issues", [])
        if issues:
            lines.append("近期问题:")
            for item in issues[:12]:
                lines.append(
                    f"  [{item.get('severity', '')}] {item.get('path', '')}: {item.get('message', '')}"
                )
            if len(issues) > 12:
                lines.append(f"  ... 还有 {len(issues) - 12} 条")
        if repair and result.get("backups"):
            lines.append("备份:")
            for backup in result["backups"][:6]:
                lines.append(f"  {backup.get('to', '')}")
        if not repair and issues:
            lines.append("如需保守修复，可发送: 世界健康 修复")
        return "\n".join(lines)

    async def _cmd_world_backup(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split(maxsplit=1)
        note = parts[1].strip() if len(parts) > 1 else "聊天命令手动备份"
        result = self.life_core.create_backup(note=note)
        if not result.get("ok"):
            return f"世界备份失败: {result.get('error', 'unknown')}"
        return (
            "世界备份完成:\n"
            f"  文件: {result.get('path', '')}\n"
            f"  条目: {result.get('file_count', 0)} | 大小: {result.get('size', 0)} bytes\n"
            f"  备注: {result.get('note', '')}"
        )

    @staticmethod
    def _days_since_backup(backups: list) -> int:
        """Calculate days since most recent backup."""
        import re

        latest = None
        for fn in backups:
            m = re.search(r"(\d{8})", fn)
            if m:
                latest = max(latest or "", m.group(1))
        if not latest:
            return 999
        try:
            d = datetime.strptime(latest, "%Y%m%d")
            return (datetime.now() - d).days
        except Exception:
            return 999

    async def _cmd_world_restore(self, event):
        """从备份恢复世界。"""
        if not self.life_core:
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split(maxsplit=1)
        if len(parts) < 2:
            # List available backups
            if hasattr(self.life_core, "list_backups"):
                bu = self.life_core.list_backups()
                if not bu:
                    return "没有可用的备份。"
                lines = ["可用备份:"]
                for b in bu[:10]:
                    lines.append(f"  {b}")
                return "\n".join(lines)
            return "用法: 世界读档 备份文件名"
        target = parts[1].strip()
        if hasattr(self.life_core, "restore_backup"):
            result = self.life_core.restore_backup(target)
            if result.get("ok"):
                return f"已从 {target} 恢复世界状态。"
            return f"恢复失败: {result.get('error', 'unknown')}"
        return "恢复功能未就绪。"

    async def _cmd_world_export(self, event):
        """导出世界数据包。"""
        if not self.life_core:
            return "v3 世界核心未启用"
        import shutil, tempfile

        data_dir = self.life_core.store.root
        tmp = os.path.join(
            tempfile.gettempdir(),
            f"phrolova_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip",
        )
        try:
            shutil.make_archive(tmp.replace(".zip", ""), "zip", data_dir)
            return f"世界数据已导出到: {tmp}"
        except Exception as e:
            return f"导出失败: {e}"

    async def _cmd_world_snapshot(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        date_arg = parts[1] if len(parts) >= 2 else datetime.now().strftime("%Y-%m-%d")
        try:
            datetime.strptime(date_arg, "%Y-%m-%d")
        except ValueError:
            return "格式: 世界快照 [YYYY-MM-DD]"
        data = self.life_core.store.read_json(
            "daily_snapshots", f"{date_arg}.json", default=None
        )
        if not isinstance(data, dict):
            return f"{date_arg} 没有每日快照。可先使用 世界推进 {date_arg}"
        mood = (
            data.get("mood_state", {})
            if isinstance(data.get("mood_state"), dict)
            else {}
        )
        state = (
            data.get("world_state", {})
            if isinstance(data.get("world_state"), dict)
            else {}
        )
        affect = (
            data.get("affect_context", {})
            if isinstance(data.get("affect_context"), dict)
            else {}
        )
        lines = [
            f"世界快照 {date_arg}:",
            f"  余额: {float(state.get('balance', 0) or 0):.0f} | 安全感: {float(state.get('financial_security', 0) or 0):.2f} | 消费温度: {float(state.get('spending_temperature', 0) or 0):.2f}",
            f"  心情: {mood.get('base_mood', '')} / 表面 {mood.get('surface_mood', '')} | 疲劳: {float(state.get('work_fatigue', 0) or 0):.2f}",
            f"  情绪惯性: {affect.get('summary', '无明显')}",
            f"  时间线: {len(data.get('timeline', []) or [])} 段 | 事件: {len(data.get('events', []) or [])} | 流水: {len(data.get('money_changes', []) or [])}",
        ]
        timeline = data.get("timeline", []) or []
        if timeline:
            lines.append("时间线:")
            for item in timeline[:8]:
                if isinstance(item, dict):
                    lines.append(
                        f"  {item.get('start', '')}-{item.get('end', '')} {item.get('location', '')}: {item.get('activity', '')}"
                    )
        seeds = data.get("diary_seeds", []) or []
        if seeds:
            lines.append("日记素材:")
            for seed in seeds[:5]:
                lines.append(f"  - {str(seed)[:120]}")
        return "\n".join(lines)

    async def _cmd_world_auto_llm(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        if len(parts) < 2 or parts[1] in ("状态", "status"):
            settings = self.life_core.settings()
            return (
                f"自动 LLM 世界推进: {'开启' if settings.get('auto_llm_world_tick') else '关闭'}\n"
                f"上次自动推进: {settings.get('last_auto_llm_tick') or '无'}"
            )
        if parts[1] in ("开", "开启", "on", "true"):
            self.update_runtime_config({"automation": {"auto_llm_world_tick": True}})
            settings = self.life_core.settings()
        elif parts[1] in ("关", "关闭", "off", "false"):
            self.update_runtime_config({"automation": {"auto_llm_world_tick": False}})
            settings = self.life_core.settings()
        else:
            return "格式: 世界自动LLM 状态|开|关"
        return f"自动 LLM 世界推进已{'开启' if settings.get('auto_llm_world_tick') else '关闭'}"

    async def _cmd_world_diary_context(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        date_arg = parts[1] if len(parts) >= 2 else datetime.now().strftime("%Y-%m-%d")
        snapshot = self.life_core.simulator.run(date_arg)
        text = self.life_core.diary_context.build(snapshot)
        return "v3 日记上下文:\n\n" + (
            text[:1800] + ("..." if len(text) > 1800 else "")
        )

    async def _cmd_world_diary_generate(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        parts = event.message_str.strip().split()
        date_arg = parts[1] if len(parts) >= 2 else datetime.now().strftime("%Y-%m-%d")
        overwrite = any(p in ("覆盖", "重写", "force") for p in parts[2:])
        try:
            datetime.strptime(date_arg, "%Y-%m-%d")
        except ValueError:
            return "格式: 世界日记生成 [YYYY-MM-DD] [覆盖]"

        existing = self.diary_generator.get_entry(date_arg)
        if existing and not overwrite:
            return f"{date_arg} 的日记已存在。如需用 v3 世界上下文重写，请使用: 世界日记生成 {date_arg} 覆盖"

        snapshot = self.life_core.simulator.run(date_arg, force=overwrite)
        prompt = self.life_core.prompts.build_diary_prompt(
            snapshot,
            weather_block=self.life_core.weather.context_block(date_arg),
            season_block=self.life_core.seasons.context_block(date_arg),
            calendar_block=self.life_core.calendar.context_block(date_arg),
            bgm_block=getattr(self.life_core.music, "context_block", lambda d: "")(
                date_arg
            ),
            consumption_block=(
                self.life_core.economy.consumption_summary(date_arg) or {}
            ).get("text", "")
            if hasattr(self.life_core.economy, "consumption_summary")
            else "",
        )
        entry = await self.diary_generator.generate_diary_from_prompt(
            date=date_arg,
            prompt=prompt,
            metadata={
                "world_balance": snapshot.world_state.balance,
                "world_security": snapshot.world_state.financial_security,
                "world_mood": snapshot.mood_state.base_mood,
                "world_snapshot": f"data/world/daily_snapshots/{date_arg}.json",
            },
        )
        highlights = await self._generate_interesting_highlights_for_entry(
            entry,
            date_arg,
            snapshot,
        )
        self._record_world_diary_written(date_arg, entry)
        await self._maybe_update_nickname_after_diary(date_arg)
        await self._maybe_send_casual_reply(entry, date_arg, highlights)
        await self.life_core.sync_livingmemory(limit=20)
        return f"已用 v3 世界上下文生成 {date_arg} 日记:\n\n{entry.content}"

    async def _cmd_world_memory_sync(self, event: AstrMessageEvent):
        if not self._life_core_ready():
            return "v3 世界核心未启用"
        result = await self.life_core.sync_livingmemory(limit=50)
        if not result.get("available"):
            return "LivingMemory 当前不可用或未初始化；本地 v3 RAG 仍正常工作"
        return (
            f"LivingMemory 同步完成: 新同步 {result.get('synced', 0)} 条，"
            f"已跳过 {result.get('skipped', 0)} 条"
        )

    # ==================== 日程指令 ====================

    async def _cmd_schedule_generate(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        count = 3
        if len(parts) >= 2 and parts[1].isdigit():
            count = min(int(parts[1]), 10)
        generated = self.schedule_manager.auto_generate(count=count)
        if not generated:
            return "没有可用的事件模板，请先创建模板"
        lines = [f"已自动生成{len(generated)}个日程："]
        for s in generated:
            lines.append(
                f"  [{s.event_id[:12]}] {s.name} | {s.start_date} ~ {s.end_date} ({s.days}天)"
            )
        return "\n".join(lines)

    async def _cmd_schedule_list(self, event: AstrMessageEvent):
        schedules = self.schedule_manager.get_all_schedules()
        if not schedules:
            return "当前没有任何日程安排"
        lines = ["日程列表："]
        for s in schedules[:10]:
            auto = " [自动]" if s.auto_generated else " [手动]"
            lines.append(
                f"  [{s.event_id[:12]}] {s.name} | {s.start_date} ~ {s.end_date} ({s.days}天){auto}"
            )
        if len(schedules) > 10:
            lines.append(f"  ... 共{len(schedules)}个")
        return "\n".join(lines)

    async def _cmd_schedule_view(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        if len(parts) < 2:
            return "格式: 日程查看 事件ID"
        event_id = parts[1]
        # Fuzzy match: find schedule whose id starts with the given prefix
        entry = None
        for s in self.schedule_manager.get_all_schedules():
            if s.event_id.startswith(event_id):
                entry = s
                break
        if not entry:
            return f"未找到ID为「{event_id}」的日程"
        lines = [
            f"=== {entry.name} ===",
            f"ID: {entry.event_id}",
            f"类型: {entry.event_type}",
            f"日期: {entry.start_date} ~ {entry.end_date} ({entry.days}天)",
            f"备注: {entry.notes or '无'}",
            "",
            "每日安排：",
        ]
        for plan in entry.daily_plans:
            encounter = (
                f" | 遭遇: {plan.get('encounter_hint', '')}"
                if plan.get("encounter_hint")
                else ""
            )
            lines.append(
                f"  Day {plan['day']} [{plan['phase_label']}]: {plan['description']}"
                f" (心情: {plan['mood']}{encounter})"
            )
        return "\n".join(lines)

    async def _cmd_schedule_delete(self, event: AstrMessageEvent):
        message = event.message_str.strip()
        parts = message.split()
        if len(parts) < 2:
            return "格式: 日程删除 事件ID"
        event_id = parts[1]
        entry = None
        for s in self.schedule_manager.get_all_schedules():
            if s.event_id.startswith(event_id):
                entry = s
                break
        if not entry:
            return f"未找到ID为「{event_id}」的日程"
        self.schedule_manager.delete_schedule(entry.event_id)
        return f"已删除日程: {entry.name}"

    async def _cmd_schedule_templates(self, event: AstrMessageEvent):
        templates = self.schedule_manager.list_templates()
        if not templates:
            return "没有可用的事件模板"
        lines = ["事件模板库："]
        for t in templates:
            names = ", ".join(t["names"][:3]) + ("..." if len(t["names"]) > 3 else "")
            lines.append(
                f"  [{t['id']}] {t['type']} | {t['days_range']}天 | 阶段: {','.join(t['phases'])}"
            )
            lines.append(f"    名称池: {names}")
        return "\n".join(lines)

    # ==================== 日历指令 ====================

    async def _cmd_calendar(self, event: AstrMessageEvent):
        """查看日历：日历 2026-06 / 日历 2026-06-15（显示所在周）/ 日历（显示本月）"""
        parts = event.message_str.strip().split()
        if len(parts) >= 2:
            arg = parts[1]
            if "-" in arg:
                if len(arg) == 10:
                    return self.calendar_manager.view_week(arg)
                year, month = int(arg.split("-")[0]), int(arg.split("-")[1])
                return self.calendar_manager.view_month(year, month)
        now = datetime.now()
        return self.calendar_manager.view_month(now.year, now.month)

    async def _cmd_calendar_week(self, event: AstrMessageEvent):
        """查看本周日程"""
        parts = event.message_str.strip().split()
        date_str = parts[1] if len(parts) >= 2 else datetime.now().strftime("%Y-%m-%d")
        return self.calendar_manager.view_week(date_str)

    async def _cmd_calendar_today(self, event: AstrMessageEvent):
        """查看今日日程"""
        today = datetime.now().strftime("%Y-%m-%d")
        events = self.calendar_manager.get_events(today)
        if not events:
            return f"{today}: 今天没有日程安排"
        lines = [f"{today} 今日日程:"]
        for i, ev in enumerate(events):
            desc = f" — {ev['description']}" if ev.get("description") else ""
            lines.append(f"  [{i}] {ev['name']} ({ev['type']}){desc}")
        return "\n".join(lines)

    async def _cmd_event_library(self, event: AstrMessageEvent):
        """查看事件库"""
        templates = self.calendar_manager.list_templates()
        if not templates:
            return "事件库为空"
        lines = ["事件库（共{}类）:".format(len(templates))]
        for t in templates:
            lines.append(
                f"  [{t['id']}] {t['type']} | {t['days']} | 阶段: {', '.join(t['phases'][:3])}..."
            )
            lines.append(f"    名称: {', '.join(t['name_pool'])}")
        return "\n".join(lines)

    async def _cmd_event_detail(self, event: AstrMessageEvent):
        """查看事件详情：事件详情 solo_concert"""
        parts = event.message_str.strip().split()
        if len(parts) < 2:
            return "格式: 事件详情 模板ID\n先用 事件库 查看可用模板"
        tid = parts[1]
        templates = self.calendar_manager._load_library()
        for t in templates:
            if t["id"] == tid:
                lines = [
                    f"事件模板: {t['id']} ({t['type']})",
                    f"天数: {t['min_days']}-{t['max_days']}",
                    f"名称池: {', '.join(t['name_pool'][:5])}",
                    "",
                ]
                for pk, ph in t["phases"].items():
                    lines.append(
                        f"  [{ph['label']}] (占比 {int(ph.get('ratio', 0.5) * 100)}%):"
                    )
                    lines.append(f"    描述数: {len(ph.get('descriptions', []))}")
                    lines.append(f"    心情: {', '.join(ph.get('moods', []))}")
                    if ph.get("encounters"):
                        lines.append(f"    偶遇数: {len(ph['encounters'])}")
                return "\n".join(lines)
        return f"未找到模板 '{tid}'"

    async def _cmd_event_generate(self, event: AstrMessageEvent):
        """日程添加 2026-06-15 4天 随机 / 日程添加 2026-06-22 随机 / 日程添加 2026-06-15 3天 巡演"""
        parts = event.message_str.strip().split()
        if len(parts) < 3:
            return "格式: 日程添加 日期 [天数] 随机|巡演|演出|长途旅行|驻留创作|教学|静养|整理|节庆|零散事件\n例如:\n  日程添加 2026-06-15 4天 随机\n  日程添加 2026-06-22 随机\n  日程添加 2026-06-15 3天 巡演"
        date_str = parts[1]
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return "日期格式错误，请使用 YYYY-MM-DD"

        days = None
        etype = None
        for p in parts[2:]:
            if p.endswith("天") and p[:-1].isdigit():
                days = int(p[:-1])
            elif p in ("随机",):
                pass
            elif p in (
                "巡演",
                "演出",
                "长途旅行",
                "驻留创作",
                "教学",
                "静养",
                "整理",
                "节庆",
                "零散事件",
            ):
                etype = p
        result = self.calendar_manager.generate_event(date_str, days, etype)
        return f"已生成:\n{result}" if result else "没有匹配的事件模板"

    async def _cmd_calendar_add(self, event: AstrMessageEvent):
        """手动添加事件：事件添加 2026-06-15 佩列罗独奏会 | 演出的详细描述"""
        parts = event.message_str.strip().split(maxsplit=2)
        if len(parts) < 3:
            return "格式: 事件添加 日期 名称|描述\n例如: 事件添加 2026-06-15 佩列罗独奏会 | 在叮咚泉边的露天舞台"
        date_str = parts[1]
        rest = parts[2]
        desc = ""
        etype = "custom"
        if "|" in rest:
            name, desc = rest.split("|", 1)
            name, desc = name.strip(), desc.strip()
        else:
            name = rest.strip()
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return "日期格式错误，请使用 YYYY-MM-DD"
        if not (name != ""):
            return "事件名称不能为空"
        ok = self.calendar_manager.add_event(date_str, name, desc, etype)
        return f"已添加: {date_str} {name}" if ok else f"日期 {date_str} 不在日程范围"

    async def _cmd_calendar_remove(self, event: AstrMessageEvent):
        """删除事件：事件删除 2026-06-15 0"""
        parts = event.message_str.strip().split()
        if len(parts) < 3:
            return "格式: 事件删除 日期 索引\n先用 今日日程 或 日历 查看事件的索引号"
        date_str = parts[1]
        try:
            index = int(parts[2])
        except ValueError:
            return "索引必须是数字"
        ok = self.calendar_manager.remove_event(date_str, index)
        return (
            f"已删除 {date_str}[{index}]"
            if ok
            else f"删除失败：{date_str}[{index}] 不存在"
        )

    async def _cmd_thinking_time(self, event: AstrMessageEvent):
        """触发思考时间：弗洛洛停止回复，复盘日记并规划下一月日程"""
        started = self.start_thinking_time()
        if not started.get("started"):
            return "……已经在想了。别催。"
        return "……给我几分钟。让我想想过去这阵子都做了什么，然后安排一下后面的事。"

    def thinking_status(self) -> dict:
        end_time = float(getattr(self, "thinking_end_time", 0) or 0)
        remaining = max(0, int(end_time - time.time())) if end_time else 0
        task = getattr(self, "_thinking_task", None)
        return {
            "ok": True,
            "running": bool(getattr(self, "thinking_mode", False)),
            "remaining_seconds": remaining,
            "has_report": bool(getattr(self, "_last_thinking_report", None)),
            "task_done": bool(task.done()) if task is not None else True,
        }

    def start_thinking_time(self) -> dict:
        if getattr(self, "thinking_mode", False):
            return {"ok": True, "started": False, "reason": "already_running"}
        self.thinking_mode = True
        self.thinking_end_time = time.time() + 300
        self._thinking_task = asyncio.create_task(self._run_thinking_process())
        return {"ok": True, "started": True, "status": self.thinking_status()}

    def _build_thinking_context(self) -> str:
        if not self.life_core:
            return "v3 世界核心不可用。"
        try:
            self.life_core.ensure_defaults()
            state = self.life_core.economy.load_state()
            today = datetime.now().strftime("%Y-%m-%d")
            lines = []
            lines.append("## 财务")
            lines.append(
                f"余额 {state.balance:.0f}，安全感 {state.financial_security:.2f}，"
                f"消费温度 {state.spending_temperature:.2f}，工作疲劳 {state.work_fatigue:.2f}，能量 {state.energy:.2f}。"
            )

            goals = self.life_core.goals.focus_goals(state, limit=5)
            lines.append("\n## 目标")
            if goals:
                for goal in goals:
                    price = float(getattr(goal, "price", 0) or 0)
                    progress = state.balance / max(1.0, price) if price else 0
                    lines.append(
                        f"- {goal.id}: {goal.name} / {goal.status} / 价格 {price:.0f} / 可覆盖 {progress:.2f} / {goal.progress_note}"
                    )
            else:
                lines.append("暂无活跃目标。")

            skills = self.life_core.music.skills()
            practice = self.life_core.store.read_json(
                "music", "practice_log.json", default=[]
            )
            last_practice = (
                practice[-1].get("date", "")
                if isinstance(practice, list) and practice
                else ""
            )
            lines.append("\n## 技能")
            lines.append(
                "，".join(f"{k} {v}" for k, v in skills.items()) or "暂无技能记录。"
            )
            lines.append(f"最近练习：{last_practice or '无记录'}。")

            affect = self.life_core.affect.current(today)
            scores = affect.get("scores", {}) if isinstance(affect, dict) else {}
            lines.append("\n## 情绪")
            lines.append(
                (affect.get("summary") if isinstance(affect, dict) else "")
                or "没有明显情绪惯性。"
            )
            lines.append(
                "；".join(f"{k}={v}" for k, v in scores.items())
                if scores
                else "无情绪分数。"
            )

            opps = self.life_core.opportunities.active(today)
            lines.append("\n## 机会")
            if opps:
                for opp in opps[:8]:
                    lines.append(
                        f"- {opp.id}: {opp.title} / {opp.kind} / 收入 {opp.income:.0f} / 花费 {opp.cost:.0f} / 疲劳 {opp.fatigue:.2f} / 截止 {opp.expires_at}"
                    )
            else:
                lines.append("暂无待决机会。")

            npcs = self.life_core.npcs.npcs()
            important = [
                npc
                for npc in npcs
                if npc.sub_type == "important"
                or npc.relationship >= 0.5
                or npc.trust >= 0.5
            ]
            lines.append("\n## 社交")
            for npc in important[:8]:
                lines.append(
                    f"- {npc.id}: {npc.name} / 关系 {npc.relationship:.2f} / 信任 {npc.trust:.2f} / 压力 {npc.pressure:.2f} / {npc.current_state or npc.recent_story}"
                )
            if not important:
                lines.append("没有特别活跃的社交对象。")

            schedules = (
                self.schedule_manager.get_all_schedules()
                if self.schedule_manager
                else []
            )
            future_schedules = [s for s in schedules if s.end_date >= today]
            future_schedules.sort(key=lambda s: s.start_date)
            lines.append("\n## 日程")
            if future_schedules:
                for sch in future_schedules[:8]:
                    lines.append(
                        f"- {sch.event_id}: {sch.name} / {sch.event_type} / {sch.start_date} 至 {sch.end_date}"
                    )
            else:
                lines.append("未来没有已登记长日程。")
            return "\n".join(lines)
        except Exception as exc:
            return f"构建思考上下文失败：{exc}"

    async def _run_thinking_process(self):
        """后台思考进程：读日记 → LLM 反思 → 写日历 → 恢复"""
        max_rounds = 10
        max_time = 300  # 5 分钟兜底
        start_time = time.time()

        for round_num in range(1, max_rounds + 1):
            if time.time() - start_time > max_time:
                logger.info("思考时间超时，结束循环")
                break

            logger.info(f"思考时间 第{round_num}轮开始")
            try:
                entries = self.diary_generator.get_recent_entries(30)
                diary_text = ""
                if entries:
                    for e in entries:
                        diary_text += f"[{e.date}]\n{e.content[:500]}\n\n"

                # 读当前日历
                import json

                cal_path = os.path.join(self.data_dir, "calendar.json")
                cal_text = ""
                if os.path.exists(cal_path):
                    with open(cal_path, "r", encoding="utf-8") as f:
                        cal = json.load(f)
                    from datetime import date as dt_date

                    today = dt_date.today()
                    future = [
                        (k, v)
                        for k, v in cal.get("dates", {}).items()
                        if k >= today.strftime("%Y-%m-%d")
                    ]
                    future.sort()
                    for d, evs in future[:30]:
                        for ev in evs[:3]:
                            cal_text += f"{d}: {ev['name']} ({ev['type']})\n"

                thinking_context = self._build_thinking_context()

                prompt = f"""你是弗洛洛。女性，22岁，活在2026年，在音乐学院读指挥相关方向，也会参加小型弦乐演出、独奏会和室内乐排练。
你过去有些空白，右眼不太好，但这不是玄幻设定，也不是需要反复解释的秘密。
泉是你的青梅竹马和重要朋友，id 是 1249274500。

这是你过去一个月的日记记录。根据这些记录——不是猜测，是日记里真实发生的事——你可以了解自己：
- 最近在做什么（演出、旅行、教学、整理、还是休息）
- 去过哪些城市
- 喜欢吃什么
- 精神状态如何（紧张、疲惫、平静、还是开心）
- 有没有什么规律（比如每周排练、每两周一场演出）

以下是日记全文：
{diary_text[:8000]}

以下是日历上未来已定的行程：
{cal_text[:2000]}

以下是当前世界状态摘要：
{thinking_context[:5000]}

请完成第{round_num}轮思考：

如果这是第 1 轮：
- 先通读所有日记，总结弗洛洛最近一个月的状态：她在忙什么、情绪如何、有没有什么特别的事
- 找出她行为中的规律和偏好
- 检查已有日程，判断是否合理——有没有冲突？有没有连续太久没休息？有没有空太久？
- 生成 3-6 个下一月日程建议，格式如下（每行一条，不要JSON）：
  ADD:2026-06-05:3天:巡演:考虑她最近演出太密集需要穿插休息
  ADD:2026-06-12:4天:长途旅行:她一周没出门了需要动一动
  REMOVE:2026-06-15:0:理由
  ACCEPT:机会ID:理由
  DECLINE:机会ID:理由

如果这是第 2 轮或之后：
- 检查上一轮添加的日程是否合理
- 微调日期避免冲突
- 如果觉得已经合理了，回复 DONE
- 如果还需要调整，继续给 ADD 或 REMOVE 指令

注意：
- ACCEPT/DECLINE 只能使用“当前世界状态摘要”里真实出现的机会 ID。
- 每轮最多处理 5 条 ACCEPT/DECLINE。
- 不要输出 JSON。

只输出总结 + ADD/REMOVE/ACCEPT/DECLINE/DONE，不要额外废话。"""

                provider = self.context.get_using_provider()
                resp = await provider.text_chat(
                    prompt=prompt, session_id="phrolova_thinking"
                )
                answer = (
                    resp.completion_text
                    if hasattr(resp, "completion_text")
                    else str(resp)
                )

                logger.info(f"思考第{round_num}轮 LLM 回应: {answer[:200]}")

                # 解析 ADD/REMOVE 指令
                actions = 0
                opportunity_actions = 0
                for line in answer.split("\n"):
                    line = line.strip()
                    if line.startswith("ADD:"):
                        parts = line[4:].split(":", 3)
                        if len(parts) >= 3:
                            d = parts[0].strip()
                            days_str = parts[1].strip()
                            etype = parts[2].strip() if len(parts) > 2 else ""
                            reason = parts[3].strip() if len(parts) > 3 else ""
                            try:
                                days = int(days_str.split("天")[0])
                            except:
                                days = 3
                            result = self.calendar_manager.generate_event(
                                d, days, etype if etype else None
                            )
                            if result:
                                actions += 1
                                logger.info(
                                    f"  添加: {d} {days}天 {etype} — {reason[:50]}"
                                )
                    elif line.startswith("REMOVE:"):
                        parts = line[4:].split(":", 2)
                        if len(parts) >= 2:
                            d = parts[0].strip()
                            try:
                                idx = int(parts[1].strip())
                            except:
                                idx = 0
                            self.calendar_manager.remove_event(d, idx)
                            actions += 1
                            logger.info(f"  删除: {d}[{idx}]")
                    elif line.startswith("ACCEPT:") and self.life_core:
                        if opportunity_actions >= 5:
                            continue
                        parts = line[7:].split(":", 1)
                        opp_id = parts[0].strip()
                        reason = (
                            parts[1].strip() if len(parts) > 1 else "思考时间决定接受"
                        )
                        if opp_id:
                            result = self.life_core.accept_opportunity(
                                opp_id, note=reason
                            )
                            if result.get("ok"):
                                actions += 1
                                opportunity_actions += 1
                                logger.info(f"  接受机会: {opp_id} — {reason[:50]}")
                    elif line.startswith("DECLINE:") and self.life_core:
                        if opportunity_actions >= 5:
                            continue
                        parts = line[8:].split(":", 1)
                        opp_id = parts[0].strip()
                        reason = (
                            parts[1].strip() if len(parts) > 1 else "思考时间决定放弃"
                        )
                        if opp_id:
                            result = self.life_core.decline_opportunity(
                                opp_id, note=reason
                            )
                            if result.get("ok"):
                                actions += 1
                                opportunity_actions += 1
                                logger.info(f"  放弃机会: {opp_id} — {reason[:50]}")

                if "DONE" in answer and actions == 0:
                    logger.info(f"思考完成，第{round_num}轮后 LLM 确认完毕")
                    break

                if actions == 0 and round_num >= 3:
                    logger.info(f"思考完成，第{round_num}轮无新操作")
                    break

                await asyncio.sleep(3)  # 给 LLM 短暂的冷却时间

            except Exception as e:
                logger.error(f"思考时间第{round_num}轮出错: {e}")
                break

        # 思考结束：总结决策 + 写入今日日记
        await self._write_thinking_summary()

        self.thinking_mode = False
        self.thinking_end_time = 0
        logger.info("思考时间结束，弗洛洛恢复对话模式")

    async def _write_thinking_summary(self):
        """用 LLM 把本轮思考的决策总结成一段自然的日记片段"""
        try:
            import json

            today = datetime.now().strftime("%Y-%m-%d")
            cal_path = os.path.join(self.data_dir, "calendar.json")
            if not os.path.exists(cal_path):
                return
            with open(cal_path, "r", encoding="utf-8") as f:
                cal = json.load(f)
            upcoming = []
            for d, evs in sorted(cal.get("dates", {}).items()):
                if d >= today:
                    for ev in evs[:2]:
                        upcoming.append(f"  {d}: {ev['name'][:60]} ({ev['type']})")
            if not upcoming:
                return
            lines = "\n".join(upcoming[:30])
            prompt = f"""你是弗洛洛。女性，22岁，活在2026年，在音乐学院读指挥相关方向，也会参加小型弦乐演出、独奏会和室内乐排练。刚才你翻完了过去一个月的日记，做了一些日程调整。
你过去有些空白，右眼不太好；不要写成超自然身份、长生者或玄幻人物。

接下来一个月的日程表上新增或保留了以下安排：

{lines}

请用 200-300 字，以第一人称写一段日记体的思考总结。你是弗洛洛。用"我"来写，不要用"她"或"弗洛洛"来指代自己。语气自然——像你结束一天后在笔记本上随手写下的思绪。要包含：
- 你为什么做了这些调整（基于日记里读到的自己的状态）
- 你对接下来这段日程的感受
- 说话方式：省略号、精准的用词、偶尔自嘲
- 不要使用"根据日记""分析显示"这类词汇——用你自己的语气

直接写正文，从第一个字开始就是"……"或"今天"。不要标题、不要前缀。"""

            provider = self.context.get_using_provider()
            resp = await provider.text_chat(
                prompt=prompt, session_id="phrolova_thinking_summary"
            )
            summary = (
                resp.completion_text if hasattr(resp, "completion_text") else str(resp)
            )
            if summary and len(summary) > 20:
                summary = f"\n\n【今日思考】\n{summary.strip()}"
                # 保存到日记
                entry = self.diary_generator.get_entry(today)
                if entry:
                    entry.content = (entry.content or "") + summary
                    self.diary_generator._save_entry(entry)
                else:
                    from .diary_generator import DiaryEntry

                    entry = DiaryEntry(date=today, content=summary.strip())
                    self.diary_generator._save_entry(entry)
                # 存为报告，供下一条消息注入
                self._last_thinking_report = summary.strip()
                logger.info(f"思考总结已写入今日日记: {len(summary)} 字")
        except Exception as e:
            logger.error(f"写入思考总结失败: {e}")

    async def _cmd_goal_abandon(self, event):
        from datetime import datetime

        parts = event.message_str.strip().split()
        if len(parts) < 2:
            return "用法: 目标放弃 目标ID (可通过'目标列表'查看ID)"
        gid = parts[1]
        if not self.life_core or not hasattr(self.life_core, "goals"):
            return "世界核心未初始化"
        goals = [
            g for g in self.life_core.goals.all_goals() if g.id == gid or g.name == gid
        ]
        if not goals:
            return "未找到目标: " + gid
        goal = goals[0]
        if goal.status in ("satisfied", "regretted", "dropped"):
            return "目标 " + goal.name + " 已处于终态 (" + goal.status + ")"
        today = datetime.now().strftime("%Y-%m-%d")
        goal.status = "dropped"
        note = "管理员指令：她决定不买《" + goal.name + "》了。"
        goal.progress_note = note
        self.life_core.goals.upsert(goal)
        if self.life_core.goals.rag_store:
            self.life_core.goals.rag_store.add_entry(
                date=today,
                kind="goal_manual_drop",
                title="手动放弃目标：" + goal.name,
                text=note,
                tags=["goal", "manual_drop"],
                importance=0.6,
            )
        return "已放弃目标: " + goal.name + chr(10) + note

    async def _cmd_help(self, event):
        return (
            "【弗洛洛 v3 命令帮助】\n\n"
            "═══ 世界 ═══\n"
            "世界状态 / 世界总结 / 世界健康 [修复] / 世界推进 [日期] / 世界维护\n"
            "世界备份 [备注] / 世界读档 [文件] / 世界导出 / 世界快照 [日期]\n"
            "财富状态 / 财富流水 [日期] / 机会列表 [状态] / 世界选择列表\n"
            "世界自动LLM 状态|开|关\n\n"
            "═══ NPC ═══\n"
            "重要NPC列表 / NPC档案 [名称] / NPC日记 [名称] [日期] / NPC开关 [名称]\n"
            "今天去找 [名称] / 注入大纲 [名称] [内容] / 注入联合大纲 [名1,名2,...] [内容]\n"
            "查看大纲 [名称] / 清除大纲 [名称]\n\n"
            "═══ 地图 ═══\n"
            "地图 / 地图格子 [row,col] / 添加建筑 [row,col] [名] [用途]\n\n"
            "═══ 日记 ═══\n"
            "世界日记生成 [日期] [覆盖] / 主动回复 开|关\n\n"
            "═══ 配置 ═══\n"
            "预设 严格|标准|宽松 / 建议 [内容] / 送 [礼物名] / 目标放弃 [ID]\n"
        )

    async def _cmd_npc_map(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        return self.life_core.grid_map.render_ascii_map()

    async def _cmd_npc_cell(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split()
        if len(parts) < 2:
            return "用法: 地图格子 row,col（如 地图格子 0,4）"
        coord = parts[1]
        return self.life_core.grid_map.render_cell_detail(coord)

    async def _cmd_npc_add_building(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split(maxsplit=3)
        if len(parts) < 4:
            return "用法: 添加建筑 row,col 名称 用途"
        coord, name_, purpose_ = parts[1], parts[2], parts[3]
        result = self.life_core.grid_map.add_building(coord, name_, purpose_)
        if result:
            return f"已添加建筑: {name_} 到 {coord}"
        return f"格子 {coord} 不存在。"

    async def _cmd_npc_list(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        lines = ["📋 重要NPC一览"]
        for npc in self.life_core.npcs.npcs():
            if npc.sub_type != "important":
                continue
            pos = npc.current_grid or npc.home_grid or "?"
            cell = self.life_core.grid_map.get_cell_by_coord(pos)
            loc = cell["name"] if cell else pos
            roaming = " ⚡乱晃中" if npc.movement_type == "roaming" else ""
            lines.append(f"  {npc.name} ({npc.role}) → {loc}{roaming}")
        return "\n".join(lines)

    async def _cmd_npc_add(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split()
        if len(parts) < 5:
            return "用法: 添加重要NPC id 名称 角色 归属格子 [移动类型]"
        nid_, name_, role_, grid_ = parts[1], parts[2], parts[3], parts[4]
        move_type = parts[5] if len(parts) > 5 else "fixed"
        from .life_core.models import NPC
        from datetime import datetime

        today = datetime.now().strftime("%Y-%m-%d")
        npc = NPC(
            id=nid_,
            name=name_,
            role=role_,
            sub_type="important",
            movement_type=move_type,
            home_grid=grid_,
            current_grid=grid_,
            active=True,
            created_at=today,
        )
        self.life_core.npcs.upsert(npc)
        self.life_core.npc_events.create_default(nid_, name_)
        self.life_core.grid_map.add_building(
            grid_, f"{name_}的家", "住所", owner_npc_id=nid_
        )
        return f"已添加重要NPC: {name_}({nid_}) 归属 {grid_}"

    async def _cmd_npc_profile(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split(maxsplit=1)
        if len(parts) < 2:
            return "用法: NPC档案 名称"
        resolved = self.life_core.outline_mgr.resolve_npc_id(parts[1])
        if not resolved:
            return f"未找到NPC: {parts[1]}"
        npc = self.life_core.npcs.get(resolved)
        if not npc:
            return f"未找到NPC: {parts[1]}"
        pos = npc.current_grid or npc.home_grid or "?"
        cell = self.life_core.grid_map.get_cell_by_coord(pos)
        loc = cell["name"] if cell else pos
        return (
            f"📋 {npc.name}（{npc.role}）\n"
            f"  ID: {npc.id}\n"
            f"  类型: {'重要NPC' if npc.sub_type == 'important' else '普通NPC'}\n"
            f"  移动: {npc.movement_type}\n"
            f"  位置: {loc}\n"
            f"  关系: {npc.relationship:.2f}  信任: {npc.trust:.2f}  压力: {npc.pressure:.2f}\n"
            f"  状态: {npc.current_state}\n"
            f"  近况: {npc.recent_story}\n"
            f"  活跃: {'是' if npc.active else '否'}"
        )

    async def _cmd_npc_diary_read(self, event: AstrMessageEvent):
        if not self.life_core or not self.life_core.npc_diary:
            return "NPC日记管线未初始化。"
        parts = event.message_str.strip().split()
        if len(parts) < 2:
            return "用法: NPC日记 名称 [日期]"
        resolved = self.life_core.outline_mgr.resolve_npc_id(parts[1])
        if not resolved:
            return f"未找到NPC: {parts[1]}"
        date = parts[2] if len(parts) > 2 else datetime.now().strftime("%Y-%m-%d")
        diary = self.life_core.npc_diary.get_diary(resolved, date)
        if not diary:
            return f"{parts[1]} 在 {date} 没有日记。"
        return f"📖 {parts[1]} 的日记 ({date})\n──────────────\n{diary['content']}"

    async def _cmd_npc_toggle(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split()
        if len(parts) < 2:
            return "用法: NPC开关 名称 [on|off]"
        resolved = self.life_core.outline_mgr.resolve_npc_id(parts[1])
        if not resolved:
            return f"未找到NPC: {parts[1]}"
        npc = self.life_core.npcs.get(resolved)
        if not npc:
            return f"未找到NPC: {parts[1]}"
        if len(parts) > 2:
            npc.active = parts[2].lower() in ("on", "true", "1", "开")
        else:
            npc.active = not npc.active
        self.life_core.npcs.upsert(npc)
        return f"{npc.name} 已{'启用' if npc.active else '禁用'}。"

    async def _cmd_npc_outline_today(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split(maxsplit=1)
        if len(parts) < 2:
            return "用法: 注入大纲 名称 大纲内容"
        sub = parts[1].split(maxsplit=1)
        if len(sub) < 2:
            return "用法: 注入大纲 名称 大纲内容"
        resolved = self.life_core.outline_mgr.resolve_npc_id(sub[0])
        if not resolved:
            return f"未找到NPC: {sub[0]}"
        result = self.life_core.outline_mgr.set_today_outline(resolved, sub[1])
        if result["ok"]:
            return f"已为 {sub[0]} 注入今日大纲。"
        return f"注入失败: {result.get('error')}"

    async def _cmd_npc_outline_tomorrow(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split(maxsplit=1)
        if len(parts) < 2:
            return "用法: 注入明日大纲 名称 大纲内容"
        sub = parts[1].split(maxsplit=1)
        if len(sub) < 2:
            return "用法: 注入明日大纲 名称 大纲内容"
        resolved = self.life_core.outline_mgr.resolve_npc_id(sub[0])
        if not resolved:
            return f"未找到NPC: {sub[0]}"
        result = self.life_core.outline_mgr.set_tomorrow_outline(resolved, sub[1])
        if result["ok"]:
            return f"已为 {sub[0]} 注入明日大纲。"
        return f"注入失败: {result.get('error')}"

    async def _cmd_npc_joint_outline(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split(maxsplit=1)
        if len(parts) < 2:
            return "用法: 注入联合大纲 名称1,名称2,... 大纲内容"
        sub = parts[1].split(maxsplit=1)
        if len(sub) < 2:
            return "用法: 注入联合大纲 名称1,名称2,... 大纲内容"
        names_part = sub[0]
        outline = sub[1]
        name_list = [n.strip() for n in names_part.replace("，", ",").split(",")]
        npc_ids = []
        for name in name_list:
            nid = self.life_core.outline_mgr.resolve_npc_id(name)
            if nid:
                npc_ids.append(nid)
        if len(npc_ids) < 2:
            return "需要至少2个有效NPC。"
        result = self.life_core.outline_mgr.set_joint_outline(npc_ids, outline)
        if result["ok"]:
            npc_names = [
                npc.name for nid in npc_ids if (npc := self.life_core.npcs.get(nid))
            ]
            return f"已为 {'、'.join(npc_names)} 注入联合大纲。日记将自动协调视角。"
        return f"注入失败。"

    async def _cmd_npc_outline_view(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split()
        if len(parts) < 2:
            # 查看所有NPC的大纲状态
            lines = ["📋 大纲状态一览"]
            for npc in self.life_core.npcs.npcs():
                if npc.sub_type != "important":
                    continue
                status = (
                    "已消费"
                    if npc.today_outline_consumed
                    else "待处理"
                    if npc.today_outline
                    else "无"
                )
                td = (
                    npc.today_outline[:40] + "..."
                    if len(npc.today_outline) > 40
                    else npc.today_outline
                )
                tm = (
                    npc.tomorrow_outline[:40] + "..."
                    if len(npc.tomorrow_outline) > 40
                    else npc.tomorrow_outline
                )
                lines.append(f"  {npc.name}: 今日={status} {'| ' + td if td else ''}")
                if tm:
                    lines.append(f"    明日大纲: {tm}")
            return "\n".join(lines) if len(lines) > 1 else "没有重要NPC。"
        resolved = self.life_core.outline_mgr.resolve_npc_id(parts[1])
        if not resolved:
            return f"未找到NPC: {parts[1]}"
        result = self.life_core.outline_mgr.get_outline(resolved)
        if not result["ok"]:
            return f"未找到NPC: {parts[1]}"
        return (
            f"📋 {result['npc_name']} 的大纲\n"
            f"  今日: {result['today_outline'] or '（无）'}\n"
            f"  明日: {result['tomorrow_outline'] or '（无）'}\n"
            f"  来源: {result['outline_source'] or '（无）'}\n"
            f"  已消费: {'是' if result['today_outline_consumed'] else '否'}"
        )

    async def _cmd_npc_outline_clear(self, event: AstrMessageEvent):
        if not self.life_core:
            return "NPC分世界未初始化。"
        parts = event.message_str.strip().split()
        if len(parts) < 2:
            return "用法: 清除大纲 名称 [today|tomorrow|all]"
        resolved = self.life_core.outline_mgr.resolve_npc_id(parts[1])
        if not resolved:
            return f"未找到NPC: {parts[1]}"
        slot = parts[2] if len(parts) > 2 else "all"
        result = self.life_core.outline_mgr.clear_outline(resolved, slot)
        if result["ok"]:
            return f"已清除 {parts[1]} 的 {slot} 大纲。"
        return f"清除失败。"

    async def _cmd_activity_lib(self, event: AstrMessageEvent):
        return "活动库管理 -> 查看: 活动库 查看 [weekday|weekend], 添加: 活动库 添加 分类 模板JSON"
        # 实际实现在后续迭代中深化

    async def _cmd_npc_meet(self, event: AstrMessageEvent):
        if not self.life_core or not self.life_core.npc_meet:
            return "相遇系统未初始化。"
        parts = event.message_str.strip().split(maxsplit=1)
        if len(parts) < 2:
            return "用法: 今天去找 名称"
        resolved = self.life_core.outline_mgr.resolve_npc_id(parts[1])
        if not resolved:
            return f"未找到NPC: {parts[1]}"
        result = self.life_core.npc_meet.manual_meet(resolved)
        if not result.get("ok"):
            return f"去找 {parts[1]} 失败了。"
        return (
            f"你去找 {result['npc_name']}。\n{result['scene']}\n（该事件已被双方记住）"
        )

    async def _cmd_user_suggestion(self, event):
        """处理用户建议。"""
        text = event.message_str.strip()
        for prefix in ("建议", "我建议"):
            if text.startswith(prefix):
                text = text[len(prefix) :].strip()
                break
        if not text:
            return "你想建议什么？"
        if not self.life_core or not getattr(self.life_core, "user_interaction", None):
            return "建议系统未就绪。"
        result = self.life_core.user_interaction.process_suggestion(
            text, str(event.get_sender_id())
        )
        if result.get("accepted"):
            return f"她想了想，觉得可以。{result.get('response', '')}"
        return f"她犹豫了一下，觉得不太合适。{result.get('response', '')}"

    async def _cmd_user_gift(self, event):
        """处理用户送礼。"""
        text = event.message_str.strip()
        for prefix in ("送", "礼物"):
            if text.startswith(prefix):
                text = text[len(prefix) :].strip()
                break
        if not text:
            return "你想送什么？"
        if not self.life_core or not getattr(self.life_core, "user_interaction", None):
            return "礼物系统未就绪。"
        result = self.life_core.user_interaction.receive_gift(
            text, str(event.get_sender_id())
        )
        return result.get("response", f"你送出了{text}。她收下了，轻轻说了声谢谢。")

    async def _cmd_preset(self, event):
        """切换配置预设。"""
        text = event.message_str.strip()
        preset = text.replace("预设", "").strip()
        if preset not in ("严格", "标准", "宽松"):
            return "可选预设：严格 / 标准 / 宽松"
        try:
            from .plugin_settings import PRESETS, apply_preset

            cfg = apply_preset(preset)
            if hasattr(self, "update_runtime_config"):
                self.update_runtime_config(cfg)
            if self.life_core:
                self.life_core.apply_runtime_config(cfg)
            return f"已切换到{preset}模式。"
        except Exception as e:
            return f"切换失败: {e}"
