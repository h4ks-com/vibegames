from collections.abc import Iterator
from datetime import datetime
from datetime import timezone

import pytest
from app import app
from app import game_data
from app.database import SessionLocal
from app.db_migrations import run_migrations
from app.logto import Player
from app.models import Document
from app.models import Game
from app.models import PlayerSession
from fastapi.testclient import TestClient
from sqlalchemy import delete

from tests.helpers import LogInAs
from tests.helpers import game_client
from tests.helpers import log_in

run_migrations()


@pytest.fixture(autouse=True)
def fresh_games() -> Iterator[None]:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        for table in (Document, PlayerSession, Game):
            db.execute(delete(table))
        db.add_all(Game(project=name, date_added=now, date_modified=now, num_opens=0) for name in ("sobby", "other"))
        db.commit()
    game_data._write_allowance.clear()
    yield


@pytest.fixture(autouse=True)
def fake_logto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.login.logto.fetch_player", lambda code, verifier: Player(sub=f"sub-{code}", username=code))


@pytest.fixture(autouse=True)
def fake_github(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.subdomain_handler.github.get_file_content_with_type",
        lambda project, path: (f"{project}:{path}".encode(), "text/html" if path.endswith("html") else "text/css"),
    )


@pytest.fixture()
def visitor() -> TestClient:
    return game_client(app, "sobby")


@pytest.fixture()
def player() -> LogInAs:
    def log_in_as(username: str, game: str = "sobby") -> TestClient:
        return log_in(game_client(app, game), username)

    return log_in_as
