"""Logs players into games with their h4ks account.

Each game subdomain has its own session cookie, so one game can never use or replace
the session a player has in another game.
"""

import base64
import hashlib
import logging
import secrets
import time

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import logto
from app.database import get_db
from app.models import Game
from app.models import PlayerSession
from app.project_naming import encode_address
from app.project_naming import extract_subdomain
from app.project_naming import find_project_by_name_case_insensitive
from app.project_naming import game_origin
from app.settings import settings

SESSION_SECONDS = 24 * 3600
RENEW_BELOW_SECONDS = SESSION_SECONDS // 2
LOGIN_SECONDS = 3600
SILENT_RETRY_SECONDS = 600
MAX_NEXT_LENGTH = 1500
MAX_STATE_LENGTH = 256
MAX_CODE_LENGTH = 2048

SECURE = settings.APP_URL.startswith("https://")
# Browsers refuse a __Host- cookie set from another subdomain, so a game cannot plant a session in another game.
COOKIE_PREFIX = "__Host-" if SECURE else ""
SESSION_COOKIE = f"{COOKIE_PREFIX}vg_session"
SILENT_COOKIE = f"{COOKIE_PREFIX}vg_silent"
LOGIN_COOKIE = f"{COOKIE_PREFIX}vg_login"
# Some browsers drop our cookies, so we mark the address to open the game without trying to log in again.
GUEST_PARAM = "vg_guest"

router = APIRouter(tags=["Login"], prefix="/__auth")


class PendingLogin(BaseModel):
    state: str
    verifier: str
    next_path: str
    silent: bool


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(name, value, max_age=max_age, path="/", secure=SECURE, httponly=True, samesite="lax")


def login_cookie_name(state: str) -> str:
    return f"{LOGIN_COOKIE}_{hash_token(state)[:16]}"


def current_subdomain(request: Request) -> str:
    # We only trust Host here, because the JavaScript of a game can set the X-Forwarded-Host header but never Host.
    subdomain = extract_subdomain(request.headers.get("host", ""), settings.BASE_DOMAIN)
    if subdomain is None:
        raise HTTPException(status_code=404, detail="Open a game first, this address is not one")
    return subdomain


def current_game(request: Request, db: Session = Depends(get_db)) -> Game:
    game = find_project_by_name_case_insensitive(db, current_subdomain(request))
    if game is None:
        raise HTTPException(status_code=404, detail="Check the address, this game does not exist")
    return game


def optional_player(request: Request, db: Session = Depends(get_db)) -> PlayerSession | None:
    token = request.cookies.get(SESSION_COOKIE)
    if token is None:
        return None
    session = db.get(PlayerSession, hash_token(token))
    if session is None or session.expires_at <= time.time():
        return None
    return session


def current_player(player: PlayerSession | None = Depends(optional_player)) -> PlayerSession:
    if player is None:
        raise HTTPException(status_code=401, detail="Log in first")
    return player


def begin_login(subdomain: str, next_path: str, silent: bool, grant_access: bool = False) -> RedirectResponse:
    pending = PendingLogin(
        state=f"{subdomain}.{secrets.token_urlsafe(32)}",
        verifier=secrets.token_urlsafe(64),
        next_path=next_path if next_path.startswith("/") and len(next_path) <= MAX_NEXT_LENGTH else "/",
        silent=silent,
    )
    address = logto.authorize_url(pending.state, pending.verifier, silent and not grant_access)
    response = RedirectResponse(address, status_code=302)
    encoded = base64.urlsafe_b64encode(pending.model_dump_json().encode()).decode()
    set_cookie(response, login_cookie_name(pending.state), encoded, LOGIN_SECONDS)
    if silent:
        set_cookie(response, SILENT_COOKIE, "1", SILENT_RETRY_SECONDS)
    return response


def silent_login(request: Request, db: Session) -> RedirectResponse | None:
    """Send a browser that opens a game through Logto when we do not know the player yet.

    Logto answers without showing a page, whether the player has a h4ks session or not.
    """
    if not settings.LOGTO_CLIENT_ID or SILENT_COOKIE in request.cookies or GUEST_PARAM in request.query_params:
        return None
    if request.headers.get("sec-fetch-mode") != "navigate":
        return None
    player = optional_player(request, db)
    if player is not None and player.expires_at - time.time() > RENEW_BELOW_SECONDS:
        return None
    subdomain = extract_subdomain(request.headers.get("host", ""), settings.BASE_DOMAIN)
    if subdomain is None:
        return None
    return begin_login(subdomain, encode_address(request.scope["path"], request), silent=True)


@router.get("/login")
def login(request: Request, next: str = Query("/"), _: Game = Depends(current_game)) -> RedirectResponse:
    if not settings.LOGTO_CLIENT_ID:
        raise HTTPException(status_code=503, detail="Login is not configured")
    return begin_login(current_subdomain(request), next, silent=False)


@router.get("/callback")
def callback(request: Request, state: str = Query(max_length=MAX_STATE_LENGTH)) -> RedirectResponse:
    """Hand Logto's answer to the game that asked for it. Logto only knows this one address."""
    subdomain = extract_subdomain(f"{state.partition('.')[0]}.{settings.BASE_DOMAIN}", settings.BASE_DOMAIN)
    if subdomain is None:
        raise HTTPException(status_code=400, detail="Open the game again, this login link is not valid")
    return RedirectResponse(f"{game_origin(subdomain)}/__auth/finish?{request.url.query}", status_code=302)


def read_pending_login(request: Request, state: str) -> PendingLogin | None:
    try:
        encoded = request.cookies.get(login_cookie_name(state), "")
        pending = PendingLogin.model_validate_json(base64.urlsafe_b64decode(encoded))
    except ValueError:
        return None
    return pending if secrets.compare_digest(pending.state.encode(), state.encode()) else None


def create_session(db: Session, player: logto.Player) -> str:
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    db.execute(delete(PlayerSession).where(PlayerSession.expires_at <= now))
    db.add(
        PlayerSession(id=hash_token(token), sub=player.sub, username=player.username, expires_at=now + SESSION_SECONDS)
    )
    db.commit()
    return token


@router.get("/finish")
def finish(
    request: Request,
    state: str = Query(max_length=MAX_STATE_LENGTH),
    code: str | None = Query(None, max_length=MAX_CODE_LENGTH),
    error: str | None = Query(None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    subdomain = current_subdomain(request)
    pending = read_pending_login(request, state)
    if pending is None:
        return RedirectResponse(f"{game_origin(subdomain)}/?{GUEST_PARAM}=1", status_code=302)

    # Logto wants one normal request before it logs a player into our app silently, and it answers that without a page.
    needs_access = pending.silent and error == "consent_required"
    if needs_access:
        response = begin_login(subdomain, pending.next_path, silent=True, grant_access=True)
    else:
        response = RedirectResponse(f"{game_origin(subdomain)}{pending.next_path}", status_code=302)
    set_cookie(response, login_cookie_name(state), "", 0)
    if code is None:
        return response
    try:
        player = logto.fetch_player(code, pending.verifier)
    except logto.LogtoError as e:
        logging.error(e)
        if pending.silent:
            return response
        raise HTTPException(status_code=502, detail="Try again, the h4ks login did not answer") from e
    set_cookie(response, SESSION_COOKIE, create_session(db, player), SESSION_SECONDS)
    return response
