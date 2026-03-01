import { useAppStore } from "../api/store";

export default function CorroborationPanel() {
  const corr = useAppStore((s) => s.corroboration);
  return (
    <div className="card">
      <h3>Corroboration Panel (simulated sensors)</h3>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
        <span className="pill">
          <span className="muted">Score</span>
          <span className="mono">{Math.round(corr.score * 100)}%</span>
        </span>
        <span className="pill">
          <span className="muted">Signals</span>
          <span className="mono">{corr.signals.length}</span>
        </span>
      </div>
      {corr.signals.length === 0 ? (
        <div className="muted">No sensor events yet.</div>
      ) : (
        <div className="scroll">
          {corr.signals.map((s, i) => (
            <div key={i} className="pill" style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
              <span className="mono">{s.sensor_type}</span>
              <span className="muted">
                v={s.value.toFixed(2)} • c={Math.round(s.confidence * 100)}%
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

