"use client";

import { useEffect, useMemo, useState } from "react";
import { ProductForm } from "./ProductForm";
import { fetchJson, WorkflowRunStatus } from "../lib/api";
import { CountryOverviewCards } from "./CountryOverviewCards";
import { ArtifactPreviewGrid } from "./ArtifactPreviewGrid";
import { CountryDetailSections } from "./CountryDetailSections";
import { MemoryExplainabilityPanel } from "./MemoryExplainabilityPanel";
import { RecentHistoryPanel } from "./RecentHistoryPanel";

type AnalysisArtifacts = Record<string, unknown> & {
  global_plan?: {
    market_priorities?: Array<{
      market: string;
      priority_rank: number;
      market_fit_score: number;
      launch_priority: string;
      rationale?: string;
    }>;
    warnings?: Array<{ code: string; market: string; message: string }>;
  };
  country_plans?: Array<Record<string, unknown>>;
  report_md?: string;
};

export function AnalysisWorkbench() {
  const [runId, setRunId] = useState("");
  const [status, setStatus] = useState<WorkflowRunStatus | null>(null);
  const [artifacts, setArtifacts] = useState<AnalysisArtifacts | null>(null);
  const [loadingArtifacts, setLoadingArtifacts] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!runId) {
      return;
    }

    let disposed = false;
    let timer: ReturnType<typeof setInterval> | null = null;

    async function refreshStatus() {
      const nextStatus = await fetchJson<WorkflowRunStatus>(`/api/v1/workflows/runs/${runId}/status`);
      if (!disposed) {
        setStatus(nextStatus);
      }
      return nextStatus;
    }

    async function refreshArtifacts() {
      setLoadingArtifacts(true);
      try {
        const nextArtifacts = await fetchJson<AnalysisArtifacts>(`/api/v1/workflows/runs/${runId}/artifacts`);
        if (!disposed) {
          setArtifacts(nextArtifacts);
        }
      } finally {
        if (!disposed) {
          setLoadingArtifacts(false);
        }
      }
    }

    async function syncOnce() {
      try {
        const nextStatus = await refreshStatus();
        if (nextStatus.status === "completed" || nextStatus.status === "failed" || nextStatus.status === "canceled") {
          await refreshArtifacts();
          if (timer) {
            clearInterval(timer);
            timer = null;
          }
        }
      } catch (syncError) {
        if (!disposed) {
          setError(syncError instanceof Error ? syncError.message : String(syncError));
        }
      }
    }

    void syncOnce();
    timer = setInterval(() => {
      void syncOnce();
    }, 2000);

    return () => {
      disposed = true;
      if (timer) {
        clearInterval(timer);
      }
    };
  }, [runId]);

  const stageText = useMemo(() => getStageText(status), [status]);

  const hasArtifacts = Boolean(
    artifacts &&
      (artifacts.global_plan ||
        artifacts.country_plans?.length ||
        (artifacts.memory_contexts as Array<unknown> | undefined)?.length ||
        (artifacts.web_research as Array<unknown> | undefined)?.length ||
        artifacts.report_md)
  );

  return (
    <section className="analysis-workbench">
      <div className="analysis-left">
        <ProductForm
          onCreatedRun={(nextRunId) => {
            setRunId(nextRunId);
            setStatus(null);
            setArtifacts(null);
            setError("");
          }}
        />
      </div>

      <aside className="analysis-right">
        <article className="analysis-main-card">
          {!runId ? (
            <>
              <p className="eyebrow">分析预览</p>
              <h2 className="section-title">结果会在这里逐步展开</h2>
              <p className="muted">
                提交商品后，你会先看到流程状态，再看到国家优先级、国家方案与记忆解释。
              </p>
              <div className="stage-row">
                <span className="stage-pill">商品理解</span>
                <span className="stage-dot">五国智能体</span>
                <span className="stage-dot">总监汇总</span>
                <span className="stage-dot">记忆回写</span>
              </div>
              <div className="analysis-preview-grid">
                <article className="analysis-preview-card">
                  <strong>国家优先级</strong>
                  <p>系统会比较不同市场的机会分、风险与执行门槛，给出建议启动顺序。</p>
                </article>
                <article className="analysis-preview-card">
                  <strong>本地化方案</strong>
                  <p>每个国家都会产出本地主打方向、表达风格、内容重点与注意事项。</p>
                </article>
                <article className="analysis-preview-card">
                  <strong>记忆解释</strong>
                  <p>当建议调用了历史经验时，你会看到它来自哪个市场、适用于什么商品。</p>
                </article>
              </div>
            </>
          ) : !hasArtifacts ? (
            <LoadingStageCard
              stageText={stageText}
            />
          ) : (
            <div className="analysis-results stack">
              <article className="analysis-result-header">
                <p className="eyebrow">结果总览</p>
                <h2 className="section-title">简要结果</h2>
                <p className="muted">默认只看摘要，详细信息可以展开。</p>
              </article>

              <CountryOverviewCards artifacts={artifacts as never} />

              <details className="detail-disclosure">
                <summary>展开详细信息</summary>
                <div className="stack" style={{ marginTop: 16 }}>
                  <ArtifactPreviewGrid artifacts={artifacts as never} />
                  <CountryDetailSections artifacts={artifacts as never} />
                  <MemoryExplainabilityPanel artifacts={artifacts as never} />
                </div>
              </details>
            </div>
          )}
        </article>

        <RecentHistoryPanel activeRunId={runId} />
      </aside>
    </section>
  );
}

function LoadingStageCard({
  stageText,
}: {
  stageText: string;
}) {
  return (
    <article className="analysis-status-card analysis-status-card-centered">
      <div className="loading-panel loading-panel-centered loading-panel-editorial">
        <div className="loading-orb loading-orb-large" aria-hidden="true">
          <span className="loading-orb-ring" />
        </div>
        <div className="loading-copy loading-copy-centered">
          <p className="eyebrow">分析中</p>
          <h2 className="section-title">正在处理商品</h2>
          <p className="muted">{stageText}</p>
        </div>
      </div>
    </article>
  );
}

function getStageText(status: WorkflowRunStatus | null) {
  if (!status) {
    return "商品输入 agent 阶段";
  }

  const currentStep = String(status.summary.current_step ?? "");
  if (status.status === "failed") return "分析过程中遇到问题";
  if (status.status === "canceled") return "分析已取消";
  if (status.status === "completed") return "分析已完成";
  if (currentStep === "product_node") return "商品输入 agent 阶段";
  if (currentStep === "country_experts_node") return "国家 agent 阶段";
  if (currentStep === "debate_node") return "总监 agent / 辩论阶段";
  if (currentStep === "global_plan_node") return "汇总阶段";
  return "正在分析";
}
