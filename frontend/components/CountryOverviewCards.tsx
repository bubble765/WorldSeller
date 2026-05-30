type ResultPayload = {
  global_plan?: {
    market_priorities?: Array<{
      market: string;
      priority_rank: number;
      market_fit_score: number;
      launch_priority: string;
      rationale: string;
    }>;
    warnings?: Array<{ code: string; market: string; message: string }>;
  };
  country_plans?: Array<{
    market: string;
    primary_positioning: string;
    target_customer: string;
    launch_priority: string;
    market_fit_score: number;
    generation_status?: string;
    generation_warnings?: string[];
    required_asset_changes?: string[];
    product_adjustment_suggestions?: string[];
    top_selling_points?: string[];
    listing_title?: string;
    listing_bullets?: string[];
    ad_keywords?: string[];
  }>;
};

export function CountryOverviewCards({ artifacts }: { artifacts: ResultPayload }) {
  const priorities = artifacts.global_plan?.market_priorities ?? [];
  const plans = artifacts.country_plans ?? [];
  const rankMap = new Map(priorities.map((item) => [item.market, item]));
  const sortedPlans = [...plans].sort((left, right) => {
    const leftRank = rankMap.get(left.market)?.priority_rank ?? 999;
    const rightRank = rankMap.get(right.market)?.priority_rank ?? 999;
    if (leftRank !== rightRank) {
      return leftRank - rightRank;
    }
    const leftScore = rankMap.get(left.market)?.market_fit_score ?? left.market_fit_score ?? 0;
    const rightScore = rankMap.get(right.market)?.market_fit_score ?? right.market_fit_score ?? 0;
    return rightScore - leftScore;
  });

  return (
    <div className="stack">
      {sortedPlans.map((plan) => {
        const priority = rankMap.get(plan.market);
        const score = Math.round((priority?.market_fit_score ?? plan.market_fit_score) * 10) / 10;

        return (
          <article className="country-summary-card" key={plan.market}>
            <div className="country-summary-top">
              <div className="score-chip compact">
                <strong>{score}</strong>
                <span>综合得分</span>
              </div>
              <div className="country-summary-head">
                <div className="country-summary-title">
                  <strong>{plan.market}</strong>
                  <p className="muted">{plan.primary_positioning}</p>
                </div>
                <span className={`badge ${plan.generation_status === "fallback" ? "idle" : "complete"}`}>
                  {priority ? `综合优先级 #${priority.priority_rank}` : plan.launch_priority}
                </span>
              </div>
            </div>
            <p className="muted" style={{ marginTop: 8 }}>
              综合得分主要考虑需求匹配、文化与合规风险、资源投入和进入时机；综合优先级直接按综合得分排序。
            </p>

            <div className="country-summary-grid">
              <article className="summary-block">
                <h4 className="detail-title">市场潜力</h4>
                <p className="muted">
                  {priority?.rationale || "系统会综合需求、竞品和进入成本判断这个国家是否值得优先推进。"}
                </p>
              </article>
              <article className="summary-block">
                <h4 className="detail-title">需求分析</h4>
                <p className="muted">目标客群：{plan.target_customer}</p>
                <p className="muted">主推节奏：{plan.launch_priority}</p>
              </article>
              <article className="summary-block">
                <h4 className="detail-title">本地化建议</h4>
                <p className="muted">
                  {plan.required_asset_changes?.[0] ||
                    plan.product_adjustment_suggestions?.[0] ||
                    "先调整标题、卖点和素材表达，再进入更细的本地化版本。"}
                </p>
              </article>
            </div>

            <details className="detail-disclosure" style={{ marginTop: 16 }}>
              <summary>展开更多</summary>
              <div className="stack" style={{ marginTop: 16 }}>
                {plan.generation_status === "fallback" ? (
                  <article className="summary-block">
                    <h4 className="detail-title">降级原因</h4>
                    <ul className="list">
                      {(plan.generation_warnings ?? []).map((warning) => <li key={warning}>{warning}</li>)}
                    </ul>
                  </article>
                ) : null}
                {plan.top_selling_points?.length ? (
                  <article className="summary-block">
                    <h4 className="detail-title">核心卖点</h4>
                    <ul className="list">
                      {plan.top_selling_points.slice(0, 4).map((item) => <li key={item}>{item}</li>)}
                    </ul>
                  </article>
                ) : null}
                {plan.listing_title || plan.listing_bullets?.length ? (
                  <article className="summary-block">
                    <h4 className="detail-title">Listing 参考</h4>
                    <p className="muted">{plan.listing_title || "暂无标题"}</p>
                    <ul className="list">
                      {(plan.listing_bullets ?? []).slice(0, 4).map((item) => <li key={item}>{item}</li>)}
                    </ul>
                  </article>
                ) : null}
                {plan.ad_keywords?.length ? (
                  <article className="summary-block">
                    <h4 className="detail-title">关键词</h4>
                    <div className="pill-row">
                      {plan.ad_keywords.slice(0, 12).map((item) => (
                        <span className="keyword-pill" key={item}>
                          {item}
                        </span>
                      ))}
                    </div>
                  </article>
                ) : null}
              </div>
            </details>
          </article>
        );
      })}
    </div>
  );
}
