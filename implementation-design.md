# WorldSeller 实现设计

## 0. 目标

- 将当前 CLI 原型升级为与需求文档一致的可落地实现
- 优先完成国家专家 memory pipeline 重构
- 在重构过程中同步修复已登记问题
- 保持现有 `main.py -> workflow -> agents -> skills -> memory -> db` 主链可运行

## 1. 当前代码基线

### 1.1 已实现

- `main.py`：CLI 入口、初始化 DB / Chroma / seed、输出报告
- `backend/workflow/graph.py`：商品理解 → 五国专家 → 辩论 → 全局计划
- `backend/agents/product_agent.py`：`ProductInput -> ProductProfile`
- `backend/agents/country_expert_agent.py`：读取 profile / memory / skill，生成 `CountryLaunchPlan`
- `backend/agents/director_agent.py`：辩论与修正
- `backend/skills/*`：商品理解、趋势、竞品、风险、内容、总监决策
- `backend/memory/extraction.py`：从国家分析结果抽取 `MemoryCandidate`
- `backend/memory/scoring.py`：对 candidate 输出六维打分
- `backend/memory/decision.py`：执行硬规则、去重、冲突检测、阈值决策
- `backend/memory/pipeline.py`：串联 extraction / scoring / decision / persist / summary
- `backend/memory/retriever.py`：读取 summary / procedural / episodic / KB context
- `backend/memory/summary_updater.py`：从新 memory 表重建 summary surface
- `backend/knowledge/chroma_service.py`：知识库切块、索引、检索

### 1.2 当前主要偏差

- pattern/procedural 提升逻辑还是第一版，支持计数、冲突归并、过期策略还需细化
- Chroma recall 仍是通用召回，尚未加入 memory-aware rerank
- 本地 SQLite 兼容旧表结构，但未提供正式迁移脚本
- 旧兼容 schema/model 仍保留，后续需要按调用链分阶段移除

## 2. 重构范围

第一阶段只动后端离线闭环，不进入 API / frontend。

### 2.1 包含

- memory schema 重构
- memory DB model 重构
- memory pipeline 重构
- country expert 上下文注入改造
- workflow fan-out 改造
- 辩论链路改造
- 风险输出校验补强

### 2.2 不包含

- FastAPI 路由
- SSE / job status
- frontend 页面
- 实时搜索接入

## 3. 目标代码结构

### 3.1 新增 / 调整模块

```text
backend/
  schemas/
    memory.py                   # 重写：MemoryExtractionInput / Candidate / ScoreCard / Decision / Pattern / Procedural
  memory/
    extraction.py              # 新增：candidate 抽取
    scoring.py                 # 新增：candidate 打分
    decision.py                # 新增：程序阈值决策、去重、冲突
    pipeline.py                # 新增：memory 写入主编排
    summary_updater.py         # 重写：生成 top_patterns / risk_summary / procedural_hint_text
    retriever.py               # 重写：summary + procedural + episodic recall
    seed_loader.py             # 调整：支持新 memory 表
  db/
    models.py                  # 重写 memory 相关表
  agents/
    country_expert_agent.py    # 调整：读取新的 memory surface，传入中间结构化结果
    director_agent.py          # 调整：基于 working_plans 持续修正
  workflow/
    graph.py                   # 调整：target_markets 驱动 fan-out；GlobalPlan 后触发 memory pipeline
```

## 4. 数据模型设计

### 4.1 `backend/schemas/memory.py`

替换当前 3 个 schema，新增以下对象：

1. `MemoryExtractionInput`
- `market`
- `platform`
- `category`
- `subcategory`
- `positioning_source`
- `risk_source`
- `trend_source`
- `competitor_source`
- `content_strategy_source`
- `evidence_source`

2. `MemoryCandidate`
- `candidate_id`
- `candidate_type`
- `statement`
- `market`
- `platform`
- `category`
- `subcategory`
- `claim_types`
- `asset_types`
- `source_blocks`
- `evidence_refs`
- `reusable`
- `country_specific`
- `supported_by_evidence`
- `scope`
- `time_sensitivity`
- `confidence`
- `persist_recommendation`

3. `MemoryScoreCard`
- `candidate_id`
- `transferability_score`
- `country_specificity_score`
- `evidence_strength_score`
- `novelty_score`
- `scope_clarity_score`
- `stability_score`
- `score_reason_brief`

4. `MemoryDecision`
- `candidate_id`
- `decision`
- `target_layer`
- `existing_memory_id`
- `conflict_with_pattern_id`
- `reason`

5. `EpisodeMemorySchema`
- 对应 `country_episode_memory`

6. `PatternMemorySchema`
- 对应 `country_pattern_memory`

7. `ProceduralMemorySchema`
- 对应 `country_procedural_memory`
- 字段：`market / category / subcategory / checklist / preferred_reasoning_order / high_risk_triggers / last_updated`

8. `CountryExpertSummarySchema`
- `top_patterns`
- `risk_summary`
- `procedural_hint_text`
- `category_patterns`

### 4.2 `backend/db/models.py`

保留 `Product`。

保留兼容：
- `CountryAnalysisMemory`
- `CountryConsolidatedInsight`

新增：

1. `CountryEpisodeMemory`
2. `CountryPatternMemory`
3. `CountryMemoryConflict`
4. `CountryProceduralMemory`
5. `CountryExpertSummary`

兼容策略：
- `init_db()` 保留 `create_all`
- SQLite 启动时执行最小 schema patch
- 当前内置 patch：补齐 `country_procedural_memory.subcategory`

## 5. Memory Pipeline 设计

### 5.1 Extraction

文件：`backend/memory/extraction.py`

函数：

```python
async def extract_candidates(
    memory_input: MemoryExtractionInput,
) -> list[MemoryCandidate]:
    ...
```

实现：
- 使用 `get_instructor_client("reflection")`
- 输出 schema 为 `MemoryCandidateList`
- prompt 中写死每类 candidate 配额
- 总数默认 6，最多 8
- 程序后处理统一回填 `market / category / subcategory / platform`
- 程序后处理过滤非法 `source_blocks / evidence_refs`
- 程序后处理规范化 `claim_types / asset_types / scope`
- 程序后处理按 `candidate_type + subcategory + statement` 去重
- 程序后处理按 `candidate_type` 上限再次裁剪
- pipeline 在 score 前再次做 statement / scope canonicalization

修复项：
- 为 P2-2 提供更严格的结构化输出入口

### 5.2 Scoring

文件：`backend/memory/scoring.py`

函数：

```python
async def score_candidates(
    market: str,
    category: str,
    candidates: list[MemoryCandidate],
    related_episodes: list[EpisodeMemoryLite],
    related_patterns: list[PatternMemoryLite],
) -> list[MemoryScoreCard]:
    ...
```

实现：
- LLM 仅输出 6 维 `0~3` 分数
- 不输出最终持久化决策

修复项：
- 提升 candidate 质量控制
- 减少“LLM 直接写库”的不稳定性

### 5.3 Decision

文件：`backend/memory/decision.py`

函数：

```python
async def decide_candidates(
    candidates: list[MemoryCandidate],
    scorecards: list[MemoryScoreCard],
    session: AsyncSession,
) -> MemoryDecisionResult:
    ...
```

程序逻辑：

1. 规则硬过滤
- evidence 为空丢弃
- 非法枚举丢弃
- `reusable/country_specific/supported_by_evidence` 为 false 丢弃
- `source_blocks` 为空丢弃
- statement 过短或低信息量丢弃
- 非 procedural 候选缺 scope 丢弃
- 高风险类型且 low confidence 丢弃

2. exact 去重
- `market + candidate_type + normalized_statement_hash`

3. semantic 去重
- 同市场同类型检索 top-k episode

4. 阈值决策
- `<1.5` discard
- `[1.5,2.2)` trace only
- `[2.2,2.8)` persist episodic
- `>=2.8` 且 support 足够 -> pattern candidate
- quality gate：
  - `persist_recommendation=false` 且分数未达高阈值 -> 降级
  - `content_preference` 低于更高质量门槛 -> 降级
  - `procedural_hint` 缺少多 source 支撑 -> 降级
  - `positioning_rule / audience_preference` evidence 密度不足 -> 降级

5. statement / scope canonicalization
- statement 去掉弱前缀、压成首句、限制长度
- risk/procedural 类型补齐稳定前缀
- scope 固定回填 `category / subcategory / platform / claim_types / asset_types`
- scope key 按固定字段顺序输出

5. 冲突检测
- 程序先按 `market + category + pattern_type + scope_key` 缩小候选 pattern
- `conflict-detection-skill` 输出结构化 `ConflictVerdictList`
- 程序只接纳：
  - `final_is_conflict = true`
  - `best_conflict_pattern_id != null`
  - `confidence in {medium, high}`
- skill 失败时回退到启发式 fallback

输出：
- `episodes_to_insert`
- `episode_ids_to_merge`
- `conflicts_to_insert`
- `pattern_candidate_groups`

修复项：
- ENG-4：引入冲突检测与按真实 category 写入
- P0-1：为国家专家差异化提供有效 memory 入口

### 5.4 Persist / promotion

文件：`backend/memory/pipeline.py`

执行：
- 插入 `episodes_to_insert`
- 合并 `merge_with_existing`
- 写入 `conflicts_to_insert`
- 将 `pattern_candidate_ids` 提升到 `country_pattern_memory`
- 将 `target_layer=procedural` 的 candidate 更新到 `country_procedural_memory`

当前规则：
- pattern 使用 `market + category + pattern_type + scope_key` 合并
- procedural 写两层：
  - category 层：`market + category + subcategory=NULL`
  - subcategory 层：`market + category + subcategory`
- summary 在 persist 后重建

### 5.5 Summary update

文件：`backend/memory/summary_updater.py`

从以下输入重建 summary：
- top pattern memories
- 高频 risk patterns
- procedural memory

输出：
- `top_patterns`
- `risk_summary`
- `procedural_hint_text`
- `category_patterns`

修复项：
- 与新 summary surface 对齐
- 先程序化压缩 pattern / risk / procedural 候选
- 再调用 LLM 做最终中文压缩
- LLM 失败时直接回退到程序 fallback，不中断 summary 更新

### 5.6 Retriever

文件：`backend/memory/retriever.py`

改为三段读取：

1. `summary surface`
2. `procedural memory`
3. `episodic recall`

函数：

```python
async def retrieve_memory_context(
    market: str,
    category: str,
    subcategory: str | None,
    claim_types: list[str],
    asset_types: list[str],
    platform: str | None,
    session: AsyncSession,
    chroma_client: chromadb.PersistentClient,
) -> MemoryContext:
    ...
```

返回结构：
- `summary_text`
- `procedural_text`
- `episodic_cards`

修复项：
- procedural 按 `category + subcategory` 排序取回
- 优先返回 exact subcategory，再回退 category 通用层
- procedural 文本增加 scope label
- ENG-4：移除 `sun protection apparel` 硬编码 query
- P0-1：增强专家差异化输入

## 6. Agent 与 Workflow 修改

### 6.1 `backend/agents/country_expert_agent.py`

修改点：

1. 输入增加中间结构化结果保留
- `trend_matches`
- `competitor_insights`
- `cultural_risks`
- `localized_content`

2. 调用 retriever 时传真实：
- `category`
- `subcategory`
- `claim_types`
- `asset_types`
- `platform`

3. 分析完成后构造 `MemoryExtractionInput`

4. 不在 agent 内直接写 summary / consolidation
- 只返回 `CountryLaunchPlan + MemoryExtractionInput`
- 或返回 `CountryLaunchPlan` 并由 workflow 构造 memory input

修复项：
- ENG-4：去掉 demo 商品硬编码
- P0-1：增强国家专家差异化

### 6.2 `backend/workflow/graph.py`

修改点：

1. `TARGET_MARKETS` 删除
2. 新增函数：

```python
def resolve_target_markets(product_input: ProductInput) -> list[str]:
    ...
```

规则：
- 若 `target_markets` 非空，按输入市场跑
- 若为空，默认五国
- 若市场缺 profile / data，返回显式 warning

3. `country_experts_node` 按 resolved markets fan-out

4. `global_plan_node` 中 memory 更新改异步：
- 创建 `country_memory_jobs` 记录
- 启动独立后台 job 子进程
- 每个 job 通过 `python -m backend.memory.job_runner --job-id ...` 启动
- job 从 DB 读取 `product_profile_json / country_plan_json / platform / run_dir`
- job 记录 `attempt_count / max_attempts`
- runner 先检查运行中 job 数量，再进入执行
- 失败后在 `max_attempts` 内自动重新入队
- job 状态写入 DB，并追加到 `run_dir/memory_jobs.jsonl`
- job 完成后写 `run_dir/memory_job_details/<job_id>.json`
- detail 文件记录：
  - `memory_context`
  - `decision_summary`
  - `candidate_records`
  - 每条 candidate 的 `scorecard / trace / decision / persisted_episode_id / conflict_pattern_id`
- CLI 提供：
  - `--memory-job <job_id>`
  - `--memory-status <product_id>`
  - `--memory-run <run_dir>`
  - `--memory-cancel <job_id>`
  - `--memory-requeue <job_id>`
  - `--memory-conflicts`
  - `--memory-conflict-resolve <id>`
  - `--memory-conflict-ignore <id>`
  - `--memory-conflict-reopen <id>`
  - `--refresh-run <run_dir>`

修复项：
- ENG-1：用户目标国家真正驱动 workflow
- ENG-4：memory 更新不阻塞主流程

### 6.3 `backend/agents/director_agent.py`

修改点：

1. 所有轮次用 `working_plans`，不再用原始 `plans`
2. `CountryResponse` 新增可选修正字段：
- `revised_primary_positioning`
- `revised_required_asset_changes`
- `revised_risk_mitigation`

3. `_apply_debate_updates` 回写更多字段，不只分数和优先级
4. 每轮 diff 写入 `DebateRound`

修复项：
- ENG-2：辩论结果形成可累积修正链
- P0-3：形成可展示的信息增量

## 7. Skill 与 Schema 校正

### 7.1 `backend/skills/trend_matching.py`

修改：
- 保持 rubric 输出
- 删除任何伪精确公式提示
- 强制要求 `overall_reason`

修复项：
- P0-4：TrendMatchScore 伪精确

### 7.2 `backend/skills/cultural_risk_review.py`

修改：
- prompt 中 `risk_type` 与 `backend/schemas/risk.py` 枚举统一
- prompt 中 `severity` 只允许 `low/medium/high`

修复项：
- ENG-3：schema / prompt 不一致

### 7.3 `backend/schemas/country.py` / `global_plan.py`

增加 validator / 后处理：
- 中文策略字段必须主要为中文
- `localized_market_assets.target_language` 只允许单一语言 code
- `evidence` 最少条数校验

修复项：
- ENG-3：中文字段、单语字段、evidence 完整性校验

## 8. 迁移顺序

### Step 1
重写 `backend/schemas/memory.py`

### Step 2
重写 `backend/db/models.py`

### Step 3
新增：
- `backend/memory/extraction.py`
- `backend/memory/scoring.py`
- `backend/memory/decision.py`

### Step 4
新增 / 重写：
- `backend/memory/pipeline.py`
- `backend/memory/summary_updater.py`
- `backend/memory/retriever.py`

### Step 5
调整：
- `backend/memory/seed_loader.py`

### Step 6
调整：
- `backend/agents/country_expert_agent.py`
- `backend/workflow/graph.py`

### Step 7
调整：
- `backend/agents/director_agent.py`

### Step 8
调整：
- `backend/skills/cultural_risk_review.py`
- `backend/skills/trend_matching.py`
- `backend/schemas/country.py`

### Step 9
端到端验证：
- CLI 单商品跑通
- 五国 / 指定国家跑通
- memory pipeline 写入成功
- summary surface 更新成功
- debate diff 生成成功

## 9. 验证清单

### 9.1 功能验证

- `target_markets=["Japan","Germany"]` 时只跑两国
- 第二次同类商品分析时，memory context 中出现前一次高分经验
- pattern memory 在达到阈值后生成
- procedural memory 在达到阈值后生成
- 辩论前后 country plan 存在字段级 diff

### 9.2 稳定性验证

- memory extraction / scoring 输出都能过 Pydantic 校验
- 校验失败时能自动重试
- memory pipeline 失败不影响主流程出结果
- 连续运行 5 次 workflow 不崩溃

### 9.3 质量验证

- 日本与德国输出差异更明显
- 高风险建议带 evidence
- trend 输出为 rubric + 理由
- country summary 文本不混入 demo 商品硬编码

## 10. 问题对照

| 问题 | 修复步骤 |
|---|---|
| P0-1 国家专家差异化不足 | Step 1-6 |
| P0-3 辩论缺少信息增量 | Step 7 |
| P0-4 TrendMatchScore 伪精确 | Step 8 |
| P2-2 Pydantic 校验重试 | Step 1-4、Step 8 |
| ENG-1 target_markets 未生效 | Step 6 |
| ENG-2 辩论修正链不完整 | Step 7 |
| ENG-3 风险 schema / prompt / output 不一致 | Step 8 |
| ENG-4 memory 硬编码且阻塞主流程 | Step 1-6 |

## 11. 下一批实现

### 11.1 `backend/memory/pipeline.py`

- 已完成：
  - `episodes_to_insert` 写入后返回真实 `episode_id`
  - pattern 回填 `support_episode_ids`
  - pattern 合并 `support_count`
  - pattern 更新 `last_validated_at / last_consolidated_at`
  - pattern 维护 `freshness_score`
  - conflict 反向更新 `contradiction_count`
  - conflict 按 `open` 状态重算 pattern 负反馈
  - pattern 按 `last_validated_at` 做时间衰减
  - procedural 仅接收 `candidate_type="procedural_hint"`
  - procedural 合并 checklist / reasoning order / high risk triggers
  - procedural 分 category / subcategory 双层 upsert

### 11.2 `backend/memory/decision.py`

- 增加 `DecisionTrace` schema，记录：
  - `candidate_id`
  - `hard_filter_result`
  - `duplicate_check_result`
  - `conflict_check_result`
  - `final_score`
  - `final_decision`
- `support_count` 估算拆成：
  - 同 statement 支持数
  - 同 scope_key 支持数
  - 同 candidate_type 支持数
- `near duplicate` 改为两段式：
  - 先 `memory_type + scope_key` 过滤
  - 再做文本相似度判断

### 11.3 `backend/memory/retriever.py`

- 已完成：
  - pattern recall section
  - episodic recall section
  - Chroma query 改为 `market + category + subcategory + claim_types + asset_types + platform`
  - procedural recall 按 subcategory exact match 优先
  - episodic card 展示 scope / claim / asset / evidence 结构标签
  - pattern / episodic recall 使用 memory-aware rerank 与轻量去重

### 11.4 `backend/agents/director_agent.py`

- `DirectorQuestion` 增加：
  - `focus_markets`
  - `focus_issues`
  - `question_type`
- Round 2 prompt 输入增加上一轮：
  - 高风险市场
  - 被修正市场
  - 资源冲突点
- 新增 `plan_diff` 输出：
  - `field_name`
  - `before`
  - `after`
  - `reason`

### 11.5 `backend/workflow/graph.py`

- memory pipeline 从 `global_plan_node` 同步执行改为后台任务入口
- 主流程只记录：
  - `memory_job_requested`
  - `memory_job_status`
- 后台任务失败时不影响 `global_plan` 返回

### 11.6 `backend/schemas/country.py`

- 增加 auto-repair 入口 schema：
  - `RepairableCountryPlan`
  - `CountryPlanRepairPatch`
- validator 失败时：
  - 先进入 repair prompt
  - repair 失败再抛错
