"""Client for the h4ks Logto server, which knows who a player is."""

import base64
import hashlib
from dataclasses import dataclass
from urllib.parse import urlencode

import requests

from app.settings import settings

TIMEOUT_SECONDS = 10


class LogtoError(Exception):
    """Logto did not confirm who the player is."""


@dataclass
class Player:
    sub: str
    username: str | None


def redirect_uri() -> str:
    return f"{settings.APP_URL.rstrip('/')}/__auth/callback"


def authorize_url(state: str, verifier: str, silent: bool) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    params = {
        "response_type": "code",
        "client_id": settings.LOGTO_CLIENT_ID,
        "redirect_uri": redirect_uri(),
        "scope": "openid profile",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if silent:
        params["prompt"] = "none"
    return f"{settings.LOGTO_ISSUER}/auth?{urlencode(params)}"


def fetch_player(code: str, verifier: str) -> Player:
    try:
        tokens = requests.post(
            f"{settings.LOGTO_ISSUER}/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri(),
                "client_id": settings.LOGTO_CLIENT_ID,
                "client_secret": settings.LOGTO_CLIENT_SECRET,
                "code_verifier": verifier,
            },
            timeout=TIMEOUT_SECONDS,
        )
        tokens.raise_for_status()
        profile = requests.get(
            f"{settings.LOGTO_ISSUER}/me",
            headers={"Authorization": f"Bearer {tokens.json()['access_token']}"},
            timeout=TIMEOUT_SECONDS,
        )
        profile.raise_for_status()
        claims = profile.json()
        return Player(sub=claims["sub"], username=claims.get("username"))
    except (requests.RequestException, KeyError) as e:
        raise LogtoError(f"Logto login failed: {e}") from e
