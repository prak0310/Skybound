import { useEffect, useMemo, useState } from "react";
import { useAppStore } from "../api/store";

export default function SimulatorControls() {
  const start = useAppStore((s) => s.start);
  const stop = useAppStore((s) => s.stop);
  const wsStatus = useAppStore((s) => s.wsStatus);
  const transcriptionStartedAt = useAppStore((s) => s.transcriptionStartedAt);
  const [clockNow, setClockNow] = useState(() => new Date());

  const isTranscriptionActive = wsStatus !== "disconnected";
  const statusPill = useMemo(() => {
    if (wsStatus === "connected") return "Live";
    if (wsStatus === "connecting") return "Connecting…";
    return "Idle";
  }, [wsStatus]);
  const formattedClock = useMemo(() => {
    const hours = String(clockNow.getHours()).padStart(2, "0");
    const minutes = String(clockNow.getMinutes()).padStart(2, "0");
    const seconds = String(clockNow.getSeconds()).padStart(2, "0");
    return `${hours}:${minutes}:${seconds}`;
  }, [clockNow]);
  const formattedDuration = useMemo(() => {
    if (!transcriptionStartedAt) return "00:00";
    const started = new Date(transcriptionStartedAt).getTime();
    const now = clockNow.getTime();
    const totalSec = Math.max(0, Math.floor((now - started) / 1000));
    const mins = String(Math.floor(totalSec / 60)).padStart(2, "0");
    const secs = String(totalSec % 60).padStart(2, "0");
    return `${mins}:${secs}`;
  }, [clockNow, transcriptionStartedAt]);

  useEffect(() => {
    const timerId = window.setInterval(() => {
      setClockNow(new Date());
    }, 1000);

    return () => window.clearInterval(timerId);
  }, []);

  return (
    <div className="card simulator-card">
      <h3>Realtime Transcription</h3>
      <div className="row simulator-main-row">
        <div className="row simulator-meta">
          <span className={`pill status-pill status-${wsStatus}`}>
            <span className="muted">Status</span>
            <span className="mono">{statusPill}</span>
          </span>
          <span className={`pill scenario-timer ${isTranscriptionActive ? "live" : "idle"}`}>
            <span className="muted">Time</span>
            <span className="mono">{formattedClock}</span>
          </span>
        </div>
        <div className="row simulator-actions">
          <button
            type="button"
            className="btn primary start-btn"
            onClick={() => start()}
            disabled={wsStatus !== "disconnected"}
            title={wsStatus !== "disconnected" ? "Stop current transcription first" : "Start live transcription"}
          >
            ACCEPT CALL
          </button>
          <button
            type="button"
            className="btn danger stop-btn"
            onClick={() => stop()}
            disabled={wsStatus === "disconnected"}
            title={wsStatus === "disconnected" ? "No active transcription" : "Stop live transcription"}
          >
            END CALL
          </button>
          <span className={`pill scenario-timer ${isTranscriptionActive ? "live" : "idle"}`}>
            <span className="muted">Duration</span>
            <span className="mono">{formattedDuration}</span>
          </span>
        </div>
      </div>
    </div>
  );
}
