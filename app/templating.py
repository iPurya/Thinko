"""The shared Jinja2 template engine.

It lives in its own module so routers and the game code can all import it
without importing each other.
"""

import hashlib

from fastapi.templating import Jinja2Templates

from app import config

STATIC_DIR = config.BASE_DIR / "app" / "static"

templates = Jinja2Templates(directory=config.BASE_DIR / "app" / "templates")


def static_url(path: str) -> str:
    """URL of a static file with a short content hash, e.g. /static/css/app.css?v=3f2a9c1d.

    Browsers and CDNs (like Cloudflare) cache static files for hours. When the
    file changes, its hash changes, so the URL changes and the new file is
    downloaded instead of an old cached copy.
    """
    content = (STATIC_DIR / path).read_bytes()
    return f"/static/{path}?v={hashlib.sha256(content).hexdigest()[:8]}"


# Values every template can use without passing them each time.
templates.env.globals["config"] = config
templates.env.globals["static_url"] = static_url
