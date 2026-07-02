# API 端点参考

> 75+ REST 端点·路径·参数·说明

---

## 目录

- [路径前缀](#路径前缀)
- [日记 (6)](#日记)
- [变量库 (3)](#变量库)
- [日历 (4)](#日历)
- [日程 (3)](#日程)
- [世界状态 (20)](#世界状态)
- [世界模板 (12)](#世界模板)
- [NPC 与地图 (15)](#npc-与地图)
- [世界动作 (8)](#世界动作)
- [其他 (2)](#其他)
- [内部辅助函数](#内部辅助函数)

---

## 路径前缀

所有 API 注册在以下前缀下：

```
/phrolova_life_sim/page/
```

完整 URL 示例：`/phrolova_life_sim/page/world/state`

> 不同 AstrBot 版本的静态 Pages 入口 URL 可能不同。以管理端展示的插件 Pages 地址为准。

---

## 日记

### `GET diary/dates`

返回所有有日记的日期列表。

```
Response: ["2026-06-01", "2026-06-02", ...]
```

### `GET diary/read?date=YYYY-MM-DD`

读取指定日期的日记。

| 参数 | 必需 | 说明 |
|------|------|------|
| `date` | 否 | 日期，默认今天 |

```
Response: { "date": "2026-06-01", "content": "...", "metadata": {...} }
```

### `GET diary/search?q=关键词`

搜索日记内容。

| 参数 | 必需 | 说明 |
|------|------|------|
| `q` | 否 | 搜索关键词 |

```
Response: [{ "date": "2026-06-01", "content": "...", "metadata": {...} }, ...]
```

### `POST diary/delete`

删除指定日期的日记。

```json
Body: { "date": "2026-06-01" }
Response: { "ok": true }
```

### `POST diary/delete_many`

批量删除日记。

```json
Body: { "dates": ["2026-06-01", "2026-06-02"] }
Response: { "ok": true, "deleted": 2 }
```

### `POST diary/clear`

清空所有日记。

```json
Body: {}
Response: { "ok": true, "deleted": 5 }
```

---

## 变量库

### `GET varlibs/list`

列出所有变量库及其条目数。

```
Response: { "天气": 30, "食物": 45, "心情": 28, ... }
```

### `GET varlibs/view?lib=库名`

查看指定变量库的内容。

| 参数 | 必需 | 说明 |
|------|------|------|
| `lib` | 是 | 变量库名称 |

```
Response: [{ "value": "阳光明媚", "type": "weather", "desc": "" }, ...]
```

### `POST varlibs/manage`

增删改变量库条目。

```json
Body: {
  "action": "add" | "remove" | "edit",
  "lib": "天气",
  "index": 0,
  "item": { "value": "暴风雨", "type": "weather" }
}
Response: { "ok": true }
```

---

## 日历

### `GET calendar/view?year=2026&month=6`

查看指定月份的日历。

| 参数 | 必需 | 说明 |
|------|------|------|
| `year` | 否 | 年，默认当前年 |
| `month` | 否 | 月，默认当前月 |

```
Response: { "year": 2026, "month": 6, "days": [{ "date": "2026-06-01", "events": [...] }, ...] }
```

### `POST calendar/manage`

管理日历事件（添加/删除）。

```json
Body: {
  "action": "add" | "remove",
  "date": "2026-06-01",
  "name": "演出",
  "description": "城东小音乐厅晚场"
}
Response: { "ok": true }
```

### `POST calendar/clear`

清空所有日历事件。

### `POST calendar/delete_many`

批量删除指定日期的日历事件。

---

## 日程

### `GET schedule/list`

列出所有日程。

```
Response: [{ "event_id": "evt_...", "name": "...", "start_date": "...", "end_date": "..." }, ...]
```

### `GET schedule/detail?event_id=evt_xxx`

查看指定日程的详情。

| 参数 | 必需 | 说明 |
|------|------|------|
| `event_id` | 是 | 日程 ID |

### `POST schedule/delete`

删除指定日程。

```json
Body: { "event_id": "evt_xxx" }
Response: { "ok": true }
```

---

## 世界状态

### `GET world/state`

世界状态总览（余额·安全性·疲劳·目标·机会·余韵）。

```
Response: {
  "current_date": "2026-06-26",
  "balance": 105000,
  "wealth_band": "正常",
  "financial_security": 0.65,
  "spending_temperature": 0.60,
  "work_pressure": 0.35,
  "work_fatigue": 0.22,
  "reputation": 0.75,
  "goals": [...],
  "opportunities": [...],
  "consequences": [...]
}
```

### `GET world/current`

当前世界快照（当前时间弗洛洛在哪·做什么·心情）。

```
Response: {
  "now": "2026-06-26 14:30",
  "location": "城南琴房",
  "activity": "练习小提琴",
  "public_status": "练习中",
  "mood_state": { "base_mood": "专注", "surface_mood": "平静", "hidden_mood": null },
  "energy": 0.72,
  "financial_pressure": 0.25,
  "work_fatigue": 0.22,
  "tone_guidance": "温和但有点疲倦",
  "private_thought": "这把红木小提琴的声音越来越好了...",
  "active_goals": [...],
  "active_opportunities": [...]
}
```

### `GET world/snapshot?date=YYYY-MM-DD`

查看指定日期的每日快照。

### `GET world/snapshot_dates`

列出所有已有快照的日期。

### `GET world/ledger?date=YYYY-MM-DD`

查看指定日期的财富流水。

| 参数 | 必需 | 说明 |
|------|------|------|
| `date` | 否 | 日期，不传返回最近 12 条 |

### `GET world/goals`

列出所有目标。

### `GET world/goal_lifecycle?limit=30`

查看目标生命周期变化日志。

### `GET world/assets`

列出所有重要物品。

### `GET world/npcs`

列出所有 NPC 及其当前状态。

### `POST world/npc_update`

更新 NPC 信息（如改名）。

```json
Body: { "npc_id": "npc_fish", "name": "小余" }
Response: { "ok": true, "npc": {...} }
```

### `GET world/npc_storylines?npc_id=xxx&limit=50`

查看指定 NPC 的故事线。

### `GET world/npc_profile?npc_id=xxx&limit=40`

查看指定 NPC 的完整档案。

### `GET world/fatigue?limit=30`

查看工作疲劳历史。

### `GET world/opportunities?status=active`

查看机会列表。

| 参数 | 必需 | 说明 |
|------|------|------|
| `status` | 否 | `active`/`accepted`/`declined`/`expired` |

### `GET world/choices`

查看所有待决世界选择。

### `GET world/summary`

世界摘要（RAG 按类型统计·目标摘要·疲劳·消费）。

### `GET world/update_log?limit=30`

世界更新日志（世界推进历史）。

### `GET world/rag?q=关键词&limit=20`

搜索 RAG 叙事记忆。

| 参数 | 必需 | 说明 |
|------|------|------|
| `q` | 否 | 搜索关键词 |
| `limit` | 否 | 返回条数，默认 20 |

### `GET world/weather_today?date=YYYY-MM-DD`

获取指定日期的天气。

### `GET world/weather_forecast?days=7`

获取未来 N 天的天气预报。

| 参数 | 必需 | 说明 |
|------|------|------|
| `days` | 否 | 天数，默认 7 |

### `GET nickname/status`

返回当前和最近使用的群昵称。

---

## 世界模板

### `GET events/templates`

每日事件模板列表（返回 data/world/events/templates.json）。

### `GET world/event_templates`

世界事件模板列表。

### `POST world/event_template_save`

保存世界事件模板。

```json
Body: { "template": { "id": "...", "weight": 10, ... } }
```

### `POST world/event_template_delete`

删除世界事件模板。

### `GET world/work_templates`

工作机会模板列表。

### `POST world/work_template_save`

保存工作机会模板。

### `POST world/work_template_delete`

删除工作机会模板。

### `GET world/goal_templates`

高价值目标模板列表。

### `POST world/goal_template_save`

保存高价值目标模板。

### `POST world/goal_template_delete`

删除高价值目标模板。

---

## NPC 与地图

### `GET npc/map`

获取 NPC 地图（ASCII + 结构化数据）。

### `GET npc/grid?coord=0,0`

查看指定网格坐标的详细信息。

### `GET npc/important_list`

获取重要 NPC 列表。

### `POST npc/important_add`

添加重要 NPC。

### `POST npc/important_toggle`

切换 NPC 的重要标记。

### `POST npc/outline_set`

设定 NPC 大纲。

```json
Body: {
  "npc_id": "npc_fish",
  "slot": "today" | "tomorrow",
  "outline": "今天鱼宝放学后会去荷塘边..."
}
```

### `GET npc/outline_get?npc_id=xxx`

查询 NPC 当前大纲。

### `POST npc/outline_clear`

清除 NPC 大纲。

### `POST npc/outline_set_joint`

设定多 NPC 联合大纲。

```json
Body: {
  "npc_ids": ["npc_fish", "npc_yumo"],
  "outline": "放学后一起在荷塘边..."
}
```

### `POST npc/add_building`

在网格中添加建筑。

```json
Body: {
  "coord": "3,2",
  "name": "新咖啡馆",
  "purpose": "休息·会客",
  "indoor": true
}
```

### `GET npc/diary_read?npc_id=xxx&date=YYYY-MM-DD`

读取指定 NPC 的日记。

### `GET npc/event_lib?npc_id=xxx&category=daily`

查看 NPC 事件模板库。

| 参数 | 必需 | 说明 |
|------|------|------|
| `npc_id` | 否 | NPC ID |
| `category` | 否 | `daily`/`special`，默认全部 |

### `POST npc/event_lib_save`

保存 NPC 事件模板。

### `POST npc/event_lib_delete`

删除 NPC 事件模板。

### `GET activity_lib?category=weekday`

查看通用每日活动模板。

| 参数 | 必需 | 说明 |
|------|------|------|
| `category` | 否 | `weekday`/`weekend`，默认 `weekday` |

### `POST activity_lib_save`

保存活动模板。

### `POST activity_lib_delete`

删除活动模板。

---

## 世界动作

> 写入类操作需要 `pages.allow_world_actions = true`。

### `POST config/runtime`

读取或写入运行时配置。

```json
// 读取
Body: { "action": "get" }

// 写入
Body: {
  "action": "set",
  "config": { "world_core": { "enable_current_state_injection": true } }
}
```

### `POST world/opportunity_action`

接受或拒绝机会。

```json
Body: {
  "action": "accept" | "decline",
  "opportunity_id": "opp_xxx",
  "note": "备注（可选）"
}
```

### `POST world/choice_resolve`

解决世界选择。

```json
Body: {
  "choice_id": "ch_xxx",
  "option_id": "opt_xxx"
}
```

### `POST world/tick_action`

手动推进世界（当前日期）。

```json
Body: { "date": "2026-06-26" }
Response: { "ok": true, "tick": {...}, "snapshot": {...} }
```

### `POST world/maintain_action`

维护世界（RAG 压缩·摘要·疲劳维护）。

### `POST world/health`

世界数据健康检查。

```json
// 只读检查
Body: {}

// 修复
Body: { "repair": true }
```

### `POST world/backups`

备份管理。

```json
// 创建备份
Body: { "create": true, "note": "大改前备份" }

// 列出备份
Body: { "limit": 30 }
```

### `POST world/npc_update_action`

通过前端更新 NPC（等效于 `world/npc_update`）。

---

## 其他

### `GET nickname/status`

获取当前群昵称状态。

### `GET config/runtime` (等同于 `POST config/runtime` with `action: "get"`)

获取当前运行时配置。

---

## 内部辅助函数

注册在 `register_all_api()` 内但不直接暴露为 Web API：

| 函数 | 功能 |
|------|------|
| `_life_core()` | 获取 LifeCoreSystem 实例 |
| `_runtime_config()` | 获取运行时配置 |
| `_world_actions_allowed()` | 检查是否允许写入 |
| `_blocked_world_action()` | 返回被阻止操作的错误响应 |
| `_wrap_handler(handler)` | 包装 handler 添加统一错误处理 |

> API 实现文件 → `../pages_api.py` (1,645 行)
