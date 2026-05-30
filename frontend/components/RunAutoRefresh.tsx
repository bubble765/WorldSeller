"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { fetchJson, WorkflowRunStatus } from "../lib/api";

export function RunAutoRefresh({ runId }: { runId: string }) {
  const router = useRouter();
  const [status, setStatus] = useState<WorkflowRunStatus | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setInterval> | null = null;

    async function load() {
      const payload = await fetchJson<WorkflowRunStatus>(`/api/v1/workflows/runs/${runId}/status`);
      if (!cancelled) {
        setStatus(payload);
      }
      return payload;
    }

    void load().then((payload) => {
      if (payload.status === "completed" || payload.status === "failed" || payload.status === "canceled") {
        router.refresh();
        return;
      }
      timer = setInterval(() => {
        void load().then((current) => {
          if (current.status === "completed" || current.status === "failed" || current.status === "canceled") {
            if (timer) {
              clearInterval(timer);
            }
            router.refresh();
          }
        });
      }, 3000);
    });

    return () => {
      cancelled = true;
      if (timer) {
        clearInterval(timer);
      }
    };
  }, [router, runId]);

  const message = useMemo(() => {
    if (!status) {
      return "正在同步 run 状态。";
    }
    if (status.status === "running") {
      return `任务仍在运行中，当前步骤：${String(status.summary.current_step ?? "-")}`;
    }
    if (status.status === "queued" && String(status.summary.workflow_status_hint ?? "") === "resume_queued") {
      return "任务已进入恢复队列，将从 checkpoint 继续执行。";
    }
    if (status.status === "queued" && String(status.summary.workflow_status_hint ?? "") === "restart_queued") {
      return "任务已进入重跑队列，正在等待从头重新执行。";
    }
    if (status.status === "completed") {
      return "任务已完成，页面将自动刷新。";
    }
    if (status.status === "failed") {
      return `任务失败：${status.error_message || "unknown error"}`;
    }
    if (status.status === "canceled") {
      return "任务已取消。";
    }
    return `任务状态：${status.status}`;
  }, [status]);

  return <p className="muted">{message}</p>;
}
