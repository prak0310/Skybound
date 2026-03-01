import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from sqlalchemy import Column
from sqlalchemy.types import JSON
from sqlmodel import Field, Relationship, SQLModel


class IncidentStatus(str, Enum):
    NEW = "NEW"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    DISPATCHED = "DISPATCHED"
    RESOLVED = "RESOLVED"


class IncidentType(str, Enum):
    MEDICAL = "MEDICAL"
    FIRE = "FIRE"
    VIOLENCE = "VIOLENCE"
    THEFT = "THEFT"
    TRAFFIC = "TRAFFIC"
    MENTAL_HEALTH = "MENTAL_HEALTH"
    OTHER = "OTHER"


class Priority(str, Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class CallerIdAttestation(str, Enum):
    VERIFIED = "VERIFIED"
    PARTIAL = "PARTIAL"
    UNKNOWN = "UNKNOWN"


class Scenario(str, Enum):
    REAL = "REAL"
    PRANK = "PRANK"
    SPOOF = "SPOOF"


class StreamType(str, Enum):
    LIVE = "LIVE"
    RECORDING = "RECORDING"


class SensorType(str, Enum):
    FIRE_ALARM = "FIRE_ALARM"
    MOTION_SPIKE = "MOTION_SPIKE"
    AUDIO_SPIKE = "AUDIO_SPIKE"
    TEMPERATURE_SPIKE = "TEMPERATURE_SPIKE"
    POWER_OUTAGE = "POWER_OUTAGE"


class AuditActor(str, Enum):
    AI = "AI"
    DISPATCHER = "DISPATCHER"
    SYSTEM = "SYSTEM"


def _uuid() -> str:
    return str(uuid.uuid4())


class Incident(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.utcnow())
    status: IncidentStatus = Field(default=IncidentStatus.NEW)

    location_text: str = Field(default="")
    location_lat: Optional[float] = Field(default=None)
    location_lng: Optional[float] = Field(default=None)
    location_confidence: float = Field(default=0.0)

    incident_type: IncidentType = Field(default=IncidentType.OTHER)
    priority: Priority = Field(default=Priority.P3)

    units_recommended: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    units_dispatched: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )

    suspects: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    victims: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )

    weapons_mentioned: bool = Field(default=False)
    safety_hazards: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )

    authenticity_risk_score: int = Field(default=0)
    authenticity_reasons: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    corroboration_score: float = Field(default=0.0)

    cctv_selected_camera_id: Optional[str] = Field(default=None)
    cctv_time_start: Optional[datetime] = Field(default=None)
    cctv_time_end: Optional[datetime] = Field(default=None)

    call_sessions: list["CallSession"] = Relationship(back_populates="incident")
    sensor_events: list["SensorEvent"] = Relationship(back_populates="incident")
    audit_events: list["AuditEvent"] = Relationship(back_populates="incident")


class CallSession(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    incident_id: str = Field(foreign_key="incident.id", index=True)

    caller_number: str = Field(index=True)
    caller_id_attestation: CallerIdAttestation = Field(default=CallerIdAttestation.UNKNOWN)

    start_time: datetime = Field(default_factory=lambda: datetime.utcnow())
    end_time: Optional[datetime] = Field(default=None)
    scenario: Scenario = Field(default=Scenario.REAL, index=True)

    transcript_full: str = Field(default="")

    incident: Incident = Relationship(back_populates="call_sessions")
    segments: list["CallSegment"] = Relationship(back_populates="call_session")


class CallSegment(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    call_session_id: str = Field(foreign_key="callsession.id", index=True)

    t_offset_sec: int = Field(index=True)
    text: str
    audio_path: Optional[str] = Field(default=None)

    call_session: CallSession = Relationship(back_populates="segments")


class CallerHistory(SQLModel, table=True):
    caller_number: str = Field(primary_key=True)
    total_calls: int = Field(default=0)
    suspicious_calls: int = Field(default=0)
    last_call_time: datetime = Field(default_factory=lambda: datetime.utcnow())
    notes: Optional[str] = Field(default=None)


class Camera(SQLModel, table=True):
    camera_id: str = Field(primary_key=True)
    name: str
    lat: float
    lng: float
    street: str
    tags: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    stream_type: StreamType = Field(default=StreamType.RECORDING)
    sample_video_path: str


class SensorEvent(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    incident_id: str = Field(foreign_key="incident.id", index=True)
    sensor_type: SensorType
    timestamp: datetime = Field(default_factory=lambda: datetime.utcnow(), index=True)
    value: float
    confidence: float = Field(default=0.5)

    incident: Incident = Relationship(back_populates="sensor_events")


class AuditEvent(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    incident_id: str = Field(foreign_key="incident.id", index=True)
    timestamp: datetime = Field(default_factory=lambda: datetime.utcnow(), index=True)
    actor: AuditActor
    event_type: str
    details: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )

    incident: Incident = Relationship(back_populates="audit_events")
