"""Tests for the global leaderboard page."""

from app.models import User


def add_user(session, name: str, score: int, games: int, wins: int = 0) -> None:
    session.add(User(username=name, password_hash="x", total_score=score, games_played=games, wins=wins))
    session.commit()


def test_leaderboard_orders_by_score(client, session):
    add_user(session, "bronze", 1500, 2)
    add_user(session, "gold", 9000, 3, wins=2)
    add_user(session, "silver", 4000, 1)
    add_user(session, "newbie", 0, 0)
    html = client.get("/leaderboard").text
    assert html.index("gold") < html.index("silver") < html.index("bronze")
    assert "newbie" not in html
    assert "9000" in html


def test_leaderboard_ties_are_broken_by_wins(client, session):
    add_user(session, "fewer_wins", 3000, 2, wins=0)
    add_user(session, "more_wins", 3000, 2, wins=1)
    html = client.get("/leaderboard").text
    assert html.index("more_wins") < html.index("fewer_wins")


def test_empty_leaderboard(client):
    assert "No games played yet." in client.get("/leaderboard").text
