export type User = { username: string; role: "Member" | "Leader"; must_change: boolean };
export type Case = {
  case_id: string; customer_id: string; name: string; track: "做數" | "招募";
  stage: string; status: string; fyc: number; next_action: string;
  next_date: string | null; updated_at: string | null; version: number;
};
export type Overview = {
  today: string;
  metrics: {
    wk_count: number; wk_score: number; wk_min: number; mtd_fyc: number; ytd_fyc: number;
    recruit: number; mdrt_progress: number; mdrt_target: number; mdrt_remaining: number; mdrt_pct: number;
  };
  tips: { subject: string; reason: string; action: string }[];
  team: { username: string; activities: number; due: number; stalled: number; pipeline: number; mdrt: number }[];
  stages: string[]; stall_days: number;
  average: number | null; rate: number | null;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method, cache: "no-store", headers: { "Content-Type": "application/json", "X-M2": "workspace" },
      body: JSON.stringify(body), signal: AbortSignal.timeout(20000),
    });
  } catch {
    throw new Error("連線中斷，請檢查網絡，再用同一表格重試。");
  }
  if (response.status === 401 && path !== "/login") window.dispatchEvent(new Event("m2:expired"));
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    throw new ApiError(response.status, typeof data?.detail === "string" ? data.detail : "暫時未能連接服務，請稍後再試。");
  }
  return data as T;
}
