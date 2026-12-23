"""doc-review: review a rendered document with comments and tracked changes."""
import argparse
import json
import sys
from pathlib import Path
from urllib.parse import quote

from . import server, store
from .render import render

NEED = "Every change needs an open thread. Cover the changes below in --notes and run again. Nothing was saved."


def state_path(doc, must=True):
    d, slug = store.slug_for(doc)
    f = d / slug / "state.json"
    if must and not f.exists():
        sys.exit(f"no review yet: run `doc-review round {doc}` first")
    return f


def clip(s, n=90):
    return s if len(s) <= n else s[:n - 1] + "…"


def cmd_round(a):
    if not Path(a.doc).is_file():
        sys.exit(f"no such file: {a.doc}")
    f = state_path(a.doc, must=False)
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    html = render(a.doc, a.setup if a.setup is not None else (old or {}).get("setup", ""))
    notes = json.loads(Path(a.notes).read_text(encoding="utf-8")) if a.notes else []
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.parent.parent.name == ".doc-review":
        (f.parent.parent / ".gitignore").write_text("*\n")
    # Work on a copy: a refused round leaves the review as it was
    with store.opened(f, write=False) as box:
        s = box[0]
    before = s and s["version"]
    touched = []
    if s is None:
        s = store.first_round(a.doc, html, a.setup or "")
    else:
        if a.setup is not None:
            s["setup"] = a.setup
        touched = store.next_round(s, html)
    saved = len(s["threads"])
    missing = store.apply_notes(s, notes, touched)
    if missing:
        print(NEED)
    else:
        with store.opened(f, write=True) as box:
            if (box[0] and box[0]["version"]) != before:
                sys.exit("the review changed while this round was prepared: run again")
            box[0] = s
        saved = len(s["threads"])
    for n, b in enumerate(touched, 1):
        # A comment has its number once it is saved
        ids = ",".join("#" + t["id"] if int(t["id"]) <= saved else "new comment" for t in store.covering(s, b["id"]) if not t["resolved"])
        what = "deleted" if b["html"] is None else "new" if b["base"] is None else "edited"
        print(f"{n}. {what} [{ids or 'NOT COVERED'}] {clip(store.block_text(b))}")
    if missing:
        sys.exit(1)
    print(f"round {s['round']}: {len(touched)} changes, {sum(not t['resolved'] for t in s['threads'])} open threads")


def cmd_comments(a):
    with store.opened(state_path(a.doc)) as box:
        s = box[0]
    text = {b["id"]: store.block_text(b) for b in s["blocks"]}
    shown = [t for t in s["threads"] if a.all or not t["resolved"]]
    for t in shown:
        where = clip(text.get(t["block"], "(removed)"), 160)
        if "before" in t or "after" in t:
            where = f"…{t.get('before', '')}[[{t['quote']}]]{t.get('after', '')}… in: {clip(where, 60)}"
        elif t["quote"]:
            where = f'"{t["quote"]}" in: {where}'
        print(f"#{t['id']}{' (resolved)' if t['resolved'] else ''} {where}")
        for m in t["messages"]:
            print(f"  {m['by']}: {m['text']}")
    left = sum(store.pending(s, b) for b in s["blocks"])
    print(f"round {s['round']}: {len(shown)} threads shown, {left} changes not accepted")


def cmd_reply(a):
    with store.opened(state_path(a.doc), write=True) as box:
        try:
            t = store.thread(box[0], a.thread)
        except KeyError:
            sys.exit(f"no such thread: {a.thread}")
        t["messages"].append({"by": "agent", "text": a.text, "at": store.now()})


def cmd_serve(a):
    d = store.root_for(a.path if Path(a.path).is_file() else Path(a.path) / "x")[1]
    if not d.is_dir():
        sys.exit(f"no reviews in {d}")
    try:
        srv = server.make(d, a.port)
    except OSError as e:
        sys.exit(f"cannot listen on port {a.port}: {e.strerror}")
    for p in sorted(d.glob("*/state.json")):
        print(f"http://localhost:{srv.server_port}/d/{quote(p.parent.name)}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv=None):
    p = argparse.ArgumentParser(prog="doc-review", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("round", help="render the document and start the next review round")
    c.add_argument("doc")
    c.add_argument("--notes", help="JSON file with replies and notes")
    c.add_argument("--setup", help="R code to run before knitting an .Rmd (remembered)")
    c.set_defaults(f=cmd_round)
    c = sub.add_parser("comments", help="print the open threads")
    c.add_argument("doc")
    c.add_argument("--all", action="store_true", help="include resolved threads")
    c.set_defaults(f=cmd_comments)
    c = sub.add_parser("reply", help="reply in a thread")
    c.add_argument("doc")
    c.add_argument("thread")
    c.add_argument("text")
    c.set_defaults(f=cmd_reply)
    c = sub.add_parser("serve", help="serve the review pages of a project")
    c.add_argument("path", nargs="?", default=".")
    c.add_argument("--port", type=int, default=8765)
    c.set_defaults(f=cmd_serve)
    a = p.parse_args(argv)
    a.f(a)
