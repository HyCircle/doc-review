"""The review pages, for this computer and the others in its Tailscale network."""
import json
import os
import re
import threading
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address, ip_network
from pathlib import Path
from urllib.parse import quote, unquote

from . import service, store

WEB = Path(__file__).parent / "web"
CLIENTS = [ip_network("127.0.0.0/8"), ip_network("100.64.0.0/10")]  # this computer, Tailscale
TYPES = {".js": "text/javascript", ".css": "text/css"}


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
        # Closing accepts changes, so they must be the ones on the reader's screen
        if d["resolved"] and d["round"] != state["round"]:
            raise ValueError(f"第 {state['round']} 轮已到，请先看新的改动")
        t["resolved"] = bool(d["resolved"])
    else:
        raise ValueError("unknown action")


def index():
    parts = []
    for name, d in sorted(service.projects().items(), key=lambda x: x[0].lower()):
        rows = []
        for f in sorted(d.glob("*/state.json")):
            with store.opened(f) as box:
                s = box[0]
            yours, theirs = sum(map(store.for_user, s["threads"])), sum(map(store.for_agent, s["threads"]))
            chips = f'<span class="chip yours">{yours} 条等你</span>' * bool(yours) + f'<span class="chip">{theirs} 条等 agent</span>' * bool(theirs)
            top = service.project(d)
            path = str(Path(s["doc"]).relative_to(top)) if Path(s["doc"]).is_relative_to(top) else s["doc"]
            rows.append(f'<a href="/d/{quote(name)}/{quote(f.parent.name)}"><span>{escape(path)}</span>{chips}<small>第 {s["round"]} 轮</small></a>')
        if rows:
            parts.append(f"<h2>{escape(name)}</h2>{''.join(rows)}")
    body = "".join(parts) or "<p>还没有要审的文档。</p>"
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>审阅</title><link rel="stylesheet" href="/web/page.css"><main id="index"><h1>审阅</h1>{body}</main></html>')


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

    def allowed(self):
        client = ip_address(self.client_address[0])
        # Other sites must not reach the reviews through the browser, not even with a domain that
        # points here. So the address is an IP, a bare computer name or a Tailscale name.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        origin = self.headers.get("Origin")
        ok = (any(client in n for n in CLIENTS) and re.fullmatch(r"[\d.]+|[\w-]+|[\w.-]+\.ts\.net", host)
              and (not origin or origin == f"http://{self.headers['Host']}"))
        if not ok:
            self.out(403, '{"error":"not allowed from here"}')
        return ok

    def state_file(self, project, name):
        root = service.projects().get(unquote(project))
        f = root and root / unquote(name) / "state.json"
        return f if f and f.is_file() and f.parent.parent == root else None

    def do_GET(self):
        if not self.allowed():
            return
        parts = self.path.split("?")[0].strip("/").split("/")
        if parts == [""]:
            return self.out(200, index(), "text/html")
        if parts == ["about"]:
            return self.out(200, '{"app":"doc-review"}')
        if parts[0] == "web" and len(parts) == 2 and parts[1] in ("page.js", "page.css"):
            return self.out(200, (WEB / parts[1]).read_bytes(), TYPES[Path(parts[1]).suffix])
        f = self.state_file(*parts[1:]) if len(parts) == 3 else None
        if f and parts[0] == "d":
            return self.out(200, (WEB / "page.html").read_bytes(), "text/html")
        if f and parts[0] in ("state", "version"):
            with store.opened(f) as box:
                data = store.view(box[0]) if parts[0] == "state" else {"version": box[0]["version"]}
            return self.out(200, json.dumps(data, ensure_ascii=False))
        self.out(404, '{"error":"not found"}')

    def do_POST(self):
        if not self.allowed():
            return
        parts = self.path.strip("/").split("/")
        f = self.state_file(*parts[1:3]) if len(parts) == 4 and parts[0] == "act" else None
        if not f or self.headers.get("Content-Type") != "application/json":
            return self.out(404, '{"error":"not found"}')
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            with store.opened(f, write=True) as box:
                act(box[0], parts[3], d)
            with store.opened(f) as box:
                data = store.view(box[0])
            self.out(200, json.dumps(data, ensure_ascii=False))
        except (ValueError, KeyError, StopIteration, IndexError, TypeError) as e:
            self.out(400, json.dumps({"error": str(e) or type(e).__name__}))


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # there it lets two servers share the port

    def __init__(self, port):
        super().__init__(("0.0.0.0", port), Handler)
        self.code = self.seen = service.stamp()

    def service_actions(self):
        # Called twice a second. An update has settled when two looks agree.
        now = service.stamp()
        if now and now != self.code and now == self.seen:
            self.code = now
            threading.Thread(target=self.shutdown).start()
        self.seen = now
