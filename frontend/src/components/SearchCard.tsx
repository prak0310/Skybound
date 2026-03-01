import { useAppStore } from "../api/store";

export default function SearchCard() {
  const suspects = useAppStore((s) => s.extraction?.suspects) as Record<string, unknown> | undefined;
  const desc = (suspects?.description as string | undefined) || "—";
  const direction = (suspects?.direction as string | undefined) || "—";
  const vehicle = (suspects?.vehicle as string | undefined) || "—";
  const count = (suspects?.count as number | undefined) ?? undefined;

  return (
    <div className="card">
      <h3>Search Card</h3>
      <div className="row" style={{ marginBottom: 6 }}>
        <span className="pill">
          <span className="muted">Suspects</span>
          <span className="mono">{count !== undefined && count !== null ? String(count) : "—"}</span>
        </span>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr", gap: 8 }}>
        <div>
          <div className="muted" style={{ fontSize: 12 }}>
            Description
          </div>
          <div>{desc}</div>
        </div>
        <div>
          <div className="muted" style={{ fontSize: 12 }}>
            Direction
          </div>
          <div>{direction}</div>
        </div>
        <div>
          <div className="muted" style={{ fontSize: 12 }}>
            Vehicle
          </div>
          <div>{vehicle}</div>
        </div>
      </div>
    </div>
  );
}

