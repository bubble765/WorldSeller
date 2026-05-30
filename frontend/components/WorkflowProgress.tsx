"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { API_BASE, fetchJson, WorkflowRunStatus } from "../lib/api";
import { RunControls } from "./RunControls";

export function WorkflowProgress({ runId }: { runId: string }) {
  const router = useRouter();
  const [status, setStatus] = useState<WorkflowRunStatus | null>(null);
  const [mode, setMode] = useState<"loading" | "sse" | "polling">("loading");
  const [error, setError] = useState("");

  async function loadStatus() {
    const payload = await fetchJson<WorkflowRunStatus>(`/api/v1/workflows/runs/${runId}/status`);
    setStatus(payload);
    return payload;
  }

  useEffect(() => {
    let disposed = false;
    let pollTimer: ReturnType<typeof setInterval> | null = null;

    function startPolling() {
      setMode("polling");
      void loadStatus().catch((pollError) => setError(String(pollError)));
      pollTimer = setInterval(() => {
        void loadStatus().catch((pollError) => setError(String(pollError)));
      }, 2000);
    }

    void loadStatus()
      .then((payload) => {
        if (payload.status === "completed" || payload.status === "failed" || payload.status === "canceled") {
          setMode("polling");
          return;
        }
        const source = new EventSource(`${API_BASE}/api/v1/workflows/runs/${runId}/events/stream`);
        setMode("sse");
        source.onmessage = () => {
          void loadStatus().catch((streamError) => setError(String(streamError)));
        };
        for (const eventName of [
          "workflow_run",
          "country_expert",
          "product_node",
          "debate_node",
          "global_plan_node",
          "run_status"
        ]) {
          source.addEventListener(eventName, () => {
            void loadStatus().catch((streamError) => setError(String(streamError)));
          });
        }
        source.onerror = () => {
          source.close();
          if (!disposed) {
            startPolling();
          }
        };
      })
      .catch((initialError) => {
        setError(String(initialError));
        startPolling();
      });

    return () => {
      disposed = true;
      if (pollTimer) {
        clearInterval(pollTimer);
      }
    };
  }, [runId]);

  useEffect(() => {
    if (status?.status === "completed") {
      const timer = window.setTimeout(() => {
        router.push(`/result/${runId}`);
      }, 1200);
      return () => window.clearTimeout(timer);
    }
    return;
  }, [router, runId, status?.status]);

  const summaryRows = useMemo(() => {
    if (!status) {
      return [];
    }
    return [
      ["运行状态", status.status],
      ["当前步骤", String(status.summary.current_step ?? "-")],
      ["目标市场数", String(status.summary.target_market_count ?? "-")],
      ["完成市场数", String(status.summary.completed_market_count ?? status.completed_markets.length)],
      ["降级市场数", String(status.summary.fallback_market_count ?? status.fallback_markets.length)],
      ["辩论轮次", String(status.summary.debate_rounds_completed ?? "-")]
    ];
  }, [status]);

  const statusHint = useMemo(() => {
    if (!status) {
      return "正在初始化运行状态。";
    }
    const currentStep = String(status.summary.current_step ?? "");
    if (status.status === "completed") {
      return "工作流已完成，正在准备跳转结果页。";
    }
    if (status.status === "failed") {
      return `工作流已失败：${status.error_message || "请查看最近事件定位问题。"}`;
    }
    if (status.status === "canceled") {
      return "工作流已取消。";
    }
    if (String(status.summary.workflow_status_hint ?? "") === "resume_queued") {
      return "恢复请求已提交，工作流将从最近 checkpoint 继续执行。";
    }
    if (String(status.summary.workflow_status_hint ?? "") === "restart_queued") {
      return "重跑请求已提交，旧产物和旧断点已清空，将从头开始执行。";
    }
    if (currentStep === "product_node") {
      return "正在解析商品结构化画像。";
    }
    if (currentStep === "country_experts_node") {
      return "国家专家并行分析中，趋势、竞品和合规检查会逐步完成。";
    }
    if (currentStep === "debate_node") {
      return "总监辩论中，优先级和定位可能继续修正。";
    }
    if (currentStep === "global_plan_node") {
      return "正在汇总全球上市方案并写出最终产物。";
    }
    return "正在同步最新进度。";
  }, [status]);

  return (
    <div className="grid two">
      <section className="panel stack">
        <div>
          <p className="eyebrow">Run Status</p>
          <h2 className="section-title">Workflow {runId}</h2>
          <p className="muted">
            当前模式：<span className="inline-code">{mode}</span>
          </p>
          <p className="muted">{statusHint}</p>
          {status?.started_at ? (
            <p className="muted inline-code">
              started: {new Date(status.started_at).toLocaleString("zh-CN")}
            </p>
          ) : null}
        </div>
        <div className="metric-row">
          {summaryRows.map(([label, value]) => (
            <article className="metric" key={label}>
              <span className="muted">{label}</span>
              <strong>{value}</strong>
            </article>
          ))}
        </div>
        {error ? <p className="muted" style={{ color: "var(--alert)" }}>{error}</p> : null}
        <div className="actions">
          <Link className="btn" href={`/result/${runId}`}>查看结果总览</Link>
        </div>
        {status ? (
          <RunControls
            runId={runId}
            status={status.status}
            summary={status.summary}
            onRefresh={loadStatus}
          />
        ) : null}
      </section>
      <aside className="panel stack">
        <div className="timeline-item">
          <header>
            <strong>已完成步骤</strong>
            <span className="badge complete">{status?.completed_steps.length ?? 0}</span>
          </header>
          <ul className="list">
            {(status?.completed_steps ?? []).map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
        <div className="timeline-item">
          <header>
            <strong>进行中步骤</strong>
            <span className="badge running">{status?.active_steps.length ?? 0}</span>
          </header>
          <ul className="list">
            {(status?.active_steps ?? []).map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
        <div className="timeline-item">
          <header>
            <strong>降级市场</strong>
            <span className="badge failed">{status?.fallback_markets.length ?? 0}</span>
          </header>
          <ul className="list">
            {(status?.fallback_markets ?? []).map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
        <div className="timeline-item">
          <header>
            <strong>失败步骤</strong>
            <span className="badge failed">{status?.failed_steps.length ?? 0}</span>
          </header>
          <ul className="list">
            {(status?.failed_steps ?? []).map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
        <div className="timeline-item">
          <header>
            <strong>已完成市场</strong>
            <span className="badge complete">{status?.completed_markets.length ?? 0}</span>
          </header>
          <ul className="list">
            {(status?.completed_markets ?? []).map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
      </aside>
      <section className="panel stack" style={{ gridColumn: "1 / -1" }}>
        <div>
          <p className="eyebrow">Recent Events</p>
          <h2 className="section-title">最近事件</h2>
        </div>
        <div className="stack">
          {(status?.recent_events ?? []).slice().reverse().map((event, index) => (
            <article className="timeline-item" key={`${event.step_name}-${event.created_at}-${index}`}>
              <header>
                <strong>{event.step_name}{event.market ? ` · ${event.market}` : ""}</strong>
                <span className={`badge ${badgeClass(event.status)}`}>{event.status}</span>
              </header>
              <p className="muted">{event.message || "No message"}</p>
              <p className="muted inline-code">
                {event.created_at ? new Date(event.created_at).toLocaleString("zh-CN") : "timestamp unavailable"}
              </p>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}

function badgeClass(status: string) {
  if (status === "completed") return "complete";
  if (status === "started") return "running";
  return "failed";
}
