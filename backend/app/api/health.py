import logging

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.db.database import check_database_connectivity

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Health"])


@router.get("/health/live")
def liveness() -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "ok"},
    )


@router.get("/health/ready")
def readiness(
    database_available: bool = Depends(check_database_connectivity),
) -> JSONResponse:
    if not database_available:
        logger.warning("Readiness check failed: database unavailable")

        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "unavailable",
                "detail": "Service unavailable",
            },
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "ready"},
    )
