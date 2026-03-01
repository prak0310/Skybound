import { useAppStore } from "../api/store";

export default function SafetyCard() {
  const extraction = useAppStore((s) => s.extraction);
  const weapons = extraction?.weapons_mentioned ? "Yes" : "No";
  const hazards = extraction?.safety_hazards || [];
  const victims = (extraction?.victims as Record<string, unknown> | undefined) || {};
  const injuries = (victims.injuries as string | undefined) || "—";

  return (
    <div className="card">
      <h3>Safety Card</h3>
      <div className="row" style={{ marginBottom: 8 }}>
        <span className="pill">
          <span className="muted">Weapons mentioned</span>
          <span className="mono">{weapons}</span>
        </span>
        <span className="pill">
          <span className="muted">Injuries</span>
          <span className="mono">{injuries}</span>
        </span>
      </div>
      <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
        Hazards
      </div>
      {hazards.length === 0 ? (
        <div className="muted">—</div>
      ) : (
        <div className="row">
          {hazards.map((h) => (
            <span key={h} className="pill">
              {h}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

