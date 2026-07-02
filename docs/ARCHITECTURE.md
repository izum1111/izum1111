# phrolova_life_sim 架构

> 闭合小世界 v3 核心·模块分层·数据流·关键决策

---

## 目录

- [一句话概括](#一句话概括)
- [模块分层图](#模块分层图)
- [核心数据流](#核心数据流)
- [入口：main.py → PhrolovaLifeSim](#入口mainpy--phrolovalifesim)
- [总控：life_core/system.py → LifeCoreSystem](#总控life_coresystempy--lifecoresystem)
- [执行层详解](#执行层详解)
- [子系统速查表](#子系统速查表)
- [外部桥接](#外部桥接)
- [设计原则](#设计原则)

---

## 一句话概括

```
结构化状态（世界真相）
  → 本地 RAG（叙事记忆）
  → LivingMemory（可选长期镜像）
  → Prompt（喂给 LLM）
  → 日记/聊天（输出层）
```

**先维护世界，再把弗洛洛放进去。** 不是凭空写日记，而是先迭代世界状态，再从世界快照中取材生成日记和聊天注入。

---

## 模块分层图

```
┌─────────────────────────────────────────────────┐
│  入口层 (main.py, pages_api.py, plugin_settings) │
│  PhrolovaLifeSim: 消息/日记/上下文/昵称/软禁     │
│  pages_api.py: 75+ REST 端点                      │
└─────────────────────┬───────────────────────────┘
                      │
┌─────────────────────▼───────────────────────────┐
│  总控层  life_core/system.py                     │
│  LifeCoreSystem: 所有子系统装配、tick/simulate    │
│  健康检查、备份、RAG压缩、LivingMemory同步          │
└─────────────────────┬───────────────────────────┘
          ┌───────────┴───────────┐
          │                       │
┌─────────▼──────────┐  ┌────────▼──────────────┐
│  执行层             │  │  协调层                │
│  WorldTick: 世界推进  │  │  CurrentStateEngine   │
│  DailySimulator: 模拟│  │  DiaryContextBuilder   │
│  ImpactResolver: 解析│  │  PromptBuilder         │
└─────────────────────┘  │  WorldSummarizer       │
                         │  RAGIndex               │
                         │  LivingMemoryBridge     │
                         └────────────────────────┘
                      │
┌─────────────────────▼───────────────────────────┐
│  子系统层 (23 个独立子系统)                       │
│  EconomyManager  │  GoalManager  │  NPCManager   │
│  EventEngine     │  WorkManager  │  GridMapMgr   │
│  AffectManager   │  AssetManager │  WeatherMgr   │
│  MarketManager   │  MusicManager │  SeasonMgr    │
│  LocationMgr     │  NetworkMgr   │  CrisisMgr    │
│  OpportunityMgr  │  Planner      │  Consequence  │
│  HealthManager   │  DreamGen     │  SocialLife   │
│  StoryChainMgr   │  CalendarEvent│  ...          │
└─────────────────────┬───────────────────────────┘
                      │
┌─────────────────────▼───────────────────────────┐
│  模型层  life_core/models.py                     │
│  WorldState, LifeSnapshot, CurrentSnapshot        │
│  MoodState, TimelineBlock, Goal, Asset, NPC       │
│  Opportunity, Consequence, RAGEntry, LedgerEntry  │
└─────────────────────┬───────────────────────────┘
                      │
┌─────────────────────▼───────────────────────────┐
│  基础层  life_core/storage.py, clock.py, config.py│
│  JsonStore: JSON/JSONL 原子写入                    │
│  LifeClock: 统一时间源                             │
│  config.py: 常量表（财富、价格、阈值）              │
└─────────────────────────────────────────────────┘
```

| 层次 | 模块数 | 职责 |
|------|--------|------|
| 基础层 | 3 | 没有依赖的底层：文件存储、时钟、常量 |
| 模型层 | 1 | 所有 `@dataclass` 数据类 |
| 子系统层 | 23 | 各领域独立管理自身状态 |
| 协调层 | 8 | 组装多个子系统结果 |
| 执行层 | 3 | 每日模拟和世界推进的具体执行 |
| 总控层 | 1 | LifeCoreSystem 统一装配入口 |
| 入口层 | 3 | AstrBot 插件接口 |

---

## 核心数据流

### 1. 每日世界推进 (Daily Tick)

```
LifeClock.today() 确定日期
  → WorldTick.run() 执行推进
    ├─ _deterministic_changes: 本地规则（天气/NPC移动/疲劳恢复/目标生命周期）
    └─ [可选] _parse_llm_changes: LLM 生成的变化
  → ImpactResolver.normalize_world_changes() 归一化变更
  → _apply_changes() 分发给子系统
    ├─ EconomyManager: 余额/消费
    ├─ NPCManager: NPC 故事线
    ├─ LocationManager: 地点变化
    ├─ MarketManager: 物价调整
    ├─ GoalManager: 目标进度
    ├─ AssetManager: 物品变化
    ├─ ConsequenceManager: 余韵
    └─ RAGStore.add_entry(): 写入叙事记忆
  → LifeSnapshot 保存到 data/world/daily_snapshots/YYYY-MM-DD.json
```

### 2. 日记生成 (Diary Generation)

```
DailySimulator.run()
  ├─ economy.apply_daily_baseline(): 基础消费
  ├─ events.roll_daily_events(): 随机事件
  ├─ planner.maybe_seed_opportunities(): 机会种子
  ├─ goals.advance_lifecycle(): 目标推进
  ├─ _auto_decide_opportunity(): 自动决策
  ├─ _build_timeline(): 一天的时间线
  ├─ _derive_mood(): 心情推导
  └─ _diary_seeds(): 日记素材
    ↓
  DiaryContextBuilder.build()
    ├─ _world_state(): 世界摘要
    ├─ _timeline(): 今天时间线
    ├─ _affect(): 情感积分
    ├─ _economy(): 财富流水
    ├─ _goals_and_opportunities(): 目标和机会
    ├─ _npcs(): NPC 影响
    └─ _rag(): 相关记忆
    ↓
  PromptBuilder.build_diary_prompt()
    ├─ prompts/phrolova_core.txt + diary_writer.txt
    └─ 上下文组装
    ↓
  LLM 调用 → 日记文本
  DiaryGenerator._save_entry() → data/diary/YYYY-MM-DD.json
```

### 3. 聊天状态注入 (Chat Injection)

```
每次 AstrBot 准备请求 LLM 时触发 on_llm_request
  → CurrentStateEngine.get(date, time)
    ├─ 从 LifeSnapshot 取当天 Timeline
    ├─ _block_for_time(): 匹配当前时间块
    ├─ _derive_mood(): 计算心情
    ├─ _apply_live_pressure(): 经济/疲劳压力
    └─ _public_status(): 公开状态文本
  → CurrentSnapshot 保存到 current_snapshot.json
  → PromptBuilder.build_chat_injection()
    ├─ prompts/current_chat_state.txt
    └─ 注入到 LLM 请求的 system prompt 前
```

注入内容：当前时间·地点·活动·心情·隐藏情绪·精力·经济压力·工作疲劳·语气建议·私下想法·当前目标·当前机会·相关 RAG 记忆

### 4. NPC 生命周期 (NPC Lifecycle)

```
WorldTick 执行时或维护世界时
  → NPCDiaryPipeline._tick_world_events(date)
    ├─ _move_roaming(): 漫游 NPC 随机移动
    ├─ _move_passive(): 被动 NPC 按时间移动
    ├─ _build_material(): 收集 NPC 上下文（天气/地点/关系）
    └─ NPCManager.daily_story_updates()
        ├─ _daily_event_for(): 为每个 NPC 生成每日事件
        ├─ _dialogue_for_npc(): 生成对话
        ├─ _append_storyline(): 追加到故事线
        └─ _touch_profile(): 更新 NPC 档案
  → NPCMeetSystem.should_encounter()
    ├─ 基于网格位置判断是否相遇
    └─ _generate_encounter(): 生成遭遇文本
  → OutlineManager/OutlineCoordinator
    └─ 多 NPC 叙事协调，保证日记一致性
```

---

## 入口：main.py → PhrolovaLifeSim

```
@register("phrolova_life_sim", "Phrolova", "弗洛洛的真实生活模拟与残响日记", "2.0.0")
class PhrolovaLifeSim(Star):
```

继承 AstrBot 的 `Star` 基类，是插件唯一入口。

**初始化顺序：**
1. `normalize_config()` → 合并用户配置与 DEFAULT_PLUGIN_CONFIG
2. 创建本地管理器：`VarLibManager`, `DiaryGenerator`, `ContextManager`, `ScheduleManager`, `CalendarManager`, `NicknameManager`
3. `LifeCoreSystem(data_dir, prompt_dir, context)` → v3 世界核心装配
4. `life_core.apply_runtime_config()` → 将插件配置同步给世界核心
5. `life_core.ensure_defaults()` → 补齐默认世界数据
6. `register_all_api(plugin, logger)` → 注册 75+ 个 REST 端点

**运行时钩子：**
- `on_message()` → 处理聊天指令（世界推进/日记/机会/状态查询等）
- `on_llm_request()` → 注入当前聊天状态（v3 当前状态 + 日记摘要上下文）
- `on_llm_tool_call()` → 处理 `write_phrolova_diary` / `recall_diary` LLM 工具

---

## 总控：life_core/system.py → LifeCoreSystem

```python
class LifeCoreSystem:
    def __init__(self, data_dir, prompt_dir, context):
        # 装配所有 40+ 个子系统
        self.store = JsonStore(data_dir)
        self.economy = EconomyManager(self.store)
        self.npcs = NPCManager(self.store)
        self.grid_map = GridMapManager(self.store)
        self.world_tick = WorldTick(...)
        self.simulator = DailySimulator(...)
        # ... 全部 40+ 个管理器
```

**关键方法：**

| 方法 | 功能 |
|------|------|
| `tick_and_simulate(date)` | 推进世界 + 每日模拟（一步完成） |
| `maintain_world(date)` | RAG 压缩 + 摘要 + 疲劳维护 |
| `build_world_tick_prompt(date)` | 组装 LLM 世界推进的 prompt |
| `tick_with_llm(provider, date)` | LLM 驱动的世界推进 |
| `ensure_defaults()` | 补齐所有默认数据库 |
| `health_check(repair)` | 世界完整性检查 |
| `create_backup(note)` | 创建 zip 备份 |
| `world_digest()` | 世界摘要（供前端） |
| `build_current_chat_injection(date, time)` | 聊天状态注入文本 |

---

## 执行层详解

### WorldTick (life_core/world_tick.py, 786 行)

世界推进引擎。负责一天的背景世界变化。

```python
class WorldTick:
    def run(self, date, llm_changes=None, force=False):
        # 1. 加载 WorldState
        # 2. _deterministic_changes(date, state)
        #    天气/节日/季节 -> NPC 移动/疲劳恢复
        #    目标生命周期 -> 市场/机会/消费
        # 3. [可选] _parse_llm_changes(llm_changes)
        #    JSON 解析 -> 验证结构 -> 过滤非法变更
        # 4. _apply_changes(changes, state)
        #    分发给 12+ 个子系统
        # 5. _append_history(date, changes, applied)
        # 6. 保存 state.json, world_history.json
```

**确定性变化（不依赖 LLM）：**
- 每日自然疲劳恢复
- NPC 漫游移动
- 目标生命周期推进
- 消费基线计算
- 天气滚动

**LLM 变化（可选）：**
- 背景事件和故事线
- 城市消息和小剧情
- 高价值目标的新进展
- NPC 之间的交互事件

### DailySimulator (life_core/simulator.py, 904 行)

负责生成弗洛洛当天的实际经历。

```python
class DailySimulator:
    def run(self, date, force=False) -> LifeSnapshot:
        # 1. 加载 WorldState
        # 2. apply_daily_baseline: 基础消费
        # 3. roll_daily_events: 随机事件
        # 4. maybe_seed_opportunity_candidate: 机会
        # 5. advance_goal_lifecycle: 目标推进
        # 6. _auto_decide_opportunity: 自动决策
        # 7. _build_timeline: 构建一天时间线
        # 8. _derive_mood + _food_for_mood
        # 9. _diary_seeds + _private_thought
        # 10. _rag_refs_for_snapshot
        # 11. 组装 LifeSnapshot, 保存
```

**时间线生成逻辑：**
- 从 TIMELINE_DEFAULTS 取 6 个默认时间节点（wake/noon/evening...）
- 根据天气/季节/财富/情绪调整各时段内容
- 插入工作事件、通勤、用餐、机会决策
- 插入 RAG 相关的随机锚点

### ImpactResolver (life_core/impact_resolver.py, 470 行)

负责将 LLM 输出的自由格式变更解析为标准化数据。

```python
class ImpactResolver:
    def normalize_world_changes(self, date, changes):
        # 将 LLM 输出按类型分类并限制数量
        # world_changes ≤ 5
        # direct_impacts ≤ 3
        # economic_events ≤ 3
        # opportunities ≤ 3
        # npc_updates ≤ 4
```

**限制策略：**
- 防止 LLM 一次性输出太多变化导致数据膨胀
- 超出限制的变更被丢弃并记入日志
- 权重较高的变更优先保留

---

## 子系统速查表

| 文件 | 类 | 核心职责 |
|------|-----|---------|
| `economy.py` | EconomyManager | 余额·记账·财富层级·消费温度·工作压力·月度汇总 |
| `goals.py` | GoalManager | 高价值目标生命周期（看上→犹豫→购买→满足/后悔） |
| `events.py` | EventEngine | 每日随机事件·待决选择·模板权重 |
| `work.py` | WorkManager | 短期工作机会·疲劳累积·休息保护 |
| `npc.py` | NPCManager | NPC CRUD·每日故事·对话生成·关系记录 |
| `grid_map.py` | GridMapManager | 6×6 城市网格·曼哈顿距离·NPC位置 |
| `npc_diary_pipeline.py` | NPCDiaryPipeline | NPC 日记每日生成流水线 |
| `npc_encounter.py` | NPCMeetSystem | 基于格子的 NPC 随机遭遇 |
| `npc_event_library.py` | NPCEventLibrary + DailyActivityLibrary | NPC 事件模板库·每日活动模板 |
| `npc_outline_manager.py` | OutlineManager + OutlineCoordinator | NPC 今日·明日·联合大纲·多NPC叙事协调 |
| `affect.py` | AffectManager | 多维度情感积分（安全·归属·掌控·意义·自由·活力） |
| `assets.py` | AssetManager | 重要物品获取·损耗·维修 |
| `music.py` | MusicManager | 曲目库·练习·里程碑·技能衰减 |
| `consequences.py` | ConsequenceManager | 事件余韵追踪·过期清理 |
| `crisis.py` | CrisisManager | 危机检测·紧急任务·情感影响 |
| `opportunities.py` | OpportunityManager | 限时机会·接受·拒绝·过期 |
| `planner.py` | Planner | 机会种子·未来14天规划 |
| `locations.py` | LocationManager | 地点库·变更记录·标签检索 |
| `market.py` | MarketManager | 价格指数·分类查询 |
| `weather.py` | WeatherManager | 随机天气·极端天气·户外影响 |
| `seasons.py` | SeasonManager | 24 节气·季节映射·感官线索 |
| `dreams.py` | DreamGenerator | 基于情感的梦境生成 |
| `social_life.py` | SocialLifeManager | 手机浏览·城市流言·NPC关系矩阵 |
| `network.py` | NetworkManager | 声誉·人脉渠道·人情债 |
| `story_chains.py` | StoryChainManager | 分支叙事·N步推进·动态弧线 |
| `health.py` | HealthManager + WorldHealthChecker | 眼/手/睡眠疲劳·完整性检查·备份 |
| `storage.py` | JsonStore | JSON/JSONL 原子读写·幂等操作 |
| `rag_store.py` | RAGStore | 叙事记忆 CRUD·搜索·压缩 |
| `rag_index.py` | RAGIndex | TF-IDF 倒排索引 |
| `summarizer.py` | WorldSummarizer | RAG 按类型汇总·world_digest |
| `prompt_builder.py` | PromptBuilder | 从模板文件构建 prompt |
| `diary_context.py` | DiaryContextBuilder | 组装日记生成所需的完整上下文 |
| `current_state.py` | CurrentStateEngine | 根据当前时间推导实时状态 |
| `clock.py` | LifeClock | 统一时间源（支持可注入时钟） |
| `config.py` | - | 世界常量（财富阈值·价格表·心情权重） |
| `models.py` | - | 所有 dataclass 数据模型 |
| `livingmemory_bridge.py` | LivingMemoryBridge | LivingMemory 插件检测与桥接 |
| `memory_sync.py` | WorldMemorySync | 世界 RAG → LivingMemory 同步 |
| `calendar_events.py` | CalendarEventProvider | 星期·周末·节日·节气区块 |
| `annual_rhythm.py` | - | 法定假日·节气·纪念日 |
| `user_interaction.py` | UserInteraction | 处理用户建议·收礼·触发事件 |

---

## 外部桥接

### LivingMemory 联动

```
RAGStore (本地叙事记忆)
  ↕ WorldMemorySync.sync_unsynced(limit)
  → LivingMemoryBridge.available() → 检测插件是否可用
  → LivingMemory 目标实例 → 写入长期记忆
```

- 只在日记生成后或启动时同步
- 未安装 LivingMemory 时不报错，本地 RAG 正常运作
- 同步记录保存在 `data/world/rag/livingmemory_sync.json`

### AstrBot LLM Provider

```
PhrolovaLifeSim.on_llm_request()
  → CurrentSnapshot (从 life_core 获取)
  → PromptBuilder.build_chat_injection()
  → 拼接到 ProviderRequest.extra_user_prompt 前
```

插件不强制要求特定 LLM Provider。当前状态注入会追加在每条 LLM 请求前，所有 provider 通用。

---

## 设计原则

1. **小幅·连续·可落库** — 世界变化不要每天制造大事件，要像真实生活一样渐进出细纹
2. **不做 996** — 所有工作机会是短期、专业、可拒绝的。不合适的长期压榨机会会被叙事系统处理成"拒绝"或"离开"
3. **先有世界，后有日记** — 日记不从零凭空写，而是从已存在的世界快照中取材
4. **配置分离** — 全局开关和阈值在 `_conf_schema.json` + `plugin_settings.py`。模板库在前端"事件库"页用 JSON 编辑器管理
5. **本地独立** — 不依赖外部服务。LivingMemory 是可选的增强，不是必需依赖
6. **可修复** — WorldHealthChecker 提供一键检查+修复+备份。修复前必先备份

---

## 开发参考

| 想看什么 | 去哪里 |
|----------|--------|
| 所有 Python 模块和类签名 | `../api_surface.txt` |
| 所有 import 关系 | `../dependencies.txt` |
| 每文件行数 | `../line_counts.csv` |
| 结构化 YAML 全图 | `../PROJECT_OVERVIEW.yaml` |
| v3 架构设计文档 | `../docs_v3_architecture.md` |
| 世界观设计 | `../docs_world_overview.md` |
| 配置项完整参考 | `CONFIG_REFERENCE.md` |
| API 端点完整参考 | `API_REFERENCE.md` |
| 数据文件结构 | `DATA_FILES.md` |
| 聊天命令 | `CHAT_COMMANDS.md` |
