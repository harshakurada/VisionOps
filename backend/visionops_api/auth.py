"""Checks Supabase login tokens and roles."""
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Request

from .errors import Problem


@dataclass(frozen=True)
class User:
    id: str
    name: str
    role: str


class TokenVerifier:
    """Verifies a token against the project's public signing keys."""

    def __init__(self, supabase_url: str, keys=None):
        base = f"{supabase_url.rstrip('/')}/auth/v1"
        self._issuer = base
        self._keys = keys or jwt.PyJWKClient(f"{base}/.well-known/jwks.json", lifespan=600, timeout=10)

    def user_id(self, token: str) -> str:
        try:
            key = self._keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token, key, algorithms=["ES256", "RS256"], audience="authenticated", issuer=self._issuer,
                options={"require": ["exp", "sub"]},
            )
            return str(UUID(claims["sub"]))
        except jwt.PyJWKClientConnectionError:
            raise Problem(503, "sign_in_unavailable", "The sign-in service could not be reached.") from None
        except (jwt.PyJWTError, ValueError):
            raise Problem(401, "not_signed_in", "Your sign-in has expired. Sign in again.") from None


def current_user(request: Request) -> User:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Problem(401, "not_signed_in", "Sign in to continue.")
    user_id = request.app.state.verifier.user_id(token)
    rows = request.app.state.db.select("profiles", select="name,role,is_active", user_id=f"eq.{user_id}")
    if not rows:
        raise Problem(403, "no_profile", "This account has no profile. Ask an admin for access.")
    if not rows[0]["is_active"]:
        raise Problem(403, "account_off", "This account is turned off. Ask an admin for access.")
    return User(user_id, rows[0]["name"], rows[0]["role"])


def allow(*roles: str):
    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise Problem(403, "not_allowed", f"Your role ({user.role}) cannot do this.")
        return user

    return check


def own_only(user: User) -> dict:
    """A database filter for inspections: operators may only reach their own, engineers and admins all of them."""
    return {} if user.role in ("engineer", "admin") else {"created_by": f"eq.{user.id}"}


AnyUser = Annotated[User, Depends(current_user)]
Engineer = Annotated[User, Depends(allow("engineer", "admin"))]
Admin = Annotated[User, Depends(allow("admin"))]
