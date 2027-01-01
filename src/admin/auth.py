import secrets

from fastapi import Header, HTTPException, status

from src.config import settings


async def require_admin_token(
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> None:
    configured = settings.ADMIN_API_TOKEN
    if not configured:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "ADMIN_API_TOKEN is not configured"
        )
    scheme, _, token = (authorization or "").partition(" ")
    bearer = token.strip() if scheme.lower() == "bearer" else ""
    presented = (x_admin_token or "").strip() or bearer
    if not presented or not secrets.compare_digest(presented, configured):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid or missing admin token",
            headers={"WWW-Authenticate": "Bearer"},
        )
