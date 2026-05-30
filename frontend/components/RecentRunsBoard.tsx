"use client";

import Link from "next/link";
import { useDeferredValue, useEffect, useMemo, useState } from "react";
import { fetchJson, WorkflowRunSummary } from "../lib/api";
import { RunControls } from "./RunControls";

type HealthPayload = {
  status: string;
  database_ready: boolean;
  chroma_ready: boolean;
  timestamp: string;
};

type FeatureFlagsPayload = {
  enable_debate_default: boolean;
  enable_memory_retrieval: boolean;
  enable_memory_jobs: boolean;
  enable_country_web_research: boolean;
  web_search_provider: string;
};

export function RecentRunsBoard() {
  const [runs, setRuns] = useState<WorkflowRunSummary[]>([]);
  const [health, setHealth] = useState<HealthPayload | null>(null);
  const [features, setFeatures] = useState<FeatureFlagsPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "running" | "queued" | "failed" | "completed" | "canceled">("all");
  const [resumableOnly, setResumableOnly] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const deferredSearchQuery = useDeferredValue(searchQuery);

  async function loadDashboard() {
    setError("");
    const [runsPayload, healthPayload, featuresPayload] = await Promise.all([
      fetchJson<WorkflowRunSummary[]>("/api/v1/workflows/runs?limit=12"),
      fetchJson<HealthPayload>("/api/v1/health"),
      fetchJson<FeatureFlagsPayload>("/api/v1/system/features")
    ]);
    setRuns(runsPayload);
    setHealth(healthPayload);
    setFeatures(featuresPayload);
    return runsPayload;
  }

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setInterval> | null = null;

    async function bootstrap() {
      setLoading(true);
      try {
        const nextRuns = await loadDashboard();
        if (!cancelled) {
          setLoading(false);
        }
        const hasActiveRuns = nextRuns.some((item) => item.status === "queued" || item.status === "running");
        if (hasActiveRuns) {
          timer = setInterval(() => {
            void loadDashboard().catch((dashboardError) => {
              if (!cancelled) {
                setError(dashboardError instanceof Error ? dashboardError.message : String(dashboardError));
              }
            });
          }, 3000);
        }
      } catch (dashboardError) {
        if (!cancelled) {
          setLoading(false);
          setError(dashboardError instanceof Error ? dashboardError.message : String(dashboardError));
        }
      }
    }

    void bootstrap();

    return () => {
      cancelled = true;
      if (timer) {
        clearInterval(timer);
      }
    };
  }, []);

  const metrics = useMemo(() => {
    const running = runs.filter((item) => item.status === "running").length;
    const queued = runs.filter((item) => item.status === "queued").length;
    const failed = runs.filter((item) => item.status === "failed").length;
    const resumable = runs.filter((item) => Boolean(item.output_summary.checkpoint_available)).length;
    return { running, queued, failed, resumable };
  }, [runs]);

  const filteredRuns = useMemo(() => {
    const keyword = deferredSearchQuery.trim().toLowerCase();
    return runs.filter((run) => {
      const summary = run.output_summary || {};
      const checkpointAvailable = Boolean(summary.checkpoint_available);
      if (statusFilter !== "all" && run.status !== statusFilter) {
        return false;
      }
      if (resumableOnly && !checkpointAvailable) {
        return false;
      }
      if (!keyword) {
        return true;
      }
      const haystack = [
        run.run_id,
        run.product_title,
        run.product_id,
        run.error_message,
        String(summary.current_step ?? ""),
        String(summary.workflow_status_hint ?? "")
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(keyword);
    });
  }, [deferredSearchQuery, resumableOnly, runs, statusFilter]);

  return (
    <section className="panel stack">
      <div className="dashboard-header">
        <div>
          <p className="eyebrow">Run Console</p>
          <h2 className="section-title">最近任务与系统诊断</h2>
          <p className="muted">
            首页现在直接展示最近 run、checkpoint 可恢复性、失败信息和系统能力开关。
          </p>
        </div>
        <div className="actions">
          <Link className="btn" href="/upload">开始新分析</Link>
          <button className="btn secondary" type="button" onClick={() => void loadDashboard()}>
            手动刷新
          </button>
        </div>
      </div>

      <div className="metric-row">
        <article className="metric">
          <span className="muted">运行中</span>
          <strong>{metrics.running}</strong>
        </article>
        <article className="metric">
          <span className="muted">排队中</span>
          <strong>{metrics.queued}</strong>
        </article>
        <article className="metric">
          <span className="muted">失败数</span>
          <strong>{metrics.failed}</strong>
        </article>
        <article className="metric">
          <span className="muted">可恢复</span>
          <strong>{metrics.resumable}</strong>
        </article>
      </div>

      <div className="system-strip">
        <span className={`badge ${health?.status === "ok" ? "complete" : "failed"}`}>
          api {health?.status ?? "-"}
        </span>
        <span className={`badge ${health?.database_ready ? "complete" : "failed"}`}>
          db {health?.database_ready ? "ready" : "down"}
        </span>
        <span className={`badge ${health?.chroma_ready ? "complete" : "running"}`}>
          chroma {health?.chroma_ready ? "ready" : "cold"}
        </span>
        <span className="badge idle">
          debate default {features?.enable_debate_default ? "on" : "off"}
        </span>
        <span className="badge idle">
          memory jobs {features?.enable_memory_jobs ? "on" : "off"}
        </span>
        <span className="badge idle">
          web {features?.web_search_provider || "-"}
        </span>
      </div>

      <div className="console-filters">
        <label className="field">
          <span>搜索 run / 商品</span>
          <input
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            placeholder="输入 run_id、商品标题、错误信息或当前步骤"
          />
        </label>
        <label className="field">
          <span>状态筛选</span>
          <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as typeof statusFilter)}>
            <option value="all">全部</option>
            <option value="running">running</option>
            <option value="queued">queued</option>
            <option value="failed">failed</option>
            <option value="completed">completed</option>
            <option value="canceled">canceled</option>
          </select>
        </label>
        <label className="filter-toggle">
          <input
            type="checkbox"
            checked={resumableOnly}
            onChange={(event) => setResumableOnly(event.target.checked)}
          />
          <span>只看可恢复 run</span>
        </label>
      </div>

      <div className="run-meta">
        <span className="muted">显示 {filteredRuns.length} / {runs.length} 个任务</span>
        {statusFilter !== "all" ? <span className="badge idle">status {statusFilter}</span> : null}
        {resumableOnly ? <span className="badge idle">resumable only</span> : null}
        {deferredSearchQuery.trim() ? <span className="badge idle">search {deferredSearchQuery.trim()}</span> : null}
      </div>

      {error ? <p className="muted run-control-error">{error}</p> : null}
      {loading ? <p className="muted">正在加载最近任务和系统状态。</p> : null}
      {!loading && runs.length === 0 ? (
        <div className="timeline-item">
          <header>
            <strong>还没有 workflow run</strong>
            <span className="badge idle">empty</span>
          </header>
          <p className="muted">先创建一个新分析任务，首页控制台会开始展示状态和诊断信息。</p>
        </div>
      ) : null}
      {!loading && runs.length > 0 && filteredRuns.length === 0 ? (
        <div className="timeline-item">
          <header>
            <strong>没有匹配当前筛选条件的 run</strong>
            <span className="badge idle">0 match</span>
          </header>
          <p className="muted">可以清空搜索词、切回全部状态，或关闭“只看可恢复 run”。</p>
        </div>
      ) : null}

      <div className="run-grid">
        {filteredRuns.map((run) => {
          const summary = run.output_summary || {};
          const completedMarkets = Array.isArray(summary.completed_markets) ? summary.completed_markets.length : 0;
          const fallbackCount = Number(summary.fallback_market_count ?? 0);
          const currentStep = String(summary.current_step ?? "-");
          const checkpointAvailable = Boolean(summary.checkpoint_available);
          const restartedFromScratch = Boolean(summary.restarted_from_scratch);

          return (
            <article className="run-card" key={run.run_id}>
              <div className="run-card-header">
                <div>
                  <p className="muted inline-code">{run.run_id}</p>
                  <h3 className="run-title">{run.product_title || "Untitled run"}</h3>
                </div>
                <span className={`badge ${statusBadgeClass(run.status)}`}>{run.status}</span>
              </div>

              <div className="run-meta">
                <span className="muted">step: <span className="inline-code">{currentStep}</span></span>
                <span className="muted">markets: {completedMarkets}</span>
                <span className="muted">fallbacks: {fallbackCount}</span>
              </div>

              <div className="run-meta">
                <span className={`badge ${checkpointAvailable ? "running" : "idle"}`}>
                  checkpoint {checkpointAvailable ? "yes" : "no"}
                </span>
                {restartedFromScratch ? (
                  <span className="badge complete">restarted</span>
                ) : null}
                {summary.resumed_from_checkpoint ? (
                  <span className="badge complete">resumed</span>
                ) : null}
              </div>

              {run.error_message ? (
                <p className="muted run-control-error">{run.error_message}</p>
              ) : null}

              <div className="run-meta">
                <span className="muted">created: {formatTime(run.created_at)}</span>
                <span className="muted">finished: {formatTime(run.finished_at)}</span>
              </div>

              <div className="actions">
                <Link className="btn secondary" href={`/workflow/${run.run_id}`}>进度页</Link>
                <Link className="btn secondary" href={`/result/${run.run_id}`}>结果页</Link>
              </div>

              <RunControls
                runId={run.run_id}
                status={run.status}
                summary={summary}
                onRefresh={loadDashboard}
              />
            </article>
          );
        })}
      </div>
    </section>
  );
}

function formatTime(value: string | null) {
  if (!value) {
    return "-";
  }
  return new Date(value).toLocaleString("zh-CN");
}

function statusBadgeClass(status: string) {
  if (status === "completed") return "complete";
  if (status === "running" || status === "queued") return "running";
  if (status === "canceled") return "idle";
  return "failed";
}
