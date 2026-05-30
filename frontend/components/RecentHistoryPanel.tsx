"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { fetchJson, WorkflowRunSummary } from "../lib/api";

export function RecentHistoryPanel({
  activeRunId,
}: {
  activeRunId?: string;
}) {
  const [runs, setRuns] = useState<WorkflowRunSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function loadRuns() {
    setError("");
    const payload = await fetchJson<WorkflowRunSummary[]>("/api/v1/workflows/runs?limit=5");
    setRuns(payload);
    return payload;
  }

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setInterval> | null = null;

    async function bootstrap() {
      setLoading(true);
      try {
        const nextRuns = await loadRuns();
        if (!cancelled) {
          setLoading(false);
        }
        const hasActiveRuns = nextRuns.some((item) => item.status === "queued" || item.status === "running");
        if (hasActiveRuns) {
          timer = setInterval(() => {
            void loadRuns().catch((loadError) => {
              if (!cancelled) {
                setError(loadError instanceof Error ? loadError.message : String(loadError));
              }
            });
          }, 4000);
        }
      } catch (loadError) {
        if (!cancelled) {
          setLoading(false);
          setError(loadError instanceof Error ? loadError.message : String(loadError));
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
  }, [activeRunId]);

  const items = useMemo(() => runs.slice(0, 1), [runs]);

  return (
    <article className="analysis-history-card">
      <div className="analysis-history-head">
        <p className="eyebrow">最新记录</p>
        <button
          className="btn secondary"
          type="button"
          onClick={() => void loadRuns()}
        >
          刷新
        </button>
      </div>

      {error ? <p className="muted run-control-error">{error}</p> : null}
      {loading ? <p className="muted">正在加载历史分析。</p> : null}

      {!loading && items.length === 0 ? (
        <div className="analysis-history-empty">
          <p className="muted">还没有历史分析记录。完成第一轮分析后，这里会自动出现最近结果。</p>
        </div>
      ) : null}

      <div className="analysis-history-list">
        {items.map((run) => {
          const isActive = activeRunId && run.run_id === activeRunId;
          return (
            <article className="analysis-history-item" key={run.run_id}>
              <div className="analysis-history-item-top">
                <div>
                  <h3>{run.product_title || "未命名分析"}</h3>
                  <p className="muted inline-code">{run.run_id}</p>
                </div>
                <div className="analysis-history-badges">
                  {isActive ? <span className="badge running">当前</span> : null}
                  <span className={`badge ${statusBadgeClass(run.status)}`}>{formatStatus(run.status)}</span>
                </div>
              </div>

              <div className="analysis-history-meta">
                <span className="muted">创建于 {formatTime(run.created_at)}</span>
                <span className="muted">完成于 {formatTime(run.finished_at)}</span>
              </div>

              {run.error_message ? (
                <p className="muted run-control-error">{run.error_message}</p>
              ) : null}

              <div className="actions">
                <Link className="btn secondary" href={`/result/${run.run_id}`}>
                  查看结果
                </Link>
                <Link className="btn secondary" href={`/workflow/${run.run_id}`}>
                  查看进度
                </Link>
              </div>
            </article>
          );
        })}
      </div>
    </article>
  );
}

function formatTime(value: string | null) {
  if (!value) {
    return "-";
  }
  return new Date(value).toLocaleString("zh-CN");
}

function formatStatus(status: string) {
  if (status === "completed") return "已完成";
  if (status === "running") return "进行中";
  if (status === "queued") return "排队中";
  if (status === "canceled") return "已取消";
  if (status === "failed") return "失败";
  return status;
}

function statusBadgeClass(status: string) {
  if (status === "completed") return "complete";
  if (status === "running" || status === "queued") return "running";
  if (status === "canceled") return "idle";
  return "failed";
}
