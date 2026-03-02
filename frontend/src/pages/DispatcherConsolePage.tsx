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
import LocationPanel from "../components/LocationPanel";
import AuditTimeline from "../components/AuditTimeline";
import { useAppStore } from "../api/store";

export default function DispatcherConsolePage() {
  const sendControl = useAppStore((s) => s.sendControl);
  const wsStatus = useAppStore((s) => s.wsStatus);
  const incidentId = useAppStore((s) => s.incidentId);
  const canUseScenarioControls = wsStatus === "connected" && Boolean(incidentId);

  return (
    <div className="container">
      <SimulatorControls />

      <div className="grid3">
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <TranscriptPanel />
          <SuggestedQuestionsPanel />
          <div className="card">
            <h3>Dispatcher Tools</h3>
            <div className="row action-row">
              <button
                type="button"
                className="btn"
                onClick={() => sendControl({ type: "request_verification" })}
                disabled={!canUseScenarioControls}
                title={!canUseScenarioControls ? "Scenario controls require an active simulated scenario" : undefined}
              >
                Request Verification
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => sendControl({ type: "dispatcher_note", text: "Caller calm; continuing to gather details." })}
                disabled={!canUseScenarioControls}
                title={!canUseScenarioControls ? "Scenario controls require an active simulated scenario" : undefined}
              >
                Add Note (demo)
              </button>
            </div>
            <p className="muted" style={{ fontSize: 12, marginTop: 8 }}>
              Notes and verification requests are logged and can increase scrutiny.
            </p>
            {!canUseScenarioControls && (
              <p className="muted" style={{ fontSize: 12 }}>Realtime transcription is active; scenario actions are disabled.</p>
            )}
          </div>
          <CorroborationPanel />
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
          <LocationPanel />
        </div>
      </div>

      <AuditTimeline />
    </div>
  );
}
