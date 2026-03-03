import { create } from "zustand";
import type {
  CCTVNearbyCamera,
  IncidentRow,
  IncidentUpdate,
  Scenario,
  LiveAnalysis,
  TranscriptSegment,
} from "../types/types";
import { apiJson } from "./client";

type AuditItem = NonNullable<IncidentUpdate["audit_event"]>;
type WsStatus = "disconnected" | "connecting" | "connected";
type TranscriptPostprocessItem = {
  id: number;
  speaker_role: "victim" | "dispatcher";
  persona: string;
  cleaned_text: string;
  confidence: number;
};
type TranscriptPostprocessResponse = {
  context_summary: string;
  items: TranscriptPostprocessItem[];
};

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

  transcript: TranscriptSegment[];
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
  requestVerification: () => Promise<void>;
  addNote: (text: string) => Promise<void>;
};

function transcriptionWsUrl(): string {
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.host}/ws/transcription`;
}

type MicRuntime = {
  stream: MediaStream;
  audioContext: AudioContext;
  sourceNode: MediaStreamAudioSourceNode;
  processorNode: ScriptProcessorNode;
  sinkNode: GainNode;
};

let micRuntime: MicRuntime | undefined;
let liveAnalyzeDebounceId: number | undefined;

function float32ToBase64PCM(chunk: Float32Array): string {
  const pcm = new Int16Array(chunk.length);
  for (let i = 0; i < chunk.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, chunk[i] ?? 0));
    pcm[i] = sample < 0 ? sample * 32768 : sample * 32767;
  }
  const bytes = new Uint8Array(pcm.buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i] ?? 0);
  }
  return btoa(binary);
}

async function startMicCapture(ws: WebSocket): Promise<void> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
    video: false,
  });
  const audioContext = new AudioContext({ sampleRate: 24_000 });
  const sourceNode = audioContext.createMediaStreamSource(stream);
  const processorNode = audioContext.createScriptProcessor(2048, 1, 1);
  const sinkNode = audioContext.createGain();
  sinkNode.gain.value = 0;

  processorNode.onaudioprocess = (event) => {
    if (ws.readyState !== WebSocket.OPEN) return;
    const input = event.inputBuffer.getChannelData(0);
    if (!input || input.length === 0) return;
    ws.send(
      JSON.stringify({
        type: "audio_chunk",
        audio: float32ToBase64PCM(input),
      }),
    );
  };

  sourceNode.connect(processorNode);
  processorNode.connect(sinkNode);
  sinkNode.connect(audioContext.destination);

  micRuntime = {
    stream,
    audioContext,
    sourceNode,
    processorNode,
    sinkNode,
  };
}

async function stopMicCapture(): Promise<void> {
  if (!micRuntime) return;
  micRuntime.processorNode.onaudioprocess = null;
  micRuntime.sourceNode.disconnect();
  micRuntime.processorNode.disconnect();
  micRuntime.sinkNode.disconnect();
  micRuntime.stream.getTracks().forEach((track) => track.stop());
  await micRuntime.audioContext.close().catch(() => undefined);
  micRuntime = undefined;
}

function clearLiveAnalyzeDebounce(): void {
  if (liveAnalyzeDebounceId !== undefined) {
    window.clearTimeout(liveAnalyzeDebounceId);
    liveAnalyzeDebounceId = undefined;
  }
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
    clearLiveAnalyzeDebounce();
    // Reset backend live-call AI state for a fresh incident.
    try {
      await apiJson("/api/live/reset", { method: "POST" });
    } catch {
      // Ignore reset failures; live analysis will still work but may reuse old state.
    }

    let incidentId: string | undefined;
    try {
      const res = await apiJson<{ incident_id: string }>("/api/live/start", { method: "POST" });
      incidentId = res.incident_id;
    } catch {
      incidentId = undefined;
    }

    set({
      wsStatus: "connecting",
      transcriptionStartedAt: undefined,
      incidentId,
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

    const ws = new WebSocket(transcriptionWsUrl());
    let analyzeInFlight = false;
    let pendingAnalyze: { transcriptFull: string; lastSegmentText: string } | null = null;

    const applyLiveAnalysis = (res: LiveAnalysis) => {
      set((s) => ({
        extraction: res.extraction ?? s.extraction,
        dispatchRec: res.dispatch_recommendation ?? s.dispatchRec,
        authenticity: res.authenticity ?? s.authenticity,
        questions: res.questions ?? s.questions,
        cctv: res.cctv
          ? {
              triggered: res.cctv.triggered,
              timeWindow: res.cctv.time_window,
              nearby: res.cctv.nearby_cameras ?? [],
              selectedCameraId: s.cctv.selectedCameraId,
            }
          : s.cctv,
        corroboration: res.corroboration
          ? { score: res.corroboration.score, signals: res.corroboration.signals }
          : s.corroboration,
      }));
    };

    const runAnalyze = async (transcriptFull: string, lastSegmentText: string) => {
      const full = transcriptFull.trim();
      if (!full) return;
      if (analyzeInFlight) {
        pendingAnalyze = { transcriptFull: full, lastSegmentText };
        return;
      }
      analyzeInFlight = true;
      try {
        const res = await apiJson<LiveAnalysis>("/api/live/analyze", {
          method: "POST",
          body: JSON.stringify({
            transcript_full: full,
            last_segment_text: lastSegmentText,
          }),
        });
        applyLiveAnalysis(res);
      } catch (err) {
        set((s) => ({
          audit: [
            ...s.audit,
            {
              timestamp: new Date().toISOString(),
              actor: "SYSTEM",
              event_type: "AI_ERROR",
              details: { error: String(err) },
            },
          ],
        }));
      } finally {
        analyzeInFlight = false;
        const next = pendingAnalyze;
        pendingAnalyze = null;
        if (next) {
          void runAnalyze(next.transcriptFull, next.lastSegmentText);
        }
      }
    };

    const scheduleAnalyze = (transcriptFull: string, lastSegmentText: string, debounceMs: number) => {
      clearLiveAnalyzeDebounce();
      liveAnalyzeDebounceId = window.setTimeout(() => {
        liveAnalyzeDebounceId = undefined;
        void runAnalyze(transcriptFull, lastSegmentText);
      }, debounceMs);
    };

    ws.onopen = () => {
      set({ wsStatus: "connected", transcriptionStartedAt: new Date().toISOString(), incidentId });
      ws.send(JSON.stringify({ type: "start" }));
      void startMicCapture(ws).catch(async (err) => {
        await stopMicCapture();
        set({
          wsStatus: "disconnected",
          ws: undefined,
          audit: [
            ...get().audit,
            {
              timestamp: new Date().toISOString(),
              actor: "SYSTEM",
              event_type: "MIC_ERROR",
              details: { error: String(err) },
            },
          ],
        });
        if (ws.readyState === WebSocket.OPEN) ws.close();
      });
    };
    ws.onclose = () => {
      clearLiveAnalyzeDebounce();
      void stopMicCapture();
      set({ wsStatus: "disconnected", ws: undefined, liveTranscript: "", transcriptionStartedAt: undefined });
    };
    ws.onerror = () => {
      clearLiveAnalyzeDebounce();
      void stopMicCapture();
      set({ wsStatus: "disconnected", ws: undefined, liveTranscript: "", transcriptionStartedAt: undefined });
    };
    ws.onmessage = (ev) => {
      let msg: Record<string, unknown>;
      try {
        msg = JSON.parse(ev.data) as Record<string, unknown>;
      } catch {
        return;
      }
      const type = String(msg.type ?? "");
      if (type === "transcription_delta") {
        const text = typeof msg.text === "string" ? msg.text : "";
        set({ liveTranscript: text });

        if (text.trim().length >= 12) {
          const finalized = get().transcript.map((seg) => seg.text).join("\n").trim();
          const transcriptFull = [finalized, text.trim()].filter(Boolean).join("\n").trim();
          if (transcriptFull) {
            // Debounced partial analysis so location updates as caller speaks.
            scheduleAnalyze(transcriptFull, text.trim(), 1200);
          }
        }
        return;
      }
      if (type === "transcription_completed") {
        const transcriptText = typeof msg.transcript === "string" ? msg.transcript.trim() : "";
        if (!transcriptText) return;
        const t_offset_sec = Number.isFinite(Number(msg.t_offset_sec)) ? Number(msg.t_offset_sec) : 0;
        const ts_iso = new Date().toISOString();

        // Build the updated transcript array including this segment.
        const current = get().transcript;
        const nextTranscript = [...current, { t_offset_sec, text: transcriptText, ts_iso }];

        set({
          transcript: nextTranscript,
          liveTranscript: "",
        });

        const transcriptFull = nextTranscript
          .map((seg) => seg.text)
          .join("\n")
          .trim();
        if (transcriptFull) {
          clearLiveAnalyzeDebounce();
          void runAnalyze(transcriptFull, transcriptText);
        }
        return;
      }
      if (type === "error") {
        const message = typeof msg.message === "string" ? msg.message : "Unknown transcription error";
        set((s) => ({
          audit: [
            ...s.audit,
            {
              timestamp: new Date().toISOString(),
              actor: "SYSTEM",
              event_type: "TRANSCRIPTION_ERROR",
              details: { message },
            },
          ],
        }));
      }
    };
    set({ ws });
  },

  stop: async () => {
    clearLiveAnalyzeDebounce();
    const ws = get().ws;
    if (ws && ws.readyState === WebSocket.OPEN) {
      try {
        ws.send(JSON.stringify({ type: "stop" }));
      } catch {
        // Ignore send failures while shutting down.
      }
      ws.close();
    }
    await stopMicCapture();
    try {
      await apiJson("/api/live/stop", { method: "POST" });
    } catch {
      // Ignore stop failures; incident is already persisted.
    }
    set({ wsStatus: "disconnected", ws: undefined, liveTranscript: "", transcriptionStartedAt: undefined });

    const transcript = get().transcript;
    if (transcript.length === 0) return;

    try {
      const cleaned = await apiJson<TranscriptPostprocessResponse>("/api/live/postprocess-transcript", {
        method: "POST",
        body: JSON.stringify({ conversation: transcript }),
      });
      if (!Array.isArray(cleaned.items) || cleaned.items.length === 0) return;

      const byId = new Map(cleaned.items.map((item) => [item.id, item]));
      const nextTranscript = transcript.map((seg, idx) => {
        const row = byId.get(idx + 1);
        if (!row) return seg;
        return {
          ...seg,
          text: typeof row.cleaned_text === "string" && row.cleaned_text.trim() ? row.cleaned_text.trim() : seg.text,
          speaker_role: row.speaker_role,
          persona: row.persona,
          confidence: Number.isFinite(row.confidence) ? row.confidence : undefined,
        };
      });
      set({ transcript: nextTranscript });
    } catch (err) {
      set((s) => ({
        audit: [
          ...s.audit,
          {
            timestamp: new Date().toISOString(),
            actor: "SYSTEM",
            event_type: "POSTPROCESS_ERROR",
            details: { error: String(err) },
          },
        ],
      }));
    }
  },

  sendControl: (_msg) => {
    // Simulator-only; no-op for mic-based live mode.
  },

  pinCamera: (cameraId) => {
    set((s) => ({ cctv: { ...s.cctv, selectedCameraId: cameraId } }));
  },

  injectSegment: (text) => {
    // Simulator-only; no-op for mic-based live mode.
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

  requestVerification: async () => {
    const incidentId = get().incidentId;
    if (!incidentId) return;
    try {
      await apiJson(`/api/incidents/${encodeURIComponent(incidentId)}/verification`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      set((s) => ({
        audit: [
          ...s.audit,
          {
            timestamp: new Date().toISOString(),
            actor: "DISPATCHER",
            event_type: "REQUEST_VERIFICATION",
            details: {},
          },
        ],
      }));
    } catch (err) {
      set((s) => ({
        audit: [
          ...s.audit,
          {
            timestamp: new Date().toISOString(),
            actor: "SYSTEM",
            event_type: "ACTION_ERROR",
            details: { action: "REQUEST_VERIFICATION", error: String(err) },
          },
        ],
      }));
    }
  },

  addNote: async (text: string) => {
    const incidentId = get().incidentId;
    if (!incidentId) return;
    const trimmed = text.trim();
    if (!trimmed) return;
    try {
      await apiJson(`/api/incidents/${encodeURIComponent(incidentId)}/note`, {
        method: "POST",
        body: JSON.stringify({ text: trimmed }),
      });
      set((s) => ({
        audit: [
          ...s.audit,
          {
            timestamp: new Date().toISOString(),
            actor: "DISPATCHER",
            event_type: "NOTE",
            details: { text: trimmed },
          },
        ],
      }));
    } catch (err) {
      set((s) => ({
        audit: [
          ...s.audit,
          {
            timestamp: new Date().toISOString(),
            actor: "SYSTEM",
            event_type: "ACTION_ERROR",
            details: { action: "NOTE", error: String(err) },
          },
        ],
      }));
    }
  },
}));
