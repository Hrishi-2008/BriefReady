"""Review API endpoints (POST /api/v1/reviews)."""

from fastapi import APIRouter, Depends, Request

from app.schemas import ErrorResponse, ReviewRequest, ReviewResponse
from app.services.review_service import ReviewService

router = APIRouter(prefix="/api/v1", tags=["reviews"])


def get_review_service(request: Request) -> ReviewService:
    """Resolve the request-scoped ReviewService dependency from app state."""
    return request.app.state.review_service


@router.post(
    "/reviews",
    response_model=ReviewResponse,
    responses={
        400: {"model": ErrorResponse, "description": "Invalid request or privacy block"},
        413: {"model": ErrorResponse, "description": "Payload too large"},
        422: {"model": ErrorResponse, "description": "Validation error"},
        502: {"model": ErrorResponse, "description": "LLM returned invalid JSON or schema"},
        503: {"model": ErrorResponse, "description": "LLM not configured or unreachable"},
        504: {"model": ErrorResponse, "description": "Processing timeout"},
        500: {"model": ErrorResponse, "description": "Internal error"},
    },
)
async def create_review(
    payload: ReviewRequest,
    request: Request,
    service: ReviewService = Depends(get_review_service),  # noqa: B008
) -> ReviewResponse:
    """Accept one approved project request and return a temporary, revision-bound review run."""
    correlation_id: str = request.state.correlation_id
    return await service.create_review(payload, correlation_id=correlation_id)
