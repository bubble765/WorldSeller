type CountryDetailPayload = {
  global_plan?: {
    market_priorities?: Array<{
      market: string;
      priority_rank: number;
      market_fit_score: number;
      launch_priority: string;
    }>;
  };
  country_plans?: Array<{
    market: string;
    market_fit_score: number;
    launch_priority: string;
    confidence_level?: string;
    primary_positioning: string;
    target_customer: string;
    top_selling_points?: string[];
    listing_title?: string;
    listing_bullets?: string[];
    ad_keywords?: string[];
    short_video_script?: {
      hook?: string;
      scene_1?: string;
      scene_2?: string;
      scene_3?: string;
      voiceover?: string;
      caption?: string;
      cta?: string;
      visual_notes?: string;
      risk_notes?: string;
    };
    localized_market_assets?: {
      target_language?: string;
      listing_title_local?: string;
      listing_bullets_local?: string[];
      ad_keywords_local?: string[];
      short_video_script_local?: {
        hook?: string;
        scene_1?: string;
        scene_2?: string;
        scene_3?: string;
        voiceover?: string;
        caption?: string;
        cta?: string;
        visual_notes?: string;
        risk_notes?: string;
      };
    };
    cultural_risks?: Array<{
      risk_type?: string;
      severity?: string;
      description?: string;
      mitigation?: string;
    }>;
    required_asset_changes?: string[];
    product_adjustment_suggestions?: string[];
    evidence?: Array<{
      type?: string;
      summary?: string;
      content?: string;
      source?: string;
      url?: string;
    }>;
  }>;
};

export function CountryDetailSections({ artifacts }: { artifacts: CountryDetailPayload }) {
  const plans = artifacts.country_plans ?? [];
  const priorities = artifacts.global_plan?.market_priorities ?? [];
  const priorityMap = new Map(priorities.map((item) => [item.market, item]));
  const sortedPlans = [...plans].sort((left, right) => {
    const leftRank = priorityMap.get(left.market)?.priority_rank ?? 999;
    const rightRank = priorityMap.get(right.market)?.priority_rank ?? 999;
    if (leftRank !== rightRank) {
      return leftRank - rightRank;
    }
    return right.market_fit_score - left.market_fit_score;
  });

  if (!sortedPlans.length) {
    return (
      <section className="panel stack" style={{ gridColumn: "1 / -1" }}>
        <div>
          <p className="eyebrow">Country Details</p>
          <h2 className="section-title">国家详情</h2>
        </div>
        <p className="muted">当前还没有可展示的国家详情。</p>
      </section>
    );
  }

  return (
    <section className="panel stack" style={{ gridColumn: "1 / -1" }}>
      <div>
        <p className="eyebrow">Country Details</p>
        <h2 className="section-title">逐国策略详情</h2>
        <p className="muted">
          每个国家都可以展开查看定位、投放文案、关键词、脚本、风险与证据。这里展示的综合得分主要由需求匹配、文化与合规风险、资源投入和进入时机共同决定，因此综合优先级直接按综合得分排序。
        </p>
      </div>
      <div className="country-anchor-nav">
        {sortedPlans.map((plan) => {
          const priority = priorityMap.get(plan.market);
          return (
            <a className="country-anchor-pill" key={`anchor-${plan.market}`} href={`#country-${slugifyMarket(plan.market)}`}>
              {priority ? `#${priority.priority_rank}` : null} {plan.market}
            </a>
          );
        })}
      </div>
      <div className="stack">
        {sortedPlans.map((plan) => {
          const priority = priorityMap.get(plan.market);
          return (
          <article
            className="country-detail-card"
            key={`detail-${plan.market}`}
            id={`country-${slugifyMarket(plan.market)}`}
          >
            <div className="country-detail-header">
              <div>
                <h3 className="run-title">{plan.market}</h3>
                <p className="muted" style={{ margin: "6px 0 0" }}>
                  {plan.primary_positioning}
                </p>
              </div>
              <div className="country-detail-badges">
                {priority ? <span className="badge complete">综合 #{priority.priority_rank}</span> : null}
                <span className="badge complete">{formatLaunchPriority(plan.launch_priority)}</span>
                <span className="badge idle">综合分 {plan.market_fit_score}</span>
                {plan.confidence_level ? <span className="badge idle">{formatConfidence(plan.confidence_level)}</span> : null}
              </div>
            </div>

            <div className="detail-grid">
              <article className="detail-panel">
                <h4 className="detail-title">目标用户与卖点</h4>
                <p className="muted">目标客群：{plan.target_customer}</p>
                <ul className="list">
                  {(plan.top_selling_points ?? []).map((item) => <li key={item}>{item}</li>)}
                </ul>
              </article>

              <article className="detail-panel">
                <h4 className="detail-title">默认 Listing 文案</h4>
                <p className="muted">{plan.listing_title || "暂无标题"}</p>
                <ul className="list">
                  {(plan.listing_bullets ?? []).map((item) => <li key={item}>{item}</li>)}
                </ul>
              </article>
            </div>

            <div className="detail-grid">
              <article className="detail-panel">
                <h4 className="detail-title">目标语言版本</h4>
                <p className="muted">
                  语言：{plan.localized_market_assets?.target_language || "-"}
                </p>
                <p className="muted">
                  {plan.localized_market_assets?.listing_title_local || "暂无本地化标题"}
                </p>
                <ul className="list">
                  {(plan.localized_market_assets?.listing_bullets_local ?? []).map((item) => <li key={item}>{item}</li>)}
                </ul>
              </article>

              <article className="detail-panel">
                <h4 className="detail-title">关键词策略</h4>
                <p className="muted">默认关键词</p>
                <div className="pill-row">
                  {(plan.ad_keywords ?? []).slice(0, 12).map((item) => <span className="keyword-pill" key={item}>{item}</span>)}
                </div>
                <p className="muted">本地化关键词</p>
                <div className="pill-row">
                  {(plan.localized_market_assets?.ad_keywords_local ?? []).slice(0, 12).map((item) => <span className="keyword-pill" key={item}>{item}</span>)}
                </div>
              </article>
            </div>

            <details className="detail-disclosure">
              <summary>展开视频脚本与视觉建议</summary>
              <div className="detail-grid" style={{ marginTop: 14 }}>
                <article className="detail-panel">
                  <h4 className="detail-title">脚本结构</h4>
                  <ul className="list">
                    <li>开场钩子：{plan.short_video_script?.hook || "-"}</li>
                    <li>场景一：{plan.short_video_script?.scene_1 || "-"}</li>
                    <li>场景二：{plan.short_video_script?.scene_2 || "-"}</li>
                    <li>场景三：{plan.short_video_script?.scene_3 || "-"}</li>
                    <li>行动引导：{plan.short_video_script?.cta || "-"}</li>
                  </ul>
                </article>
                <article className="detail-panel">
                  <h4 className="detail-title">旁白与画面说明</h4>
                  <p className="muted">{plan.short_video_script?.voiceover || "暂无旁白"}</p>
                  <p className="muted">{plan.short_video_script?.caption || "暂无字幕"}</p>
                  <p className="muted">{plan.short_video_script?.visual_notes || "暂无视觉建议"}</p>
                  {plan.short_video_script?.risk_notes ? (
                    <p className="muted" style={{ color: "var(--warn)" }}>
                      风险提醒：{plan.short_video_script.risk_notes}
                    </p>
                  ) : null}
                </article>
              </div>
            </details>

            <details className="detail-disclosure">
              <summary>展开风险、素材动作与证据</summary>
              <div className="detail-grid" style={{ marginTop: 14 }}>
                <article className="detail-panel">
                  <h4 className="detail-title">风险与规避建议</h4>
                  <div className="stack">
                    {(plan.cultural_risks ?? []).map((risk, index) => (
                      <div className="risk-card" key={`${plan.market}-risk-${index}`}>
                        <p className="muted" style={{ margin: 0 }}>
                          {risk.severity ? `[${risk.severity}] ` : ""}{risk.description || "暂无风险描述"}
                        </p>
                        {risk.mitigation ? <p className="muted" style={{ margin: "6px 0 0" }}>建议：{risk.mitigation}</p> : null}
                      </div>
                    ))}
                  </div>
                </article>
                <article className="detail-panel">
                  <h4 className="detail-title">执行动作</h4>
                  <p className="muted">素材动作</p>
                  <ul className="list">
                    {(plan.required_asset_changes ?? []).map((item) => <li key={item}>{item}</li>)}
                  </ul>
                  <p className="muted">产品调整建议</p>
                  <ul className="list">
                    {(plan.product_adjustment_suggestions ?? []).map((item) => <li key={item}>{item}</li>)}
                  </ul>
                </article>
              </div>
              <article className="detail-panel" style={{ marginTop: 14 }}>
                <h4 className="detail-title">关键证据</h4>
                <div className="stack">
                  {(plan.evidence ?? []).slice(0, 6).map((item, index) => (
                    <div className="risk-card" key={`${plan.market}-evidence-${index}`}>
                      <p className="muted" style={{ margin: 0 }}>
                        {item.content || item.summary || item.source || item.type || "未命名证据"}
                      </p>
                      {(item.type || item.source) ? (
                        <p className="muted inline-code" style={{ margin: "6px 0 0" }}>
                          {[formatEvidenceType(item.type), item.source].filter(Boolean).join(" · ")}
                        </p>
                      ) : null}
                    </div>
                  ))}
                </div>
              </article>
            </details>
          </article>
        );
        })}
      </div>
    </section>
  );
}

function slugifyMarket(value: string) {
  return value.toLowerCase().replace(/\s+/g, "-");
}

function formatLaunchPriority(value?: string) {
  if (value === "High") return "高优先级";
  if (value === "Medium") return "中优先级";
  if (value === "Low") return "低优先级";
  return value || "-";
}

function formatConfidence(value?: string) {
  if (value === "high") return "高置信";
  if (value === "medium") return "中置信";
  if (value === "low") return "低置信";
  return value || "-";
}

function formatEvidenceType(value?: string) {
  if (value === "knowledge_base") return "知识库";
  if (value === "trend") return "趋势";
  if (value === "competitor_review") return "竞品评论";
  if (value === "platform_rule") return "平台规则";
  if (value === "model_inference") return "模型推断";
  if (value === "accumulated_memory") return "历史记忆";
  if (value === "system_fallback") return "系统降级";
  return value || "";
}
