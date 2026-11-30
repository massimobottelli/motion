"""Pydantic schemas for API request/response validation.

Centralises all API data contracts so that backend responses are always
validated and frontend TypeScript types can stay in sync with a single
source of truth.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"
    model_available: bool = False
    jobs_queued: int = 0
    jobs_processing: int = 0
    jobs_completed: int = 0
    jobs_failed: int = 0


class JobCreateResponse(BaseModel):
    job_id: str
    status: str = "queued"


class JobStatus(BaseModel):
    job_id: str
    status: str = Field(..., pattern=r"^(queued|processing|completed|failed)$")
    progress: int = Field(default=0, ge=0, le=100)
    message: str = ""


class FrameData(BaseModel):
    time: float = Field(ge=0)
    joints: list[list[float]] | None = None
    # Optional per-frame image-space landmarks [x, y, visibility] for the
    # video overlay (x right, y down, origin top-left, values in [0, 1]).
    landmarks2d: list[list[float]] | None = None


class AnimationResponse(BaseModel):
    fps: float = Field(gt=0)
    sourceFps: float = Field(gt=0)
    frameCount: int = Field(gt=0)
    duration: float = Field(ge=0)
    jointNames: list[str]
    bones: list[list[int]]
    coordinateSystem: str
    frames: list[FrameData]


class ErrorResponse(BaseModel):
    detail: str