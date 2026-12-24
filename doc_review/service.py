"""One service per computer shows the reviews of all projects. Commands start it when it is not running."""
import http.client
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

from . import store

PORT = int(os.environ.get("DOC_REVIEW_PORT", 28765))
HOME = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "doc-review"
CODE = Path(__file__).parent


class Unavailable(Exception):
    pass


def projects():
    """Review directories by the short name their pages go under."""
    f = HOME / "projects.json"
    if not f.exists():
        return {}
    with store.opened(f) as box:
        return {k: Path(v) for k, v in box[0]["projects"].items()}


def project(d):
    """The folder a review directory belongs to."""
    return d.parents[1] if d.parent.name == ".workflow" else d.parent


def register(d):
    """A project keeps its name, so links to its pages stay valid."""
    d = Path(d).resolve()
    known = projects()
    if d not in known.values():
        HOME.mkdir(parents=True, exist_ok=True)
        with store.opened(HOME / "projects.json", write=True) as box:
            box[0] = box[0] or {"projects": {}}
            known = box[0]["projects"]
            if str(d) not in known.values():
                top, n = project(d).name, 1
                while (name := top if n == 1 else f"{top}-{n}") in known:
                    n += 1
                known[name] = str(d)
        known = projects()
    return next(k for k, v in known.items() if v == d)


def running():
    try:
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=2)
        c.request("GET", "/about")
        about = c.getresponse().read()
    except (OSError, http.client.HTTPException):
        return False
    if b'"app":"doc-review"' not in about:
        raise Unavailable(f"port {PORT} is taken by another program, DOC_REVIEW_PORT sets a different one")
    return True


def open_page(review=None):
    """Address of a review, or of the list of all reviews. Starts the service if needed."""
    try:
        path = f"d/{quote(register(review.parent))}/{quote(review.name)}" if review else ""
        if not running():
            _start()
    except OSError as e:
        raise Unavailable(e.strerror) from e
    return f"http://localhost:{PORT}/{path}"


def _command():
    boot = f"import sys; sys.path.insert(0, {str(CODE.parent)!r}); from doc_review.cli import main; main()"
    return [sys.executable, "-c", boot, "serve", "--foreground"]


def _spawn():
    HOME.mkdir(parents=True, exist_ok=True)
    # On its own, so it outlives the agent that needed it first
    alone = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    with open(HOME / "service.log", "w", encoding="utf-8") as log:
        subprocess.Popen(_command(), cwd="/", stdin=subprocess.DEVNULL, stdout=log, stderr=log, **alone)


def _start():
    _spawn()
    for _ in range(50):
        time.sleep(.1)
        if running():
            return
    raise Unavailable(f"it did not start, see {HOME / 'service.log'}")


def stamp():
    try:
        return max(p.stat().st_mtime for p in CODE.glob("**/*") if p.suffix in (".py", ".js", ".css", ".html"))
    except (OSError, ValueError):
        return None


def run():
    """Serve until stopped. New code takes over once an update has settled."""
    from .server import Server
    try:
        srv = Server(PORT)
    except OSError:
        return  # another command was faster
    srv.serve_forever()
    srv.server_close()
    _spawn()
