<<<<<<< HEAD
# 弗洛洛生活模拟插件 (phrolova_life_sim)

---

<div align="center">

[![Version](https://img.shields.io/badge/version-2.4.1-blue.svg)]()
[![AstrBot](https://img.shields.io/badge/AstrBot-%E2%89%A5v4.0-green.svg)](https://github.com/AstrBotDevs/AstrBot)
[![Python](https://img.shields.io/badge/python-3.10+-yellow.svg)]()

一个以 **LLM 驱动的闭合小世界** 为核心的 AstrBot 插件。先构建一个能自己运转的生活环境（财富·工作·NPC·事件·目标·地点·天气·记忆），再把弗洛洛放进去，让她的聊天状态和日记都来自真实运转的世界快照，而不是每次对话临时编造。

[快速开始](#-快速开始) · [功能总览](#-功能总览) · [聊天指令速查](#-聊天指令速查) · [配置速查](#-配置速查)

[架构详解](docs/ARCHITECTURE.md) · [世界系统详解](docs/WORLD_SYSTEM.md) · [NPC 系统详解](docs/NPC_SYSTEM.md) · [RAG 部署指南](docs/RAG_DEPLOYMENT_GUIDE.md) · [配置项完整参考](docs/CONFIG_REFERENCE.md) · [API 端点参考](docs/API_REFERENCE.md) · [数据文件说明](docs/DATA_FILES.md) · [聊天指令参考](docs/CHAT_COMMANDS.md)

</div>

---

## ✨ 最近更新

### v2.4.1 · 2026-07-02

- 修复日记生成旧开关误阻断问题：旧随机日记生成器已删除，历史配置关闭 `world_core.use_v3_diary_generation` 时后端会继续使用 v3 世界日记。
- 增加日记生成互斥保护：前端和后端都会阻止重复并发生成，减少 Provider 限流时的额外请求。
- 日记生成现在会拒绝空内容、格式不合格或大量问号乱码的 Provider 输出，避免保存坏日记。
- 日记后的 LivingMemory 同步失败不再让已生成的日记整体失败。
- 新部署默认改为低压模式：启动补日记、LivingMemory 启动同步、日记高亮、日记后轻回复、群名片自动更新和主动性心跳默认关闭，可在前端稳定后手动开启。

### v2.4.0 · 2026-07-02

- 新增 **数据库 RAG 后端**：支持 MySQL 存储 RAG 元数据，Milvus 存储向量，服务不可用时回退 JSONL。
- 新增 **可配置 Embedding Provider**：支持 DashScope，以及 SiliconFlow/OpenAI-compatible 的 `base_url`、模型名、API Key 环境变量和向量维度配置。
- 新增 **NPC 记忆隔离基础**：RAG 记忆增加 `scope`，NPC 日记只读取自己的 `npc:{id}` scope；JSONL 回退模式也按 scope 分文件。
- 新增 **2×2 局部视野写入**：带地理信息的世界事件只镜像到附近重要 NPC 的 scope，避免角色看到全世界。
- 新增 **WorldEventLog MySQL 链路**：世界事件日志可写入/查询 MySQL，数据库不可用时回退 JSONL。
- 新增 **RAG 后端诊断**：健康检查和世界诊断会显示当前 RAG 后端状态。
- 新增 `requirements-rag.txt` 和 `scripts/rag_self_test.py`，记录数据库 RAG 可选依赖并提供 scope/2×2 自检。
- 新增 [RAG 安装、部署、配置与 NPC 自定义指南](docs/RAG_DEPLOYMENT_GUIDE.md)，覆盖依赖安装、MySQL/Milvus、Embedding、前端设置、运行验证和排障。

### v2.3.0 · 2026-07-01

- 新增 **世界事件日志**：统一记录世界事件、来源、敏感度、重要性和可见性，供日记、聊天表层和前端检索使用。
- 新增 **自我时间线**：从世界事件和每日快照构建“她今天做了什么”的可查询时间线。
- 新增 **主动性心跳**：后台周期性检查世界状态、每日分享、自动思考和静默时段，生成主动候选并写入审计日志。
- 新增 **主动候选审核**：前端可查看候选、复核、延后、丢弃，所有操作会记录到主动审计。
- 新增 **Token 成本统计**：按任务和最近调用记录 Token 消耗、错误数和调用次数。
- 新增 **世界表层诊断**：检查世界事件、时间线、主动候选、Token、快照、备份等表层数据是否健康。
- 前端 dashboard 已升级为 **赛博朋克控制台风格**，并加入世界事件、时间线、主动性、Token、诊断等新页面。

---

## ⚠️ 使用前必读

> **启动时会调用 LLM 生成日记吗？** 默认不会。`startup.generate_yesterday_diary_on_startup = false`（默认）时，启动不会自动补昨日日记；如果开启且昨天缺少日记，启动时会自动调用 LLM 生成。`automation.auto_llm_world_tick = false`（默认）时，启动不会额外调用 LLM 推进世界。

> **主动性心跳会直接发消息吗？** 不会强行绕过主动消息插件。它会生成主动上下文、候选和审计记录；真正发送仍由主动消息桥接或外部主动消息插件决定。

> **建议前期保持低压模式！** `automation.auto_llm_world_tick`、`automation.interesting_highlights_enabled`、`automation.send_casual_reply_after_diary`、`proactivity.enable_heartbeat` 默认关闭。先用手动"世界推进"和"世界日记生成"看几天结果是否稳定，确认世界观、模板库和 Provider 额度都正常后再考虑开启。

> **世界数据是本地 JSON 文件**，不和任何在线服务绑定。LivingMemory 联动是可选的增强功能，不依赖它也能运行。

> **前端显示 500？** 先看 AstrBot 日志中 API 是否注册成功。常见原因：JSON 文件手动改坏、插件初始化失败、浏览器缓存了旧 JS。处理顺序：重启 AstrBot → 刷新浏览器缓存 → 运行验证命令。

---

## 📚 文档导航

| 你想了解… | 去看这个文档 |
|-----------|-------------|
| **插件整体架构是什么？数据怎么流转？** | [架构详解](docs/ARCHITECTURE.md) |
| **财富怎么影响消费？工作会不会 996？** | [世界系统详解](docs/WORLD_SYSTEM.md) |
| **NPC 怎么运作？怎么在地图上遇到他们？** | [NPC 系统详解](docs/NPC_SYSTEM.md) |
| **数据库 RAG 怎么安装、部署、配置和验证？** | [RAG 部署指南](docs/RAG_DEPLOYMENT_GUIDE.md) |
| **某个配置项是什么意思？默认值是多少？** | [配置项完整参考](docs/CONFIG_REFERENCE.md) |
| **前端调用了哪些 API？参数怎么传？** | [API 端点参考](docs/API_REFERENCE.md) |
| **data/ 里每个文件存什么？字段含义？** | [数据文件说明](docs/DATA_FILES.md) |
| **聊天里可以发什么指令？** | [聊天指令参考](docs/CHAT_COMMANDS.md) |
| **世界设计初衷是什么？澄桥是什么？** | [世界概览](docs_world_overview.md) |
| **v3 架构当初是怎么设计的？** | [v3 架构设计文档](docs_v3_architecture.md) |
| **代码文件结构和各模块职责？** | [架构详解 § 子系统速查表](docs/ARCHITECTURE.md#子系统速查表) |

---

## 🚀 快速开始

### 安装

插件目录应放在 AstrBot 插件目录下：

```text
<AstrBot目录>\data\plugins\phrolova_life_sim
```

启动步骤：

1. 启动或重启 AstrBot
2. 确认插件列表中存在 `phrolova_life_sim`
3. 查看 AstrBot 日志中是否出现：

```text
弗洛洛 v3 世界核心初始化完成
弗洛洛模拟生活插件 Pages API 已注册
弗洛洛模拟生活插件初始化完成
```

4. 首次启动会自动补齐默认世界数据
5. 如果开启了启动推进，会推进最近几天的小世界

### 打开前端

1. 打开 AstrBot 管理端
2. 进入插件管理
3. 找到 `phrolova_life_sim`
4. 打开插件 Pages 或 WebUI 页面
5. 进入 `dashboard` 页面 → **弗洛洛生活控制台**

API 路径前缀：`/phrolova_life_sim/page/`

当前 dashboard 是一个赛博朋克风格的运维控制台，主导航包含：

- **效果展示控制台**：总览、心情、世界状态、天气、NPC、地图、日记、快照、叙事记忆、世界事件、自我时间线
- **编辑控制台**：NPC、地图、事件库、活动库、模板、日记 Prompt、变量库、日历日程、群名片等内容编辑
- **检索**：日记、RAG、NPC 故事线、快照、流水、快照对比
- **工具**：命令行、健康检查、备份、主动性、Token、运行设置、诊断信息、日记风格测试

### 推荐首次使用流程

1. 重启 AstrBot，让插件完成默认数据补齐
2. 打开前端"效果展示控制台"总览页，点击"刷新"确认数据正常
3. 打开"工具 → 健康检查"，跑一次世界数据健康检查
4. 打开"工具 → 诊断信息"，确认世界事件、时间线、主动候选和备份状态
5. 点击"推进"，生成世界变化和每日快照
6. 用 `世界日记生成 YYYY-MM-DD` 让日记从世界快照中取材
7. 到"工具 → 运行设置"确认各项配置符合预期

### 日常使用建议

- 每天启动 AstrBot 后，世界按配置自动推进最近几天
- 聊天时，插件会在 LLM 请求前注入弗洛洛的当前状态
- 想观察世界细节 → 前端看"当前状态""世界事件""时间线""NPC 档案""叙事记忆"
- 想回看某一天 → "快照浏览"页查看每日时间线·事件·流水·日记素材
- 想主动推进当天世界 → 前端点"推进日期"，或聊天发送 `世界推进`
- 想用 LLM 生成更丰富的世界变化 → `世界LLM推进`
- 想整理越来越大的记忆 → "维护世界"或 `世界维护`
- 想看主动消息为什么出现/没出现 → "工具 → 主动性"看驱动、候选和审计
- 想看模型消耗 → "工具 → Token"看 7 日 Token 统计
- 想排查数据问题 → "工具 → 健康检查"、"工具 → 诊断信息"或 `世界健康`
- 想在大改前保留当前世界 → "工具 → 备份管理"创建备份或 `世界备份 备注`

### 桌面观察窗

`desktop_window/` 是独立 Electron 桌面浮窗，可直接读取本地 `data/world` 显示最新世界状态。

```powershell
cd desktop_window
npm install
npm start
```

能力：置顶无边框浮窗·透明度·紧凑模式·鼠标穿透观察（`Alt+Shift+F` 恢复可点击）·本地读取世界数据·创建桌面备份。

---

## 📖 功能总览

### 闭合小世界

先构建一个能自己运转的世界，再把弗洛洛放进去。默认世界是"城中小村落式"双生活结构——南溪巷乡下大宅院 + 城里二十三楼小寝室，中间是澄桥剧院商场、琴房、音乐厅和旧琴坊。现代城市与町家风韵融合。

> 完整世界观 → [世界概览](docs_world_overview.md)  
> 2D 地图与地点 → [世界系统详解 § 世界观概述](docs/WORLD_SYSTEM.md#世界观概述)

### 每日世界推进

`WorldTick.run()` 推进背景世界（NPC·地点·市场·目标·物品·机会·RAG），`DailySimulator.run()` 生成弗洛洛当天实际经历（消费·事件·工作·机会决策·时间线·心情·日记素材）。可分步用确定性逻辑或 LLM 驱动。

> 详细流程 → [架构详解 § 核心数据流](docs/ARCHITECTURE.md#核心数据流)

### 财富与消费联动

余额影响经济安全感·消费温度·工作压力三个维度。钱多时更想消费·少接工作；钱少时压低消费·增加短期赚钱机会。余额被高价值目标锁住时，即使账面有钱也会主动克制消费。

> 完整机制 → [世界系统详解 § 财富系统](docs/WORLD_SYSTEM.md#财富系统)

### 不做 996

所有工作机会是**短期·专业·可拒绝**的。不合适的长期压榨机会会被叙事系统处理成"拒绝"或"离开"。疲劳系统追踪工作疲劳·精力·休息债·连续工作天数，过高时主动触发留白和休息。

> 完整机制 → [世界系统详解 § 工作系统](docs/WORLD_SYSTEM.md#工作系统)  
> 疲劳机制 → [世界系统详解 § 长期疲劳与休息](docs/WORLD_SYSTEM.md#长期疲劳与休息)

### 18 个 NPC 独立故事线

NPC 不是触发器，每个 NPC 有自己的生活节奏。独立标签·性格·关系·每日小变化。可能带来闲聊·饭邀·工作机会·城市消息·高价值目标线索或背景变化。

> 完整 NPC 系统 → [NPC 系统详解](docs/NPC_SYSTEM.md)

### 高价值目标生命周期

从"看上"→"犹豫"→"限制消费"→"预约"→"购买"→"满足/后悔"，完整追踪。例如手工红木小提琴在旧琴坊·真骨鱼·背板短诗等 RAG 记忆的铺垫下逐渐变得真实。

> 完整机制 → [世界系统详解 § 高价值目标生命周期](docs/WORLD_SYSTEM.md#高价值目标生命周期)

### 日记生成（v3）

日记不是凭空写。先推进世界快照 → 收集事实（余额·流水·目标·NPC·机会·疲劳·地点·时间线·RAG） → 组装日记上下文 → 调用 LLM 生成。每天的快照可回看。

> 流程 → [架构详解 § 日记生成](docs/ARCHITECTURE.md#2-日记生成-diary-generation)

### 聊天状态注入

每次 LLM 请求前注入当前状态：当前时间·地点·正在做的事·心情·精力·经济压力·工作疲劳·语气建议·私下想法·目标·机会·相关 RAG 记忆。不是简单的"今天开心/不开心"。

> 流程 → [架构详解 § 聊天状态注入](docs/ARCHITECTURE.md#3-聊天状态注入-chat-injection)

### 世界事件与自我时间线

世界事件日志是新一层事实表层：世界推进、日记素材、主动候选和上下文表层都可以把事实写入 `events_log/world_events.jsonl`。每条事件包含来源、日期、时间、敏感度、重要性和可见性，前端可按日期和来源检索。

自我时间线会把当天事件和快照整理成“她今天做了什么”的条目，可用于聊天追问、日记回看和前端检索。查询时会按可见性过滤，避免把私密事件暴露给不该看到的上下文。

### 上下文表层

`ContextSurface` 会把当前状态、世界事件、时间线、主动候选等整理成更薄的上下文层。它不是替代完整世界数据，而是给聊天和主动性系统提供“此刻该知道什么”的摘要入口。

### 主动性心跳与候选审核

主动性系统由心跳、候选池、复核器、额度、审计和通知桥组成。心跳会按配置检查世界驱动、静默时段、每日分享和自动思考；候选不会默认直接发送，而是先进入候选池，再由复核、外部主动消息插件或人工操作决定。

前端"工具 → 主动性"可以查看：

- 心跳状态、间隔、静默时段、每日 LLM 额度
- 最近驱动和通知日志
- 主动候选列表，可复核、延后、丢弃
- 主动审计日志，记录每次人工或自动决策

### Token 预算与 Provider 路由

Token 统计会记录后台任务、主动性、日记/世界相关 LLM 调用的次数、Token 和错误。前端"工具 → Token"可查看 7 日总量、按任务聚合和最近调用记录。`ProviderRouter` 用于在插件内部统一路由 provider 调用，`TokenBudget` 负责落库和汇总。

### 世界表层诊断

除了旧的世界健康检查，新版还提供 `world/diagnostics` 表层诊断，用于检查世界事件、当天时间线、主动候选积压、今日 Token、快照、近期日记和备份状态。前端"工具 → 诊断信息"会同时展示核心健康和世界表层健康。

### RAG 记忆与压缩

世界重要变化写入本地叙事记忆（JSONL）。供日记·聊天·世界推进使用。超过阈值时自动压缩——保留近期+高重要度记忆，压缩低价值旧记忆。

#### 数据库 RAG（可选）

默认仍使用本地 JSONL。需要 MySQL/Milvus 后端时，先在当前 AstrBot 环境安装可选依赖：

```bash
pip install -r requirements-rag.txt
```

然后在前端"工具 → 运行设置"或 `settings.json` 的 `rag_connection` 中启用数据库 RAG，并配置 MySQL/Milvus 地址、端口、用户名和数据库名。密码建议使用环境变量，例如 `PHROLOVA_MYSQL_PASSWORD`、`PHROLOVA_MILVUS_PASSWORD`。

Embedding 默认使用 DashScope，也可以改成 SiliconFlow/OpenAI-compatible：

```json
{
  "embedding_provider": "siliconflow",
  "embedding_base_url": "https://api.siliconflow.cn/v1",
  "embedding_model": "Qwen/Qwen3-Embedding-8B",
  "embedding_api_key_env": "SILICONFLOW_API_KEY"
}
```

MySQL 或 Milvus 不可用时会自动回退到 JSONL，不中断世界模拟。

配置完成后可运行自检：

```bash
python scripts/rag_self_test.py
```

该脚本使用临时目录验证 NPC scope 隔离、2×2 局部范围和附近 NPC 记忆镜像，不会改真实存档。

调试单个 NPC 记忆时，`world/rag` 支持传入 `scope=npc:<npc_id>`；默认只查询 `world` scope，避免私有 NPC 记忆混入普通 RAG 列表。

### LivingMemory 联动

可选地将本地 RAG 同步到 LivingMemory 长期记忆插件。不可用时本地 RAG 正常运行，不依赖外部服务。

### 情感积分板

六维度追踪（安全·归属·掌控·意义·自由·活力）。每天自然衰减·世界压力·事件锚点·目标影响·NPC 影响共同决定情感状态，注入到日记和聊天中。

### 网格地图与 NPC 遭遇

6×6 城市网格地图。NPC 可漫游移动。曼哈顿距离驱动基于位置的随机遭遇。ASCII 地图可在聊天中显示。

> 详细 → [NPC 系统详解 § 网格地图与移动](docs/NPC_SYSTEM.md#网格地图与移动)

### 季节与天气

24 节气 + 四季感官线索（春樱·夏蝉·秋银杏·冬细雪）。随机天气（按季节适配概率）。极端天气（暴雨·高温·台风）及余波影响户外活动。

### 音乐系统

曲目库管理·练习记录·里程碑·技能衰减。情绪向量影响日记和状态。

### 日历与日程统一

日历是三套时间系统（日常事件·多日长日程·节假日）的**总登记台**。ScheduleManager 生成多日日程（如巡演、旅居）后自动将每一天注册到 Calendar 的对应日期；删除/修改日程时自动同步。同一日期有日程覆盖时，模拟器跳过日常琐事——在外地巡演的日子不会生成"在家练琴"。日记生成会读取日程阶段、心情、偶遇提示、叙事位置。

> 详细设计 → [PRJ-009 实施方案](.opencode/plans/PRJ-009-implementation.md)
> 迁移脚本：`python scripts/migrate_schedules_to_calendar.py`

### 更多子系统

梦境生成·社交生活·故事链·限时机会·危机检测·市场物价·地点变更·健康管理·资产维护·用户交互处理。

> 全部子系统速查 → [架构详解 § 子系统速查表](docs/ARCHITECTURE.md#子系统速查表)

---

## 🔧 聊天指令速查

所有命令使用前缀匹配。完整说明见 [聊天指令参考](docs/CHAT_COMMANDS.md)。

### 世界

| 命令 | 说明 |
|------|------|
| `世界状态` | 余额·财富层级·目标·机会 |
| `当前状态 [日期] [时间]` | 弗洛洛现在在哪·做什么·心情 |
| `世界推进 [日期]` | 确定性推进（不调 LLM） |
| `世界LLM推进 [日期] [覆盖]` | LLM 驱动推进 |
| `世界维护` | RAG 压缩·摘要·疲劳维护 |
| `世界健康 [修复]` | 数据完整性检查 |
| `世界备份 [备注]` | 创建备份 zip |
| `世界快照 [日期]` | 查看某日时间线·心情·流水 |

### 日记

| 命令 | 说明 |
|------|------|
| `世界日记生成 [日期] [覆盖]` | 从快照生成日记 |
| `世界日记上下文 [日期]` | 预览生成日记会用的素材 |
| `日记今天` / `日记昨天` | 查看日记 |
| `日记日期 YYYY-MM-DD` | 指定日期日记 |
| `日记搜索 关键词` | 搜索日记 |

### 财富与机会

| 命令 | 说明 |
|------|------|
| `财富状态` | 余额·消费温度·工作压力 |
| `财富流水 [日期]` | 账单流水 |
| `机会列表 [状态]` | active/accepted/declined/expired |
| `机会接受 ID [备注]` | 接受机会 |
| `机会放弃 ID [备注]` | 放弃机会 |

### 世界选择

| 命令 | 说明 |
|------|------|
| `世界选择列表` | 待决选择 |
| `世界选择 选择ID 选项ID` | 做出选择 |

### 日历和日程

日历是事件+日程的总登记台，日程会自动同步到日历。

| 命令 | 说明 |
|------|------|
| `日历 [YYYY-MM]` | 查看日历（含日程条目） |
| `今日日程` | 今天日历事件 |
| `世界规划日程 [日期] [天数] [写入]` | 未来规划 |
| `日程生成 [年月] [条数]` | 从模板自动生成日程（同步到日历） |
| `日程列表` | 查看所有长日程 |
| `日程删除 日程ID` | 删除日程（同步清日历） |

### 前端新增页面与 API

这些能力主要在前端使用，也可由插件 Pages API 调用。

| 页面 | 主要 API | 说明 |
|------|----------|------|
| 效果展示 → 世界事件 | `world/events` | 按日期/来源查看世界事件日志 |
| 效果展示 → 时间线 | `world/timeline` | 查询当天自我时间线 |
| 工具 → 主动性 | `proactivity/status` · `proactivity/tick` · `world/proactive_candidate_action` | 查看心跳、驱动、候选和审计，手动触发或处理候选 |
| 工具 → Token | `world/token_usage` | 查看 7 日 Token 消耗、按任务聚合和最近调用 |
| 工具 → 诊断信息 | `world/diagnostics` | 查看世界表层计数和问题 |
| 工具 → 运行设置 | `config/runtime` | 读取/保存运行配置 |

### 其他

| 命令 | 说明 |
|------|------|
| `弗洛洛帮助` | 命令列表 |
| `世界自动LLM 开/关` | 自动 LLM 推进开关 |
| `世界记忆同步` | 同步 LivingMemory |
| `上下文查看` / `上下文统计` | 对话上下文 |

---

## ⚙️ 配置速查

全局配置在 `_conf_schema.json` + `plugin_settings.py`，前端"设置"页可编辑。

| 配置域 | 关键项 | 默认值 |
|--------|--------|--------|
| `world_core` | 状态注入·v3 日记 | 均开启 |
| `startup` | 启动推进天数·补日记·同步记忆 | 2·开启·开启 |
| `automation` | 自动 LLM 推进 | **关闭**（推荐前期保持关闭） |
| `proactivity` | 主动心跳·自动思考·每日分享·静默时段·主动 LLM 上限 | 开启·30分钟·7天·开启·22-8点·3次 |
| `economy` | 基础金额·舒适基准·安全储备·富有阈值 | 100k·100k·60k·200k |
| `simulation` | NPC·目标·机会·随机事件 | 均开启 |
| `fatigue` | 疲劳阈值·恢复强度·最大连续工作 | 0.72·0.08·3天 |
| `rag` | 压缩阈值·保留数·重要度 | 260·140·0.78 |
| `npc_soulmap` | NPC 聊天对象画像·自动捕获·注入条数 | 开启·开启·6 |
| `pages` | 允许写入·RAG/NPC 显示条数 | 开启·16·18 |

3 个预设：`strict`（严格）·`standard`（标准，默认）·`relaxed`（宽松）。

> 全部 30+ 配置项详解 → [配置项完整参考](docs/CONFIG_REFERENCE.md)  
> 世界常量（价格表·心情权重·变更上限）→ [配置项完整参考 § 世界常量](docs/CONFIG_REFERENCE.md#世界常量)

---

## 📁 项目结构

```
phrolova_life_sim/
├── main.py                    ← AstrBot 插件入口 · PhrolovaLifeSim(Star)
├── pages_api.py               ← 80+ REST 端点
├── plugin_settings.py         ← 配置合并·预设·辅助函数
│
├── life_core/ (60 模块)       ← 独立于 AstrBot 的世界核心
│   ├── system.py              ← LifeCoreSystem — 总控装配
│   ├── world_tick.py          ← WorldTick — 每日世界推进
│   ├── simulator.py           ← DailySimulator — 每日生活模拟
│   ├── current_state.py       ← CurrentStateEngine — 实时状态推导
│   ├── world_event_log.py     ← WorldEventLog — 世界事件日志
│   ├── self_timeline.py       ← SelfTimeline — 自我时间线
│   ├── context_surface.py     ← ContextSurface — 聊天/主动上下文表层
│   ├── proactivity_loop.py    ← ProactivityLoop — 主动性心跳
│   ├── proactive_candidate.py ← ProactiveCandidateStore — 主动候选池
│   ├── proactive_review.py    ← ProactiveReviewer — 候选复核
│   ├── proactive_quota.py     ← ProactiveQuota — 主动额度
│   ├── proactive_audit.py     ← ProactiveAudit — 主动审计
│   ├── notification_bridge.py ← NotificationBridge — 主动通知桥
│   ├── token_budget.py        ← TokenBudget — Token 记录与统计
│   ├── provider_router.py     ← ProviderRouter — LLM provider 路由
│   ├── health_check.py        ← WorldDiagnostics — 世界表层诊断
│   ├── migrations.py          ← 数据版本迁移
│   ├── economy.py             ← EconomyManager — 财富系统
│   ├── goals.py               ← GoalManager — 高价值目标
│   ├── events.py              ← EventEngine — 随机事件
│   ├── work.py                ← WorkManager — 工作·疲劳
│   ├── npc.py                 ← NPCManager — NPC 管理
│   ├── grid_map.py            ← GridMapManager — 6×6 网格地图
│   ├── npc_diary_pipeline.py  ← NPCDiaryPipeline — NPC 日记流水线
│   ├── npc_encounter.py       ← NPCMeetSystem — NPC 遭遇
│   ├── npc_event_library.py   ← 事件模板库·活动库
│   ├── npc_outline_manager.py ← 大纲管理·叙事协调
│   ├── affect.py              ← AffectManager — 情感积分板
│   ├── assets.py              ← AssetManager — 资产管理
│   ├── music.py               ← MusicManager — 音乐系统
│   ├── weather.py             ← WeatherManager — 天气
│   ├── seasons.py             ← SeasonManager — 24 节气
│   ├── rag_store.py           ← RAGStore — 叙事记忆
│   ├── prompt_builder.py      ← PromptBuilder — 模板渲染
│   ├── storage.py             ← JsonStore — 原子存储
│   ├── models.py              ← 所有 dataclass 数据模型
│   ├── config.py              ← 世界常量
│   └── ...                    ← 其余 20+ 模块
│
├── prompts/                   ← LLM 提示词模板 (14 个文件)
│   ├── phrolova_core.txt / _v2.txt
│   ├── diary_writer.txt / _v2.txt
│   ├── current_chat_state.txt / _v2.txt
│   ├── world_tick.txt
│   ├── npc_update.txt / _v2.txt
│   ├── dialogue_guide.txt
│   ├── phrases_reference.txt
│   ├── sensory_guide.txt
│   ├── opportunity_gen.txt
│   └── npc/
│
├── pages/dashboard/           ← WebUI 管理面板
│   ├── index.html
│   └── assets/ (app.js · style.css) ← 赛博朋克 dashboard
│
├── desktop_window/            ← Electron 桌面观察窗
│   ├── main.js · preload.js
│   ├── renderer/ (app.js · style.css)
│   └── package.json
│
├── data/                      ← 所有持久化数据
│   ├── world/                 ← v3 世界核心数据
│   ├── diary/                 ← 日记 JSON
│   ├── var_libs/              ← 30+ 变量库
│   └── ...
│
├── docs/                      ← 结构化文档
├── personality_types/         ← 8 种性格类型说明
├── docs_v3_architecture.md    ← 设计文档（保留）
├── metadata.yaml              ← 插件元数据
├── _conf_schema.json          ← 配置表单 schema
└── PROJECT_OVERVIEW.yaml      ← 项目结构化全景图（自动生成）
```

> 完整项目结构 → [架构详解](docs/ARCHITECTURE.md)  
> 代码统计 → `PROJECT_OVERVIEW.yaml`（可能滞后；当前 `life_core/` 约 60 个 Python 模块）

---

## ❓ 常见问题

### 前端显示 500

1. 重启 AstrBot
2. 刷新浏览器缓存
3. 查看 AstrBot 日志确认 API 注册成功
4. 运行健康检查：`世界健康`
5. 打开"工具 → 诊断信息"，看 `world/diagnostics` 是否提示事件、时间线、快照或备份问题
6. 如果是某个 JSON 损坏，优先修复该文件而不是删除整个 `data/world`

### 前端样式还是旧版

浏览器可能缓存了旧 JS/CSS。处理顺序：

1. 在 AstrBot 管理端刷新插件 Pages
2. 浏览器强制刷新（Windows 通常是 `Ctrl+F5`）
3. 重启 AstrBot
4. 确认 `pages/dashboard/assets/style.css` 已包含 `Cyberpunk operations skin`

### 日记生成失败

常见原因：provider 不可用、当天快照损坏、日记已存在且未指定覆盖。

```
世界日记上下文 YYYY-MM-DD    ← 先检查素材
世界日记生成 YYYY-MM-DD 覆盖 ← 重试
```

### 什么时候用"世界健康 修复"

- 前端某个模块一直 500
- 手动编辑过 JSON 后不确定有没有写坏
- RAG JSONL 或快照疑似损坏
- 模板库有重复 ID 或缺失 ID

建议先 `世界健康`（只读检查），确认有结构问题再用 `世界健康 修复`。修复前会先备份异常文件。

### LivingMemory 不可用是不是错误

不是。本地 RAG 可以独立运行。LivingMemory 是可选增强。系统会提示不可用但不会影响本地世界和日记。

### 主动性心跳为什么没发消息

主动性心跳默认先生成驱动、候选、通知和审计，不会强行直接发群消息。检查顺序：

1. 前端"工具 → 主动性"看心跳是否运行
2. 看是否处于静默时段（默认 22:00-08:00）
3. 看每日主动 LLM 额度是否用完
4. 看候选是否被复核器延后或丢弃
5. 确认主动消息桥或外部主动消息插件是否可用

### Token 统计为什么为空

只有经过插件内部 `ProviderRouter` / `TokenBudget` 记录的任务才会出现在统计里。刚启动或没有后台 LLM 调用时为空是正常的。可先生成日记、运行主动性心跳或执行世界 LLM 推进，再查看"工具 → Token"。

### 红木小提琴这类目标怎么出现

属于高价值目标库 (`data/world/goals/templates.json`)。世界更新时按概率生成或推进。红木小提琴还有旧琴坊·真骨鱼·背板短诗等 RAG 种子记忆作为铺垫。

### 财富流水为什么感觉不够多

世界更新日志来自世界 tick 和每日模拟。旧数据不会自动补成详细日志。想产生更多日志：点"推进日期"·发 `世界推进`·确认模拟开关都打开。

### 桌面浮窗怎么运行

```powershell
cd desktop_window
npm install
npm start
```

首次运行需要安装 Electron 依赖。浮窗本地读取 `data/world/`，即使没开前端也能显示最新世界状态。

---

## 🛠 验证命令

在插件目录运行：

```powershell
python -m compileall life_core main.py pages_api.py
python -m json.tool _conf_schema.json
node --check pages/dashboard/assets/app.js
```

---

## 开发备注

- 插件主入口：`main.py`
- v3 世界核心：`life_core/system.py`
- 世界推进：`life_core/world_tick.py`
- 每日模拟：`life_core/simulator.py`
- 当前状态：`life_core/current_state.py`
- 经济系统：`life_core/economy.py`
- NPC：`life_core/npc.py`
- 目标：`life_core/goals.py`
- 事件：`life_core/events.py`
- 工作：`life_core/work.py`
- RAG：`life_core/rag_store.py`
- 世界事件：`life_core/world_event_log.py`
- 自我时间线：`life_core/self_timeline.py`
- 主动性：`life_core/proactivity_loop.py`
- 主动候选：`life_core/proactive_candidate.py`
- 主动审计：`life_core/proactive_audit.py`
- Token 统计：`life_core/token_budget.py`
- 世界表层诊断：`life_core/health_check.py`
- Pages API：`pages_api.py`
- 前端：`pages/dashboard/`
- 配置 schema：`_conf_schema.json`

**原则：**
- 世界变化要小幅·连续·可落库
- 新设定优先绑定已有 NPC·地点·物品·机会·组织
- 不要每天制造大事件
- 不要让弗洛洛被长期工作吞掉
- 日记要记录生活，不要把结构化字段逐条罗列出来

---

## 与最初需求的对应关系

| 原始需求 | 状态 | 实现 |
|---------|------|------|
| A 基础金钱约十万，低于减消费加赚钱，高于减工作加消费 | ✅ | `life_core/economy.py`·`DailySimulator`·`WorkManager` |
| B 富有时提升消费欲望，减少工作 | ✅ | 消费温度·财富阈值·规划器 |
| C 贫穷时压低消费，增加短期工作，保留想去演出 | ✅ | 经济安全感·工作压力·目标阻力·机会决策 |
| D 永远不做 996 | ✅ | 工作模板约束·疲劳保护·影响解析 |
| E 写日记思考余额·日程·演出·高价值目标 | ✅ | v3 日记上下文·目标生命周期·RAG |
| F 事件增/减金钱 | ✅ | 每日事件库·财富流水 |
| G 写完日记主动回复 | ⏸️ 延后 | 需要后续接 AstrBot 主动回复能力 |
| H 工作事件和工作变动 | ✅ | 工作机会库·限时机会·世界选择 |