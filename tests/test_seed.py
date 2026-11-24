"""Tests for loading the question bank into the database."""

from sqlmodel import Session, select

from app.models import Category, Question
from app.seed import seed_questions
from tests.conftest import SMALL_FILE


def test_seed_inserts_categories_and_questions(session):
    inserted = seed_questions(session, SMALL_FILE)
    assert inserted == 6
    assert len(session.exec(select(Category)).all()) == 2
    question = session.exec(select(Question)).first()
    assert len(question.options) == 4
    assert 0 <= question.correct_option <= 3


def test_seed_is_skipped_when_data_exists(session):
    seed_questions(session, SMALL_FILE)
    assert seed_questions(session, SMALL_FILE) == 0
    assert len(session.exec(select(Question)).all()) == 6


def test_app_starts_and_seeds(client, engine):
    with Session(engine) as db_session:
        assert len(db_session.exec(select(Category)).all()) == 2
