import { create } from "zustand";
import type { CCTVNearbyCamera, IncidentRow, IncidentUpdate, Scenario } from "../types/types";
import { apiJson, startScenario, stopScenario } from "./client";

type AuditItem = NonNullable<IncidentUpdate["audit_event"]>;
type WsStatus = "disconnected" | "connecting" | "connected";

type State = {
  scenario: Scenario;
  sensor_feed_available: boolean;
  cctv_available: boolean;
  setScenario: (s: Scenario) => void;
  setSensorFeedAvailable: (v: boolean) => void;
  setCctvAvailable: (v: boolean) => void;

  incidentId?: string;
  callSessionId?: string;
  wsStatus: WsStatus;
  transcriptionStartedAt?: string;

  transcript: Array<{ t_offset_sec: number; text: string; ts_iso: string }>;
  liveTranscript: string;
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

function callWsUrl(callSessionId: string): string {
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
  transcriptionStartedAt: undefined,
  transcript: [],
  liveTranscript: "",
  questions: [],
  cctv: { triggered: false, nearby: [] },
  corroboration: { score: 0, signals: [] },
  audit: [],

  start: async () => {
    const { scenario, sensor_feed_available, cctv_available, wsStatus } = get();
    if (wsStatus !== "disconnected") return;

    set({
      wsStatus: "connecting",
      transcriptionStartedAt: undefined,
      incidentId: undefined,
      callSessionId: undefined,
      transcript: [],
      liveTranscript: "",
      extraction: undefined,
      dispatchRec: undefined,
      authenticity: undefined,
      questions: [],
      cctv: { triggered: false, nearby: [] },
      corroboration: { score: 0, signals: [] },
      audit: [],
    });

    try {
      const resp = await startScenario({
        scenario,
        sensor_feed_available,
        cctv_available,
      });

      const { incident_id, call_session_id, started_at } = resp;
      const ws = new WebSocket(callWsUrl(call_session_id));

      ws.onopen = () => {
        set({
          wsStatus: "connected",
          transcriptionStartedAt: started_at,
          incidentId: incident_id,
          callSessionId: call_session_id,
        });
      };

      ws.onclose = () => {
        set({ wsStatus: "disconnected", ws: undefined });
      };

      ws.onerror = () => {
        set({ wsStatus: "disconnected", ws: undefined });
      };

      ws.onmessage = (ev) => {
        let msg: IncidentUpdate;
        try {
          msg = JSON.parse(ev.data) as IncidentUpdate;
        } catch {
          return;
        }
        if (msg.type !== "incident_update") return;

        set((s) => {
          const nextTranscript =
            msg.transcript_segment && msg.transcript_segment.text
              ? [
                  ...s.transcript,
                  {
                    t_offset_sec: msg.transcript_segment.t_offset_sec ?? 0,
                    text: msg.transcript_segment.text,
                    ts_iso: msg.now,
                  },
                ]
              : s.transcript;

          const nextCctv = msg.cctv
            ? {
                triggered: msg.cctv.triggered,
                timeWindow: msg.cctv.time_window,
                nearby: msg.cctv.nearby_cameras ?? [],
                selectedCameraId: s.cctv.selectedCameraId,
              }
            : s.cctv;

          const nextCorroboration = msg.corroboration
            ? { score: msg.corroboration.score, signals: msg.corroboration.signals }
            : s.corroboration;

          const nextAudit = msg.audit_event ? [...s.audit, msg.audit_event] : s.audit;

          return {
            incidentId: msg.incident_id,
            transcript: nextTranscript,
            extraction: msg.extraction ?? s.extraction,
            dispatchRec: msg.dispatch_recommendation ?? s.dispatchRec,
            authenticity: msg.authenticity ?? s.authenticity,
            questions: msg.questions ?? s.questions,
            cctv: nextCctv,
            corroboration: nextCorroboration,
            audit: nextAudit,
          };
        });
      };

      set({ ws, incidentId: incident_id, callSessionId: call_session_id });
    } catch (err) {
      console.error("Failed to start scenario:", err);
      set((s) => ({
        wsStatus: "disconnected",
        audit: [
          ...s.audit,
          {
            timestamp: new Date().toISOString(),
            actor: "SYSTEM",
            event_type: "SCENARIO_ERROR",
            details: { error: String(err) },
          },
        ],
      }));
    }
  },

  stop: async () => {
    const { ws, callSessionId } = get();

    if (callSessionId) {
      try {
        await stopScenario(callSessionId);
      } catch (err) {
        console.error("Failed to stop scenario:", err);
        set((s) => ({
          audit: [
            ...s.audit,
            {
              timestamp: new Date().toISOString(),
              actor: "SYSTEM",
              event_type: "SCENARIO_ERROR",
              details: { error: String(err) },
            },
          ],
        }));
      }
    }

    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.close();
    }

    set({
      wsStatus: "disconnected",
      ws: undefined,
      liveTranscript: "",
      transcriptionStartedAt: undefined,
      callSessionId: undefined,
    });
  },

  sendControl: (msg) => {
    if (!get().callSessionId) return;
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
