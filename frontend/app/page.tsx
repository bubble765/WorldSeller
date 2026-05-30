import Link from "next/link";

const AGENTS = [
  {
    index: "01",
    market: "美国智能体",
    profile: "重视增长效率、转化表达与平台竞争位势，擅长把产品卖点快速转成可测试的广告与 Listing 方案。",
    preference: "偏好直白利益点、场景对比、性能证据与购买门槛拆解。",
    rule: "严格规避夸大功效、医疗化暗示与未经验证的绝对性表达。",
  },
  {
    index: "02",
    market: "日本智能体",
    profile: "聚焦细节可信度、使用体验与季节场景，强调产品是否足够克制、周到、可长期使用。",
    preference: "偏好轻量感、做工描述、通勤与日常生活化场景，以及礼貌克制的内容节奏。",
    rule: "对材质、尺寸、认证和使用效果的表述更保守，避免过度营销与高压式话术。",
  },
  {
    index: "03",
    market: "德国智能体",
    profile: "关注规格完整性、合规性与功能逻辑，倾向从理性比较和长期价值切入。",
    preference: "偏好清晰结构、参数透明、耐用性与问题预防式说明。",
    rule: "对模糊卖点与缺乏依据的性能判断更敏感，要求内容前后一致、可验证。",
  },
  {
    index: "04",
    market: "法国智能体",
    profile: "兼顾风格表达与品牌调性，强调产品叙事是否优雅、自然、具有审美上的说服力。",
    preference: "偏好更有品位的文案语气、质地描述与生活方式型场景。",
    rule: "避免低质促销感、过度直给的硬卖点，以及破坏品牌气质的廉价表达。",
  },
  {
    index: "05",
    market: "海湾地区智能体",
    profile: "重点审视文化适配、气候场景与体感需求，尤其关注高温、遮蔽、防晒与礼仪边界。",
    preference: "偏好舒适、防护、体面穿着与家庭场景导向的价值呈现。",
    rule: "严格检查文化敏感元素、图片暴露程度、宗教及节日语境误用风险。",
  },
];

const MEMORY_EXAMPLES = [
  {
    tag: "经验片段 A",
    title: "日本市场会持续记住“轻薄但不透”的价值",
    body: "当系统多次分析防晒开衫、罩衫、通勤外套后，会把“夏季闷热环境下，消费者同时在意透气感与不易走光”沉淀为高价值经验，下一次遇到相似产品时优先提醒。",
  },
  {
    tag: "经验片段 B",
    title: "德国市场偏好先给规格，再给感性卖点",
    body: "如果多轮结果显示德国用户对参数、材质与功能边界更敏感，系统会固化成表达顺序建议，在新商品中优先输出更理性、可验证的内容框架。",
  },
];

const MEMORY_PILLARS = [
  {
    title: "Profile 记忆",
    body: "每个国家智能体都有稳定的市场画像，包含消费语气、平台风格、风险敏感点与常用判断准则。",
  },
  {
    title: "Episodic 经验",
    body: "每次分析中的高价值观察会被抽取成可复用片段，记录在哪类产品、哪个市场、什么条件下成立。",
  },
  {
    title: "Pattern 规律",
    body: "系统会把跨商品反复出现的有效规律压缩成更短、更稳定的持久化结论，减少重复推理成本。",
  },
  {
    title: "Conflict 审核",
    body: "新经验不会直接覆盖旧规则，系统会检测冲突、置信度与适用边界，避免把偶然现象误当成普遍规律。",
  },
];

export default function CoverPage() {
  return (
    <main className="page editorial-page">
      <section className="editorial-hero" id="home">
        <div className="editorial-hero-media">
          <img
            alt="WorldSeller 首页底图"
            className="editorial-hero-image"
            src="/worldseller-hero-ai.png"
          />
          <div className="editorial-hero-gradient" />
          <div className="editorial-hero-glow" />
        </div>

        <div className="editorial-hero-copy">
          <p className="eyebrow editorial-kicker">WorldSeller</p>
          <h1 className="display-title editorial-title">全球智能，本地洞察</h1>
          <p className="editorial-subtitle">
            赋能您的品牌，通过自主智能体与持续的全球洞察，精准、清晰地导航国际市场。
          </p>
          <p className="muted editorial-body">
            输入一个商品，系统会联动五国智能体、记忆模块与全球决策层，产出本地主打方向、内容建议、风险提示与市场优先级。
          </p>
          <div className="actions editorial-actions">
            <Link className="btn" href="/upload">
              开始分析
            </Link>
            <Link className="btn secondary" href="#works">
              查看详情
            </Link>
          </div>
        </div>

        <div className="editorial-hero-aside">
          <p className="editorial-aside-copy">
            从产品理解，到国家偏好、平台规则与长期经验沉淀，WorldSeller 让每一次分析都不再从零开始。
          </p>
          <Link className="editorial-aside-cta" href="#memory">
            了解记忆机制
          </Link>
        </div>
      </section>

      <section className="editorial-section editorial-showcase" id="works">
        <div className="editorial-section-top">
          <p className="editorial-section-kicker">
            <span className="editorial-dot" aria-hidden="true" />
            五国智能体
          </p>
          <div className="editorial-section-head">
            <span className="editorial-index">[01]</span>
            <h2 className="section-title editorial-heading-centered">Our Works</h2>
            <span className="editorial-year">2026</span>
          </div>
          <p className="muted editorial-section-copy">
            不是一个泛化的大模型回答所有问题，而是让不同国家的智能体带着自己的 profile、偏好与规则参与同一次商品决策。
          </p>
        </div>

        <div className="editorial-grid editorial-grid-five">
          {AGENTS.map((item) => (
            <article className="editorial-card" key={item.index}>
              <div className="editorial-card-top">
                <span className="badge idle">{item.index}</span>
                <span className="editorial-card-meta">{item.market}</span>
              </div>
              <h3>{item.market}</h3>
              <p className="editorial-card-subtitle">{item.profile}</p>
              <p className="muted">
                <strong>偏好：</strong>{item.preference}
              </p>
              <p className="muted">
                <strong>规则：</strong>{item.rule}
              </p>
            </article>
          ))}
        </div>
      </section>

      <section className="editorial-section editorial-about" id="about">
        <div className="editorial-split">
          <div className="editorial-copy-block">
            <p className="eyebrow">记忆机制</p>
            <h2 className="section-title">让经验被保存，而不是每次重新猜测</h2>
            <p className="muted">
              WorldSeller 的关键不只是多国分析，而是把高价值经验持久化。国家智能体会读取静态知识、历史摘要与相关案例，让下一次建议更快、更准、更有边界感。
            </p>
          </div>

          <div className="editorial-capability-grid">
            {MEMORY_PILLARS.map((item) => (
              <article className="editorial-capability" key={item.title}>
                <h3>{item.title}</h3>
                <p className="muted">{item.body}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section className="editorial-section editorial-services" id="memory">
        <div className="editorial-section-top editorial-section-top-compact">
          <p className="editorial-section-kicker">
            <span className="editorial-dot" aria-hidden="true" />
            持久化经验
          </p>
          <h2 className="section-title editorial-heading-centered">记忆如何改变下一次分析</h2>
        </div>

        <div className="editorial-service-list">
          {MEMORY_EXAMPLES.map((item, index) => (
            <article className="editorial-service editorial-service-memory" key={item.title}>
              <span className={`badge ${index === 0 ? "complete" : "running"}`}>{item.tag}</span>
              <div>
                <h3>{item.title}</h3>
                <p className="muted">{item.body}</p>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="editorial-section editorial-analysis" id="analysis">
        <div className="editorial-analysis-panel">
          <div>
            <h2 className="section-title">准备开始一轮新的商品分析了吗？</h2>
          </div>
          <div className="actions editorial-actions">
            <Link className="btn" href="/upload">
              打开分析页
            </Link>
            <Link className="btn secondary" href="#works">
              返回智能体详情
            </Link>
          </div>
        </div>
      </section>
    </main>
  );
}
