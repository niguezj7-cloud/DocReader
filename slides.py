"""PPTX -> simple slide model (real geometry) + text-edit write-back via raw XML patching."""
import colorsys, hashlib, os, posixpath, re, zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
import readers

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
IMG = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
WHITE, BLACK = (1, 1, 1, 1), (0, 0, 0, 1)


def _rel(z, part, kw):
    rp = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    try:
        for r in ET.fromstring(z.read(rp)):
            if r.get("Type", "").endswith("/" + kw):
                return posixpath.normpath(posixpath.join(posixpath.dirname(part), r.get("Target")))
    except Exception:
        pass
    return None


def _clr(parent, ctx):
    if parent is None:
        return None
    for c in parent:
        t = c.tag
        if t == A + "srgbClr":
            rgb = c.get("val")
        elif t == A + "schemeClr":
            v = c.get("val")
            rgb = ctx["clr"].get(ctx["map"].get(v, v))
        elif t == A + "sysClr":
            rgb = c.get("lastClr")
        else:
            continue
        if not rgb or not re.fullmatch(r"[0-9a-fA-F]{6}", rgb):
            return None
        r, g, b = [int(rgb[i:i + 2], 16) / 255. for i in (0, 2, 4)]
        mod, off = c.find(A + "lumMod"), c.find(A + "lumOff")
        if mod is not None or off is not None:
            h, l, s = colorsys.rgb_to_hls(r, g, b)
            l = l * (int(mod.get("val")) / 1e5 if mod is not None else 1) + \
                (int(off.get("val")) / 1e5 if off is not None else 0)
            r, g, b = colorsys.hls_to_rgb(h, min(max(l, 0), 1), s)
        return (r, g, b, 1)
    return None


def _fill(pr, ctx):
    if pr is None:
        return None
    sf = pr.find(A + "solidFill")
    if sf is not None:
        return _clr(sf, ctx)
    gs = pr.find(A + "gradFill/" + A + "gsLst")
    return _clr(gs[0], ctx) if gs is not None and len(gs) else None


def _bg(root, ctx):
    bg = root.find(P + "cSld/" + P + "bg")
    if bg is None:
        return None
    pr = bg.find(P + "bgPr")
    return _fill(pr, ctx) if pr is not None else _clr(bg.find(P + "bgRef"), ctx)


def _lum(c):
    return .299 * c[0] + .587 * c[1] + .114 * c[2]


def _ph_match(root, ph):
    if root is None or ph is None:
        return None
    for strict in (True, False):
        for sp in root.iter(P + "sp"):
            q = sp.find(".//" + P + "ph")
            if q is None:
                continue
            if strict and ph.get("idx") is not None:
                if q.get("idx") == ph.get("idx"):
                    return sp
            elif q.get("type") == ph.get("type") and ph.get("type"):
                return sp
    return None


def _xfrm(el):
    for path in (P + "spPr/" + A + "xfrm", P + "xfrm", P + "grpSpPr/" + A + "xfrm"):
        x = el.find(path)
        if x is not None:
            o, e = x.find(A + "off"), x.find(A + "ext")
            if o is None or e is None:
                return None
            co, ce = x.find(A + "chOff"), x.find(A + "chExt")
            d = dict(x=int(o.get("x")), y=int(o.get("y")), cx=int(e.get("cx")), cy=int(e.get("cy")))
            d.update(cox=int(co.get("x")) if co is not None else d["x"],
                     coy=int(co.get("y")) if co is not None else d["y"],
                     ccx=int(ce.get("cx")) if ce is not None else d["cx"],
                     ccy=int(ce.get("cy")) if ce is not None else d["cy"])
            return d
    return None


def _dsz(ph, ctx):
    typ = ph.get("type") if ph is not None else None
    for root in (ctx["lay"], ctx["mas"]):
        sp = _ph_match(root, ph)
        d = sp.find(".//" + A + "lstStyle/" + A + "lvl1pPr/" + A + "defRPr") if sp is not None else None
        if d is not None and d.get("sz"):
            return int(d.get("sz")) / 100.
    sty = "titleStyle" if typ in ("title", "ctrTitle") else ("bodyStyle" if ph is not None else "otherStyle")
    d = ctx["mas"].find(P + "txStyles/" + P + sty + "/" + A + "lvl1pPr/" + A + "defRPr")
    if d is not None and d.get("sz"):
        return int(d.get("sz")) / 100.
    return 32. if typ in ("title", "ctrTitle") else 18.


def _style(pr, ctx, dsz, dclr, k):
    sz = pr.get("sz") if pr is not None else None
    col = _clr(pr.find(A + "solidFill"), ctx) if pr is not None and pr.find(A + "solidFill") is not None else None
    return ((int(sz) / 100. if sz else dsz) * k, pr is not None and pr.get("b") == "1",
            pr is not None and pr.get("i") == "1", col or dclr)


def _paras(tb, ctx, idx, dsz, dclr, k, bul):
    out = []
    for p in tb.findall(A + "p"):
        runs = []
        for r in p:
            if r.tag in (A + "r", A + "fld"):
                t = r.find(A + "t")
                runs.append((_clean(t.text or "") if t is not None else "",) + _style(r.find(A + "rPr"), ctx, dsz, dclr, k))
            elif r.tag == A + "br":
                runs.append((" ",) + _style(None, ctx, dsz, dclr, k))
        if not runs:
            runs = [("",) + _style(p.find(A + "endParaRPr"), ctx, dsz, dclr, k)]
        ppr = p.find(A + "pPr")
        algn = {"ctr": "center", "r": "right", "just": "justify"}.get(ppr.get("algn") if ppr is not None else None, "left")
        b = (ppr is not None and ppr.find(A + "buChar") is not None) or \
            (bul and not (ppr is not None and ppr.find(A + "buNone") is not None))
        out.append(dict(idx=idx.get(id(p)), runs=runs, align=algn, bullet="\u2022 " if b else ""))
    return out


def _clean(t):
    t = t.replace("\uf0b7", "\u2022").replace("\uf0a7", "\u25aa")
    return re.sub("[\ue000-\uf8ff\u200b\ufffd]", " ", t)


def _mk(kind, x, y, w, h, **kw):
    d = dict(kind=kind, x=x, y=y, w=w, h=h, fill=None, paras=[], anchor="t", editable=False,
             border=False, src=None, pad=(91440, 45720, 91440, 45720), lines=None)
    d.update(kw)
    d["orig"] = d["paras"]
    d["orig_text"] = ["".join(r[0] for r in p["runs"]) for p in d["paras"]]
    return d


def _walk(parent, T, c, out, deco):
    ox, oy, sx, sy = T
    for el in parent:
        tag = el.tag
        if tag == P + "grpSp":
            g = _xfrm(el)
            if g and g["ccx"] and g["ccy"]:
                kx, ky = g["cx"] / g["ccx"], g["cy"] / g["ccy"]
                _walk(el, (ox + sx * (g["x"] - g["cox"] * kx), oy + sy * (g["y"] - g["coy"] * ky),
                           sx * kx, sy * ky), c, out, deco)
            continue
        if tag not in (P + "sp", P + "pic", P + "graphicFrame"):
            continue
        ph = el.find(".//" + P + "nvPr/" + P + "ph")
        if deco and ph is not None:
            continue
        xf = _xfrm(el)
        if xf is None and ph is not None:
            for root in (c["lay"], c["mas"]):
                m = _ph_match(root, ph)
                xf = _xfrm(m) if m is not None else None
                if xf:
                    break
        if not xf:
            continue
        x, y, w, h = ox + sx * xf["x"], oy + sy * xf["y"], sx * xf["cx"], sy * xf["cy"]
        ed = not deco
        if tag == P + "pic":
            blip = el.find(".//" + A + "blip")
            part = c["rels"].get(blip.get(R + "embed")) if blip is not None else None
            src = None
            if part and part.lower().endswith(IMG):
                src = os.path.join(c["cache"], "s_%s_%s" % (hashlib.md5((c["path"] + part).encode()).hexdigest()[:10],
                                                            posixpath.basename(part)))
                if not os.path.exists(src):
                    with open(src, "wb") as f:
                        f.write(c["z"].read(part))
            out.append(_mk("pic", x, y, w, h, src=src, fill=None if src else (.85, .86, .9, 1)))
        elif tag == P + "graphicFrame":
            tbl = el.find(".//" + A + "tbl")
            if tbl is None:
                note = [dict(idx=None, runs=[("[chart / object]", 14, False, False, (.4, .42, .48, 1))],
                             align="center", bullet="")]
                out.append(_mk("text", x, y, w, h, fill=(.92, .93, .95, 1), paras=note, anchor="ctr"))
                continue
            cols = [int(g.get("w")) for g in tbl.find(A + "tblGrid")]
            cy = y
            for tr in tbl.findall(A + "tr"):
                rh, cx = int(tr.get("h")) * sy, x
                for ci, tc in enumerate(tr.findall(A + "tc")):
                    cw = cols[ci] * sx if ci < len(cols) else 0
                    tb = tc.find(A + "txBody")
                    if tb is not None and cw:
                        out.append(_mk("text", cx, cy, cw, rh, fill=_fill(tc.find(A + "tcPr"), c), border=True,
                                       anchor="ctr", editable=ed, paras=_paras(tb, c, c["idx"], 14., c["dclr"], 1., False)))
                    cx += cw
                cy += rh
        else:
            spPr = el.find(P + "spPr")
            fill = _fill(spPr, c)
            tb = el.find(P + "txBody")
            if tb is None and fill is None:
                continue
            paras, anchor, pad = [], "t", (91440, 45720, 91440, 45720)
            if tb is not None:
                bp = tb.find(A + "bodyPr")
                anc = bp.get("anchor") if bp is not None else None
                for root in (c["lay"], c["mas"]):
                    if anc is None and ph is not None:
                        m = _ph_match(root, ph)
                        b2 = m.find(".//" + A + "bodyPr") if m is not None else None
                        anc = b2.get("anchor") if b2 is not None else None
                anchor = anc or "t"
                if bp is not None:
                    pad = tuple(int(bp.get(a, d)) for a, d in (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720)))
                fs = bp.find(A + "normAutofit") if bp is not None else None
                k = int(fs.get("fontScale")) / 1e5 if fs is not None and fs.get("fontScale") else 1.
                typ = ph.get("type") if ph is not None else None
                bul = ph is not None and typ in (None, "body") and ph.get("idx") not in (None, "0")
                paras = _paras(tb, c, c["idx"] if not deco else {}, _dsz(ph, c), c["dclr"], k, bul)
            out.append(_mk("text", x, y, w, h, fill=fill, paras=paras, anchor=anchor, pad=pad,
                           editable=ed and tb is not None))


def load(path, cache):
    os.makedirs(cache, exist_ok=True)
    z = zipfile.ZipFile(path)
    sz = ET.fromstring(z.read("ppt/presentation.xml")).find(P + "sldSz")
    deck = dict(w=int(sz.get("cx")), h=int(sz.get("cy")), slides=[], path=path)
    for name in readers._slide_order(z):
        root = ET.fromstring(z.read(name))
        idx = {id(p): i for i, p in enumerate(root.iter(A + "p"))}
        readers._drop_fallbacks(root)
        lp = _rel(z, name, "slideLayout")
        lay = ET.fromstring(z.read(lp)) if lp else None
        mp = _rel(z, lp, "slideMaster") if lp else None
        mas = ET.fromstring(z.read(mp)) if mp else ET.Element("x")
        lay = lay if lay is not None else ET.Element("x")
        th = {}
        tp = _rel(z, mp, "theme") if mp else None
        if tp:
            for cs in ET.fromstring(z.read(tp)).iter(A + "clrScheme"):
                for e in cs:
                    if len(e):
                        th[e.tag.split("}")[1]] = e[0].get("lastClr") or e[0].get("val")
        cm = dict(bg1="lt1", tx1="dk1", bg2="lt2", tx2="dk2")
        cmap = mas.find(P + "clrMap")
        if cmap is not None:
            cm.update(cmap.attrib)
        c = dict(z=z, cache=cache, path=path, lay=lay, mas=mas, clr=th, map=cm, idx=idx)
        bg = _bg(root, c) or _bg(lay, c) or _bg(mas, c) or WHITE
        tx = _clr(ET.fromstring('<x xmlns:a="%s"><a:schemeClr val="tx1"/></x>' % A[1:-1]), c) or BLACK
        c["dclr"] = tx if abs(_lum(tx) - _lum(bg)) > .3 else (WHITE if _lum(bg) < .5 else BLACK)
        deco, shapes = [], []
        for part, rt, on in ((mp, mas, root.get("showMasterSp") != "0" and lay.get("showMasterSp") != "0"),
                             (lp, lay, root.get("showMasterSp") != "0")):
            tree = rt.find(".//" + P + "spTree")
            if part and tree is not None and on:
                c["rels"] = readers._rels(z, part)
                _walk(tree, (0, 0, 1, 1), c, deco, True)
        c["rels"] = readers._rels(z, name)
        tree = root.find(".//" + P + "spTree")
        if tree is not None:
            _walk(tree, (0, 0, 1, 1), c, shapes, False)
        deck["slides"].append(dict(name=name, bg=bg, deco=deco, shapes=shapes, nparas=len(idx), dirty=False))
    z.close()
    return deck


def set_text(slide, shape, text):
    lines, base, new = text.split("\n"), shape["orig"], []
    for i, ln in enumerate(lines):
        src = base[min(i, len(base) - 1)]
        new.append(dict(idx=src["idx"] if i < len(base) else None, runs=[(ln,) + tuple(src["runs"][0][1:])],
                        align=src["align"], bullet=src["bullet"]))
    shape["paras"], shape["lines"], slide["dirty"] = new, lines, True


def _set_text(raw, text, pf):
    t = escape(text)
    runs = list(re.finditer(r"<%s:r[\s>].*?</%s:r>" % (pf, pf), raw, re.S))
    if not runs:
        run = "<%s:r><%s:t>%s</%s:t></%s:r>" % (pf, pf, t, pf, pf)
        if raw.endswith("/>"):
            return raw[:-2] + ">" + run + "</%s:p>" % pf
        i = raw.find("<%s:endParaRPr" % pf)
        i = i if i >= 0 else raw.rfind("</%s:p>" % pf)
        return raw[:i] + run + raw[i:]
    out = raw
    for m in reversed(runs[1:]):
        out = out[:m.start()] + out[m.end():]
    f = runs[0]
    first = f.group(0)
    if re.search(r"<%s:t\s*/>" % pf, first):
        new = re.sub(r"<%s:t\s*/>" % pf, "<%s:t>%s</%s:t>" % (pf, t, pf), first, 1)
    else:
        new = re.sub(r"(<%s:t(?:\s[^>]*)?>).*?(</%s:t>)" % (pf, pf), lambda m: m.group(1) + t + m.group(2), first, 1, re.S)
    out = out[:f.start()] + new + out[f.end():]
    return re.sub(r"<%s:br(?:\s[^>]*)?/>|<%s:br(?:\s[^>]*)?>.*?</%s:br>" % (pf, pf, pf), "", out, flags=re.S)


def save(deck, src, out):
    mods = {}
    with zipfile.ZipFile(src) as zin:
        for s in deck["slides"]:
            if not s["dirty"]:
                continue
            raw = zin.read(s["name"]).decode("utf-8")
            pf = re.search(r'xmlns:(\w+)="http://schemas.openxmlformats.org/drawingml/2006/main"', raw).group(1)
            ms = list(re.finditer(r"<%s:p(?:\s[^>]*)?/>|<%s:p(?:\s[^>]*)?>.*?</%s:p>" % (pf, pf, pf), raw, re.S))
            if len(ms) != s["nparas"]:
                raise ValueError("Slide structure not supported for saving")
            rep = {}
            for sh in s["shapes"]:
                if sh["lines"] is None:
                    continue
                oi, ot, ln = [p["idx"] for p in sh["orig"]], sh["orig_text"], sh["lines"]
                for k, pi in enumerate(oi):
                    if k < len(ln):
                        if ln[k] != ot[k]:
                            rep[pi] = _set_text(ms[pi].group(0), ln[k], pf)
                    else:
                        rep[pi] = ""
                for j in range(len(oi), len(ln)):
                    last = oi[-1]
                    rep[last] = rep.get(last, ms[last].group(0)) + _set_text(ms[last].group(0), ln[j], pf)
            for pi in sorted(rep, reverse=True):
                m = ms[pi]
                raw = raw[:m.start()] + rep[pi] + raw[m.end():]
            mods[s["name"]] = raw.encode("utf-8")
        with zipfile.ZipFile(out, "w") as zout:
            for it in zin.infolist():
                zout.writestr(it, mods.get(it.filename, zin.read(it.filename)))
