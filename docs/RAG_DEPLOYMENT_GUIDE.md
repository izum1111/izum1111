# RAG 部署指南

本文档简要说明如何部署 phrolova_life_sim 插件的数据库 RAG 组件。

---

## 1. 前置条件

- 安装 [Docker Desktop](https://www.docker.com/products/docker-desktop/)。
- 安装 Python 依赖：

```powershell
pip install -r requirements-rag.txt
```

---

## 2. 启动服务

进入 `docker` 目录，将 `.env.example` 复制为 `.env` 并按需修改密码和 API Key：

```powershell
cd docker
copy .env.example .env
docker compose up -d
```

等待所有容器健康就绪（`docker compose ps` 确认状态为 healthy）。

---

## 3. 配置插件

在 AstrBot 前端打开 `弗洛洛生活控制台 → 工具 → 运行设置`，设置以下配置项：

| 配置项 | 值 |
|--------|-----|
| `rag_connection.enabled` | 开启 |
| `rag_connection.mysql_host` | `localhost` |
| `rag_connection.mysql_port` | `3306` |
| `rag_connection.mysql_user` | `root` |
| `rag_connection.mysql_database` | `phrolova_rag` |
| `rag_connection.milvus_host` | `localhost` |
| `rag_connection.milvus_port` | `19530` |
| `rag_connection.embedding_provider` | `dashscope` 或 `siliconflow` |
| `rag_connection.embedding_model` | 对应模型名 |

密码推荐使用环境变量，不必填入 JSON 配置。

---

## 4. 设置 API Key

设置 Embedding 所需的 API Key 环境变量：

```powershell
$env:DASHSCOPE_API_KEY="sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
# 或
$env:SILICONFLOW_API_KEY="sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
```

保存后重启 AstrBot 使环境变量和配置生效。

---

## 5. 验证

打开前端 `工具 → 诊断信息`，查看 `RAG 后端` 状态：

| 显示 | 含义 |
|------|------|
| `jsonl` | 数据库 RAG 未启用或不可用 |
| `mysql` | MySQL 可用，Milvus/Embedding 不可用 |
| `mysql+milvus` | MySQL、Embedding、Milvus 全部可用 |

目标状态是 `mysql+milvus`。也可以运行自检脚本：

```powershell
python scripts\rag_self_test.py
```
