type ArtifactPayload = {
  memory_contexts?: Array<{
    market: string;
    summary_text?: string;
    kb_reference_text?: string;
  }>;
  web_research?: Array<{
    market: string;
    trend_summary_lines?: string[];
    policy_summary_lines?: string[];
    consumer_phrase_lines?: string[];
  }>;
};

export function ArtifactPreviewGrid({ artifacts }: { artifacts: ArtifactPayload }) {
  const contexts = artifacts.memory_contexts ?? [];
  const researchItems = artifacts.web_research ?? [];

  if (!contexts.length && !researchItems.length) {
    return <p className="muted">当前还没有可展示的中间产物。</p>;
  }

  return (
    <div className="stack">
      <section className="panel stack">
        <div>
          <p className="eyebrow">Memory Contexts</p>
          <h2 className="section-title">国家记忆上下文</h2>
        </div>
        <div className="stack">
          {contexts.map((item) => (
            <article className="country-card" key={`memory-${item.market}`}>
              <header>
                <strong>{item.market}</strong>
                <span className="badge complete">记忆</span>
              </header>
              <p className="muted">{item.summary_text || "暂无摘要"}</p>
              {item.kb_reference_text ? (
                <details>
                  <summary className="muted">展开知识库参考</summary>
                  <pre className="inline-code" style={{ whiteSpace: "pre-wrap" }}>
                    {item.kb_reference_text}
                  </pre>
                </details>
              ) : null}
            </article>
          ))}
        </div>
      </section>
      <section className="panel stack">
        <div>
          <p className="eyebrow">Web Research</p>
          <h2 className="section-title">国家实时研究摘要</h2>
        </div>
        <div className="stack">
          {researchItems.map((item) => (
            <article className="country-card" key={`research-${item.market}`}>
              <header>
                <strong>{item.market}</strong>
                <span className="badge running">研究</span>
              </header>
              <ul className="list">
                {(item.trend_summary_lines ?? []).slice(0, 2).map((line) => <li key={line}>{line}</li>)}
                {(item.policy_summary_lines ?? []).slice(0, 1).map((line) => <li key={line}>{line}</li>)}
                {(item.consumer_phrase_lines ?? []).slice(0, 1).map((line) => <li key={line}>{line}</li>)}
              </ul>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
