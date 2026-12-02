from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.status_page import (
    PublicStatusPageResponse,
    StatusPageCreate,
    StatusPageListResponse,
    StatusPageResponse,
    StatusPageUpdate,
)
from app.services.rate_limit import (
    AUTHENTICATED_POLICY,
    PUBLIC_STATUS_PAGE_POLICY,
    enforce_current_user_rate_limit,
    enforce_ip_rate_limit,
)
from app.services.status_page_service import (
    InvalidStatusPageMonitorsError,
    StatusPageSlugConflictError,
    build_public_status_page_service,
    create_status_page_service,
    delete_status_page_service,
    get_status_page_service,
    list_status_pages_service,
    public_status_page_cache_ttl_seconds,
    set_status_page_published_service,
    update_status_page_service,
)


router = APIRouter(
    prefix="/api/v1/status-pages",
    tags=["Status pages"],
)

PAGE_NOT_FOUND = "Status page not found"
INVALID_MONITORS = "One or more selected monitors are invalid or unavailable."
SLUG_IN_USE = "Slug is already in use."
MAX_INCIDENT_OFFSET = 10_000

authenticated_rate_limit = Depends(
    enforce_current_user_rate_limit(AUTHENTICATED_POLICY)
)


@router.get(
    "/public/{slug}",
    response_model=PublicStatusPageResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": PAGE_NOT_FOUND},
    },
)
def get_public_status_page(
    slug: str,
    request: Request,
    response: Response,
    incident_limit: int = Query(default=10, ge=1, le=100),
    incident_offset: int = Query(default=0, ge=0, le=MAX_INCIDENT_OFFSET),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(enforce_ip_rate_limit(PUBLIC_STATUS_PAGE_POLICY)),
):
    cache_control = (
        f"public, max-age={public_status_page_cache_ttl_seconds()}, "
        "must-revalidate"
    )
    snapshot = build_public_status_page_service(
        db=db,
        slug=slug,
        incident_limit=incident_limit,
        incident_offset=incident_offset,
    )
    if snapshot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=PAGE_NOT_FOUND,
            headers={"Cache-Control": "no-store"},
        )

    headers = {"Cache-Control": cache_control}
    expected_etag = f'"{snapshot.etag}"' if snapshot.etag else None
    if expected_etag:
        headers["ETag"] = expected_etag
    response.headers.update(headers)

    if expected_etag and request.headers.get("if-none-match") == expected_etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)

    return snapshot.page


@router.get(
    "/",
    response_model=StatusPageListResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
    },
)
def list_status_pages(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _rate_limit: None = authenticated_rate_limit,
):
    return list_status_pages_service(
        db=db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/",
    response_model=StatusPageResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_409_CONFLICT: {"description": SLUG_IN_USE},
        422: {"description": INVALID_MONITORS},
    },
)
def create_status_page(
    status_page: StatusPageCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    try:
        return create_status_page_service(
            db=db,
            payload=status_page,
            user_id=current_user.id,
        )
    except StatusPageSlugConflictError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=SLUG_IN_USE,
        )
    except InvalidStatusPageMonitorsError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=INVALID_MONITORS,
        )


@router.get(
    "/{status_page_id}",
    response_model=StatusPageResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {"description": PAGE_NOT_FOUND},
    },
)
def get_status_page(
    status_page_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    page = get_status_page_service(
        db=db,
        status_page_id=status_page_id,
        user_id=current_user.id,
    )
    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=PAGE_NOT_FOUND,
        )
    return page


@router.patch(
    "/{status_page_id}",
    response_model=StatusPageResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {"description": PAGE_NOT_FOUND},
        status.HTTP_409_CONFLICT: {"description": SLUG_IN_USE},
        422: {"description": INVALID_MONITORS},
    },
)
def update_status_page(
    status_page_id: UUID,
    status_page_update: StatusPageUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    try:
        page = update_status_page_service(
            db=db,
            status_page_id=status_page_id,
            payload=status_page_update,
            user_id=current_user.id,
        )
    except StatusPageSlugConflictError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=SLUG_IN_USE,
        )
    except InvalidStatusPageMonitorsError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=INVALID_MONITORS,
        )

    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=PAGE_NOT_FOUND,
        )
    return page


@router.delete(
    "/{status_page_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {"description": PAGE_NOT_FOUND},
    },
)
def delete_status_page(
    status_page_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    deleted = delete_status_page_service(
        db=db,
        status_page_id=status_page_id,
        user_id=current_user.id,
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=PAGE_NOT_FOUND,
        )

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{status_page_id}/publish",
    response_model=StatusPageResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {"description": PAGE_NOT_FOUND},
    },
)
def publish_status_page(
    status_page_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    page = set_status_page_published_service(
        db=db,
        status_page_id=status_page_id,
        user_id=current_user.id,
        is_published=True,
    )
    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=PAGE_NOT_FOUND,
        )
    return page


@router.post(
    "/{status_page_id}/unpublish",
    response_model=StatusPageResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Missing, invalid, or expired bearer token"
        },
        status.HTTP_404_NOT_FOUND: {"description": PAGE_NOT_FOUND},
    },
)
def unpublish_status_page(
    status_page_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = authenticated_rate_limit,
):
    page = set_status_page_published_service(
        db=db,
        status_page_id=status_page_id,
        user_id=current_user.id,
        is_published=False,
    )
    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=PAGE_NOT_FOUND,
        )
    return page
