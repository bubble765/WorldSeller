type MemoryArtifacts = {
  memory_contexts?: Array<{
    market: string;
    retrieval_enabled?: boolean;
    summary_text?: string;
    procedural_text?: string;
    pattern_cards?: string[];
    episodic_cards?: string[];
    kb_reference_text?: string;
  }>;
  memory_market_snapshots?: Array<{
    market: string;
    summary?: {
      analysis_count?: number;
      top_patterns?: string[];
      risk_summary?: string;
      procedural_hint_text?: string;
    };
    top_patterns?: Array<{
      statement?: string;
      support_count?: number;
      contradiction_count?: number;
      confidence?: string;
    }>;
    open_conflicts?: Array<{
      conflict_reason?: string;
    }>;
  }>;
  memory_jobs_status?: Array<{
    market?: string;
    status?: string;
    attempt_count?: number;
    max_attempts?: number;
    error_message?: string;
    decision_summary?: {
      truncated_output?: boolean;
      warning_message?: string;
      recovered_candidate_count?: number;
      detail_path?: string;
    };
  }>;
  web_research?: Array<{
    market: string;
    trend_summary_lines?: string[];
    policy_summary_lines?: string[];
    consumer_phrase_lines?: string[];
  }>;
};

export function MemoryExplainabilityPanel({ artifacts }: { artifacts: MemoryArtifacts }) {
  const contexts = artifacts.memory_contexts ?? [];
  const snapshots = artifacts.memory_market_snapshots ?? [];
  const jobs = artifacts.memory_jobs_status ?? [];
  const research = artifacts.web_research ?? [];

  const markets = Array.from(
    new Set([
      ...contexts.map((item) => item.market),
      ...snapshots.map((item) => item.market),
      ...jobs.map((item) => item.market || ""),
      ...research.map((item) => item.market)
    ].filter(Boolean))
  );

  if (!markets.length) {
    return (
      <section className="panel stack" style={{ gridColumn: "1 / -1" }}>
        <div>
          <p className="eyebrow">Why This Plan</p>
          <h2 className="section-title">推荐依据说明</h2>
        </div>
        <p className="muted">当前还没有可展示的记忆与研究解释信息。</p>
      </section>
    );
  }

  return (
    <section className="panel stack" style={{ gridColumn: "1 / -1" }}>
      <div>
        <p className="eyebrow">Why This Plan</p>
        <h2 className="section-title">推荐依据与经验解释</h2>
        <p className="muted">
          这里回答“为什么系统会给出这个国家方案”，把历史经验、实时研究、风险提醒和记忆状态串起来。
        </p>
      </div>
      <div className="stack">
        {markets.map((market) => {
          const context = contexts.find((item) => item.market === market);
          const snapshot = snapshots.find((item) => item.market === market);
          const job = jobs.find((item) => item.market === market);
          const marketResearch = research.find((item) => item.market === market);
          const nextSteps = buildNextSteps({
            hasMemory: Boolean(context?.summary_text || snapshot?.summary?.procedural_hint_text),
            hasResearch: Boolean(
              (marketResearch?.trend_summary_lines?.length ?? 0) ||
              (marketResearch?.policy_summary_lines?.length ?? 0) ||
              (marketResearch?.consumer_phrase_lines?.length ?? 0)
            ),
            openConflictCount: snapshot?.open_conflicts?.length ?? 0,
            jobStatus: job?.status || "",
          });
          return (
            <article className="country-detail-card" key={`memory-${market}`}>
              <div className="country-detail-header">
                <div>
                  <h3 className="run-title">{market}</h3>
                  <p className="muted" style={{ margin: "6px 0 0" }}>
                    {snapshot?.summary?.risk_summary || context?.summary_text || "结合历史经验与实时研究生成。"}
                  </p>
                </div>
                <div className="country-detail-badges">
                  {context?.retrieval_enabled ? <span className="badge complete">记忆开启</span> : <span className="badge idle">记忆关闭</span>}
                  {job?.status ? <span className={`badge ${job.status === "failed" ? "failed" : job.status === "completed_partial" ? "running" : "idle"}`}>{formatJobStatus(job.status)}</span> : null}
                </div>
              </div>

              <article className="detail-panel">
                <h4 className="detail-title">历史经验摘要</h4>
                <p className="muted">{context?.summary_text || "暂无历史摘要。"}</p>
                <p className="muted">{snapshot?.summary?.procedural_hint_text || context?.procedural_text || "暂无流程化提示。"}</p>
              </article>

              <article className="detail-panel">
                <h4 className="detail-title">实时市场观察</h4>
                <ul className="list">
                  {(marketResearch?.trend_summary_lines ?? []).slice(0, 2).map((item) => <li key={item}>{item}</li>)}
                  {(marketResearch?.policy_summary_lines ?? []).slice(0, 2).map((item) => <li key={item}>{item}</li>)}
                  {(marketResearch?.consumer_phrase_lines ?? []).slice(0, 2).map((item) => <li key={item}>{item}</li>)}
                </ul>
              </article>

              <div className="detail-grid">
                <article className="detail-panel">
                  <h4 className="detail-title">支持这次推荐的模式</h4>
                  <div className="stack">
                    {(snapshot?.top_patterns ?? []).slice(0, 4).map((item, index) => (
                      <div className="risk-card" key={`${market}-pattern-${index}`}>
                        <p className="muted" style={{ margin: 0 }}>{item.statement || "暂无模式描述"}</p>
                        <p className="muted inline-code" style={{ margin: "6px 0 0" }}>
                          support {item.support_count ?? 0} · contradiction {item.contradiction_count ?? 0} · {item.confidence || "unknown"}
                        </p>
                      </div>
                    ))}
                  </div>
                </article>
                <article className="detail-panel">
                  <h4 className="detail-title">可复用经验卡片</h4>
                  <ul className="list">
                    {(context?.pattern_cards ?? []).slice(0, 4).map((item) => <li key={item}>{item}</li>)}
                    {(context?.episodic_cards ?? []).slice(0, 3).map((item) => <li key={item}>{item}</li>)}
                  </ul>
                </article>
              </div>

              <article className="detail-panel">
                <h4 className="detail-title">建议下一步</h4>
                <ul className="list">
                  {nextSteps.map((item) => <li key={`${market}-${item}`}>{item}</li>)}
                </ul>
              </article>

              <details className="detail-disclosure">
                <summary>展开更深的依据说明</summary>
                <div className="detail-grid" style={{ marginTop: 14 }}>
                  <article className="detail-panel">
                    <h4 className="detail-title">知识库参考</h4>
                    <pre className="log-box inline-code">{context?.kb_reference_text || "暂无知识库参考。"}</pre>
                  </article>
                  <article className="detail-panel">
                    <h4 className="detail-title">记忆任务与冲突</h4>
                    <p className="muted">
                      memory job: {formatJobStatus(job?.status || "-")}{job?.attempt_count ? ` · attempt ${job.attempt_count}/${job.max_attempts ?? job.attempt_count}` : ""}
                    </p>
                    {job?.decision_summary?.truncated_output || job?.error_message ? (
                      <p className="muted" style={{ color: "var(--warn)" }}>
                        {job?.decision_summary?.warning_message || job?.error_message}
                      </p>
                    ) : null}
                    {job?.decision_summary?.truncated_output ? (
                      <p className="muted">
                        已保留 {job.decision_summary?.recovered_candidate_count ?? 0} 条可解析经验，页面仍会继续展示这些已产出的内容。
                      </p>
                    ) : null}
                    <ul className="list">
                      {(snapshot?.open_conflicts ?? []).map((item, index) => (
                        <li key={`${market}-conflict-${index}`}>{item.conflict_reason || "存在待人工确认的冲突条目"}</li>
                      ))}
                    </ul>
                    {!snapshot?.open_conflicts?.length ? <p className="muted">当前没有待解决冲突。</p> : null}
                  </article>
                </div>
              </details>
            </article>
          );
        })}
      </div>
    </section>
  );
}

function buildNextSteps({
  hasMemory,
  hasResearch,
  openConflictCount,
  jobStatus,
}: {
  hasMemory: boolean;
  hasResearch: boolean;
  openConflictCount: number;
  jobStatus: string;
}) {
  const steps: string[] = [];
  if (hasMemory) {
    steps.push("优先沿用已验证的历史经验与流程提示，减少重新试错。");
  } else {
    steps.push("该市场的历史经验较少，建议先用小规模投放验证核心卖点。");
  }
  if (hasResearch) {
    steps.push("把实时市场观察里的关键词和表达方式先用于标题、卖点和广告测试。");
  } else {
    steps.push("建议补充近期市场观察，再决定最终表达方式和主推关键词。");
  }
  if (openConflictCount > 0) {
    steps.push("当前存在待确认的冲突信息，正式投放前先人工复核相关风险判断。");
  }
  if (jobStatus === "completed_partial") {
    steps.push("记忆抽取已保留一部分内容，但本轮输出过长被截断；可先参考当前已沉淀内容，再决定是否补跑。");
  } else if (jobStatus && jobStatus !== "completed") {
    steps.push("记忆沉淀仍在处理中，可以在产出稳定后再回看是否有新经验可复用。");
  }
  if (!steps.length) {
    steps.push("当前依据较完整，可以直接按优先级推进素材制作与小规模投放测试。");
  }
  return steps;
}

function formatJobStatus(status: string) {
  if (status === "completed_partial") return "部分完成";
  if (status === "completed") return "已完成";
  if (status === "failed") return "失败";
  if (status === "running") return "进行中";
  if (status === "queued") return "排队中";
  if (status === "canceled") return "已取消";
  return status || "-";
}
