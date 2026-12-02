import asyncio
import json
import logging
from typing import Callable
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.security import decode_access_token
from app.db.database import SessionLocal, get_db
from app.models.user import User
from app.schemas.notification import (
    NotificationDeliveryResponse,
    NotificationDetailResponse,
    NotificationEventType,
    NotificationListResponse,
    NotificationReadAllResponse,
    NotificationResponse,
    NotificationUnreadCountResponse,
)
from app.services.notification_service import (
    get_notification_by_id_service,
    get_unread_notifications_count_service,
    list_deliveries_for_event_service,
    list_notifications_service,
    mark_all_notifications_as_read_service,
    mark_notification_as_read_service,
)
from app.services.notification_websocket import notification_manager
from app.services.rate_limit import AUTHENTICATED_POLICY, enforce_current_user_rate_limit


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/v1/notifications",
    tags=["Notifications"],
)

authenticated_rate_limit = Depends(
    enforce_current_user_rate_limit(AUTHENTICATED_POLICY)
)


def get_websocket_auth_session_factory() -> Callable[[], Session]:
    return SessionLocal


def _authenticate_websocket_user(
    token: str,
    session_factory: Callable[[], Session],
) -> UUID:
    claimed_user_id = decode_access_token(token)
    db = session_factory()
    lookup_failed = False

    try:
        if db.get(User, claimed_user_id) is None:
            lookup_failed = True
            raise ValueError("Unknown user")
        return claimed_user_id
    except ValueError:
        lookup_failed = True
        raise
    except Exception as exc:
        lookup_failed = True
        logger.exception("Notification WebSocket authentication lookup failed")
        raise RuntimeError("Authentication database lookup failed") from exc
    finally:
        try:
            db.close()
        except Exception as exc:
            logger.exception("Notification WebSocket authentication session close failed")
            if not lookup_failed:
                raise RuntimeError(
                    "Authentication database session close failed"
                ) from exc


async def _close_websocket(
    websocket: WebSocket,
    *,
    code: int,
    reason: str,
) -> None:
    try:
        await websocket.close(code=code, reason=reason)
    except Exception:
        pass


@router.websocket("/ws")
async def notifications_websocket(
    websocket: WebSocket,
    session_factory: Callable[[], Session] = Depends(
        get_websocket_auth_session_factory
    ),
):
    origin = websocket.headers.get("origin")
    allowed_origins = settings.comma_list(settings.allowed_origins)
    if origin and origin not in allowed_origins:
        await _close_websocket(websocket, code=1008, reason="Origin not allowed")
        return

    await websocket.accept()
    connection = None

    try:
        message = await asyncio.wait_for(
            websocket.receive(),
            timeout=settings.notification_ws_auth_timeout_seconds,
        )
        if message.get("type") == "websocket.disconnect":
            return
        if message.get("type") != "websocket.receive":
            await _close_websocket(websocket, code=4400, reason="Malformed auth message")
            return

        text = message.get("text")
        if not isinstance(text, str):
            await _close_websocket(websocket, code=4400, reason="Malformed auth message")
            return

        if len(text.encode("utf-8")) > settings.notification_ws_max_message_bytes:
            await _close_websocket(websocket, code=4409, reason="Message too large")
            return

        try:
            payload = json.loads(text)
        except (TypeError, ValueError):
            await _close_websocket(websocket, code=4400, reason="Malformed auth message")
            return

        token = payload.get("token") if isinstance(payload, dict) else None
        if (
            not isinstance(payload, dict)
            or payload.get("type") != "auth"
            or not isinstance(token, str)
            or not token.strip()
        ):
            await _close_websocket(websocket, code=4400, reason="Malformed auth message")
            return

        try:
            user_id = _authenticate_websocket_user(token, session_factory)
        except ValueError:
            await _close_websocket(websocket, code=4401, reason="Authentication failed")
            return
        except RuntimeError:
            await _close_websocket(websocket, code=1011, reason="Internal error")
            return

        connection = await notification_manager.register(
            user_id,
            websocket,
            initial_messages=[{"type": "auth_ok"}],
        )
        if connection is None:
            await _close_websocket(websocket, code=1013, reason="Connection limit reached")
            return

        await notification_manager.serve_connection(connection)

    except asyncio.TimeoutError:
        await _close_websocket(websocket, code=4408, reason="Authentication timeout")
    except RuntimeError:
        logger.exception("Notification WebSocket runtime failure")
        await _close_websocket(websocket, code=1011, reason="Internal error")
    except Exception:
        logger.exception("Notification WebSocket connection failed")
        await _close_websocket(websocket, code=1011, reason="Internal error")
    finally:
        if connection is not None:
            try:
                await notification_manager.close_connection(
                    connection,
                    code=1000,
                    reason="Connection closed",
                )
            except Exception:
                logger.exception("Notification WebSocket cleanup failed")


@router.get(
    "/",
    response_model=NotificationListResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
    },
)
def get_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    event_type_filter: NotificationEventType | None = Query(
        default=None, alias="event_type"
    ),
    monitor_id: UUID | None = Query(default=None),
    incident_id: UUID | None = Query(default=None),
    _rate_limit: None = authenticated_rate_limit,
):
    events, total = list_notifications_service(
        db=db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
        event_type=event_type_filter,
        monitor_id=monitor_id,
        incident_id=incident_id,
    )

    return {
        "items": events,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/unread-count",
    response_model=NotificationUnreadCountResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
    },
)
def get_unread_notifications_count(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    return {
        "unread_count": get_unread_notifications_count_service(
            db=db,
            user_id=current_user.id,
        )
    }


@router.post(
    "/read-all",
    response_model=NotificationReadAllResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
    },
)
def mark_all_notifications_as_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    return {
        "updated_count": mark_all_notifications_as_read_service(
            db=db,
            user_id=current_user.id,
        )
    }


@router.get(
    "/{notification_id}",
    response_model=NotificationDetailResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Notification not found or not owned by the current user"
        },
    },
)
def get_notification_by_id(
    notification_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    event = get_notification_by_id_service(
        db=db,
        notification_id=notification_id,
        user_id=current_user.id,
    )
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )

    deliveries = list_deliveries_for_event_service(
        db=db,
        event_id=event.id,
        user_id=current_user.id,
    )
    return {
        "id": event.id,
        "monitor_id": event.monitor_id,
        "incident_id": event.incident_id,
        "event_type": event.event_type,
        "created_at": event.created_at,
        "monitor_name": event.monitor_name,
        "failure_reason": event.failure_reason,
        "read_at": event.read_at,
        "deliveries": [
            NotificationDeliveryResponse.model_validate(delivery)
            for delivery in deliveries
        ],
    }


@router.post(
    "/{notification_id}/read",
    response_model=NotificationResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Notification not found or not owned by the current user"
        },
    },
)
def mark_notification_as_read(
    notification_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    event = mark_notification_as_read_service(
        db=db,
        notification_id=notification_id,
        user_id=current_user.id,
    )
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )
    return event
