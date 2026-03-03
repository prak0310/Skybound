import { useMemo } from "react";
import { useAppStore } from "../api/store";

function fmtPct(x?: number) {
  if (x === undefined || Number.isNaN(x)) return "—";
  return `${Math.round(x * 100)}%`;
}

export default function IncidentCard() {
  const incidentId = useAppStore((s) => s.incidentId);
  const extraction = useAppStore((s) => s.extraction);
  const wsStatus = useAppStore((s) => s.wsStatus);

  const bestLoc = extraction?.location_candidates?.[0];
  const incidentType = extraction?.incident_type ?? "OTHER";
  const priority = extraction?.priority ?? "P3";
  const victims = (extraction?.victims as Record<string, unknown> | undefined) || {};
  const injuries = (victims.injuries as string | undefined) || (victims.condition as string | undefined) || "Unknown";

  const locText = bestLoc?.text || "—";
  const locConf = bestLoc ? fmtPct(bestLoc.confidence) : "—";
  const priorityClass = priority.toLowerCase();

  const headerPills = useMemo(
    () => (
      <div className="row" style={{ marginBottom: 8 }}>
        <span className="pill">
          <span className="muted">Incident</span>
          <span className="mono">{incidentId ? incidentId.slice(0, 8) : "—"}</span>
        </span>
        <span className="pill">
          <span className="muted">Stream</span>
          <span className="mono">{wsStatus}</span>
        </span>
      </div>
    ),
    [incidentId, wsStatus],
  );

  return (
    <div className={`card incident-card priority-${priorityClass}`}>
      <h3>Incident Card</h3>
      {headerPills}
      <div className="incident-hero">
        <span className={`incident-priority priority-${priorityClass}`}>{priority}</span>
        <div className="incident-type">{incidentType.replaceAll("_", " ")}</div>
      </div>
      <div className="incident-critical-grid">
        <div className="incident-critical-item">
          <div className="incident-critical-label">Location</div>
          <div className="incident-critical-value">{locText}</div>
          <div className="incident-critical-meta mono">Confidence {locConf}</div>
        </div>
        <div className="incident-critical-item">
          <div className="incident-critical-label">Injuries</div>
          <div className="incident-critical-value">{injuries}</div>
          <div className="incident-critical-meta mono">Priority {priority}</div>
        </div>
      </div>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <span className={`pill incident-priority-pill priority-${priorityClass}`}>
          {priority === "P1" ? "Critical Response" : priority === "P2" ? "Urgent Response" : "Standard Response"}
        </span>
      </div>
    </div>
  );
}
