# WorldSeller MVP 构建计划

## 用户需求

基于 `WorldSeller需求分析与系统设计.md` 文档，从零构建 WorldSeller 完整系统代码。文档已提供完整的需求定义、系统设计、Agent/Skill 架构、数据 Schema、技术栈建议及实现阶段规划，可直接形成完善的代码构建计划。

## 产品概述

WorldSeller 是面向跨境电商卖家的多国家本地化增长 Agent 系统。用户上传商品后，系统通过三层 Agent 协作（商品理解 → 国家专家并行分析 → 全球运营总监辩论决策），自动输出包含 Listing、短视频脚本、风险清单和一周执行计划的多国上市方案。

## 核心功能

- **商品理解**：用户输入商品信息（标题、图片描述、材质、规格、平台、目标国家），系统解析为结构化 ProductProfile
- **五国并行分析**：国家专家 Agent（美国、日本、法国、德国、阿联酋）各自调用趋势匹配、竞品评论挖掘、文化风险审查、本地化内容生成四个 Skill，输出统一 Schema 的 CountryLaunchPlan
- **全球运营总监决策**：汇总五国方案，组织结构化辩论（4轮），输出市场优先级排序和一周执行计划
- **结果展示**：Web Demo 包含商品上传、Workflow 进度、五国对比、国家详情、风险审查、最终计划共 6 个核心页面
- **报告导出**：支持导出 Markdown 格式的完整多国上市方案报告
- **Demo 数据**：内置女士防晒开衫 demo 商品及五国离线趋势/竞品评论数据，一键加载验证系统能力

## 技术栈

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 后端框架 | Python 3.11 + FastAPI | 异步支持、类型安全、与 LangGraph 同生态 |
| Agent 编排 | LangGraph | 固定有向图 workflow，支持并行节点（五国专家）和条件边（辩论轮次） |
| LLM 调用 | LangChain + OpenAI SDK | 统一模型调用接口，`get_llm()` 抽象层支持后期切换腾讯云混元 |
| 知识库存储 | Markdown + JSON 文件 | MVP 可读可调试，无需额外服务 |
| 向量检索 | ChromaDB | 本地持久化，用于国家知识库 + 记忆条目语义检索 |
| 数据库 | SQLite + SQLAlchemy | 商品记录 + 国家专家持久化记忆三张表（country_analysis_memory / country_consolidated_insights / country_expert_summary） |
| 前端框架 | Next.js 14 (App Router) + TypeScript | SSE 流式进度推送 + 轮询 Fallback，React Server Components |
| UI 组件 | shadcn/ui + Tailwind CSS | 现代设计系统，快速构建 |
| 报告导出 | Python-Markdown | 服务端生成 Markdown 报告 |
| Schema 校验 | Pydantic v2 + instructor | 所有 Agent 输入输出强类型校验；instructor 处理 LLM JSON 解析失败重试 |
| 重试与限流 | tenacity | 所有 LLM 调用加 exponential backoff retry；全局 semaphore 限并发 ≤5 |

## 实现策略

采用 **Phase 0 → Phase 1 → Phase 2** 渐进式构建策略，严格按文档实现阶段顺序执行：

1. **Phase 0（数据地基）**：优先构建五国 Profile、知识库、离线趋势包、竞品评论样本、demo 商品数据。数据层完备后，所有 Agent/Skill 才能有据可查，杜绝幻觉。
2. **Phase 1（离线闭环）**：用 LangGraph 构建完整 workflow 图，六个 Skill 以 Python 类封装，全局运营总监以固定 4 轮辩论实现，CLI 入口验证端到端输出。
3. **Phase 2（Web Demo）**：FastAPI 提供 REST API + SSE 流式进度推送，Next.js 前端展示六个核心页面，所有 Agent 结果可视化。

**关键技术决策：**

- LangGraph 并行节点运行五个国家专家 Agent，通过 `Send` API 实现 fan-out/fan-in，保证并行效率
- 所有 Agent 输出通过 Pydantic v2 model 强制校验，不合法输出触发重试（最多 2 次）
- Evidence 字段强制填充，`model_inference` 类型不可单独支撑高风险建议（运行时检查）
- 知识库检索优先级：ChromaDB 语义检索 > JSON profile 直读，相似度低于阈值时降级为 profile 全读
- SSE 进度推送：LangGraph checkpoint callback → FastAPI EventSourceResponse → 前端 EventSource，实现实时进度展示

## 目录结构

```
WorldSeller/
├── backend/
│   ├── main.py
│   ├── requirements.txt
│   ├── config.py
│   ├── schemas/
│   │   ├── product.py
│   │   ├── country.py
│   │   ├── global_plan.py
│   │   ├── evidence.py
│   │   └── risk.py
│   ├── skills/
│   │   ├── base.py
│   │   ├── product_intake.py
│   │   ├── trend_matching.py
│   │   ├── competitor_review_mining.py
│   │   ├── cultural_risk_review.py
│   │   ├── localized_content.py
│   │   └── global_launch_decision.py
│   ├── agents/
│   │   ├── product_agent.py
│   │   ├── country_expert_agent.py
│   │   └── director_agent.py
│   ├── workflow/
│   │   ├── graph.py
│   │   ├── state.py
│   │   └── callbacks.py
│   ├── memory/
│   │   ├── memory_retriever.py      # 读 summary 表 + ChromaDB Top-3，~600 tokens 固定注入
│   │   ├── reflection_node.py       # 异步 ReflectionNode：提炼洞察写 Layer 1
│   │   ├── summary_update_node.py   # 异步 SummaryUpdateNode：调 memory-summarize-skill
│   │   ├── insight_consolidation.py # InsightConsolidationNode：≥3次触发 Layer 2 归纳
│   │   └── seed_memory.py           # 加载/写入种子记忆
│   ├── skills/
│   │   └── memory_summarize.py      # memory-summarize-skill（非 Agent，固定输入→输出）
│   ├── knowledge/
│   │   ├── retriever.py
│   │   └── indexer.py
│   ├── api/
│   │   ├── products.py
│   │   ├── workflow.py
│   │   └── reports.py
│   ├── db/
│   │   ├── models.py
│   │   └── session.py
│   ├── export/
│   │   └── markdown_reporter.py
│   └── cli.py
├── data/
│   ├── products/demo_sun_cardigan.json
│   ├── countries/
│   │   ├── us.profile.json
│   │   ├── japan.profile.json
│   │   ├── france.profile.json
│   │   ├── germany.profile.json
│   │   └── gcc.profile.json
│   ├── knowledge_base/
│   │   ├── us.md / japan.md / france.md / germany.md / gcc.md
│   ├── trends/
│   │   └── [五国 trends.json]
│   ├── competitor_reviews/
│   │   └── [五国 reviews.json]
│   └── rules/
│       ├── platform_rules.md
│       └── risk_taxonomy.md
└── frontend/
    ├── package.json
    ├── app/
    │   ├── upload/page.tsx
    │   ├── workflow/[jobId]/page.tsx
    │   ├── comparison/[jobId]/page.tsx
    │   ├── country/[jobId]/[market]/page.tsx
    │   ├── risks/[jobId]/page.tsx
    │   └── plan/[jobId]/page.tsx
    └── components/
        ├── ProductForm.tsx
        ├── WorkflowProgress.tsx
        ├── CountryComparisonTable.tsx
        ├── CountryDetailTabs.tsx
        ├── RiskBadge.tsx
        └── MarkdownExportButton.tsx
```

## 实现 Todo 列表

| ID | 任务 | 依赖 | 状态 |
|---|---|---|---|
| phase0-data | 构建五国 CountryProfile、知识库 MD、离线趋势包、竞品评论样本、demo 商品数据及风险规则文件 | — | pending |
| phase0-schema | 定义所有 Pydantic v2 Schema 及 FastAPI 项目骨架 | — | pending |
| phase1-skills | 实现六个核心 Skill 及 ChromaDB 知识库检索服务 | phase0-* | pending |
| phase1-agents | 实现三个 Agent 及 LangGraph workflow 图 | phase1-skills | pending |
| phase1-cli | 实现 CLI 入口和 Markdown 报告导出 | phase1-agents | pending |
| phase2-api | 实现 FastAPI REST API 和 SSE 流式进度推送 | phase1-agents | pending |
| phase2-frontend | 构建 Next.js 前端六个核心页面及共享组件 | phase2-api | pending |
