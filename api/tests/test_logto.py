import base64
import hashlib
from urllib.parse import parse_qs
from urllib.parse import urlsplit

import pytest
import requests
from app.logto import LogtoError
from app.logto import Player
from app.logto import authorize_url
from app.logto import fetch_player


def answer(status: int, body: str) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = body.encode()
    return response


def test_login_proves_that_the_same_browser_started_it(monkeypatch: pytest.MonkeyPatch) -> None:
    challenge = parse_qs(urlsplit(authorize_url("sobby.x", "secret-verifier", silent=False)).query)["code_challenge"]

    def token_endpoint(url: str, data: dict[str, str], timeout: int) -> requests.Response:
        digest = hashlib.sha256(data["code_verifier"].encode()).digest()
        proven = base64.urlsafe_b64encode(digest).decode().rstrip("=") == challenge[0]
        return answer(200, '{"access_token": "token"}') if proven else answer(400, "{}")

    monkeypatch.setattr("app.logto.requests.post", token_endpoint)
    monkeypatch.setattr(
        "app.logto.requests.get", lambda url, headers, timeout: answer(200, '{"sub": "1", "username": "alice"}')
    )
    assert fetch_player("code", "secret-verifier") == Player(sub="1", username="alice")
    with pytest.raises(LogtoError):
        fetch_player("code", "another-verifier")


@pytest.mark.parametrize("body", ["{}", "<html>"])
def test_unexpected_answers_are_logto_errors(monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    monkeypatch.setattr("app.logto.requests.post", lambda url, data, timeout: answer(200, body))
    with pytest.raises(LogtoError):
        fetch_player("code", "verifier")
