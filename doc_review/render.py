"""Turn .md, .Rmd and .html files into plain HTML with MathML and embedded images."""
import base64
import mimetypes
import re
import subprocess
import sys
import tempfile
from html import escape, unescape
from pathlib import Path
from urllib.parse import unquote

TEMPLATE = "$if(title)$<h1>$title$</h1>$endif$\n$body$\n"
KNIT = """a <- commandArgs(TRUE)
if (nzchar(a[4])) eval(parse(text = a[4]), globalenv())
knitr::opts_knit$set(root.dir = dirname(a[1]), base.dir = a[3])
knitr::opts_knit$set(rmarkdown.pandoc.to = "html")
knitr::opts_chunk$set(fig.path = "figure/")
knitr::knit(a[1], a[2], quiet = TRUE, envir = new.env(parent = globalenv()))
"""


def _run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode:
        sys.exit(f"{cmd[0]} failed:\n{r.stderr[-3000:]}")
    return r.stdout


def _pandoc(text, src, tmp):
    (tmp / "t.html").write_text(TEMPLATE)
    return _run(["pandoc", "-f", src, "-t", "html", "--mathml", "--wrap=none", "--standalone",
                 f"--template={tmp / 't.html'}", "--metadata=pagetitle:x"], input=text)


def _markdown(text, tmp):
    """A .md file with its front matter, if any, as a short list on top."""
    m = re.match(r"---\n(?![ \t]*\n)(.*?)\n(?:---|\.\.\.)[ \t]*(?:\n|$)", text, re.S)
    # Each top-level key is an entry, together with the lines that belong to it
    field = re.compile(r"^([^\s#:][^:\n]*):[ \t]*(.*(?:\n+(?:[ \t]+|- ).*)*)", re.M)
    fields = field.findall(m[1]) if m else []
    # Anything else between the lines is text, and the first line a rule
    if not fields or re.search(r"^[^#\n]", field.sub("", m[1]), re.M):
        m = None
    html = _pandoc(text[m.end():] if m else text, "markdown+lists_without_preceding_blankline", tmp)
    if not m:
        return html
    title = next((v.strip("\"' ") for k, v in fields if k == "title"), "")
    head = f"<h1>{escape(title)}</h1>\n" if title and "<h1" not in html else ""
    rows = "".join(f"<dt>{escape(k)}: </dt><dd>{escape(v)}</dd>" for k, v in fields)
    return f'{head}<dl class="front-matter">{rows}</dl>\n{html}'


def _embed(html, dirs):
    def one(m):
        src = unquote(unescape(m[2]))
        if re.match(r"[a-z][a-z0-9+.-]*:", src, re.I):
            return m[0]
        for d in dirs:
            f = Path(d) / src
            if f.is_file():
                mime = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                return f'{m[1]}data:{mime};base64,{base64.b64encode(f.read_bytes()).decode()}"'
        print(f"warning: image not found: {src}", file=sys.stderr)
        return m[0]
    return re.sub(r'(<img[^>]*?\ssrc=")([^"]*)"', one, html)


def _tex_spans(html, tmp):
    """Rendered HTML keeps TeX for MathJax. Convert all of it in one pandoc call."""
    pat = r'<span\s+class="math (inline|display)">\s*\\[(\[](.*?)\\[)\]]\s*</span>'
    found = re.findall(pat, html, re.S)
    if not found:
        return html
    md = "\n\n".join(f"${unescape(t).strip()}$" if k == "inline" else f"$${unescape(t).strip()}$$" for k, t in found)
    maths = iter(re.findall(r"<math.*?</math>", _pandoc(md, "markdown", tmp), re.S))
    return re.sub(pat, lambda _: next(maths), html, flags=re.S)


def render(doc, setup=""):
    doc = Path(doc).resolve()
    ext = doc.suffix.lower()
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        if ext == ".rmd":
            (tmp / "knit.R").write_text(KNIT)
            _run(["Rscript", str(tmp / "knit.R"), str(doc), str(tmp / "out.md"), str(tmp), setup], cwd=doc.parent)
            html = _pandoc((tmp / "out.md").read_text(encoding="utf-8"), "markdown", tmp)
        elif ext == ".md":
            html = _markdown(doc.read_text(encoding="utf-8"), tmp)
        elif ext in (".html", ".htm"):
            html = _tex_spans(doc.read_text(encoding="utf-8"), tmp)
        else:
            sys.exit(f"unsupported file type: {ext}")
        return _embed(html, [doc.parent, tmp])
