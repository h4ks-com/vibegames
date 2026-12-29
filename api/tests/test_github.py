import pytest
import requests
from app.github import RAW_FILE
from app.github import GithubFileNotFoundError
from app.github import get_file_content_with_type

SOBBY_URL = "https://api.github.com/repos/h4ks-com/vibedgames-ai/contents/games/sobby"


def github_answers(monkeypatch: pytest.MonkeyPatch, status: int, content_type: str, body: bytes) -> list[str]:
    requested: list[str] = []

    def fake_get(url: str, headers: dict[str, str], timeout: int) -> requests.Response:
        requested.append(url)
        response = requests.Response()
        response.status_code = status
        response.headers["Content-Type"] = content_type
        response._content = body
        return response

    monkeypatch.setattr("app.github.requests.get", fake_get)
    return requested


@pytest.mark.parametrize(
    ("path", "body", "media_type"),
    [
        ("index.html", b"<h1>hi</h1>", "text/html"),
        ("data.json", b"[]", "application/json"),
        ("LICENSE", b"free", "text/plain"),
        ("blob", b"\x00\x01", "application/octet-stream"),
    ],
)
def test_file_comes_straight_from_the_github_api(
    monkeypatch: pytest.MonkeyPatch, path: str, body: bytes, media_type: str
) -> None:
    requested = github_answers(monkeypatch, 200, f"{RAW_FILE}; charset=utf-8", body)
    assert get_file_content_with_type("sobby", path) == (body, media_type)
    assert requested == [f"{SOBBY_URL}/{path}"]


@pytest.mark.parametrize(("status", "body"), [(404, b"{}"), (200, b"[]")])
def test_missing_file_and_directory_are_not_found(monkeypatch: pytest.MonkeyPatch, status: int, body: bytes) -> None:
    github_answers(monkeypatch, status, "application/json; charset=utf-8", body)
    with pytest.raises(GithubFileNotFoundError):
        get_file_content_with_type("sobby", "assets")
