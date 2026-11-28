"""Game logic: scoring, sending HTML to players, and handling their messages.

How the real-time part works:
  * Every player in a room has one WebSocket connection.
  * The server renders small Jinja templates ("partials") and sends the HTML
    over that connection.
  * Each partial's root element has an `id` and `hx-swap-oob="true"`, so the
    htmx `ws` extension in the browser replaces the element with that id.
    No custom JavaScript is needed for this.
"""

import asyncio
import logging
import random
import time

from sqlmodel import Session, select

from app import config, database
from app.models import Question, User
from app.rooms import Player, QuizQuestion, Room, RoomState
from app.templating import templates

logger = logging.getLogger(__name__)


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
    """Refresh the player list for everyone, and the screens that depend on who is host."""
    await broadcast(room, "partials/player_list.html")
    if room.state == RoomState.WAITING:
        await broadcast(room, "partials/waiting.html")
    elif room.state == RoomState.FINISHED and room.host_id in room.players:
        # The host may have changed: make sure the host has the "Play again" button.
        host = room.players[room.host_id]
        await send_to(host, render("partials/podium.html", room=room, player=host, ranking=ranking(room)))


# --- Game flow ------------------------------------------------------------------


def pick_questions(session: Session, category_id: int | None, count: int) -> list[QuizQuestion]:
    """Choose `count` random questions (from one category, or from all for "Mixed")."""
    query = select(Question)
    if category_id is not None:
        query = query.where(Question.category_id == category_id)
    questions = session.exec(query).all()
    chosen = random.sample(questions, min(count, len(questions)))
    return [QuizQuestion(text=q.text, options=q.options, correct=q.correct_option) for q in chosen]


def ranking(room: Room) -> list[Player]:
    """Players ordered from the highest score to the lowest."""
    return sorted(room.players.values(), key=lambda p: p.score, reverse=True)


def seconds_left(room: Room) -> float:
    """How much time remains for the current question."""
    return max(0.0, room.seconds - (time.monotonic() - room.question_started_at))


def start_game(room: Room) -> None:
    """Load the questions and start the game loop in the background."""
    with Session(database.engine) as session:
        room.questions = pick_questions(session, room.category_id, room.question_count)
    for player in room.players.values():
        player.score = 0
    room.current_index = -1
    # Change the state right away, so a second "start" click is ignored
    # and the lobby shows the room as "In game".
    room.state = RoomState.QUESTION
    room.game_task = asyncio.get_running_loop().create_task(run_game(room))


async def run_game(room: Room) -> None:
    """Play every question: show it, wait, reveal the answer; then show the podium."""
    for index in range(len(room.questions)):
        # 1) Show the question.
        room.current_index = index
        room.state = RoomState.QUESTION
        for player in room.players.values():
            player.answer = None
            player.answer_time = None
            player.last_points = 0
        room.all_answered.clear()
        room.question_started_at = time.monotonic()
        await broadcast(room, "partials/question.html", seconds_left=room.seconds)
        await broadcast(room, "partials/answer_count.html")

        # 2) Wait until everyone answered or the time is up, whichever comes first.
        try:
            await asyncio.wait_for(room.all_answered.wait(), timeout=room.seconds)
        except TimeoutError:
            pass

        # 3) Give points and reveal the correct answer.
        room.state = RoomState.REVEAL
        question = room.current_question
        for player in room.players.values():
            if player.answer is not None:
                is_correct = player.answer == question.correct
                player.last_points = calculate_points(is_correct, player.answer_time, room.seconds)
                player.score += player.last_points
        await broadcast(room, "partials/reveal.html", ranking=ranking(room)[: config.SCOREBOARD_SIZE])
        await asyncio.sleep(config.REVEAL_SECONDS)

    # 4) Game over: save the results and show the podium.
    room.state = RoomState.FINISHED
    try:
        save_results(room)
    except Exception:
        # A database problem must not leave the players stuck: log it and show the podium anyway.
        logger.exception("Could not save the results of room %s", room.code)
    await broadcast(room, "partials/podium.html", ranking=ranking(room))
    await broadcast(room, "partials/answer_count.html")


def submit_answer(room: Room, player: Player, choice: int) -> bool:
    """Record a player's answer. Returns False if the answer is not allowed."""
    if room.state != RoomState.QUESTION or player.answer is not None:
        return False  # not answering time, or already answered (only the first answer counts)
    if not 0 <= choice <= 3:
        return False
    player.answer = choice
    player.answer_time = time.monotonic() - room.question_started_at
    return True


def save_results(room: Room) -> None:
    """Add this game's results to every registered player's totals."""
    players = [p for p in room.players.values() if p.user_id is not None]
    if not players:
        return
    top_score = max(p.score for p in room.players.values())
    with Session(database.engine) as session:
        for player in players:
            user = session.get(User, player.user_id)
            if user is None:
                continue
            user.total_score += player.score
            user.games_played += 1
            # Everyone sharing first place wins, but a win needs at least one point.
            if player.score == top_score and top_score > 0:
                user.wins += 1
            session.add(user)
        session.commit()


async def send_current_stage(room: Room, player: Player) -> None:
    """Show a (re)connecting player whatever is on screen for everyone else."""
    if room.state == RoomState.QUESTION:
        html = render("partials/question.html", room=room, player=player, seconds_left=seconds_left(room))
    elif room.state == RoomState.REVEAL:
        html = render("partials/reveal.html", room=room, player=player, ranking=ranking(room)[: config.SCOREBOARD_SIZE])
    elif room.state == RoomState.FINISHED:
        html = render("partials/podium.html", room=room, player=player, ranking=ranking(room))
    else:
        return  # the waiting screen is already sent by broadcast_lobby_state
    await send_to(player, html)
    await send_to(player, render("partials/answer_count.html", room=room, player=player))


# --- Handling messages from players -----------------------------------------------


async def handle_message(room: Room, player: Player, data: dict) -> None:
    """React to a message a player sent (a button click in the browser).

    Messages come from the browser, so anything unexpected is simply ignored.
    """
    action = data.get("action")
    is_host = player.id == room.host_id

    if action == "start":
        if is_host and room.state == RoomState.WAITING:
            start_game(room)

    elif action == "answer":
        try:
            choice = int(data["choice"])
        except (KeyError, TypeError, ValueError):
            return
        if submit_answer(room, player, choice):
            # Confirm to this player first, then update the counter for everyone.
            await send_to(player, render("partials/question.html", room=room, player=player, seconds_left=seconds_left(room)))
            await broadcast(room, "partials/answer_count.html")
            # Only now let the game loop move on, so the reveal arrives after the confirmation.
            if room.everyone_answered():
                room.all_answered.set()

    elif action == "play_again":
        if is_host and room.state == RoomState.FINISHED:
            room.state = RoomState.WAITING
            room.current_index = -1
            await broadcast(room, "partials/answer_count.html")
            await broadcast_lobby_state(room)
