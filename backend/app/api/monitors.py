
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.deps import get_current_user
from app.core.config import settings
from app.models.user import User

from app.db.database import get_db
from app.schemas.monitor import (
    MonitorCreate,
    MonitorResponse,
    MonitorUpdate,
    MonitorListResponse
)
from app.schemas.monitor_result import (
    MonitorResultDetailResponse,
    MonitorResultListResponse,
    MonitorStatisticsResponse,
    ResultStatusClass,
)
from app.schemas.incident import IncidentListResponse, IncidentStatus
from app.services.incident_service import list_incidents_service
from app.services.monitor_service import (
    create_monitor_service,
    get_all_monitors_service,
    get_monitor_by_id_service,
    update_monitor_service,
    delete_monitor_service
)
from app.services.monitor_result_service import (
    get_monitor_result_detail_service,
    get_monitor_results_service,
    get_monitor_statistics_service
)
from app.services.rate_limit import AUTHENTICATED_POLICY, enforce_current_user_rate_limit


router = APIRouter(
    prefix="/api/v1/monitors",
    tags=["Monitors"],
    dependencies=[Depends(enforce_current_user_rate_limit(AUTHENTICATED_POLICY))],
)


@router.post(
    "/",
    response_model=MonitorResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_409_CONFLICT: {
            "description": "Database constraint conflict"
        },
    },
)
def create_monitor(
    monitor: MonitorCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return create_monitor_service(
            db=db,
            monitor=monitor,
            user_id=current_user.id
        )

    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unable to create monitor due to a database constraint conflict."
        )


@router.get(
    "/",
    response_model=MonitorListResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
    },
)
def get_all_monitors(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0)
):
    monitors, total = get_all_monitors_service(
        db=db,
        user_id=current_user.id,
        limit=limit,
        offset=offset
    )

    return {
        "items": monitors,
        "total": total,
        "limit": limit,
        "offset": offset
    }


@router.get(
    "/{monitor_id}",
    response_model=MonitorResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Monitor not found or not owned by the current user"
        },
    },
)
def get_monitor_by_id(
    monitor_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    monitor = get_monitor_by_id_service(
        db=db,
        monitor_id=monitor_id,
        user_id=current_user.id
    )

    if monitor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found"
        )

    return monitor


@router.get(
    "/{monitor_id}/results",
    response_model=MonitorResultListResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Monitor not found or not owned by the current user"
        },
    },
)
def get_monitor_results(
    monitor_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(
        default=settings.history_default_limit,
        ge=1,
        le=settings.history_max_limit,
    ),
    offset: int = Query(default=0, ge=0),
    is_success: bool | None = Query(default=None),
    status_class: ResultStatusClass | None = Query(default=None),
    checked_after: datetime | None = Query(default=None),
    checked_before: datetime | None = Query(default=None),
):
    result = get_monitor_results_service(
        db=db,
        monitor_id=monitor_id,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
        is_success=is_success,
        status_class=status_class,
        checked_after=checked_after,
        checked_before=checked_before,
    )

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found"
        )

    results, total = result

    return {
        "items": results,
        "total": total,
        "limit": limit,
        "offset": offset
    }


@router.get(
    "/{monitor_id}/results/{result_id}",
    response_model=MonitorResultDetailResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": (
                "Monitor or check result not found or not owned by the current user"
            )
        },
    },
)
def get_monitor_result_detail(
    monitor_id: UUID,
    result_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    detail = get_monitor_result_detail_service(
        db=db,
        monitor_id=monitor_id,
        result_id=result_id,
        user_id=current_user.id,
    )

    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Check result not found",
        )

    return detail


@router.get(
    "/{monitor_id}/statistics",
    response_model=MonitorStatisticsResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Monitor not found or not owned by the current user"
        },
    },
)
def get_monitor_statistics(
    monitor_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    statistics = get_monitor_statistics_service(
        db=db,
        monitor_id=monitor_id,
        user_id=current_user.id,
    )

    if statistics is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found"
        )

    return statistics


@router.get(
    "/{monitor_id}/incidents",
    response_model=IncidentListResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Monitor not found or not owned by the current user"
        },
    },
)
def get_monitor_incidents(
    monitor_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: IncidentStatus | None = Query(default=None, alias="status"),
):
    monitor = get_monitor_by_id_service(
        db=db,
        monitor_id=monitor_id,
        user_id=current_user.id,
    )

    if monitor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found",
        )

    incidents, total = list_incidents_service(
        db=db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
        status=status_filter,
        monitor_id=monitor_id,
    )

    return {
        "items": incidents,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.patch(
    "/{monitor_id}",
    response_model=MonitorResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Monitor not found or not owned by the current user"
        },
        status.HTTP_409_CONFLICT: {
            "description": "Database constraint conflict"
        },
    },
)
def update_monitor(
    monitor_id: UUID,
    monitor_update: MonitorUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        updated_monitor = update_monitor_service(
            db=db,
            monitor_id=monitor_id,
            monitor_update=monitor_update,
            user_id=current_user.id
        )

    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unable to update monitor due to a database constraint conflict."
        )

    if updated_monitor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found"
        )

    return updated_monitor


@router.delete(
    "/{monitor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Monitor not found or not owned by the current user"
        },
    },
)
def delete_monitor(
    monitor_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    deleted = delete_monitor_service(
        db=db,
        monitor_id=monitor_id,
        user_id=current_user.id
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found"
        )

    return Response(status_code=status.HTTP_204_NO_CONTENT)