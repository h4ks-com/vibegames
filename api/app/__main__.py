import asyncio
from concurrent.futures import ThreadPoolExecutor

import uvicorn

from app.db_migrations import run_migrations
from app.settings import settings

WORKERS = 4  # Number of worker threads for handling requests


if __name__ == "__main__":
    # We migrate before uvicorn starts, because every worker would otherwise run the migrations at the same time.
    run_migrations()

    app_identifier = "app:app"
    asyncio.get_event_loop().set_default_executor(ThreadPoolExecutor(max_workers=WORKERS))

    uvicorn.run(
        app_identifier,
        host="0.0.0.0",
        port=settings.PORT,
        reload=settings.RELOAD,
        workers=WORKERS,
        timeout_keep_alive=15,
        log_level="info",
    )
