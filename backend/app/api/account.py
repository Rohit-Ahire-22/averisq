import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.account import (
    EmailChangeRequest,
    EmailPreferencesResponse,
    EmailPreferencesUpdate,
    EmailPreferencesUpdated,
    EmailRequestAccepted,
    EmailStatusResponse,
    EmailVerificationConfirm,
    EmailVerificationResult,
)
from app.services.email_preferences import (
    get_or_create_preferences,
    update_preferences,
)
from app.services.email_verification import (
    VerificationError,
    VerificationRateLimit,
    get_email_status,
    request_verification,
    verify_token,
)
from app.services.rate_limit import AUTHENTICATED_POLICY, enforce_current_user_rate_limit

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/account",
    tags=["Account email"],
    dependencies=[Depends(enforce_current_user_rate_limit(AUTHENTICATED_POLICY))],
)

GENERIC_ACCEPTED = "If the request is valid, a verification email has been sent."


@router.get("/email", response_model=EmailStatusResponse)
def get_email_status_endpoint(
    current_user: User = Depends(get_current_user),
):
    return EmailStatusResponse(**get_email_status(current_user))


@router.get("/email/preferences", response_model=EmailPreferencesResponse)
def get_email_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_or_create_preferences(db, current_user.id)


@router.patch("/email/preferences", response_model=EmailPreferencesUpdated)
def patch_email_preferences(
    payload: EmailPreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    preferences = update_preferences(
        db,
        current_user.id,
        master_enabled=payload.master_enabled,
        incident_opened_enabled=payload.incident_opened_enabled,
        incident_resolved_enabled=payload.incident_resolved_enabled,
    )
    return EmailPreferencesUpdated(
        master_enabled=preferences.master_enabled,
        incident_opened_enabled=preferences.incident_opened_enabled,
        incident_resolved_enabled=preferences.incident_resolved_enabled,
    )


@router.post(
    "/email/verification/request",
    response_model=EmailRequestAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_email_verification(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        request_verification(db, current_user)
    except VerificationRateLimit:
        logger.info("Verification request rate limited for a user")
    except VerificationError:
        logger.info("Verification request rejected")
    return EmailRequestAccepted(message=GENERIC_ACCEPTED)


@router.post(
    "/email/verification/resend",
    response_model=EmailRequestAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
def resend_email_verification(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return request_email_verification(current_user, db)


@router.post(
    "/email/change",
    response_model=EmailRequestAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_email_change(
    payload: EmailChangeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        request_verification(db, current_user, new_email=payload.new_email)
    except VerificationRateLimit:
        logger.info("Email change request rate limited for a user")
    except VerificationError:
        logger.info("Email change request rejected")
    return EmailRequestAccepted(message=GENERIC_ACCEPTED)


@router.post(
    "/email/verification/confirm",
    response_model=EmailVerificationResult,
    responses={
        status.HTTP_400_BAD_REQUEST: {
            "description": "Invalid or expired verification token"
        },
    },
)
def confirm_email_verification(
    payload: EmailVerificationConfirm,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        verified_user = verify_token(
            db,
            payload.token,
            user_id=current_user.id,
        )
    except VerificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return EmailVerificationResult(
        verified=True,
        email=verified_user.email,
    )
