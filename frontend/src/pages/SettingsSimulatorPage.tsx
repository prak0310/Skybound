import SimulatorControls from "../components/SimulatorControls";

export default function SettingsSimulatorPage() {
  return (
    <div className="container">
      <SimulatorControls />
      <div className="card">
        <h3>Demo Notes</h3>
        <div className="muted" style={{ lineHeight: 1.5 }}>
          This MVP simulates telephony, sensors, and CCTV locally. Entity extraction, priority/unit recommendations, and
          “Signal Integrity / Authenticity Risk” are rule-based and explainable (not lie detection).
        </div>
        <ul style={{ marginTop: 10, paddingLeft: 18 }}>
          <li>REAL: consistent location + supporting sensor spikes → lower risk.</li>
          <li>PRANK: inconsistent details + suspicious caller history shaping → higher risk.</li>
          <li>SPOOF: unknown attestation + replay marker + coordinated burst marker → highest risk.</li>
        </ul>
      </div>
    </div>
  );
}

