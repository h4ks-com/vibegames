from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import game_data
from app import login
from app.routes import router
from app.subdomain_handler import SubdomainStaticFiles

app = FastAPI(
    title="Project manager API",
    description="Manage and browse github game projects",
    redirect_slashes=True,
)

app.include_router(router)
app.include_router(login.router)
app.include_router(game_data.router)
app.mount("/", SubdomainStaticFiles(directory="static", html=True), name="static")


# We leave credentials off, so no other site or game can read an answer that depends on a player's cookie.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
