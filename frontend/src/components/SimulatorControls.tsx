import { useEffect, useMemo, useState } from "react";
import { useAppStore } from "../api/store";
import type { Scenario } from "../types/types";

export default function SimulatorControls() {
  const scenario = useAppStore((s) => s.scenario);
  const setScenario = useAppStore((s) => s.setScenario);
  const sensorFeed = useAppStore((s) => s.sensor_feed_available);
  const setSensorFeed = useAppStore((s) => s.setSensorFeedAvailable);
  const cctvAvail = useAppStore((s) => s.cctv_available);
  const setCctvAvail = useAppStore((s) => s.setCctvAvailable);
  const start = useAppStore((s) => s.start);
  const stop = useAppStore((s) => s.stop);
  const wsStatus = useAppStore((s) => s.wsStatus);
  const injectSegment = useAppStore((s) => s.injectSegment);

  const [injectText, setInjectText] = useState("");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  const canInject = wsStatus === "connected";
  const isScenarioActive = wsStatus !== "disconnected";
  const statusPill = useMemo(() => {
    if (wsStatus === "connected") return "Live";
    if (wsStatus === "connecting") return "Connecting…";
    return "Idle";
  }, [wsStatus]);
  const formattedElapsed = useMemo(() => {
    const minutes = Math.floor(elapsedSeconds / 60);
    const seconds = elapsedSeconds % 60;
    return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  }, [elapsedSeconds]);

  useEffect(() => {
    if (!isScenarioActive) {
      setElapsedSeconds(0);
      return;
    }

    const timerId = window.setInterval(() => {
      setElapsedSeconds((value) => value + 1);
    }, 1000);

    return () => window.clearInterval(timerId);
  }, [isScenarioActive]);

  return (
    <div className="card simulator-card">
      <h3>Simulator</h3>
      <div className="row simulator-row">
        <div className="row simulator-options">
          <span className={`pill status-pill status-${wsStatus}`}>
            <span className="muted">Status</span>
            <span className="mono">{statusPill}</span>
          </span>
          <select
            className="btn select-scenario"
            value={scenario}
            onChange={(e) => setScenario(e.target.value as Scenario)}
            disabled={wsStatus !== "disconnected"}
            title={wsStatus !== "disconnected" ? "Stop scenario to change" : undefined}
          >
            <option value="REAL">REAL (consistent + corroborated)</option>
            <option value="PRANK">PRANK (inconsistent + history)</option>
            <option value="SPOOF">SPOOF (metadata/audio anomalies)</option>
          </select>
          <label className="pill checkbox-pill" style={{ cursor: wsStatus === "disconnected" ? "pointer" : "not-allowed" }}>
            <input
              type="checkbox"
              checked={sensorFeed}
              onChange={(e) => setSensorFeed(e.target.checked)}
              disabled={wsStatus !== "disconnected"}
            />
            <span>Sensor feed</span>
          </label>
          <label className="pill checkbox-pill" style={{ cursor: wsStatus === "disconnected" ? "pointer" : "not-allowed" }}>
            <input
              type="checkbox"
              checked={cctvAvail}
              onChange={(e) => setCctvAvail(e.target.checked)}
              disabled={wsStatus !== "disconnected"}
            />
            <span>CCTV</span>
          </label>
        </div>
        <div className="row simulator-actions">
          <button
            type="button"
            className="btn primary start-btn"
            onClick={() => start()}
            disabled={wsStatus !== "disconnected"}
            title={wsStatus !== "disconnected" ? "Stop current scenario first" : "Start a simulated call"}
          >
            Start Scenario
          </button>
          <button
            type="button"
            className="btn danger stop-btn"
            onClick={() => stop()}
            disabled={wsStatus === "disconnected"}
            title={wsStatus === "disconnected" ? "No active scenario" : "End the current call"}
          >
            Stop
          </button>
          <span className={`pill scenario-timer ${isScenarioActive ? "live" : "idle"}`}>
            <span className="muted">Timer</span>
            <span className="mono">{formattedElapsed}</span>
          </span>
        </div>
      </div>

      <div className="row inject-row">
        <input
          className="btn inject-input"
          style={{ flex: 1, minWidth: 260 }}
          placeholder="Inject transcript segment (e.g., 'Suspect now heading towards taxi stand')"
          value={injectText}
          onChange={(e) => setInjectText(e.target.value)}
          disabled={!canInject}
          onKeyDown={(e) => e.key === "Enter" && canInject && injectText.trim() && (injectSegment(injectText.trim()), setInjectText(""))}
        />
        <button
          type="button"
          className="btn"
          disabled={!canInject || injectText.trim().length === 0}
          onClick={() => {
            injectSegment(injectText.trim());
            setInjectText("");
          }}
          title={!canInject ? "Start a scenario to inject text" : undefined}
        >
          Inject
        </button>
      </div>
    </div>
  );
}

