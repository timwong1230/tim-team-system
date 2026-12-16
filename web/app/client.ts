export type User = { username: string; role: "Member" | "Leader"; must_change: boolean };
export type Case = {
  case_id: string; customer_id: string; name: string; track: "做數" | "招募";
  stage: string; status: string; fyc: number; next_action: string;
  next_date: string | null; updated_at: string | null; version: number;
  year?: number | null; quarter?: number | null; recruit_category?: string;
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

// The cookie is shared across tabs. Keep the expected viewer local to this
// document so a stale form cannot be submitted as a newly signed-in colleague.
let viewer = "";
const channel = typeof window !== "undefined" && "BroadcastChannel" in window
  ? new BroadcastChannel("m2:account") : null;
if (channel) channel.onmessage = () => window.dispatchEvent(new Event("m2:expired"));

async function request(path: string, method: string, body?: unknown, timeout = 20000) {
  let response: Response;
  try {
    const headers = new Headers({ "Content-Type": "application/json", "X-M2": "workspace" });
    if (viewer && path !== "/login") headers.set("X-M2-Viewer", encodeURIComponent(viewer));
    response = await fetch(`/api${path}`, {
      method, cache: "no-store", headers,
      body: JSON.stringify(body), signal: AbortSignal.timeout(timeout),
    });
  } catch {
    throw new Error("連線中斷，請檢查網絡，再用同一表格重試。");
  }
  if (response.status === 401 && path !== "/login") window.dispatchEvent(new Event("m2:expired"));
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof data?.detail === "string" ? data.detail : "暫時未能連接服務，請稍後再試。");
  }
  window.dispatchEvent(new Event("m2:active"));
  return response;
}

export async function download(path: string, body: unknown, filename: string): Promise<void> {
  const response = await request(path, "POST", body, 90000);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await request(path, method, body, method === "POST" ? 60000 : 20000);
  const data = await response.json().catch(() => null);
  if (data === null) throw new ApiError(response.status, "未能讀取服務回應，請重試。");
  if (path === "/session" || path === "/login") viewer = data.username;
  if (path === "/logout") viewer = "";
  if (["/login", "/change-password", "/profile/password", "/logout"].includes(path)) channel?.postMessage("changed");
  return data as T;
}
