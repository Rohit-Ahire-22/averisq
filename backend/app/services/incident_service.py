from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.monitor import Monitor
from app.schemas.incident import IncidentStatus


def list_incidents_service(
    db: Session,
    user_id: UUID,
    limit: int,
    offset: int,
    status: IncidentStatus | None = None,
    monitor_id: UUID | None = None,
):
    conditions = [Monitor.user_id == user_id]

    if status is not None:
        conditions.append(Incident.status == status)

    if monitor_id is not None:
        conditions.append(Incident.monitor_id == monitor_id)

    count_statement = (
        select(func.count())
        .select_from(Incident)
        .join(Monitor, Incident.monitor_id == Monitor.id)
        .where(*conditions)
    )
    total = db.scalar(count_statement)

    statement = (
        select(Incident)
        .join(Monitor, Incident.monitor_id == Monitor.id)
        .where(*conditions)
        .order_by(Incident.opened_at.desc(), Incident.id.desc())
        .limit(limit)
        .offset(offset)
    )
    incidents = db.scalars(statement).all()

    return incidents, total


def get_incident_by_id_service(
    db: Session,
    incident_id: UUID,
    user_id: UUID,
) -> Incident | None:
    statement = (
        select(Incident)
        .join(Monitor, Incident.monitor_id == Monitor.id)
        .where(
            Incident.id == incident_id,
            Monitor.user_id == user_id,
        )
    )
    return db.scalar(statement)
