"""Tests for the room page and the WebSocket waiting room."""

from app.rooms import RoomState, manager
from tests.conftest import create_room, login_as_guest, receive_until


def test_room_page_requires_identity_and_known_room(client):
    assert client.get("/rooms/ABCDEF", follow_redirects=False).headers["location"] == "/"
    login_as_guest(client, "Sara")
    assert client.get("/rooms/ABCDEF", follow_redirects=False).headers["location"] == "/lobby"


def test_room_page_connects_to_websocket(client):
    code = create_room(client)
    html = client.get(f"/rooms/{code}").text
    assert f'ws-connect="/ws/rooms/{code}"' in html
    assert 'id="stage"' in html and 'id="player-list"' in html


def test_host_sees_start_button(client):
    code = create_room(client)
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        html = receive_until(ws, 'data-stage="waiting"')
        assert 'name="action"' in html and 'value="start"' in html


def test_second_player_sees_list_without_start(client):
    code = create_room(client)
    with client.websocket_connect(f"/ws/rooms/{code}") as host:
        receive_until(host, 'data-stage="waiting"')
        login_as_guest(client, "Bob")
        with client.websocket_connect(f"/ws/rooms/{code}") as bob:
            html = receive_until(bob, 'data-stage="waiting"')
            assert 'value="start"' not in html
            assert "Bob" in receive_until(host, "Bob")


def test_refresh_keeps_room(client):
    code = create_room(client)
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        receive_until(ws, 'data-stage="waiting"')
        room = manager.get(code)
        assert room is not None and len(room.players) == 1


def test_join_running_game_is_refused(client):
    code = create_room(client)
    manager.get(code).state = RoomState.QUESTION
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        assert "already started" in receive_until(ws, 'id="flash"')


def test_unknown_room_websocket_is_refused(client):
    login_as_guest(client, "Sara")
    with client.websocket_connect("/ws/rooms/NOPE00") as ws:
        assert "no longer exists" in receive_until(ws, 'id="flash"')


def test_names_are_escaped(client):
    login_as_guest(client, "<b>x</b>")
    code = create_room(client, name="<i>room</i>", login=False)
    assert "<i>room</i>" not in client.get("/lobby/rooms").text
    with client.websocket_connect(f"/ws/rooms/{code}") as ws:
        html = receive_until(ws, 'id="player-list"')
        assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html
