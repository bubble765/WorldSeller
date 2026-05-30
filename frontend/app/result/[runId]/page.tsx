import Link from "next/link";
import { CountryOverviewCards } from "../../../components/CountryOverviewCards";
import { ArtifactPreviewGrid } from "../../../components/ArtifactPreviewGrid";
import { CountryDetailSections } from "../../../components/CountryDetailSections";
import { MemoryExplainabilityPanel } from "../../../components/MemoryExplainabilityPanel";
import { RunControls } from "../../../components/RunControls";
import { RunAutoRefresh } from "../../../components/RunAutoRefresh";
import { fetchJson, WorkflowRunStatus } from "../../../lib/api";

async function getArtifacts(runId: string) {
  return fetchJson<any>(`/api/v1/workflows/runs/${runId}/artifacts`);
}

async function getRunStatus(runId: string) {
  return fetchJson<WorkflowRunStatus>(`/api/v1/workflows/runs/${runId}/status`);
}

export default async function ResultPage({
  params
}: {
  params: Promise<{ runId: string }>;
}) {
  const { runId } = await params;
  const [artifacts, status] = await Promise.all([getArtifacts(runId), getRunStatus(runId)]);
  const warnings = artifacts.global_plan?.warnings ?? [];
  const hasGlobalPlan = Boolean(artifacts.global_plan);
  const analysisMode = String(status.summary.analysis_mode ?? "exploratory");
  const isTargeted = analysisMode === "targeted";

  return (
    <main className="result-shell stack">
      <section className="result-head panel stack">
        <div className="result-head-row">
          <div>
            <p className="eyebrow">结果总览</p>
            <h1 className="display-title">{isTargeted ? "目标国家商品建议" : "多国商品建议"}</h1>
            <p className="muted">
              默认先看摘要卡，详细信息统一收起，避免页面太长。
            </p>
          </div>
          {!hasGlobalPlan ? <RunAutoRefresh runId={runId} /> : null}
        </div>
        <div className="actions">
          <Link className="btn secondary" href="/upload">返回分析</Link>
          <Link className="btn secondary" href="/">返回封面</Link>
        </div>
      </section>

      <section className="panel stack">
        <div>
          <p className="eyebrow">国家摘要</p>
          <h2 className="section-title">简要结果</h2>
        </div>
        <CountryOverviewCards artifacts={artifacts} />
      </section>

      {warnings.length ? (
        <section className="panel stack">
          <div>
            <p className="eyebrow">提示</p>
            <h2 className="section-title">运行提醒</h2>
          </div>
          <div className="stack">
            {warnings.map((item: { code: string; market: string; message: string }) => (
              <article className="timeline-item" key={`${item.code}-${item.market}`}>
                <header>
                  <strong>{item.market || "run"}</strong>
                  <span className="badge failed">{item.code}</span>
                </header>
                <p className="muted">{item.message}</p>
              </article>
            ))}
          </div>
        </section>
      ) : null}

      <details className="detail-disclosure panel">
        <summary>展开详细信息</summary>
        <div className="stack" style={{ marginTop: 16 }}>
          <ArtifactPreviewGrid artifacts={artifacts} />
          <CountryDetailSections artifacts={artifacts} />
          <MemoryExplainabilityPanel artifacts={artifacts} />
        </div>
      </details>

      <section className="panel stack">
        <div>
          <p className="eyebrow">运行控制</p>
          <h2 className="section-title">操作</h2>
        </div>
        <RunControls runId={runId} status={status.status} summary={status.summary} />
      </section>
    </main>
  );
}
