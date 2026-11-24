"""The shared Jinja2 template engine.

It lives in its own module so routers and the game code can all import it
without importing each other.
"""

from fastapi.templating import Jinja2Templates

from app import config

templates = Jinja2Templates(directory=config.BASE_DIR / "app" / "templates")

# Values every template can use without passing them each time.
templates.env.globals["config"] = config
