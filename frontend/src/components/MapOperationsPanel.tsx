import { useEffect, useMemo, useState } from "react";
import { useAppStore } from "../api/store";
import { apiJson } from "../api/client";

const MAP_WIDTH = 960;
const MAP_HEIGHT = 560;
const MAP_ZOOM = 14;
const RED_RADIUS_M = 1000;
const ORANGE_RADIUS_M = 2000;
type Landmark = { name: string; lat: number; lng: number; distance_m: number };
type MapPreview = {
  image_url?: string;
  lat: number;
  lng: number;
  source: string;
  landmarks?: Landmark[];
};
const DEFAULT_CENTER: MapPreview = { lat: 1.3521, lng: 103.8198, source: "default", landmarks: [] };

function metersPerPixel(lat: number, zoom: number): number {
  return (156543.03392 * Math.cos((lat * Math.PI) / 180)) / 2 ** zoom;
}

function projectToPixel(
  centerLat: number,
  centerLng: number,
  targetLat: number,
  targetLng: number,
  centerX: number,
  centerY: number,
  mpp: number,
): { x: number; y: number } {
  const latRad = (centerLat * Math.PI) / 180;
  const dxM = (targetLng - centerLng) * 111320 * Math.cos(latRad);
  const dyNorthM = (targetLat - centerLat) * 110540;
  return {
    x: centerX + dxM / mpp,
    y: centerY - dyNorthM / mpp,
  };
}

export default function MapOperationsPanel() {
  const extraction = useAppStore((s) => s.extraction);
  const cctv = useAppStore((s) => s.cctv);
  const wsStatus = useAppStore((s) => s.wsStatus);
  const transcriptionStartedAt = useAppStore((s) => s.transcriptionStartedAt);
  const transcript = useAppStore((s) => s.transcript);
  const liveTranscript = useAppStore((s) => s.liveTranscript);
  const bestLocation = extraction?.location_candidates?.[0];
  const [lockedClementi, setLockedClementi] = useState<{ text: string; lat?: number; lng?: number } | null>(null);
  const [preview, setPreview] = useState<MapPreview>(DEFAULT_CENTER);
  const [openaiMapUrl, setOpenaiMapUrl] = useState("");
  const [openaiMapSource, setOpenaiMapSource] = useState("");
  const [openaiMapError, setOpenaiMapError] = useState("");
  const [mapLoadError, setMapLoadError] = useState(false);
  const clementiMentioned = Boolean(lockedClementi);

  useEffect(() => {
    setMapLoadError(false);
  }, [bestLocation?.text, bestLocation?.lat, bestLocation?.lng]);

  // Reset map state only when a NEW call starts.
  useEffect(() => {
    if (wsStatus !== "connecting") return;
    setLockedClementi(null);
    setPreview(DEFAULT_CENTER);
    setOpenaiMapUrl("");
    setOpenaiMapSource("");
    setOpenaiMapError("");
    setMapLoadError(false);
  }, [wsStatus, transcriptionStartedAt]);

  useEffect(() => {
    if (wsStatus !== "connected") return;
    const text = String(bestLocation?.text || "").trim();
    const combinedTranscript = `${transcript.map((s) => s.text).join(" ")} ${liveTranscript}`.trim();
    const extractionMentionsClementi = /clementi\s*mrt/i.test(text);
    const transcriptMentionsClementi = /clementi\s*mrt|klementi\s*mrt|clementi/i.test(combinedTranscript);
    if (!extractionMentionsClementi && !transcriptMentionsClementi) return;
    if (lockedClementi) return;
    const lat = typeof bestLocation?.lat === "number" ? bestLocation.lat : 1.3151;
    const lng = typeof bestLocation?.lng === "number" ? bestLocation.lng : 103.7649;
    setLockedClementi({ text: "Clementi MRT", lat, lng });
  }, [
    wsStatus,
    bestLocation?.text,
    bestLocation?.lat,
    bestLocation?.lng,
    transcript,
    liveTranscript,
    lockedClementi,
  ]);

  const effectiveLocation = useMemo(() => {
    if (!lockedClementi) return null;
    return {
      ...bestLocation,
      text: lockedClementi.text,
      lat: typeof lockedClementi.lat === "number" ? lockedClementi.lat : 1.3151,
      lng: typeof lockedClementi.lng === "number" ? lockedClementi.lng : 103.7649,
      confidence: Math.max(Number(bestLocation?.confidence || 0), 0.95),
    };
  }, [bestLocation, lockedClementi]);

  useEffect(() => {
    if (wsStatus !== "connected") {
      setOpenaiMapUrl("");
      setOpenaiMapSource("");
      setOpenaiMapError("");
      return;
    }
    if (!clementiMentioned) {
      setOpenaiMapUrl("");
      setOpenaiMapSource("");
      setOpenaiMapError("");
      return;
    }
    const text = String(effectiveLocation?.text || "").trim();
    if (text.length < 3) {
      setOpenaiMapUrl("");
      setOpenaiMapSource("");
      setOpenaiMapError("");
      return;
    }

    let ignore = false;
    const timerId = window.setTimeout(() => {
      void (async () => {
        try {
          const res = await apiJson<{ image_url: string; source: string; error?: string }>(
            "/api/maps/active-event-openai-image",
            {
              method: "POST",
              body: JSON.stringify({
                location_text: text,
                lat: effectiveLocation?.lat,
                lng: effectiveLocation?.lng,
              }),
            },
          );
          if (ignore) return;
          if (typeof res.image_url === "string" && res.image_url.trim()) {
            setOpenaiMapUrl(res.image_url);
            setOpenaiMapSource(res.source || "openai");
            setOpenaiMapError("");
          } else {
            setOpenaiMapUrl("");
            setOpenaiMapSource(res.source || "unavailable");
            setOpenaiMapError(typeof res.error === "string" ? res.error : "AI map unavailable");
          }
        } catch {
          if (!ignore) {
            setOpenaiMapUrl("");
            setOpenaiMapSource("unavailable");
            setOpenaiMapError("Failed to call AI image endpoint");
          }
        }
      })();
    }, 700);

    return () => {
      ignore = true;
      window.clearTimeout(timerId);
    };
  }, [wsStatus, clementiMentioned, effectiveLocation?.text, effectiveLocation?.lat, effectiveLocation?.lng]);

  useEffect(() => {
    if (wsStatus !== "connected") {
      return;
    }
    if (!clementiMentioned) {
      setPreview(DEFAULT_CENTER);
      return;
    }
    const run = async () => {
      try {
        const res = await apiJson<MapPreview>(
          "/api/maps/active-event-preview",
          {
            method: "POST",
            body: JSON.stringify({
              location_text: bestLocation?.text || "",
              lat: effectiveLocation?.lat,
              lng: effectiveLocation?.lng,
            }),
          },
        );
        if (!res?.image_url || !Number.isFinite(res.lat) || !Number.isFinite(res.lng)) {
          setPreview(DEFAULT_CENTER);
          return;
        }
        setPreview({ ...res, landmarks: Array.isArray(res.landmarks) ? res.landmarks : [] });
      } catch {
        setPreview(DEFAULT_CENTER);
      }
    };
    void run();
  }, [wsStatus, clementiMentioned, effectiveLocation?.lat, effectiveLocation?.lng, effectiveLocation?.text]);

  const hasCoordinates = clementiMentioned;
  const centerLat = preview.lat;
  const centerLng = preview.lng;
  const placeLabel = (effectiveLocation?.text || "Clementi MRT").trim();
  const confidence = effectiveLocation ? Math.round(Number(effectiveLocation.confidence || 0) * 100) : 0;
  const mapUrl = useMemo(() => {
    if (clementiMentioned) return "/api/maps/style-ref/primary";
    return openaiMapUrl || (hasCoordinates ? preview?.image_url || "" : "");
  }, [clementiMentioned, openaiMapUrl, hasCoordinates, preview.image_url]);
  const mpp = useMemo(() => (hasCoordinates ? metersPerPixel(centerLat, MAP_ZOOM) : 0), [centerLat, hasCoordinates]);
  const radius1Px = useMemo(() => (mpp > 0 ? RED_RADIUS_M / mpp : 0), [mpp]);
  const radius2Px = useMemo(() => (mpp > 0 ? ORANGE_RADIUS_M / mpp : 0), [mpp]);
  const centerX = MAP_WIDTH / 2;
  const centerY = MAP_HEIGHT / 2;
  const showExternalMap = Boolean(mapUrl) && !mapLoadError;
  const landmarkPins = useMemo(() => {
    const rows = Array.isArray(preview.landmarks) ? preview.landmarks : [];
    if (mpp <= 0) return [];
    const placed: Array<Landmark & { x: number; y: number; lx: number; ly: number }> = [];
    const candidates = rows
      .map((lm) => {
        if (!Number.isFinite(lm.lat) || !Number.isFinite(lm.lng)) return null;
        const pt = projectToPixel(centerLat, centerLng, lm.lat, lm.lng, centerX, centerY, mpp);
        return {
          ...lm,
          x: pt.x,
          y: pt.y,
        };
      })
      .filter((lm): lm is Landmark & { x: number; y: number } => Boolean(lm))
      .filter((lm) => lm.x > 12 && lm.x < MAP_WIDTH - 12 && lm.y > 12 && lm.y < MAP_HEIGHT - 12);

    for (const [idx, lm] of candidates.entries()) {
      const dx = idx % 2 === 0 ? 8 : -116;
      const dy = idx % 3 === 0 ? -18 : 8;
      const lx = Math.max(8, Math.min(MAP_WIDTH - 120, lm.x + dx));
      const ly = Math.max(8, Math.min(MAP_HEIGHT - 24, lm.y + dy));
      const clashes = placed.some((p) => Math.abs(p.lx - lx) < 86 && Math.abs(p.ly - ly) < 20);
      if (clashes) continue;
      placed.push({ ...lm, lx, ly });
      if (placed.length >= 3) break;
    }
    return placed;
  }, [preview.landmarks, mpp, centerLat, centerLng, centerX, centerY]);

  return (
    <div className="card map-panel-card">
      <h3>Active Event Map</h3>
      <div className="map-panel-layout">
        {!clementiMentioned ? (
          <div className="map-fallback">
            <span className="card-placeholder-icon">🗺️</span>
            <p>Possible location: Clementi MRT.</p>
            <p className="muted" style={{ fontSize: 12 }}>
              Map image will appear once caller mentions Clementi MRT.
            </p>
          </div>
        ) : showExternalMap ? (
          <div className="incident-map-frame incident-map-static">
            <img
              className="incident-map-image"
              alt="Active incident map snapshot"
              src={mapUrl}
              loading="lazy"
              onError={() => setMapLoadError(true)}
            />
            <svg className="incident-map-overlay" viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`} aria-hidden="true">
              <circle cx={centerX} cy={centerY} r={Math.min(radius2Px, 2000)} className="map-ring map-ring-orange" />
              <circle cx={centerX} cy={centerY} r={Math.min(radius1Px, 2000)} className="map-ring map-ring-red" />
              <circle cx={centerX} cy={centerY} r={6} className="map-center-pin" />
              {landmarkPins.map((lm, idx) => (
                <g key={`lm-ext-${idx}`}>
                  <circle cx={lm.x} cy={lm.y} r={4} className="map-landmark-dot" />
                </g>
              ))}
            </svg>
            {landmarkPins.map((lm, idx) => (
              <div key={`lml-ext-${idx}`} className="map-landmark-label" style={{ left: `${lm.lx}px`, top: `${lm.ly}px` }}>
                {lm.name}
              </div>
            ))}
            <div className="map-place-label">{placeLabel}</div>
            {openaiMapUrl && <div className="map-ai-badge">AI map</div>}
            <div className="map-ring-legend">
              <span className="ring-chip ring-chip-red">1km</span>
              <span className="ring-chip ring-chip-orange">2km</span>
            </div>
          </div>
        ) : (
          <div className="incident-map-frame incident-map-static incident-map-synthetic">
            <svg className="incident-map-image" viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`} aria-label="Generated active event map">
              <rect x="0" y="0" width={MAP_WIDTH} height={MAP_HEIGHT} fill="#f1f5f9" />
              <rect x="40" y="36" width="220" height="120" rx="10" fill="#dcfce7" />
              <rect x="700" y="390" width="220" height="130" rx="12" fill="#dbeafe" />
              <path d="M-50 120 L420 300 L1020 130" stroke="#9ca3af" strokeWidth="22" fill="none" strokeLinecap="round" />
              <path d="M80 560 L420 300 L820 40" stroke="#94a3b8" strokeWidth="14" fill="none" strokeLinecap="round" />
              <path d="M10 340 L980 340" stroke="#cbd5e1" strokeWidth="8" fill="none" />
              <path d="M260 0 L260 560" stroke="#cbd5e1" strokeWidth="8" fill="none" />
              <path d="M560 0 L560 560" stroke="#cbd5e1" strokeWidth="6" fill="none" />
            </svg>
            <svg className="incident-map-overlay" viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`} aria-hidden="true">
              <circle cx={centerX} cy={centerY} r={Math.min(radius2Px, 2000)} className="map-ring map-ring-orange" />
              <circle cx={centerX} cy={centerY} r={Math.min(radius1Px, 2000)} className="map-ring map-ring-red" />
              <circle cx={centerX} cy={centerY} r={6} className="map-center-pin" />
              {landmarkPins.map((lm, idx) => (
                <g key={`lm-syn-${idx}`}>
                  <circle cx={lm.x} cy={lm.y} r={4} className="map-landmark-dot" />
                </g>
              ))}
            </svg>
            {landmarkPins.map((lm, idx) => (
              <div key={`lml-syn-${idx}`} className="map-landmark-label" style={{ left: `${lm.lx}px`, top: `${lm.ly}px` }}>
                {lm.name}
              </div>
            ))}
            <div className="map-place-label">{placeLabel}</div>
            <div className="map-ring-legend">
              <span className="ring-chip ring-chip-red">1km</span>
              <span className="ring-chip ring-chip-orange">2km</span>
            </div>
            <div className="map-synth-note">Generated map preview</div>
          </div>
        )}
        <div className="map-context-panel">
          <div className="map-context-block">
            <div className="muted" style={{ fontSize: 12 }}>Primary Location</div>
            <div className="map-primary-location">{clementiMentioned ? placeLabel : "Awaiting confirmed location"}</div>
            <div className="mono muted" style={{ fontSize: 12 }}>
              Confidence: {clementiMentioned ? `${confidence}%` : "Pending mention"}
            </div>
            <div className="mono muted" style={{ fontSize: 12 }}>
              Coverage: 1km (red), 2km (orange)
            </div>
            <div className="mono muted" style={{ fontSize: 12 }}>
              Center: {hasCoordinates ? `${centerLat.toFixed(5)}, ${centerLng.toFixed(5)}` : "Clementi MRT (pending)"}
            </div>
            {clementiMentioned && hasCoordinates && preview.source !== "extraction" && (
              <div className="mono muted" style={{ fontSize: 12 }}>
                Resolved via {preview.source}
              </div>
            )}
            <div className="mono muted" style={{ fontSize: 12 }}>
              Map source: {clementiMentioned ? "style-ref (map_ref_1)" : "waiting"}
            </div>
            {!clementiMentioned && !openaiMapUrl && openaiMapError && (
              <div className="mono muted" style={{ fontSize: 11, opacity: 0.85 }}>
                AI map error: {openaiMapError}
              </div>
            )}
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
