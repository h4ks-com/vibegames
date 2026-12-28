from urllib.parse import parse_qs
from urllib.parse import urlsplit

import pytest
from app import app
from app import logto
from app.database import SessionLocal
from app.login import SESSION_COOKIE
from app.login import SESSION_SECONDS
from app.models import PlayerSession
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy import update

from tests.helpers import OPEN_PAGE
from tests.helpers import LogInAs
from tests.helpers import game_client
from tests.helpers import state_of


def test_opening_a_game_logs_the_player_in_without_a_page(visitor: TestClient) -> None:
    to_logto = visitor.get("/level/2?hard=1", headers=OPEN_PAGE)
    params = parse_qs(urlsplit(to_logto.headers["location"]).query)
    assert to_logto.headers["location"].startswith("https://logto.test/oidc/auth?")
    assert params["prompt"] == ["none"]
    assert params["code_challenge_method"] == ["S256"]
    assert params["redirect_uri"] == ["https://games.test/__auth/callback"]

    portal = TestClient(app, base_url="https://games.test", follow_redirects=False)
    to_game = portal.get("/__auth/callback", params={"state": params["state"][0], "code": "alice"})
    assert to_game.headers["location"].startswith("https://sobby.games.test/__auth/finish?")

    back = visitor.get(to_game.headers["location"])
    assert back.headers["location"] == "https://sobby.games.test/level/2?hard=1"
    assert visitor.get("/__api/me").json() == {"user": {"username": "alice"}}
    assert visitor.get("/", headers=OPEN_PAGE).text == "sobby:index.html"


def test_visitor_without_h4ks_session_just_plays(visitor: TestClient) -> None:
    state = state_of(visitor.get("/", headers=OPEN_PAGE).headers["location"])
    back = visitor.get("/__auth/finish", params={"state": state, "error": "login_required"})
    assert back.headers["location"] == "https://sobby.games.test/"
    assert visitor.get("/", headers=OPEN_PAGE).status_code == 200
    assert visitor.get("/__api/me").json() == {"user": None}


def test_only_page_navigations_go_through_logto(visitor: TestClient) -> None:
    assert visitor.get("/style.css", headers={"sec-fetch-mode": "no-cors"}).status_code == 200
    assert visitor.get("/").status_code == 200


def test_game_still_opens_when_logto_fails(visitor: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(code: str, verifier: str) -> logto.Player:
        raise logto.LogtoError("down")

    monkeypatch.setattr("app.login.logto.fetch_player", broken)
    state = state_of(visitor.get("/", headers=OPEN_PAGE).headers["location"])
    assert visitor.get("/__auth/finish", params={"state": state, "code": "x"}).status_code == 302
    assert visitor.get("/", headers=OPEN_PAGE).status_code == 200


def test_session_cookie_is_locked_to_one_game(visitor: TestClient) -> None:
    state = state_of(visitor.get("/__auth/login").headers["location"])
    response = visitor.get("/__auth/finish", params={"state": state, "code": "alice"})
    cookie = next(
        header for header in response.headers.get_list("set-cookie") if header.startswith(SESSION_COOKIE)
    ).lower()
    assert cookie.startswith("__host-")
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "domain" not in cookie


def test_login_link_from_someone_else_is_refused(visitor: TestClient) -> None:
    attacker = game_client(app, "sobby")
    state = state_of(attacker.get("/__auth/login").headers["location"])
    visitor.get("/__auth/finish", params={"state": state, "code": "attacker"})
    assert visitor.get("/__api/me").json() == {"user": None}


def test_first_login_into_our_app_stays_silent(visitor: TestClient) -> None:
    state = state_of(visitor.get("/level/2", headers=OPEN_PAGE).headers["location"])
    retry = visitor.get("/__auth/finish", params={"state": state, "error": "consent_required"}).headers["location"]
    assert retry.startswith("https://logto.test/oidc/auth?")
    assert "prompt" not in parse_qs(urlsplit(retry).query)
    back = visitor.get("/__auth/finish", params={"state": state_of(retry), "code": "alice"})
    assert back.headers["location"] == "https://sobby.games.test/level/2"
    assert visitor.get("/__api/me").json() == {"user": {"username": "alice"}}


def test_game_opens_in_a_browser_that_drops_cookies(visitor: TestClient) -> None:
    state = state_of(visitor.get("/", headers=OPEN_PAGE).headers["location"])
    visitor.cookies.clear()
    back = visitor.get("/__auth/finish", params={"state": state, "error": "login_required"})
    visitor.cookies.clear()
    assert visitor.get(back.headers["location"], headers=OPEN_PAGE).text == "sobby:index.html"


def test_two_tabs_can_log_in_at_once(visitor: TestClient) -> None:
    first, second = (
        state_of(visitor.get("/__auth/login", params={"next": path}).headers["location"]) for path in ("/1", "/2")
    )
    for state, path in ((first, "/1"), (second, "/2")):
        back = visitor.get("/__auth/finish", params={"state": state, "code": "alice"})
        assert back.headers["location"] == f"https://sobby.games.test{path}"


def test_login_button_reports_a_broken_logto(visitor: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(code: str, verifier: str) -> logto.Player:
        raise logto.LogtoError("down")

    monkeypatch.setattr("app.login.logto.fetch_player", broken)
    state = state_of(visitor.get("/__auth/login").headers["location"])
    assert visitor.get("/__auth/finish", params={"state": state, "code": "x"}).status_code == 502


def test_login_removes_expired_sessions(player: LogInAs) -> None:
    player("alice")
    with SessionLocal() as db:
        db.execute(update(PlayerSession).values(expires_at=1))
        db.commit()
    player("bob")
    with SessionLocal() as db:
        assert db.scalars(select(PlayerSession.username)).all() == ["bob"]


def test_file_names_survive_the_silent_login(visitor: TestClient) -> None:
    state = state_of(visitor.get("/c%23%3F.html?a=1", headers=OPEN_PAGE).headers["location"])
    back = visitor.get("/__auth/finish", params={"state": state, "error": "login_required"})
    assert back.headers["location"] == "https://sobby.games.test/c%23%3F.html?a=1"


@pytest.mark.parametrize("next_path", ["https://evil.test/", "//evil.test/", "/\\evil.test"])
def test_login_always_returns_to_the_game(visitor: TestClient, next_path: str) -> None:
    state = state_of(visitor.get("/__auth/login", params={"next": next_path}).headers["location"])
    back = visitor.get("/__auth/finish", params={"state": state, "code": "alice"})
    assert back.headers["location"].startswith("https://sobby.games.test/")


@pytest.mark.parametrize("state", ["evil/.x", "a/b.x", ".x", "@evil.x"])
def test_callback_only_forwards_to_games(state: str) -> None:
    portal = TestClient(app, base_url="https://games.test", follow_redirects=False)
    assert portal.get("/__auth/callback", params={"state": state, "code": "x"}).status_code == 400


def test_made_up_and_expired_sessions_are_not_logged_in(player: LogInAs, visitor: TestClient) -> None:
    visitor.cookies.set(SESSION_COOKIE, "made-up")
    assert visitor.get("/__api/me").json() == {"user": None}

    alice = player("alice")
    with SessionLocal() as db:
        db.execute(update(PlayerSession).values(expires_at=1))
        db.commit()
    assert alice.get("/__api/me").json() == {"user": None}


def test_old_session_is_renewed_when_a_game_opens(player: LogInAs) -> None:
    alice = player("alice")
    assert alice.get("/", headers=OPEN_PAGE).status_code == 200
    with SessionLocal() as db:
        db.execute(update(PlayerSession).values(expires_at=PlayerSession.expires_at - SESSION_SECONDS * 3 // 4))
        db.commit()
    assert alice.get("/__api/me").json() == {"user": {"username": "alice"}}
    assert alice.get("/", headers=OPEN_PAGE).status_code == 302


def test_login_is_off_without_a_client_id(visitor: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.login.settings.LOGTO_CLIENT_ID", "")
    assert visitor.get("/", headers=OPEN_PAGE).status_code == 200
    assert visitor.get("/__auth/login").status_code == 503


def test_game_still_opens_when_a_proxy_rewrites_the_host() -> None:
    proxied = TestClient(app, base_url="https://internal.test", follow_redirects=False)
    page = proxied.get("/", headers={**OPEN_PAGE, "x-forwarded-host": "sobby.games.test"})
    assert page.text == "sobby:index.html"
