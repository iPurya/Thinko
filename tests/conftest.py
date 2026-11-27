"""Shared pytest fixtures and helpers.

Every test gets a fresh in-memory SQLite database, so tests never touch the
real `quizrush.db` file and never affect each other.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app import config, database
from app.main import app

FIXTURES_DIR = Path(__file__).parent / "fixtures"
SMALL_FILE = FIXTURES_DIR / "questions_small.json"


@pytest.fixture
def anyio_backend() -> str:
    """Run `@pytest.mark.anyio` tests on asyncio (what FastAPI uses)."""
    return "asyncio"


@pytest.fixture(autouse=True)
def clear_rooms() -> Iterator[None]:
    """Make sure no room leaks from one test into the next."""
    yield
    from app.rooms import manager

    # Stop background tasks of rooms that are still alive, then forget them.
    for room in manager.rooms.values():
        for task in (room.game_task, room.cleanup_task):
            if task is not None and not task.done():
                loop = task.get_loop()
                if not loop.is_closed():
                    loop.call_soon_threadsafe(task.cancel)
    manager.rooms.clear()


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    """Create an in-memory database and make the app use it."""
    # StaticPool keeps one shared connection, so the in-memory database
    # survives between sessions and threads during a test.
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(test_engine)
    monkeypatch.setattr(database, "engine", test_engine)
    yield test_engine
    test_engine.dispose()  # close the connection when the test is done


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """A database session on the test database."""
    with Session(engine) as db_session:
        yield db_session


@pytest.fixture
def client(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """A test client running the whole app with the small question file."""
    monkeypatch.setattr(config, "QUESTIONS_FILE", SMALL_FILE)
    # Using `with` runs the lifespan (table creation + seeding) and keeps a
    # single event loop alive, which background room tasks need.
    with TestClient(app) as test_client:
        yield test_client


# --- Helpers ----------------------------------------------------------------


def register(client: TestClient, username: str, password: str = "pass1234") -> None:
    """Register (and therefore log in) a user."""
    response = client.post(
        "/register",
        data={"username": username, "password": password, "confirm": password},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text


def login_as_guest(client: TestClient, nickname: str) -> None:
    """Continue as a guest with the given nickname."""
    response = client.post("/guest", data={"nickname": nickname}, follow_redirects=False)
    assert response.status_code == 303, response.text


def create_room(client: TestClient, name: str = "Test Room", login: bool = True) -> str:
    """Create a mixed, 5-question, 10-second room and return its code.

    When `login` is True, the client first becomes the guest "Sara".
    """
    if login:
        login_as_guest(client, "Sara")
    response = client.post(
        "/rooms",
        data={"name": name, "category_id": "mixed", "question_count": "5", "seconds": "10"},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    return response.headers["location"].rsplit("/", 1)[-1]


def receive_until(ws, needle: str, limit: int = 20) -> str:
    """Read WebSocket messages until one contains `needle`; return that message."""
    for _ in range(limit):
        message = ws.receive_text()
        if needle in message:
            return message
    raise AssertionError(f"{needle!r} not received in {limit} messages")
