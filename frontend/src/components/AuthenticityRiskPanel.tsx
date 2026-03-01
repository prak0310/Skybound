import { useMemo } from "react";
import { useAppStore } from "../api/store";

function riskLabel(score: number): { label: string; color: string } {
  if (score < 30) return { label: "Low risk", color: "var(--good)" };
  if (score < 60) return { label: "Moderate risk", color: "var(--warn)" };
  return { label: "High risk", color: "var(--bad)" };
}

export default function AuthenticityRiskPanel() {
  const auth = useAppStore((s) => s.authenticity);
  const score = auth?.risk_score ?? 0;
  const reasons = auth?.reasons ?? [];

  const meta = useMemo(() => riskLabel(score), [score]);

  return (
    <div className="card">
      <h3>Signal Integrity / Authenticity Risk</h3>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
        <div>
          <div className="muted" style={{ fontSize: 12 }}>
            Score (0–100) — not lie detection
          </div>
          <div className="mono" style={{ fontSize: 20, fontWeight: 700, color: meta.color }}>
            {score}
          </div>
        </div>
        <span className="pill" style={{ borderColor: "rgba(255,255,255,0.16)" }}>
          {meta.label}
        </span>
      </div>
      <div className="riskBar" aria-hidden="true">
        <div className="riskFill" style={{ width: `${Math.max(0, Math.min(100, score))}%` }} />
      </div>
      <div className="muted" style={{ fontSize: 12, marginTop: 10, marginBottom: 6 }}>
        Explainability
      </div>
      {reasons.length === 0 ? (
        <div className="muted">Waiting for signals…</div>
      ) : (
        <ul style={{ margin: 0, paddingLeft: 18 }}>
          {reasons.map((r, i) => (
            <li key={i} style={{ marginBottom: 6 }}>
              {r}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

