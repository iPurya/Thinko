"""Database tables.

Only data that must survive a server restart lives here: users and the
question bank. Rooms and running games are kept in memory (see `rooms.py`).
"""

from datetime import UTC, datetime

from sqlmodel import Field, SQLModel


class User(SQLModel, table=True):
    """A registered player. Guests are never stored in the database."""

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True, max_length=20)
    password_hash: str
    total_score: int = 0
    games_played: int = 0
    wins: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Category(SQLModel, table=True):
    """A group of questions, for example "Science"."""

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(unique=True)
    description: str
    emoji: str


class Question(SQLModel, table=True):
    """A multiple-choice question with exactly four options."""

    id: int | None = Field(default=None, primary_key=True)
    category_id: int = Field(foreign_key="category.id", index=True)
    text: str
    # Four separate columns keep the table simple and easy to read.
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    correct_option: int  # index of the right option: 0, 1, 2 or 3

    @property
    def options(self) -> list[str]:
        """The four options as a list, in order A, B, C, D."""
        return [self.option_a, self.option_b, self.option_c, self.option_d]
