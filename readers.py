"""Lightweight text extractors. docx/pptx use only zipfile + xml (stdlib); pdf uses pypdf."""
import os
import re
import zipfile
from xml.etree import ElementTree as ET

SUPPORTED = (".pdf", ".docx", ".txt", ".pptx")

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def read_txt(path):
    with open(path, "rb") as f:
        raw = f.read(5_000_000)  # cap at 5 MB
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def read_docx(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    paras = []
    for p in root.iter(_W + "p"):
        parts = []
        for el in p.iter():
            if el.tag == _W + "t" and el.text:
                parts.append(el.text)
            elif el.tag == _W + "tab":
                parts.append("\t")
            elif el.tag in (_W + "br", _W + "cr"):
                parts.append("\n")
        paras.append("".join(parts))
    return "\n".join(paras)


def read_pptx(path):
    with zipfile.ZipFile(path) as z:
        slides = [n for n in z.namelist()
                  if re.match(r"ppt/slides/slide\d+\.xml$", n)]
        slides.sort(key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        out = []
        for i, name in enumerate(slides, 1):
            root = ET.fromstring(z.read(name))
            lines = []
            for p in root.iter(_A + "p"):
                t = "".join(e.text or "" for e in p.iter(_A + "t"))
                if t.strip():
                    lines.append(t)
            out.append("--- Slide %d ---\n%s" % (i, "\n".join(lines)))
    return "\n\n".join(out)


def read_pdf(path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            return "This PDF is password protected."
    out = []
    for i, page in enumerate(reader.pages, 1):
        try:
            t = page.extract_text() or ""
        except Exception:
            t = ""
        out.append("--- Page %d ---\n%s" % (i, t.strip()))
    text = "\n\n".join(out)
    if len(re.sub(r"--- Page \d+ ---|\s", "", text)) == 0:
        return "No selectable text found (this may be a scanned PDF)."
    return text


_READERS = {".txt": read_txt, ".docx": read_docx,
            ".pptx": read_pptx, ".pdf": read_pdf}


def extract(path):
    ext = os.path.splitext(path)[1].lower()
    return _READERS[ext](path)


def paginate(text, size=2500):
    """Split text into pages (Kivy labels have a max texture height)."""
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
    return pages or ["(empty document)"]
