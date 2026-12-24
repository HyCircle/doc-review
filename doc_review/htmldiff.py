"""Split rendered HTML into blocks, align two versions and mark the changes."""
import difflib
import re
from html import escape
from html.parser import HTMLParser
from itertools import count

VOID = set("area base br col embed hr img input link meta source track wbr".split())
DROP = set("script style iframe object embed link meta base form title".split())
BLOCK = set("p div ul ol li table caption thead tbody tfoot tr td th blockquote pre dl dt dd h1 h2 h3 h4 h5 h6 "
            "figure figcaption section details summary hr".split())
SECTION = {"thead", "tbody", "tfoot"}
FLAT = {"div", "section", "article", "main", "header", "html", "body"}
INLINE = {"strong", "em", "b", "i"}
HEAD = {"h1", "h2", "h3", "h4", "h5", "h6"}


# Chinese and Japanese put no spaces between words, so each character counts as one
CJK = "\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff\uff00-\uffef"
WORD = re.compile(rf"\s+|[{CJK}]|[^\s{CJK}]+")
# 2, 2.1, 3a, A, B.4, iv
NUMBER = re.compile(r"\b(?:\d+|[A-Z]|[ivxlc]+|[IVXLC]+)(?:\.\d+)*[a-z]?\b")


class El:
    def __init__(self, tag, attrs=(), kids=()):
        self.tag, self.attrs, self.kids = tag, dict(attrs), list(kids)
        self.group = None

    def html(self):
        a = "".join(f' {k}="{escape(v or "")}"' for k, v in self.attrs.items())
        return f"<{self.tag}{a}>" + ("" if self.tag in VOID else inner(self.kids) + f"</{self.tag}>")

    def text(self):
        if self.tag == "annotation":
            return ""
        return "".join(k if isinstance(k, str) else k.text() for k in self.kids)

    def find(self, tag):
        for k in self.kids:
            if isinstance(k, El):
                hit = k if k.tag == tag else k.find(tag)
                if hit:
                    return hit

    def with_class(self, name):
        a = dict(self.attrs)
        a["class"] = (a.get("class", "") + " " + name).strip()
        return El(self.tag, a, self.kids)


def inner(kids):
    return "".join(escape(k, quote=False) if isinstance(k, str) else k.html() for k in kids)


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = El("body")
        self.stack, self.skip = [self.root], None

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in DROP:
            self.skip = None if tag in VOID else tag
            return
        # As in a browser, rows always stand in a section, and sections do not nest
        if tag in SECTION and self.stack[-1].tag in SECTION:
            self.stack.pop()
        elif tag == "tr" and self.stack[-1].tag == "table":
            self.handle_starttag("tbody", [])
        el = El(tag, [(k, v) for k, v in attrs if _safe(tag, k, v or "")])
        self.stack[-1].kids.append(el)
        if tag not in VOID:
            self.stack.append(el)

    def handle_startendtag(self, tag, attrs):
        n = len(self.stack)
        self.handle_starttag(tag, attrs)
        del self.stack[max(n, 1):]
        self.skip = None if self.skip == tag else self.skip

    def handle_endtag(self, tag):
        if self.skip:
            self.skip = None if tag == self.skip else self.skip
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if not self.skip:
            self.stack[-1].kids.append(data)


def _safe(tag, name, value):
    if name.startswith("on") or name in ("style", "srcdoc"):
        return False
    if name in ("href", "src"):
        scheme = re.match(r"\s*([a-z][a-z0-9+.-]*):", value, re.I)
        return not scheme or scheme[1].lower() in ("http", "https", "mailto") or value.startswith("data:image/")
    return True


def parse(html):
    p = _Parser()
    p.feed(html)
    p.close()
    return p.root


def is_code(el):
    return el.tag == "pre" or "sourceCode" in (el.attrs.get("class") or "").split() and el.tag == "div"


def styles(html):
    """The document's own style sheets, which the page applies to the document only."""
    out = []
    for attrs, css in re.findall(r"<style\b([^>]*)>(.*?)</style>", html, re.S | re.I):
        media = re.search(r"""\bmedia\s*=\s*["']([^"']+)""", attrs, re.I)
        out.append(f"@media {media[1]}{{{css}}}" if media else css)
    return "\n".join(out)


def blocks(html):
    """The page as a flat list of elements that can each carry a comment.

    Rows and list entries are blocks of their own, each in a copy of its table
    or list. Those with the same `group` are shown together again.
    """
    out, groups = [], count(1)

    def split(parts):
        g = next(groups)
        for p in parts:
            p.group = g
            out.append(p)

    def walk(el):
        run = []

        def flush():
            if "".join(k if isinstance(k, str) else k.html() for k in run).strip():
                out.append(El("p", kids=run[:]))
            run.clear()
        for k in el.kids:
            if isinstance(k, str) or k.tag not in BLOCK | FLAT:
                run.append(k)
                continue
            flush()
            if k.tag in FLAT and not is_code(k):
                n = len(out)
                walk(k)
                # The wrapper goes, so links to it need its id on the first block
                if k.attrs.get("id") and len(out) > n:
                    out[n].attrs.setdefault("id", k.attrs["id"])
            elif k.tag in ("ul", "ol"):
                n = int(k.attrs.get("start") or 1)
                items = [x for x in k.kids if isinstance(x, El)]
                split(El(k.tag, dict(k.attrs, start=str(n + i)) if k.tag == "ol" else k.attrs, [li])
                      for i, li in enumerate(items))
            elif k.tag == "table" and not _spans_rows(k):
                split(El("table", k.attrs, [r]) for r in _rows(k))
            elif k.tag == "dl":
                split(El("dl", k.attrs, g) for g in _entries(k))
            else:
                out.append(_strip_line_anchors(k) if is_code(k) else k)
        flush()
    walk(parse(html))
    return out


def _rows(table):
    """Rows and caption, each row still inside its thead, tbody or tfoot."""
    for k in table.kids:
        if isinstance(k, El):
            if k.tag in ("tr", "caption"):
                yield k
            elif k.tag in SECTION:
                yield from (El(k.tag, k.attrs, [r]) for r in _rows(k))


def _spans_rows(el):
    return any(isinstance(k, El) and (k.attrs.get("rowspan") or "1") != "1" or
               isinstance(k, El) and _spans_rows(k) for k in el.kids)


def _entries(dl):
    out = []
    for k in (x for x in dl.kids if isinstance(x, El)):
        if k.tag == "dt" and (not out or out[-1][-1].tag != "dt") or not out:
            out.append([])
        out[-1].append(k)
    return out


def _strip_line_anchors(el):
    kids = [_strip_line_anchors(k) if isinstance(k, El) else k for k in el.kids
            if isinstance(k, str) or not (k.tag == "a" and re.match(r"#cb\d+-\d+$", k.attrs.get("href") or ""))]
    return El(el.tag, el.attrs, kids)


def norm(s):
    return " ".join(s.split())


def _unnumbered(el):
    """A copy without the numbers LaTeX gives to headings, equations, captions and references."""
    if "ltx_tag" in (el.attrs.get("class") or "").split() or el.tag == "a" and (el.attrs.get("href") or "").startswith("#") \
            and "ltx_ref" in (el.attrs.get("class") or "").split():
        return El(el.tag, el.attrs, [NUMBER.sub("#", el.text())])
    return El(el.tag, el.attrs, [k if isinstance(k, str) else _unnumbered(k) for k in el.kids])


def key(el):
    """Equal keys mean no visible change. Automatic numbers and ids do not count."""
    el = _unnumbered(el)
    return norm(re.sub(r'(<ol[^>]*?) start="\d+"', r"\1", re.sub(r'(<[^>]*?) id="[^"]*"', r"\1", el.html())))


def kind(el):
    if el.tag == "table":
        return "table " + next((k.tag for k in el.kids if isinstance(k, El)), "")
    return "code" if is_code(el) else "head" if el.tag in HEAD else el.tag


def similarity(a, b):
    if kind(a) != kind(b):
        return 0
    r = 1 if key(a) == key(b) else _ratio(_words(a.text()), _words(b.text()))
    # An entry that keeps its name beats any other match, however much was rewritten
    if _name(a) and _name(a) == _name(b):
        return 1 + r
    return r if r >= .5 else 0


def _words(s):
    return [w for w in WORD.findall(s) if not w.isspace()]


def _ratio(a, b):
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    # The quick bounds spare the full comparison of texts that cannot match
    return m.ratio() if m.real_quick_ratio() >= .5 and m.quick_ratio() >= .5 else 0


def _name(el):
    first = el if el.tag in ("td", "th", "dt") else next((k for k in el.kids if isinstance(k, El)), None)
    if el.tag in ("td", "th", "dt"):
        return norm(el.text())
    return _name(first) if first and el.tag in ("table", "thead", "tbody", "tfoot", "tr", "dl") else ""


def align(old, new):
    """Pairs (i, j) in reading order. None on one side is an insertion or a deletion."""
    out = []
    ka, kb = [key(x) for x in old], [key(x) for x in new]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        if op == "equal":
            out += zip(range(i1, i2), range(j1, j2))
        else:
            out += _align_gap(old, new, i1, i2, j1, j2)
    return out


def _align_gap(old, new, i1, i2, j1, j2):
    n, m = i2 - i1, j2 - j1
    sim = [[similarity(old[i1 + i], new[j1 + j]) for j in range(m)] for i in range(n)]
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            pair = best[i + 1][j + 1] + sim[i][j] if sim[i][j] else 0
            best[i][j] = max(best[i + 1][j], best[i][j + 1], pair)
    out, i, j = [], 0, 0
    while i < n or j < m:
        if i < n and j < m and sim[i][j] and best[i][j] == best[i + 1][j + 1] + sim[i][j]:
            out.append((i1 + i, j1 + j))
            i, j = i + 1, j + 1
        elif i < n and (j == m or best[i][j] == best[i + 1][j]):
            out.append((i1 + i, None))
            i += 1
        else:
            out.append((None, j1 + j))
            j += 1
    return out


def marked(a, b):
    """HTML of b with what changed since a. Either side may be None."""
    if a is None:
        return b.with_class("ins").html()
    if b is None:
        return a.with_class("del").html()
    if is_code(a):
        return _marked_code(a, b)
    if a.tag != b.tag:
        return a.with_class("del").html() + b.with_class("ins").html()
    ua, ub = _units(a.kids), _units(b.kids)
    if all(u.tag == "run" for u in ua + ub):
        body = _marked_inline(a.kids, b.kids)
    else:
        # A rewritten cell stays in its column
        cells = a.tag == "tr" and len(ua) == len(ub)
        body = "".join(_marked_unit(ua[i] if i is not None else None, ub[j] if j is not None else None)
                       for i, j in (zip(range(len(ua)), range(len(ub))) if cells else align(ua, ub)))
    shell = El(b.tag, b.attrs).html()
    return shell[:shell.rindex("</")] + body + f"</{b.tag}>"


def _units(kids):
    out = []
    for k in kids:
        if isinstance(k, El) and k.tag in BLOCK:
            out.append(k)
        elif out and out[-1].tag == "run":
            out[-1].kids.append(k)
        else:
            out.append(El("run", kids=[k]))
    return [u for u in out if u.tag != "run" or u.html() != "<run></run>" and inner(u.kids).strip()]


def _marked_unit(a, b):
    run = (a or b).tag == "run"
    if not run:
        return b.html() if a and b and key(a) == key(b) else marked(a, b)
    return _marked_inline(a.kids if a else [], b.kids if b else [])


def _tokens(kids):
    out = []
    for k in kids:
        if isinstance(k, str):
            out += [" " if w.isspace() else escape(w, quote=False) for w in WORD.findall(k)]
        elif k.tag in INLINE and not k.attrs and all(isinstance(x, str) for x in k.kids):
            # Emphasis is compared word by word too, and put together again afterwards
            out += [f"<{k.tag}>{w}</{k.tag}>" for w in _tokens(k.kids)]
        else:
            out.append(k.html())
    return out


def _marked_inline(a, b):
    html = _join(_tokens(a), _tokens(b), tidy=True)
    return re.sub(rf"</({'|'.join(INLINE)})><\1>", "", html)


def _size(tokens):
    return len(re.sub(r"<[^>]*>|\s", "", "".join(tokens)))


def _join(a, b, cls="", tidy=False):
    ops = [(op == "equal", a[i1:i2], b[j1:j2]) for op, i1, i2, j1, j2
           in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()]
    if tidy:
        ops = _tidy(ops)
    out = []
    for same, x, y in ops:
        if same:
            out.append("".join(y))
        else:
            out += [f"<{t}{cls}>{''.join(v)}</{t}>" for t, v in (("del", x), ("ins", y)) if v]
    return "".join(out)


def _tidy(ops):
    """Words kept by chance between two larger changes read better as one change."""
    def weight(op):
        return max(_size(op[1]), _size(op[2]))
    k = 1
    while k < len(ops) - 1:
        before, op, after = ops[k - 1:k + 2]
        if op[0] and _size(op[1]) <= min(weight(before), weight(after)):
            ops[k - 1:k + 2] = [(False, before[1] + op[1] + after[1], before[2] + op[2] + after[2])]
            k = max(k - 2, 1)
        else:
            k += 1
    return ops


def _lines(el):
    lines = [""]
    for k in (el.find("code") or el).kids:
        parts = k.split("\n") if isinstance(k, str) else [k]
        for n, p in enumerate(parts):
            if n:
                lines.append("")
            lines[-1] += escape(p, quote=False) if isinstance(p, str) else p.html()
    while lines and not lines[-1]:
        lines.pop()
    return [f'<span class="line">{x}\n</span>' for x in lines]


def _marked_code(a, b):
    attrs = (b.find("code") or b).attrs
    body = _join(_lines(a), _lines(b), cls=' class="lines"')
    return El("pre", b.attrs if b.tag == "pre" else (b.find("pre") or b).attrs).html().replace(
        "</pre>", El("code", attrs).html().replace("</code>", body + "</code></pre>"))
