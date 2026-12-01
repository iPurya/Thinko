"""Tests for registration, login, guest mode and logout."""

from sqlmodel import Session, select

from app.models import User
from tests.conftest import login_as_guest, register


def test_register_logs_in_and_redirects(client):
    response = client.post(
        "/register",
        data={"username": "alice", "password": "pass1234"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/lobby"


def test_register_duplicate_username(client):
    register(client, "alice")
    client.post("/logout")
    response = client.post(
        "/register", data={"username": "alice", "password": "pass1234"}
    )
    assert response.status_code == 400
    assert "already taken" in response.text


def test_register_rejects_bad_input(client):
    bad_forms = [
        {"username": "ab", "password": "pass1234"},
        {"username": "bad name!", "password": "pass1234"},
        {"username": "carol", "password": "123"},
    ]
    for data in bad_forms:
        assert client.post("/register", data=data).status_code == 400, data


def test_password_is_hashed(client, engine):
    register(client, "alice")
    with Session(engine) as session:
        assert session.exec(select(User)).one().password_hash != "pass1234"


def test_login_success_and_wrong_password(client):
    register(client, "alice")
    client.post("/logout")
    assert client.post("/login", data={"username": "alice", "password": "nope"}).status_code == 400
    response = client.post(
        "/login", data={"username": "alice", "password": "pass1234"}, follow_redirects=False
    )
    assert response.headers["location"] == "/lobby"


def test_guest_login(client):
    response = client.post("/guest", data={"nickname": "  Sara "}, follow_redirects=False)
    assert response.headers["location"] == "/lobby"
    assert client.post("/guest", data={"nickname": "x"}).status_code == 400


def test_landing_redirects_logged_in(client):
    login_as_guest(client, "Sara")
    assert client.get("/", follow_redirects=False).headers["location"] == "/lobby"


def test_landing_page_shows_options(client):
    html = client.get("/").text
    assert "Log in" in html and "Create an account" in html and 'action="/guest"' in html


def test_logout_clears_session(client):
    login_as_guest(client, "Sara")
    client.post("/logout")
    assert client.get("/", follow_redirects=False).status_code == 200


def test_landing_page_shows_categories_and_question_counts(client):
    html = client.get("/").text
    # The small test question file has 2 categories with 3 questions each.
    assert "Science" in html and "History" in html
    assert 'data-stat="questions">6<' in html
    assert 'data-stat="categories">2<' in html
    assert "3 questions" in html


def test_landing_page_shows_live_rooms(client):
    login_as_guest(client, "Host")
    client.post("/rooms", data={"name": "Live", "category_id": "mixed", "question_count": "5", "seconds": "10"})
    client.post("/logout")
    assert 'data-stat="rooms">1<' in client.get("/").text


def test_guest_error_keeps_landing_page_content(client):
    response = client.post("/guest", data={"nickname": "x"})
    assert response.status_code == 400
    assert "Nickname must be" in response.text
    assert "Science" in response.text


def test_register_form_has_no_confirm_password_field(client):
    html = client.get("/register").text
    assert 'name="password"' in html
    assert 'name="confirm"' not in html and "Confirm password" not in html


def test_static_files_are_versioned_for_cache_busting(client):
    html = client.get("/").text
    assert "/static/css/app.css?v=" in html
    assert "/static/img/logo.svg?v=" in html
