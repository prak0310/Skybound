import { useMemo } from "react";
import { useAppStore } from "../api/store";

function mapEmbedUrl(lat: number, lng: number): string {
  const span = 0.008;
  const left = lng - span;
  const right = lng + span;
  const top = lat + span;
  const bottom = lat - span;
  const bbox = `${left}%2C${bottom}%2C${right}%2C${top}`;
  return `https://www.openstreetmap.org/export/embed.html?bbox=${bbox}&layer=mapnik&marker=${lat}%2C${lng}`;
}

export default function MapOperationsPanel() {
  const extraction = useAppStore((s) => s.extraction);
  const cctv = useAppStore((s) => s.cctv);
  const bestLocation = extraction?.location_candidates?.[0];
  const hasCoordinates = typeof bestLocation?.lat === "number" && typeof bestLocation?.lng === "number";
  const confidence = bestLocation ? Math.round(bestLocation.confidence * 100) : 0;
  const mapUrl = useMemo(
    () => (hasCoordinates ? mapEmbedUrl(bestLocation.lat as number, bestLocation.lng as number) : ""),
    [bestLocation?.lat, bestLocation?.lng, hasCoordinates],
  );

  return (
    <div className="card map-panel-card">
      <h3>Active Event Map</h3>
      <div className="map-panel-layout">
        {hasCoordinates ? (
          <iframe
            className="incident-map-frame"
            title="Incident location map"
            src={mapUrl}
            loading="lazy"
          />
        ) : (
          <div className="map-fallback">
            <span className="card-placeholder-icon">🗺️</span>
            <p>Waiting for a confident location fix.</p>
            <p className="muted" style={{ fontSize: 12 }}>
              The map will center once location confidence is available.
            </p>
          </div>
        )}
        <div className="map-context-panel">
          <div className="map-context-block">
            <div className="muted" style={{ fontSize: 12 }}>Primary Location</div>
            <div className="map-primary-location">{bestLocation?.text || "Unknown"}</div>
            <div className="mono muted" style={{ fontSize: 12 }}>
              Confidence: {confidence}%
            </div>
          </div>
          <div className="map-context-block">
            <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>Nearby CCTV</div>
            {cctv.nearby.length === 0 ? (
              <div className="muted" style={{ fontSize: 13 }}>No nearby camera feed yet.</div>
            ) : (
              <div className="map-camera-list">
                {cctv.nearby.slice(0, 4).map((cam) => (
                  <div key={cam.camera_id} className="map-camera-chip">
                    <span className="mono">{cam.camera_id}</span>
                    <span className="muted">{Math.round(cam.distance_m)}m</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
