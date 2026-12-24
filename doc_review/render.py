"""Turn .md, .Rmd, .tex and .html files into plain HTML with MathML and embedded images."""
import base64
import mimetypes
import re
import shutil
import subprocess
import sys
import tempfile
from html import escape, unescape
from pathlib import Path
from urllib.parse import unquote

import pypandoc

TEMPLATE = "$if(title)$<h1>$title$</h1>$endif$\n$body$\n"
CSS = Path(__file__).parent / "web" / "latex.css"
KNIT = """a <- commandArgs(TRUE)
if (nzchar(a[4])) eval(parse(text = a[4]), globalenv())
knitr::opts_knit$set(root.dir = dirname(a[1]), base.dir = a[3])
knitr::opts_knit$set(rmarkdown.pandoc.to = "html")
knitr::opts_chunk$set(fig.path = "figure/")
knitr::knit(a[1], a[2], quiet = TRUE, envir = new.env(parent = globalenv()))
"""


def _run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, encoding="utf-8", **kw)
    if r.returncode:
        sys.exit(f"{cmd[0]} failed:\n{r.stderr[-3000:]}")
    return r.stdout


def _pandoc(text, src, tmp):
    (tmp / "t.html").write_text(TEMPLATE, encoding="utf-8")
    return _run([pypandoc.get_pandoc_path(), "-f", src, "-t", "html", "--mathml", "--wrap=none", "--standalone",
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
    rows = "".join(f"<dt>{escape(k)}: </dt><dd>{escape(v)}</dd>" for k, v in fields)
    return f'<dl class="front-matter">{rows}</dl>\n{html}'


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


def _latex(doc, tmp):
    """Convert in two steps: only the XML in between knows the \\label and citation keys."""
    xml, html, log = tmp / "doc.xml", tmp / "doc.html", tmp / "doc.log"
    if not shutil.which("latexml_oxide"):
        sys.exit("a .tex file needs latexml_oxide: https://github.com/dginev/latexml-oxide/releases")
    problems = []
    for args in ([doc.name, "--post"], [str(xml), "--whatsin=xml", "--embed"]):
        out = xml if args[0] == doc.name else html
        r = subprocess.run(["latexml_oxide", *args, f"--destination={out}", f"--log={log}"], cwd=doc.parent,
                           capture_output=True, encoding="utf-8", errors="replace")
        problems += re.findall(r"^(?:Error|Fatal):.*", r.stdout + r.stderr, re.M)
        listed = "\n".join(p[:300] for p in dict.fromkeys(problems))
        if r.returncode:
            sys.exit(f"latexml_oxide failed:\n{listed or r.stderr[-3000:]}")
    if listed:
        print(f"warning: not everything could be converted:\n{listed}", file=sys.stderr)
    # Ids follow the numbering. Under their keys, links change only when they lead elsewhere
    names = {}
    for tag in re.findall(r"<[^/!?][^>]*>", xml.read_text(encoding="utf-8")):
        a = dict(re.findall(r'([\w:]+)="([^"]*)"', tag))
        name = a.get("labels", "").split(" ")[0] or tag.startswith("<bibitem") and a.get("key")
        if name and "xml:id" in a:
            names[a["xml:id"]] = name
    text = html.read_text(encoding="utf-8")
    # As an image an SVG cannot run code, so the page keeps it
    text = re.sub(r'<object type="image/svg\+xml" data=("[^"]*"[^>]*?)/?>(?:\s*</object>)?', r"<img src=\1>", text)
    # Not in the PDF, and full of section numbers: link titles and the "Cited by" of each reference
    text = re.sub(r'(<a\b[^>]*?\shref="#[^"]*")\s+title="[^"]*"', r"\1", text)
    text = re.sub(r'<span class="ltx_bibblock ltx_bib_cited">.*?</span>\s*(?=</li>)', "", text, flags=re.S)
    text = re.sub(r'(\s(?:id="|href="#))([^"]*)"', lambda m: f'{m[1]}{names.get(m[2], m[2])}"', text)
    return f"<style>{CSS.read_text(encoding='utf-8')}</style>\n{text}"


def render(doc, setup=""):
    doc = Path(doc).resolve()
    ext = doc.suffix.lower()
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        if ext == ".rmd":
            (tmp / "knit.R").write_text(KNIT, encoding="utf-8")
            _run(["Rscript", str(tmp / "knit.R"), str(doc), str(tmp / "out.md"), str(tmp), setup], cwd=doc.parent)
            html = _pandoc((tmp / "out.md").read_text(encoding="utf-8"), "markdown", tmp)
        elif ext == ".md":
            html = _markdown(doc.read_text(encoding="utf-8"), tmp)
        elif ext == ".tex":
            html = _latex(doc, tmp)
        elif ext in (".html", ".htm"):
            html = _tex_spans(doc.read_text(encoding="utf-8"), tmp)
        else:
            sys.exit(f"unsupported file type: {ext}")
        return _embed(html, [doc.parent, tmp])
