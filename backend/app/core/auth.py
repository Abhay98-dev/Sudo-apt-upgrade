from functools import lru_cache
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.database import Store, db, reads, session, settings
from app.core.metrics import spent
from app.core.models import Membership

DB = Annotated[Store, Depends(session, scope="function")]


class Actor(BaseModel):
    org: UUID
    uid: UUID
    role: str
    restricted: bool

    def require(self, *allowed):
        if self.role not in allowed:
            raise HTTPException(403, "Permission denied")


@lru_cache
def keys():
    return jwt.PyJWKClient(settings.supabase_url + "/auth/v1/.well-known/jwks.json", timeout=4)


def identity(token: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]):
    with spent("auth"):
        return verify(token)


def verify(token):
    try:
        if not settings.supabase_url.startswith("https://"):
            raise HTTPException(503, "Configure Supabase Auth")
        secret = keys().get_signing_key_from_jwt(token.credentials).key
        claims = jwt.decode(
            token.credentials,
            secret,
            algorithms=["ES256", "RS256"],
            issuer=settings.supabase_url + "/auth/v1",
            audience="authenticated",
            options={"require": ["exp", "sub", "iat"]},
        )
        return UUID(claims["sub"]), claims.get("email")
    except (jwt.PyJWTError, ValueError, TypeError):
        raise HTTPException(401, "Invalid or expired session") from None


def actor(user: Annotated[tuple, Depends(identity)]):
    """The membership is read on every request, so a disabled account stops at once."""
    uid, email = user
    org = settings.org_id
    with spent("auth"):
        # A short session of its own: the connection is free again before the endpoint runs.
        with reads() as s:
            row = s.get(Membership, (org, uid))
        if not row:
            with db.begin() as s:
                s.run(
                    "insert into users values(:uid,:email) on conflict do nothing",
                    uid=uid,
                    email=email,
                )
                s.run(
                    "insert into organization_memberships(org,uid) values(:org,:uid) on conflict do nothing",
                    org=org,
                    uid=uid,
                )
            with reads() as s:
                row = s.get(Membership, (org, uid))
    if not row or not row.active:
        raise HTTPException(403, "Membership disabled")
    return Actor(org=org, uid=uid, role=row.role, restricted=row.restricted)


User = Annotated[Actor, Depends(actor)]
