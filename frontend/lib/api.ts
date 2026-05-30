export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";

export type WorkflowRecentEvent = {
  step_name: string;
  status: string;
  market: string;
  message: string;
  created_at: string | null;
  payload?: Record<string, unknown>;
};

export type WorkflowRunStatus = {
  run_id: string;
  status: string;
  error_message: string;
  started_at: string | null;
  finished_at: string | null;
  completed_steps: string[];
  active_steps: string[];
  failed_steps: string[];
  completed_markets: string[];
  fallback_markets: string[];
  summary: Record<string, unknown>;
  recent_events: WorkflowRecentEvent[];
};

export type WorkflowRunSummary = {
  run_id: string;
  product_id: string;
  product_title: string;
  status: string;
  enable_debate: boolean;
  run_dir: string;
  error_message: string;
  output_summary: Record<string, unknown>;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
};

export async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {})
    },
    cache: init?.cache || "no-store"
  });
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export async function postJson<T>(path: string, body?: unknown): Promise<T> {
  return fetchJson<T>(path, {
    method: "POST",
    body: body === undefined ? undefined : JSON.stringify(body)
  });
}
