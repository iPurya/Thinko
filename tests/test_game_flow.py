"""End-to-end tests of a game played over the WebSocket."""

import time

import anyio
import pytest
from sqlmodel import Session, select

from app import config
from app.auth import PlayerIdentity
from app.game import start_game
from app.models import User
from app.rooms import RoomState, manager
from app.seed import seed_questions
from tests.conftest import SMALL_FILE, create_room, login_as_guest, receive_until, register


@pytest.fixture(autouse=True)
def fast_game(monkeypatch):
    """Shorten the pauses so a whole game takes about a second."""
    monkeypatch.setattr(config, "REVEAL_SECONDS", 0.05)
    monkeypatch.setattr(config, "EMPTY_ROOM_GRACE_SECONDS", 0.05)


def wait_for(condition, timeout: float = 2.0) -> None:
    """Poll until `condition()` is true (the game runs in another thread)."""
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition was never met"
        time.sleep(0.01)


def test_full_game_saves_results(client, engine):
    register(client, "alice")
    code = create_room(client, login=False)  # a 5-question room
    room = manager.get(code)
    room.seconds = 1
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        ws.send_json({"action": "start"})
        for _ in range(5):
            receive_until(ws, 'data-stage="question"')
            ws.send_json({"action": "answer", "choice": str(room.current_question.correct)})
            assert "Correct" in receive_until(ws, 'data-stage="reveal"')
        assert "alice" in receive_until(ws, 'data-stage="podium"')
    with Session(engine) as session:
        user = session.exec(select(User)).one()
        assert user.games_played == 1
        assert user.wins == 1
        assert user.total_score >= 5 * 500


def test_no_answer_scores_zero(client):
    code = create_room(client)
    room = manager.get(code)
    room.seconds = 0.2
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        ws.send_json({"action": "start"})
        assert "Time's up" in receive_until(ws, 'data-stage="reveal"')
        receive_until(ws, 'data-stage="podium"')
        assert next(iter(room.players.values())).score == 0


def test_wrong_answer_scores_zero(client):
    code = create_room(client)
    room = manager.get(code)
    room.seconds = 1
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        ws.send_json({"action": "start"})
        receive_until(ws, 'data-stage="question"')
        wrong = (room.current_question.correct + 1) % 4
        ws.send_json({"action": "answer", "choice": str(wrong)})
        assert "Wrong answer" in receive_until(ws, 'data-stage="reveal"')
        assert next(iter(room.players.values())).score == 0


def test_forged_input_is_ignored(client):
    code = create_room(client)  # Sara is the host
    room = manager.get(code)
    with client.websocket_connect(f"/ws/rooms/{code}") as host:
        receive_until(host, 'data-stage="waiting"')
        login_as_guest(client, "Bob")
        with client.websocket_connect(f"/ws/rooms/{code}") as bob:
            receive_until(bob, 'data-stage="waiting"')
            bob.send_json({"action": "start"})  # Bob is not the host
            bob.send_text("this is not json")
            bob.send_json({"no_action": True})
            time.sleep(0.1)
            assert room.state == RoomState.WAITING

            host.send_json({"action": "start"})
            receive_until(host, 'data-stage="question"')
            host.send_json({"action": "answer", "choice": "9"})
            host.send_json({"action": "answer", "choice": "abc"})
            host.send_json({"action": "answer"})
            time.sleep(0.1)
            sara = room.players[room.host_id]
            assert sara.answer is None

            host.send_json({"action": "answer", "choice": "0"})
            assert "Answer locked in" in receive_until(host, "Answer locked in")
            assert sara.answer == 0


def test_only_first_answer_counts(client):
    code = create_room(client)
    room = manager.get(code)
    with client.websocket_connect(f"/ws/rooms/{code}") as host:
        receive_until(host, 'data-stage="waiting"')
        login_as_guest(client, "Bob")
        with client.websocket_connect(f"/ws/rooms/{code}") as bob:
            receive_until(bob, 'data-stage="waiting"')
            host.send_json({"action": "start"})
            receive_until(host, 'data-stage="question"')
            host.send_json({"action": "answer", "choice": "0"})
            host.send_json({"action": "answer", "choice": "1"})
            receive_until(bob, "1 of 2 answered")
            time.sleep(0.1)
            assert room.players[room.host_id].answer == 0


def test_everyone_answering_ends_question_early(client):
    code = create_room(client)
    room = manager.get(code)  # 10 seconds per question
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        ws.send_json({"action": "start"})
        receive_until(ws, 'data-stage="question"')
        started = time.monotonic()
        ws.send_json({"action": "answer", "choice": "0"})
        receive_until(ws, 'data-stage="reveal"')
        assert time.monotonic() - started < 2
        assert room.state in (RoomState.REVEAL, RoomState.QUESTION)


def test_play_again_returns_to_waiting(client):
    code = create_room(client)
    room = manager.get(code)
    room.seconds = 0.1
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        ws.send_json({"action": "start"})
        podium = receive_until(ws, 'data-stage="podium"')
        assert 'value="play_again"' in podium
        ws.send_json({"action": "play_again"})
        receive_until(ws, 'data-stage="waiting"')
        assert room.state == RoomState.WAITING


def test_reconnect_during_game_shows_current_question(client):
    code = create_room(client)
    room = manager.get(code)
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        ws.send_json({"action": "start"})
        receive_until(ws, 'data-stage="question"')
        # A second connection for the same person, like a page refresh.
        with client.websocket_connect(f"/ws/rooms/{code}") as again:
            html = receive_until(again, 'data-stage="')
            assert 'data-stage="question"' in html
            assert room.current_question.text.replace("'", "&#39;").replace('"', "&#34;") in html


def test_lobby_shows_room_in_game(client):
    code = create_room(client)
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        ws.send_json({"action": "start"})
        receive_until(ws, 'data-stage="question"')
        assert "In game" in client.get("/lobby/rooms").text


class FakeWebSocket:
    """Stands in for a browser connection; it just collects what is sent."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_text(self, text: str) -> None:
        self.sent.append(text)


@pytest.mark.anyio
async def test_last_player_leaving_mid_game_deletes_room(engine):
    with Session(engine) as session:
        seed_questions(session, SMALL_FILE)
    room = manager.create_room("Test", None, "Mixed", "🎲", 5, 10)
    ws = FakeWebSocket()
    alice = manager.join(room, PlayerIdentity("guest-a", "alice", True, None), ws)
    start_game(room)
    await anyio.sleep(0.01)
    assert any('data-stage="question"' in m for m in ws.sent)

    manager.disconnect(room, alice.id, ws)
    manager.remove_if_disconnected(room, alice.id)
    await anyio.sleep(0.05)
    assert manager.get(room.code) is None
    assert room.game_task.done()


def test_refresh_mid_game_keeps_player_and_score(client, monkeypatch):
    monkeypatch.setattr(config, "EMPTY_ROOM_GRACE_SECONDS", 3)
    code = create_room(client)
    room = manager.get(code)
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        ws.send_json({"action": "start"})
        receive_until(ws, 'data-stage="question"')
        ws.send_json({"action": "answer", "choice": str(room.current_question.correct)})
        receive_until(ws, 'data-stage="reveal"')
    # The first connection is now closed, exactly like a page refresh.
    score = next(iter(room.players.values())).score
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        html = receive_until(ws, 'data-stage="')
        assert 'data-stage="' in html and "already started" not in html
        assert len(room.players) == 1
        assert next(iter(room.players.values())).score >= score > 0


def test_host_refresh_in_waiting_room_keeps_host_role(client, monkeypatch):
    monkeypatch.setattr(config, "EMPTY_ROOM_GRACE_SECONDS", 3)
    code = create_room(client)
    room = manager.get(code)
    with client.websocket_connect(f"/ws/rooms/{code}") as host:
        receive_until(host, 'data-stage="waiting"')
    host_id = room.host_id
    login_as_guest(client, "Bob")
    with client.websocket_connect(f"/ws/rooms/{code}") as bob:
        receive_until(bob, 'data-stage="waiting"')
        assert room.host_id == host_id


def test_new_host_at_podium_can_play_again(client):
    code = create_room(client)  # Sara is the host
    room = manager.get(code)
    room.seconds = 0.1
    with client.websocket_connect(f"/ws/rooms/{code}") as host:
        receive_until(host, 'data-stage="waiting"')
        login_as_guest(client, "Bob")
        with client.websocket_connect(f"/ws/rooms/{code}") as bob:
            receive_until(bob, 'data-stage="waiting"')
            host.send_json({"action": "start"})
            receive_until(bob, 'data-stage="podium"')
            host.close()
            # After the grace period Bob becomes host and gets the "Play again" button.
            assert 'value="play_again"' in receive_until(bob, 'value="play_again"')


def test_database_error_at_the_end_still_shows_podium(client, monkeypatch):
    def broken_save(room):
        raise RuntimeError("database is locked")

    monkeypatch.setattr("app.game.save_results", broken_save)
    code = create_room(client)
    manager.get(code).seconds = 0.1
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        ws.send_json({"action": "start"})
        receive_until(ws, 'data-stage="podium"')
