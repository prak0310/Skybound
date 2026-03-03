import { useAppStore } from "../api/store";

export default function DispatchRecommendationCard() {
  const rec = useAppStore((s) => s.dispatchRec);

  const units = rec?.units || [];
  const reasoning = rec?.reasoning || [];

  return (
    <div className="card">
      <h3>Recommended Dispatch</h3>
      {units.length === 0 ? (
        <div className="card-placeholder">
          <p className="muted">Waiting for extraction…</p>
          <p className="muted" style={{ fontSize: 12 }}>Start a scenario and wait for transcript to be processed.</p>
        </div>
      ) : (
        <>
          <div className="row" style={{ marginBottom: 8 }}>
            {units.map((u) => (
              <span key={u} className="pill">
                {u}
              </span>
            ))}
          </div>
          <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
            Reasoning
          </div>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {reasoning.map((r, i) => (
              <li key={i} style={{ marginBottom: 6 }}>
                {r}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
