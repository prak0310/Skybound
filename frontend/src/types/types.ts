export type Scenario = "REAL" | "PRANK" | "SPOOF";

export type IncidentStatus = "NEW" | "ACKNOWLEDGED" | "DISPATCHED" | "RESOLVED";
export type IncidentType =
  | "MEDICAL"
  | "FIRE"
  | "VIOLENCE"
  | "THEFT"
  | "TRAFFIC"
  | "MENTAL_HEALTH"
  | "OTHER";
export type Priority = "P1" | "P2" | "P3";

export type CCTVNearbyCamera = {
  camera_id: string;
  name: string;
  distance_m: number;
  video_path?: string;
};

export type TranscriptSegment = {
  t_offset_sec: number;
  text: string;
  ts_iso: string;
  speaker_role?: "victim" | "dispatcher";
  persona?: string;
  confidence?: number;
};

export type IncidentUpdate = {
  type: "incident_update";
  incident_id: string;
  now: string;
  transcript_segment?: { t_offset_sec: number; text: string };
  extraction?: {
    location_candidates: Array<{
      text: string;
      lat: number | null;
      lng: number | null;
      confidence: number;
    }>;
    incident_type: IncidentType;
    priority: Priority;
    suspects: Record<string, unknown>;
    victims: Record<string, unknown>;
    weapons_mentioned: boolean;
    safety_hazards: string[];
  };
  dispatch_recommendation?: { units: string[]; reasoning: string[] };
  authenticity?: { risk_score: number; reasons: string[] };
  cctv?: {
    triggered: boolean;
    time_window?: { start: string; end: string };
    nearby_cameras?: CCTVNearbyCamera[];
  };
  questions?: string[];
  corroboration?: {
    score: number;
    signals: Array<{
      sensor_type: string;
      timestamp: string;
      value: number;
      confidence: number;
    }>;
  };
  audit_event?: {
    timestamp: string;
    actor: "AI" | "DISPATCHER" | "SYSTEM";
    event_type: string;
    details: Record<string, unknown>;
  };
};

export type LiveAnalysis = {
  extraction?: IncidentUpdate["extraction"];
  dispatch_recommendation?: IncidentUpdate["dispatch_recommendation"];
  authenticity?: IncidentUpdate["authenticity"];
  cctv?: IncidentUpdate["cctv"];
  questions?: string[];
  corroboration?: IncidentUpdate["corroboration"];
};

export type SimStartResponse = {
  incident_id: string;
  call_session_id: string;
  started_at: string;
};

export type IncidentRow = {
  id: string;
  created_at: string;
  status: IncidentStatus;
  location_text: string;
  incident_type: IncidentType;
  priority: Priority;
  authenticity_risk_score: number;
};
