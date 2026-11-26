"""Game logic: scoring, sending HTML to players, and handling their messages.

How the real-time part works:
  * Every player in a room has one WebSocket connection.
  * The server renders small Jinja templates ("partials") and sends the HTML
    over that connection.
  * Each partial's root element has an `id` and `hx-swap-oob="true"`, so the
    htmx `ws` extension in the browser replaces the element with that id.
    No custom JavaScript is needed for this.
"""

from app.rooms import Player, Room, RoomState
from app.templating import templates


def calculate_points(is_correct: bool, elapsed: float, time_limit: float) -> int:
    """Points for one answer: 1000 for an instant correct answer, down to 500 at the buzzer.

    A wrong (or missing) answer is worth 0 points.
    """
    if not is_correct:
        return 0
    # Keep the elapsed time inside [0, time_limit] so the score stays in [500, 1000].
    elapsed = min(max(elapsed, 0.0), time_limit)
    return round(1000 - 500 * elapsed / time_limit)


# --- Sending HTML -------------------------------------------------------------


def render(template_name: str, **context) -> str:
    """Render a template to an HTML string (with automatic HTML escaping)."""
    return templates.get_template(template_name).render(**context)


async def send_to(player: Player, html: str) -> None:
    """Send HTML to one player. Errors are ignored: the player may have just left."""
    if player.websocket is None:
        return
    try:
        await player.websocket.send_text(html)
    except Exception:
        pass


async def broadcast(room: Room, template_name: str, **context) -> None:
    """Render a template for every player in the room and send it.

    It is rendered once per player because some parts are personal,
    for example the Start button only the host sees.
    """
    # Copy the list: players may leave while we are sending.
    for player in list(room.players.values()):
        html = render(template_name, room=room, player=player, **context)
        await send_to(player, html)


async def broadcast_lobby_state(room: Room) -> None:
    """Refresh the player list for everyone, and the waiting screen if not playing yet."""
    await broadcast(room, "partials/player_list.html")
    if room.state == RoomState.WAITING:
        await broadcast(room, "partials/waiting.html")


# --- Handling messages from players -----------------------------------------------


async def handle_message(room: Room, player: Player, data: dict) -> None:
    """React to a message a player sent (a button click in the browser)."""
    # Filled in by the game loop step.
    return None
