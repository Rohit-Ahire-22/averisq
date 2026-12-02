from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.analytics import (
    AnalyticsRange,
    DashboardAnalyticsResponse,
    MonitorAnalyticsResponse,
    RecentChecksResponse,
)
from app.services.rate_limit import ANALYTICS_POLICY, enforce_current_user_rate_limit
from app.services.analytics_service import (
    get_dashboard_analytics_service,
    get_monitor_analytics_service,
    get_recent_checks_service,
)


router = APIRouter(
    prefix="/api/v1/analytics",
    tags=["Analytics"],
)


@router.get(
    "/dashboard",
    response_model=DashboardAnalyticsResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
    },
)
def get_dashboard_analytics(
    range: AnalyticsRange = Query(default=AnalyticsRange.DAY),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(enforce_current_user_rate_limit(ANALYTICS_POLICY)),
):
    return get_dashboard_analytics_service(
        db=db,
        user_id=current_user.id,
        range_key=range,
    )


@router.get(
    "/monitors/{monitor_id}",
    response_model=MonitorAnalyticsResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Monitor not found for the authenticated user"
        },
    },
)
def get_monitor_analytics(
    monitor_id: UUID,
    range: AnalyticsRange = Query(default=AnalyticsRange.DAY),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(enforce_current_user_rate_limit(ANALYTICS_POLICY)),
):
    analytics = get_monitor_analytics_service(
        db=db,
        user_id=current_user.id,
        monitor_id=monitor_id,
        range_key=range,
    )

    if analytics is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found",
        )

    return analytics


@router.get(
    "/recent-checks",
    response_model=RecentChecksResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
    },
)
def get_recent_checks(
    limit: int = Query(default=50, ge=1, le=100),
    monitor_id: UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(enforce_current_user_rate_limit(ANALYTICS_POLICY)),
):
    return get_recent_checks_service(
        db=db,
        user_id=current_user.id,
        limit=limit,
        monitor_id=monitor_id,
    )
