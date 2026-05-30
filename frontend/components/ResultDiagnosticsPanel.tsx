import type { WorkflowRunStatus } from "../lib/api";

type DiagnosticArtifacts = {
  run_failure?: {
    error_message?: string;
    traceback?: string;
    failed_at?: string;
  } | null;
  stdout_log?: string;
  stderr_log?: string;
};

export function ResultDiagnosticsPanel({
  status,
  artifacts
}: {
  status: WorkflowRunStatus;
  artifacts: DiagnosticArtifacts;
}) {
  const runFailure = artifacts.run_failure;
  const stdoutTail = tailText(artifacts.stdout_log || "", 5000);
  const stderrTail = tailText(artifacts.stderr_log || "", 5000);

  return (
    <section className="panel stack" style={{ gridColumn: "1 / -1" }}>
      <div>
        <p className="eyebrow">Diagnostics</p>
        <h2 className="section-title">运行诊断与排障信息</h2>
        <p className="muted">
          这里聚合当前 run 的失败信息、最近事件和日志尾部，方便直接定位问题，不需要再切回多个接口页面。
        </p>
      </div>

      <div className="metric-row">
        <article className="metric">
          <span className="muted">运行状态</span>
          <strong>{status.status}</strong>
        </article>
        <article className="metric">
          <span className="muted">失败步骤数</span>
          <strong>{status.failed_steps.length}</strong>
        </article>
        <article className="metric">
          <span className="muted">降级市场数</span>
          <strong>{status.fallback_markets.length}</strong>
        </article>
        <article className="metric">
          <span className="muted">最近事件数</span>
          <strong>{status.recent_events.length}</strong>
        </article>
      </div>

      {runFailure ? (
        <article className="timeline-item">
          <header>
            <strong>run_failure.json</strong>
            <span className="badge failed">failure</span>
          </header>
          <p className="muted">{runFailure.error_message || status.error_message || "unknown error"}</p>
          {runFailure.failed_at ? (
            <p className="muted inline-code">failed_at: {runFailure.failed_at}</p>
          ) : null}
          {runFailure.traceback ? (
            <details>
              <summary className="muted">展开 traceback</summary>
              <pre className="log-box inline-code">{runFailure.traceback}</pre>
            </details>
          ) : null}
        </article>
      ) : null}

      <div className="grid two">
        <section className="stack">
          <div>
            <p className="eyebrow">Recent Events</p>
            <h3 className="section-title" style={{ marginBottom: 0 }}>最近事件</h3>
          </div>
          <div className="stack">
            {status.recent_events.length ? status.recent_events.slice().reverse().map((event, index) => (
              <article className="timeline-item" key={`${event.step_name}-${event.created_at}-${index}`}>
                <header>
                  <strong>{event.step_name}{event.market ? ` · ${event.market}` : ""}</strong>
                  <span className={`badge ${eventBadgeClass(event.status)}`}>{event.status}</span>
                </header>
                <p className="muted">{event.message || "No message"}</p>
                {event.payload && Object.keys(event.payload).length ? (
                  <pre className="log-box inline-code">{JSON.stringify(event.payload, null, 2)}</pre>
                ) : null}
              </article>
            )) : (
              <p className="muted">当前没有最近事件。</p>
            )}
          </div>
        </section>

        <section className="stack">
          <div>
            <p className="eyebrow">Logs Tail</p>
            <h3 className="section-title" style={{ marginBottom: 0 }}>stdout / stderr 尾部</h3>
          </div>
          <article className="timeline-item">
            <header>
              <strong>stdout.log</strong>
              <span className="badge idle">tail</span>
            </header>
            <pre className="log-box inline-code">{stdoutTail || "stdout 为空。"}</pre>
          </article>
          <article className="timeline-item">
            <header>
              <strong>stderr.log</strong>
              <span className={`badge ${stderrTail ? "failed" : "idle"}`}>tail</span>
            </header>
            <pre className="log-box inline-code">{stderrTail || "stderr 为空。"}</pre>
          </article>
        </section>
      </div>
    </section>
  );
}

function tailText(value: string, maxChars: number) {
  if (value.length <= maxChars) {
    return value;
  }
  return `...${value.slice(-maxChars)}`;
}

function eventBadgeClass(status: string) {
  if (status === "completed") return "complete";
  if (status === "started") return "running";
  if (status === "skipped") return "idle";
  return "failed";
}
