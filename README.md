# Thinko

A small, real-time multiplayer quiz website in the spirit of Kahoot.
It is planned to be published at **thinko.fun**.
Players join a room, everyone sees the same question at the same time, and
faster correct answers earn more points.

Built as a university project: the code is intentionally simple and
commented so it is easy to read and present.

## Features

- **Simple accounts** — register with a username and password (no email), or
  continue as a **guest** with just a nickname.
- **Question bank** — 90 multiple-choice questions (4 options each) in 6
  categories, loaded from `data/questions.json`.
- **Lobby** — a live list of all rooms with their category, host, number of
  players, question count, time per question and status. It refreshes itself.
- **Rooms** — anyone can create a room (category or "Mixed", 5/10/15
  questions, 10/15/20 seconds per question) or join a waiting room.
- **Kahoot-style gameplay** — the host starts the game; all players see each
  question at the same moment with a countdown; the correct answer and a
  scoreboard appear after every question; a podium ends the game.
- **Automatic cleanup** — a room with nobody in it is deleted after 10 seconds.
- **Leaderboard** — registered players' scores, games and wins are saved.

## Tech stack

| Part | Technology |
|---|---|
| Language | Python 3.14 (managed with [uv](https://docs.astral.sh/uv/)) |
| Web framework | FastAPI 0.165 |
| Database | SQLite, through SQLModel 0.0.50 |
| Templates | Jinja2 3.1 |
| Passwords | pwdlib (Argon2) |
| Interactivity | htmx 2.0 + the htmx WebSocket extension |
| Small client logic | Alpine.js 3.17 |
| Styling | Tailwind CSS 4.3 (browser build, no build step) |
| Tests | pytest |

All frontend libraries are loaded from a CDN — there is no JavaScript build step.

## Getting started

```bash
uv sync                              # install dependencies
uv run fastapi dev app/main.py       # start the server
```

Open <http://localhost:8000>. The database file `thinko.db` is created and
filled with questions on the first start.

**Playing with phones on the same Wi-Fi:** start the server with
`uv run fastapi dev app/main.py --host 0.0.0.0` and open
`http://<your-computer's-IP>:8000` on the phones.

**Trying it alone:** open the site in a normal window and in a private window
(or use `localhost` in one tab and `127.0.0.1` in another) — each counts as a
different player.

## Deployment (Docker)

`docker-compose.yml` runs the app in one container (`thinko-app`, port 8000,
built from the `Dockerfile`). HTTPS is provided by a reverse proxy that is set
up separately on the server; the app joins the shared Docker network `web`, so
the proxy can forward the domain to `thinko-app:8000` (WebSockets included).

```bash
git clone https://github.com/iPurya/Thinko.git && cd Thinko
printf 'THINKO_SECRET_KEY=%s
' "$(openssl rand -hex 32)" > .env
docker network create web   # once per server, if it does not exist yet
docker compose up -d --build
```

The database is stored in the `thinko_db` Docker volume.
To update: `git pull && docker compose up -d --build`.

## Running the tests

```bash
uv run pytest
```

## Project structure

```
app/
  main.py               creates the app: middleware, routers, startup
  config.py             settings and game constants (timers, limits)
  database.py           SQLite connection and the session dependency
  models.py             database tables: User, Category, Question
  seed.py               loads data/questions.json into the database
  auth.py               password hashing, validation, "who is this visitor?"
  rooms.py              in-memory rooms and players (RoomManager)
  game.py               scoring, game loop, sending HTML over WebSockets
  templating.py         the shared Jinja2 template engine
  routers/
    auth_routes.py      landing page, register, login, guest, logout
    lobby_routes.py     lobby page, live room list, create room
    room_routes.py      room page and the WebSocket endpoint
    leaderboard_routes.py
  templates/            full pages (base, index, lobby, room, ...)
    partials/           small pieces sent by htmx / WebSocket
  static/               CSS and the logo
data/questions.json     the question bank
tests/                  pytest suite
```

## How it works

### Architecture

```
Browser ──HTTP──► FastAPI routes ──► Jinja2 templates (full pages)
   │                    │
   │                    └──► SQLModel ──► SQLite (users, questions)
   │
   └──WebSocket──► /ws/rooms/{code} ──► RoomManager (in memory)
                                         └─► game loop (asyncio task)
                                              └─► sends HTML partials
```

There are two kinds of data:

- **Permanent** (SQLite): users, categories and questions.
- **Temporary** (a Python dictionary in `rooms.py`): rooms, the players in
  them and the running game. Rooms only exist while people play, so keeping
  them in memory keeps the code simple — deleting an empty room is just
  removing a key from a dictionary. (This is also why the app runs as a
  single process.)

### Real-time updates with htmx and WebSockets

The room page contains:

```html
<div hx-ext="ws" ws-connect="/ws/rooms/ABC123"> ... </div>
```

This opens one WebSocket per player. The server **sends ready-made HTML**
(rendered from the templates in `templates/partials/`). Each piece has an
`id` and `hx-swap-oob="true"`, for example `<div id="stage" ...>`, so htmx
replaces the element with the same id on the page. Buttons are small forms
marked `ws-send`; clicking one sends its fields as JSON, for example
`{"action": "answer", "choice": "2"}`. There is almost no custom JavaScript.

### Room states

```
WAITING ──host clicks Start──► QUESTION ──time up or all answered──► REVEAL
   ▲                              ▲                                    │
   │                              └─────────── next question ◄─────────┤
   └──── host clicks "Play again" ◄──── FINISHED ◄── last question ────┘
```

- Players can only join a room in the `WAITING` state (max 20 players).
- If the host leaves, the player who has been in the room longest becomes host.
- If a player refreshes the page, they get their place back.
- When the last player leaves, the room is deleted 10 seconds later
  (unless someone comes back in time).

### Scoring

```
correct answer:  points = round(1000 - 500 × elapsed / time_limit)
wrong / none:    points = 0
```

An instant correct answer earns 1000 points; a correct answer at the last
second earns 500. At the end of a game, registered players' totals, games
played and wins are saved for the leaderboard. Guest scores are not saved.
