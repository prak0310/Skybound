import { useAppStore } from "../api/store";

export default function DispatchRecommendationCard() {
  const rec = useAppStore((s) => s.dispatchRec);
  const dispatchAction = useAppStore((s) => s.dispatchAction);

  const units = rec?.units || [];
  const reasoning = rec?.reasoning || [];

  return (
    <div className="card">
      <h3>Recommended Dispatch</h3>
      {units.length === 0 ? (
        <div className="muted">Waiting for extraction…</div>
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
          <div className="row" style={{ marginTop: 10 }}>
            <button className="btn" onClick={() => dispatchAction("ACKNOWLEDGE")}>
              Acknowledge
            </button>
            <button className="btn primary" onClick={() => dispatchAction("DISPATCH", { units })}>
              Dispatch Units
            </button>
            <button className="btn" onClick={() => dispatchAction("MARK_VERIFIED")}>
              Mark Verified
            </button>
            <button className="btn danger" onClick={() => dispatchAction("MARK_SUSPICIOUS")}>
              Mark Suspicious
            </button>
            <button className="btn" onClick={() => dispatchAction("RESOLVE")}>
              Resolve
            </button>
          </div>
        </>
      )}
    </div>
  );
}

