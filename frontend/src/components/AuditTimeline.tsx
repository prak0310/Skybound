import { useAppStore } from "../api/store";

function fmtTime(s: string) {
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleTimeString();
}

export default function AuditTimeline() {
  const audit = useAppStore((s) => s.audit);
  return (
    <div className="card">
      <h3>Timeline / Audit Log</h3>
      {audit.length === 0 ? (
        <div className="muted">Every AI update and dispatcher action is logged here.</div>
      ) : (
        <div className="audit">
          {audit.slice(-80).map((a, i) => (
            <div key={i} className="item">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <span className="pill">
                  <span className="mono">{a.actor}</span>
                </span>
                <span className="muted mono" style={{ fontSize: 12 }}>
                  {fmtTime(a.timestamp)}
                </span>
              </div>
              <div style={{ marginTop: 6 }}>
                <span className="mono">{a.event_type}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

