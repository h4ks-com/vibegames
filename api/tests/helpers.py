from typing import Protocol
from urllib.parse import parse_qs
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient

OPEN_PAGE = {"sec-fetch-mode": "navigate"}


class LogInAs(Protocol):
    def __call__(self, username: str, game: str = "sobby") -> TestClient: ...


def game_client(app: FastAPI, game: str) -> TestClient:
    return TestClient(app, base_url=f"https://{game}.games.test", follow_redirects=False)


def state_of(authorize_url: str) -> str:
    return parse_qs(urlsplit(authorize_url).query)["state"][0]


def log_in(client: TestClient, username: str) -> TestClient:
    state = state_of(client.get("/__auth/login").headers["location"])
    assert client.get("/__auth/finish", params={"state": state, "code": username}).status_code == 302
    return client
