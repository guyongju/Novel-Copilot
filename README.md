# Novel Copilot

面向网文作者的 **AI 责编 / 故事圣经 / 预写工作台**。

导入旧稿后，系统会自动分章、抽取人物/宗门/地点/功法/伏笔，建立可检索的“故事圣经”；之后可以：

- 用自然语言查设定（带章节引用）
- 做一致性体检（死人复现、境界倒退、伏笔超期、重复句）
- 管理伏笔账本与大纲节拍
- 在新章前生成 **写作 brief + 2 份预写草稿 + 审稿意见**，人工确认后入库

模型层默认走 **硅基流动 OpenAI 兼容 API**；没有 API Key 时自动进入 **mock 模式**，不联网也能把全流程跑通。

---

## 1. 功能

| 模块 | 能力 |
|---|---|
| 书库 | 上传 .txt/.md、粘贴导入、清洗、分章、断点重跑 |
| 故事圣经 | 角色、宗门/势力、地点、功法、物品、关系、按章状态 |
| 设定问答 | 单跳事实 / 关系 / 聚合统计 / 跨章推理；引用校验；资料不足拒答 |
| 伏笔账本 | 埋设章节、状态、超期提醒 |
| 一致性体检 | 死亡角色复现、境界倒退、伏笔超期、重复句、死亡未标记 |
| 大纲 | 章级节拍卡（目标/冲突/转折/钩子） |
| 预写 | 可选大纲提示 → Planner 出 brief → Writer 并行 2 稿 → Reviewer 打分 → 定向修订 → 人工确认 |
| 多 Agent 入口 | Supervisor 图按任务路由到 QA / 体检 / 导入 |

---

## 2. 架构

```
Web (原生 HTML/JS)
        │
FastAPI (app/api.py)
        │
LangGraph 编排
  ├─ Supervisor Graph        按 task 路由
  ├─ Ingest Graph            分章 → Send 并行抽取 → 合并入库
  ├─ QA Graph                意图路由 → 事实/关系/聚合/推理 → 引用校验
  ├─ Health Graph            规则扫描 → 复核 → 报告
  └─ Prewrite Graph          brief → 并行草稿 → 评审 → 修订 → interrupt 人工确认
        │
LangChain Tools (app/tools.py)
  ├─ search_scenes           混合检索
  ├─ get_entity_state        按章状态
  └─ list_open_threads       未回收伏笔
        │
Services
  ├─ repo.py / db.py         SQLite 故事圣经
  ├─ extraction.py           规则抽取（人物/宗门/地点/功法/伏笔/状态）
  ├─ retrieval.py            混合检索（关键词 + 向量 + 实体加权重排）
  ├─ rules.py                一致性规则
  └─ llm.py                  SiliconFlow：chat / embedding / rerank；无 Key 走 mock
        │
SQLite + 文件向量（MVP）
```

> LangChain 负责“工具/模型接口”（`app/tools.py` 的 `@tool`），LangGraph 负责“流程/状态/并行/人工卡点”。


### 为什么是“编排式”而不是“Agent 自由聊天”

- 流程可测、可回放、成本可控；
- 每个节点输入/输出都是结构化 schema；
- 只有预写需要循环（Plan → Draft → Review → Revise），其余是确定性 workflow；
- Agent 之间不互相聊天，共享同一份 Story State。

### LangGraph 特性使用点

| 特性 | 用在哪 |
|---|---|
| `StateGraph` + `TypedDict` | 所有图 |
| 条件边 | Supervisor 路由；QA 意图路由；预写 pass/revise |
| `Send` 并行扇出 | Ingest 每章并行抽取；Prewrite 多候选草稿 |
| reducer（`Annotated[list, operator.add]`） | 并行节点结果合并 |
| `interrupt` + `Command(resume=...)` | 预写草稿人工确认 |
| `MemorySaver` checkpointer | 预写会话断点/恢复（进程内） |
| 子图/图组合 | Supervisor 调各业务图 |
| 流式接口 | FastAPI + 前端轮询；可扩展 `astream_events` |

> 生产环境把 `MemorySaver` 换成 `PostgresSaver` 即可获得跨进程断点恢复。

---

## 3. 快速开始

### 3.1 安装

```bash
cd novel-copilot
python -m pip install -r requirements.txt
```

要求 Python 3.10+（本项目在 Python 3.12 下验证）。

### 3.2 启动

```bash
python run.py
# 或
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

Windows 上如果默认 `python` 不是装依赖的那个解释器，直接双击/运行：

```powershell
.\run.cmd
```

脚本会优先使用当前环境自带的 Python，否则回退到 `python`。如果 PowerShell 执行策略允许，也可以用 `.\run.ps1`。

打开 <http://127.0.0.1:8000>。

### 3.3 一键演示

页面右上角点 **“加载演示书”**，会自动：

1. 创建 6 章演示小说《青云志》；
2. 运行 Ingest 图：分章、抽取、合并、建索引；
3. 进入“问答 / 体检 / 预写”体验。

也可以命令行：

```bash
python scripts/seed_demo.py
python scripts/smoke.py
```

Windows 也可以直接运行：

```powershell
.\scripts\smoke.cmd
```

`smoke.py` 会跑完整链路：导入 → 抽取 → 事实/关系/聚合问答 → 体检 → 大纲 → 预写 → 人工确认 → 入库。

### 3.4 接入硅基流动

复制 `.env.example` 为 `.env`，填入：

```env
SILICONFLOW_API_KEY=sk-...
USE_MOCK=auto
LLM_MODEL=Qwen/Qwen3-8B
EMBED_MODEL=BAAI/bge-m3
RERANK_MODEL=BAAI/bge-reranker-v2-m3
```

- `USE_MOCK=auto`：有 Key 用真实模型，无 Key 用 mock；
- `USE_MOCK=1`：强制 mock（推荐跑测试）；
- `USE_MOCK=0`：强制真实（无 Key 会报错）。

模型名以硅基流动控制台实际可用为准。`Qwen3` 默认可能带 thinking，`llm.py` 里已传 `enable_thinking=false`，不支持时会自动去掉该字段重试。

质量优先时，把 `LLM_MODEL` 换成更强的模型（如 `Qwen/Qwen3-32B` 或 `deepseek-ai/DeepSeek-V3`）；批量抽取想省钱，可以把 `LLM_SMALL_MODEL` 设成 7B/8B 档。

---

## 4. 目录

```
novel-copilot/
├─ app/
│  ├─ api.py                FastAPI 路由
│  ├─ config.py             环境变量
│  ├─ db.py                 SQLite schema / 连接
│  ├─ repo.py               领域 CRUD
│  ├─ models.py             API 请求模型
│  ├─ text.py               清洗/分章/分场/分词/境界
│  ├─ extraction.py         规则抽取
│  ├─ retrieval.py          混合检索
│  ├─ rules.py              一致性规则
│  ├─ tools.py              LangChain @tool 封装
│  ├─ llm.py                SiliconFlow chat/embed/rerank + mock
│  ├─ services/
│  │  ├─ ingest.py          入库
│  │  ├─ qa.py              问答
│  │  ├─ health.py          体检
│  │  ├─ prewrite.py        brief / 草稿 / 评审 / 修订
│  │  └─ demo.py            演示数据
│  ├─ graphs/
│  │  ├─ state.py           LangGraph State 定义
│  │  ├─ ingest_graph.py    Send 并行抽取
│  │  ├─ qa_graph.py        意图路由
│  │  ├─ health_graph.py    规则 + 复核
│  │  ├─ prewrite_graph.py  并行草稿 + interrupt
│  │  └─ supervisor.py      顶层路由
│  └─ static/               前端
├─ scripts/
│  ├─ seed_demo.py
│  ├─ smoke.py              端到端测试
│  └─ http_check.py         对运行中的服务做冒烟
├─ data/                    SQLite 文件（gitignore）
├─ requirements.txt
├─ .env.example
└─ run.py
```

---

## 5. 主要 API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 模式（mock/siliconflow） |
| GET/POST | `/api/books` | 书列表 / 创建并分章 |
| POST | `/api/books/upload` | 上传 .txt/.md（multipart），自动识别编码 |
| GET | `/api/books/{id}` | 概览统计 |
| POST | `/api/books/{id}/ingest` | 运行 Ingest 图 |
| GET | `/api/books/{id}/entities` | 人物/宗门/地点/功法/物品 |
| GET | `/api/books/{id}/relations` | 关系 |
| GET | `/api/books/{id}/threads` | 伏笔 |
| GET | `/api/books/{id}/issues` | 体检结果 |
| GET/POST | `/api/books/{id}/outline` | 大纲 |
| POST | `/api/books/{id}/qa` | 问答 |
| POST | `/api/books/{id}/health` | 体检 |
| POST | `/api/books/{id}/prewrite` | 启动预写图，返回 `awaiting_review` + thread_id |
| POST | `/api/prewrite/{thread_id}/resume` | 人工确认/拒绝 |
| GET | `/api/books/{id}/drafts` | 草稿列表 |
| GET | `/api/jobs/{job_id}` | 后台抽取任务状态（LLM 模式下 ingest 异步执行） |
| POST | `/api/demo` | 创建并抽取演示书 |
| POST | `/api/agent/run` | Supervisor 图统一入口 |

### 预写调用示例

```bash
# 1) 启动，返回 status=awaiting_review
curl -X POST http://127.0.0.1:8000/api/books/1/prewrite \
  -H "Content-Type: application/json" \
  -d '{"chapter_idx":7,"intent":"林轩追查玄真子死因，进入幽冥谷","constraints":{"words":900,"outline_hint":"第一拍：进入幽冥谷\n第二拍：血魔教拦住去路"}}'

# 2) 人工确认
curl -X POST http://127.0.0.1:8000/api/prewrite/<thread_id>/resume \
  -H "Content-Type: application/json" \
  -d '{"approved":true}'
```

---

## 6. 设计说明

### 6.1 问答不是“一个 RAG 全包”

- **单跳事实**：查按章状态快照，模型只负责措辞；
- **关系**：查关系表；
- **聚合**：直接 SQL（哪些伏笔没回收、哪些角色死了），不让 LLM 算；
- **跨章推理**：混合检索 + 模型回答；
- **引用校验**：回答里的 `[ch.N]` 必须在证据章节集合里，否则删掉或拒答。

### 6.2 体检是“规则窄化 + 模型复核”

规则先筛出候选问题，模型只判候选，成本和误报都可控。演示书里故意埋了：

- 玄真子第 3 章陨落、第 5 章又出场 → `dead_reappear`
- 赵乾第 2 章金丹、第 5 章跌回炼气且无说明 → `realm_regression`
- 第 1 章令牌伏笔到第 6 章未回收 → `thread_overdue`

### 6.3 预写图

```
START → load → plan(brief) → retrieve
      → Send("draft") × 2
      → select(评审 + 选取最佳)
      → score>=75 ? human : revise(≤1 次) → select
      → human (interrupt)
      → finalize (入库)
```

`interrupt` 会把 brief / 草稿 / issues / score 推给前端；作者确认后通过 `Command(resume=...)` 继续，最终写入 `drafts` 表。

### 6.4 mock 模式

没有 Key 时：

- chat / 摘要 / 草稿 / 评审走本地模板；
- embedding 用 256 维 hash 向量；
- rerank 用词重叠打分；
- 抽取走规则（姓氏/后缀/动作词/关系句式）。

配 Key 后：

- 抽取优先走 LLM JSON（`extraction._extract_with_llm`），失败自动回退规则；
- 摘要、问答、预写草稿、评审走真实模型；
- embedding / rerank 走 bge-m3 / bge-reranker-v2-m3。

因此 **clone 下来不配 Key 也能完整演示**；配 Key 后自动切换到真实模型，接口不变。非小说文本（如机器学习教材）会被 `is_probably_fiction` 拦截，不再硬抽人物/宗门/功法。

---

## 7. 已知限制

- 无 Key 时抽取是规则版（姓氏/后缀/动作词/关系句式），对复杂网文会有漏抽和误抽；有 Key 时优先走 LLM 抽取，但还没有人工校对队列。
- 非小说文本会被 `is_probably_fiction` 跳过设定抽取，只保留章节和摘要。
- 向量是文件内暴力 cosine，适合几万 chunk 的 MVP；规模上来换 pgvector/Qdrant。
- `MemorySaver` 只在进程内保存预写会话；重启后旧 thread 不能 resume。
- 体检规则覆盖有限，语义类问题（OOC、逻辑漏洞）还没接 LLM 复核。
- 短剧、跨书同人、自动连载未实现。

---

## 8. 后续优化（按优先级）

1. 抽取增加人工校对队列与置信度（LLM 抽取已接入，失败回退规则）；
2. Postgres + pgvector + 中文 BM25；
3. `MemorySaver` → `PostgresSaver`；
4. 体检接 LLM 复核，增加 OOC/节奏/视角规则；
5. 预写支持流式输出、候选对比、定向 span 修改；
6. 评测集：抽取 F1、检索 recall@5、引用准确率、体检 P/R、预写人评。

---

## 9. 常见问题

### 启动时报 `[Errno 10048] ... 8000`

8000 端口已经被另一个实例占用（常见于已经开着一个 `run.cmd` 窗口）。先关掉旧窗口，或：

```powershell
netstat -ano | findstr :8000
taskkill /PID <PID> /F
.\run.cmd
```

### 配了 Key 还是 `mock` 模式

- Key 必须放在项目根目录的 **`.env`**，不是 `.env.example`；
- 行首不要有中文引号/空格：`SILICONFLOW_API_KEY=sk-...`；
- 检查 `/api/health` 返回 `"mode":"siliconflow"`；
- 修改 `.env` 后必须重启进程。

### 导入后一直转圈

LLM 抽取是异步任务：页面会轮询 `/api/jobs/{job_id}`；6 章大约 1–3 分钟，章节越多越久。任务完成前不要关服务。

