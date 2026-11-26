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
    manager.leave(room, alice.id, ws1)  # the old tab closing must not remove alice
    assert alice.id in room.players
    assert room.players[alice.id].websocket is ws2


async def test_host_handover():
    room = make_room()
    ws = object()
    alice = manager.join(room, person("alice"), ws)
    bob = manager.join(room, person("bob"), object())
    manager.leave(room, alice.id, ws)
    assert room.host_id == bob.id


async def test_empty_room_is_deleted_after_grace():
    room = make_room()
    ws = object()
    alice = manager.join(room, person("alice"), ws)
    manager.leave(room, alice.id, ws)
    await anyio.sleep(0.15)
    assert manager.get(room.code) is None


async def test_rejoin_within_grace_keeps_room():
    room = make_room()
    ws = object()
    alice = manager.join(room, person("alice"), ws)
    manager.leave(room, alice.id, ws)
    manager.join(room, person("alice"), object())
    await anyio.sleep(0.15)
    assert manager.get(room.code) is room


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
