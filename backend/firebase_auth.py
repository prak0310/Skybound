from __future__ import annotations

import os
from typing import Any, Dict

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import firebase_admin
from firebase_admin import auth, credentials


security = HTTPBearer()


def _init_firebase_app() -> firebase_admin.App:
    """
    Initialize the Firebase Admin SDK once per process.

    Uses the GOOGLE_APPLICATION_CREDENTIALS env var pointing to a service
    account JSON downloaded from the Firebase Console.
    """
    if firebase_admin._apps:  # type: ignore[attr-defined]
        # Already initialized; return the first app.
        return firebase_admin.get_app()

    cred_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if not cred_path:
        raise RuntimeError(
            "GOOGLE_APPLICATION_CREDENTIALS is not set. "
            "Point it at your Firebase service account JSON file."
        )

    cred = credentials.Certificate(cred_path)

    project_id = os.getenv("FIREBASE_PROJECT_ID")
    options: Dict[str, Any] | None = {"projectId": project_id} if project_id else None

    return firebase_admin.initialize_app(cred, options)


def verify_firebase_token(
    creds: HTTPAuthorizationCredentials = Depends(security),
) -> Dict[str, Any]:
    """
    Dependency for FastAPI routes.

    Expects header:
        Authorization: Bearer <FIREBASE_ID_TOKEN>

    Returns the decoded token (dict with uid, email, etc.) on success.
    Raises 401 on failure.
    """
    _init_firebase_app()

    if not creds or not creds.credentials:
        raise HTTPException(status_code=401, detail="Missing Bearer token")

    id_token = creds.credentials
    try:
        decoded = auth.verify_id_token(id_token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired Firebase token")

    # Normalise into a plain dict for downstream usage.
    return dict(decoded)


def require_roles(*roles: str):
    """
    Optional helper for role-based access using custom claims.

    Example:
        @app.get("/api/admin")
        def admin_only(user=Depends(require_roles("admin"))):
            ...
    """

    def _dep(user: Dict[str, Any] = Depends(verify_firebase_token)) -> Dict[str, Any]:
        claims = user or {}
        role = (
            claims.get("role")
            or claims.get("roles")
            or claims.get("custom_claims", {}).get("role")
        )
        if not role or role not in roles:
            raise HTTPException(status_code=403, detail="Forbidden")
        return claims

    return _dep

