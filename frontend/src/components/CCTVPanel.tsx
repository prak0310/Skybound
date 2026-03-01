import { useMemo, useState } from "react";
import { useAppStore } from "../api/store";

function fmtTs(s?: string) {
  if (!s) return "—";
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString();
}

export default function CCTVPanel() {
  const cctv = useAppStore((s) => s.cctv);
  const pinCamera = useAppStore((s) => s.pinCamera);
  const [videoError, setVideoError] = useState(false);

  const selected = useMemo(
    () => cctv.nearby.find((c) => c.camera_id === cctv.selectedCameraId) || cctv.nearby[0],
    [cctv.nearby, cctv.selectedCameraId],
  );

  const videoSrc = selected?.video_path ? `/api/media/${selected.video_path}` : undefined;

  return (
    <div className="card">
      <h3>CCTV Panel (simulated)</h3>
      {!cctv.triggered ? (
        <div className="card-placeholder">
          <span className="card-placeholder-icon">📹</span>
          <p>Waiting for location confidence &gt; 70%…</p>
          <p className="muted" style={{ fontSize: 12 }}>Nearby cameras will appear here once extraction has a confident location.</p>
        </div>
      ) : (
        <>
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
            <span className="pill">
              <span className="muted">Window</span>
              <span className="mono">
                {fmtTs(cctv.timeWindow?.start)} – {fmtTs(cctv.timeWindow?.end)}
              </span>
            </span>
            <span className="pill">
              <span className="muted">Nearby</span>
              <span className="mono">{cctv.nearby.length}</span>
            </span>
          </div>

          <div className="row cctv-cam-buttons">
            {cctv.nearby.map((cam) => (
              <button
                key={cam.camera_id}
                type="button"
                className="btn"
                onClick={() => { setVideoError(false); pinCamera(cam.camera_id); }}
                style={{
                  borderColor:
                    cam.camera_id === (cctv.selectedCameraId || selected?.camera_id)
                      ? "rgba(96,165,250,0.55)"
                      : undefined,
                }}
              >
                <div style={{ display: "flex", gap: 10, alignItems: "baseline" }}>
                  <span className="mono">{cam.camera_id}</span>
                  <span className="muted" style={{ fontSize: 12 }}>
                    {Math.round(cam.distance_m)}m
                  </span>
                </div>
                <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 3 }}>{cam.name}</div>
              </button>
            ))}
          </div>

          {videoSrc ? (
            videoError ? (
              <div className="card-placeholder">
                <span className="card-placeholder-icon">⚠️</span>
                <p>Simulated feed – clip unavailable</p>
                <p className="muted" style={{ fontSize: 12 }}>Place a real MP4 in backend/media/cctv/ for demo video.</p>
              </div>
            ) : (
              <video
                key={videoSrc}
                src={videoSrc}
                controls
                onError={() => setVideoError(true)}
              />
            )
          ) : (
            <div className="card-placeholder">
              <span className="card-placeholder-icon">📹</span>
              <p className="muted">No sample clip for this camera.</p>
            </div>
          )}
        </>
      )}
    </div>
  );
}

