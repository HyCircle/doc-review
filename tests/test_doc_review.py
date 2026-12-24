import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import psutil
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from doc_review import cli, server, service, store  # noqa: E402
from doc_review.htmldiff import El, align, blocks, marked, parse, styles  # noqa: E402
from doc_review.render import render  # noqa: E402

DOC = """---
title: Demo
---

First paragraph with some words here.

- one item
- two item

```r
x <- 1
y <- 2
```

Last paragraph stays the same.
"""


def side(html, drop):
    """Text of marked HTML after removing one side of the change."""
    def walk(e):
        kids = []
        for k in e.kids:
            if isinstance(k, El):
                if k.tag == drop or drop in (k.attrs.get("class") or "").split():
                    continue
                k = walk(k)
            kids.append(k)
        return El(e.tag, e.attrs, kids)
    return " ".join(walk(parse(html)).text().split())


@pytest.mark.parametrize("a,b", [
    ("<p>The old <code>f(x)</code> works well.</p>", "<p>The new <code>g(x)</code> works very well.</p>"),
    ("<pre><code>a\nb\nc</code></pre>", "<pre><code>a\nB\nc\nd</code></pre>"),
    ("<table><tbody><tr><td rowspan='2'>a</td><td>1</td></tr><tr><td>2</td></tr></tbody></table>",
     "<table><tbody><tr><td rowspan='2'>a</td><td>1</td></tr><tr><td>3</td></tr></tbody></table>"),
    ("<ul><li>top<ul><li>in one</li></ul></li></ul>", "<ul><li>top<ul><li>in one</li><li>in two</li></ul></li></ul>"),
    ("<blockquote><p>one two three</p></blockquote>", "<blockquote><p>one two four</p><p>more</p></blockquote>"),
])
def test_marks_hold_both_versions(a, b):
    m = marked(blocks(a)[0], blocks(b)[0])
    assert side(m, "ins") == side(a, "none")
    assert side(m, "del") == side(b, "none")
    assert side(m, "none") != side(b, "none")


@pytest.mark.parametrize("a,b,want", [
    ("<p>服务有真实副作用。</p>", "<p>服务有实际副作用。</p>", "<p>服务有<del>真实</del><ins>实际</ins>副作用。</p>"),
    ("<p>结果<strong>绝不为空</strong>。</p>", "<p>结果<strong>可以为空</strong>。</p>",
     "<p>结果<del><strong>绝不</strong></del><ins><strong>可以</strong></ins><strong>为空</strong>。</p>"),
    ("<p>It checks the labels and the totals agree.</p>", "<p>Models must fit the same observations.</p>",
     "<p><del>It checks the labels and the totals agree.</del><ins>Models must fit the same observations.</ins></p>"),
])
def test_marks_cover_what_changed_and_read_as_words(a, b, want):
    assert marked(blocks(a)[0], blocks(b)[0]) == want


def test_edited_chinese_paragraph_is_still_the_same_one():
    a = blocks("<p>这一段完全用中文书写，中间没有任何空格。</p>")
    b = blocks("<p>新加的一段说明。</p><p>这一段完全用中文书写，中间没有空格。</p>")
    assert align(a, b) == [(None, 0), (0, 1)]


def test_rows_and_entries_are_separate_blocks():
    page = ('<table role = "presentation"><tr><td>a</td><td><p>{}</p></td></tr><tr><td>b</td><td>two</td></tr></table>'
            "<dl><dt>x</dt><dd>one</dd><dt>y</dt><dd>two</dd></dl><table><tr><td>1</td></tr><tr><td>2</td></tr></table>")
    old, new = blocks(page.format("first words here")), blocks(page.format("all of it rewritten"))
    assert [b.text() for b in old] == ["afirst words here", "btwo", "xone", "ytwo", "1", "2"]
    assert [b.group for b in old] == [1, 1, 2, 2, 3, 3]
    # A rewritten entry is still the same entry
    assert align(old, new) == [(i, i) for i in range(6)]
    row = '<table role="presentation"><tr><td>{}</td><td>{}</td></tr></table>'
    text = "a frame that holds the variables of the model"
    old, new = blocks(row.format("data", text)), blocks(row.format("newdata", text) + row.format("data", "rewritten"))
    assert align(old, new) == [(None, 0), (0, 1)]


def test_table_parts_are_kept():
    page = ("<table><caption>Counts</caption><thead><tr><th>g</th></tr></thead><tbody><tr><td>a</td></tr></tbody></table>"
            "<table><tr><td rowspan='2'>x</td><td>1</td></tr><tr><td>2</td></tr></table>")
    out = blocks(page)
    assert [b.html() for b in out[:3]] == ["<table><caption>Counts</caption></table>",
                                          "<table><thead><tr><th>g</th></tr></thead></table>",
                                          "<table><tbody><tr><td>a</td></tr></tbody></table>"]
    # A cell that spans rows ties them together
    assert len(out) == 4 and out[3].group is None


def test_rows_get_the_tbody_a_browser_adds():
    bare = "<table><tr><td>a</td><td>{}</td></tr></table>"
    full = "<table><tbody><tr><td>a</td><td>{}</td></tr></tbody></table>"
    assert blocks(bare.format(1))[0].html() == full.format(1)
    m = marked(blocks(bare.format("old"))[0], blocks(full.format("new"))[0])
    assert m.count("<tr") == 1 and side(m, "del") == "anew"


def test_print_styles_stay_in_print():
    assert styles('<style media="print">p{color:red}</style>') == "@media print{p{color:red}}"


def test_rewritten_cell_stays_in_its_column():
    row = "<table><tbody><tr><td>a name of iter </td><td><p>{}</p></td></tr></tbody></table>"
    m = marked(blocks(row.format("one two three"))[0], blocks(row.format("four five six"))[0])
    assert m.count("<td") == 2 and side(m, "del") == "a name of iter four five six"


def test_document_html_cannot_run_code():
    out = "".join(b.html() for b in blocks(
        '<p onclick="x()">a<script>bad()</script><a href="javascript:x()">b</a><img src="data:text/html,x"></p><iframe src="x"></iframe>'))
    assert not re.search(r"onclick|script|iframe|text/html", out)


def test_link_targets_survive_flattening():
    out = blocks('<p><a href="#s">go</a></p><section id="s"><p>first</p><p>second</p></section>')
    assert [b.attrs.get("id") for b in out] == [None, "s", None]


@pytest.fixture(autouse=True)
def quiet(tmp_path, monkeypatch):
    """No service: the tests that need one start it themselves."""
    monkeypatch.setattr(service, "HOME", tmp_path / "home")
    monkeypatch.setattr(service, "_start", lambda: None)
    monkeypatch.setattr(service, "running", lambda: True)


@pytest.fixture
def doc(tmp_path):
    (tmp_path / ".git").mkdir()
    f = tmp_path / "docs" / "a.md"
    f.parent.mkdir()
    f.write_text(DOC, encoding="utf-8")
    cli.main(["round", str(f)])
    return f


def load(doc):
    return json.loads(cli.state_path(doc).read_text(encoding="utf-8"))


def run_round(doc, notes=None):
    args = ["round", str(doc)]
    if notes is not None:
        n = doc.parent / "notes.json"
        n.write_text(json.dumps(notes), encoding="utf-8")
        args += ["--notes", str(n)]
    cli.main(args)


def user(doc, op, **d):
    with store.opened(cli.state_path(doc), write=True) as box:
        server.act(box[0], op, {"round": box[0]["round"], **d})


def block(doc, text):
    return next(b["id"] for b in load(doc)["blocks"] if text in store.block_text(b))


def shown(doc):
    return {store.norm(re.sub("<[^>]+>", "", b["marked"])): b["old"] for b in store.view(load(doc))["blocks"] if "marked" in b}


def test_change_follows_its_comment(doc, capsys):
    user(doc, "comment", block=block(doc, "First"), quote="some words", text="reword")
    doc.write_text(DOC.replace("some words", "other words"), encoding="utf-8")
    run_round(doc, [{"thread": load(doc)["threads"][0]["id"], "reply": "done"}])
    s = load(doc)
    t = s["threads"][0]
    assert s["round"] == 2 and [m["by"] for m in t["messages"]] == ["user", "agent"]
    assert len(shown(doc)) == 1
    user(doc, "resolve", thread=t["id"], resolved=True)
    assert not shown(doc)
    user(doc, "resolve", thread=t["id"], resolved=False)
    assert len(shown(doc)) == 1
    capsys.readouterr()
    cli.main(["comments", str(doc)])
    out = capsys.readouterr().out
    assert "reword" not in out and "1 wait for the user, --all shows them: #1" in out
    cli.main(["comments", str(doc), "--all"])
    assert "reword" in capsys.readouterr().out


def test_a_refused_round_gives_no_number(doc, capsys):
    doc.write_text(DOC.replace("some words", "other words").replace("the same", "as it was"), encoding="utf-8")
    notes = [{"text": "clearer", "covers": [1]}]
    with pytest.raises(SystemExit):
        run_round(doc, notes)
    out = capsys.readouterr().out
    assert "2. edited" in out and "1. edited" not in out and "1 of 2 changes" in out
    user(doc, "comment", block=block(doc, "First"), text="mine")
    run_round(doc, [{"text": "clearer", "covers": [1, 2]}])
    assert [t["id"] for t in load(doc)["threads"]] == ["1", "2"]


def test_closing_accepts_only_what_was_on_screen(doc):
    doc.write_text(DOC.replace("some words", "other words"), encoding="utf-8")
    run_round(doc, [{"text": "why", "covers": [1]}])
    doc.write_text(DOC.replace("some words", "third words"), encoding="utf-8")
    run_round(doc)
    with pytest.raises(ValueError):
        user(doc, "resolve", thread="1", resolved=True, round=2)
    assert shown(doc)


def test_a_slow_round_does_not_bring_back_an_older_text(doc, monkeypatch):
    def slow(*a):
        html = render(*a)
        monkeypatch.setattr(cli, "render", render)
        doc.write_text(DOC.replace("some words", "newer words"), encoding="utf-8")
        run_round(doc, [{"text": "why", "covers": [1]}])
        return html
    monkeypatch.setattr(cli, "render", slow)
    with pytest.raises(SystemExit):
        run_round(doc)
    assert block(doc, "newer words")


def test_repeated_words_keep_their_place(doc, capsys):
    user(doc, "comment", block=block(doc, "First"), quote="some", text="which one", before="paragraph with ", after=" words here.")
    capsys.readouterr()
    cli.main(["comments", str(doc)])
    assert "paragraph with [[some]] words here." in capsys.readouterr().out


def test_unexplained_change_is_refused_and_nothing_is_saved(doc, capsys):
    before = cli.state_path(doc).read_text(encoding="utf-8")
    doc.write_text(DOC.replace("y <- 2", "y <- 3").replace("- two item\n", ""), encoding="utf-8")
    with pytest.raises(SystemExit):
        run_round(doc)
    assert "2 of 2 changes to cover" in capsys.readouterr().out
    assert cli.state_path(doc).read_text(encoding="utf-8") == before
    run_round(doc, [{"text": "why", "covers": ["1-2"]}])
    assert len(shown(doc)) == 2


def test_every_covering_thread_must_close(doc):
    doc.write_text(DOC.replace("some words", "other words"), encoding="utf-8")
    run_round(doc, [{"text": "why", "covers": [1]}])
    b = block(doc, "First")
    user(doc, "comment", block=b, quote="", text="not sure")
    t1, t2 = load(doc)["threads"]
    user(doc, "resolve", thread=t1["id"], resolved=True)
    assert shown(doc)
    user(doc, "resolve", thread=t2["id"], resolved=True)
    assert not shown(doc)


def test_leftover_and_accepted_changes_in_the_next_round(doc):
    v2 = DOC.replace("some words", "other words").replace("- two item\n", "").replace("y <- 2", "y <- 3")
    doc.write_text(v2, encoding="utf-8")
    run_round(doc, [{"text": "a", "covers": [1]}, {"text": "b", "covers": [2]}, {"text": "c", "covers": [3]}])
    ta, tb, tc = load(doc)["threads"]
    user(doc, "resolve", thread=tb["id"], resolved=True)
    doc.write_text(v2.replace("other words", "plain words").replace("stays", "is"), encoding="utf-8")
    run_round(doc, [{"text": "d", "covers": [2]}])
    got = shown(doc)
    assert len(got) == 3
    # Edited again: compared with the accepted text, and counted as new
    assert any("some" in k and "plain" in k and "other" not in k and not old for k, old in got.items())
    assert any("y <- 3" in k.replace("&lt;", "<") and old for k, old in got.items())
    assert not any("two item" in store.block_text(b) for b in load(doc)["blocks"])


def test_new_block_dropped_again_keeps_its_open_thread(doc):
    doc.write_text(DOC + "\nA brand new ending.\n", encoding="utf-8")
    run_round(doc, [{"text": "added", "covers": [1]}])
    doc.write_text(DOC, encoding="utf-8")
    run_round(doc)
    s = load(doc)
    assert not shown(doc)
    assert s["threads"][0]["block"] == block(doc, "Last")


def test_deleted_row_stays_in_its_table(tmp_path):
    (tmp_path / ".git").mkdir()
    f = tmp_path / "a.html"
    row = "<tr><td>{0}</td><td>value of {0}</td></tr>"

    def write(names, end="end"):
        f.write_text("<style>td{color:red}</style><p>text</p><table>" + "".join(map(row.format, names)) + f"</table><p>{end}</p>", encoding="utf-8")
    write("abc")
    cli.main(["round", str(f)])
    write("ac")
    run_round(f, [{"text": "why", "covers": [1]}])
    write("a")
    run_round(f, [{"text": "why", "covers": [1]}])
    # Text added right after the table comes after its deleted last rows
    write("a", "new words</p><p>end")
    run_round(f, [{"text": "why", "covers": [1]}])
    v = store.view(load(f))
    assert v["css"] == "td{color:red}"
    assert [b["html"] is None for b in v["blocks"]] == [False, False, True, True, False, False]
    groups = [b["group"] for b in v["blocks"]]
    assert groups[1] and [g == groups[1] for g in groups] == [False, True, True, True, False, False]


def request(url, data=None, **headers):
    r = urllib.request.Request(url, data and json.dumps(data).encode(), {"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(r) as f:
            return f.status, f.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_server_saves_comments_and_refuses_other_sites(doc, monkeypatch):
    d, slug = store.slug_for(doc)
    slug = f"{service.register(d)}/{slug}"
    srv = server.Server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        body = {"block": block(doc, "First"), "quote": "words", "text": "hi"}
        assert request(f"{base}/d/{slug}")[0] == 200
        assert request(f"{base}/act/{slug}/comment", body)[0] == 200
        assert load(doc)["threads"][0]["messages"][0]["text"] == "hi"
        assert request(f"{base}/act/{slug}/comment", body, Origin="http://evil.example")[0] == 403
        assert request(f"{base}/state/{slug}", Host="evil.example")[0] == 403
        for host in ("my-pc:28765", "100.67.0.1:28765", "my-pc.some-net.ts.net:28765"):
            assert request(f"{base}/state/{slug}", Host=host, Origin=f"http://{host}")[0] == 200
        assert request(f"{base}/act/{slug}/comment", {**body, "text": " "})[0] == 400
        assert request(f"{base}/state/{slug.split(chr(47))[0]}/..%2F..")[0] == 404
        assert len(load(doc)["threads"]) == 1
        assert "1 条等 agent" in request(base)[1]
        monkeypatch.setattr(server, "CLIENTS", server.CLIENTS[1:])  # this computer now counts as a stranger
        assert request(base)[0] == 403
    finally:
        srv.shutdown()


def test_projects_of_one_name_keep_their_own_pages(tmp_path):
    a, b = (tmp_path / x / "app" / ".workflow" / "review" for x in "ab")
    assert [service.register(d) for d in (a, b, a)] == ["app", "app-2", "app"]


def serving(code):
    """The services that run this code. A virtual environment on Windows adds a launcher of the same command, not counted."""
    found = [p for p in psutil.process_iter(["cmdline"]) if "serve" in (c := p.info["cmdline"] or []) and str(code).replace("\\", "\\\\") in " ".join(c)]
    return [p for p in found if p.ppid() not in {q.pid for q in found}] if os.name == "nt" else found


def test_one_service_starts_for_all_and_takes_up_new_code(tmp_path):
    code = tmp_path / "code"
    shutil.copytree(Path(cli.__file__).parent, code / "doc_review", ignore=shutil.ignore_patterns("__pycache__"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "DOC_REVIEW_PORT": str(port), "XDG_STATE_HOME": str(tmp_path / "state"), "PYTHONPATH": str(code)}
    docs = []
    for name in ("one", "two"):
        (tmp_path / name / ".git").mkdir(parents=True)
        docs.append(tmp_path / name / "a.md")
        docs[-1].write_text("Text.\n", encoding="utf-8")
    boot = [sys.executable, "-c", "from doc_review.cli import main; main()", "round"]
    base = f"http://localhost:{port}"
    try:
        runs = [subprocess.Popen([*boot, str(d)], env=env, cwd=tmp_path, stdout=subprocess.PIPE, encoding="utf-8") for d in docs]
        assert [r.communicate()[0].splitlines()[-1] for r in runs] == [f"{base}/d/one/a.md", f"{base}/d/two/a.md"]
        for _ in range(50):  # the slower one of the two leaves
            if len(serving(code)) == 1:
                break
            time.sleep(.1)
        assert len(serving(code)) == 1
        css = code / "doc_review" / "web" / "page.css"
        server_py = code / "doc_review" / "server.py"
        css.write_text("/* new */", encoding="utf-8")
        server_py.write_text(server_py.read_text(encoding="utf-8").replace('"app":"doc-review"', '"app":"doc-review","new":1'), encoding="utf-8")
        for _ in range(60):
            time.sleep(.1)
            try:
                if "new" in request(f"{base}/about")[1]:
                    break
            except OSError:
                pass
        assert "new" in request(f"{base}/about")[1]
        assert request(f"{base}/d/two/a.md")[0] == 200
    finally:
        for p in serving(code):
            p.kill()


@pytest.mark.skipif(not shutil.which("Rscript"), reason="needs R")
def test_rmd_is_knitted(tmp_path):
    f = tmp_path / "a.Rmd"
    f.write_text("---\ntitle: T\n---\n\nMath $x^2$.\n\n```{r}\nz + 1\nplot(1)\n```\n", encoding="utf-8")
    cli.main(["round", str(f), "--setup", "z <- 41"])
    html = "".join(b["html"] for b in load(f)["blocks"])
    assert "42" in html and "<math" in html and "data:image/png;base64" in html


def test_front_matter_is_shown_once_and_reviewed(tmp_path):
    f = tmp_path / "a.md"
    f.write_text("---\nid: 1\ntitle: Name\nstatus: accepted\n---\n\n# Name\n\nText.\n", encoding="utf-8")
    html = render(f)
    assert html.count("<h1") == 1
    assert "status: accepted" in [" ".join(b.text().split()) for b in blocks(html)]
    # The same line can also be a rule between parts of the text
    f.write_text("---\n\n# Part\n\nNote: read this.\n\n---\n\nText.\n", encoding="utf-8")
    assert "Part" in render(f) and "read this" in render(f)


TEX = r"""\documentclass{article}
\begin{document}
\section{One}\label{sec:one}
\begin{equation}\label{eq:a} x = 1 \end{equation}
\section{Two}\label{sec:two}
\begin{equation}\label{eq:b} y = 2 \end{equation}
Section~\ref{sec:two} uses~\ref{eq:b}.
\end{document}
"""


@pytest.mark.skipif(not shutil.which("latexml_oxide"), reason="needs latexml_oxide")
def test_tex_numbers_that_move_are_no_change(tmp_path):
    f = tmp_path / "a.tex"

    def texts(source):
        f.write_text(source, encoding="utf-8")
        state = store.first_round(f, first, "")
        return [store.block_text(b) for b in store.next_round(state, render(f))]
    f.write_text(TEX, encoding="utf-8")
    first = render(f)
    assert first.count("<math") == 2 and os.listdir(tmp_path) == ["a.tex"]
    # Everything after the new section moves up by one
    assert texts(TEX.replace(r"\section{One}", "\\section{New}\n\\section{One}")) == ["1 New"]
    assert "Section 3 uses 2." in " ".join(b.text().replace("\u00a0", " ") for b in blocks(render(f)))
    # Another target is a change, even where the text around it stays
    assert texts(TEX.replace(r"\ref{sec:two}", r"\ref{sec:one}")) == ["Section 1 uses 2."]


@pytest.mark.skipif(not (shutil.which("latexml_oxide") and shutil.which("mutool")), reason="needs latexml_oxide and mutool")
def test_tex_shows_a_pdf_figure(tmp_path):
    page = b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 90 90]/Contents 4 0 R>>"
    draw = b"<</Length 21>>stream\n9 9 m 80 80 l S 9 9 m\nendstream"
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Count 1/Kids[3 0 R]>>", page, draw]
    (tmp_path / "p.pdf").write_bytes(b"%PDF-1.4\n" + b"".join(b"%d 0 obj%s endobj\n" % x for x in enumerate(parts, 1))
                                     + b"trailer<</Root 1 0 R/Size 5>>\n%%EOF")
    f = tmp_path / "a.tex"
    f.write_text(r"\documentclass{article}\usepackage{graphicx}\begin{document}\includegraphics{p.pdf}\end{document}")
    assert 'src="data:image/' in "".join(b.html() for b in blocks(render(f)))
