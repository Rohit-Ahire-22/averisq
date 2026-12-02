from pydantic import BaseModel


class OAuthAuthorizeResponse(BaseModel):
    authorization_url: str


class OAuthExchangeRequest(BaseModel):
    code: str


class OAuthExchangeResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
