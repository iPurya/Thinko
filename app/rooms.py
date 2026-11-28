"""Rooms and players, kept in memory.

Rooms only exist while people are playing, so there is no reason to store
them in the database. A plain Python dictionary (code -> Room) is enough,
and deleting an empty room is just removing a key from it.

Note: because everything lives in this one process, the app must run with a
single worker. That is fine for a classroom-sized game.
"""

import asyncio
import secrets
import string
import time
from dataclasses import dataclass, field
from enum import StrEnum

from fastapi import WebSocket

from app import config
from app.auth import PlayerIdentity

ROOM_CODE_ALPHABET = string.ascii_uppercase + string.digits
ROOM_CODE_LENGTH = 6


class RoomState(StrEnum):
    """The phases a room goes through. See the state diagram in the README."""

    WAITING = "waiting"      # lobby of the room: people join, host can start
    QUESTION = "question"    # a question is on screen and the timer is running
    REVEAL = "reveal"        # the correct answer and scoreboard are shown
    FINISHED = "finished"    # the podium is shown; host can play again


class JoinError(Exception):
    """Raised when a player may not enter a room. The message is shown to them."""


@dataclass
class QuizQuestion:
    """A copy of one question, so the game never needs the database mid-game."""

    text: str
    options: list[str]
    correct: int


@dataclass
class Player:
    """Someone currently inside a room."""

    id: str
    name: str
    is_guest: bool
    user_id: int | None
    websocket: WebSocket | None = None
    score: int = 0
    answer: int | None = None          # chosen option for the current question
    answer_time: float | None = None   # seconds it took to answer
    last_points: int = 0               # points earned on the last question
    joined_at: float = field(default_factory=time.monotonic)


@dataclass
class Room:
    """A game room and everything about the game running in it."""

    code: str
    name: str
    category_id: int | None            # None means "Mixed" (all categories)
    category_name: str
    category_emoji: str
    question_count: int
    seconds: float                     # time limit per question
    host_id: str | None = None
    players: dict[str, Player] = field(default_factory=dict)
    state: RoomState = RoomState.WAITING
    questions: list[QuizQuestion] = field(default_factory=list)
    current_index: int = -1
    question_started_at: float = 0.0
    # Set as soon as every player has answered, so the question can end early.
    all_answered: asyncio.Event = field(default_factory=asyncio.Event)
    game_task: asyncio.Task | None = None
    cleanup_task: asyncio.Task | None = None
    created_at: float = field(default_factory=time.monotonic)

    @property
    def is_full(self) -> bool:
        """True when no more players fit in the room."""
        return len(self.players) >= config.MAX_PLAYERS

    @property
    def can_join(self) -> bool:
        """New players may only enter a waiting room that still has space."""
        return self.state == RoomState.WAITING and not self.is_full

    @property
    def host_name(self) -> str:
        """Display name of the host, or a dash if nobody is in the room."""
        host = self.players.get(self.host_id or "")
        return host.name if host else "—"

    @property
    def current_question(self) -> QuizQuestion | None:
        """The question being played right now, if any."""
        if 0 <= self.current_index < len(self.questions):
            return self.questions[self.current_index]
        return None

    def everyone_answered(self) -> bool:
        """True when every connected player has answered (and at least one is connected).

        Players who lost their connection are not waited for.
        """
        connected = [p for p in self.players.values() if p.websocket is not None]
        return bool(connected) and all(p.answer is not None for p in connected)


def generate_room_code() -> str:
    """A short random code like "K7QX2M" that players can read out loud."""
    return "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH))


class RoomManager:
    """Creates, finds and removes rooms, and moves players in and out of them."""

    def __init__(self) -> None:
        self.rooms: dict[str, Room] = {}

    def create_room(
        self,
        name: str,
        category_id: int | None,
        category_name: str,
        category_emoji: str,
        question_count: int,
        seconds: float,
    ) -> Room:
        """Create a new empty room."""
        code = generate_room_code()
        while code in self.rooms:  # extremely unlikely, but never reuse a code
            code = generate_room_code()

        room = Room(
            code=code,
            name=name,
            category_id=category_id,
            category_name=category_name,
            category_emoji=category_emoji,
            question_count=question_count,
            seconds=seconds,
        )
        self.rooms[code] = room
        # Nobody is connected yet; if the creator never arrives, remove the room.
        self.schedule_cleanup(room)
        return room

    def get(self, code: str) -> Room | None:
        """Find a room by its code."""
        return self.rooms.get(code)

    def list_rooms(self) -> list[Room]:
        """All rooms, newest first."""
        return sorted(self.rooms.values(), key=lambda room: room.created_at, reverse=True)

    def join(self, room: Room, identity: PlayerIdentity, websocket: WebSocket) -> Player:
        """Put a person into a room and return their Player."""
        existing = room.players.get(identity.id)
        if existing is not None:
            # Same person again (page refresh or a second tab): use the new connection.
            existing.websocket = websocket
            self._cancel_cleanup(room)
            return existing

        if room.state != RoomState.WAITING:
            raise JoinError("The game has already started.")
        if room.is_full:
            raise JoinError("This room is full.")

        player = Player(
            id=identity.id,
            name=identity.name,
            is_guest=identity.is_guest,
            user_id=identity.user_id,
            websocket=websocket,
        )
        room.players[player.id] = player
        if room.host_id is None:
            room.host_id = player.id  # the first person in becomes the host
        self._cancel_cleanup(room)
        return player

    def disconnect(self, room: Room, player_id: str, websocket: WebSocket) -> bool:
        """Mark a player as disconnected, but keep their place for now.

        Leaving and refreshing the page look the same to the server (the
        connection closes), so the player is only removed later by
        `remove_if_disconnected`, if they have not come back by then.
        Returns True if this was the player's current connection.
        """
        player = room.players.get(player_id)
        # If the player already reconnected on a newer connection, the old
        # connection closing must not affect them.
        if player is None or player.websocket is not websocket:
            return False

        player.websocket = None

        # If everyone still connected has answered, end the question now.
        if room.state == RoomState.QUESTION and room.everyone_answered():
            room.all_answered.set()
        return True

    def remove_if_disconnected(self, room: Room, player_id: str) -> bool:
        """Remove a player who did not come back. Returns True if they were removed."""
        player = room.players.get(player_id)
        if player is None or player.websocket is not None:
            return False  # already gone, or reconnected in time

        del room.players[player_id]

        if room.host_id == player_id:
            # Hand the host role to whoever has been in the room the longest.
            remaining = sorted(room.players.values(), key=lambda p: p.joined_at)
            room.host_id = remaining[0].id if remaining else None

        if not room.players:
            self.delete(room.code)  # nobody left: the room disappears
        return True

    def schedule_cleanup(self, room: Room) -> None:
        """Delete a new room after a short grace period if nobody has joined it.

        This covers a creator who never arrives in the room they created.
        """
        self._cancel_cleanup(room)
        room.cleanup_task = asyncio.get_running_loop().create_task(self._cleanup_later(room))

    def delete(self, code: str) -> None:
        """Remove a room and stop its game, if one is running."""
        room = self.rooms.pop(code, None)
        if room is not None and room.game_task is not None:
            room.game_task.cancel()

    async def _cleanup_later(self, room: Room) -> None:
        """Wait for the grace period, then delete the room if nobody came back."""
        await asyncio.sleep(config.EMPTY_ROOM_GRACE_SECONDS)
        if not room.players:
            self.delete(room.code)

    @staticmethod
    def _cancel_cleanup(room: Room) -> None:
        """Stop a pending cleanup, because someone is in the room again."""
        if room.cleanup_task is not None:
            room.cleanup_task.cancel()
            room.cleanup_task = None


# The single shared manager used by the whole app.
manager = RoomManager()
