"""Checks that the real question bank file is complete and well-formed."""

import json

from app import config
from app.seed import seed_questions

EXPECTED_CATEGORIES = ["General Knowledge", "Science", "Geography", "History", "Technology", "Sports"]


def load_bank() -> list[dict]:
    """Read data/questions.json."""
    return json.loads(config.QUESTIONS_FILE.read_text(encoding="utf-8"))


def test_question_bank_is_valid():
    data = load_bank()
    assert [c["name"] for c in data] == EXPECTED_CATEGORIES
    for category in data:
        assert category["emoji"] and category["description"]
        assert len(category["questions"]) == 15
        for q in category["questions"]:
            assert len(q["options"]) == 4 and len(set(q["options"])) == 4, q["text"]
            assert q["answer"] in (0, 1, 2, 3)
            assert q["text"].endswith("?")


def test_question_texts_are_unique():
    texts = [q["text"] for c in load_bank() for q in c["questions"]]
    assert len(texts) == len(set(texts))


def test_question_bank_seeds(session):
    assert seed_questions(session, config.QUESTIONS_FILE) == 90
