"""Tests for the lobby page, the live room list and room creation."""

import pytest

from app.rooms import manager
from tests.conftest import login_as_guest

VALID_FORM = {"name": "Room", "category_id": "mixed", "question_count": "5", "seconds": "10"}


def test_lobby_requires_identity(client):
    response = client.get("/lobby", follow_redirects=False)
    assert response.headers["location"] == "/"


def test_lobby_page_renders(client):
    login_as_guest(client, "Sara")
    html = client.get("/lobby").text
    assert "Create room" in html
    assert 'hx-get="/lobby/rooms"' in html
    assert "Science" in html  # categories offered in the form


def test_create_room_and_list(client):
    login_as_guest(client, "Sara")
    response = client.post(
        "/rooms",
        data={"name": "Friday Quiz", "category_id": "mixed", "question_count": "5", "seconds": "10"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"].startswith("/rooms/")
    html = client.get("/lobby/rooms").text
    assert "Friday Quiz" in html and "0/20" in html and "Waiting" in html


def test_create_room_with_category(client, session):
    login_as_guest(client, "Sara")
    from sqlmodel import select

    from app.models import Category

    science = session.exec(select(Category).where(Category.name == "Science")).one()
    client.post("/rooms", data=VALID_FORM | {"category_id": str(science.id)}, follow_redirects=False)
    room = manager.list_rooms()[0]
    assert room.category_id == science.id and room.category_name == "Science"


def test_empty_lobby_message(client):
    login_as_guest(client, "Sara")
    assert "No rooms yet" in client.get("/lobby/rooms").text


@pytest.mark.parametrize(
    "override",
    [
        {"name": "  "},
        {"category_id": "9999"},
        {"category_id": "abc"},
        {"question_count": "999"},
        {"seconds": "3"},
        {"name": "x" * 41},
        {"question_count": "\u00b2"},
        {"seconds": "\u00b2"},
        {"category_id": "\u00b2"},
    ],
)
def test_create_room_rejects_tampered_form(client, override):
    login_as_guest(client, "Sara")
    response = client.post("/rooms", data=VALID_FORM | override)
    assert response.status_code == 400
    assert manager.rooms == {}


def test_create_room_form_uses_choice_buttons_not_dropdowns(client):
    login_as_guest(client, "Sara")
    html = client.get("/lobby").text
    assert "<select" not in html
    assert 'type="radio" name="category_id" value="mixed" checked' in html
    assert 'type="radio" name="question_count" value="5" checked' in html
    assert 'type="radio" name="seconds" value="10" checked' in html


def test_create_room_form_keeps_choices_after_error(client):
    login_as_guest(client, "Sara")
    html = client.post(
        "/rooms", data={"name": " ", "category_id": "mixed", "question_count": "15", "seconds": "20"}
    ).text
    assert 'type="radio" name="question_count" value="15" checked' in html
    assert 'type="radio" name="seconds" value="20" checked' in html
