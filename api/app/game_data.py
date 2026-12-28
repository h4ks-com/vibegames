"""Saves JSON documents for the players of a game.

We always take the game from the subdomain and the player from the session cookie.
"""

import json
import time
from pathlib import Path as FilePath
from typing import Annotated

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Path
from fastapi import Query
from fastapi import Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pydantic import JsonValue
from sqlalchemy import ColumnElement
from sqlalchemy import func
from sqlalchemy import or_
from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_db
from app.login import current_game
from app.login import current_player
from app.login import optional_player
from app.models import Document
from app.models import Game
from app.models import PlayerSession
from app.settings import settings

CLIENT_SCRIPT = FilePath(__file__).parent / "h4ks.js"
# Every document also costs us its owner, dates and index entries, so many tiny documents still fill the quota.
DOCUMENT_OVERHEAD_BYTES = 200
# Every worker process counts on its own, so this only slows down a game that saves in a loop.
WRITES_PER_MINUTE = 60
MAX_PAGE = 1_000_000

Name = Annotated[str, Path(pattern=r"^[a-zA-Z0-9_.:-]{1,64}$")]

_write_allowance: dict[tuple[str, str], tuple[float, float]] = {}


def require_same_origin(request: Request) -> None:
    if request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
        raise HTTPException(status_code=403, detail="Call this from the page of the game itself")


router = APIRouter(tags=["Game data"], prefix="/__api", dependencies=[Depends(require_same_origin)])


class DocumentBody(BaseModel):
    data: dict[str, JsonValue]
    public: bool = False


class DocumentView(BaseModel):
    id: str
    data: dict[str, JsonValue]
    public: bool
    owner: str | None
    mine: bool
    updated_at: int


class UserView(BaseModel):
    username: str | None


class MeView(BaseModel):
    user: UserView | None


class DeletedView(BaseModel):
    deleted: bool


def take_write_allowance(game: str, sub: str) -> None:
    now = time.monotonic()
    allowance, last_write = _write_allowance.get((game, sub), (float(WRITES_PER_MINUTE), now))
    allowance = min(WRITES_PER_MINUTE, allowance + (now - last_write) * WRITES_PER_MINUTE / 60)
    if allowance < 1:
        raise HTTPException(status_code=429, detail="Wait a moment before you save again")
    _write_allowance[(game, sub)] = (allowance - 1, now)


def encode_document(data: dict[str, JsonValue]) -> tuple[str, int]:
    try:
        encoded = json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        size = len(encoded.encode())
    except ValueError as e:
        raise HTTPException(status_code=422, detail="Send valid JSON in data") from e
    if size > settings.DOCUMENT_MAX_BYTES:
        raise HTTPException(status_code=413, detail=f"Save at most {settings.DOCUMENT_MAX_BYTES} bytes per document")
    return encoded, size + DOCUMENT_OVERHEAD_BYTES


def lock_storage(db: Session) -> None:
    # We take SQLite's write lock before we read, so parallel saves check the limits one after another.
    db.execute(text("BEGIN IMMEDIATE"))


def stored_bytes(db: Session, *conditions: ColumnElement[bool]) -> int:
    return db.scalar(select(func.coalesce(func.sum(Document.size), 0)).where(*conditions)) or 0


def view_document(document: Document, player: PlayerSession | None) -> DocumentView:
    return DocumentView(
        id=document.id,
        data=json.loads(document.data),
        public=document.public,
        owner=document.owner_name,
        mine=player is not None and document.owner == player.sub,
        updated_at=document.updated_at,
    )


@router.get("/h4ks.js", include_in_schema=False)
def client_script() -> FileResponse:
    return FileResponse(CLIENT_SCRIPT, media_type="text/javascript")


@router.get("/me")
def me(player: PlayerSession | None = Depends(optional_player)) -> MeView:
    return MeView(user=UserView(username=player.username) if player else None)


@router.get("/db/{collection}")
def list_documents(
    collection: Name,
    mine: bool = False,
    sort: str = Query("-updated_at", pattern=r"^-?[a-zA-Z0-9_]{1,64}$"),
    limit: int = Query(50, ge=1, le=100),
    page: int = Query(1, ge=1, le=MAX_PAGE),
    game: Game = Depends(current_game),
    player: PlayerSession | None = Depends(optional_player),
    db: Session = Depends(get_db),
) -> list[DocumentView]:
    """List what the caller may see: public documents and their own."""
    if mine:
        current_player(player)
    is_mine = Document.owner == (player.sub if player else None)
    visible = is_mine if mine else or_(Document.public.is_(True), is_mine)
    field = sort.removeprefix("-")
    column = Document.updated_at if field == "updated_at" else func.json_extract(Document.data, f'$."{field}"')
    documents = db.scalars(
        select(Document)
        .where(Document.game == game.project, Document.collection == collection, visible)
        .order_by(column.desc() if sort.startswith("-") else column.asc(), Document.updated_at)
        .offset((page - 1) * limit)
        .limit(limit)
    )
    return [view_document(document, player) for document in documents]


@router.get("/db/{collection}/{document_id}")
def get_document(
    collection: Name,
    document_id: Name,
    game: Game = Depends(current_game),
    player: PlayerSession = Depends(current_player),
    db: Session = Depends(get_db),
) -> DocumentView:
    document = db.get(Document, (game.project, collection, player.sub, document_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return view_document(document, player)


@router.put("/db/{collection}/{document_id}")
def put_document(
    body: DocumentBody,
    collection: Name,
    document_id: Name,
    game: Game = Depends(current_game),
    player: PlayerSession = Depends(current_player),
    db: Session = Depends(get_db),
) -> DocumentView:
    take_write_allowance(game.project, player.sub)
    encoded, size = encode_document(body.data)

    lock_storage(db)
    document = db.get(Document, (game.project, collection, player.sub, document_id))
    growth = size - (document.size if document else 0)
    in_game = Document.game == game.project
    if growth > 0:
        if stored_bytes(db, in_game, Document.owner == player.sub) + growth > settings.PLAYER_MAX_BYTES:
            raise HTTPException(
                status_code=413, detail="Delete some of your data first, your storage for this game is full"
            )
        if stored_bytes(db, in_game) + growth > settings.GAME_MAX_BYTES:
            raise HTTPException(
                status_code=507, detail="Ask the author of this game to free some space, its storage is full"
            )

    if document is None:
        document = Document(game=game.project, collection=collection, owner=player.sub, id=document_id)
        db.add(document)
    document.owner_name = player.username
    document.data = encoded
    document.public = body.public
    document.size = size
    document.updated_at = time.time_ns() // 1_000_000
    db.commit()
    return view_document(document, player)


@router.delete("/db/{collection}/{document_id}")
def delete_document(
    collection: Name,
    document_id: Name,
    game: Game = Depends(current_game),
    player: PlayerSession = Depends(current_player),
    db: Session = Depends(get_db),
) -> DeletedView:
    lock_storage(db)
    document = db.get(Document, (game.project, collection, player.sub, document_id))
    if document is not None:
        db.delete(document)
        db.commit()
    return DeletedView(deleted=document is not None)
