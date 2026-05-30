# WorldSeller 需求分析与系统设计

## 0. 文档范围

- 定义产品范围
- 定义 workflow、Agent、Skill、数据、页面和服务
- 定义 MVP 实现顺序
- 定义 demo 配置与验收口径

## 1. 项目定位

**项目名**：WorldSeller

**一句话定位**：让中小跨境卖家以一个人的成本，调用会持续学习和进化的美国、日本、欧洲、中东本地运营专家团队。

**产品定义**：WorldSeller 是面向跨境电商卖家的多国家本地化增长 Agent 系统。系统接收商品输入后，执行商品理解、多国家本地化分析、趋势匹配、竞品评论洞察、文化与平台风险审查、Listing 与短视频脚本生成、市场优先级排序，并将可迁移经验写入各国专家持久化记忆。

**系统目标**：输出多国家上市方案，并在跨商品分析中持续更新国家专家的经验、规律和工作策略。

| 普通跨境 AI 工具 / 直接用大模型 | WorldSeller |
|---|---|
| 翻译标题和描述 | 重构每个国家的购买理由 |
| 输出通用 Listing | 输出国家差异化定位、素材、内容和风险 |
| 单 Agent 文案生成 | 商品理解 Agent + 国家专家 Agent + 全球运营总监 Agent |
| 每次从零开始回答 | 国家专家跨商品积累经验、形成持久化记忆和品类规律 |
| 只给文本 | 给市场判断、执行任务、风险清单、短视频脚本和“来自历史经验”的建议 |
| 偏语言本地化 | 偏商业本地化：卖点、场景、素材、渠道、风险 |

## 2. 目标用户与痛点

### 2.1 目标用户

- 中小跨境电商卖家
- Amazon / TikTok Shop / Shopify 独立站卖家
- 外贸工厂出海团队
- 跨境代运营公司
- 小型品牌出海团队

### 2.2 核心痛点

| 痛点 | 说明 | WorldSeller 对应能力 |
|---|---|---|
| 不懂本地消费者 | 知道要翻译，但不知道不同国家用户为什么买 | 国家专家 Agent 输出本地主打方向 |
| 缺本地运营团队 | 无法同时雇美国、日本、法国、德国、中东运营 | 多国家专家 Agent 网络 |
| 市场优先级模糊 | 不知道先测哪个国家，哪个国家需要暂缓 | 全球运营总监 Agent 排序 |
| 素材复用低效 | 同一套图文视频直接投多国，转化差且可能踩雷 | 素材调整建议 + 风险审查 |
| 热点利用困难 | 不知道当地热点、节日、流行风格能否用于商品 | 趋势匹配 Skill |
| 风险不可控 | 文化禁忌、平台规则、广告法、功效表达容易出错 | 文化与平台风险 Skill |

## 3. 系统总览

### 3.1 系统输出范围

给定一个商品，WorldSeller 要输出一份多国家上市方案：

1. 商品结构化画像。
2. 各目标国家的本地主打方向。
3. 各国家的 Listing 标题、五点描述、广告关键词。
4. 各国家的短视频脚本。
5. 各国家的图片/视频素材调整建议。
6. 各国家的文化、平台、广告风险清单。
7. 全球运营总监给出的市场优先级。
8. 一周执行任务清单。

### 3.2 端到端 Workflow

```text
Step 1 用户上传商品
  输入：标题、图片、材质、颜色、尺寸、成本、库存、目标平台、目标国家

Step 2 商品理解 Agent 解析商品
  输出：商品画像、核心功能、可卖点、限制条件、风险敏感声明

Step 3 全球运营总监 Agent 拆解任务
  输出：分析目标、评分标准、国家专家任务包

Step 4 国家专家 Agent 并行分析
  每个国家专家先读取：
    - 静态国家知识（Profile / 知识库 / 规则）
    - 该国专家的模式记忆摘要
    - 与当前商品最相关的少量历史经验
  每个国家专家调用：
    - trend-matching-skill
    - competitor-review-mining-skill
    - cultural-risk-review-skill
    - localized-content-skill
  输出：统一结构的国家上市方案

Step 5 全球运营总监 Agent 组织结构化辩论
  输入：所有国家方案、风险、素材需求、机会分
  输出：追问、修正、最终排序

Step 6 生成最终交付
  输出：多国对比、国家详情、短视频脚本、风险清单、一周执行计划

Step 7 国家专家异步自学习
  输出后后台触发：
    - 经验候选抽取
    - 持久化筛选
    - 记忆冲突检测
    - 规律归纳与摘要更新
  结果：未来同类商品分析时，国家专家会带着更成熟的本国经验再次参与
```

### 3.3 数据流

```text
ProductInput
  → ProductProfile
  → CountryTaskPackage[]
  → CountryLaunchPlan[]
  → DirectorDebateResult
  → GlobalLaunchPlan
  → UI / Markdown Report / JSON Export
```

### 3.4 MVP 最终输出

| 输出 | 说明 |
|---|---|
| 商品画像 | 品类、功能、材质、视觉特征、风险敏感点 |
| 五国市场对比 | 机会分、风险分、素材成本、内容潜力、最终优先级 |
| 国家主打方向 | 每个国家最应该讲什么购买理由 |
| Listing | 本地标题、五点描述、广告关键词 |
| 短视频脚本 | hook、场景、旁白、字幕、CTA、风险提示 |
| 素材调整建议 | 需要补拍、替换、强调或避免的图片/视频内容 |
| 风险清单 | 文化、广告法、平台、功效声明、图片尺度风险 |
| 一周执行计划 | 上架、补图、拍视频、A/B 测试、人工复核任务 |

## 4. 角色与模块设计

### 4.1 Agent 划分

| Agent | 数量 | 是否区分国家 | 核心职责 |
|---|---:|---|---|
| 商品理解 Agent | 1 | 否 | 将商品输入转为结构化商品画像，约束后续 Agent 不胡编商品事实 |
| 国家专家 Agent | N | 是 | 基于国家 Profile、知识库和 Skills，生成本地化上市方案 |
| 全球运营总监 Agent | 1 | 否 | 分发任务、组织辩论、比较各国方案、输出市场优先级和执行计划 |

### 4.2 国家专家内部能力编排

```text
国家专家 Agent
  ├─ Trend Intelligence：trend-matching-skill
  ├─ Commerce Intelligence：competitor-review-mining-skill
  ├─ Cultural / Risk Intelligence：cultural-risk-review-skill
  └─ Content Intelligence：localized-content-skill
```

### 4.3 Agent 输入输出

| Agent | 输入 | 输出 | 下游 |
|---|---|---|---|
| 商品理解 Agent | 商品标题、图片、规格、材质、成本、平台 | ProductProfile | 全球运营总监、国家专家 |
| 全球运营总监 Agent | ProductProfile、目标国家、用户目标 | CountryTaskPackage[] | 国家专家 |
| 国家专家 Agent | ProductProfile、CountryProfile、国家知识库、任务包 | CountryLaunchPlan | 全球运营总监 |
| 全球运营总监 Agent | CountryLaunchPlan[] | GlobalLaunchPlan | 前端、报告导出 |

## 5. Skill 设计

### 5.1 Skill 总表

| Skill | 对应能力 | 调用者 | 作用 |
|---|---|---|---|
| product-intake-skill | 商品理解 | 商品理解 Agent | 抽取商品事实、卖点、约束、风险敏感声明 |
| trend-matching-skill | Trend Intelligence | 国家专家 Agent | 搜索/读取当地趋势并判断是否适合该商品 |
| competitor-review-mining-skill | Commerce Intelligence | 国家专家 Agent | 从竞品评论中提取购买动机、差评原因、差异化机会 |
| cultural-risk-review-skill | Cultural + Risk Intelligence | 国家专家 Agent | 检查文化禁忌、平台规则、广告法、图片尺度、敏感词 |
| localized-content-skill | Content Intelligence | 国家专家 Agent | 生成 Listing、关键词、短视频脚本、素材建议 |
| global-launch-decision-skill | 决策编排 | 全球运营总监 Agent | 汇总多国方案，组织辩论，输出排序和执行计划 |
| memory-extraction-skill | 候选经验抽取 | ReflectionNode（异步） | 从固定来源字段中抽取结构化 `MemoryCandidate[]` |
| memory-scoring-skill | 复用性打分 | Memory Scoring Service（异步） | 对 candidate 执行 6 维打分，输出 `MemoryScoreCard[]` |
| memory-summarize-skill | 记忆压缩 | SummaryUpdateNode（异步） | 将模式记忆和高价值 episodic memory 压缩为定长摘要写入 country_expert_summary 表，避免每次任务实时压缩带来的延迟 |

### 5.2 product-intake-skill

**输入**：

- 商品标题、描述、图片/图片描述
- 材质、颜色、尺寸、成本、库存
- 目标平台：Amazon / TikTok Shop / Shopify
- 用户目标：先测市场 / 快速上架 / 做品牌化 / 做短视频爆款

**输出**：

- 商品品类
- 核心功能
- 视觉特征
- 潜在卖点
- 可修改资产：Listing、图片、视频、包装、套装
- 不可编造事实：材质、检测结果、认证、UPF、尺寸
- 风险敏感声明：防晒、冷感、医疗、儿童、食品等

### 5.3 trend-matching-skill

**输入来源**：

| 来源 | MVP 方式 | 后续增强 |
|---|---|---|
| Google Trends | 离线趋势包 | 实时 Trends API/抓取 |
| TikTok Creative Center | 预置热门 hashtag/video 样本 | 按国家/行业/周期检索 |
| Pinterest Trends | 预置审美趋势样本 | 读取趋势图和关键词 |
| 平台榜单 | 预置榜单/竞品数据 | Amazon/Rakuten/TikTok Shop 榜单 |
| 节日库 | 本地 JSON | 动态日历和营销节点 |

**流程**：

```text
ProductProfile
  → 生成商品语义标签
  → 国家专家扩展本地关键词
  → 检索趋势候选
  → 计算 TrendMatchScore
  → 过滤高风险热点
  → 输出可用于 Listing/视频/素材的趋势角度
```

**第一版评分**：

```text
TrendMatchScore =
  30% 商品语义相关性
+ 20% 趋势增长速度
+ 15% 商业购买意图
+ 15% 内容创作可用性
+ 10% 国家文化适配度
+ 10% 素材执行可行性
- 风险惩罚
```

**过滤规则**：

- 政治、战争、灾害、宗教冲突、公共悲剧默认不可用于营销。
- 未经证实的健康/功效趋势不可直接用于声明。
- 与商品弱相关的流量热点只能作为 Content-only，不改变商品定位。

### 5.4 competitor-review-mining-skill

**输入**：

- 竞品标题、价格、评分、评论样本
- 国家、平台、类目
- ProductProfile

**输出**：

| 输出 | 说明 |
|---|---|
| purchase_motivations | 当地消费者为什么买 |
| common_complaints | 差评高频原因 |
| decision_barriers | 阻碍购买的疑虑 |
| differentiation_opportunities | 本商品可强调的差异点 |
| evidence | 评论片段或统计依据 |

### 5.5 cultural-risk-review-skill

**检查范围**：

- 文化禁忌：宗教、性别、身体展示、颜色/图案、节日误用。
- 广告法风险：绝对化用语、未经证实的功效承诺。
- 平台规则：敏感词、类目限制、图片规范。
- 商品事实：UPF、冷感、抗菌、防晒等声明是否有证据。
- 图片/视频风险：模特尺度、场景不适配、误导性展示。

**输出**：

```json
{
  "risk": "",
  "severity": "low | medium | high",
  "risk_type": "culture | platform | ad_claim | visual | product_fact",
  "suggestion": "",
  "needs_human_review": true
}
```

### 5.6 localized-content-skill

**输出**：

- 本地化 Listing 标题
- 五点描述
- 广告关键词
- 短视频脚本
- 图片/视频素材建议
- 达人 brief，可作为后续扩展

**短视频脚本结构**：

```json
{
  "hook": "",
  "scene_1": "",
  "scene_2": "",
  "scene_3": "",
  "voiceover": "",
  "caption": "",
  "cta": "",
  "visual_notes": [],
  "risk_notes": []
}
```

## 6. 国家专家设计

### 6.1 CountryProfile 结构

```json
{
  "market": "Japan",
  "consumer_preferences": [],
  "aesthetic_style": [],
  "content_style": [],
  "commerce_concerns": [],
  "platform_notes": [],
  "holiday_and_seasonality": [],
  "local_keywords": [],
  "risk_rules": [],
  "evidence_sources": []
}
```

### 6.2 国家专家内部流程

```text
任务开始（关键路径，目标 <100ms 准备完成）
  → 读 country_expert_summary 表（SQL，<5ms）→ 固定摘要 ~300 tokens
  → 读取 procedural memory（优先 `market + category + subcategory`，回退 `market + category + NULL`，SQL，<5ms）→ 分析顺序提示 ~100 tokens
  → ChromaDB Top-K 语义检索 episodic memory（按品类+国家+claim type，~50ms）→ 相关历史经验 ~300 tokens
  → 读取 CountryProfile（静态知识）
  → 检索国家知识库（ChromaDB）
  → 组装上下文：
      [静态专家人设 + 模式记忆摘要（cached）]
      [procedural hints]
      [动态 task_context（当次商品）]
      [少量最相关历史经验]
  → 调用 trend-matching-skill
  → 调用 competitor-review-mining-skill
  → 生成本地主打方向
  → 调用 cultural-risk-review-skill
  → 调用 localized-content-skill
  → 输出 CountryLaunchPlan（用户立即可见结果）

任务结束后（异步，不阻塞主流程）
  → ReflectionNode：抽取经验候选（candidates）
  → Hard Filter：程序规则过滤
  → Memory Scoring：对候选做复用性打分
  → Memory Decision：程序按阈值做持久化决策
  → Conflict Detection：检查与现有规律是否冲突
  → Episodic Store：写入事件级经验
  → Pattern Consolidation：同类经验累计到阈值后，归纳为模式规律
  → SummaryUpdateNode：更新 country_expert_summary 可见表面
  → Procedural Update（可选）：更新专家工作策略
```

### 6.2.1 持久化记忆分层

```text
国家专家记忆体系（四层）

Layer 0：Static Canonical Knowledge（静态知识）
  ├─ CountryProfile
  ├─ 国家知识库 / 风险规则 / 平台规则
  └─ 种子记忆

Layer 1：Episodic Memory（事件级经验）
  ├─ 单次分析形成的结构化经验记录
  ├─ 包含定位、风险、受众、素材、竞品、程序化提示
  └─ 用于检索、去重、冲突检测和归纳

Layer 2：Pattern Memory（模式规律）
  ├─ 跨商品提炼出的稳定规律
  ├─ 品类级偏好规律
  ├─ 内容风格规律
  └─ 风险高发类型

Layer 3：Procedural Memory（工作策略）
  ├─ 该国专家的优先检查顺序
  ├─ 高风险触发器
  └─ 哪类商品应先看 sizing / claim / imagery / seasonality
```

### 6.2.2 候选形成范围、映射与筛选规则

candidate 不直接从最终输出 schema 原样读取。程序先将 `CountryLaunchPlan` 和中间结构化结果映射为统一的 `MemoryExtractionInput`，再交给 `memory-extraction-skill`。

```text
CountryLaunchPlan + Intermediate Structured Results
  → Programmatic Mapping
  → MemoryExtractionInput
  → memory-extraction-skill
```

**MemoryExtractionInput 结构**：

```json
{
  "market": "",
  "platform": "",
  "category": "",
  "subcategory": "",
  "positioning_source": {},
  "risk_source": {},
  "trend_source": {},
  "competitor_source": {},
  "content_strategy_source": {},
  "evidence_source": []
}
```

**候选形成范围**：

1. `positioning source`
   - `primary_positioning`
   - `target_customer`
   - `top_selling_points`
2. `risk source`
   - `cultural_risks`
   - `required_asset_changes`
   - 风险相关 `evidence`
3. `trend source`
   - `trend_matches`
4. `competitor source`
   - `purchase_motivations`
   - `common_complaints`
   - `decision_barriers`
   - `differentiation_opportunities`
5. `content strategy source`
   - `listing_title`
   - `listing_bullets`
   - `ad_keywords`
   - `short_video_script`
   - `product_adjustment_suggestions`
6. `evidence source`
   - 仅做支撑引用，不单独形成 candidate

**不进入候选形成范围的字段**：

- 最终投放语言成稿 `localized_market_assets`
- 完整 listing 成稿全文
- 单次商品专属尺寸、颜色、材质细节文本
- 未绑定 evidence 的自由描述

**原字段到 MemoryExtractionInput 的映射表**：

| Memory source group | 原始来源 | 映射字段 |
|---|---|---|
| `positioning_source` | `CountryLaunchPlan` | `primary_positioning`、`target_customer`、`top_selling_points` |
| `risk_source` | `CountryLaunchPlan` + risk skill output | `cultural_risks`、`required_asset_changes`、`product_adjustment_suggestions` |
| `trend_source` | `TrendMatch[]` 或 `CountryLaunchPlan.trend_matches` | `trend_matches` |
| `competitor_source` | `CompetitorInsights` 或 `CountryLaunchPlan.competitor_insights` | `purchase_motivations`、`common_complaints`、`decision_barriers`、`differentiation_opportunities` |
| `content_strategy_source` | `CountryLaunchPlan` | `listing_title`、`listing_bullets`、`ad_keywords`、`short_video_script` |
| `evidence_source` | `CountryLaunchPlan.evidence` + skill evidence map | `evidence[]` |

**映射约束**：

- `positioning_source`、`risk_source`、`content_strategy_source` 直接从 `CountryLaunchPlan` 映射
- `trend_source`、`competitor_source` 优先使用中间结构化结果；若最终 schema 中已保留对应字段，则允许直接映射
- `content_strategy_source` 不读取 `localized_market_assets`
- `evidence_source` 统一转换为带 id 的 `Evidence[]`
- 程序生成 `evidence_id -> source_group` 索引，供 candidate 绑定引用

**每个国家每次运行的 candidate 数量配额**：

- 默认输出 6 条
- 上限 8 条
- `positioning_rule / audience_preference` 合计最多 2 条
- `risk_pattern / claim_rule / asset_preference` 合计最多 2 条
- `competition_pattern` 最多 1 条
- `content_preference` 最多 1 条
- `procedural_hint` 最多 1 条
- `counterexample` 最多 1 条

**程序硬过滤规则**：

- `evidence_refs` 为空：丢弃
- `candidate_type` 不在枚举内：丢弃
- `reusable = false`：丢弃
- `country_specific = false`：丢弃
- `supported_by_evidence = false`：丢弃
- 高风险候选且 `confidence = low`：丢弃
- 文本长度低于阈值：丢弃
- exact hash 重复：不新建，转 merge
- 与已有 episodic 相似度高于阈值：转 merge

### 6.2.3 经验提炼与复用性判定流程

系统按以下链路执行：

```text
CountryLaunchPlan
  → memory-extraction-skill
  → MemoryCandidate[]
  → Hard Filter
  → memory-scoring-skill
  → MemoryScoreCard[]
  → Program Threshold Decision
  → Episodic Memory / Merge / Conflict / Discard
  → Pattern Consolidation
  → Procedural Update
```

`memory-extraction-skill` 输出 `MemoryCandidate[]`。

`memory-scoring-skill` 输出 `MemoryScoreCard[]`，包含 6 维打分：

- `transferability_score`
- `country_specificity_score`
- `evidence_strength_score`
- `novelty_score`
- `scope_clarity_score`
- `stability_score`

分值范围统一为 `0~3`。

程序按分数和硬门槛做决策：

- `evidence_strength_score == 0`：discard
- `country_specificity_score == 0`：discard
- `scope_clarity_score == 0`：discard
- `total_score < 1.5`：discard
- `1.5 <= total_score < 2.2`：trace only
- `2.2 <= total_score < 2.8`：persist_as_episode
- `total_score >= 2.8` 且 support 足够：promote_to_pattern_candidate

### 6.2.4 结构化输出与校验

- `memory-extraction-skill` 输出 `MemoryCandidate[]`
- `memory-scoring-skill` 输出 `MemoryScoreCard[]`
- `pattern-consolidation` 输出 `PatternMemoryDraft[]`
- `procedural-update` 输出 `ProceduralMemoryDraft`

校验流程：

1. LLM 输出
2. Pydantic 校验
3. 失败则带错误回灌重试
4. 连续失败则不持久化，仅写 trace
5. 高风险候选校验失败则直接 discard

### 6.2.5 记忆读取与上下文注入

| 层 | 内容 | 预算 | 作用 |
|---|---|---:|---|
| Always-on Context | 国家静态人设 + Layer 2 pattern summary + risk summary | 300-600 tokens | 固定注入 |
| Task-relevant Episodic Recall | 与当前商品最相关的 3-5 条 Layer 1 经验 | 300-500 tokens | 首轮召回 |
| On-demand Deep Recall | 仅在高风险/高冲突时追加召回 | 动态 | 二次召回 |

episodic recall 检索 query 由程序构造：

`market + category + subcategory + claim_types + asset_types + platform`

召回排序分数由程序计算：

```text
score =
0.35 * semantic_similarity
+ 0.20 * category_match
+ 0.15 * claim_match
+ 0.10 * asset_match
+ 0.10 * recency_score
+ 0.10 * confidence_score
```

### 6.2.6 自进化机制

| 机制 | 触发条件 | 作用 |
|---|---|---|
| 记忆强化 | 同类经验被多次命中且后续分析仍支持 | 提升 confidence，进入 Layer 2 |
| 记忆衰减 | 趋势类 / 季节类经验超过时效窗口 | 降级 freshness，减少注入优先级 |
| 矛盾检测 | 新 episodic memory 与候选 pattern 经 `conflict-detection-skill` 判定为真实冲突 | 标记 conflict，不自动覆盖 |
| 记忆归档 | 长期未命中、低验证价值 | 从可见层移除，但保留审计记录 |
| 程序化更新 | 同类任务反复证明某检查顺序更优 | 更新 Layer 3 procedural memory |

**冷启动**：种子记忆直接写入 SQLite 记忆表。

**记忆注入的三层优化（防止上下文无限增长 + 降低任务启动延迟）**

| 优化层 | 问题 | 解决方案 | 效果 |
|---|---|---|---|
| 层一：检索压缩 | 记忆条目随分析次数线性增长，直接拼接会撑爆上下文 | 预计算 `country_expert_summary` 摘要表（~300 tokens），Top-K episodic recall（~300 tokens），总注入量固定 ~600-900 tokens | 上下文增量恒定，不随记忆积累增长 |
| 层二：Prompt Caching | System Prompt 每次重新计费，记忆摘要越长越贵 | System Prompt（含记忆摘要）定义为模块级静态对象 + `cache_control`，动态内容下推至 HumanMessage | 同会话内 system prompt 命中缓存，长摘要不重复计费 |
| 层三：异步整理 | Reflection / Scoring / Consolidation 在主流程内执行会阻塞输出 | CountryLaunchPlan 输出后立即返回用户，后台完成提炼、打分、归纳和摘要更新 | 主流程不等自学习，记忆更新在下次分析时生效 |

```python
# Prompt Caching 实现模式（LangGraph + LangChain Anthropic）
from langchain_core.messages import SystemMessage, HumanMessage

# 静态部分：模块级定义，不在 node 函数内重建
# 每次分析结束后异步更新 DB，下次启动时读取最新摘要重建此对象
def build_static_system_prompt(market: str, summary: str) -> SystemMessage:
    return SystemMessage(content=[{
        "type": "text",
        "text": f"""你是{market}市场专家，有丰富的跨境电商本地化经验。

【积累经验摘要】（来自历史分析，已归纳提炼）
{summary}
""",
        "cache_control": {"type": "ephemeral"}  # 命中缓存后此部分不重新计费
    }])

# 动态部分：每次任务特有，放入 HumanMessage
def build_task_context(task_package, top3_memories: list) -> HumanMessage:
    memory_text = "\n".join([f"- {m['content']}" for m in top3_memories])
    return HumanMessage(content=f"""<task_context>
商品：{task_package.product_title}
品类：{task_package.category}
本次最相关历史洞察（Top-3）：
{memory_text}
</task_context>

请分析该商品在{task_package.market}市场的上市方案。""")

# Node 函数内的调用逻辑
async def country_expert_node(state: CountryExpertState):
    market = state.task_package.market

    # 关键路径：两次快速读取，总计 <60ms
    summary_row = await db.fetch_one(
        "SELECT top_insights, common_risk_summary FROM country_expert_summary WHERE market=?",
        [market]
    )
    summary_text = format_summary(summary_row)           # ~300 tokens
    top3 = await chroma.query(market=market, category=state.task_package.category, k=3)  # ~50ms

    # 组装 prompt（静态部分可被缓存）
    system_msg = build_static_system_prompt(market, summary_text)
    task_msg = build_task_context(state.task_package, top3)

    result = await llm.ainvoke([system_msg, task_msg])

    # 异步触发反思（不阻塞当前节点返回）
    asyncio.create_task(reflect_and_update(market, result, state.task_package))

    return {"country_plan": parse_country_plan(result)}
```

### 6.3 国家专家输出统一 Schema

```json
{
  "market": "Japan",
  "market_fit_score": 86,
  "launch_priority": "High",
  "primary_positioning": "",
  "target_customer": "",
  "top_selling_points": [],
  "local_customer_concerns": [],
  "trend_matches": [],
  "competitor_insights": [],
  "content_angles": [],
  "listing_title": "",
  "listing_bullets": [],
  "ad_keywords": [],
  "short_video_script": {
    "hook": "",
    "scene_1": "",
    "scene_2": "",
    "scene_3": "",
    "voiceover": "",
    "caption": "",
    "cta": "",
    "visual_notes": [],
    "risk_notes": []
  },
  "visual_suggestions": [],
  "cultural_risks": [],
  "required_asset_changes": [],
  "product_adjustment_suggestions": [],
  "evidence": [
    {
      "type": "knowledge_base | trend | competitor_review | model_inference",
      "content": "",
      "confidence": "low | medium | high"
    }
  ]
}
```

### 6.4 国家主打方向输出用途

| 用途 | 说明 |
|---|---|
| 决定先打哪个市场 | 判断哪个国家值得优先上市，哪个国家需要补素材或暂缓 |
| 决定 Listing 怎么写 | 同一商品在不同国家突出不同购买理由 |
| 决定图片和视频素材怎么改 | 改场景、构图、模特、卖点图，而不一定改商品本身 |
| 决定广告和内容创意怎么做 | 生成当地短视频钩子、关键词、达人 brief |
| 判断是否需要产品微调 | 如颜色、尺码、包装、套装、收纳袋、检测证明 |
| 生成可执行任务 | 转成补图、拍视频、改 Listing、A/B 测试、风险复核任务 |

## 7. 全球运营总监设计

### 7.1 职责

全球运营总监 Agent 负责：

- 将 ProductProfile 转成各国任务包。
- 设定比较维度和评分 rubric。
- 汇总国家专家输出。
- 组织结构化辩论。
- 输出市场优先级和执行计划。

### 7.2 评分维度

| 维度 | 说明 |
|---|---|
| market_fit_score | 商品与当地需求/场景的匹配度 |
| content_potential_score | 当地短视频/社媒传播潜力 |
| risk_score | 文化、平台、广告、素材风险 |
| asset_cost_score | 需要补拍/改图/补证据的成本 |
| competition_score | 竞品强度和差异化难度 |
| evidence_confidence | 建议是否有知识库、趋势、评论依据 |

### 7.3 结构化辩论

| 轮次 | 参与方 | 输出 |
|---|---|---|
| Round 1：国家提案 | 国家专家 | 机会、主打方向、风险、素材需求、初始优先级 |
| Round 2：总监追问 | 全球总监 | 对高分高风险、低分高潜力市场提问 |
| Round 3：国家回应 | 被追问国家专家 | 补证据、修正风险、调整上市建议 |
| Final：总监裁决 | 全球总监 | 最终排序、进入策略、暂缓原因、一周任务 |

### 7.4 全球总监输出 Schema

```json
{
  "recommended_launch_order": [
    {
      "market": "Japan",
      "rank": 1,
      "strategy": "Launch first for stable conversion",
      "reason": "",
      "blocking_items": [],
      "first_week_tasks": []
    }
  ],
  "market_comparison": [
    {
      "market": "Japan",
      "market_fit_score": 86,
      "risk_score": 22,
      "asset_cost_score": 30,
      "content_potential_score": 78,
      "final_priority_score": 84
    }
  ],
  "debate_summary": [],
  "global_recommendation": "",
  "one_week_execution_plan": []
}
```

## 8. 数据与知识库设计

### 8.1 数据目录建议

```text
data/
  products/
    demo_sun_cardigan.json
  countries/
    us.profile.json
    japan.profile.json
    france.profile.json
    germany.profile.json
    gcc.profile.json
  knowledge_base/
    us.md
    japan.md
    france.md
    germany.md
    gcc.md
  trends/
    us_trends.json
    japan_trends.json
    france_trends.json
    germany_trends.json
    gcc_trends.json
  competitor_reviews/
    us_reviews.json
    japan_reviews.json
    france_reviews.json
    germany_reviews.json
    gcc_reviews.json
  rules/
    platform_rules.md
    risk_taxonomy.md
  seed_memory/              ← 新增：国家专家种子记忆
    us_seed.json
    japan_seed.json
    france_seed.json
    germany_seed.json
    gcc_seed.json
```

### 8.2 ProductProfile Schema

```json
{
  "product_id": "",
  "category": "",
  "title": "",
  "description": "",
  "materials": [],
  "colors": [],
  "sizes": [],
  "price_cost": null,
  "target_platforms": [],
  "core_functions": [],
  "visual_features": [],
  "potential_selling_points": [],
  "risk_sensitive_claims": [],
  "modifiable_assets": ["listing", "images", "video", "packaging", "bundle"],
  "non_modifiable_facts": []
}
```

### 8.3 Evidence 规范

```json
{
  "type": "knowledge_base | trend | competitor_review | platform_rule | accumulated_memory | model_inference",
  "source": "",
  "content": "",
  "confidence": "low | medium | high",
  "updated_at": ""
}
```

约束：

- `model_inference` 不能单独支撑高风险建议。
- `accumulated_memory` 来自国家专家历史分析积累，可支撑中等置信度建议，高风险建议仍需 `platform_rule` 佐证。
- 功效、认证、法规、平台规则必须来自 `platform_rule` 或人工确认数据。
- 趋势建议必须带时间窗口或数据更新时间。

## 9. 系统架构

### 9.1 逻辑架构

```text
Frontend Web App
  ├─ 商品上传
  ├─ Workflow 进度
  ├─ 五国专家对比
  ├─ 国家方案详情
  ├─ 风险审查
  ├─ 最终上市计划
  └─ 专家记忆库（展示各国专家积累的洞察条目）← 新增

Backend API
  ├─ Product Service
  ├─ Agent Orchestration Service
  ├─ Knowledge Retrieval Service
  ├─ Trend Matching Service
  ├─ Output Validation Service
  ├─ Memory Service（记忆读写、归纳触发、矛盾检测）← 新增
  └─ Report Export Service

Agent Layer
  ├─ Product Understanding Agent
  ├─ Country Expert Agents（含 ReflectionNode）← 更新
  └─ Global Director Agent

Skill Layer
  ├─ product-intake
  ├─ trend-matching
  ├─ competitor-review-mining
  ├─ cultural-risk-review
  ├─ localized-content
  └─ global-launch-decision

Data Layer
  ├─ Product Records
  ├─ Country Profiles
  ├─ Country Knowledge Base
  ├─ Trend Dataset
  ├─ Competitor Review Dataset
  ├─ Risk / Platform Rules
  └─ Country Expert Memory（SQLite + ChromaDB）← 新增
```

### 9.2 技术栈

| 层 | MVP 建议 | 说明 |
|---|---|---|
| 前端 | Next.js / React | 快速搭建工作台和结果页 |
| 后端 | FastAPI 或 Node.js | 提供商品、workflow、报告 API |
| Agent 编排 | LangGraph / Dify / 腾讯云 ADP / 火山 AgentKit | 固定工作流优先，后续动态图 |
| 知识库 | Markdown + JSON | MVP 可读、可维护、可调试 |
| 向量检索 | Chroma / pgvector | 用于国家知识库和规则检索 |
| 数据库 | SQLite / PostgreSQL | MVP 可先 SQLite |
| 模型 | LLM + Vision Model + Embedding | 图片理解、文本生成、检索 |
| 报告导出 | Markdown / PDF | 比赛 demo 和答辩材料复用 |

### 9.3 MVP 简化策略

| 模块 | 第一版实现 |
|---|---|
| 实时热点 | 使用离线趋势包，预留实时搜索接口 |
| 竞品评论 | 使用预置评论 JSON/CSV |
| 图片理解 | 可先用用户填写的图片描述，后接多模态模型 |
| 国家知识库 | 每国一个 profile JSON + 一个 markdown |
| Agent 编排 | 固定步骤 workflow，不做复杂自主规划 |
| 输出校验 | JSON schema 校验 + evidence 检查 |

## 10. 前端页面设计

| 页面 | 核心内容 | 对应 workflow |
|---|---|---|
| 商品上传页 | 商品图片、标题、材质、成本、目标平台、目标国家 | Step 1 |
| 商品画像页 | 品类、功能、卖点、限制条件、敏感声明 | Step 2 |
| Workflow 进度页 | 商品理解、五国分析、总监决策状态 | Step 3-6 |
| 五国对比页 | 机会、风险、素材成本、内容潜力、优先级 | Step 6 |
| 国家详情页 | 主打方向、Listing、关键词、短视频脚本、素材建议 | Step 4 |
| 风险审查页 | 各国风险等级、修改建议、人工复核点 | Step 4/6 |
| 最终计划页 | 上市顺序、一周任务、暂缓市场原因、报告导出 | Step 6 |

## 11. 实现计划

### Phase 0：规格固化

- 定义 ProductProfile、CountryProfile、CountryLaunchPlan、GlobalLaunchPlan schema
- 确定第一版国家列表
- 准备 demo 商品数据
- 准备五国 profile 和离线知识库
- 准备竞品评论样本和趋势样本

### Phase 1：命令行 / 后端离线闭环

实现顺序：

1. `product-intake-skill`：输入商品 JSON，输出 ProductProfile。
2. 国家专家固定 workflow：读取 Profile + 知识库 + 趋势 + 评论，输出 CountryLaunchPlan。
3. `localized-content-skill`：生成 Listing、关键词、短视频脚本。
4. `cultural-risk-review-skill`：给国家方案补充风险。
5. 全球运营总监：汇总五国方案，输出 GlobalLaunchPlan。
6. JSON schema 校验和 Markdown 报告导出。
7. `memory-extraction-skill`：抽取 `MemoryCandidate[]`
8. `memory-scoring-skill`：输出 `MemoryScoreCard[]`
9. `conflict-detection-skill`：输入 candidate + pattern options，输出 `ConflictVerdictList`
10. 程序决策：执行硬过滤、阈值判定、去重、冲突接纳、episodic 写入
11. 加载五国种子记忆（seed_memory JSON）
12. 归纳 pattern memory，更新 summary surface 与 procedural memory

验收标准：

- 输入一个商品 JSON 后，可稳定生成完整多国上市方案。
- 五个国家输出明显不同。
- 每个国家至少有 3 条 evidence。
- 每个国家至少有 1 条短视频脚本。
- 来自记忆的建议在 evidence 中标注 `accumulated_memory` 类型

### Phase 2：Web Demo

实现顺序：

1. 商品上传页。
2. Workflow 进度页。
3. 五国市场对比页。
4. 国家详情页。
5. 风险审查页。
6. 最终计划页和报告导出。
7. 专家记忆库页面：展示各国专家已积累的洞察条目、条目来源、置信度。← 新增
8. Memory Service：归纳触发、记忆衰减、矛盾检测、summary 更新

验收标准：

- 可以一键加载 demo 商品。
- 可以展示五国并行分析结果。
- 可以查看每国 Listing、脚本、风险和素材建议。
- 可以导出 Markdown 报告。
- 可以在"专家记忆库"页面查看各国专家的历史洞察，并找到至少一条"来自记忆"的建议在分析输出中被引用。← 新增

### Phase 3：增强版

- 接入实时趋势搜索（MCP：Tavily/Brave Search）。
- 支持用户上传竞品评论 CSV。
- 支持多模态图片理解。
- 支持新增国家配置。
- 支持 A/B 测试计划。
- 支持接入店铺历史数据和广告数据。
- 国家专家记忆 RAG 检索（ChromaDB 语义检索历史洞察，替代全量读取）。← 新增
- Honcho 风格用户建模：记录用户对哪些国家/品类最关注，个性化分析优先级。← 新增

## 12. Demo 配置

### 12.1 Demo 商品

**商品**：女士防晒开衫 / 度假罩衫

**用途**：

- 验证国家差异化输出
- 验证素材适配与风险识别
- 验证短视频脚本输出

### 12.2 Demo 国家

| 国家/市场 | 代表差异 | 防晒开衫主打方向示例 |
|---|---|---|
| 美国 | UGC、TikTok、直接痛点表达 | beach cover-up、summer outfit、3 ways to style |
| 日本 | 精细化、通勤、收纳、克制表达 | 日焼け対策、冷感、通勤、包内收纳 |
| 法国 | 审美、度假、生活方式 | Riviera vacation、极简搭配、自然材质 |
| 德国 | 参数、质量、认证、理性购买 | UV-Schutz、材质、耐洗、可靠性 |
| 阿联酋 / GCC | 中东文化适配、保守穿搭 | modest layering、家庭出游、图片尺度风险 |

### 12.3 Demo 预期裁决示例

```text
日本：优先级高。防晒、通勤、收纳场景明确，文化风险低，适合先做稳定转化。
美国：优先级高。TikTok UGC 潜力强，但竞争激烈，需要强视频素材。
法国：优先级中。适合法式度假定位，但需要升级图片质感。
德国：优先级中。需补 UPF、材质、耐洗依据后再强化投放。
阿联酋：优先级中低。需求存在，但原始模特图不适合直接使用，需补保守穿搭素材。
```

## 13. 质量评估

| 指标 | 说明 | 验收方式 |
|---|---|---|
| 输出完整率 | 是否生成所有国家的方案、Listing、脚本、风险和任务 | schema 校验 |
| 本地化差异度 | 不同国家输出是否真正不同 | 人工评审 + embedding 相似度辅助 |
| evidence 覆盖率 | 关键建议是否带依据 | evidence 字段检查 |
| 风险召回率 | 是否识别文化、平台、图片、功效风险 | 风险 checklist |
| 可执行性 | 是否能转成补图、拍视频、改 Listing、A/B 测试任务 | 任务清单评审 |
| 幻觉控制 | 是否区分知识库、趋势、评论、模型推断 | evidence 类型检查 |
| Demo 稳定性 | 离线数据下是否稳定跑完闭环 | 连续运行测试 |
| 记忆利用率 | 输出中有多少高价值建议明确来自历史经验 | evidence 类型检查 + trace |
| 专家进化效果 | 同一国家专家在累计分析后是否更稳定、更具体、更具国家差异 | A/B：无记忆 vs episodic vs pattern vs procedural |
| 记忆污染率 | 被写入长期记忆后又被冲突或人工判错的比例 | conflict / review 统计 |

## 14. 风险控制

| 风险 | 控制策略 |
|---|---|
| 国家专家同质化 | 每国独立 Profile、知识库、本地关键词和风险规则；持久化记忆进一步从数据中涌现差异 |
| 热点过时 | 稳定知识和动态趋势分层；趋势输出带更新时间；趋势类记忆90天自动衰减 |
| 盲目蹭热点 | 趋势必须通过商品相关性、商业意图、文化风险过滤 |
| 文化误判 | 高风险建议标记人工复核；宗教、政治、性别议题保守处理 |
| 法规幻觉 | 功效、认证、平台规则必须带证据；不确定则不建议直接使用 |
| 输出不可比较 | 国家专家强制使用统一 CountryLaunchPlan schema |
| Demo 不稳定 | MVP 使用离线趋势包和评论样本，实时搜索作为后续增强 |
| 记忆污染 | 矛盾检测：新记忆写入前检查冲突，冲突标记而非自动覆盖；低置信度记忆不支撑高风险建议 |
| 种子记忆质量差 | 种子记忆内容来自真实市场调研，不使用 LLM 生成的通用描述 |

## 15. 实现约束

| 模块 | 实现约束 |
|---|---|
| 国家专家 Agent 网络 | 每个国家专家绑定独立 `CountryProfile`、知识库、记忆库、summary surface、procedural memory |
| 持久化记忆 | 单次分析只生成 `MemoryCandidate[]`；入库前必须经过硬过滤、打分、去重、冲突检测 |
| 本地化输出 | 统一 `CountryLaunchPlan` schema；关键建议必须带 evidence |
| 结构化辩论 | 辩论写入 `debate_history`；总监裁决影响最终排序和执行计划 |
| 风险审查 | 高风险建议输出风险等级、修改建议、人工复核点 |
| 趋势匹配 | 趋势输出带时间窗口；高风险热点在 trend stage 过滤 |
| 幻觉控制 | `model_inference` 不单独支撑高风险建议；高风险建议需 evidence 支撑 |
| 可扩展性 | 新增国家时增加 `CountryProfile`、知识库、种子记忆、平台规则配置 |

## 16. 国家专家记忆系统 Schema

### 16.1 数据库表设计

```sql
-- Layer 1：事件级经验
CREATE TABLE country_episode_memory (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    market      TEXT    NOT NULL,
    product_id  TEXT,
    platform    TEXT,
    category    TEXT,
    subcategory TEXT,
    claim_types TEXT,                          -- JSON array
    asset_types TEXT,                          -- JSON array
    memory_type TEXT    NOT NULL,              -- 'positioning_rule' | 'risk_pattern' | 'claim_rule' | 'audience_preference' | 'asset_preference' | 'competition_pattern' | 'content_preference' | 'procedural_hint' | 'counterexample'
    statement   TEXT    NOT NULL,
    rationale   TEXT,
    applicability_scope TEXT,                  -- JSON object
    confidence  TEXT    DEFAULT 'medium',      -- 'low' | 'medium' | 'high'
    novelty_score REAL DEFAULT 0.0,
    reusable    INTEGER DEFAULT 1,
    country_specific INTEGER DEFAULT 1,
    evidence_refs TEXT,                        -- JSON array
    source_run_id TEXT,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at  TIMESTAMP
);

-- Layer 2：模式规律
CREATE TABLE country_pattern_memory (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    market              TEXT NOT NULL,
    category            TEXT,
    subcategory         TEXT,
    pattern_type        TEXT NOT NULL,         -- 'positioning' | 'risk' | 'content' | 'procedural'
    scope_key           TEXT,                  -- 例如 japan|amazon|apparel|uv_claim
    statement           TEXT NOT NULL,
    support_episode_ids TEXT,                  -- JSON array
    support_count       INTEGER DEFAULT 0,
    contradiction_count INTEGER DEFAULT 0,
    confidence          TEXT DEFAULT 'medium',
    freshness_score     REAL DEFAULT 1.0,
    last_validated_at   TIMESTAMP,
    last_consolidated_at TIMESTAMP
);

-- 记忆冲突队列
CREATE TABLE country_memory_conflicts (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    market              TEXT NOT NULL,
    pattern_id          INTEGER,
    conflicting_episode_ids TEXT,              -- JSON array
    conflict_reason     TEXT,
    status              TEXT DEFAULT 'open',   -- 'open' | 'resolved' | 'ignored'
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Layer 3：专家工作策略
CREATE TABLE country_procedural_memory (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    market              TEXT NOT NULL,
    category            TEXT,
    subcategory         TEXT,
    checklist_json      TEXT,
    preferred_reasoning_order TEXT,
    high_risk_triggers  TEXT,                  -- JSON array
    last_updated        TIMESTAMP
);

-- 各国专家记忆可见层（固定长度，<5ms 读取）
-- 作用：避免任务开始时全表扫描 episode/pattern/procedural memory
CREATE TABLE country_expert_summary (
    market              TEXT PRIMARY KEY,
    analysis_count      INTEGER DEFAULT 0,
    top_patterns        TEXT,                  -- JSON array，Top 5 pattern（压缩后 ~150 tokens）
    risk_summary        TEXT,                  -- 高频风险摘要（~100 tokens）
    procedural_hint_text TEXT,                 -- 专家工作策略摘要（~80 tokens）
    category_patterns   TEXT,                  -- JSON object，品类偏好规律（~50 tokens）
    last_updated        TIMESTAMP
);
```

### 16.2 种子记忆格式

```json
{
  "market": "Japan",
  "seed_insights": [
    {
      "category": "apparel",
      "memory_type": "insight",
      "content": "防护类服装在日本强调JIS/UPF等认证数据比功效描述有效。消费者更信任第三方标准而非卖家自述。",
      "confidence": "high"
    },
    {
      "category": "apparel",
      "memory_type": "insight",
      "content": "日本女装消费者对“收纳便携”的重视度高于欧美市场，可折叠/可压缩是强差异化卖点。",
      "confidence": "high"
    }
  ],
  "seed_risk_patterns": [
    {
      "memory_type": "risk_pattern",
      "content": "日本广告法严格限制“最”“第一”等绝对化表达，此类词汇需在文化风险审查中标记。",
      "confidence": "high"
    }
  ]
}
```

### 16.3 结构化候选与打分输出

```json
{
  "memory_candidates": [
    {
      "candidate_type": "risk_pattern",
      "statement": "GCC 女装素材中，露肤和海滩场景比文案更早触发风险判断，应优先检查主图和视频开场镜头。",
      "market": "GCC",
      "platform": "TikTok Shop",
      "category": "apparel",
      "claim_types": [],
      "asset_types": ["image", "video"],
      "reusable": true,
      "country_specific": true,
      "supported_by_evidence": true,
      "evidence_refs": ["risk_1", "kb_3"],
      "time_sensitivity": "stable",
      "confidence": "high",
      "persist_recommendation": true
    }
  ]
}
```

```json
{
  "memory_scorecards": [
    {
      "candidate_id": "cand_001",
      "transferability_score": 3,
      "country_specificity_score": 3,
      "evidence_strength_score": 3,
      "novelty_score": 2,
      "scope_clarity_score": 3,
      "stability_score": 3,
      "score_reason_brief": "可迁移、国家特异、证据充分"
    }
  ]
}
```

## 17. 最小可交付清单

| 交付物 | 内容 |
|---|---|
| Agent Workflow | 商品理解 Agent、五国专家 Agent（含 Extraction / Scoring / Consolidation）、全球运营总监 Agent |
| Skills | product-intake、trend-matching、competitor-review-mining、cultural-risk-review、localized-content、global-launch-decision、memory-extraction、memory-scoring、memory-summarize |
| Knowledge Base | 五国 Profile、国家知识库、平台规则、风险分类、趋势样本、竞品评论样本 |
| 种子记忆 | 五国专家种子记忆 JSON（每国至少3条高置信度洞察 + 1条风险模式） |
| Memory Service | ReflectionNode（候选抽取）、Memory Scoring、Program Decision、Pattern Consolidation、MemoryRetriever、矛盾检测 |
| Backend MVP | 输入商品 JSON，输出 CountryLaunchPlan[] 和 GlobalLaunchPlan |
| Web Demo | 商品上传、Workflow 进度、五国对比、国家详情、风险审查、最终计划、专家记忆库 |
| Demo Report | 女士防晒开衫五国上市方案 |
| Pitch Material | 痛点、workflow、架构、创新点、答辩质疑 |

## 18. 最小闭环

第一版只需要聚焦一个强闭环：

```text
上传商品
  → 商品理解
  → 国家专家并行分析
  → 国家专家读取静态知识 + 模式记忆 + 相关历史经验
  → 国家专家内部调用趋势/竞品/风险/内容 Skills
  → 全球运营总监辩论与排序
  → 输出多国上市计划和短视频脚本
  → 后台完成经验提炼、筛选、归纳与摘要更新
```

实现顺序：

1. 跑通离线闭环
2. 完成 memory pipeline
3. 补 API / Web Demo
4. 接入实时趋势和真实平台数据
