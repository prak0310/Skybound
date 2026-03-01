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

  const locText = bestLoc?.text || "—";
  const locConf = bestLoc ? fmtPct(bestLoc.confidence) : "—";

  const headerPills = useMemo(
    () => (
      <div className="row" style={{ marginBottom: 8 }}>
        <span className="pill">
          <span className="muted">Incident</span>
          <span className="mono">{incidentId ? incidentId.slice(0, 8) : "—"}</span>
        </span>
        <span className="pill">
          <span className="muted">Type</span>
          <span className="mono">{incidentType}</span>
        </span>
        <span className="pill">
          <span className="muted">Priority</span>
          <span className="mono">{priority}</span>
        </span>
        <span className="pill">
          <span className="muted">Stream</span>
          <span className="mono">{wsStatus}</span>
        </span>
      </div>
    ),
    [incidentId, incidentType, priority, wsStatus],
  );

  return (
    <div className="card">
      <h3>Incident Card</h3>
      {headerPills}
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <div className="muted" style={{ fontSize: 12 }}>
            Location (best candidate)
          </div>
          <div style={{ fontSize: 14 }}>{locText}</div>
        </div>
        <div style={{ textAlign: "right" }}>
          <div className="muted" style={{ fontSize: 12 }}>
            Confidence
          </div>
          <div className="mono">{locConf}</div>
        </div>
      </div>
    </div>
  );
}

