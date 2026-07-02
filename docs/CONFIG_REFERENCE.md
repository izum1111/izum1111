# 配置项完整参考

> 所有配置项·默认值·取值范围·影响说明

---

## 目录

- [配置文件位置](#配置文件位置)
- [配置结构概览](#配置结构概览)
- [world_core — 世界核心与聊天注入](#world_core)
- [startup — 启动行为](#startup)
- [automation — 自动推进](#automation)
- [economy — 财富系统](#economy)
- [simulation — 世界模拟模块](#simulation)
- [fatigue — 长期疲劳与休息](#fatigue)
- [rag — RAG 压缩与摘要](#rag)
- [schedule — 每日时间线](#schedule)
- [limits — 每日生成上限](#limits)
- [pages — 前端面板](#pages)
- [配置预设 (Presets)](#配置预设)
- [世界常量 (life_core/config.py)](#世界常量)

---

## 配置文件位置

```
_conf_schema.json         ← 描述配置项的类型、默认值、提示文字（供前端渲染表单）
plugin_settings.py        ← 运行时的 DEFAULT_PLUGIN_CONFIG + 辅助函数
life_core/config.py       ← 世界常量（财富阈值·价格表·心情权重等）
```

插件初始化时 `normalize_config()` 会把用户配置与 `DEFAULT_PLUGIN_CONFIG` 做 `deep_merge`。

前端"设置"页和后端 `_conf_schema.json` 使用同一批字段。

---

## 配置结构概览

| 域 | 配置项数 | 说明 |
|----|---------|------|
| `world_core` | 2 | 控制 v3 世界注入和日记生成 |
| `startup` | 4 | 启动时自动推进和同步行为 |
| `automation` | 2 | LLM 自动世界推进 + 写完日记主动回复 |
| `economy` | 4 | 财富系统核心阈值 |
| `simulation` | 4 | 各子模块的启用开关 |
| `fatigue` | 7 | 疲劳保护阈值 |
| `rag` | 6 | RAG 记忆压缩策略 + 搜索/存储参数 |
| `schedule` | 6 | 每日时间线各时段的时间节点 |
| `limits` | 5 | 每日世界推进各类变化的最大生成数量 |
| `pages` | 3 | 前端面板读写控制 |

---

## world_core

控制 v3 闭合世界是否参与聊天状态注入和日记生成。

### `enable_current_state_injection`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 开启后，每次 LLM 回复前会注入弗洛洛当前地点、正在做的事、心情、经济压力、疲劳、目标和相关世界记忆 |

### `use_v3_diary_generation`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 日记是否使用 v3 世界快照生成；关闭后**不会生成日记**，旧随机日记生成器已删除 |

---

## startup

控制插件启动时自动推进、补日记和同步 LivingMemory 的行为。

### `startup_tick_days`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `2` |
| 建议范围 | `1–7` |
| 说明 | 插件启动时自动推进最近 N 天世界状态。默认 2 表示昨天和今天 |

### `generate_yesterday_diary_on_startup`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 如果昨天没有日记，启动时自动生成 |

### `sync_livingmemory_on_startup`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 启动时是否把未同步的世界 RAG 记忆写入 LivingMemory |

### `livingmemory_sync_limit`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `20` |
| 建议范围 | `5–50` |
| 说明 | 每次启动或日记生成后最多同步多少条世界记忆 |

---

## automation

### `auto_llm_world_tick`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `false` |
| 说明 | 开启后，插件启动时当天可额外调用一次 LLM 世界推进。**会消耗模型请求** |

> **建议**：前期先关闭，手动看几天结果稳定后再考虑开启。

### `send_casual_reply_after_diary`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 写完日记后是否在最近活跃的会话里发送一句话。主动回复功能尚未完整接入 AstrBot 主动回复系统，建议先保持开启 |

---

## economy

### `base_balance`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `100000` |
| 说明 | 弗洛洛初始/默认持有金额（元） |

### `comfort_balance`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `100000` |
| 说明 | 舒适生活参考线。余额低于该值会启动谨慎消费模式 |

### `safety_reserve`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `60000` |
| 说明 | 心理安全储备金额。目标购买和消费约束会参考它 |

### `wealthy_balance`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `200000` |
| 说明 | 富有阈值。达到后消费欲望提高，工作安排减少 |

---

## simulation

控制每日迭代中哪些系统参与运行。关闭后不删除已有数据，只暂停新增变化。

### `enable_npc_daily_storylines`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | NPC 每天小幅变化，并可能间接影响弗洛洛 |

### `enable_goal_lifecycle`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 高价值目标经历：看上→犹豫→限制消费→预约→购买→满足/后悔 |

### `enable_auto_opportunity_choice`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 每日模拟时根据财富·疲劳·欲望·压力主动接受/放弃/搁置机会 |

### `enable_daily_random_events`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 触发彩票、援助、意外损耗等结构化随机事件 |

---

## fatigue

控制疲劳保护阈值。弗洛洛**永远不会被模拟成长期 996**。

### `rest_fatigue_threshold`

| 属性 | 值 |
|------|-----|
| 类型 | `float` |
| 默认值 | `0.72` |
| 建议范围 | `0.55–0.90` |
| 说明 | 工作疲劳达到该值时触发休息保护 |

### `rest_energy_threshold`

| 属性 | 值 |
|------|-----|
| 类型 | `float` |
| 默认值 | `0.28` |
| 建议范围 | `0.15–0.45` |
| 说明 | 精力低于该值时触发休息保护 |

### `rest_debt_threshold`

| 属性 | 值 |
|------|-----|
| 类型 | `float` |
| 默认值 | `0.68` |
| 建议范围 | `0.40–1.20` |
| 说明 | 休息债达到该值时触发休息保护 |

### `max_work_streak`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `3` |
| 说明 | 连续工作达到该天数后触发留白 |

### `natural_recovery_quality`

| 属性 | 值 |
|------|-----|
| 类型 | `float` |
| 默认值 | `0.08` |
| 说明 | 普通日常恢复降低疲劳的幅度 |

### `forced_recovery_quality`

| 属性 | 值 |
|------|-----|
| 类型 | `float` |
| 默认值 | `0.26` |
| 说明 | 触发休息保护时的恢复幅度 |

### `deep_recovery_quality`

| 属性 | 值 |
|------|-----|
| 类型 | `float` |
| 默认值 | `0.34` |
| 说明 | 疲劳或休息债很高时的深度恢复幅度 |

---

## rag

### `enable_rag_compaction`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 维护世界时保留近期和高重要度记忆，压缩低价值旧记忆 |

### `compact_max_entries`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `260` |
| 说明 | RAG 记忆超过该条数时开始压缩 |

### `compact_keep_recent`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `140` |
| 说明 | 压缩时无条件保留最近多少条记忆 |

### `compact_min_importance`

| 属性 | 值 |
|------|-----|
| 类型 | `float` |
| 默认值 | `0.78` |
| 建议范围 | `0.50–0.95` |
| 说明 | 旧记忆重要性达到该值时仍会保留 |

> 压缩只在"维护世界"时执行。如果 RAG 条数不多，维护世界会更新摘要但不会压缩。

### `rag_max_results`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `6` |
| 建议范围 | `4–20` |
| 说明 | 每次搜索叙事记忆最多返回多少条 |

### `rag_entry_char_limit`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `900` |
| 建议范围 | `400–2000` |
| 说明 | 写入叙事记忆时单条文本超过该长度会截断 |

---

## schedule

控制每日模拟时各时段的时间节点。修改后次日才能完全体现。

### `wake`

| 属性 | 值 |
|------|-----|
| 类型 | `string` (`HH:MM`) |
| 默认值 | `08:20` |
| 说明 | 起床时间。周末会自动延后约 25 分钟 |

### `morning_start`

| 属性 | 值 |
|------|-----|
| 类型 | `string` (`HH:MM`) |
| 默认值 | `09:00` |
| 说明 | 上午时段开始时间，影响早晨练习时段 |

### `noon`

| 属性 | 值 |
|------|-----|
| 类型 | `string` (`HH:MM`) |
| 默认值 | `12:00` |
| 说明 | 中午时间，影响午餐时段 |

### `afternoon`

| 属性 | 值 |
|------|-----|
| 类型 | `string` (`HH:MM`) |
| 默认值 | `14:00` |
| 说明 | 下午开始时间，影响休息和工作时段 |

### `evening`

| 属性 | 值 |
|------|-----|
| 类型 | `string` (`HH:MM`) |
| 默认值 | `18:30` |
| 说明 | 傍晚时间，影响晚间活动和返家时段 |

### `night`

| 属性 | 值 |
|------|-----|
| 类型 | `string` (`HH:MM`) |
| 默认值 | `22:30` |
| 说明 | 夜晚时间，一日时间线的终点 |

---

## limits

限制每天世界推进时各类变化的最大生成数量。防止 LLM 一次性输出太多导致数据膨胀。边界建议 1–10。

### `world_changes`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `5` |
| 说明 | 每天最多生成多少条背景世界变化 |

### `direct_impacts`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `3` |
| 说明 | 每天最多多少条变化直接影响弗洛洛的财富、物品、状态 |

### `economic_events`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `3` |
| 说明 | 每天最多多少条经济相关事件 |

### `opportunities`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `3` |
| 说明 | 每天最多生成多少条限时机会 |

### `npc_updates`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `4` |
| 说明 | 每天最多更新多少个 NPC |

---

## pages

### `allow_world_actions`

| 属性 | 值 |
|------|-----|
| 类型 | `bool` |
| 默认值 | `true` |
| 说明 | 前端是否允许接受/拒绝机会、处理选择、推进日期、维护世界。关闭后前端只读 |

### `default_rag_limit`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `16` |
| 建议范围 | `5–50` |
| 说明 | 前端叙事记忆默认读取条数 |

### `default_npc_story_limit`

| 属性 | 值 |
|------|-----|
| 类型 | `int` |
| 默认值 | `18` |
| 建议范围 | `5–50` |
| 说明 | 前端 NPC 故事线默认读取条数 |

---

## 配置预设

`plugin_settings.py` 提供了 3 个预设配置文件：

### `strict` — 严格模式

```python
{
    "economy": {"base_balance": 80000, "comfort_balance": 50000, "safety_reserve": 40000},
    "fatigue": {"rest_fatigue_threshold": 0.55, "rest_energy_threshold": 0.18, "rest_debt_threshold": 0.48, "max_work_streak": 2},
    "rag": {"compact_max_entries": 180, "compact_min_importance": 0.82},
    "limits": {"world_changes": 3, "direct_impacts": 2, "opportunities": 2},
    "automation": {"auto_llm_world_tick": False, "send_casual_reply_after_diary": False},
}
```

适合希望弗洛洛更谨慎管理金钱、更快休息的场景。

### `standard` — 标准模式（默认）

```python
{
    "economy": {"base_balance": 100000, "comfort_balance": 60000, "safety_reserve": 60000},
    "fatigue": {"rest_fatigue_threshold": 0.62, "rest_energy_threshold": 0.25, "rest_debt_threshold": 0.58, "max_work_streak": 3},
    "rag": {"compact_max_entries": 260, "compact_min_importance": 0.78},
    "limits": {"world_changes": 5, "direct_impacts": 3, "opportunities": 3},
    "automation": {"auto_llm_world_tick": False, "send_casual_reply_after_diary": True},
}
```

平衡模式，适合大多数日常使用。

### `relaxed` — 宽松模式

```python
{
    "economy": {"base_balance": 150000, "comfort_balance": 80000, "safety_reserve": 80000},
    "fatigue": {"rest_fatigue_threshold": 0.72, "rest_energy_threshold": 0.32, "rest_debt_threshold": 0.72, "max_work_streak": 4},
    "rag": {"compact_max_entries": 400, "compact_min_importance": 0.7},
    "limits": {"world_changes": 7, "direct_impacts": 4, "opportunities": 5},
    "automation": {"auto_llm_world_tick": True, "send_casual_reply_after_diary": True},
}
```

适合希望弗洛洛更自由消费、更多休息、自动推进的场景。

---

## 世界常量

`life_core/config.py` 中的硬编码常量（不通过 `_conf_schema.json` 暴露，需直接修改源码）：

### 财富层级

| 层级 | 余额范围（元） |
|------|---------------|
| 贫穷 | 0 – 10,000 |
| 紧张 | 10,000 – 30,000 |
| 谨慎 | 30,000 – 80,000 |
| 正常 | 80,000 – 130,000 |
| 宽裕 | 130,000 – 200,000 |
| 富有 | 200,000 – 10,000,000 |

### 基础价格表

| 项目 | 价格（元） |
|------|-----------|
| 简餐 | 28 |
| 普通一餐 | 68 |
| 餐厅就餐 | 220 |
| 茶或咖啡 | 32 |
| 地铁 | 6 |
| 短途出租车 | 42 |
| 雨天打车 | 75 |
| 火车票 | 360 |
| 演出票 | 680 |
| 酒店一晚 | 420 |
| 小提琴弦 | 260 |
| 乐器小修 | 900 |
| 乐器大修 | 6,000 |
| 乐谱 | 120 |

### 每日变更限制

| 类别 | 上限 |
|------|------|
| `world_changes` | 5 |
| `direct_impacts` | 3 |
| `economic_events` | 3 |
| `opportunities` | 3 |
| `npc_updates` | 4 |

### 心情权重

| 因子 | 权重 |
|------|------|
| 经济压力 | 0.25 |
| 工作疲劳 | 0.25 |
| 余韵 | 0.18 |
| 当前活动 | 0.20 |
| 目标 | 0.12 |

### 默认时间线

| 节点 | 时间 |
|------|------|
| 起床 | 08:20 |
| 上午开始 | 09:00 |
| 中午 | 12:00 |
| 下午 | 14:00 |
| 傍晚 | 18:30 |
| 夜晚 | 22:30 |
