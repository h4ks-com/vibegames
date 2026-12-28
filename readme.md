# VibeGames API

https://games.h4ks.com

Showroom for shitty vibed projects. Synced to github for easy access and collaboration.

## Saving data in games

Games can know who is playing and save data for each player. See [docs/game-data.md](docs/game-data.md).

## API
```sh
cd api
poetry install
poetry run python -m app
```

## Frontend
```sh
cd frontend
npm install
npm run dev
```


## Local dev
TODO compose.yaml

```sh
make run-api
make run-frontend
make run-webcapture
```
