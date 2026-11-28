"""The room page and its WebSocket channel."""

import asyncio
import json

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session

from app import config, database
from app.auth import get_current_player
from app.database import SessionDep
from app.game import broadcast_lobby_state, handle_message, render, send_current_stage
from app.rooms import JoinError, manager
from app.templating import templates

router = APIRouter()


@router.get("/rooms/{code}", response_class=HTMLResponse)
def room_page(request: Request, code: str, session: SessionDep):
    """Show the room. The page then opens a WebSocket and the server fills it in."""
    player = get_current_player(request, session)
    if player is None:
        return RedirectResponse("/", status_code=303)
    room = manager.get(code)
    if room is None:
        return RedirectResponse("/lobby", status_code=303)
    return templates.TemplateResponse(request, "room.html", {"player": player, "room": room})


async def refuse(websocket: WebSocket, message: str) -> None:
    """Show an error message in the page and close the connection normally.

    A normal close (code 1000) tells htmx not to reconnect.
    """
    await websocket.send_text(render("partials/flash.html", message=message))
    await websocket.close()


@router.websocket("/ws/rooms/{code}")
async def room_socket(websocket: WebSocket, code: str):
    """One open connection per player per room, for the whole time they are in it."""
    await websocket.accept()

    with Session(database.engine) as session:
        identity = get_current_player(websocket, session)
    if identity is None:
        await refuse(websocket, "Please log in or continue as a guest first.")
        return

    room = manager.get(code)
    if room is None:
        await refuse(websocket, "This room no longer exists.")
        return

    try:
        player = manager.join(room, identity, websocket)
    except JoinError as error:
        await refuse(websocket, str(error))
        return

    await broadcast_lobby_state(room)
    # If a game is running (for example after a page refresh), catch up.
    await send_current_stage(room, player)

    try:
        # Wait for messages (button clicks) until the player disconnects.
        while True:
            text = await websocket.receive_text()
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                continue  # ignore anything that is not valid JSON
            if isinstance(data, dict):
                await handle_message(room, player, data)
    except WebSocketDisconnect:
        pass
    finally:
        if manager.disconnect(room, player.id, websocket):
            await broadcast_lobby_state(room)  # others see "reconnecting…"
            # Give the player a moment to come back, for example after a page refresh.
            await asyncio.sleep(config.EMPTY_ROOM_GRACE_SECONDS)
            if manager.remove_if_disconnected(room, player.id) and room.players:
                await broadcast_lobby_state(room)
