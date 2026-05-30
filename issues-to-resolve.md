# WorldSeller 落地问题清单

> 基于批判性评审整理，按优先级排序，逐一解决后更新状态。
> 状态：🔴 未解决 / 🟡 方案确定中 / 🟢 已解决

---

## P0 — 必须在 Demo 前解决

### [P0-1] 国家专家 Agent 差异化不足 🟡

**问题**：五个国家专家底层是同一套 LLM + Skill，如果 CountryProfile 内容不够深，输出会高度同质化，评委会质疑"这不就是换了个 prompt 吗"。

**方向**：
- 持久化记忆累积差异化（见 `country-agent-memory-evolution.md`）
- 知识库内容要包含真实的、细节性的本地市场信息，不能是 GPT 生成的通用描述
- Demo 答辩时必须能展示两个国家之间的显著差异

**验收标准**：日本专家和德国专家的输出，给非跨境行业的人看，也能明显感受到是不同国家的不同建议。

---

### [P0-2] 竞品评论和趋势数据是静态样本，无法应对即兴换商品测试 🔴

**问题**：所有竞品评论和趋势数据都是 MVP 阶段人工整理的离线 JSON。如果评委要求现场换一个商品，系统无法获取真实数据，要么产生幻觉，要么明显输出质量下降。

**方向**：
- 确定 Demo 商品范围（2-3个），提前为这些商品备好离线数据
- 前端明确标注数据来源（"基于离线趋势包 2025-Q4"），不要伪装成实时
- 提前准备"如何接入实时数据"的技术说明页，展示架构扩展能力
- 可选：接入 Tavily/Brave Search MCP 做一个国家的实时趋势演示

**验收标准**：Demo 现场不会因为数据问题崩溃；评委问"数据从哪来"时有清晰诚实的回答。

---

### [P0-3] "结构化辩论"缺少真实信息增量证明 🟡

**问题**：4轮辩论如果是同一个 LLM 自问自答，评委会问"辩论结果和直接一次性输出有什么本质区别"。

**方向**：
- 构建一个辩论前 vs 辩论后的 A/B 对比样例，展示某个国家的优先级或建议被辩论修正了
- 辩论的每一轮输出要写入 `debate_history`，在 UI 里可以展开查看完整过程
- Round 2 总监追问必须真正针对 Round 1 中的高分高风险条目，不能是泛泛追问

**当前实现**：
- 辩论轮次已基于 `working_plans` 连续修正
- 修正已回写 `launch_priority / market_fit_score / primary_positioning / required_asset_changes / product_adjustment_suggestions`
- `debate_history` 已输出到 `global_plan.json` 和 `debate_details.md`
- Round 2 追问仍未绑定上一轮高分高风险条目

**验收标准**：可以在 UI 里展开辩论历史，找到至少一处"总监追问后，某国专家修正了建议"的具体样例。

---

### [P0-4] TrendMatchScore 是 LLM 自评分，无法解释计算来源 🟢

**问题**：TrendMatchScore 的权重公式看起来精确，但每一项都是 LLM 主观判断，没有真实数值输入。评委追问"这个 30% 语义相关性是怎么算的"时无法回答。

**实现状态**：
- `backend/skills/trend_matching.py` 已改为 rubric-based 输出
- 输出字段为 `relevance_level / cultural_fit_level / content_creation_feasibility / overall_rating + reason`
- 已移除伪精确加权公式

**验收标准**：每个趋势评级旁边都有 1-2 句具体的理由，而不只是数字。

---

## P1 — 影响答辩质量，应在 Demo 前完成

### [P1-1] 未适配腾讯云平台 🔴

**问题**：技术栈全用 OpenAI + LangGraph + ChromaDB，在腾讯云黑客松里可能被减分。

**方向**：
- LangChain 层封装 get_llm()，支持腾讯云混元（HunYuan）模型切换
- 评估腾讯云向量数据库（VectorDB）替代 ChromaDB 的可行性
- README 中明确写"支持腾讯云混元模型 / 腾讯云 ADP 部署"

**验收标准**：`LLM_PROVIDER=tencent` 配置可切换到混元模型；文档里有腾讯云部署说明。

---

### [P1-2] 缺少竞品对比材料 🔴

**问题**：答辩时会被问"和 Jasper/Copy.ai/飞书跨境助手有什么区别"。

**方向**：
- 整理一张竞品对比表：WorldSeller vs 翻译类工具 vs 通用 AI 文案工具
- 核心差异：商业本地化决策 vs 语言本地化内容；多国方案可比较 vs 单次生成；Agent 辩论 vs 单轮生成

**验收标准**：Pitch 材料里有一张清晰的竞品定位图。

---

## P2 — 工程稳定性，影响 Demo 现场可靠性

### [P2-1] OpenAI Rate Limit 未处理 🟡

**问题**：五国并行 × 每国4个 Skill 调用 = 约20次并发 LLM 请求，容易触发 RateLimitError。

**方向**：
- 使用 `tenacity` 库对所有 LLM 调用加 exponential backoff retry（最多3次）
- 全局 semaphore 限制并发 LLM 调用数（建议最多5个）
- 错误要有降级：某个 Skill 失败时，Agent 仍然能输出带有 low-confidence 标记的结果

**当前实现**：
- `backend/utils/llm_client.py` 已实现统一 retry/backoff
- `backend/workflow/graph.py` 已对国家专家 fan-out 增加 semaphore
- skill 失败后的低置信降级路径未实现

**验收标准**：连续运行5次完整 workflow 不崩溃。

---

### [P2-2] Pydantic 校验重试需要真正实现 🟡

**问题**：LLM 输出 JSON 失败的情况远比预期多（截断、字段缺失、markdown 代码块包裹）。

**方向**：
- 使用 `instructor` 库或 `langchain_core.output_parsers.PydanticOutputParser` 处理结构化输出
- 重试提示词要包含上次失败的具体错误信息
- max_tokens 要根据每个 Schema 的预期输出大小提前计算

**当前实现**：
- `backend/utils/llm_client.py` 已接入 `instructor`
- 校验失败会把具体 `ValidationError` 注入下一轮重试
- `max_tokens` 仍是静态配置

**验收标准**：Schema 校验失败时有明确日志，重试有效，不会静默产生不完整输出。

---

### [P2-3] SSE 进度推送需要轮询 Fallback 🔴

**问题**：Demo 现场 SSE 断连或 LangGraph 事件过滤失效时，前端进度页面会卡死转圈。

**方向**：
- 每个 workflow 节点完成时，状态写入 SQLite（job_status 表）
- 前端在 SSE 连接失败时，自动切换为每2秒轮询 `/workflow/{jobId}/status`
- 进度事件在后端持久化，页面刷新后可以恢复进度

**验收标准**：手动断开 SSE 连接后，前端2秒内切换为轮询，进度不丢失。

---

### [P2-4] ChromaDB 冷启动问题 🔴

**问题**：首次向量化知识库需要调 embedding API，Demo 现场不能临时初始化。

**方向**：
- 向量库预先初始化并持久化到 `data/chroma_db/` 目录，随代码一起提交
- 启动脚本检查向量库是否已存在，存在则直接加载，不重建
- Demo 环境提前验证向量库加载正常

**验收标准**：`docker compose up` 或 `python main.py` 启动后，无需等待向量化，直接可用。

---

## 状态汇总

| ID | 问题 | 优先级 | 状态 |
|---|---|---|---|
| P0-1 | 国家专家差异化不足 | P0 | 🟡 方案确定中 |
| P0-2 | 静态数据无法应对即兴测试 | P0 | 🔴 未解决 |
| P0-3 | 结构化辩论缺少信息增量证明 | P0 | 🟡 方案已落地一部分 |
| P0-4 | TrendMatchScore 伪精确 | P0 | 🟢 已解决 |
| P1-1 | 未适配腾讯云平台 | P1 | 🔴 未解决 |
| P1-2 | 缺少竞品对比材料 | P1 | 🔴 未解决 |
| P2-1 | Rate Limit 未处理 | P2 | 🟡 已完成基础保护 |
| P2-2 | Pydantic 校验重试未实现 | P2 | 🟡 已完成基础实现 |
| P2-3 | SSE 缺轮询 Fallback | P2 | 🔴 未解决 |
| P2-4 | ChromaDB 冷启动 | P2 | 🔴 未解决 |

---

## 待补全实现记录（2026-05-20 审查新增）

### [ENG-1] 用户目标国家未驱动实际 workflow 🟢

**问题**：`ProductInput.target_markets` 已定义，但 workflow 仍固定分析 `US / Japan / France / Germany / GCC` 五国，未按用户输入调度国家专家。

**影响**：
- 与产品需求不一致
- 后续 API / 前端即使建好，也无法真正按用户选择运行
- 限制 demo 之外的真实可用性

**实现状态**：
- `backend/workflow/graph.py` 已由 `ProductInput.target_markets` 驱动 fan-out
- 未传目标国家时回退到默认五国
- 对缺 profile / 缺数据国家仍是异常日志 + 跳过

---

### [ENG-2] 辩论结果未形成可累积修正链 🟡

**问题**：
- 第 2 轮及后续轮次仍基于原始 `plans` 回答，而不是基于上一轮修正后的 `working_plans`
- 辩论修正目前只影响 `launch_priority / market_fit_score`
- `primary_positioning / 风险建议 / 素材建议 / 内容策略` 未被真正回写

**影响**：
- “结构化辩论”更像解释层，而不是决策修正层
- 很难证明辩论带来了真实信息增量

**实现状态**：
- 所有轮次已基于 `working_plans`
- 方案字段已支持回写
- 仍未单独输出字段级 diff 结构
- 总监追问未绑定上一轮高风险高分条目

---

### [ENG-3] 风险 schema、prompt 与输出约束不一致 🟡

**问题**：
- `cultural_risk_review` prompt 中的 `risk_type / severity` 枚举与 `CulturalRisk` schema 不一致
- 中文策略字段、单语投放字段、evidence 完整性仅靠 prompt 约束，没有程序化校验

**影响**：
- 容易触发结构化输出不稳定
- 产物中已出现英文策略字段、双语混写、空 evidence 等问题

**实现状态**：
- `cultural_risk_review` prompt 枚举已与 schema 对齐
- `country.py / global_plan.py` 已增加关键字段 validator
- 尚未实现 auto-repair 和人工复核分流

---

### [ENG-4] 记忆系统仍带 demo 商品硬编码且阻塞主流程 🟡

**问题**：
- memory 更新已拆为独立 job 进程，但还没有统一 worker 池、重试策略、并发上限
- pattern / procedural 提升逻辑已上线第一版，但支持计数、冲突归并、衰减、再压缩仍未完成

**影响**：
- 自学习结果难以泛化到其他类目
- 主流程延迟增加，且记忆设计与文档承诺不一致

**实现状态**：
- memory / retrieval / debate 中的 demo 商品硬编码已移除
- 已按真实 `market / category / subcategory / claim_type / asset_type` 写入和检索
- `global_plan_node` 已改为写入 `country_memory_jobs` 并启动独立 job 进程
- job 已支持 `attempt_count / max_attempts`
- job 运行前会检查并发槽位，失败后在上限内自动重试
- job 状态已写入 DB，run 目录追加 `memory_jobs.jsonl`
- CLI 已支持查询单个 job、按 product_id 查询、按 run_dir 查询、cancel、requeue、按 run_dir 刷新产物
- conflict 已支持 list / resolve / ignore / reopen，并回补 pattern 负反馈
- pattern 已支持按时间衰减 freshness
- procedural 已支持 category / subcategory 双层写入与分层检索
- retriever 已支持 richer memory cards、memory-aware rerank、run artifact memory snapshot
- memory job 已支持导出 `memory_job_details/<job_id>.json`
- summary updater 已支持程序候选压缩和 fallback
- extraction / decision 已支持 candidate 清洗、批内去重、programmatic quality gate
- pipeline 已支持落库前 statement / scope canonicalization

---

### [ENG-5] 产品层骨架未完全落地 🟡

**问题**：`backend/api/` 与 `backend/export/` 已补出第一版，但 `frontend/` 仍为空；SSE、前端页面、自动化测试仍未实现。

**影响**：
- 当前项目已不是纯 CLI 原型，但仍未形成完整的前后端产品
- 前端体验、实时推送与测试保障仍缺位

**实现状态**：
- 已新增 FastAPI 第一版接口层，覆盖 workflow run、artifacts、memory、validation suite
- 已新增 `WorkflowRun / ValidationSuiteRun` 持久化任务表
- 已补全 run artifact/export 复用层
- 仍未实现 SSE 推送、前端页面与系统化测试
