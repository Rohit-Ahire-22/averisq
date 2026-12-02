import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.quotas import QuotaExceededError
from app.services.rate_limit import RateLimitStoreUnavailableError

logger = logging.getLogger(__name__)

SAFE_SERVER_ERROR_DETAIL = "Internal server error"


async def unexpected_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    logger.exception(
        "Unhandled exception while processing %s %s",
        request.method,
        request.url.path,
    )

    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": SAFE_SERVER_ERROR_DETAIL},
    )


async def quota_exceeded_handler(
    request: Request,
    exc: QuotaExceededError,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": exc.as_detail()},
    )


async def rate_limit_store_unavailable_handler(
    request: Request,
    exc: RateLimitStoreUnavailableError,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": "Rate limit service unavailable",
            "retry_after": settings.rate_limit_store_unavailable_retry_seconds,
        },
        headers={
            "Retry-After": str(settings.rate_limit_store_unavailable_retry_seconds)
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(QuotaExceededError, quota_exceeded_handler)
    app.add_exception_handler(
        RateLimitStoreUnavailableError, rate_limit_store_unavailable_handler
    )
    app.add_exception_handler(Exception, unexpected_exception_handler)
