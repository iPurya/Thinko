"""Application entry point.

Run it with:  uv run fastapi dev app/main.py
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session
from starlette.middleware.sessions import SessionMiddleware

from app import config, database
from app.routers import auth_routes, leaderboard_routes, lobby_routes, room_routes
from app.seed import seed_questions


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Prepare the database once when the server starts."""
    database.create_db_and_tables()
    with Session(database.engine) as session:
        seed_questions(session, config.QUESTIONS_FILE)
    yield


app = FastAPI(title="QuizRush", lifespan=lifespan)

# Signed cookie that remembers who the visitor is (user or guest).
app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, same_site="lax")

# CSS, images and other files served as-is.
app.mount("/static", StaticFiles(directory=config.BASE_DIR / "app" / "static"), name="static")

# Feature routers.
app.include_router(auth_routes.router)
app.include_router(lobby_routes.router)
app.include_router(room_routes.router)
app.include_router(leaderboard_routes.router)
