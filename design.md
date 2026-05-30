# WorldSeller Frontend Design

## 1. 文档目的

本文档描述当前 `frontend/` 目录所实现的前端设计状态，目标是把现有页面结构、视觉语言、交互路径和内容边界记录下来，作为后续优化、重构和视觉升级的基线。

这不是理想态设计稿，而是基于当前代码实现的现状文档。

---

## 2. 产品定位

### 2.1 当前定位

当前前端已经从“内部工作台/调试台”转向“面向卖家的产品界面”。

WorldSeller 当前在前端表达的是：

- 它不是一个技术控制台
- 它不是一个全链路 ERP
- 它不是“上市系统”
- 它是一个帮助跨境卖家把单个商品转化为多市场本地化建议的产品

### 2.2 核心承诺

当前封面页和功能页共同传递的核心承诺是：

- 你拥有一支会持续进化的本地化商品顾问团队
- 一个商品可以长出适合不同市场的卖点、文案与行动建议
- 系统输出的是“国家优先级 + 国家建议 + 推荐依据”

---

## 3. 信息架构

当前前端的主路由结构如下：

- `/`
  封面页 / 品牌入口页
- `/workspace`
  功能首页 / 能力说明页
- `/upload`
  商品输入页
- `/workflow/[runId]`
  运行进度页
- `/result/[runId]`
  结果页

对应用户路径：

1. 先从封面页建立品牌感知
2. 进入功能页理解系统输出结构
3. 进入上传页提交商品信息
4. 在进度页跟踪分析过程
5. 在结果页查看国家建议与推荐依据

---

## 4. 页面设计

## 4.1 封面页 `/`

对应文件：

- [frontend/app/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/page.tsx)

### 页面目标

封面页的目标不是展示功能明细，而是完成三件事：

- 建立品牌第一印象
- 用一句主张解释产品价值
- 引导用户进入功能页或直接开始分析

### 当前布局

封面页采用左右双栏结构：

- 左侧为品牌文案区
- 右侧为成功案例海报区

左侧内容包含：

- 大标题：`WorldSeller`
- 主句：`你的本地化商品顾问团队，会随着每一次分析持续进化。`
- 副句：`让一个商品长出适合不同市场的卖点、文案与行动建议。`
- 说明句：解释系统会分析市场契合度、用户偏好、风险与本地化表达
- CTA：
  - `进入功能页`
  - `直接开始分析`

右侧内容是一个“成功案例海报式视觉”，而不是截图或后台卡片。它包含：

- 海报顶部文案区
- 中间商品主视觉
- 左右信息贴纸
- 底部能力标签
- `Success Case` 徽标

### 设计意图

封面页右侧的视觉不是在“展示真实数据面板”，而是在模拟一个经过本地化包装后的商品营销案例，用来传达：

- WorldSeller 不是单纯出结论
- 它会帮助商品形成具体的市场表达
- 结果更接近“可用的商品策略资产”

### 当前问题

从产品表达角度看，封面页已经比工具首页更接近真实产品，但仍有几个明显边界：

- 右侧视觉仍是代码生成的抽象海报，不是真实商品图
- 海报中的英文文案与左侧中文叙事存在轻微割裂
- 封面页还没有引入真实客户案例或真实结果数据

---

## 4.2 功能页 `/workspace`

对应文件：

- [frontend/app/workspace/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/workspace/page.tsx)

### 页面目标

功能页承担“能力总览”的作用，帮助用户理解：

- 系统主要输出什么
- 用户能看到哪些层级的结果
- 下一步应该如何开始

### 当前布局

采用双栏面板布局：

- 左栏：价值概述与主要入口
- 右栏：结果结构说明

左栏包含：

- `Product Advice` 眉标题
- 主标题：`让一个商品长出适合不同市场的卖点、文案与行动建议`
- 三个指标块：
  - 输出内容：国家方案
  - 核心能力：本地化建议
  - 决策方式：优先级排序
- 操作按钮：
  - `开始新分析`
  - `总览`
  - `返回封面`

右栏包含三段说明：

1. 市场优先级
2. 国家详情方案
3. 推荐依据说明

### 设计意图

该页的作用不是装饰，而是用最少的认知成本解释结果结构。相比封面页，它更偏“产品说明页”。

### 当前问题

- `总览` 按钮当前指向 `/workspace`，功能上更像“当前页状态按钮”，实际信息增量不高
- 页面还是偏静态说明，缺少真实结果缩略展示
- 左侧信息强度较弱，后续可考虑加入一个小型结果预览模块

---

## 4.3 上传页 `/upload`

对应文件：

- [frontend/app/upload/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/upload/page.tsx)
- [frontend/components/ProductForm.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/ProductForm.tsx)

### 页面目标

上传页是商品输入入口，负责把用户的商品信息组织成后端可直接消费的 `workflow run` 请求。

### 当前输入结构

表单包含：

- 商品标题
- 商品描述
- 材质
- 认证
- 平台
- 目标国家
- 参考售价
- 图片描述
- 商品图片，最多 3 张，可选

### 图片输入策略

当前上传页已经支持两种情况：

- 不上传图片，仅文本输入
- 上传图片，前端将图片转为 `data_url` 一并提交

这是一个重要的设计点：图片是增强输入，不是必填输入。

### 当前行为

提交后：

- 前端向 `POST /api/v1/workflows/runs` 发请求
- 成功后自动跳转到 `/workflow/[runId]`

### 当前问题

- 上传页标题和说明仍偏操作台语气，还不够产品化
- 按钮文案还保留了英文 `Workflow Run`
- 暂无图片预览，只有文件名 pill

---

## 4.4 进度页 `/workflow/[runId]`

对应文件：

- [frontend/app/workflow/[runId]/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/workflow/[runId]/page.tsx)
- [frontend/components/WorkflowProgress.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/WorkflowProgress.tsx)

### 页面目标

进度页负责在任务执行中给用户清晰反馈，并在完成后引导进入结果页。

### 当前交互逻辑

进度页采用双模式刷新：

- 优先使用 SSE 监听事件流
- SSE 失败后自动降级为轮询

当任务状态变为 `completed` 时：

- 前端会在短延迟后自动跳转到结果页

### 当前内容结构

左栏：

- run 标识
- 当前模式：`loading / sse / polling`
- 状态提示文案
- 关键运行指标
- `查看结果总览`
- 运行控制按钮

右栏：

- 已完成步骤
- 进行中步骤
- 降级市场
- 失败步骤
- 已完成市场

底部：

- 最近事件时间线

### 设计特征

尽管这是一个偏过程化页面，但当前设计已经尽量控制在“用户可理解”的级别，没有直接暴露底层工程细节。

### 当前问题

- 仍然比普通用户产品更技术化
- `runId`、模式状态、步骤名仍偏系统术语
- 最近事件区信息量较大，对普通卖家不一定高频有用

---

## 4.5 结果页 `/result/[runId]`

对应文件：

- [frontend/app/result/[runId]/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/result/[runId]/page.tsx)
- [frontend/components/CountryOverviewCards.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/CountryOverviewCards.tsx)
- [frontend/components/CountryDetailSections.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/CountryDetailSections.tsx)
- [frontend/components/MemoryExplainabilityPanel.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/MemoryExplainabilityPanel.tsx)
- [frontend/components/ArtifactPreviewGrid.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/ArtifactPreviewGrid.tsx)

### 页面目标

结果页是核心交付页，负责把一次分析转化为用户可消费的结果资产。

### 当前内容层级

结果页从上到下分为五层：

1. 结果总览
2. 警告信息
3. 国家方案概览
4. 国家详情与推荐依据
5. Markdown 报告预览

### 结果总览区

顶部面板负责展示：

- 结果定位：`多国商品建议`
- 如果任务未完全结束，展示中间产物提示
- 市场优先级指标卡
- 运行控制

### 国家层结果

当前已经支持两级国家视图：

- 国家概览卡片
- 国家详情展开区

用户可以先看全局优先级，再进入单个国家的具体建议。

### 推荐依据解释

`MemoryExplainabilityPanel` 用来解释建议为什么这样生成。它是结果页区别于普通推荐器的重要模块，体现系统不是只给结论，而是提供依据。

### 当前问题

- 结果页信息非常多，层次已基本成型，但仍偏长
- `Markdown 报告预览` 更像内部产物展示，不一定适合最终用户长期保留
- `Warnings` 区对普通用户来说仍然偏系统化

---

## 5. 组件设计

## 5.1 全局组件原则

当前组件整体遵循以下原则：

- 面板化：大多数模块都包裹在圆角 panel 内
- 卡片化：国家、指标、事件、贴纸都以卡片呈现
- 弱层级技术细节：尽量把技术信息包进可理解的文案中
- 同一视觉语法复用：按钮、badge、metric、panel 在不同页复用

## 5.2 关键组件

### `ProductForm`

作用：

- 商品输入核心表单
- 支持文本 + 可选图片输入

特点：

- 输入结构直接对齐后端 workflow schema
- 上传图片会转成 `data_url`

### `WorkflowProgress`

作用：

- 统一任务执行中的状态展示

特点：

- SSE 优先
- 自动轮询兜底
- 完成后自动跳转结果页

### `RunControls`

作用：

- 为运行中、失败、可恢复任务提供操作按钮

### `CountryOverviewCards`

作用：

- 用卡片方式展示不同国家的建议摘要

### `CountryDetailSections`

作用：

- 展开每个国家的具体建议内容

### `MemoryExplainabilityPanel`

作用：

- 给结果提供“为什么”的解释层

---

## 6. 视觉系统

对应文件：

- [frontend/app/globals.css](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/globals.css)

## 6.1 色彩

当前主色不是纯白科技风，而是偏编辑感、偏商品叙事的暖中性色。

核心变量：

- `--bg`: 暖米色背景
- `--surface`: 半透明浅米面板
- `--ink`: 深灰正文
- `--muted`: 中性说明文字
- `--brand`: 深青绿色
- `--brand-deep`: 更深的品牌绿
- `--warn`: 暖黄警示
- `--alert`: 红棕色警告

### 色彩意图

- 避免默认 SaaS 蓝紫风
- 更接近“品牌 + 商品 + 策略”而非“后台管理系统”

## 6.2 字体

当前全站使用衬线体系：

- `Georgia`
- `Noto Serif SC`
- `Source Han Serif SC`

### 字体意图

- 建立更有判断感和编辑感的品牌氛围
- 与普通 dashboard 的系统字形成区隔

## 6.3 形态

当前界面主要依赖以下形态规则：

- 大圆角 panel
- 半透明浅色背景
- 柔和阴影
- pill 式按钮和 badge
- 网格化指标卡

## 6.4 背景

全局背景由多层构成：

- 左上绿色径向渐变
- 右侧暖黄色径向渐变
- 米色纵向渐变底

它不是纯色背景，而是用弱氛围营造出品牌感。

---

## 7. 文案风格

当前前端文案在风格上有以下特点：

- 主体面向中文用户
- 局部使用英文眉标题或短标签
- 尽量少展示内部工程术语
- 重点强调“建议、优先级、依据、行动”

### 当前文案边界

仍有若干区域文案混用中英文或偏技术：

- 上传页 still 提及 `POST /api/v1/workflows/runs`
- 上传按钮保留英文 `Workflow Run`
- 进度页存在 `sse / polling / runId / current_step`
- 结果页中仍有 `Warnings`、`Markdown Report Preview`

这说明前端已经完成“产品化第一层”，但还没完全完成“面向终端卖家的语言清洗”。

---

## 8. 响应式策略

当前样式已包含移动端降级规则：

- 双栏布局在小屏下改为单栏
- 复杂网格在窄屏下堆叠
- 封面页海报区在移动端继续保留，但会改为纵向排列

### 设计原则

- 桌面端优先保证品牌展示与信息层次
- 移动端优先保证可读性与可点击性

---

## 9. 当前前端的成熟度判断

### 已完成的部分

- 已形成完整页面流
- 已有明确的封面页与功能页分层
- 已支持商品图片输入
- 已将结果页组织成“总览 -> 国家 -> 依据”的结构
- 已摆脱纯技术控制台视觉

### 仍未完成的部分

- 封面页右侧还不是正式商品视觉资产
- 上传页、进度页、结果页的终端用户语言仍需清洗
- 页面之间的品牌一致性还可以继续强化
- 结果页仍然偏长，信息折叠和优先级控制可以继续优化

---

## 10. 后续设计建议

如果继续迭代，建议按以下顺序推进：

1. 先清洗文案
   把上传页、进度页、结果页中残留的技术性表达收掉。

2. 再升级封面页右侧视觉
   用真实商品图或高质量生成图替换当前抽象海报。

3. 然后压缩结果页长度
   先给“最重要的国家建议”，把次级依据折叠到展开层。

4. 最后统一 CTA 体系
   明确首页、功能页、上传页的主次按钮逻辑，避免重复入口。

---

## 11. 关联文件清单

### 页面

- [frontend/app/layout.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/layout.tsx)
- [frontend/app/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/page.tsx)
- [frontend/app/workspace/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/workspace/page.tsx)
- [frontend/app/upload/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/upload/page.tsx)
- [frontend/app/workflow/[runId]/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/workflow/[runId]/page.tsx)
- [frontend/app/result/[runId]/page.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/result/[runId]/page.tsx)

### 关键组件

- [frontend/components/ProductForm.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/ProductForm.tsx)
- [frontend/components/WorkflowProgress.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/WorkflowProgress.tsx)
- [frontend/components/RunControls.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/RunControls.tsx)
- [frontend/components/CountryOverviewCards.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/CountryOverviewCards.tsx)
- [frontend/components/CountryDetailSections.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/CountryDetailSections.tsx)
- [frontend/components/MemoryExplainabilityPanel.tsx](/Users/bubble/CodeBuddy/WorldSeller/frontend/components/MemoryExplainabilityPanel.tsx)

### 样式

- [frontend/app/globals.css](/Users/bubble/CodeBuddy/WorldSeller/frontend/app/globals.css)
