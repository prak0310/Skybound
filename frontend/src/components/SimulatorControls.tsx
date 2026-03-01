import { useMemo, useState } from "react";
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

  const canInject = wsStatus === "connected";
  const statusPill = useMemo(() => {
    if (wsStatus === "connected") return "Live";
    if (wsStatus === "connecting") return "Connecting…";
    return "Idle";
  }, [wsStatus]);

  return (
    <div className="card">
      <h3>Simulator</h3>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div className="row">
          <span className="pill">
            <span className="muted">Status</span>
            <span className="mono">{statusPill}</span>
          </span>
          <select
            className="btn"
            value={scenario}
            onChange={(e) => setScenario(e.target.value as Scenario)}
            disabled={wsStatus !== "disconnected"}
          >
            <option value="REAL">REAL (consistent + corroborated)</option>
            <option value="PRANK">PRANK (inconsistent + history)</option>
            <option value="SPOOF">SPOOF (metadata/audio anomalies)</option>
          </select>
          <label className="pill" style={{ cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={sensorFeed}
              onChange={(e) => setSensorFeed(e.target.checked)}
              disabled={wsStatus !== "disconnected"}
            />
            <span>Sensor feed</span>
          </label>
          <label className="pill" style={{ cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={cctvAvail}
              onChange={(e) => setCctvAvail(e.target.checked)}
              disabled={wsStatus !== "disconnected"}
            />
            <span>CCTV</span>
          </label>
        </div>
        <div className="row">
          <button className="btn primary" onClick={() => start()} disabled={wsStatus !== "disconnected"}>
            Start Scenario
          </button>
          <button className="btn danger" onClick={() => stop()} disabled={wsStatus === "disconnected"}>
            Stop
          </button>
        </div>
      </div>

      <div className="row" style={{ marginTop: 10 }}>
        <input
          className="btn"
          style={{ flex: 1, minWidth: 260 }}
          placeholder="Inject transcript segment (e.g., 'Suspect now heading towards taxi stand')"
          value={injectText}
          onChange={(e) => setInjectText(e.target.value)}
          disabled={!canInject}
        />
        <button
          className="btn"
          disabled={!canInject || injectText.trim().length === 0}
          onClick={() => {
            injectSegment(injectText.trim());
            setInjectText("");
          }}
        >
          Inject
        </button>
      </div>
    </div>
  );
}

