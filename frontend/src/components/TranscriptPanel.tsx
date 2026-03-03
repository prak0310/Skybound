import { useAppStore } from "../api/store";

function formatClock(tsIso: string): string {
  const d = new Date(tsIso);
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  const ss = String(d.getSeconds()).padStart(2, "0");
  return `${hh}:${mm}:${ss}`;
}

export default function TranscriptPanel() {
  const transcript = useAppStore((s) => s.transcript);
  const liveTranscript = useAppStore((s) => s.liveTranscript);
  return (
    <div className="card">
      <h3>Live Transcript</h3>
      <div className="scroll">
        {transcript.length === 0 && !liveTranscript ? (
          <div className="muted">Press ACCEPT CALL to begin realtime transcription from your microphone.</div>
        ) : (
          <>
            {transcript.map((seg, idx) => (
              <div key={idx} style={{ padding: "6px 0", borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
                <div className="muted mono" style={{ fontSize: 12 }}>
                  +{seg.t_offset_sec}s • {formatClock(seg.ts_iso)}
                  {seg.speaker_role ? ` • ${seg.speaker_role.toUpperCase()}` : ""}
                </div>
                <div style={{ lineHeight: 1.35 }}>{seg.text}</div>
              </div>
            ))}
            {liveTranscript && (
              <div style={{ padding: "8px 0", opacity: 0.86 }}>
                <div className="muted mono" style={{ fontSize: 12 }}>
                  live...
                </div>
                <div style={{ lineHeight: 1.35 }}>{liveTranscript}</div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
