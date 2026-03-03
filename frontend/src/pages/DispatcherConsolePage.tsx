import SimulatorControls from "../components/SimulatorControls";
import TranscriptPanel from "../components/TranscriptPanel";
import SuggestedQuestionsPanel from "../components/SuggestedQuestionsPanel";
import IncidentCard from "../components/IncidentCard";
import SearchCard from "../components/SearchCard";
import SafetyCard from "../components/SafetyCard";
import DispatchRecommendationCard from "../components/DispatchRecommendationCard";
import DispatcherActionBar from "../components/DispatcherActionBar";
import AuthenticityRiskPanel from "../components/AuthenticityRiskPanel";
import CCTVPanel from "../components/CCTVPanel";
import CorroborationPanel from "../components/CorroborationPanel";
import MapOperationsPanel from "../components/MapOperationsPanel";
import AuditTimeline from "../components/AuditTimeline";

export default function DispatcherConsolePage() {
  return (
    <div className="container">
      <SimulatorControls />

      <div className="console-zones">
        <div className="zone-column zone-a">
          <div className="zone-header">Zone A · Communications</div>
          <TranscriptPanel />
          <SuggestedQuestionsPanel />
        </div>

        <div className="zone-column zone-b">
          <div className="zone-header">Zone B · Active Event</div>
          <IncidentCard />
          <MapOperationsPanel />
          <DispatchRecommendationCard />
          <DispatcherActionBar />
        </div>

        <div className="zone-column zone-c">
          <div className="zone-header">Zone C · Validation & Intelligence</div>
          <AuthenticityRiskPanel />
          <CCTVPanel />
          <CorroborationPanel />
          <SearchCard />
          <SafetyCard />
        </div>
      </div>

      <AuditTimeline />
    </div>
  );
}
