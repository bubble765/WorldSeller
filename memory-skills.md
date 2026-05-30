# Memory Skills 边界说明

这次改造后，记忆机制被拆成“硬规则流水线 + 若干可替换 skill”两层。

## 已经技能化的模块

### 1. `product_intake`
- 作用：把商品资料整理成统一的结构化产品画像。
- 给 LLM 的输入：原始商品信息、图片理解结果、类目提示、字段约束。
- 输出：标准化 `ProductProfile`。
- 为什么适合做 skill：这里本质是语义理解和结构补全。

### 2. `memory_extraction`
- 作用：从单次国家分析结果里抽取“可能值得记住”的候选经验。
- 给 LLM 的输入：
  - 当前商品上下文：`market / category / subcategory / product_family / function_tags / use_case_tags`
  - 五类来源块：`positioning_source / risk_source / trend_source / competitor_source / content_strategy_source`
  - 证据列表：`evidence_source`，带 `ev_*` 编号
  - 配额与禁止项规则
- 输出：不含 `candidate_type` 的 `MemoryCandidateRawDraft` 列表。
- 这个 skill 只负责“抽什么内容”，不负责“归到哪一类”。

### 3. `memory_candidate_type_classifier`
- 作用：把抽出的候选归类到固定 `candidate_type`。
- 给 LLM 的输入：
  - 当前商品上下文
  - 候选的 `statement / source_blocks / claim_types / asset_types / scope / reusable / supported_by_evidence`
  - 固定类型定义与优先级规则
- 输出：`row_index -> candidate_type`。
- 为什么单独拆开：这样“内容抽取”和“类型判断”可以独立调 prompt、独立评估。

### 4. `memory_reusability_judge`
- 作用：判断候选是否适合长期复用，还是只能条件化复用。
- 给 LLM 的输入：
  - 当前 `market / category / product_family / function_tags`
  - 候选的 `statement / candidate_type / scope / evidence_refs`
  - 条件化判断规则
- 输出：`reusable / persist_recommendation / conditional_only / reason_brief`

### 5. `memory_scoring`
- 作用：对候选做六维评分。
- 给 LLM 的输入：
  - 当前候选列表
  - 相关历史 episodic memories
  - 相关历史 pattern memories
  - 六个评分维度定义
- 输出：每条候选的 `MemoryScoreCard`
- 评分维度：
  - `transferability_score`：换同类商品还能不能用
  - `country_specificity_score`：是不是这个国家特有
  - `evidence_strength_score`：证据够不够
  - `novelty_score`：相对已有记忆有没有新增量
  - `scope_clarity_score`：适用范围清不清楚
  - `stability_score`：是不是相对稳定，不是短时噪声

### 6. `memory_conflict_review`
- 作用：判断新候选是否与已有 pattern 冲突。
- 给 LLM 的输入：
  - 当前 candidate
  - 若干已有 pattern options
  - 冲突类型定义：`stance / scope / evidence / time`
- 输出：冲突 verdict 列表和最终结论。

### 7. `memory_summary_compression`
- 作用：把程序先聚合好的模式摘要压缩成更适合前台/检索展示的短摘要。
- 给 LLM 的输入：
  - 程序生成的 `pattern_text / episode_text / risk_text / procedural_text / category_pattern_text`
  - 压缩要求
- 输出：
  - `top_patterns`
  - `risk_summary`
  - `procedural_hint_text`
  - `category_patterns`

## 仍然保留为硬规则的模块

这些部分没有交给 LLM 决策，而是代码直接执行：

- `scope_normalization`
  - 统一 scope 字段格式。
  - 把明显依赖功能前提的经验改写成条件化表述。

- UV 等功能标签条件化约束
  - 只要 statement 明显依赖 `UV/UPF/防晒` 等功能，而当前上下文不支持，就会强制收紧。
  - 这是每次都会执行，不是一次性迁移。

- `hard filters`
  - 过滤单次商品细节、完整营销成稿、无 evidence 的泛化表述等。

- `dedupe / merge`
  - 基于 `candidate_type + subcategory + statement` 等键去重。

- `pattern promotion thresholds`
  - 支持数、冲突数、分数阈值、是否升格为 pattern，全是程序规则。

- DB persistence
  - 写入 episodic / pattern / procedural / summary 的逻辑全是代码控制。

- retrieval filtering
  - 后续给国家智能体召回哪些记忆，先按 market/category/subcategory/function scope 做硬筛选。

## 当前真实流水线

1. `product_intake` 产出结构化商品画像。
2. `memory_extraction` 从单次分析里抽“候选内容”。
3. `memory_candidate_type_classifier` 给每条候选分配固定类型。
4. 程序执行 `scope_normalization`、功能前提条件化、基础清洗。
5. `memory_reusability_judge` 判断是否适合长期复用。
6. 程序做硬过滤、证据校验、去重。
7. `memory_scoring` 进行六维评分。
8. `memory_conflict_review` 对照已有 pattern 检查冲突。
9. 程序根据阈值决定：
   - 持久化为 episodic
   - 合并既有记忆
   - 标记冲突
   - 升格为 pattern / procedural
10. `summary_updater` 先程序聚合，再由 `memory_summary_compression` 压缩成对外摘要。

## 哪些地方最像“严格 skill”

现在最完整的 skill 化模块是：

- `product_intake`
- `memory_extraction`
- `memory_candidate_type_classifier`
- `memory_reusability_judge`
- `memory_scoring`
- `memory_conflict_review`
- `memory_summary_compression`

它们的共同特征是：

- 输入是明确的结构化上下文 + 固定规则
- 输出是受 schema 约束的结构化结果
- 决策目标单一，可单独评测、单独替换 prompt

这也是后面继续做 A/B 对比、评估 prompt 质量、逐个模块固化经验的最好边界。
