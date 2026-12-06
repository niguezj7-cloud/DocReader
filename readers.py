"""Document extractors.

Every extractor returns a list of *blocks*: (kind, value) tuples where kind is
  "text"    -> str          body text
  "heading" -> str          headings / slide titles / page markers
  "image"   -> str          path of an extracted image file (in the cache dir)
  "table"   -> list[list]   rows of cell strings (row 0 is the header)
  "chart"   -> dict         parsed chart (see parse_chart)

docx/pptx are parsed with zipfile + xml only; pdf text uses pypdf.
"""
import hashlib
import os
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET

SUPPORTED = (".pdf", ".docx", ".txt", ".pptx")

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"

IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
MAX_TABLE_ROWS = 200


# ---------------------------------------------------------------- helpers
class _Builder:
    """Collects text lines and flushes them as one text block before any media."""

    def __init__(self):
        self.blocks, self.buf = [], []

    def line(self, s):
        if not s.strip() and (not self.buf or not self.buf[-1].strip()):
            return  # collapse blank lines
        self.buf.append(s)

    def flush(self):
        text = "\n".join(self.buf).strip("\n")
        if text.strip():
            self.blocks.append(("text", text))
        self.buf = []

    def add(self, kind, val):
        self.flush()
        self.blocks.append((kind, val))

    def done(self):
        self.flush()
        return self.blocks


def _rels(z, part):
    """Map relationship Id -> archive path for a part."""
    d, f = posixpath.split(part)
    rp = posixpath.join(d, "_rels", f + ".rels")
    out = {}
    try:
        root = ET.fromstring(z.read(rp))
    except KeyError:
        return out
    for r in root:
        if r.get("TargetMode") == "External":
            continue
        t = r.get("Target") or ""
        path = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(d, t))
        out[r.get("Id")] = path
    return out


def _drop_fallbacks(root):
    """mc:AlternateContent holds the same content twice; keep only the Choice."""
    for ac in list(root.iter(MC + "AlternateContent")):
        for fb in ac.findall(MC + "Fallback"):
            ac.remove(fb)


def _image_block(z, name, cache):
    ext = posixpath.splitext(name)[1].lower()
    try:
        data = z.read(name)
    except KeyError:
        return None
    if ext not in IMG_EXT:
        return ("text", "[Image not shown: unsupported format %s]" % (ext or "?"))
    if len(data) < 200:
        return None
    os.makedirs(cache, exist_ok=True)
    p = os.path.join(cache, hashlib.md5(data).hexdigest()[:16] + ext)
    if not os.path.exists(p):
        with open(p, "wb") as f:
            f.write(data)
    return ("image", p)


def _chart_block(z, name):
    try:
        return ("chart", parse_chart(z.read(name)))
    except Exception:
        return ("text", "[Chart could not be read]")


def _media(z, rels, rid, kind, cache):
    name = rels.get(rid)
    if not name:
        return None
    return _image_block(z, name, cache) if kind == "image" else _chart_block(z, name)


# ---------------------------------------------------------------- charts
_KIND = {"bar": "bar", "bar3D": "bar", "line": "line", "line3D": "line",
         "area": "area", "area3D": "area", "pie": "pie", "pie3D": "pie",
         "ofPie": "pie", "doughnut": "doughnut", "scatter": "scatter"}


def _vals(el, numeric):
    """Read the cached points of a c:cat / c:val / c:tx / c:xVal / c:yVal element."""
    if el is None:
        return []
    lvl = el.find(".//" + C + "lvl")
    scope = lvl if lvl is not None else el
    pc = scope.find(".//" + C + "ptCount")
    if pc is None:
        pc = el.find(".//" + C + "ptCount")
    n = int(pc.get("val")) if pc is not None else 0
    d = {}
    for pt in scope.iter(C + "pt"):
        v = pt.find(C + "v")
        try:
            d[int(pt.get("idx"))] = v.text if v is not None else ""
        except (TypeError, ValueError):
            pass
    n = max(n, (max(d) + 1) if d else 0)
    out = []
    for i in range(n):
        s = d.get(i)
        if numeric:
            try:
                out.append(float(s))
            except (TypeError, ValueError):
                out.append(None)
        else:
            out.append(s or "")
    return out


def parse_chart(xml):
    """Parse a DrawingML chart part into a plain dict:
    {title, type, horizontal, stacked, percent, categories, series:[{name, values, x, kind}]}"""
    root = ET.fromstring(xml)
    chart = root.find(C + "chart")
    title = ""
    if chart is not None:
        t = chart.find(C + "title")
        if t is not None:
            title = " ".join((x.text or "") for x in t.iter(A + "t")).strip()
    plot = chart.find(C + "plotArea") if chart is not None else None
    out = {"title": title, "type": "other", "horizontal": False, "stacked": False,
           "percent": False, "categories": [], "series": []}
    if plot is None:
        return out
    first = True
    for el in plot:
        name = el.tag.replace(C, "")
        if not name.endswith("Chart"):
            continue
        kind = _KIND.get(name[:-5], "other")
        if first:
            out["type"] = kind
            bd = el.find(C + "barDir")
            out["horizontal"] = bd is not None and bd.get("val") == "bar"
            g = el.find(C + "grouping")
            gv = g.get("val") if g is not None else ""
            out["stacked"] = gv in ("stacked", "percentStacked")
            out["percent"] = gv == "percentStacked"
            first = False
        for ser in el.findall(C + "ser"):
            idx = len(out["series"])
            nm = _vals(ser.find(C + "tx"), False)
            s = {"name": (nm[0] if nm and nm[0] else "Series %d" % (idx + 1)),
                 "kind": kind, "x": None}
            if kind == "scatter":
                s["x"] = _vals(ser.find(C + "xVal"), True)
                s["values"] = _vals(ser.find(C + "yVal"), True)
            else:
                s["values"] = _vals(ser.find(C + "val"), True)
                if not out["categories"]:
                    out["categories"] = _vals(ser.find(C + "cat"), False)
            out["series"].append(s)
    return out


def fmt_num(v):
    if v is None:
        return ""
    if float(v) == int(v) and abs(v) < 1e15:
        return str(int(v))
    return ("%.2f" % v).rstrip("0").rstrip(".")


def chart_rows(ch):
    """Chart data as table rows (used for the 'show data' view and unsupported charts)."""
    series = ch["series"]
    if ch["type"] == "scatter":
        rows = [["Series", "X", "Y"]]
        for s in series:
            xs = s.get("x") or []
            for i, v in enumerate(s["values"]):
                rows.append([s["name"], fmt_num(xs[i] if i < len(xs) else i + 1), fmt_num(v)])
        return rows
    cats = ch["categories"]
    n = max([len(cats)] + [len(s["values"]) for s in series] + [0])
    rows = [[""] + [s["name"] for s in series]]
    for i in range(n):
        rows.append([cats[i] if i < len(cats) else str(i + 1)] +
                    [fmt_num(s["values"][i]) if i < len(s["values"]) else "" for s in series])
    return rows


# ---------------------------------------------------------------- txt
def read_txt(path, cache=None):
    with open(path, "rb") as f:
        raw = f.read(5_000_000)  # cap at 5 MB
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return [("text", raw.decode(enc))]
        except UnicodeDecodeError:
            continue
    return [("text", raw.decode("utf-8", errors="replace"))]


# ---------------------------------------------------------------- docx
def _docx_text(p):
    parts = []
    for el in p.iter():
        if el.tag == W + "t" and el.text:
            parts.append(el.text)
        elif el.tag == W + "tab":
            parts.append("\t")
        elif el.tag in (W + "br", W + "cr"):
            parts.append("\n")
    return "".join(parts)


def _docx_table(tbl):
    rows = []
    for tr in tbl.findall(W + "tr"):
        row = []
        for tc in tr.findall(W + "tc"):
            row.append("\n".join(_docx_text(p) for p in tc.iter(W + "p")).strip())
            tcpr = tc.find(W + "tcPr")
            gs = tcpr.find(W + "gridSpan") if tcpr is not None else None
            try:
                span = int(gs.get(W + "val")) if gs is not None else 1
            except (TypeError, ValueError):
                span = 1
            row.extend([""] * (span - 1))
        rows.append(row)
    return rows


def _docx_para(z, p, rels, cache, bb):
    ppr = p.find(W + "pPr")
    style, bullet = "", False
    if ppr is not None:
        ps = ppr.find(W + "pStyle")
        if ps is not None:
            style = (ps.get(W + "val") or "").lower()
        bullet = ppr.find(W + "numPr") is not None or style.startswith("list")
    heading = style.startswith("heading") or style in ("title", "subtitle")
    parts, state = [], {"bullet": bullet, "any": False}

    def emit():
        t = "".join(parts)
        parts.clear()
        if not t.strip():
            return
        state["any"] = True
        if heading:
            bb.add("heading", t.strip())
        else:
            bb.line(("\u2022 " if state["bullet"] else "") + t)
            state["bullet"] = False

    for el in p.iter():
        t = el.tag
        if t == W + "t":
            parts.append(el.text or "")
        elif t == W + "tab":
            parts.append("\t")
        elif t in (W + "br", W + "cr"):
            parts.append("\n")
        elif t == A + "blip" or t == C + "chart":
            emit()
            if t == A + "blip":
                blk = _media(z, rels, el.get(R + "embed"), "image", cache)
            else:
                blk = _media(z, rels, el.get(R + "id"), "chart", cache)
            if blk:
                state["any"] = True
                bb.add(*blk)
        elif t == DGM + "relIds":
            emit()
            bb.line("[SmartArt diagram not shown]")
            state["any"] = True
    emit()
    if not state["any"]:
        bb.line("")


def _docx_walk(z, children, rels, cache, bb):
    for el in children:
        if el.tag == W + "p":
            _docx_para(z, el, rels, cache, bb)
        elif el.tag == W + "tbl":
            rows = _docx_table(el)
            if rows:
                bb.add("table", rows)
        elif el.tag == W + "sdt":
            content = el.find(W + "sdtContent")
            if content is not None:
                _docx_walk(z, content, rels, cache, bb)


def read_docx(path, cache):
    bb = _Builder()
    with zipfile.ZipFile(path) as z:
        rels = _rels(z, "word/document.xml")
        root = ET.fromstring(z.read("word/document.xml"))
        _drop_fallbacks(root)
        body = root.find(W + "body")
        if body is not None:
            _docx_walk(z, body, rels, cache, bb)
    return bb.done()


# ---------------------------------------------------------------- pptx
def _a_text(p):
    return "".join(t.text or "" for t in p.iter(A + "t"))


def _pptx_walk(z, parent, rels, cache, bb):
    for el in parent:
        tag = el.tag
        if tag == P + "sp":
            ph = el.find(".//" + P + "ph")
            is_title = ph is not None and ph.get("type") in ("title", "ctrTitle")
            lines = [_a_text(p) for p in el.iter(A + "p")]
            if is_title:
                t = " ".join(x.strip() for x in lines if x.strip())
                if t:
                    bb.add("heading", t)
            else:
                for ln in lines:
                    if ln.strip():
                        bb.line(ln)
        elif tag == P + "pic":
            blip = el.find(".//" + A + "blip")
            if blip is not None:
                blk = _media(z, rels, blip.get(R + "embed"), "image", cache)
                if blk:
                    bb.add(*blk)
        elif tag == P + "graphicFrame":
            tbl = el.find(".//" + A + "tbl")
            chart = el.find(".//" + C + "chart")
            if tbl is not None:
                rows = [[("\n".join(_a_text(p) for p in tc.iter(A + "p"))).strip()
                         for tc in tr.findall(A + "tc")] for tr in tbl.findall(A + "tr")]
                if rows:
                    bb.add("table", rows)
            elif chart is not None:
                blk = _media(z, rels, chart.get(R + "id"), "chart", cache)
                if blk:
                    bb.add(*blk)
            elif el.find(".//" + DGM + "relIds") is not None:
                bb.line("[SmartArt diagram not shown]")
        elif tag == P + "grpSp":
            _pptx_walk(z, el, rels, cache, bb)


def _slide_order(z):
    """Slide part names in presentation order (falls back to numeric file order)."""
    try:
        rels = _rels(z, "ppt/presentation.xml")
        root = ET.fromstring(z.read("ppt/presentation.xml"))
        names = [rels[s.get(R + "id")] for s in root.iter(P + "sldId") if s.get(R + "id") in rels]
        if names:
            return names
    except Exception:
        pass
    names = [n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]
    return sorted(names, key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))


def read_pptx(path, cache):
    bb = _Builder()
    with zipfile.ZipFile(path) as z:
        for i, name in enumerate(_slide_order(z), 1):
            rels = _rels(z, name)
            root = ET.fromstring(z.read(name))
            _drop_fallbacks(root)
            bb.add("heading", "Slide %d" % i)
            tree = root.find(".//" + P + "spTree")
            if tree is not None:
                _pptx_walk(z, tree, rels, cache, bb)
    return bb.done()


# ---------------------------------------------------------------- pdf (text view)
def read_pdf(path, cache=None):
    from pypdf import PdfReader
    reader = PdfReader(path)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            return [("text", "This PDF is password protected.")]
    blocks, any_text = [], False
    for i, page in enumerate(reader.pages, 1):
        try:
            t = (page.extract_text() or "").strip()
        except Exception:
            t = ""
        any_text = any_text or bool(t)
        blocks.append(("heading", "Page %d" % i))
        blocks.append(("text", t if t else "(no selectable text on this page)"))
    if not any_text:
        return [("text", "No selectable text found (this may be a scanned PDF).")]
    return blocks


_READERS = {".txt": read_txt, ".docx": read_docx, ".pptx": read_pptx, ".pdf": read_pdf}


def extract(path, cache_dir):
    ext = os.path.splitext(path)[1].lower()
    return _READERS[ext](path, cache_dir)


# ---------------------------------------------------------------- chunking
def paginate(text, size=1200):
    """Split text into pieces small enough for one Kivy label texture."""
    pages, cur, n = [], [], 0

    def flush():
        nonlocal cur, n
        if cur:
            pages.append("\n".join(cur))
        cur, n = [], 0

    for para in text.split("\n"):
        while len(para) > size:
            flush()
            pages.append(para[:size])
            para = para[size:]
        if n + len(para) + 1 > size:
            flush()
        cur.append(para)
        n += len(para) + 1
    flush()
    return pages


def to_chunks(blocks, size=1200):
    """Blocks -> display chunks (long text blocks are split)."""
    out = []
    for kind, val in blocks:
        if kind == "text":
            if val.strip():
                out.extend(("text", part) for part in paginate(val, size))
        elif kind == "table":
            rows = val[:MAX_TABLE_ROWS + 1]
            out.append(("table", rows))
            if len(val) > len(rows):
                out.append(("text", "... %d more table rows not shown" % (len(val) - len(rows))))
        else:
            out.append((kind, val))
    return out or [("text", "(empty document)")]
