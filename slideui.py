"""Kivy widgets: slide preview (real geometry), filmstrip thumbnails, tap-to-edit text."""
from kivy.clock import Clock
from kivy.graphics import Color, Line, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, NumericProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.utils import escape_markup

import theme


def _hex(c):
    return "%02x%02x%02x" % tuple(int(max(0, min(1, v)) * 255) for v in c[:3])


class PicW(Image):
    def __init__(self, s, **kw):
        super().__init__(source=s["src"] or "", fit_mode="fill", **kw)
        if s["fill"]:
            with self.canvas.before:
                Color(*s["fill"])
                self._r = Rectangle(pos=self.pos, size=self.size)
            self.bind(pos=lambda *a: setattr(self._r, "pos", self.pos),
                      size=lambda *a: setattr(self._r, "size", self.size))

    def refresh(self, scale):
        pass


class TextW(Label):
    def __init__(self, s, view, **kw):
        a = s["paras"][0]["align"] if s["paras"] else "left"
        super().__init__(markup=True, halign=a, valign={"ctr": "middle", "b": "bottom"}.get(s["anchor"], "top"), **kw)
        self.s, self.view, self.scale = s, view, 1.
        if s["fill"]:
            with self.canvas.before:
                Color(*s["fill"])
                self._r = Rectangle(pos=self.pos, size=self.size)
        if s["border"]:
            with self.canvas.before:
                Color(0, 0, 0, .25)
                self._b = Line(rectangle=(0, 0, 1, 1), width=1)
        if view.on_edit and s["editable"]:
            with self.canvas.after:
                Color(*theme.ACCENT[:3], .28)
                self._o = Line(rectangle=(0, 0, 1, 1), width=dp(.8))
        self._trig = Clock.create_trigger(self._fit, -1)
        self.bind(pos=self._sync, size=self._sync)

    def _sync(self, *a):
        if self.s["fill"]:
            self._r.pos, self._r.size = self.pos, self.size
        for n in ("_b", "_o"):
            if hasattr(self, n):
                getattr(self, n).rectangle = (*self.pos, *self.size)
        self._trig()

    def refresh(self, scale):
        self.scale = scale
        self._trig()

    def _fit(self, *a):
        """Shrink text until it fits the box (like PowerPoint's autofit)."""
        if self.width < 2 or self.height < 2:
            return
        f = 1.
        if self.s["paras"]:
            self.text_size = (self.width, None)
            for _ in range(6):
                self._render(f)
                self.texture_update()
                h = self.texture_size[1]
                if h <= self.height + 1 or f <= .35:
                    break
                f = max(.35, f * max(.5, min(.97, (self.height / h) ** .5 * .98)))
        self.text_size = self.size

    def _render(self, f):
        scale = self.scale * f
        l, t, r, b = [v / 12700. * self.scale for v in self.s["pad"]]
        self.padding = [l, t, r, b]
        lines = []
        for p in self.s["paras"]:
            parts = [p["bullet"]] if p["bullet"] else []
            runs = ""
            for txt, size, bold, ital, col in p["runs"]:
                m = "[size=%d][color=%s]%s[/color][/size]" % (max(int(size * scale), 4), _hex(col), escape_markup(txt))
                if bold:
                    m = "[b]%s[/b]" % m
                if ital:
                    m = "[i]%s[/i]" % m
                runs += m
            lines.append("".join(parts) + runs)
        self.text = "\n".join(lines)

    def on_touch_down(self, touch):
        if self.view.on_edit and self.s["editable"] and self.collide_point(*touch.pos):
            touch.grab(self)
            return True
        return False

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            if abs(touch.x - touch.ox) < dp(12) and abs(touch.y - touch.oy) < dp(12):
                Clock.schedule_once(lambda dt: self.view.on_edit(self.s))
            return True
        return False


class SlideView(FloatLayout):
    def __init__(self, deck, slide, on_edit=None, **kw):
        super().__init__(**kw)
        self.W, self.H, self.on_edit = deck["w"], deck["h"], on_edit
        with self.canvas.before:
            Color(*slide["bg"])
            self._bg = Rectangle(pos=self.pos, size=self.size)
        for s in slide["deco"] + slide["shapes"]:
            w = PicW(s) if s["kind"] == "pic" else TextW(s, self)
            w.size_hint = (max(s["w"], 1) / self.W, max(s["h"], 1) / self.H)
            w.pos_hint = {"x": s["x"] / self.W, "top": 1 - s["y"] / self.H}
            self.add_widget(w)
        self.bind(pos=self._sync, size=self._sync)

    def _sync(self, *a):
        self._bg.pos, self._bg.size = self.pos, self.size
        sc = self.width / (self.W / 12700.)
        for c in self.children:
            c.refresh(sc)


class SlidePreview(AnchorLayout):
    ratio = NumericProperty(16 / 9.)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.view, self.on_swipe = None, None
        self.bind(size=self._fit, ratio=self._fit)

    def clear(self):
        self.clear_widgets()
        self.view = None

    def show(self, deck, slide, on_edit):
        self.clear()
        self.view = SlideView(deck, slide, on_edit, size_hint=(None, None))
        self._fit()
        self.add_widget(self.view)

    def _fit(self, *a):
        if self.view:
            w = max(self.width - dp(16), 1)
            self.view.size = (w, w / self.ratio)

    def on_touch_down(self, touch):
        touch.ud["sw"] = self.collide_point(*touch.pos)
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        r = super().on_touch_up(touch)
        if touch.ud.get("sw") and self.on_swipe and abs(touch.x - touch.ox) > dp(70) \
                and abs(touch.y - touch.oy) < dp(60):
            d = -1 if touch.x > touch.ox else 1
            Clock.schedule_once(lambda dt: self.on_swipe(d))
            touch.ud["sw"] = False
        return r


class Thumb(ButtonBehavior, FloatLayout):
    selected = BooleanProperty(False)

    def __init__(self, index, ratio, on_pick, **kw):
        h = dp(76)
        super().__init__(size_hint=(None, None), size=(h * ratio, h), **kw)
        self.index, self._pick = index, on_pick
        with self.canvas.before:
            Color(*theme.SURFACE2)
            self._r = Rectangle(pos=self.pos, size=self.size)
        with self.canvas.after:
            self._c = Color(*theme.BORDER)
            self._l = Line(rectangle=(0, 0, 1, 1), width=dp(1.5))
        self.bind(pos=self._sync, size=self._sync, selected=self._sync)
        self.add_widget(self._num())

    def _num(self):
        return Label(text=str(self.index + 1), font_size=sp(10), color=theme.MUTED, size_hint=(None, None),
                     size=(dp(20), dp(14)), pos_hint={"x": .03, "y": .03})

    def _sync(self, *a):
        self._r.pos, self._r.size = self.pos, self.size
        self._l.rectangle = (*self.pos, *self.size)
        self._c.rgba = theme.ACCENT if self.selected else theme.BORDER

    def fill(self, deck, slide):
        self.clear_widgets()
        self.add_widget(SlideView(deck, slide, None))
        self.add_widget(self._num())

    def on_release(self):
        self._pick(self.index)


class OutlineRow(ButtonBehavior, Label):
    """Full, readable text of one shape; tap to edit."""

    def __init__(self, text, **kw):
        super().__init__(text=text, color=theme.TEXT, font_size=sp(14), halign="left", valign="middle",
                         size_hint_y=None, padding=(dp(14), dp(10)), **kw)
        with self.canvas.before:
            self._c = Color(*theme.SURFACE)
            self._r = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
        self.bind(pos=self._s, size=self._s, state=self._s, width=lambda *a: setattr(self, "text_size", (self.width, None)),
                  texture_size=lambda *a: setattr(self, "height", self.texture_size[1] + dp(4)))

    def _s(self, *a):
        self._r.pos, self._r.size = self.pos, self.size
        self._c.rgba = theme.SURFACE_HI if self.state == "down" else theme.SURFACE
