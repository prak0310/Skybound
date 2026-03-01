import { useAppStore } from "../api/store";

export default function DispatchRecommendationCard() {
  const incidentId = useAppStore((s) => s.incidentId);
  const wsStatus = useAppStore((s) => s.wsStatus);
  const rec = useAppStore((s) => s.dispatchRec);
  const dispatchAction = useAppStore((s) => s.dispatchAction);

  const units = rec?.units || [];
  const reasoning = rec?.reasoning || [];
  const canAct = Boolean(incidentId) && wsStatus === "connected";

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
          <div className="row action-row" style={{ marginTop: 10 }}>
            <button
              type="button"
              className="btn"
              onClick={() => dispatchAction("ACKNOWLEDGE")}
              disabled={!canAct}
              title={!canAct ? "Start a scenario first and keep it running" : undefined}
            >
              Acknowledge
            </button>
            <button
              type="button"
              className="btn primary"
              onClick={() => dispatchAction("DISPATCH", { units })}
              disabled={!canAct}
              title={!canAct ? "Start a scenario first" : undefined}
            >
              Dispatch Units
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => dispatchAction("MARK_VERIFIED")}
              disabled={!canAct}
              title={!canAct ? "Start a scenario first" : undefined}
            >
              Mark Verified
            </button>
            <button
              type="button"
              className="btn danger"
              onClick={() => dispatchAction("MARK_SUSPICIOUS")}
              disabled={!canAct}
              title={!canAct ? "Start a scenario first" : undefined}
            >
              Mark Suspicious
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => dispatchAction("RESOLVE")}
              disabled={!canAct}
              title={!canAct ? "Start a scenario first" : undefined}
            >
              Resolve
            </button>
          </div>
          {!canAct && (
            <p className="muted" style={{ fontSize: 12, marginTop: 8 }}>
              Buttons require an active scenario (Start Scenario → keep connection open).
            </p>
          )}
        </>
      )}
    </div>
  );
}

