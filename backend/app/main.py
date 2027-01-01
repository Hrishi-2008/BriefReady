"""FastAPI application entry point for the BriefReady Stage 02 scaffold."""

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    """Response payload for the liveness health check endpoint."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: str
    service: str
    version: str


app = FastAPI(
    title="BriefReady API",
    version="0.1.0",
    description="Deterministic-first requirement clarification API.",
)


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health_check() -> HealthResponse:
    """Return service liveness metadata without accessing external resources."""
    return HealthResponse(status="ok", service="briefready-api", version=app.version)
