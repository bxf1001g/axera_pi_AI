"""Firebase identity for Thunder phone billing calls.

The phone sends ``Authorization: Bearer <Firebase ID token>``. Ownership is
the lease already bound to that uid, or the device pairing code checked
against the factory registry. The pairing code is not stored by this module.
"""

from __future__ import annotations

import hmac
from typing import Any

PLACEHOLDER_UIDS = frozenset({"", "app", "ops-app"})


def require_phone_user(auth_header: str) -> dict[str, str]:
    """Return ``{"uid", "email"}`` or raise ValueError."""
    from .admin_auth import verify_firebase_user_token

    raw = (auth_header or "").strip()
    if not raw.lower().startswith("bearer "):
        raise ValueError("unauthorized")
    token = raw[7:].strip()
    if not token:
        raise ValueError("unauthorized")
    claims = verify_firebase_user_token(token)
    uid = str(claims.get("user_id") or claims.get("sub") or "").strip()
    if not uid:
        raise ValueError("missing_uid")
    return {"uid": uid, "email": str(claims.get("email") or "").strip()}


def device_owned_by(
    *,
    uid: str,
    pairing_code: str,
    lease: dict[str, Any] | None,
    registry_code: str,
    registry_vision_id: str = "",
    vision_id: str = "",
) -> bool:
    """True when this Firebase uid may act on the device.

    A lease whose ``customer_uid`` is already a real Firebase uid must match.
    Until then, the caller must present the registry pairing code. A vision id
    that disagrees with the lease or the registry is rejected.
    """
    caller = str(uid or "").strip()
    if not caller:
        return False
    vid = str(vision_id or "").strip().upper()
    lease_vid = str((lease or {}).get("vision_id") or "").strip().upper()
    reg_vid = str(registry_vision_id or "").strip().upper()
    if vid and lease_vid and vid != lease_vid:
        return False
    if vid and reg_vid and vid != reg_vid:
        return False
    bound = str((lease or {}).get("customer_uid") or "").strip()
    if bound and bound.lower() not in PLACEHOLDER_UIDS:
        return bound == caller
    presented = str(pairing_code or "").strip().upper()
    saved = str(registry_code or "").strip().upper()
    if not presented or not saved:
        return False
    return hmac.compare_digest(presented, saved)
