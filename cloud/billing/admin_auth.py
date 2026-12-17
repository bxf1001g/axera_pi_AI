"""Admin auth: shared bearer token or Firebase ID token (email allowlist)."""

from __future__ import annotations

import json
import os
import time
import urllib.request
from typing import Any

# Firebase / Google certs (cached).
_CERTS: dict[str, Any] | None = None
_CERTS_AT = 0.0
_CERTS_TTL = 3600.0
_FIREBASE_CERTS_URL = (
    "https://www.googleapis.com/robot/v1/metadata/x509/"
    "securetoken@system.gserviceaccount.com"
)


def admin_email_allowlist() -> set[str]:
    raw = os.environ.get("ADMIN_EMAIL_ALLOWLIST", "bxf1001@gmail.com")
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def firebase_project_id() -> str:
    return (
        os.environ.get("FIREBASE_PROJECT_ID")
        or os.environ.get("GCLOUD_PROJECT")
        or "thunder-xe1"
    ).strip()


def _b64url_json(segment: str) -> dict[str, Any]:
    import base64

    pad = "=" * (-len(segment) % 4)
    raw = base64.urlsafe_b64decode(segment + pad)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("bad_jwt_json")
    return data


def _load_firebase_certs() -> dict[str, str]:
    global _CERTS, _CERTS_AT
    now = time.time()
    if _CERTS is not None and (now - _CERTS_AT) < _CERTS_TTL:
        return _CERTS  # type: ignore[return-value]
    with urllib.request.urlopen(_FIREBASE_CERTS_URL, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, dict) or not payload:
        raise ValueError("bad_firebase_certs")
    _CERTS = {str(k): str(v) for k, v in payload.items()}
    _CERTS_AT = now
    return _CERTS


def _verify_rs256(token: str, pem: str) -> None:
    """Verify JWT RS256 signature with a PEM cert/public key."""
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.x509 import load_pem_x509_certificate
    except ImportError as exc:
        raise ValueError("cryptography_missing") from exc

    try:
        header_b64, payload_b64, sig_b64 = token.split(".")
    except ValueError as exc:
        raise ValueError("bad_jwt_parts") from exc
    import base64

    signed = f"{header_b64}.{payload_b64}".encode("ascii")
    pad = "=" * (-len(sig_b64) % 4)
    signature = base64.urlsafe_b64decode(sig_b64 + pad)
    cert = load_pem_x509_certificate(pem.encode("utf-8"))
    public_key = cert.public_key()
    try:
        public_key.verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
    except Exception as exc:  # noqa: BLE001
        raise ValueError("bad_signature") from exc


def firebase_claims(token: str) -> dict[str, Any]:
    """Verify a Firebase ID token. Does not apply the admin email allowlist."""
    if not token:
        raise ValueError("missing_token")

    # Prefer google-auth when requests is available; else pure urllib+cryptography.
    claims: dict[str, Any] | None = None
    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token

        claims = id_token.verify_firebase_token(
            token,
            google_requests.Request(),
            audience=firebase_project_id(),
        )
    except Exception:
        claims = None

    if claims is None:
        try:
            header = _b64url_json(token.split(".")[0])
            payload = _b64url_json(token.split(".")[1])
        except Exception as exc:  # noqa: BLE001
            raise ValueError("bad_jwt") from exc
        kid = str(header.get("kid") or "")
        alg = str(header.get("alg") or "")
        if alg != "RS256" or not kid:
            raise ValueError("bad_jwt_header")
        certs = _load_firebase_certs()
        pem = certs.get(kid)
        if not pem:
            # refresh once
            global _CERTS_AT
            _CERTS_AT = 0.0
            certs = _load_firebase_certs()
            pem = certs.get(kid)
        if not pem:
            raise ValueError("unknown_kid")
        _verify_rs256(token, pem)
        project = firebase_project_id()
        if str(payload.get("aud") or "") != project:
            raise ValueError("bad_audience")
        if str(payload.get("iss") or "") != f"https://securetoken.google.com/{project}":
            raise ValueError("bad_issuer")
        exp = int(payload.get("exp") or 0)
        if exp < int(time.time()) - 30:
            raise ValueError("token_expired")
        claims = payload

    if not isinstance(claims, dict):
        raise ValueError("bad_firebase_claims")
    return claims


def verify_firebase_id_token(token: str) -> dict[str, Any]:
    """Verify Firebase Auth ID token; raise ValueError if invalid / not allowed."""
    claims = firebase_claims(token)
    email = str(claims.get("email") or "").strip().lower()
    if not email or email not in admin_email_allowlist():
        raise ValueError("email_not_allowed")
    if claims.get("email_verified") is False:
        raise ValueError("email_not_verified")
    return claims


def verify_firebase_user_token(token: str) -> dict[str, Any]:
    """Verify a farmer Firebase ID token. Any verified user, not the admin list."""
    claims = firebase_claims(token)
    if claims.get("email_verified") is False:
        raise ValueError("email_not_verified")
    uid = str(claims.get("user_id") or claims.get("sub") or "").strip()
    if not uid:
        raise ValueError("missing_uid")
    return claims


def authorize_admin(auth_header: str, expected_bearer_token: str) -> dict[str, Any]:
    """Return ``{"ok": True, "via": "token"|"firebase", ...}`` or raise ValueError."""
    raw = (auth_header or "").strip()
    if not raw.lower().startswith("bearer "):
        raise ValueError("unauthorized")
    token = raw[7:].strip()
    if not token:
        raise ValueError("unauthorized")
    if expected_bearer_token and token == expected_bearer_token:
        return {"ok": True, "via": "token"}
    claims = verify_firebase_id_token(token)
    return {
        "ok": True,
        "via": "firebase",
        "email": str(claims.get("email") or ""),
        "uid": str(claims.get("user_id") or claims.get("sub") or ""),
    }
