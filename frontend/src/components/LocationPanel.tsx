import { useAppStore } from "../api/store";

const CONFIDENCE_THRESHOLD = 0.75;

export default function LocationPanel() {
  const extraction = useAppStore((s) => s.extraction);
  const wsStatus = useAppStore((s) => s.wsStatus);

  const locationCandidates = extraction?.location_candidates ?? [];
  const sortedCandidates = [...locationCandidates].sort((a, b) => b.confidence - a.confidence);
  const topCandidate = sortedCandidates[0];
  const isLocationCertain = topCandidate && topCandidate.confidence >= CONFIDENCE_THRESHOLD && topCandidate.lat !== null;

  if (wsStatus !== "connected") {
    return (
      <div className="card">
        <h3>Location</h3>
        <p className="muted" style={{ fontSize: 13 }}>
          Start a scenario to see location data.
        </p>
      </div>
    );
  }

  if (!extraction || locationCandidates.length === 0) {
    return (
      <div className="card">
        <h3>Location</h3>
        <div className="location-warning">
          <span className="warning-icon">⚠</span>
          <span>Unable to determine location from call</span>
        </div>
        <p className="muted" style={{ fontSize: 12, marginTop: 8 }}>
          Awaiting location details from transcript...
        </p>
      </div>
    );
  }

  if (isLocationCertain) {
    return (
      <div className="card">
        <h3>Location</h3>
        <div className="location-confirmed">
          <span className="confirmed-icon">✓</span>
          <div>
            <div className="location-name">{topCandidate.text}</div>
            <div className="location-coords muted" style={{ fontSize: 11 }}>
              {topCandidate.lat?.toFixed(4)}, {topCandidate.lng?.toFixed(4)}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // Location uncertain - show warning and ranked candidates
  return (
    <div className="card">
      <h3>Location</h3>
      <div className="location-warning">
        <span className="warning-icon">⚠</span>
        <span>Location uncertain - cannot pinpoint exact address</span>
      </div>
      <p className="muted" style={{ fontSize: 12, margin: "8px 0" }}>
        Possible locations (ranked by likelihood):
      </p>
      <ul className="location-candidates">
        {sortedCandidates.slice(0, 5).map((loc, i) => (
          <li key={i} className="location-candidate">
            <span className="candidate-rank">#{i + 1}</span>
            <div className="candidate-info">
              <span className="candidate-name">{loc.text}</span>
              <span className="candidate-confidence muted">
                {Math.round(loc.confidence * 100)}% confidence
              </span>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
