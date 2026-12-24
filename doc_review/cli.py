"""doc-review: review a rendered document with comments and tracked changes."""
import argparse
import json
import sys
from pathlib import Path

from . import service, store
from .render import render

NEED = "Nothing was saved. These changes have no open thread yet: cover them in --notes and run again."


def state_path(doc, must=True):
    d, slug = store.slug_for(doc)
    f = d / slug / "state.json"
    if must and not f.exists():
        sys.exit(f"no review yet: run `doc-review round {doc}` first")
    return f


def clip(s, n=90):
    return s if len(s) <= n else s[:n - 1] + "…"


def show(rows):
    """Print (section, line) pairs, naming each section once."""
    last = None
    for section, line in rows:
        if section != last:
            print(f"## {section or '(start)'}")
            last = section
        print(line)


def cmd_round(a):
    if not Path(a.doc).is_file():
        sys.exit(f"no such file: {a.doc}")
    f = state_path(a.doc, must=False)
    old = None
    if f.exists():
        with store.opened(f) as box:
            old = box[0]
    html = render(a.doc, a.setup if a.setup is not None else (old or {}).get("setup", ""))
    notes = json.loads(Path(a.notes).read_text(encoding="utf-8")) if a.notes else []
    f.parent.mkdir(parents=True, exist_ok=True)
    ignore = f.parent.parent / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    # Work on a copy: a refused round leaves the review as it was
    with store.opened(f, write=False) as box:
        s = box[0]
    if (s and s["round"]) != (old and old["round"]):
        sys.exit("another round was saved while the document was rendered: run again")
    before = s and s["version"]
    touched = []
    if s is None:
        s = store.first_round(a.doc, html, a.setup or "")
    else:
        if a.setup is not None:
            s["setup"] = a.setup
        touched = store.next_round(s, html)
    missing = store.apply_notes(s, notes, touched)
    if missing:
        print(NEED)
        where, ids = store.sections(s), {b["id"] for b in missing}
        what = lambda b: "deleted" if b["html"] is None else "new" if b["base"] is None else "edited"
        show((where[b["id"]], f"{n}. {what(b)}: {clip(store.block_text(b))}") for n, b in enumerate(touched, 1) if b["id"] in ids)
        print(f"{len(missing)} of {len(touched)} changes to cover, the others belong to a thread already")
        sys.exit(1)
    with store.opened(f, write=True) as box:
        if (box[0] and box[0]["version"]) != before:
            sys.exit("the review changed while this round was prepared: run again")
        box[0] = s
    print(f"round {s['round']}: {len(touched)} changes, {sum(not t['resolved'] for t in s['threads'])} open threads")
    page(a.doc, f.parent)


def page(doc, review):
    """Tell where the review is shown, and start the service if needed."""
    try:
        print(service.open_page(review))
    except service.Unavailable as e:
        print(f"The review is saved, but its page is not running ({e}). "
              f"Ask the user to run this in a terminal of their own: doc-review serve {store.root_for(doc)[0]}")


def cmd_comments(a):
    with store.opened(state_path(a.doc)) as box:
        s = box[0]
    text, where = {b["id"]: store.block_text(b) for b in s["blocks"]}, store.sections(s)
    rank = {bid: n for n, bid in enumerate(text)}
    shown = sorted((t for t in s["threads"] if a.all or store.for_agent(t)), key=lambda t: rank.get(t["block"], -1))

    def lines(t):
        at = clip(text.get(t["block"], "(removed)"), 160)
        if "before" in t or "after" in t:
            at = f"…{t.get('before', '')}[[{t['quote']}]]{t.get('after', '')}… in: {clip(at, 60)}"
        elif t["quote"]:
            at = f'"{t["quote"]}" in: {at}'
        said = "".join(f"\n  {m['by']}: {m['text']}" for m in t["messages"])
        return f"#{t['id']}{' (resolved)' if t['resolved'] else ''} {at}{said}"
    show((where.get(t["block"], ""), lines(t)) for t in shown)
    rest = [f"#{t['id']}" for t in s["threads"] if store.for_user(t)]
    left = sum(store.pending(s, b) for b in s["blocks"])
    print(f"round {s['round']}: {sum(map(store.for_agent, s['threads']))} threads wait for you, {left} changes not accepted"
          + (f"\n{len(rest)} wait for the user, --all shows them: {', '.join(rest)}" if rest else ""))


def cmd_serve(a):
    if a.foreground:
        return service.run()
    d = store.root_for(a.path if Path(a.path).is_file() else Path(a.path) / "x")[1]
    try:
        print(service.open_page())
        for p in sorted(d.glob("*/state.json")):
            print(service.open_page(p.parent))
    except service.Unavailable as e:
        sys.exit(f"the page cannot be served: {e}")


def entry():
    """Output is UTF-8 everywhere. Windows would use a local encoding when an agent reads it through a pipe."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    main()


def main(argv=None):
    p = argparse.ArgumentParser(prog="doc-review", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("round", help="render the document, start the next review round and print its page")
    c.add_argument("doc")
    c.add_argument("--notes", help="JSON file with replies and notes")
    c.add_argument("--setup", help="R code to run before knitting an .Rmd (remembered)")
    c.set_defaults(f=cmd_round)
    c = sub.add_parser("comments", help="print the threads that wait for the agent")
    c.add_argument("doc")
    c.add_argument("--all", action="store_true", help="all threads, resolved ones too")
    c.set_defaults(f=cmd_comments)
    c = sub.add_parser("serve", help="start the service by hand and print the pages of a project")
    c.add_argument("path", nargs="?", default=".")
    c.add_argument("--foreground", action="store_true", help=argparse.SUPPRESS)
    c.set_defaults(f=cmd_serve)
    a = p.parse_args(argv)
    a.f(a)
