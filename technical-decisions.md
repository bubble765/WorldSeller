# WorldSeller 技术决策文档

> 本文档回答架构选型中的六个核心问题，作为构建计划的技术补充说明。

---

## 问题3：为什么选 LangGraph？Agent 编排架构对比

### 主流 Agent 编排方案横向对比

| 维度 | LangGraph | Dify | AutoGen | CrewAI | 纯函数调用 |
|------|-----------|------|---------|--------|-----------|
| **控制粒度** | 极高（节点/边/状态完全自定义） | 低（可视化拖拽，逻辑固化） | 中（对话驱动，难以精确控制） | 中（角色驱动，流程较松散） | 极高（但需自己实现所有基础设施） |
| **并行执行** | 原生支持（Send API fan-out） | 不支持真正并行 | 不支持 | 不支持 | 需手写 asyncio |
| **状态持久化** | 内置 Checkpoint（SQLite/Redis） | 平台托管，不可控 | 无 | 无 | 需自己实现 |
| **确定性** | 高（有向图，流程可预测） | 中 | 低（LLM 驱动路由） | 低 | 高 |
| **调试可观测** | LangSmith 全链路追踪 | 平台日志 | 有限 | 有限 | 需自己埋点 |
| **Python 生态** | 完整（LangChain 生态） | 独立平台 | 完整 | 完整 | 完整 |
| **生产可用性** | 高（已有大量生产案例） | 中（适合原型） | 低（研究向） | 中 | 高（但开发成本极高） |

### WorldSeller 选 LangGraph 的强说服力理由

**理由1：五国并行是硬需求，LangGraph 是唯一原生支持的方案**

WorldSeller 的核心性能瓶颈在于五个国家专家 Agent 必须并行运行，否则串行执行耗时将是并行的5倍。LangGraph 的 `Send` API 专为 fan-out/fan-in 模式设计：

```python
# 一行代码实现五国并行
def dispatch_to_experts(state: WorkflowState) -> list[Send]:
    return [Send("country_expert", {"country": pkg}) for pkg in state.task_packages]
```

其他框架（Dify、CrewAI）没有等价的原生并行机制。

**理由2：辩论轮次需要精确的条件循环，LangGraph 的条件边是最优解**

全球运营总监的4轮辩论需要：执行辩论 → 判断是否达到共识 → 未达到则继续下一轮 → 达到则输出结果。这是一个带状态的条件循环，LangGraph 的条件边（conditional edges）天然支持：

```python
graph.add_conditional_edges(
    "debate_round",
    should_continue_debate,  # 返回 "continue" 或 "finalize"
    {"continue": "debate_round", "finalize": "output_node"}
)
```

用 Dify 或 AutoGen 实现这个逻辑需要大量 hack，且不可靠。

**理由3：Checkpoint 机制让长任务可恢复，对用户体验至关重要**

五国分析 + 辩论总耗时可能达到 2-5 分钟。LangGraph 内置 Checkpoint 可以在任意节点保存状态，网络中断后可从断点恢复，而不是重新开始。这对 Web Demo 的用户体验是关键差异。

**理由4：与 FastAPI SSE 的集成是最自然的**

LangGraph 的 `astream_events` 接口直接输出结构化事件流，可以无缝接入 FastAPI 的 `EventSourceResponse`，实现实时进度推送。其他框架需要自己实现事件系统。

**结论**：LangGraph 不是"随便选一个"，而是在 WorldSeller 的具体约束（并行、条件循环、长任务、SSE）下唯一能以最低成本满足所有需求的方案。

---

## 问题4：模型选择策略

### 任务分层与模型配置

WorldSeller 的任务按复杂度分三层，对应不同模型：

| 任务层 | 具体任务 | 推荐模型 | 理由 |
|--------|---------|---------|------|
| **高复杂度推理** | 全球运营总监辩论、市场优先级决策、文化风险深度分析 | GPT-4o / Claude 3.5 Sonnet | 需要跨文化理解、多维度权衡、长上下文推理 |
| **中复杂度生成** | 本地化 Listing 生成、短视频脚本创作、竞品评论挖掘 | GPT-4o-mini / Claude 3 Haiku | 结构化输出任务，质量要求高但不需要最强推理 |
| **轻量结构化** | 商品信息解析（ProductProfile）、趋势匹配评分 | GPT-4o-mini / Gemini Flash | 输入输出格式固定，速度优先 |
| **向量嵌入** | 知识库语义检索 | text-embedding-3-small | 成本低，效果足够 |
| **图像理解** | 商品图片分析（Phase 3） | GPT-4o Vision / Claude 3.5 Sonnet | 多模态能力 |

### MVP 阶段推荐配置

```python
# config.py
LLM_CONFIG = {
    "director": {
        "model": "gpt-4o",           # 总监辩论用最强模型
        "temperature": 0.3,           # 低温度保证决策一致性
        "max_tokens": 4096
    },
    "country_expert": {
        "model": "gpt-4o-mini",      # 专家分析用中等模型，控制成本
        "temperature": 0.7,           # 适度创意用于内容生成
        "max_tokens": 3000
    },
    "product_intake": {
        "model": "gpt-4o-mini",      # 结构化解析，轻量即可
        "temperature": 0.1,
        "max_tokens": 1000
    },
    "embedding": {
        "model": "text-embedding-3-small"
    }
}
```

### 模型抽象层设计（支持后期换模型）

通过 LangChain 的统一接口，可以在不改业务代码的情况下切换模型提供商：

```python
# 支持 OpenAI / Anthropic / 本地 Ollama 无缝切换
from langchain_openai import ChatOpenAI
from langchain_anthropic import ChatAnthropic

def get_llm(task_type: str) -> BaseChatModel:
    config = LLM_CONFIG[task_type]
    if settings.LLM_PROVIDER == "openai":
        return ChatOpenAI(**config)
    elif settings.LLM_PROVIDER == "anthropic":
        return ChatAnthropic(**config)
```

### 成本估算（单次完整分析）

| 阶段 | Token 消耗（估算） | 费用（GPT-4o-mini 为主） |
|------|-----------------|----------------------|
| 商品理解 | ~500 tokens | ~$0.0003 |
| 五国专家（×5） | ~3000 tokens/国 | ~$0.009 |
| 总监辩论（GPT-4o） | ~5000 tokens | ~$0.025 |
| **合计** | **~20,500 tokens** | **~$0.035/次** |

---

## 问题5：MCP 和 RAG 的考虑

### MCP（Model Context Protocol）的适用场景

MCP 是让 LLM 调用外部工具/数据源的标准协议。WorldSeller 中以下场景适合引入 MCP：

**当前 MVP 阶段（离线数据，不需要 MCP）：**
- 趋势数据、竞品评论、国家知识库均为本地 JSON/MD 文件
- 直接读取文件即可，引入 MCP 反而增加复杂度

**Phase 3 增强阶段（强烈建议引入 MCP）：**

| MCP 工具 | 用途 | 对应 Skill |
|---------|------|-----------|
| `web-search` (Brave/Tavily) | 实时获取各国趋势关键词 | trend-matching-skill |
| `amazon-product-api` | 实时竞品数据和评论 | competitor-review-mining-skill |
| `tiktok-creative-center` | TikTok 实时热点和音乐趋势 | trend-matching-skill |
| `currency-exchange` | 实时汇率用于定价建议 | global-launch-decision-skill |
| `translation-api` | 本地化内容多语言翻译 | localized-content-skill |

**MCP 集成方式（LangGraph + MCP）：**
```python
# 通过 LangChain MCP adapter 集成
from langchain_mcp_adapters.client import MultiServerMCPClient

async with MultiServerMCPClient({
    "tavily": {"command": "npx", "args": ["-y", "tavily-mcp"]},
    "amazon": {"url": "http://amazon-mcp-server:8080/sse"}
}) as client:
    tools = client.get_tools()
    # 将 tools 注入到对应 Skill 的 LLM 调用中
```

### RAG vs 现有文件方式的选择

**结论：MVP 用文件方式，Phase 2 起引入 RAG，两者并存互补。**

| 对比维度 | 直接读文件（当前方案） | RAG（ChromaDB 语义检索） |
|---------|---------------------|----------------------|
| **适合内容** | 结构化 JSON Profile、规则文档 | 长篇知识库 MD、非结构化文本 |
| **查询方式** | 精确字段读取 | 语义相似度检索 |
| **更新成本** | 直接编辑文件 | 需重新向量化 |
| **召回质量** | 100%（全量读取） | 取决于 embedding 质量 |
| **适用场景** | CountryProfile（字段固定）、趋势 JSON | 知识库 MD（内容长、需按需检索） |

**推荐的混合策略：**

```
查询路径：
1. CountryProfile 字段 → 直接读 JSON（精确，不走 RAG）
2. 趋势/评论数据 → 直接读 JSON（结构化，不走 RAG）
3. 知识库 MD（文化背景、平台规则）→ ChromaDB 语义检索
   └─ 相似度 < 0.7 → 降级为全文读取
4. 风险规则 → 直接读 MD（规则类内容不适合语义检索）
```

**RAG 的知识库分块策略：**
```python
# 按章节分块，保留上下文
text_splitter = MarkdownHeaderTextSplitter(
    headers_to_split_on=[("##", "section"), ("###", "subsection")]
)
# 每块 500 tokens，重叠 50 tokens
```

---

## 问题6：Memory 管理策略

### 短期记忆（Session Memory）

**定义**：单次 workflow 执行过程中的上下文，从商品上传到输出结果。

**实现方式**：LangGraph `WorkflowState`（TypedDict）

```python
class WorkflowState(TypedDict):
    # 短期记忆：本次任务的完整上下文
    product_input: ProductInput           # 用户输入
    product_profile: ProductProfile       # 商品理解结果
    task_packages: list[CountryTaskPackage]  # 总监分发的任务包
    country_plans: list[CountryLaunchPlan]   # 五国专家输出
    debate_history: list[DebateRound]        # 辩论过程（4轮）
    global_plan: GlobalLaunchPlan            # 最终输出
    progress_events: list[ProgressEvent]     # SSE 进度事件
```

**特点**：
- 存活周期：单次 workflow 执行（分钟级）
- 存储位置：内存（LangGraph State）+ LangGraph Checkpoint（SQLite，用于断点恢复）
- 国家专家 Agent 可以读取 `product_profile` 和 `task_packages`，但不能读取其他国家的结果（避免相互影响）

### 长期记忆（Persistent Memory）

**定义**：跨 workflow 执行的持久化知识，用于提升后续分析质量。

**分层设计：**

| 记忆层 | 内容 | 存储 | 更新频率 |
|--------|------|------|---------|
| **系统知识库** | 五国文化/平台规则/风险分类 | Markdown 文件 + ChromaDB | 人工维护，低频 |
| **商品历史** | 历史分析过的商品 Profile | SQLite `products` 表 | 每次分析后写入 |
| **市场洞察积累** | 历史分析中发现的高置信度 evidence | SQLite `market_insights` 表 | 每次分析后提取 |
| **用户偏好** | 用户对某国家/平台的历史选择 | SQLite `user_preferences` 表 | Phase 3 实现 |

### 国家专家 Agent 的持久化记忆

**可以实现，且有明确价值。** 设计如下：

```python
# 国家专家 Agent 的记忆结构
class CountryExpertMemory(BaseModel):
    market: str                          # 国家标识
    
    # 从历史分析中积累的洞察
    high_confidence_insights: list[str]  # 高置信度市场洞察
    successful_positioning: list[str]    # 历史上效果好的定位方向
    common_risk_patterns: list[str]      # 该国常见风险模式
    
    # 统计信息
    analysis_count: int                  # 分析过的商品数量
    last_updated: datetime
```

**记忆注入方式：**
```python
async def run_country_expert(state: CountryExpertState) -> CountryLaunchPlan:
    market = state.task_package.market
    
    # 1. 加载该国专家的历史记忆
    memory = await load_country_memory(market)
    
    # 2. 将记忆注入 System Prompt
    system_prompt = f"""
    你是{market}市场专家。
    
    基于历史分析积累的洞察：
    {memory.high_confidence_insights}
    
    该市场常见风险模式：
    {memory.common_risk_patterns}
    
    请结合以上经验分析当前商品...
    """
    
    # 3. 执行分析
    result = await llm.ainvoke(system_prompt + current_task)
    
    # 4. 分析完成后，提取新洞察写回记忆
    await update_country_memory(market, result)
    
    return result
```

**MVP 阶段的简化实现：**
- Phase 1：国家专家无持久化记忆，每次从零开始（离线闭环验证）
- Phase 2：引入 SQLite 存储历史洞察，每次分析后自动提取并写入
- Phase 3：记忆检索引入 RAG，支持"找出历史上类似商品在该国的分析结论"

### 记忆管理总结图

```
短期记忆（Session）
└── LangGraph WorkflowState
    ├── 存活：单次任务（分钟级）
    ├── 范围：当前 workflow 所有节点共享
    └── 持久化：LangGraph Checkpoint → SQLite（断点恢复用）

长期记忆（Persistent）
├── 系统知识库（只读）
│   ├── 五国 CountryProfile JSON
│   ├── 知识库 MD → ChromaDB 向量索引
│   └── 风险规则 MD
├── 商品历史（读写）
│   └── SQLite products 表
├── 市场洞察积累（读写）
│   └── SQLite market_insights 表（Phase 2）
└── 国家专家记忆（读写）
    └── SQLite country_expert_memory 表（Phase 2）
```

---

## 决策汇总

| 问题 | 决策 | 核心理由 |
|------|------|---------|
| Agent 编排 | **LangGraph** | 唯一原生支持并行 fan-out + 条件循环 + Checkpoint 的方案 |
| 主力模型 | **GPT-4o（总监）+ GPT-4o-mini（专家）** | 按任务复杂度分层，平衡质量与成本 |
| MCP | **MVP 不引入，Phase 3 引入实时数据工具** | 离线数据足够验证核心逻辑，MCP 是增强层 |
| 知识库方案 | **文件直读（结构化）+ ChromaDB RAG（知识库 MD）** | 混合策略，各取所长 |
| 短期记忆 | **LangGraph WorkflowState** | 框架原生，零额外成本 |
| 长期记忆 | **SQLite 分表存储，Phase 2 引入国家专家记忆** | 渐进式，MVP 不过度设计 |
