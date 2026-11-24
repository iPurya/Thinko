"""Load the question bank from a JSON file into the database.

This runs every time the app starts, but it only inserts data when the
database is still empty, so questions are never duplicated.
"""

import json
from pathlib import Path

from sqlmodel import Session, select

from app.models import Category, Question


def seed_questions(session: Session, path: Path) -> int:
    """Insert categories and questions from `path`; return how many questions were added."""
    # If any category exists, the database was already filled before.
    if session.exec(select(Category)).first() is not None:
        return 0

    data = json.loads(path.read_text(encoding="utf-8"))
    inserted = 0
    for item in data:
        category = Category(
            name=item["name"],
            description=item["description"],
            emoji=item["emoji"],
        )
        session.add(category)
        session.flush()  # gives the category its id before we use it below

        for q in item["questions"]:
            a, b, c, d = q["options"]
            session.add(
                Question(
                    category_id=category.id,
                    text=q["text"],
                    option_a=a,
                    option_b=b,
                    option_c=c,
                    option_d=d,
                    correct_option=q["answer"],
                )
            )
            inserted += 1

    session.commit()
    return inserted
