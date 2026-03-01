import { useEffect, useState } from "react";
import { useAppStore } from "../api/store";
import type { IncidentRow } from "../types/types";

function fmtTime(s: string) {
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleString();
}

export default function IncidentsListPage() {
  const fetchIncidents = useAppStore((s) => s.fetchIncidents);
  const [rows, setRows] = useState<IncidentRow[]>([]);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    fetchIncidents()
      .then((r) => mounted && setRows(r))
      .catch((e) => mounted && setErr(String(e?.message || e)));
    return () => {
      mounted = false;
    };
  }, [fetchIncidents]);

  return (
    <div className="container">
      <div className="card">
        <h3>Incidents List</h3>
        {err ? <div className="muted">{err}</div> : null}
        <table>
          <thead>
            <tr>
              <th>incident_id</th>
              <th>time</th>
              <th>location</th>
              <th>type</th>
              <th>priority</th>
              <th>risk</th>
              <th>status</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="mono">{r.id.slice(0, 8)}</td>
                <td className="muted">{fmtTime(r.created_at)}</td>
                <td>{r.location_text || "—"}</td>
                <td className="mono">{r.incident_type}</td>
                <td className="mono">{r.priority}</td>
                <td className="mono">{r.authenticity_risk_score}</td>
                <td className="mono">{r.status}</td>
              </tr>
            ))}
            {rows.length === 0 ? (
              <tr>
                <td colSpan={7} className="muted">
                  No incidents yet. Start a scenario from the Console or Settings page.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  );
}

