"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { WorkflowRunSummary, postJson } from "../lib/api";

type RunControlsProps = {
  runId: string;
  status: string;
  summary: Record<string, unknown>;
  onRefresh?: () => unknown | Promise<unknown>;
};

export function RunControls({
  runId,
  status,
  summary,
  onRefresh
}: RunControlsProps) {
  const router = useRouter();
  const [action, setAction] = useState<"" | "refresh" | "cancel" | "resume" | "restart">("");
  const [error, setError] = useState("");

  const checkpointAvailable = Boolean(summary.checkpoint_available);

  async function triggerRefresh() {
    setAction("refresh");
    setError("");
    try {
      if (onRefresh) {
        await onRefresh();
      } else {
        router.refresh();
      }
    } catch (refreshError) {
      setError(refreshError instanceof Error ? refreshError.message : String(refreshError));
    } finally {
      setAction("");
    }
  }

  async function cancelRun() {
    setAction("cancel");
    setError("");
    try {
      await postJson<WorkflowRunSummary>(`/api/v1/workflows/runs/${runId}/cancel`);
      if (onRefresh) {
        await onRefresh();
      } else {
        router.refresh();
      }
    } catch (cancelError) {
      setError(cancelError instanceof Error ? cancelError.message : String(cancelError));
    } finally {
      setAction("");
    }
  }

  async function resumeRun() {
    setAction("resume");
    setError("");
    try {
      await postJson<WorkflowRunSummary>(`/api/v1/workflows/runs/${runId}/resume`);
      if (onRefresh) {
        await onRefresh();
      } else {
        router.refresh();
      }
    } catch (resumeError) {
      setError(resumeError instanceof Error ? resumeError.message : String(resumeError));
    } finally {
      setAction("");
    }
  }

  async function restartRun() {
    setAction("restart");
    setError("");
    try {
      await postJson<WorkflowRunSummary>(`/api/v1/workflows/runs/${runId}/restart`);
      if (onRefresh) {
        await onRefresh();
      } else {
        router.refresh();
      }
    } catch (restartError) {
      setError(restartError instanceof Error ? restartError.message : String(restartError));
    } finally {
      setAction("");
    }
  }

  return (
    <div className="stack">
      <div className="actions">
        <button className="btn secondary" type="button" onClick={() => void triggerRefresh()} disabled={action !== ""}>
          {action === "refresh" ? "刷新中..." : "手动刷新"}
        </button>
        {status === "running" ? (
          <button className="btn secondary" type="button" onClick={() => void cancelRun()} disabled={action !== ""}>
            {action === "cancel" ? "取消中..." : "取消运行"}
          </button>
        ) : null}
        {(status === "failed" || status === "canceled" || status === "queued") && checkpointAvailable ? (
          <button className="btn" type="button" onClick={() => void resumeRun()} disabled={action !== ""}>
            {action === "resume" ? "继续中..." : "继续未完成任务"}
          </button>
        ) : null}
        {status !== "running" ? (
          <button className="btn secondary" type="button" onClick={() => void restartRun()} disabled={action !== ""}>
            {action === "restart" ? "重跑中..." : "重新生成方案"}
          </button>
        ) : null}
      </div>
      {error ? <p className="muted run-control-error">{error}</p> : null}
    </div>
  );
}
