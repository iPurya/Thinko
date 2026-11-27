"""The global leaderboard of registered players."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from sqlmodel import col, select

from app import config
from app.auth import get_current_player
from app.database import SessionDep
from app.models import User
from app.templating import templates

router = APIRouter()


@router.get("/leaderboard", response_class=HTMLResponse)
def leaderboard(request: Request, session: SessionDep):
    """Show the best players: highest total score first, then most wins."""
    query = (
        select(User)
        .where(User.games_played > 0)
        .order_by(col(User.total_score).desc(), col(User.wins).desc())
        .limit(config.LEADERBOARD_SIZE)
    )
    context = {
        "player": get_current_player(request, session),
        "users": session.exec(query).all(),
    }
    return templates.TemplateResponse(request, "leaderboard.html", context)
