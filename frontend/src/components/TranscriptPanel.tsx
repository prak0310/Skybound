import { useAppStore } from "../api/store";

export default function TranscriptPanel() {
  const transcript = useAppStore((s) => s.transcript);
  return (
    <div className="card">
      <h3>Live Transcript</h3>
      <div className="scroll">
        {transcript.length === 0 ? (
          <div className="muted">Start a scenario to stream simulated call segments.</div>
        ) : (
          transcript.map((seg, idx) => (
            <div key={idx} style={{ padding: "6px 0", borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
              <div className="muted mono" style={{ fontSize: 12 }}>
                +{seg.t_offset_sec}s
              </div>
              <div style={{ lineHeight: 1.35 }}>{seg.text}</div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

