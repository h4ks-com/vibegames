# Saving data in games

A game at `https://<name>.games.h4ks.com` can know who is playing and save JSON for them. Add this script to the page:

```html
<script src="/__api/h4ks.js"></script>
```

```js
const user = await h4ks.user(); // { username: "alice" }, or null for a visitor

const saves = h4ks.db.collection("saves");
await saves.set("slot1", { level: 3, hp: 12 });
const save = await saves.get("slot1"); // null when it does not exist
console.log(save.data.level);

const levels = h4ks.db.collection("levels");
await levels.add({ name: "Lava cave", tiles: [0, 1, 1, 2] }, { public: true });
const newest = await levels.list({ limit: 10 });
```

## Functions

| Call | Result |
|---|---|
| `h4ks.user()` | The player, or `null` |
| `h4ks.login()` | Opens the h4ks login and returns to the game. Call it from a click. |
| `collection.set(id, data, { public })` | Saves an object under an id and replaces the old one |
| `collection.add(data, { public })` | Saves an object under a new random id |
| `collection.get(id)` | The player's own document, or `null` |
| `collection.list({ sort, limit, page, mine })` | Public documents and the player's own. `mine: true` lists only their own. |
| `collection.delete(id)` | Deletes the player's own document |

Collection names and ids can have up to 64 letters, digits and `_ . : -`.

A document looks like `{ id, data, public, owner, mine, updated_at }`, where `owner` is a username. `sort` takes a field of
`data`, with `-` for highest first. Lists show the newest first and up to 50 documents by default. `limit` can go up to
100, and `page: 2` returns the next ones.

Documents are private to their player unless saved with `public: true`. A failed call throws an error with a `message` and a
`status`, for example 401 when nobody is logged in.

## Login

Players who are logged in at h4ks.com are logged in to every game without seeing a login page. The server decides who they
are from a cookie that JavaScript cannot read.

## Safety

- Each game has its own data. A game cannot read or change what players saved in another game.
- Only the player can change or delete their documents.
- A game acts for the player inside its own data, so players can save any values they like there.
- Show text from other players with `textContent`. `innerHTML` would run any code they put in it.
- Anyone who can upload to a game can read what its players save there, so keep secrets out of it.
- Deleting a game deletes its data.

## Limits

| Limit | Default | Setting |
|---|---|---|
| One document | 32 KB | `DOCUMENT_MAX_BYTES` |
| One player in one game | 128 KB | `PLAYER_MAX_BYTES` |
| One game | 20 MB | `GAME_MAX_BYTES` |

Saving in a fast loop fails with status 429.

## Setup

Create a "Traditional web" application in Logto with the redirect URI `https://games.h4ks.com/__auth/callback`, then set
`LOGTO_CLIENT_ID` and `LOGTO_CLIENT_SECRET`. Also set `APP_URL=https://games.h4ks.com`, `BASE_DOMAIN=games.h4ks.com` and
`ENABLE_SUBDOMAINS=true`. The login cookies are only locked to one game when `APP_URL` starts with `https`.
