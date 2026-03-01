import { create } from "zustand";
import type { CCTVNearbyCamera, IncidentRow, IncidentUpdate, Scenario } from "../types/types";
import { apiJson, startScenario, stopScenario } from "./client";

type AuditItem = NonNullable<IncidentUpdate["audit_event"]>;

type State = {
  scenario: Scenario;
  sensor_feed_available: boolean;
  cctv_available: boolean;
  setScenario: (s: Scenario) => void;
  setSensorFeedAvailable: (v: boolean) => void;
  setCctvAvailable: (v: boolean) => void;

  incidentId?: string;
  callSessionId?: string;
  wsStatus: "disconnected" | "connecting" | "connected";

  transcript: Array<{ t_offset_sec: number; text: string }>;
  extraction?: NonNullable<IncidentUpdate["extraction"]>;
  dispatchRec?: NonNullable<IncidentUpdate["dispatch_recommendation"]>;
  authenticity?: NonNullable<IncidentUpdate["authenticity"]>;
  questions: string[];

  cctv: {
    triggered: boolean;
    timeWindow?: { start: string; end: string };
    nearby: CCTVNearbyCamera[];
    selectedCameraId?: string;
  };

  corroboration: {
    score: number;
    signals: NonNullable<IncidentUpdate["corroboration"]>["signals"];
  };

  audit: AuditItem[];

  ws?: WebSocket;

  start: () => Promise<void>;
  stop: () => Promise<void>;
  sendControl: (msg: Record<string, unknown>) => void;
  pinCamera: (cameraId: string) => void;
  injectSegment: (text: string) => void;

  dispatchAction: (action: string, payload?: Record<string, unknown>) => Promise<void>;
  fetchIncidents: () => Promise<IncidentRow[]>;
};

function wsUrl(callSessionId: string): string {
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.host}/ws/call/${encodeURIComponent(callSessionId)}`;
}

export const useAppStore = create<State>((set, get) => ({
  scenario: "REAL",
  sensor_feed_available: true,
  cctv_available: true,
  setScenario: (s) => set({ scenario: s }),
  setSensorFeedAvailable: (v) => set({ sensor_feed_available: v }),
  setCctvAvailable: (v) => set({ cctv_available: v }),

  wsStatus: "disconnected",
  transcript: [],
  questions: [],
  cctv: { triggered: false, nearby: [] },
  corroboration: { score: 0, signals: [] },
  audit: [],

  start: async () => {
    const { scenario, sensor_feed_available, cctv_available } = get();
    set({
      wsStatus: "connecting",
      transcript: [],
      extraction: undefined,
      dispatchRec: undefined,
      authenticity: undefined,
      questions: [],
      cctv: { triggered: false, nearby: [] },
      corroboration: { score: 0, signals: [] },
      audit: [],
    });

    const res = await startScenario({ scenario, sensor_feed_available, cctv_available });
    set({ incidentId: res.incident_id, callSessionId: res.call_session_id });

    const ws = new WebSocket(wsUrl(res.call_session_id));
    ws.onopen = () => set({ wsStatus: "connected" });
    ws.onclose = () => set({ wsStatus: "disconnected", ws: undefined });
    ws.onerror = () => set({ wsStatus: "disconnected", ws: undefined });
    ws.onmessage = (ev) => {
      let msg: IncidentUpdate;
      try {
        msg = JSON.parse(ev.data) as IncidentUpdate;
      } catch {
        return;
      }
      if (msg.type !== "incident_update") return;
      set((s) => {
        const transcript = msg.transcript_segment ? [...s.transcript, msg.transcript_segment] : s.transcript;
        const audit = msg.audit_event ? [...s.audit, msg.audit_event] : s.audit;
        const cctv = msg.cctv
          ? {
              triggered: msg.cctv.triggered,
              timeWindow: msg.cctv.time_window,
              nearby: msg.cctv.nearby_cameras || [],
              selectedCameraId: s.cctv.selectedCameraId,
            }
          : s.cctv;
        const corroboration = msg.corroboration
          ? { score: msg.corroboration.score, signals: msg.corroboration.signals }
          : s.corroboration;
        return {
          transcript,
          extraction: msg.extraction ?? s.extraction,
          dispatchRec: msg.dispatch_recommendation ?? s.dispatchRec,
          authenticity: msg.authenticity ?? s.authenticity,
          questions: msg.questions ?? s.questions,
          cctv,
          corroboration,
          audit,
        };
      });
    };
    set({ ws });
  },

  stop: async () => {
    const callSessionId = get().callSessionId;
    const ws = get().ws;
    if (ws && ws.readyState === WebSocket.OPEN) ws.close();
    set({ wsStatus: "disconnected", ws: undefined });
    if (callSessionId) await stopScenario(callSessionId).catch(() => undefined);
  },

  sendControl: (msg) => {
    const ws = get().ws;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify(msg));
  },

  pinCamera: (cameraId) => {
    set((s) => ({ cctv: { ...s.cctv, selectedCameraId: cameraId } }));
    get().sendControl({ type: "pin_camera", camera_id: cameraId });
  },

  injectSegment: (text) => {
    get().sendControl({ type: "inject_segment", text });
  },

  dispatchAction: async (action, payload) => {
    const incidentId = get().incidentId;
    if (!incidentId) return;
    try {
      await apiJson(`/api/incidents/${encodeURIComponent(incidentId)}/action`, {
        method: "POST",
        body: JSON.stringify({ action, payload: payload || {} }),
      });
      set((s) => ({
        audit: [
          ...s.audit,
          {
            timestamp: new Date().toISOString(),
            actor: "DISPATCHER",
            event_type: `ACTION_${action}`,
            details: payload || {},
          },
        ],
      }));
    } catch (err) {
      console.error("Dispatch action failed:", err);
      set((s) => ({
        audit: [
          ...s.audit,
          {
            timestamp: new Date().toISOString(),
            actor: "SYSTEM",
            event_type: "ACTION_ERROR",
            details: { action, error: String(err) },
          },
        ],
      }));
    }
  },

  fetchIncidents: async () => {
    return apiJson<IncidentRow[]>("/api/incidents");
  },
}));

