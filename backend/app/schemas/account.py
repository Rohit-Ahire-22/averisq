from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class EmailStatusResponse(BaseModel):
    email: str
    email_verified: bool
    email_verified_at: datetime | None
    pending_email: str | None


class EmailPreferencesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    master_enabled: bool
    incident_opened_enabled: bool
    incident_resolved_enabled: bool


class EmailPreferencesUpdate(BaseModel):
    master_enabled: bool
    incident_opened_enabled: bool
    incident_resolved_enabled: bool


class EmailChangeRequest(BaseModel):
    new_email: EmailStr


class EmailVerificationConfirm(BaseModel):
    token: str = Field(min_length=1, max_length=512)


class EmailRequestAccepted(BaseModel):
    message: str = (
        "If the request is valid, a verification email has been sent."
    )


class EmailVerificationResult(BaseModel):
    verified: bool
    email: str


class EmailPreferencesUpdated(BaseModel):
    master_enabled: bool
    incident_opened_enabled: bool
    incident_resolved_enabled: bool
