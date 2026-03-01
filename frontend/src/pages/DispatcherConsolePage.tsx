import SimulatorControls from "../components/SimulatorControls";
import TranscriptPanel from "../components/TranscriptPanel";
import SuggestedQuestionsPanel from "../components/SuggestedQuestionsPanel";
import IncidentCard from "../components/IncidentCard";
import SearchCard from "../components/SearchCard";
import SafetyCard from "../components/SafetyCard";
import DispatchRecommendationCard from "../components/DispatchRecommendationCard";
import AuthenticityRiskPanel from "../components/AuthenticityRiskPanel";
import CCTVPanel from "../components/CCTVPanel";
import CorroborationPanel from "../components/CorroborationPanel";
import AuditTimeline from "../components/AuditTimeline";
import { useAppStore } from "../api/store";

export default function DispatcherConsolePage() {
  const sendControl = useAppStore((s) => s.sendControl);

  return (
    <div className="container">
      <SimulatorControls />

      <div className="grid3">
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <TranscriptPanel />
          <SuggestedQuestionsPanel />
          <div className="card">
            <h3>Dispatcher Tools</h3>
            <div className="row">
              <button className="btn" onClick={() => sendControl({ type: "request_verification" })}>
                Request Verification
              </button>
              <button className="btn" onClick={() => sendControl({ type: "dispatcher_note", text: "Caller calm; continuing to gather details." })}>
                Add Note (demo)
              </button>
            </div>
            <div className="muted" style={{ fontSize: 12, marginTop: 8 }}>
              Notes and verification requests are logged and can increase scrutiny.
            </div>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <IncidentCard />
          <SearchCard />
          <SafetyCard />
          <DispatchRecommendationCard />
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <AuthenticityRiskPanel />
          <CCTVPanel />
          <CorroborationPanel />
        </div>
      </div>

      <AuditTimeline />
    </div>
  );
}

