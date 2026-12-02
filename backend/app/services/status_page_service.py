import hashlib
import logging
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import NamedTuple
from uuid import UUID, uuid4

from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.quotas import lock_user_quota, raise_if_over_quota
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.status_page import StatusPage, status_page_monitors
from app.schemas.analytics import AnalyticsRange, DashboardAnalyticsResponse
from app.schemas.status_page import (
    PublicIncidentTimelineEvent,
    PublicStatusIncident,
    PublicStatusMonitor,
    PublicStatusPageResponse,
    StatusPageCreate,
    StatusPageListResponse,
    StatusPageMonitorSummary,
    StatusPageResponse,
    StatusPageUpdate,
    normalize_slug,
)
from app.services.analytics_service import get_dashboard_analytics_service


logger = logging.getLogger(__name__)


class PublicStatusPageSnapshot(NamedTuple):
    page: PublicStatusPageResponse
    etag: str


_PUBLIC_PAGE_CACHE: OrderedDict[
    tuple[str, int, int], tuple[float, PublicStatusPageSnapshot]
] = OrderedDict()
_PUBLIC_PAGE_CACHE_LOCK = threading.Lock()
_PUBLIC_PAGE_CACHE_MAX_ENTRIES = 512
_STALE_CHECK_GRACE_FACTOR = 2
_PUBLIC_STATUS_FRESHNESS_WINDOW_SECONDS = 30


def public_status_page_cache_ttl_seconds() -> int:
    return min(
        _PUBLIC_STATUS_FRESHNESS_WINDOW_SECONDS,
        max(0, settings.status_page_cache_ttl_seconds),
    )


def _monotonic() -> float:
    return time.monotonic()


def _prune_public_status_page_cache(now: float) -> None:
    expired = [
        key
        for key, (expires_at, _) in _PUBLIC_PAGE_CACHE.items()
        if expires_at <= now
    ]
    for key in expired:
        _PUBLIC_PAGE_CACHE.pop(key, None)


def invalidate_public_status_page_cache(slug: str | None = None) -> None:
    with _PUBLIC_PAGE_CACHE_LOCK:
        if slug is None:
            _PUBLIC_PAGE_CACHE.clear()
            return
        normalized = normalize_slug(slug)
        for key in list(_PUBLIC_PAGE_CACHE):
            if key[0] == normalized:
                _PUBLIC_PAGE_CACHE.pop(key, None)


def invalidate_public_status_page_cache_for_monitor(
    db: Session, monitor_id: UUID
) -> None:
    scalars = getattr(db, "scalars", None)
    if scalars is None:
        invalidate_public_status_page_cache()
        return
    try:
        slugs = scalars(
            select(StatusPage.slug)
            .join(
                status_page_monitors,
                status_page_monitors.c.status_page_id == StatusPage.id,
            )
            .where(status_page_monitors.c.monitor_id == monitor_id)
            .distinct()
        ).all()
    except Exception:
        logger.exception("Failed to resolve status pages for monitor %s", monitor_id)
        try:
            db.rollback()
        except Exception:
            logger.exception(
                "Failed to roll back after status page cache lookup failure"
            )
        invalidate_public_status_page_cache()
        return

    for slug in slugs:
        invalidate_public_status_page_cache(slug)


class InvalidStatusPageMonitorsError(Exception):
    pass


class StatusPageSlugConflictError(Exception):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _latest_check_times(
    db: Session,
    selected_ids: list[UUID],
) -> dict[UUID, datetime | None]:
    rows = db.execute(
        select(
            MonitorResult.monitor_id,
            func.max(MonitorResult.checked_at),
        )
        .where(MonitorResult.monitor_id.in_(selected_ids))
        .group_by(MonitorResult.monitor_id)
    ).all()
    return {row[0]: _as_utc(row[1]) for row in rows}


def _get_owned_page(
    db: Session,
    status_page_id: UUID,
    user_id: UUID,
) -> StatusPage | None:
    statement = select(StatusPage).where(
        StatusPage.id == status_page_id,
        StatusPage.user_id == user_id,
    )
    return db.scalar(statement)


def _validate_monitor_ids(
    db: Session,
    monitor_ids: list[UUID],
    user_id: UUID,
) -> list[UUID]:
    unique_ids = list(dict.fromkeys(monitor_ids))
    if not unique_ids:
        return unique_ids

    statement = select(Monitor.id).where(
        Monitor.id.in_(unique_ids),
        Monitor.user_id == user_id,
    )
    found_ids = set(db.scalars(statement).all())

    if found_ids != set(unique_ids):
        raise InvalidStatusPageMonitorsError()

    return unique_ids


def _slug_exists(
    db: Session,
    slug: str,
    *,
    status_page_id: UUID | None = None,
) -> bool:
    statement = select(StatusPage.id).where(StatusPage.slug == slug)
    if status_page_id is not None:
        statement = statement.where(StatusPage.id != status_page_id)
    return db.scalar(statement) is not None


def _commit(db: Session, page: StatusPage) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise StatusPageSlugConflictError() from exc

    db.refresh(page)


def _selected_monitors(
    db: Session,
    page_id: UUID,
    user_id: UUID,
) -> list[tuple[UUID, str]]:
    statement = (
        select(Monitor.id, Monitor.name)
        .join(
            status_page_monitors,
            status_page_monitors.c.monitor_id == Monitor.id,
        )
        .where(
            status_page_monitors.c.status_page_id == page_id,
            Monitor.user_id == user_id,
        )
        .distinct()
        .order_by(Monitor.name, Monitor.id)
    )
    return [(row[0], row[1]) for row in db.execute(statement).all()]


def _replace_selected_monitors(
    db: Session,
    page_id: UUID,
    monitor_ids: list[UUID],
) -> None:
    db.execute(
        delete(status_page_monitors).where(
            status_page_monitors.c.status_page_id == page_id
        )
    )
    if monitor_ids:
        db.execute(
            insert(status_page_monitors),
            [
                {
                    "status_page_id": page_id,
                    "monitor_id": monitor_id,
                }
                for monitor_id in monitor_ids
            ],
        )


def _management_response(
    db: Session,
    page: StatusPage,
    analytics: DashboardAnalyticsResponse,
) -> StatusPageResponse:
    health_by_id = {item.monitor_id: item for item in analytics.monitors}
    selected = _selected_monitors(db, page.id, page.user_id)

    summaries: list[StatusPageMonitorSummary] = []
    for monitor_id, name in selected:
        health = health_by_id.get(monitor_id)
        insufficient_history = (
            health.insufficient_history if health is not None else True
        )
        summaries.append(
            StatusPageMonitorSummary(
                monitor_id=monitor_id,
                name=name,
                health=health.health if health is not None else "no_data",
                last_check_at=health.last_check_at if health is not None else None,
                uptime_percentage=(
                    None
                    if insufficient_history or health is None
                    else health.uptime_percentage
                ),
            )
        )

    return StatusPageResponse(
        id=page.id,
        name=page.name,
        description=page.description,
        slug=page.slug,
        is_published=page.is_published,
        public_path=f"/status/{page.slug}",
        selected_monitors=summaries,
        created_at=page.created_at,
        updated_at=page.updated_at,
    )


def create_status_page_service(
    db: Session,
    payload: StatusPageCreate,
    user_id: UUID,
) -> StatusPageResponse:
    lock_user_quota(db, user_id, "status_pages")
    used = db.scalar(
        select(func.count())
        .select_from(StatusPage)
        .where(StatusPage.user_id == user_id)
    ) or 0
    if used >= settings.max_status_pages_per_user:
        db.rollback()
        raise_if_over_quota(
            resource="status_pages",
            used=used,
            limit=settings.max_status_pages_per_user,
            message=(
                "Status page quota reached: "
                f"{used} of {settings.max_status_pages_per_user} status pages "
                "are in use. Delete a status page to create another."
            ),
        )

    if _slug_exists(db, payload.slug):
        raise StatusPageSlugConflictError()

    monitor_ids = _validate_monitor_ids(db, payload.monitor_ids, user_id)

    page = StatusPage(
        id=uuid4(),
        user_id=user_id,
        name=payload.name,
        description=payload.description,
        slug=payload.slug,
        is_published=payload.is_published,
        updated_at=_utcnow(),
    )
    db.add(page)
    db.flush()
    _replace_selected_monitors(db, page.id, monitor_ids)
    _commit(db, page)
    invalidate_public_status_page_cache(page.slug)

    analytics = get_dashboard_analytics_service(db, user_id, AnalyticsRange.DAY)
    return _management_response(db, page, analytics)


def get_status_page_service(
    db: Session,
    status_page_id: UUID,
    user_id: UUID,
) -> StatusPageResponse | None:
    page = _get_owned_page(db, status_page_id, user_id)
    if page is None:
        return None

    analytics = get_dashboard_analytics_service(db, user_id, AnalyticsRange.DAY)
    return _management_response(db, page, analytics)


def list_status_pages_service(
    db: Session,
    user_id: UUID,
    limit: int,
    offset: int,
) -> StatusPageListResponse:
    total = db.scalar(
        select(func.count())
        .select_from(StatusPage)
        .where(StatusPage.user_id == user_id)
    )

    pages = db.scalars(
        select(StatusPage)
        .where(StatusPage.user_id == user_id)
        .order_by(StatusPage.created_at.desc(), StatusPage.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    analytics = (
        get_dashboard_analytics_service(db, user_id, AnalyticsRange.DAY)
        if pages
        else None
    )
    return StatusPageListResponse(
        items=[
            _management_response(db, page, analytics)
            for page in pages
        ],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


def update_status_page_service(
    db: Session,
    status_page_id: UUID,
    payload: StatusPageUpdate,
    user_id: UUID,
) -> StatusPageResponse | None:
    page = _get_owned_page(db, status_page_id, user_id)
    if page is None:
        return None

    old_slug = page.slug
    update_data = payload.model_dump(exclude_unset=True)

    new_slug = update_data.get("slug")
    if new_slug is not None and new_slug != page.slug:
        if _slug_exists(db, new_slug, status_page_id=page.id):
            raise StatusPageSlugConflictError()

    monitor_ids = None
    if update_data.get("monitor_ids") is not None:
        monitor_ids = _validate_monitor_ids(db, update_data["monitor_ids"], user_id)

    for field in ("name", "description", "slug", "is_published"):
        value = update_data.get(field)
        if value is not None:
            setattr(page, field, value)

    if monitor_ids is not None:
        _replace_selected_monitors(db, page.id, monitor_ids)

    page.updated_at = _utcnow()
    _commit(db, page)
    invalidate_public_status_page_cache(old_slug)
    invalidate_public_status_page_cache(page.slug)

    analytics = get_dashboard_analytics_service(db, user_id, AnalyticsRange.DAY)
    return _management_response(db, page, analytics)


def delete_status_page_service(
    db: Session,
    status_page_id: UUID,
    user_id: UUID,
) -> bool:
    page = _get_owned_page(db, status_page_id, user_id)
    if page is None:
        return False

    db.execute(
        delete(status_page_monitors).where(
            status_page_monitors.c.status_page_id == page.id
        )
    )
    db.delete(page)
    db.commit()
    invalidate_public_status_page_cache(page.slug)
    return True


def set_status_page_published_service(
    db: Session,
    status_page_id: UUID,
    user_id: UUID,
    is_published: bool,
) -> StatusPageResponse | None:
    page = _get_owned_page(db, status_page_id, user_id)
    if page is None:
        return None

    page.is_published = is_published
    page.updated_at = _utcnow()
    _commit(db, page)
    invalidate_public_status_page_cache(page.slug)

    analytics = get_dashboard_analytics_service(db, user_id, AnalyticsRange.DAY)
    return _management_response(db, page, analytics)


def _public_incident(incident: Incident, monitor_name: str) -> PublicStatusIncident:
    timeline = [
        PublicIncidentTimelineEvent(
            kind="opened",
            occurred_at=incident.opened_at,
            title="Incident opened",
        )
    ]
    if incident.status == "RESOLVED" and incident.resolved_at is not None:
        timeline.append(
            PublicIncidentTimelineEvent(
                kind="resolved",
                occurred_at=incident.resolved_at,
                title="Incident resolved",
            )
        )

    return PublicStatusIncident(
        monitor_name=monitor_name,
        status=incident.status,
        opened_at=incident.opened_at,
        resolved_at=incident.resolved_at,
        timeline=timeline,
    )


def _overall_status(healths: list[str]) -> str:
    if not healths:
        return "no_monitors"
    if "unhealthy" in healths:
        return "outage"
    if "degraded" in healths:
        return "degraded"
    if "paused" in healths:
        return "paused"
    if "no_data" in healths:
        return "no_data"
    return "operational"


def _public_freshness(selected, latest_check_by_id, monitor_config_by_id, now) -> tuple[datetime | None, bool]:
    check_times: list[datetime] = []
    is_stale = False

    for monitor_id, _ in selected:
        last_check_at = latest_check_by_id.get(monitor_id)
        if last_check_at is None:
            continue

        check_times.append(last_check_at)

        config = monitor_config_by_id.get(monitor_id)
        if config is None or config[0] != "active":
            continue

        interval_seconds = config[1]
        if interval_seconds is None or interval_seconds <= 0:
            continue

        age_seconds = (now - last_check_at).total_seconds()
        if age_seconds > interval_seconds * _STALE_CHECK_GRACE_FACTOR:
            is_stale = True

    return (max(check_times) if check_times else None), is_stale


def build_public_status_page_service(
    db: Session,
    slug: str,
    incident_limit: int,
    incident_offset: int,
) -> PublicStatusPageSnapshot | None:
    cache_key = (normalize_slug(slug), incident_limit, incident_offset)
    now = _monotonic()
    with _PUBLIC_PAGE_CACHE_LOCK:
        _prune_public_status_page_cache(now)
        cached = _PUBLIC_PAGE_CACHE.get(cache_key)
        if cached is not None:
            _PUBLIC_PAGE_CACHE.move_to_end(cache_key)
            snapshot = cached[1]
            return PublicStatusPageSnapshot(
                page=snapshot.page.model_copy(deep=True),
                etag=snapshot.etag,
            )

    page = _build_public_status_page_uncached(
        db, slug, incident_limit, incident_offset
    )
    if page is None:
        return None

    snapshot = PublicStatusPageSnapshot(
        page=page.model_copy(deep=True),
        etag=hashlib.sha256(page.model_dump_json().encode("utf-8")).hexdigest(),
    )
    inserted_at = _monotonic()
    with _PUBLIC_PAGE_CACHE_LOCK:
        _prune_public_status_page_cache(inserted_at)
        _PUBLIC_PAGE_CACHE[cache_key] = (
            inserted_at + public_status_page_cache_ttl_seconds(),
            snapshot,
        )
        _PUBLIC_PAGE_CACHE.move_to_end(cache_key)
        while len(_PUBLIC_PAGE_CACHE) > _PUBLIC_PAGE_CACHE_MAX_ENTRIES:
            _PUBLIC_PAGE_CACHE.popitem(last=False)
    return PublicStatusPageSnapshot(
        page=snapshot.page.model_copy(deep=True),
        etag=snapshot.etag,
    )


def _build_public_status_page_uncached(
    db: Session,
    slug: str,
    incident_limit: int,
    incident_offset: int,
) -> PublicStatusPageResponse | None:
    """Build the anonymous status page projection.

    Overall status precedence: no selected monitors -> ``no_monitors``; otherwise
    any unhealthy monitor -> ``outage``; else any degraded monitor -> ``degraded``;
    else any paused monitor -> ``paused``; else any monitor without data ->
    ``no_data``; otherwise ``operational``.

    ``last_updated_at`` is the status-page configuration timestamp;
    ``generated_at`` records when this projection was produced;
    ``last_check_at`` carries the newest individual monitor check and
    ``is_stale`` reports checks running past their expected interval.
    """
    generated_at = _utcnow()
    page = db.scalar(
        select(StatusPage).where(
            StatusPage.slug == normalize_slug(slug),
            StatusPage.is_published.is_(True),
        )
    )
    if page is None:
        return None

    selected = _selected_monitors(db, page.id, page.user_id)
    selected_ids = [monitor_id for monitor_id, _ in selected]
    names_by_id = dict(selected)

    if not selected_ids:
        return PublicStatusPageResponse(
            name=page.name,
            description=page.description,
            slug=page.slug,
            is_published=page.is_published,
            overall_status="no_monitors",
            last_updated_at=page.updated_at,
            generated_at=generated_at,
            last_check_at=None,
            is_stale=False,
            monitors=[],
            incidents=[],
            incident_total=0,
            incident_limit=incident_limit,
            incident_offset=incident_offset,
        )

    analytics = get_dashboard_analytics_service(
        db, page.user_id, AnalyticsRange.DAY
    )
    health_by_id = {item.monitor_id: item for item in analytics.monitors}
    latest_check_by_id = _latest_check_times(db, selected_ids)

    last_successful_rows = db.execute(
        select(
            MonitorResult.monitor_id,
            func.max(MonitorResult.checked_at),
        )
        .where(
            MonitorResult.monitor_id.in_(selected_ids),
            MonitorResult.is_success.is_(True),
        )
        .group_by(MonitorResult.monitor_id)
    ).all()
    last_success_by_id = dict(last_successful_rows)

    monitor_config_by_id = {
        row[0]: (row[1], row[2])
        for row in db.execute(
            select(Monitor.id, Monitor.status, Monitor.interval).where(
                Monitor.id.in_(selected_ids)
            )
        ).all()
    }

    monitors: list[PublicStatusMonitor] = []
    healths: list[str] = []
    for monitor_id, name in selected:
        health = health_by_id.get(monitor_id)
        insufficient_history = (
            health.insufficient_history if health is not None else True
        )
        monitor_health = health.health if health is not None else "no_data"
        healths.append(monitor_health)
        monitors.append(
            PublicStatusMonitor(
                name=name,
                health=monitor_health,
                last_check_at=latest_check_by_id.get(monitor_id),
                last_successful_check_at=last_success_by_id.get(monitor_id),
                uptime_percentage=(
                    None
                    if insufficient_history or health is None
                    else health.uptime_percentage
                ),
                insufficient_history=insufficient_history,
            )
        )

    last_check_at, is_stale = _public_freshness(
        selected, latest_check_by_id, monitor_config_by_id, generated_at
    )

    incident_conditions = [
        Monitor.user_id == page.user_id,
        Incident.monitor_id.in_(selected_ids),
    ]
    incident_total = db.scalar(
        select(func.count())
        .select_from(Incident)
        .join(Monitor, Incident.monitor_id == Monitor.id)
        .where(*incident_conditions)
    )

    incident_rows = db.execute(
        select(Incident, Monitor.name)
        .join(Monitor, Incident.monitor_id == Monitor.id)
        .where(*incident_conditions)
        .order_by(Incident.opened_at.desc(), Incident.id.desc())
        .limit(incident_limit)
        .offset(incident_offset)
    ).all()
    incidents = [
        _public_incident(row[0], names_by_id[row[0].monitor_id])
        for row in incident_rows
    ]

    return PublicStatusPageResponse(
        name=page.name,
        description=page.description,
        slug=page.slug,
        is_published=page.is_published,
        overall_status=_overall_status(healths),
        last_updated_at=page.updated_at,
        generated_at=generated_at,
        last_check_at=last_check_at,
        is_stale=is_stale,
        monitors=monitors,
        incidents=incidents,
        incident_total=incident_total or 0,
        incident_limit=incident_limit,
        incident_offset=incident_offset,
    )
