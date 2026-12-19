import logging
from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Depends, Header, HTTPException
from jwt import PyJWKClient

from whypoint.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

AUDIENCE = "authenticated"


@dataclass(frozen=True)
class CurrentUser:
    id: str
    is_anonymous: bool = False


@lru_cache
def _jwk_client_for(url: str) -> PyJWKClient:
    return PyJWKClient(url)


def get_jwk_client(settings: Settings = Depends(get_settings)) -> PyJWKClient | None:
    if settings.supabase_jwks_url:
        return _jwk_client_for(settings.supabase_jwks_url)
    return None


def _unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail="Invalid or missing credentials")


def get_current_user(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    jwk_client: PyJWKClient | None = Depends(get_jwk_client),
) -> CurrentUser:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthorized()

    options = {"require": ["exp", "sub"]}
    try:
        if jwk_client is not None:
            key = jwk_client.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token, key, algorithms=["RS256", "ES256"], audience=AUDIENCE, options=options
            )
        elif settings.supabase_jwt_secret:
            claims = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience=AUDIENCE,
                options=options,
            )
        else:
            logger.error("Neither SUPABASE_JWKS_URL nor SUPABASE_JWT_SECRET is configured")
            raise HTTPException(status_code=500, detail="Authentication is not configured")
    except jwt.PyJWKClientConnectionError as exc:
        # The key server being down is our problem, not a bad login: don't sign users out.
        logger.error("JWKS endpoint unreachable: %s", exc)
        raise HTTPException(status_code=503, detail="Authentication service unavailable") from exc
    except jwt.PyJWTError as exc:
        logger.info("Rejected token: %s", exc)
        raise _unauthorized() from exc

    return CurrentUser(id=str(claims["sub"]), is_anonymous=bool(claims.get("is_anonymous", False)))
