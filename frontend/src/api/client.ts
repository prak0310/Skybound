import type { Scenario, SimStartResponse } from "../types/types";

export async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`${res.status} ${res.statusText}: ${text}`);
  }
  return (await res.json()) as T;
}

export async function startScenario(args: {
  scenario: Scenario;
  sensor_feed_available: boolean;
  cctv_available: boolean;
}): Promise<SimStartResponse> {
  return apiJson<SimStartResponse>("/api/simulate/start", {
    method: "POST",
    body: JSON.stringify(args),
  });
}

export async function stopScenario(callSessionId: string): Promise<{ ok: boolean }> {
  return apiJson<{ ok: boolean }>(`/api/simulate/stop/${encodeURIComponent(callSessionId)}`, {
    method: "POST",
  });
}

