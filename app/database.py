"""Database connection and session handling.

We use SQLModel, which combines SQLAlchemy (talking to the database) and
Pydantic (data validation) into simple Python classes.
"""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlmodel import Session, SQLModel, create_engine

from app import config

# The engine manages connections to the SQLite file.
# `check_same_thread=False` is needed because FastAPI may use the
# connection from different threads.
engine = create_engine(config.DATABASE_URL, connect_args={"check_same_thread": False})


def create_db_and_tables() -> None:
    """Create all tables defined in `app.models` if they do not exist yet."""
    # Importing the models registers them on SQLModel.metadata.
    from app import models  # noqa: F401

    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """Give one database session to a request and close it afterwards."""
    with Session(engine) as session:
        yield session


# Shortcut type for route parameters: `session: SessionDep`.
SessionDep = Annotated[Session, Depends(get_session)]
