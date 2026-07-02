# 数据文件说明

> 完整数据目录结构·每个文件的字段·读写方式

---

## 目录

- [顶层数据目录](#顶层数据目录)
- [v3 世界 (data/world/)](#v3-世界)
- [变量库 (data/var_libs/)](#变量库)
- [日记 (data/diary/)](#日记)
- [对话上下文 (data/context/)](#对话上下文)
- [日程 (data/schedule/)](#日程)

---

## 顶层数据目录

```
data/
├── calendar.json              ← 日历事件列表
├── event_library.json         ← 旧事件库（已迁移到 data/world/events/）
├── holidays.json              ← 节假日数据
├── schedule_templates.json    ← 日程模板库
├── context/
│   └── conversations.json     ← 对话上下文记录
├── diary/
│   └── YYYY-MM-DD.json        ← 每日日记
├── schedule/
│   └── evt_YYYYMMDDHHMMSS.json ← 日程事件
├── var_libs/
│   ├── weather.json           ← 天气变量库
│   ├── food.json              ← 食物变量库
│   ├── mood.json              ← 心情变量库
│   ├── places.json            ← 地点变量库
│   ├── names.json             ← 人名变量库
│   ├── items.json             ← 物品变量库
│   ├── events.json            ← 事件变量库
│   ├── career.json            ← 职业变量库
│   ├── ... (30+ 个库文件)
│   └── ...json
└── world/                      ← v3 闭合世界（见下节）
```

---

## v3 世界

```
data/world/
├── state.json                 ← 世界主状态
├── settings.json              ← 世界内部设置
├── current_snapshot.json      ← 当前聊天状态快照
├── world_history.json         ← 世界推进历史日志
├── daily_activity_library.json ← 每日活动模板
│
├── daily_snapshots/           ← 每日生活快照
│   └── YYYY-MM-DD.json
│
├── affect/                    ← 情感积分板
│   ├── state.json             ← 当前情感状态
│   └── history.json           ← 情感历史
│
├── assets/                    ← 重要物品
│   ├── assets.json            ← 物品列表
│   └── maintenance_log.json   ← 维护/损坏记录
│
├── backups/                   ← 备份目录
│   └── manual_YYYYMMDD_HHMMSS.zip
│
├── consequences/              ← 后果与余韵
│   ├── active.json            ← 当前活跃余韵
│   └── history.json           ← 历史余韵
│
├── economy/                   ← 财富系统
│   ├── ledger.json            ← 财富流水
│   ├── budgets.json           ← 预算分配
│   └── monthly_summary.json   ← 月度汇总
│
├── events/                    ← 事件系统
│   ├── templates.json         ← 每日事件模板 (47条)
│   ├── history.json           ← 事件历史
│   └── pending_choices.json   ← 待决选择
│
├── food/                      ← 食物模板
│   └── templates.json
│
├── goals/                     ← 目标系统
│   ├── templates.json         ← 高价值目标模板 (15条)
│   ├── goals.json             ← 当前目标
│   ├── goal_history.json      ← 目标历史
│   └── lifecycle_log.json     ← 生命周期日志
│
├── grid_map/                  ← 网格地图
│   └── grid_map.json          ← 6×6 网格 + 建筑数据
│
├── holidays/                  ← 节日事件
│   └── events.json
│
├── locations/                 ← 地点系统
│   ├── locations.json         ← 地点库
│   └── changes.json           ← 地点变化记录
│
├── market/                    ← 市场
│   ├── prices.json            ← 当前价格指数
│   └── history.json           ← 价格变化历史
│
├── npcs/                      ← NPC 系统
│   ├── npcs.json              ← NPC 数据（当前 18 个）
│   ├── profiles.json          ← NPC 档案
│   ├── storylines.json        ← NPC 故事线
│   ├── daily_story_log.json   ← NPC 每日故事日志
│   └── relationships.json     ← NPC 关系矩阵
│
├── npc_diary/                 ← NPC 日记
│   └── npc_{id}/
│       └── YYYY-MM-DD.json
│
├── npc_events/                ← NPC 事件模板库
│   ├── npc_fish_events.json
│   ├── npc_liang_events.json
│   ├── npc_quan_events.json
│   ├── npc_yumo_events.json
│   ├── npc_general_shu_events.json
│   └── npc_all_night_sleeper_events.json
│
├── opportunities/             ← 机会系统
│   ├── active.json            ← 当前机会
│   ├── accepted.json          ← 已接受
│   ├── declined.json          ← 已放弃
│   └── expired.json           ← 已过期
│
├── rag/                       ← RAG 叙事记忆
│   ├── entries.jsonl          ← 叙事记忆条目 (JSONL)
│   ├── entries_archive.jsonl  ← 压缩归档
│   ├── index.json             ← TF-IDF 倒排索引
│   ├── summaries.json         ← 记忆摘要
│   ├── compactions.json       ← 压缩日志
│   └── livingmemory_sync.json ← LivingMemory 同步记录
│
├── weather/                   ← 天气
│   └── events.json            ← 天气事件记录
│
└── work/                      ← 工作系统
    ├── templates.json         ← 工作机会模板 (18条)
    ├── fatigue_state.json     ← 疲劳状态
    ├── fatigue_history.json   ← 疲劳历史
    └── rest_log.json          ← 休息日志
```

---

## 核心文件字段说明

### `state.json`

世界主状态。EconomyManager 管理的权威状态文件。

```json
{
  "current_date": "2026-06-26",
  "last_world_tick": "2026-06-26",
  "balance": 105000,
  "financial_security": 0.65,
  "spending_temperature": 0.60,
  "work_pressure": 0.35,
  "work_fatigue": 0.22,
  "energy": 0.72,
  "reputation": 0.75,
  "autonomy_need": 0.30,
  "consumption_mood": "normal",
  "budgets": { "living": 35000, "art": 25000, "travel": 15000, "reserve": 60000 },
  "market_indices": { "food": 1.0, "transport": 1.0, ... }
}
```

### `daily_snapshots/YYYY-MM-DD.json`

LifeSnapshot — 一天的结构化记录。

```json
{
  "date": "2026-06-26",
  "timestamp": "...",
  "world_state": { ... },        // 当天 WorldState 副本
  "timeline": [                   // 时间线
    {
      "time": "08:20",
      "location": "南溪巷大宅院",
      "activity": "起床、煮茶、看余额",
      "mood": "平和",
      "description": "在坪庭里喝了一口茉莉花茶..."
    },
    ...
  ],
  "mood_state": {                 // 心情
    "base_mood": "专注",
    "surface_mood": "平静",
    "hidden_mood": null,
    "energy": 0.72,
    "financial_pressure": 0.25,
    "work_fatigue": 0.22
  },
  "ledger_entries": [...],        // 当天流水
  "events": [...],                // 当天事件
  "goals": [...],                 // 当天目标状态
  "opportunities": [...],         // 当天机会
  "npc_impacts": [...],          // NPC 影响
  "diary_seeds": [...],           // 日记素材
  "rag_refs": [...],              // RAG 引用
  "private_thought": "...",       // 私下想法
  "music_practice": {...},        // 音乐练习
  "weather": "晴",
  "season": "夏",
  "holiday": null
}
```

### `ledger.json`

财富流水（JSON 数组）。

```json
[
  {
    "id": "led_...",
    "date": "2026-06-26",
    "amount": -68.0,
    "category": "living",
    "sub_category": "meal",
    "description": "中午在巷口小馆吃了一碗面",
    "balance_after": 104932.0
  },
  ...
]
```

### `rag/entries.jsonl`

叙事记忆（每行一个 JSON）。

```json
{
  "id": "rag_...",
  "date": "2026-06-26",
  "kind": "event",
  "title": "鱼宝在荷塘边发现了一窝小鸟",
  "text": "下午鱼宝兴冲冲跑来大宅院...",
  "tags": ["npc", "nature", "daily"],
  "refs": { "npc_id": "npc_fish", "location": "荷塘" },
  "importance": 0.45
}
```

### `npcs/npcs.json`

NPC 数据（JSON 数组）。

```json
[
  {
    "id": "npc_fish",
    "name": "鱼宝",
    "tags": ["孩子", "好奇", "玩耍", "南溪巷"],
    "location": "0,0",
    "schedule": "上学日上学，放学后在巷子里...",
    "role": "邻居小孩",
    "personality": "好奇·活泼·喜欢小动物",
    "relation_to_phrolova": "喜欢找弗洛洛玩，叫她鱼姐",
    "current_state": "开心",
    "importance": 0.7,
    "roaming": true,
    "passive_movement": false
  },
  ...
]
```

---

## 变量库

`data/var_libs/` 下有 30+ 个 JSON 文件，每个对应一个变量库：

| 文件 | 内容 |
|------|------|
| `weather.json` | 天气描述 |
| `food.json` | 食物名称·描述 |
| `mood.json` | 心情描述词 |
| `places.json` | 地点名称·描述 |
| `names.json` | 人名 |
| `items.json` | 日常物品 |
| `events.json` | 事件片段 |
| `career.json` | 职业名称 |
| `activities.json` | 活动描述 |
| `anecdotes.json` | 轶事片段 |
| `city_vibes.json` | 城市氛围 |
| `concert.json` | 演出场景 |
| `disasters.json` | 灾难描述 |
| `encounters.json` | 邂逅场景 |
| `epic.json` | 叙事片段 |
| `forgotten_objects.json` | 被遗忘的物品 |
| `late_night_moments.json` | 深夜时刻 |
| `organizations.json` | 组织名称 |
| `rehearsal_tales.json` | 排练故事 |
| `seasonal_reflections.json` | 季节感悟 |
| `sleep.json` | 睡眠状态 |
| `street_observations.json` | 街头观察 |
| `thoughts.json` | 思考片段 |
| `time_events.json` | 时间事件 |
| `war.json` | 战争场景 |
| ... | ... |

每个变量库都是一个 JSON 数组：

```json
[
  { "value": "...", "type": "...", "desc": "..." },
  ...
]
```

> **注意：** 变量库不再作为日记事实源。v3 日记生成使用 WorldSnapshot + RAG。变量库只保留给手动素材管理和历史数据查看。

---

## 日记

`data/diary/YYYY-MM-DD.json`：

```json
{
  "date": "2026-06-26",
  "content": "六月二十六日。晴。\n\n...",
  "metadata": {
    "generated_at": "2026-06-26T14:30:00",
    "world_snapshot_date": "2026-06-26",
    "llm_provider": "...",
    "version": "v3"
  }
}
```

## 对话上下文

`data/context/conversations.json`：

```json
[
  {
    "role": "user",
    "content": "...",
    "timestamp": 1719400000.0,
    "metadata": { "user_name": "某某" }
  },
  {
    "role": "assistant",
    "content": "...",
    "timestamp": 1719400005.0,
    "metadata": {}
  }
]
```

## 日程

`data/schedule/evt_YYYYMMDDHHMMSS_xxx.json`：

```json
{
  "event_id": "evt_20260603205529_477",
  "name": "短巡演",
  "event_type": "巡演",
  "start_date": "2026-06-26",
  "days": 3,
  "plans": [
    { "date": "2026-06-26", "phase": "出行", "description": "..." },
    { "date": "2026-06-27", "phase": "演出", "description": "..." },
    { "date": "2026-06-28", "phase": "返回", "description": "..." }
  ],
  "template_id": "...",
  "created_at": "..."
}
```
