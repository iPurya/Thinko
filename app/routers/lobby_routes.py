"""The lobby: list of rooms and the "create room" form."""

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import select

from app import config
from app.auth import get_current_player
from app.database import SessionDep
from app.models import Category
from app.rooms import manager
from app.templating import templates

router = APIRouter()

MIXED = "mixed"  # form value meaning "questions from every category"


def render_lobby(request: Request, session: SessionDep, player, error: str | None = None, form=None):
    """Render the full lobby page (used for the normal view and for form errors)."""
    context = {
        "player": player,
        "rooms": manager.list_rooms(),
        "categories": session.exec(select(Category).order_by(Category.name)).all(),
        "error": error,
        "form": form or {},
    }
    return templates.TemplateResponse(request, "lobby.html", context, status_code=400 if error else 200)


@router.get("/lobby", response_class=HTMLResponse)
def lobby(request: Request, session: SessionDep):
    """Show all rooms and the button to create a new one."""
    player = get_current_player(request, session)
    if player is None:
        return RedirectResponse("/", status_code=303)
    return render_lobby(request, session, player)


@router.get("/lobby/rooms", response_class=HTMLResponse)
def room_list(request: Request):
    """Only the room cards. htmx calls this every few seconds to keep the list fresh."""
    return templates.TemplateResponse(request, "partials/room_list.html", {"rooms": manager.list_rooms()})


@router.post("/rooms", response_class=HTMLResponse)
async def create_room(
    request: Request,
    session: SessionDep,
    name: Annotated[str, Form()],
    category_id: Annotated[str, Form()],
    question_count: Annotated[str, Form()],
    seconds: Annotated[str, Form()],
):
    """Create a room from the form and send the creator into it.

    This route is `async` because creating a room starts a background
    cleanup timer, which needs the running event loop.
    """
    player = get_current_player(request, session)
    if player is None:
        return RedirectResponse("/", status_code=303)

    form = {"name": name, "category_id": category_id, "question_count": question_count, "seconds": seconds}
    name = name.strip()

    # Validate every field. Values come from the browser, so never trust them.
    error = None
    if not 1 <= len(name) <= 40:
        error = "Room name must be 1–40 characters."
    # isdecimal() only accepts the digits 0-9 (isdigit() would also accept "²").
    elif not question_count.isdecimal() or int(question_count) not in config.QUESTION_COUNT_CHOICES:
        error = "Please choose a valid number of questions."
    elif not seconds.isdecimal() or int(seconds) not in config.SECONDS_CHOICES:
        error = "Please choose a valid time per question."

    category = None
    if error is None and category_id != MIXED:
        category = session.get(Category, int(category_id)) if category_id.isdecimal() else None
        if category is None:
            error = "Please choose a valid category."

    if error:
        return render_lobby(request, session, player, error=error, form=form)

    room = manager.create_room(
        name=name,
        category_id=category.id if category else None,
        category_name=category.name if category else "Mixed",
        category_emoji=category.emoji if category else "🎲",
        question_count=int(question_count),
        seconds=int(seconds),
    )
    return RedirectResponse(f"/rooms/{room.code}", status_code=303)
