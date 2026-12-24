"""Review state of one document: blocks, comment threads and rounds."""
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock

from .htmldiff import HEAD, align, blocks, key, marked, norm, parse, styles


def root_for(doc):
    """Reviews live in the project, in a directory that git ignores."""
    doc = Path(doc).resolve()
    top = next((p for p in doc.parents if (p / ".git").exists()), doc.parent)
    d = top / ".workflow" / "review" if (top / ".workflow").is_dir() else top / ".doc-review"
    return top, d


def slug_for(doc):
    top, d = root_for(doc)
    rel = str(Path(doc).resolve().relative_to(top))
    return d, re.sub(r"[^\w.-]+", "__", rel).lstrip("._")


@contextmanager
def opened(path, write=False):
    """All reads go through here too: on Windows a file that is open cannot be replaced."""
    path = Path(path)
    with FileLock(path.with_suffix(".lock")):
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        box = [state]
        yield box
        if write:
            save(path, box[0])


def save(path, state):
    state["version"] = state.get("version", 0) + 1
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def new_id(state, prefix):
    state["next"] = state.get("next", 0) + 1
    return f"{prefix}{state['next']}"


def now():
    return time.strftime("%Y-%m-%d %H:%M")


def el(html):
    return parse(html).kids[0]


def for_user(t):
    """Whoever did not speak last has the next move."""
    return not t["resolved"] and t["messages"][-1]["by"] == "agent"


def for_agent(t):
    return not t["resolved"] and t["messages"][-1]["by"] == "user"


def sections(state):
    """The headings above each block, by block id."""
    out, path = {}, []
    for b in state["blocks"]:
        tag = el(b["html"] or b["base"]).tag
        if b["html"] and tag in HEAD:
            path = [p for p in path if p[0] < tag] + [(tag, block_text(b))]
        out[b["id"]] = " > ".join(text for _, text in path[-2:])
    return out


def covering(state, bid):
    return [t for t in state["threads"] if bid in t["covers"]]


def changed(b):
    return b["html"] is None or b["base"] is None or key(el(b["html"])) != key(el(b["base"]))


def pending(state, b):
    """A change is accepted once every thread that covers it is resolved."""
    return changed(b) and not all(t["resolved"] for t in covering(state, b["id"]))


def commit(state):
    """Take accepted changes as the new baseline."""
    keep = []
    for b in state["blocks"]:
        if changed(b) and not pending(state, b):
            for t in state["threads"]:
                t["covers"] = [c for c in t["covers"] if c != b["id"]]
            if b["html"] is None:
                continue
            b["base"] = b["html"]
        keep.append(b)
    state["blocks"] = keep


def _groups(state, new):
    ids = {}
    return [x.group and (ids.get(x.group) or ids.setdefault(x.group, new_id(state, "g"))) for x in new]


def first_round(doc, html, setup):
    s = {"doc": str(Path(doc).resolve()), "setup": setup, "round": 1, "threads": [], "blocks": [],
         "css": styles(html)}
    new = blocks(html)
    for x, g in zip(new, _groups(s, new)):
        s["blocks"].append({"id": new_id(s, "b"), "html": x.html(), "base": x.html(), "round": 1, "group": g})
    return s


def next_round(state, html):
    """Merge a new rendering. Returns the blocks that changed in this round."""
    commit(state)
    state["css"] = styles(html)
    new = blocks(html)
    groups, moved = _groups(state, new), {}
    live = [b for b in state["blocks"] if b["html"] is not None]
    pairs = align([el(b["html"]) for b in live], new)
    n = state["round"] + 1
    out, touched = [], []
    # What was deleted earlier stays right behind the block it followed
    dead, last = {None: []}, None
    for b in state["blocks"]:
        if b["html"] is None:
            dead[last].append(b)
        else:
            last = b["id"]
            dead[last] = []
    out += dead[None]
    for i, j in pairs:
        b = live[i] if i is not None else None
        after = dead[b["id"]] if b else []
        if b is None:
            b = {"id": new_id(state, "b"), "html": new[j].html(), "base": None, "round": n}
            touched.append(b)
        elif j is None:
            if b["base"] is None:
                _move_threads(state, b["id"], out)
                out += after
                continue
            b.update(html=None, round=n)
            touched.append(b)
        else:
            same = key(el(b["html"])) == key(new[j])
            b["html"] = new[j].html()
            if not same:
                b["round"] = n
                if changed(b):
                    touched.append(b)
        if j is not None:
            moved.setdefault(b.get("group"), groups[j])
            b["group"] = groups[j]
        out += [b, *after]
    # A deleted row stays in its table
    for b in out:
        if b["html"] is None and b.get("group"):
            b["group"] = moved.get(b["group"], b["group"])
    state["blocks"] = out
    live_ids = {b["id"] for b in out if changed(b)}
    for t in state["threads"]:
        t["covers"] = [c for c in t["covers"] if c in live_ids]
    if touched:
        state["round"] = n
    for b in touched:
        for t in state["threads"]:
            if t["block"] == b["id"] and not t["resolved"] and b["id"] not in t["covers"]:
                t["covers"].append(b["id"])
    return touched


def _move_threads(state, bid, before):
    for t in state["threads"]:
        t["covers"] = [c for c in t["covers"] if c != bid]
        if t["block"] == bid:
            t["block"] = before[-1]["id"] if before else None


def add_thread(state, by, text, block, quote="", covers=()):
    # Threads are never removed, so the count gives each its number on the page
    t = {"id": str(len(state["threads"]) + 1), "block": block, "quote": quote, "round": state["round"], "resolved": False,
         "covers": list(covers), "messages": [{"by": by, "text": text, "at": now()}]}
    state["threads"].append(t)
    return t


def thread(state, tid):
    for t in state["threads"]:
        if t["id"] == str(tid).lstrip("#"):
            return t
    raise KeyError(tid)


def block_text(b):
    return norm(el(b["html"] or b["base"]).text())


def apply_notes(state, notes, touched):
    """Attach the agent's replies and notes. `covers` holds numbers from the printed list."""
    def pick(items):
        ids = []
        for c in items:
            m = re.fullmatch(r"(\d+)(?:-(\d+))?", str(c))
            lo, hi = (int(m[1]), int(m[2] or m[1])) if m else (0, 0)
            if not 1 <= lo <= hi <= len(touched):
                sys.exit(f"covers: {c!r} is not in the list of changes 1-{len(touched)}")
            ids += [b["id"] for b in touched[lo - 1:hi]]
        return ids
    for n in notes:
        covers = pick(n.get("covers", []))
        if "thread" in n:
            try:
                t = thread(state, n["thread"])
            except KeyError:
                sys.exit(f"no such thread: {n['thread']}")
            if t["resolved"]:
                sys.exit(f"thread {t['id']} is already resolved")
            t["covers"] += [c for c in covers if c not in t["covers"]]
            if n.get("reply"):
                t["messages"].append({"by": "agent", "text": n["reply"], "at": now()})
        else:
            at, block = n.get("at", ""), covers[0] if covers else None
            if at:
                hits = [b for b in state["blocks"] if b["html"] is not None and norm(at) in block_text(b)]
                if len(hits) != 1:
                    sys.exit(f"'at' must match exactly one block, found {len(hits)}: {at!r}")
                block = hits[0]["id"]
            if not block:
                sys.exit(f"a note needs 'at' or 'covers': {n['text'][:60]!r}")
            add_thread(state, "agent", n["text"], block, norm(at), covers)
    return [b for b in touched if not any(not t["resolved"] for t in covering(state, b["id"]))]


def view(state):
    """What the page needs. Accepted changes are shown clean."""
    out = []
    for b in state["blocks"]:
        p = pending(state, b)
        if b["html"] is None and not p:
            continue
        v = {"id": b["id"], "html": b["html"], "group": b.get("group")}
        if p:
            v["marked"] = marked(b["base"] and el(b["base"]), b["html"] and el(b["html"]))
            v["old"] = b["round"] < state["round"]
        out.append(v)
    return {"name": Path(state["doc"]).name, "round": state["round"], "version": state["version"],
            "css": state.get("css", ""), "blocks": out, "threads": state["threads"]}
