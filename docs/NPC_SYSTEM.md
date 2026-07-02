# NPC 子系统

> 18 个 NPC·独立故事线·网格地图·遭遇系统·事件库·大纲协调

---

## 目录

- [NPC 列表](#npc-列表)
- [NPC 数据结构](#npc-数据结构)
- [每日故事线生成](#每日故事线生成)
- [网格地图与移动](#网格地图与移动)
- [NPC 遭遇系统](#npc-遭遇系统)
- [NPC 事件模板库](#npc-事件模板库)
- [NPC 大纲管理](#npc-大纲管理)
- [NPC 档案](#npc-档案)
- [NPC 关系](#npc-关系)
- [前端交互](#前端交互)

---

## NPC 列表

默认 18 个 NPC。每个 NPC 有自己的状态·标签·关系和每日小变化。

| ID | 名称 | 类型 | 常驻地点 | 标签 |
|----|------|------|---------|------|
| npc_fish | 鱼宝 | 邻居小孩 | 南溪巷·荷塘·田地 | 孩子·好奇·玩耍 |
| npc_ma | 马叔 | 小卖部老板 | 南溪巷·马叔小卖部 | 邻居·消息源·闲谈 |
| npc_quan | 泉叔 | 老邻居 | 南溪巷·田地 | 种菜·老故事·长辈 |
| npc_liang | 梁姨 | 邻居 | 南溪巷·荷塘 | 做饭·照顾·闲聊 |
| npc_yumo | 雨墨 | 学生 | 巷口小学·南溪巷 | 孩子·学小提琴·认真 |
| npc_zhen | 真骨鱼 | 制琴师 | 旧琴坊 | 手工琴·木材·匠人 |
| npc_shu_general | 舒老师 | 指挥·教师 | 城东小音乐厅·城南琴房 | 专业·严格·机会源 |
| npc_all_night_sleeper | 眠叔 | 神秘大叔 | 城里二十三楼 | 夜间活动·故事·慵懒 |
| 其余 NPC... | ... | ... | ... | ... |

> 完整 NPC 数据 → `data/world/npcs/npcs.json`

### NPC 的作用

- 一句邻里闲聊
- 一顿饭的邀请
- 一个短工作机会
- 一个城市消息
- 一个高价值目标的新细节
- 一个待处理世界选择
- 一段不重要但让世界更活的背景变化

NPC **不是**只为弗洛洛服务的触发器。每个 NPC 有自己的生活节奏。

---

## NPC 数据结构

```python
@dataclass
class NPC:
    id: str              # 唯一 ID
    name: str            # 显示名（可改名）
    tags: list[str]      # 标签（用于匹配事件和语境）
    location: str        # 当前所在网格坐标
    schedule: str        # 日常活动描述
    role: str            # 社会角色
    personality: str     # 性格描述
    relation_to_phrolova: str  # 与弗洛洛的关系描述
    current_state: str   # 当前状态
    importance: float    # 重要度 0–1
    roaming: bool        # 是否漫游 NPC
    passive_movement: bool  # 是否被动移动（非主动漫游）
```

---

## 每日故事线生成

> `life_core/npc.py` · NPCManager.daily_story_updates()

```
每天世界推进时：
  对每个 NPC:
    1. _daily_event_for(npc, date, state)
       ├─ 按 NPC 标签匹配事件模板
       ├─ 按权重随机选择
       └─ 返回 {text, importance, tags, affects_phrolova?}
    2. _dialogue_for_npc(npc, date, event)
       └─ 生成贴合 NPC 性格的对话/描述文本
    3. _emotional_state_for_npc(npc, event)
       └─ 计算该 NPC 当前情绪状态
    4. _append_storyline(npc_id, record)
       └─ 追加到 storylines.json
    5. _touch_profile(npc, date, record)
       └─ 更新 NPC 档案
```

### 影响弗洛洛的方式

NPC 事件可能间接影响弗洛洛：

- NPC 的行为被写入世界快照的 npc_impacts
- 通过 RAG 进入聊天上下文
- 作为机会的中介（熟人介绍工作/推荐物品）
- 作为目标的信息源（真骨鱼提到好木材）

---

## 网格地图与移动

> `life_core/grid_map.py` · GridMapManager

### 网格结构

```
6×6 城市网格，每个单元格是一个 GridCell
```

| 坐标 | 名称 | 类型 | 建筑 |
|------|------|------|------|
| (0,0) | 南溪巷入口 | residential | 马叔小卖部 |
| (0,1) | 南溪巷大宅院 | residential | 弗洛洛家·坪庭 |
| (0,2) | 晒谷坪 | public | 长桌 |
| (1,0) | 小荷塘 | nature | 凉亭 |
| (1,1) | 小田地 | nature | - |
| (1,2) | 后山入口 | nature | 小径 |
| (2,0) | 巷口小学 | education | 教学楼·操场 |
| (2,1) | 旧琴坊 | craft | 真骨鱼工坊 |
| (3,0) | 澄桥剧院商场 | commercial | 剧院·超市 |
| (3,1) | 二十三楼小寝室 | residential | 弗洛洛城市公寓 |
| (4,0) | 城南琴房 | music | 琴房楼 |
| (4,1) | 城东小音乐厅 | music | 音乐厅 |
| (5,0) | 二十三楼下夜市 | commercial | 酒吧街 |

### 漫游 NPC 移动

```python
GridMapManager.move_random_adjacent(npc_id):
    从当前坐标随机移动到相邻格子
    → 曼哈顿距离 = 1
    → 不支持斜角移动
    → 有些格子有特殊属性（室内/室外/过夜可停留）
```

漫游 NPC（`roaming = true`）：每天随机移动 1 步。
固定 NPC（`roaming = false`）：只在 trigger 事件时切换位置。

### 移动时间估计

```python
GridMapManager.walk_time_estimate(coord_a, coord_b):
    曼哈顿距离 × 约 15 分钟/格
```

### ASCII 地图

`GridMapManager.render_ascii_map()` 可在聊天中输出文本地图，显示所有 NPC 当前位置。

---

## NPC 遭遇系统

> `life_core/npc_encounter.py` · NPCMeetSystem

### 触发条件

```python
NPCMeetSystem.should_encounter(phrolova_coord, npc_coords, date):
    如果在同一格子 → 100% 遇到
    如果在相邻格子 → 概率触发（60%+）
    如果在同一区域（residential/commercial/nature）→ 低概率（20%）
```

### 遭遇内容

```python
_generate_encounter(coord, guaranteed):
    从该格子的 encounter_pool 取 NPC
    → 生成简短遭遇文本：
      "在[地点]碰到了[NPC名]，[一句话互动描述]"
    → 写入 RAG 记忆
    → 返回给聊天注入
```

### 显式召唤

聊天指令 `遇到 NPC名` 可以手动触发与指定 NPC 的遭遇。

---

## NPC 事件模板库

> `life_core/npc_event_library.py` · NPCEventLibrary

每个 NPC 有独立的事件模板 JSON 文件。

### 模板结构

```json
{
  "templates": {
    "daily": [
      {
        "id": "npc_fish_daily_01",
        "weight": 10,
        "template": "{name}在{location}{action}",
        "importance": 0.3,
        "affects_phrolova": true,
        "weather_tags": ["sunny"],
        "weekday_tags": ["weekend"]
      }
    ],
    "special": [...]
  }
}
```

### 模板文件

| 文件 | 对应 NPC |
|------|---------|
| `data/world/npc_events/npc_fish_events.json` | 鱼宝 |
| `data/world/npc_events/npc_liang_events.json` | 梁姨 |
| `data/world/npc_events/npc_quan_events.json` | 泉叔 |
| `data/world/npc_events/npc_yumo_events.json` | 雨墨 |
| `data/world/npc_events/npc_general_shu_events.json` | 舒老师 |
| `data/world/npc_events/npc_all_night_sleeper_events.json` | 眠叔 |

### 每日活动模板

`DailyActivityLibrary` 提供通用活动模板：

```python
daily_activity.sample(weekday) → {"activity": "...", "location": "...", ...}
daily_activity.sample_weekday()  # 工作日
daily_activity.sample_weekend()  # 周末
```

---

## NPC 大纲管理

> `life_core/npc_outline_manager.py` · OutlineManager + OutlineCoordinator

### 概要

大纲系统允许手动或系统自动设定 NPC 的当日行为框架。

### OutlineManager

```python
outline_mgr.set_today_outline(npc_id, "今天{name}会去旧琴坊送材料")
outline_mgr.set_tomorrow_outline(npc_id, "明天{name}在荷塘边...")
outline_mgr.set_joint_outline(["npc_fish", "npc_yumo"], "鱼宝和雨墨放学后一起...")
outline_mgr.get_outline(npc_id)           # 查询大纲
outline_mgr.clear_outline(npc_id)         # 清除大纲
```

### OutlineCoordinator

```python
coordinator.build_coordinated_prompt(npc_ids, date, context):
    为多个 NPC 生成协调叙事 prompt
    → 确保 NPC 之间的互动在日记中一致
    → 返回结构化 multi-npc prompt 块

coordinator.validate_consistency(diaries, npc_ids):
    事后检查多个 NPC 同一天的日记是否矛盾
    → 如果 A 说和 B 一起吃饭，但 B 说在另一个地方 → 标记不一致
```

---

## NPC 档案

> `data/world/npcs/profiles.json`

每个 NPC 有独立档案，包含：

| 字段 | 说明 |
|------|------|
| 基础信息 | 姓名·角色·性格·与弗洛洛的关系 |
| 外观描述 | 年龄·体型·常用穿着 |
| 说话风格 | 语气·常用词·方言 |
| 最近动态 | 自动更新最近 5 条故事线记录 |
| 与弗洛洛的互动记录 | 最近对话·礼物·帮助事件 |
| 社会关系 | 与其他 NPC 的关系强度 |

前端可以查看和编辑 NPC 档案。改名不会删除 NPC 的故事线，会同步更新主要档案中的显示名。

---

## NPC 关系

> `data/world/npcs/relationships.json`

记录 NPC 之间的关系：

```json
{
  "npc_fish": {
    "npc_yumo": 0.8,    // 鱼宝 → 雨墨：好友
    "npc_ma": 0.6,       // 鱼宝 → 马叔：熟悉
    "npc_liang": 0.7     // 鱼宝 → 梁姨：喜欢（经常给零食）
  }
}
```

关系值 -1 到 +1。由 SocialLifeManager 维护：

```python
social_life.update_relation(npc_a, npc_b, delta)
social_life.relation_impact(npc_id, all_npcs)
```

---

## 前端交互

### NPC 页面功能

| 功能 | 说明 |
|------|------|
| 查看 NPC 列表 | 当前所有 NPC 及其核心信息 |
| 查看 NPC 档案 | 完整档案·最近动态·互动记录 |
| 查看 NPC 故事线 | 最近 N 条（可配） |
| 修改 NPC 姓名 | 同步更新档案和故事线 |
| NPC 地图 | ASCII 或可视化网格地图 |
| NPC 日记 | 按日期查看特定 NPC 的日记 |
| NPC 事件库 | 编辑每个 NPC 的事件模板 |
| 活动库 | 通用每日活动模板管理 |
| 大纲设定 | 设定 NPC 今天/明天/联合大纲 |
| 添加建筑 | 在指定格子添加建筑物 |

### API 端点

| 端点 | 功能 |
|------|------|
| `world/npcs` | NPC 列表 |
| `world/npc_update` | 更新 NPC |
| `world/npc_storylines` | NPC 故事线 |
| `world/npc_profile` | NPC 档案 |
| `npc/map` | NPC 地图 |
| `npc/grid` | 网格详情 |
| `npc/important_list` | 重要 NPC |
| `npc/important_add` | 添加重要 NPC |
| `npc/outline_set` | 设定大纲 |
| `npc/outline_get` | 获取大纲 |
| `npc/outline_clear` | 清除大纲 |
| `npc/outline_set_joint` | 联合大纲 |
| `npc/add_building` | 添加建筑 |
| `npc/diary_read` | 读取 NPC 日记 |
| `npc/event_lib` | NPC 事件库 |
| `npc/event_lib_save` | 保存事件模板 |
| `npc/event_lib_delete` | 删除事件模板 |
| `activity_lib` | 活动库 |
| `activity_lib_save` | 保存活动模板 |
| `activity_lib_delete` | 删除活动模板 |

> 完整 API 文档 → `API_REFERENCE.md`
