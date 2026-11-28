"""Tests for the in-memory room manager."""

import anyio
import pytest

from app import config
from app.auth import PlayerIdentity
from app.rooms import JoinError, RoomState, manager

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def short_grace(monkeypatch):
    """Delete empty rooms after 0.05 s instead of 10 s."""
    monkeypatch.setattr(config, "EMPTY_ROOM_GRACE_SECONDS", 0.05)


def make_room():
    return manager.create_room("Test", None, "Mixed", "🎲", 5, 10)


def person(name: str) -> PlayerIdentity:
    return PlayerIdentity(id=f"guest-{name}", name=name, is_guest=True, user_id=None)


async def test_create_and_list():
    room = make_room()
    assert manager.get(room.code) is room
    assert len(room.code) == 6
    assert manager.list_rooms() == [room]


async def test_first_player_is_host():
    room = make_room()
    alice = manager.join(room, person("alice"), object())
    manager.join(room, person("bob"), object())
    assert room.host_id == alice.id
    assert room.host_name == "alice"


async def test_full_room_rejects():
    room = make_room()
    for i in range(config.MAX_PLAYERS):
        manager.join(room, person(f"p{i}"), object())
    with pytest.raises(JoinError, match="This room is full."):
        manager.join(room, person("late"), object())


async def test_cannot_join_running_game():
    room = make_room()
    room.state = RoomState.QUESTION
    with pytest.raises(JoinError, match="already started"):
        manager.join(room, person("alice"), object())


async def test_rejoin_replaces_websocket():
    room = make_room()
    ws1, ws2 = object(), object()
    alice = manager.join(room, person("alice"), ws1)
    manager.join(room, person("alice"), ws2)
    # The old tab closing must not disconnect alice.
    assert manager.disconnect(room, alice.id, ws1) is False
    assert alice.id in room.players
    assert room.players[alice.id].websocket is ws2


async def test_host_handover():
    room = make_room()
    ws = object()
    alice = manager.join(room, person("alice"), ws)
    bob = manager.join(room, person("bob"), object())
    manager.disconnect(room, alice.id, ws)
    assert room.host_id == alice.id  # still host while she may come back (page refresh)
    assert manager.remove_if_disconnected(room, alice.id) is True
    assert room.host_id == bob.id


async def test_disconnected_player_stays_until_removed():
    room = make_room()
    ws = object()
    alice = manager.join(room, person("alice"), ws)
    assert manager.disconnect(room, alice.id, ws) is True
    assert alice.id in room.players and alice.websocket is None


async def test_removing_last_player_deletes_room():
    room = make_room()
    ws = object()
    alice = manager.join(room, person("alice"), ws)
    manager.disconnect(room, alice.id, ws)
    manager.remove_if_disconnected(room, alice.id)
    assert manager.get(room.code) is None


async def test_reconnected_player_is_not_removed():
    room = make_room()
    ws = object()
    alice = manager.join(room, person("alice"), ws)
    manager.disconnect(room, alice.id, ws)
    manager.join(room, person("alice"), object())  # page refresh
    assert manager.remove_if_disconnected(room, alice.id) is False
    assert manager.get(room.code) is room and alice.id in room.players


async def test_disconnected_player_can_rejoin_running_game():
    room = make_room()
    ws = object()
    alice = manager.join(room, person("alice"), ws)
    room.state = RoomState.QUESTION
    manager.disconnect(room, alice.id, ws)
    assert manager.join(room, person("alice"), object()) is alice


async def test_unjoined_new_room_is_deleted():
    room = make_room()
    await anyio.sleep(0.15)
    assert manager.get(room.code) is None


async def test_everyone_answered():
    room = make_room()
    alice = manager.join(room, person("alice"), object())
    bob = manager.join(room, person("bob"), object())
    alice.answer = 1
    assert not room.everyone_answered()
    bob.answer = 2
    assert room.everyone_answered()


async def test_disconnected_players_are_not_waited_for():
    room = make_room()
    alice = manager.join(room, person("alice"), object())
    bob_ws = object()
    bob = manager.join(room, person("bob"), bob_ws)
    room.state = RoomState.QUESTION
    alice.answer = 1
    manager.disconnect(room, bob.id, bob_ws)
    assert room.everyone_answered()
    assert room.all_answered.is_set()
