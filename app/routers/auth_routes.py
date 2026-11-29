"""Landing page, registration, login, guest mode and logout."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, func, select

from app.auth import (
    get_current_player,
    hash_password,
    validate_nickname,
    validate_password,
    validate_username,
    verify_password,
)
from app.database import SessionDep
from app.models import Category, Question, User
from app.rooms import manager
from app.templating import templates

router = APIRouter()


def go_to_lobby() -> RedirectResponse:
    """Redirect to the lobby. 303 tells the browser to follow with a GET."""
    return RedirectResponse("/lobby", status_code=303)


def landing_context(session: Session) -> dict:
    """Real numbers for the welcome page: categories, question counts and live activity."""
    # One query: how many questions each category has.
    counts = dict(
        session.exec(select(Question.category_id, func.count(Question.id)).group_by(Question.category_id)).all()
    )
    categories = session.exec(select(Category).order_by(Category.name)).all()
    rooms = manager.list_rooms()
    return {
        "player": None,
        "categories": categories,
        "question_counts": counts,
        "total_questions": sum(counts.values()),
        "live_rooms": len(rooms),
        "players_online": sum(len(room.players) for room in rooms),
    }


@router.get("/", response_class=HTMLResponse)
def landing(request: Request, session: SessionDep):
    """Show the welcome page, or skip it if the visitor is already known."""
    if get_current_player(request, session) is not None:
        return go_to_lobby()
    return templates.TemplateResponse(request, "index.html", landing_context(session))


@router.get("/register", response_class=HTMLResponse)
def register_form(request: Request):
    """Show the empty registration form."""
    return templates.TemplateResponse(request, "register.html", {"player": None})


@router.post("/register", response_class=HTMLResponse)
def register(
    request: Request,
    session: SessionDep,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    confirm: Annotated[str, Form()],
):
    """Create an account and log the new user in."""
    username = username.strip()
    error = validate_username(username) or validate_password(password)
    if error is None and password != confirm:
        error = "Passwords do not match."
    if error is None and session.exec(select(User).where(User.username == username)).first():
        error = "This username is already taken."

    if error:
        context = {"player": None, "error": error, "username": username}
        return templates.TemplateResponse(request, "register.html", context, status_code=400)

    user = User(username=username, password_hash=hash_password(password))
    session.add(user)
    session.commit()
    session.refresh(user)

    request.session.clear()
    request.session["user_id"] = user.id
    return go_to_lobby()


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    """Show the empty login form."""
    return templates.TemplateResponse(request, "login.html", {"player": None})


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    session: SessionDep,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
):
    """Log in with username and password."""
    user = session.exec(select(User).where(User.username == username.strip())).first()
    # Same message for "no such user" and "wrong password", so the form
    # does not reveal which usernames exist.
    if user is None or not verify_password(password, user.password_hash):
        context = {"player": None, "error": "Wrong username or password.", "username": username}
        return templates.TemplateResponse(request, "login.html", context, status_code=400)

    request.session.clear()
    request.session["user_id"] = user.id
    return go_to_lobby()


@router.post("/guest", response_class=HTMLResponse)
def continue_as_guest(request: Request, session: SessionDep, nickname: Annotated[str, Form()]):
    """Play without an account: only a nickname is needed."""
    nickname = nickname.strip()
    error = validate_nickname(nickname)
    if error:
        context = landing_context(session) | {"guest_error": error, "nickname": nickname}
        return templates.TemplateResponse(request, "index.html", context, status_code=400)

    request.session.clear()
    request.session["guest_id"] = uuid.uuid4().hex
    request.session["guest_name"] = nickname
    return go_to_lobby()


@router.post("/logout")
def logout(request: Request):
    """Forget who the visitor is and go back to the landing page."""
    request.session.clear()
    return RedirectResponse("/", status_code=303)
