from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.incident import (
    IncidentListResponse,
    IncidentResponse,
    IncidentStatus,
    IncidentTimelineResponse,
)
from app.services.incident_service import (
    get_incident_by_id_service,
    list_incidents_service,
)
from app.services.incident_timeline_service import get_incident_timeline_service
from app.services.rate_limit import AUTHENTICATED_POLICY, enforce_current_user_rate_limit


router = APIRouter(
    prefix="/api/v1/incidents",
    tags=["Incidents"],
    dependencies=[Depends(enforce_current_user_rate_limit(AUTHENTICATED_POLICY))],
)


@router.get(
    "/",
    response_model=IncidentListResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
    },
)
def get_incidents(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: IncidentStatus | None = Query(default=None, alias="status"),
):
    incidents, total = list_incidents_service(
        db=db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
        status=status_filter,
    )

    return {
        "items": incidents,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/{incident_id}",
    response_model=IncidentResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Incident not found or not owned by the current user"
        },
    },
)
def get_incident_by_id(
    incident_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    incident = get_incident_by_id_service(
        db=db,
        incident_id=incident_id,
        user_id=current_user.id,
    )

    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )

    return incident


@router.get(
    "/{incident_id}/timeline",
    response_model=IncidentTimelineResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Incident not found or not owned by the current user"
        },
    },
)
def get_incident_timeline(
    incident_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    timeline = get_incident_timeline_service(
        db=db,
        incident_id=incident_id,
        user_id=current_user.id,
    )

    if timeline is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )

    return timeline
