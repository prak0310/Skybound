from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


IncidentAction = Literal[
    "ACKNOWLEDGE",
    "DISPATCH",
    "MARK_VERIFIED",
    "MARK_SUSPICIOUS",
    "RESOLVE",
]


class IncidentActionRequest(BaseModel):
    action: IncidentAction
    payload: dict[str, Any] = Field(default_factory=dict)


class SimStartRequest(BaseModel):
    scenario: Literal["REAL", "PRANK", "SPOOF"]
    sensor_feed_available: bool = True
    cctv_available: bool = True


class SimStartResponse(BaseModel):
    incident_id: str
    call_session_id: str
    started_at: datetime


class NearbyCameraOut(BaseModel):
    camera_id: str
    name: str
    distance_m: float


class CCTVTimeWindow(BaseModel):
    start: datetime
    end: datetime


class IncidentUpdateMessage(BaseModel):
    type: Literal["incident_update"]
    incident_id: str
    now: datetime
    transcript_segment: Optional[dict[str, Any]] = None
    extraction: Optional[dict[str, Any]] = None
    dispatch_recommendation: Optional[dict[str, Any]] = None
    authenticity: Optional[dict[str, Any]] = None
    cctv: Optional[dict[str, Any]] = None
    questions: Optional[list[str]] = None
    corroboration: Optional[dict[str, Any]] = None
    audit_event: Optional[dict[str, Any]] = None
