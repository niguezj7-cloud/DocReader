"""Kivy widgets for non-text content: pictures, tables and charts."""
import math

from kivy.core.image import Image as CoreImage
from kivy.core.text import Label as CoreLabel
from kivy.graphics import Color, Ellipse, Line, Rectangle
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import ListProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.widget import Widget

import readers
import theme
from kivy.factory import Factory
from kivy.graphics import RoundedRectangle

Builder.load_string("""
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp
#:import T theme

<FlatBtn@Button>:
    background_normal: ''
    background_down: ''
    background_disabled_normal: ''
    background_color: 0, 0, 0, 0
    color: T.TEXT
    bold: True
    font_size: sp(13)
    canvas.before:
        Color:
            rgba: T.SURFACE_HI if self.state == 'down' else T.SURFACE2
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(12)]

<Cell>:
    text_size: self.width - dp(8), None
    halign: 'left'
    valign: 'middle'
    font_size: sp(app.font_sp * 0.85)
    color: T.TEXT
    padding: dp(4), dp(2)
    canvas.before:
        Color:
            rgba: self.bg
        Rectangle:
            pos: self.pos
            size: self.size
        Color:
            rgba: T.BORDER
        Line:
            rectangle: self.x, self.y, self.width, self.height
            width: 0.8
""")

CARD = theme.SURFACE
PALETTE = [(.30, .62, .95), (.95, .55, .25), (.35, .80, .50), (.90, .35, .45),
           (.65, .50, .90), (.95, .80, .30), (.30, .80, .85), (.70, .70, .70)]


# ------------------------------------------------------------------ pictures
class PictureBlock(Widget):
    """Draws a texture at the widget width (not above its native size when native_cap).
    Also used as a page placeholder for PDFs (texture loaded/evicted on demand)."""

    def __init__(self, source=None, aspect=1.0, native_cap=True, on_tap=None, **kw):
        super().__init__(size_hint_y=None, height=dp(100), **kw)
        self.texture = None
        self.aspect = aspect
        self.native_cap = native_cap
        self.on_tap = on_tap
        self.bind(width=self._relayout, pos=self._draw, size=self._draw)
        if source:
            self.set_source(source)
        else:
            self._relayout()

    def set_source(self, path):
        try:
            self.texture = CoreImage(path, nocache=True).texture
        except Exception:
            self.texture = None
        if self.texture:
            self.aspect = self.texture.height / float(self.texture.width)
        self._relayout()
        self._draw()

    def clear_texture(self):
        self.texture = None
        self._draw()

    def _relayout(self, *a):
        dw = self.width
        if self.native_cap and self.texture:
            dw = min(self.width, self.texture.width)
        h = dw * self.aspect + dp(8)
        if abs(self.height - h) > 0.5:
            self.height = h

    def _draw(self, *a):
        self.canvas.clear()
        if self.width <= 1:
            return
        dw = self.width
        if self.native_cap and self.texture:
            dw = min(self.width, self.texture.width)
        dh = dw * self.aspect
        pos = (self.x + (self.width - dw) / 2.0, self.y + dp(4))
        with self.canvas:
            if self.texture:
                Color(1, 1, 1, 1)
                Rectangle(texture=self.texture, pos=pos, size=(dw, dh))
            else:
                Color(.95, .95, .95, 1)
                Rectangle(pos=pos, size=(dw, dh))

    def on_touch_down(self, touch):
        if self.on_tap and self.texture is not None and self.collide_point(*touch.pos):
            self.on_tap(self)
            return True
        return super().on_touch_down(touch)


class FitPicture(Widget):
    """Texture scaled to fit (contain) inside the widget; used inside a Scatter for zooming."""

    def __init__(self, texture, **kw):
        super().__init__(**kw)
        self.texture = texture
        self.bind(pos=self._draw, size=self._draw)
        self._draw()

    def _draw(self, *a):
        self.canvas.clear()
        t = self.texture
        if not t or self.width <= 0 or self.height <= 0:
            return
        s = min(self.width / float(t.width), self.height / float(t.height))
        w, h = t.width * s, t.height * s
        with self.canvas:
            Color(1, 1, 1, 1)
            Rectangle(texture=t, pos=(self.x + (self.width - w) / 2.0,
                                      self.y + (self.height - h) / 2.0), size=(w, h))


# -------------------------------------------------------------------- tables
class Cell(Label):
    bg = ListProperty([.16, .18, .22, 1])


class TableRow(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="horizontal", size_hint_y=None, height=dp(30), **kw)

    def add_cell(self, cell):
        cell.bind(texture_size=self._upd)
        self.add_widget(cell)

    def _upd(self, *a):
        h = max([c.texture_size[1] for c in self.children] + [0]) + dp(12)
        self.height = max(h, dp(30))


class TableBlock(BoxLayout):
    """Table with proportional column widths and wrapped cells; row 0 is styled as header."""

    def __init__(self, rows, **kw):
        super().__init__(orientation="vertical", size_hint_y=None, **kw)
        self.bind(minimum_height=self.setter("height"))
        rows = [r for r in rows if r]
        if not rows:
            return
        ncols = max(len(r) for r in rows)
        weights = []
        for ci in range(ncols):
            longest = 1
            for r in rows:
                if ci < len(r):
                    txt = r[ci]
                    line = max((len(x) for x in txt.split("\n")), default=0)
                    word = max((len(w) for w in txt.split()), default=0)
                    longest = max(longest, min(line, 30), min(word, 20))
            weights.append(longest + 3)
        total = float(sum(weights))
        for ri, row in enumerate(rows):
            tr = TableRow()
            for ci in range(ncols):
                txt = row[ci] if ci < len(row) else ""
                if len(txt) > 400:
                    txt = txt[:400] + "..."
                if ri == 0:
                    bg = list(theme.ACCENT_DIM)
                else:
                    bg = list(theme.SURFACE2) if ri % 2 else list(theme.SURFACE)
                tr.add_cell(Cell(text=txt, bold=(ri == 0), bg=bg,
                                 size_hint_x=weights[ci] / total))
            self.add_widget(tr)


# -------------------------------------------------------------------- charts
def _short_num(v):
    a = abs(v)
    for div, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= div:
            return ("%.1f" % (v / div)).rstrip("0").rstrip(".") + suffix
    return readers.fmt_num(v)


def _nice_axis(vmin, vmax, n=5):
    if vmax <= vmin:
        vmax = vmin + 1.0
    raw = (vmax - vmin) / float(n)
    mag = 10 ** math.floor(math.log10(raw))
    step = mag * 10
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    lo = math.floor(vmin / step + 1e-9) * step
    hi = math.ceil(vmax / step - 1e-9) * step
    ticks, t = [], lo
    while t <= hi + step * 1e-6 and len(ticks) < 50:
        ticks.append(round(t, 10))
        t += step
    return lo, hi, ticks


class ChartWidget(Widget):
    """Draws bar / stacked / line / area(as line) / scatter / pie / doughnut from parse_chart data."""

    def __init__(self, data, **kw):
        super().__init__(size_hint_y=None, height=dp(320), **kw)
        self.data = data
        self.bind(pos=self._redraw, size=self._redraw)

    # --- helpers
    def _tex(self, text, size=11, color=(.86, .88, .92, 1), bold=False):
        lb = CoreLabel(text=str(text), font_size=sp(size), color=color, bold=bold)
        lb.refresh()
        return lb.texture

    def _fit(self, text, size, maxw, bold=False):
        text = str(text)
        tex = self._tex(text, size, bold=bold)
        while tex.width > maxw and len(text) > 4:
            text = text[:max(3, int(len(text) * maxw / float(tex.width)) - 2)] + "..."
            tex = self._tex(text, size, bold=bold)
        return tex

    def _color(self, i):
        return PALETTE[i % len(PALETTE)] + (1,)

    def _blit(self, tex, x, y):
        Color(1, 1, 1, 1)
        Rectangle(texture=tex, size=tex.size, pos=(x, y))

    def _msg(self, text):
        t = self._tex(text, 12)
        self._blit(t, self.center_x - t.width / 2.0, self.center_y - t.height / 2.0)

    # --- legend
    def _legend_items(self):
        d = self.data
        if d["type"] in ("pie", "doughnut"):
            if not d["series"]:
                return []
            vals = [max(v or 0, 0) for v in d["series"][0]["values"]]
            total = sum(vals) or 1.0
            cats = d["categories"]
            return [(self._color(i), "%s (%d%%)" % (cats[i] if i < len(cats) else i + 1,
                                                      round(100 * v / total)))
                    for i, v in enumerate(vals) if v > 0]
        if len(d["series"]) > 1:
            return [(self._color(i), s["name"]) for i, s in enumerate(d["series"])]
        return []

    def _draw_legend(self, items, x0, width, y_bottom):
        tex = [(c, self._fit(t, 11, width - dp(24))) for c, t in items]
        rows, cur = [[]], 0
        for c, t in tex:
            w = dp(14) + t.width + dp(12)
            if cur + w > width and rows[-1]:
                rows.append([])
                cur = 0
            rows[-1].append((c, t, w))
            cur += w
        rh = dp(18)
        total_h = rh * len(rows)
        for ri, row in enumerate(rows):
            y = y_bottom + total_h - (ri + 1) * rh
            x = x0
            for c, t, w in row:
                Color(*c)
                Rectangle(pos=(x, y + dp(4)), size=(dp(10), dp(10)))
                self._blit(t, x + dp(14), y + (rh - t.height) / 2.0)
                x += w
        return total_h

    # --- main drawing
    def _redraw(self, *a):
        self.canvas.clear()
        if self.width < dp(60):
            return
        d = self.data
        with self.canvas:
            Color(*CARD)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
            x0, x1 = self.x + dp(8), self.right - dp(8)
            top, bottom = self.top - dp(8), self.y + dp(8)
            if d.get("title"):
                t = self._fit(d["title"], 13, x1 - x0, bold=True)
                self._blit(t, self.center_x - t.width / 2.0, top - t.height)
                top -= t.height + dp(8)
            legend = self._legend_items()
            if legend:
                bottom += self._draw_legend(legend, x0, x1 - x0, bottom) + dp(6)
            if not d["series"]:
                self._msg("No data")
            elif d["type"] in ("pie", "doughnut"):
                self._pie(x0, bottom, x1, top)
            else:
                self._cartesian(x0, bottom, x1, top)

    def _pie(self, x0, y0, x1, y1):
        d = self.data
        vals = [max(v or 0, 0) for v in d["series"][0]["values"]]
        total = float(sum(vals))
        r = min(x1 - x0, y1 - y0) / 2.0 - dp(4)
        if total <= 0 or r < dp(20):
            return self._msg("No data")
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        a = 0.0
        labels = []
        for i, v in enumerate(vals):
            if v <= 0:
                continue
            sweep = v / total * 360.0
            Color(*self._color(i))
            Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r), angle_start=a, angle_end=a + sweep)
            if v / total >= 0.06:
                labels.append((a + sweep / 2.0, round(100 * v / total)))
            a += sweep
        ring = d["type"] == "doughnut"
        if ring:
            Color(*CARD)
            Ellipse(pos=(cx - r * .5, cy - r * .5), size=(r, r))
        rr = r * (0.75 if ring else 0.62)
        for ang, pct in labels:
            t = self._tex("%d%%" % pct, 10, color=(1, 1, 1, 1), bold=True)
            m = math.radians(ang)
            self._blit(t, cx + rr * math.sin(m) - t.width / 2.0, cy + rr * math.cos(m) - t.height / 2.0)

    def _cartesian(self, x0, y0, x1, y1):
        d = self.data
        series = d["series"]
        cats = d["categories"]
        scatter = d["type"] == "scatter"
        horizontal = bool(d.get("horizontal")) and d["type"] == "bar"
        n = max([len(cats)] + [len(s["values"]) for s in series] + [0])
        if n == 0:
            return self._msg("No data")
        bars = [s for s in series if s["kind"] == "bar"]
        lines = [s for s in series if s["kind"] in ("line", "area")]
        pts = [s for s in series if s["kind"] == "scatter"]
        stacked = bool(d.get("stacked")) and bool(bars)
        percent = bool(d.get("percent")) and stacked
        if not (bars or lines or pts):
            return self._msg("Chart type not drawn (see data)")

        # adjusted bar values (percent-stacked are normalised per category)
        adj = {}
        for s in bars:
            adj[id(s)] = list(s["values"])
        if percent:
            for i in range(n):
                tot = sum(abs(s["values"][i] or 0) for s in bars if i < len(s["values"])) or 1.0
                for s in bars:
                    if i < len(s["values"]) and s["values"][i] is not None:
                        adj[id(s)][i] = s["values"][i] / tot * 100.0

        vals = []
        if bars:
            vals.append(0)
            if stacked:
                for i in range(n):
                    col = [adj[id(s)][i] or 0 for s in bars if i < len(adj[id(s)])]
                    vals += [sum(v for v in col if v > 0), sum(v for v in col if v < 0)]
            else:
                vals += [v for s in bars for v in adj[id(s)] if v is not None]
        vals += [v for s in lines + pts for v in s["values"] if v is not None]
        if not vals:
            return self._msg("No data")
        lo, hi, ticks = _nice_axis(min(vals), max(vals))
        if hi == lo:
            hi = lo + 1

        # x axis for scatter
        xs_all, xlo, xhi, xticks = [], 0, 1, []
        if scatter:
            for s in pts:
                xs = s.get("x") or []
                xs_all += [xs[i] if i < len(xs) and xs[i] is not None else i + 1
                           for i in range(len(s["values"]))]
            if not xs_all:
                return self._msg("No data")
            xlo, xhi, xticks = _nice_axis(min(xs_all), max(xs_all))
            if xhi == xlo:
                xhi = xlo + 1

        tick_tex = [(t, self._tex(_short_num(t), 10)) for t in ticks]
        tick_h = max(t.height for _, t in tick_tex)
        if horizontal:
            cat_tex = [self._fit(cats[i] if i < len(cats) else i + 1, 10, dp(90)) for i in range(n)]
            left = max(t.width for t in cat_tex) + dp(8)
            bottom_m = tick_h + dp(8)
        else:
            left = max(t.width for _, t in tick_tex) + dp(8)
            bottom_m = tick_h + dp(8)
        px0, px1 = x0 + left, x1 - dp(8)
        py0, py1 = y0 + bottom_m, y1 - dp(6)
        if px1 - px0 < dp(40) or py1 - py0 < dp(40):
            return self._msg("Too small to draw")

        def vpos(v):
            f = (v - lo) / float(hi - lo)
            return (px0 + f * (px1 - px0)) if horizontal else (py0 + f * (py1 - py0))

        def cpos(i):
            if horizontal:
                return py0 + (i + .5) * (py1 - py0) / n
            return px0 + (i + .5) * (px1 - px0) / n

        # gridlines + value axis labels
        for t, tex in tick_tex:
            p = vpos(t)
            Color(1, 1, 1, .5 if abs(t) < 1e-12 else .12)
            if horizontal:
                Line(points=[p, py0, p, py1], width=1)
                self._blit(tex, p - tex.width / 2.0, py0 - dp(4) - tex.height)
            else:
                Line(points=[px0, p, px1, p], width=1)
                self._blit(tex, px0 - dp(4) - tex.width, p - tex.height / 2.0)

        # category / x labels
        if scatter:
            for t in xticks:
                tex = self._tex(_short_num(t), 10)
                fx = px0 + (t - xlo) / float(xhi - xlo) * (px1 - px0)
                self._blit(tex, fx - tex.width / 2.0, py0 - dp(4) - tex.height)
        elif horizontal:
            step = max(1, int(math.ceil(n / max(1.0, (py1 - py0) / dp(16)))))
            for i in range(0, n, step):
                tex = cat_tex[i]
                self._blit(tex, px0 - dp(4) - tex.width, cpos(i) - tex.height / 2.0)
        else:
            slot = (px1 - px0) / n
            step = max(1, int(math.ceil(n / max(1.0, (px1 - px0) / dp(48)))))
            for i in range(0, n, step):
                tex = self._fit(cats[i] if i < len(cats) else i + 1, 10, slot * step)
                self._blit(tex, cpos(i) - tex.width / 2.0, py0 - dp(4) - tex.height)

        # bars
        if bars:
            slot = ((py1 - py0) if horizontal else (px1 - px0)) / n
            pos_acc, neg_acc = [0.0] * n, [0.0] * n
            for bi, s in enumerate(bars):
                Color(*self._color(series.index(s)))
                for i, v in enumerate(adj[id(s)]):
                    if v is None or i >= n:
                        continue
                    if stacked:
                        if v >= 0:
                            v0, v1 = pos_acc[i], pos_acc[i] + v
                            pos_acc[i] = v1
                        else:
                            v0, v1 = neg_acc[i], neg_acc[i] + v
                            neg_acc[i] = v1
                        cc, cw = cpos(i), slot * .6
                    else:
                        v0, v1 = 0, v
                        cw = slot * .8 / len(bars)
                        cc = cpos(i) - slot * .4 + cw * (bi + .5)
                    a, b = sorted((vpos(v0), vpos(v1)))
                    if horizontal:
                        Rectangle(pos=(a, cc - cw / 2.0), size=(max(b - a, 1), cw))
                    else:
                        Rectangle(pos=(cc - cw / 2.0, a), size=(cw, max(b - a, 1)))

        # lines (also used for area series)
        if not horizontal:
            for s in lines:
                col = self._color(series.index(s))
                seg = []
                segs = []
                for i, v in enumerate(s["values"]):
                    if v is None:
                        if seg:
                            segs.append(seg)
                        seg = []
                    else:
                        seg.append((cpos(i), vpos(v)))
                if seg:
                    segs.append(seg)
                Color(*col)
                for sg in segs:
                    if len(sg) > 1:
                        Line(points=[c for p in sg for c in p], width=dp(1.5))
                    if n <= 40:
                        for px, py in sg:
                            Ellipse(pos=(px - dp(3), py - dp(3)), size=(dp(6), dp(6)))

        # scatter points
        for s in pts:
            Color(*self._color(series.index(s)))
            xs = s.get("x") or []
            for i, v in enumerate(s["values"]):
                if v is None:
                    continue
                xv = xs[i] if i < len(xs) and xs[i] is not None else i + 1
                fx = px0 + (xv - xlo) / float(xhi - xlo) * (px1 - px0)
                fy = vpos(v)
                Ellipse(pos=(fx - dp(3.5), fy - dp(3.5)), size=(dp(7), dp(7)))


class ChartBlock(BoxLayout):
    """A chart with a button to flip between the drawing and its data table."""

    def __init__(self, data, **kw):
        super().__init__(orientation="vertical", size_hint_y=None, spacing=dp(4), **kw)
        self.bind(minimum_height=self.setter("height"))
        self.data = data
        self.holder = BoxLayout(orientation="vertical", size_hint_y=None)
        self.holder.bind(minimum_height=self.holder.setter("height"))
        self.add_widget(self.holder)
        drawable = data["type"] in ("bar", "line", "area", "pie", "doughnut", "scatter") \
            and bool(data["series"])
        self.showing_chart = drawable
        self.btn = None
        if drawable:
            self.btn = Factory.FlatBtn(text="Show data table", size_hint_y=None, height=dp(38),
                                       font_size=sp(12))
            self.btn.bind(on_release=self.toggle)
            self.add_widget(self.btn)
        self._render()

    def toggle(self, *a):
        self.showing_chart = not self.showing_chart
        self._render()

    def _render(self):
        self.holder.clear_widgets()
        if self.showing_chart:
            self.holder.add_widget(ChartWidget(self.data))
            if self.btn:
                self.btn.text = "Show data table"
        else:
            if self.data.get("title"):
                lb = Label(text=self.data["title"], bold=True, size_hint_y=None, height=dp(28))
                self.holder.add_widget(lb)
            self.holder.add_widget(TableBlock(readers.chart_rows(self.data)))
            if self.btn:
                self.btn.text = "Show chart"
