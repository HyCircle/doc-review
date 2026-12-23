"""Local review page. Listens on this computer only."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

from . import store

WEB = Path(__file__).parent / "web"
TYPES = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}


def act(state, op, d):
    text = str(d.get("text", "")).strip()
    if op in ("comment", "reply", "edit") and not text:
        raise ValueError("empty text")
    if op == "comment":
        b = next(b for b in state["blocks"] if b["id"] == d["block"])
        covers = [b["id"]] if store.pending(state, b) else []
        t = store.add_thread(state, "user", text, b["id"], str(d.get("quote", "")), covers)
        # The words around the quote tell equal words in one block apart
        t.update({k: str(d[k]) for k in ("before", "after") if d.get(k)})
        t["at"] = int(d.get("at", 0))
        return
    t = store.thread(state, d["thread"])
    if op == "reply":
        t["messages"].append({"by": "user", "text": text, "at": store.now()})
    elif op == "edit":
        m = t["messages"][int(d["index"])]
        if m["by"] != "user":
            raise ValueError("not your message")
        m["text"] = text
    elif op == "resolve":
        t["resolved"] = bool(d["resolved"])
    else:
        raise ValueError("unknown action")


def make(root, port):
    root = Path(root)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def out(self, code, body, kind="application/json"):
            body = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self' "
                             "'unsafe-inline'; img-src data: https: http:; connect-src 'self'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            # Other sites must not reach the reviews through the browser
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            origin = self.headers.get("Origin")
            ok = host in ("localhost", "127.0.0.1") and (not origin or origin == f"http://{self.headers['Host']}")
            if not ok:
                self.out(403, '{"error":"local use only"}')
            return ok

        def state_file(self, name):
            f = root / unquote(name) / "state.json"
            return f if f.is_file() and f.parent.parent == root else None

        def do_GET(self):
            if not self.local():
                return
            parts = self.path.split("?")[0].strip("/").split("/")
            if parts == [""]:
                names = sorted(p.parent.name for p in root.glob("*/state.json"))
                items = "".join(f'<li><a href="/d/{quote(n)}">{n.replace("__", "/")}</a></li>' for n in names)
                return self.out(200, f'<!doctype html><meta charset="utf-8"><meta name="color-scheme" content="light dark"><title>审阅</title><h1>审阅</h1><ul>{items}</ul>', "text/html")
            if parts[0] == "web" and len(parts) == 2 and (WEB / parts[1]).is_file() and parts[1] in ("page.js", "page.css"):
                return self.out(200, (WEB / parts[1]).read_bytes(), TYPES[Path(parts[1]).suffix])
            f = self.state_file(parts[1]) if len(parts) == 2 else None
            if f and parts[0] == "d":
                return self.out(200, (WEB / "page.html").read_bytes(), "text/html")
            if f and parts[0] in ("state", "version"):
                with store.opened(f) as box:
                    data = store.view(box[0]) if parts[0] == "state" else {"version": box[0]["version"]}
                return self.out(200, json.dumps(data, ensure_ascii=False))
            self.out(404, '{"error":"not found"}')

        def do_POST(self):
            if not self.local():
                return
            parts = self.path.strip("/").split("/")
            f = self.state_file(parts[1]) if len(parts) == 3 and parts[0] == "act" else None
            if not f or self.headers.get("Content-Type") != "application/json":
                return self.out(404, '{"error":"not found"}')
            try:
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                with store.opened(f, write=True) as box:
                    act(box[0], parts[2], d)
                with store.opened(f) as box:
                    data = store.view(box[0])
                self.out(200, json.dumps(data, ensure_ascii=False))
            except (ValueError, KeyError, StopIteration, IndexError, TypeError) as e:
                self.out(400, json.dumps({"error": str(e) or type(e).__name__}))

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
