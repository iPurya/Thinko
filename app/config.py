"""Application settings and game constants.

All values live in one place so they are easy to find and change.
Other modules read them as `config.NAME` at the moment they need them,
which also lets tests replace a value (for example, a shorter timer).
"""

import os
from pathlib import Path

# The project root folder (the one that contains `app/` and `data/`).
BASE_DIR = Path(__file__).resolve().parent.parent

# Used to sign the session cookie. Set a real secret in production.
SECRET_KEY: str = os.getenv("QUIZRUSH_SECRET_KEY", "dev-secret-change-me")

# SQLite database file, created automatically on first start.
DATABASE_URL: str = os.getenv("QUIZRUSH_DATABASE_URL", "sqlite:///quizrush.db")

# The question bank that is loaded into the database on first start.
QUESTIONS_FILE: Path = BASE_DIR / "data" / "questions.json"

# --- Game rules -------------------------------------------------------------
MAX_PLAYERS = 20                       # players allowed in one room
EMPTY_ROOM_GRACE_SECONDS = 10.0        # wait this long before deleting an empty room
REVEAL_SECONDS = 5.0                   # how long the answer + scoreboard is shown
QUESTION_COUNT_CHOICES = (5, 10, 15)   # options in the "create room" form
SECONDS_CHOICES = (10, 15, 20)         # seconds per question options
LOBBY_REFRESH_SECONDS = 3              # how often the lobby room list refreshes
LEADERBOARD_SIZE = 20                  # rows on the global leaderboard
SCOREBOARD_SIZE = 5                    # rows on the scoreboard between questions
