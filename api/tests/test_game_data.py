import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from app import app
from app import game_data
from fastapi.testclient import TestClient

from tests.helpers import LogInAs
from tests.helpers import game_client

SAVE = "/__api/db/saves/slot1"
SCORES = "/__api/db/scores"
API_KEY = {"Authorization": "Bearer test-key"}


def test_save_read_and_delete(player: LogInAs) -> None:
    alice = player("alice")
    saved = alice.put(SAVE, json={"data": {"level": 3}})
    assert saved.status_code == 200
    assert alice.get(SAVE).json() == saved.json()
    assert saved.json()["data"] == {"level": 3}
    assert saved.json()["public"] is False
    assert alice.delete(SAVE).json() == {"deleted": True}
    assert alice.get(SAVE).status_code == 404


def test_saving_again_replaces_the_document(player: LogInAs, visitor: TestClient) -> None:
    alice = player("alice")
    first = alice.put(SAVE, json={"data": {"level": 3}}).json()
    time.sleep(0.002)
    second = alice.put(SAVE, json={"data": {"level": 4}, "public": True}).json()
    assert second["updated_at"] > first["updated_at"]
    assert [(row["data"], row["public"]) for row in visitor.get("/__api/db/saves").json()] == [({"level": 4}, True)]


def test_newest_documents_come_first(player: LogInAs) -> None:
    alice = player("alice")
    for document_id in ("old", "new"):
        alice.put(f"{SCORES}/{document_id}", json={"data": {}})
        time.sleep(0.002)
    assert [row["id"] for row in alice.get(SCORES).json()] == ["new", "old"]


def test_players_see_which_documents_are_theirs(player: LogInAs) -> None:
    alice, bob = player("alice"), player("bob")
    alice.put(f"{SCORES}/best", json={"data": {}, "public": True})
    bob.put(f"{SCORES}/best", json={"data": {}, "public": True})
    assert {row["owner"]: row["mine"] for row in alice.get(SCORES).json()} == {"alice": True, "bob": False}


def test_overlapping_saves_of_one_document_all_work(player: LogInAs) -> None:
    alice = player("alice")
    with ThreadPoolExecutor(8) as pool:
        saves = [pool.submit(alice.put, SAVE, json={"data": {"level": level}}) for level in range(16)]
        deletes = [pool.submit(alice.delete, SAVE) for _ in range(8)]
    assert {answer.result().status_code for answer in saves + deletes} == {200}


def test_overlapping_saves_stay_inside_the_limit(player: LogInAs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.game_data.settings.PLAYER_MAX_BYTES", 500)
    alice = player("alice")
    with ThreadPoolExecutor(8) as pool:
        saves = [pool.submit(alice.put, f"{SCORES}/{n}", json={"data": {"a": "x" * 40}}) for n in range(16)]
    assert sorted(answer.result().status_code for answer in saves) == [200] * 2 + [413] * 14


def test_players_cannot_touch_each_others_documents(player: LogInAs) -> None:
    alice, bob = player("alice"), player("bob")
    alice.put(SAVE, json={"data": {"level": 3}})
    assert bob.get(SAVE).status_code == 404
    assert bob.get("/__api/db/saves").json() == []
    bob.put(SAVE, json={"data": {"level": 99}})
    bob.delete(SAVE)
    assert alice.get(SAVE).json()["data"] == {"level": 3}


def test_games_are_separate(player: LogInAs) -> None:
    alice = player("alice")
    alice.put(SAVE, json={"data": {"level": 3}, "public": True})
    elsewhere = player("alice", game="other")
    assert elsewhere.get(SAVE).status_code == 404
    assert elsewhere.get("/__api/db/saves").json() == []
    for header in ("x-forwarded-host", "x-original-host", "x-real-host"):
        assert elsewhere.get(SAVE, headers={header: "sobby.games.test"}).status_code == 404


@pytest.mark.parametrize("site", ["same-site", "cross-site"])
def test_other_sites_and_games_are_refused(player: LogInAs, site: str) -> None:
    alice = player("alice")
    assert alice.put(SAVE, json={"data": {}}, headers={"sec-fetch-site": site}).status_code == 403
    assert alice.get("/__api/me", headers={"sec-fetch-site": site}).status_code == 403


def test_browsers_never_share_credentialed_answers_with_other_origins(player: LogInAs) -> None:
    answer = player("alice").get("/__api/me", headers={"origin": "https://other.games.test"})
    assert "access-control-allow-credentials" not in answer.headers


def test_leaderboard(player: LogInAs, visitor: TestClient) -> None:
    for name, score in (("alice", 120), ("bob", 900), ("carol", 45.5)):
        player(name).put(f"{SCORES}/best", json={"data": {"score": score}, "public": True})
    player("dave").put(f"{SCORES}/best", json={"data": {"score": 5000}})
    top = visitor.get(SCORES, params={"sort": "-score", "limit": 2}).json()
    assert [(row["owner"], row["data"]["score"], row["mine"]) for row in top] == [
        ("bob", 900, False),
        ("alice", 120, False),
    ]
    assert "sub" not in str(top)


def test_mine_only_lists_own_documents(player: LogInAs) -> None:
    alice, bob = player("alice"), player("bob")
    alice.put(f"{SCORES}/best", json={"data": {"score": 1}, "public": True})
    bob.put(f"{SCORES}/best", json={"data": {"score": 2}, "public": True})
    assert [row["owner"] for row in bob.get(SCORES, params={"mine": True}).json()] == ["bob"]


def test_visitors_cannot_save(visitor: TestClient) -> None:
    assert visitor.put(SAVE, json={"data": {}}).status_code == 401
    assert visitor.get("/__api/db/saves", params={"mine": True}).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        '{"data": [1]}',
        '{"data": {"a": NaN}}',
        '{"data": {"a": "\\ud800"}}',
        '{"data": ' + '{"a":' * 900 + "1" + "}" * 901,
    ],
    ids=["not an object", "NaN", "lone surrogate", "deeply nested"],
)
def test_broken_json_is_refused(player: LogInAs, body: str) -> None:
    alice = player("alice")
    assert alice.put(SAVE, content=body, headers={"content-type": "application/json"}).status_code in (400, 422)
    assert alice.get("/__api/db/saves").json() == []


@pytest.mark.parametrize("name", ["has%20space", "x" * 65, "line%0A", "%22%27"])
def test_bad_names_are_refused(player: LogInAs, name: str) -> None:
    alice = player("alice")
    assert alice.put(f"/__api/db/saves/{name}", json={"data": {}}).status_code == 422
    assert alice.get("/__api/db/saves", params={"sort": "a\"') --"}).status_code == 422


def test_document_limit(player: LogInAs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.game_data.settings.DOCUMENT_MAX_BYTES", 50)
    assert player("alice").put(SAVE, json={"data": {"a": "x" * 60}}).status_code == 413


def test_player_limit(player: LogInAs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.game_data.settings.PLAYER_MAX_BYTES", 500)
    alice = player("alice")
    assert alice.put(f"{SCORES}/a", json={"data": {"a": "x" * 40}}).status_code == 200
    assert alice.put(f"{SCORES}/b", json={"data": {"a": "x" * 40}}).status_code == 200
    assert alice.put(f"{SCORES}/c", json={"data": {"a": "x" * 40}}).status_code == 413
    assert alice.put(f"{SCORES}/a", json={"data": {}}).status_code == 200
    assert alice.put(f"{SCORES}/d", json={"data": {}}).status_code == 413
    assert player("bob").put(f"{SCORES}/a", json={"data": {}}).status_code == 200
    monkeypatch.setattr("app.game_data.settings.PLAYER_MAX_BYTES", 100)
    assert alice.put(f"{SCORES}/b", json={"data": {"a": "y" * 40}}).status_code == 200


def test_a_document_that_grows_uses_more_of_the_limit(player: LogInAs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.game_data.settings.PLAYER_MAX_BYTES", 500)
    alice = player("alice")
    for text in ("", "x" * 60):
        assert alice.put(f"{SCORES}/a", json={"data": {"a": text}}).status_code == 200
    assert alice.put(f"{SCORES}/b", json={"data": {"a": "x" * 40}}).status_code == 413


def test_game_limit(player: LogInAs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.game_data.settings.GAME_MAX_BYTES", 500)
    assert player("alice").put(SAVE, json={"data": {"a": "x" * 40}}).status_code == 200
    assert player("bob").put(SAVE, json={"data": {"a": "x" * 40}}).status_code == 200
    assert player("carol").put(SAVE, json={"data": {"a": "x" * 40}}).status_code == 507
    assert player("carol", game="other").put(SAVE, json={"data": {}}).status_code == 200


def test_write_rate_limit(player: LogInAs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.game_data.WRITES_PER_MINUTE", 2)
    alice = player("alice")
    assert [alice.put(SAVE, json={"data": {}}).status_code for _ in range(3)] == [200, 200, 429]
    for player_in_game, (allowance, last_write) in game_data._write_allowance.items():
        game_data._write_allowance[player_in_game] = (allowance, last_write - 30)
    assert [alice.put(SAVE, json={"data": {}}).status_code for _ in range(2)] == [200, 429]


def test_deleting_a_game_deletes_its_data(
    player: LogInAs, visitor: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.routes.github.delete_project", lambda project: None)
    player("alice").put(SAVE, json={"data": {}, "public": True})
    player("alice", game="other").put(SAVE, json={"data": {}, "public": True})
    assert visitor.delete("/api/project/sobby", headers=API_KEY).status_code == 200
    assert visitor.get("/__api/db/saves").status_code == 404
    assert visitor.put("/admin/import/sobby", headers=API_KEY).status_code == 200
    assert visitor.get("/__api/db/saves").json() == []
    assert len(game_client(app, "other").get("/__api/db/saves").json()) == 1


def test_reset_keeps_the_data_of_games_that_still_exist(player: LogInAs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.routes.github.get_projects", lambda: ["sobby"])
    alice, elsewhere = player("alice"), player("alice", game="other")
    alice.put(SAVE, json={"data": {"level": 3}})
    elsewhere.put(SAVE, json={"data": {}, "public": True})
    assert alice.get("/admin/reset", headers=API_KEY).status_code == 200
    assert alice.get(SAVE).json()["data"] == {"level": 3}
    alice.put("/admin/import/other", headers=API_KEY)
    assert elsewhere.get(SAVE).status_code == 404


def test_path_addresses_move_to_the_subdomain() -> None:
    portal = TestClient(app, base_url="https://games.test", follow_redirects=False)
    assert portal.get("/game/sobby/").headers["location"] == "https://sobby.games.test/"
    assert portal.get("/game/sobby/a/b.png?v=2").headers["location"] == "https://sobby.games.test/a/b.png?v=2"
    assert portal.get("/game/sobby/c%23.png").headers["location"] == "https://sobby.games.test/c%23.png"
    assert portal.get("/__api/me").status_code == 200
    assert portal.get("/__api/db/saves").status_code == 404


def test_platform_paths_never_serve_game_files(visitor: TestClient) -> None:
    assert visitor.get("/__api/nope").status_code == 404
    assert "window.h4ks" in visitor.get("/__api/h4ks.js").text


def test_pages_reach_every_document(player: LogInAs) -> None:
    alice = player("alice")
    for number in range(3):
        alice.put(f"{SCORES}/{number}", json={"data": {"score": number}})
    pages = [alice.get(SCORES, params={"sort": "score", "limit": 2, "page": page}).json() for page in (1, 2)]
    assert [[row["id"] for row in rows] for rows in pages] == [["0", "1"], ["2"]]
    assert alice.get(SCORES, params={"page": 10**18}).status_code == 422


def test_only_opened_pages_count_as_opens(visitor: TestClient) -> None:
    for path in ("/", "/style.css", "/style.css"):
        visitor.get(path)
    opens = {game["project"]: game["num_opens"] for game in visitor.get("/api/games").json()}
    assert opens == {"sobby": 1, "other": 0}


def test_nested_document_can_be_listed(player: LogInAs) -> None:
    alice = player("alice")
    body = '{"data": ' + '{"a":' * 200 + "1" + "}" * 201
    assert alice.put(SAVE, content=body, headers={"content-type": "application/json"}).status_code == 200
    assert alice.get("/__api/db/saves").status_code == 200
