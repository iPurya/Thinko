"""Application entry point.

Run it with:  uv run fastapi dev app/main.py
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from app import config, database
from app.seed import seed_questions


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Prepare the database once when the server starts."""
    database.create_db_and_tables()
    with Session(database.engine) as session:
        seed_questions(session, config.QUESTIONS_FILE)
    yield


app = FastAPI(title="QuizRush", lifespan=lifespan)

# CSS, images and other files served as-is.
app.mount("/static", StaticFiles(directory=config.BASE_DIR / "app" / "static"), name="static")
