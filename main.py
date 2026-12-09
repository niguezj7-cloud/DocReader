import os
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor

from kivy.app import App
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window
from kivy.factory import Factory
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.scatter import Scatter
from kivy.utils import escape_markup, platform

import blocks
import readers
import theme
import slides
import slideui

KV = """
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp
#:import NoTransition kivy.uix.screenmanager.NoTransition
#:import T theme

<FileRow>:
    orientation: 'horizontal'
    size_hint_y: None
    height: dp(80)
    padding: dp(28), dp(12)
    spacing: dp(14)
    canvas.before:
        Color:
            rgba: T.SURFACE_HI if self.state == 'down' else T.SURFACE
        RoundedRectangle:
            pos: self.x + dp(14), self.y + dp(4)
            size: self.width - dp(28), self.height - dp(8)
            radius: [dp(16)]
    on_release: app.open_file(self.path)
    Label:
        text: root.ext
        bold: True
        font_size: sp(11)
        color: root.badge
        size_hint: None, None
        size: dp(46), dp(46)
        pos_hint: {'center_y': .5}
        canvas.before:
            Color:
                rgba: root.badge[0], root.badge[1], root.badge[2], .16
            RoundedRectangle:
                pos: self.pos
                size: self.size
                radius: [dp(12)]
    BoxLayout:
        orientation: 'vertical'
        spacing: dp(2)
        Label:
            text: root.name
            bold: True
            font_size: sp(15)
            color: T.TEXT
            text_size: self.size
            halign: 'left'
            valign: 'bottom'
            shorten: True
            shorten_from: 'right'
        Label:
            text: root.meta
            font_size: sp(12)
            color: T.MUTED
            text_size: self.size
            halign: 'left'
            valign: 'top'
            shorten: True
            shorten_from: 'right'
    Label:
        text: '\u203a'
        font_size: sp(24)
        color: T.MUTED
        size_hint_x: None
        width: dp(14)

<ChunkLabel@Label>:
    size_hint_y: None
    height: self.texture_size[1]
    text_size: self.width, None
    halign: 'left'
    valign: 'top'
    font_size: sp(app.font_sp)
    line_height: 1.3
    color: T.TEXT

<HeadingLabel@ChunkLabel>:
    bold: True
    font_size: sp(app.font_sp * 1.3)
    color: T.ACCENT_SOFT

<BarBtn@FlatBtn>:
    size_hint: None, None
    size: dp(46), dp(42)
    pos_hint: {'center_y': .5}

ScreenManager:
    transition: NoTransition()
    Screen:
        name: 'list'
        BoxLayout:
            orientation: 'vertical'
            padding: 0, app.inset_top, 0, app.inset_bottom
            Label:
                text: 'Documents'
                bold: True
                font_size: sp(28)
                color: T.TEXT
                size_hint_y: None
                height: dp(60)
                padding_x: dp(22)
                text_size: self.size
                halign: 'left'
                valign: 'bottom'
            Label:
                id: status
                size_hint_y: None
                height: dp(24)
                font_size: sp(12)
                color: T.MUTED
                padding_x: dp(22)
                text_size: self.size
                halign: 'left'
                valign: 'middle'
            BoxLayout:
                size_hint_y: None
                height: dp(64)
                padding: dp(16), dp(8)
                spacing: dp(10)
                BoxLayout:
                    canvas.before:
                        Color:
                            rgba: T.SURFACE
                        RoundedRectangle:
                            pos: self.pos
                            size: self.size
                            radius: [dp(16)]
                    TextInput:
                        id: search
                        hint_text: 'Search documents'
                        multiline: False
                        background_normal: ''
                        background_active: ''
                        background_color: 0, 0, 0, 0
                        foreground_color: T.TEXT
                        hint_text_color: T.MUTED
                        cursor_color: T.ACCENT
                        selection_color: .42, .52, 1, .35
                        font_size: sp(15)
                        padding: dp(16), max((self.height - self.line_height) / 2, 0)
                        on_text: app.apply_filter(self.text)
                FlatBtn:
                    text: 'Rescan'
                    size_hint_x: None
                    width: dp(80)
                    on_release: app.scan()
            FloatLayout:
                RecycleView:
                    id: rv
                    viewclass: 'FileRow'
                    bar_width: dp(3)
                    bar_color: .42, .52, 1, .6
                    bar_inactive_color: .42, .52, 1, .2
                    RecycleBoxLayout:
                        default_size: None, dp(80)
                        default_size_hint: 1, None
                        size_hint_y: None
                        height: self.minimum_height
                        orientation: 'vertical'
                        padding: 0, dp(4), 0, dp(16)
                Label:
                    text: 'No documents to show\\nAllow file access, then tap Rescan'
                    halign: 'center'
                    color: T.MUTED
                    font_size: sp(14)
                    opacity: 1 if len(rv.data) == 0 else 0
                    pos_hint: {'center_x': .5, 'center_y': .5}
    Screen:
        name: 'reader'
        BoxLayout:
            orientation: 'vertical'
            padding: 0, app.inset_top, 0, app.inset_bottom
            BoxLayout:
                size_hint_y: None
                height: dp(60)
                padding: dp(10), dp(9)
                spacing: dp(8)
                BarBtn:
                    text: '\u2039'
                    font_size: sp(26)
                    on_release: app.back()
                Label:
                    id: title
                    bold: True
                    font_size: sp(16)
                    color: T.TEXT
                    shorten: True
                    shorten_from: 'right'
                    text_size: self.width - dp(8), self.height
                    halign: 'left'
                    valign: 'middle'
                BarBtn:
                    id: mode_btn
                    text: ''
                    size_hint: None, None
                    width: 0
                    opacity: 1 if self.width > 0 else 0
                    disabled: self.width <= 0
                    on_release: app.toggle_pdf_mode()
                BarBtn:
                    text: 'A-'
                    on_release: app.zoom(-2)
                BarBtn:
                    text: 'A+'
                    on_release: app.zoom(2)
            Widget:
                size_hint_y: None
                height: dp(2)
                canvas:
                    Color:
                        rgba: T.SURFACE2
                    Rectangle:
                        pos: self.pos
                        size: self.size
                    Color:
                        rgba: T.ACCENT
                    Rectangle:
                        pos: self.pos
                        size: self.width * app.progress, self.height
            ScrollView:
                id: scroll
                do_scroll_x: False
                bar_width: dp(4)
                bar_color: .42, .52, 1, .7
                bar_inactive_color: .42, .52, 1, .2
                scroll_type: ['bars', 'content']
                on_scroll_y: app.maybe_more()
                BoxLayout:
                    id: content
                    orientation: 'vertical'
                    size_hint_y: None
                    height: self.minimum_height
                    padding: dp(20), dp(16)
                    spacing: dp(12)
            Label:
                id: pageinfo
                size_hint_y: None
                height: dp(30)
                font_size: sp(12)
                color: T.MUTED
    Screen:
        name: 'slides'
        BoxLayout:
            orientation: 'vertical'
            padding: 0, app.inset_top, 0, app.inset_bottom
            BoxLayout:
                size_hint_y: None
                height: dp(60)
                padding: dp(10), dp(9)
                spacing: dp(8)
                BarBtn:
                    text: '\u2039'
                    font_size: sp(26)
                    on_release: app.slides_back()
                Label:
                    id: sl_title
                    bold: True
                    font_size: sp(16)
                    color: T.TEXT
                    shorten: True
                    shorten_from: 'right'
                    text_size: self.width - dp(8), self.height
                    halign: 'left'
                    valign: 'middle'
                BarBtn:
                    text: 'Text'
                    width: dp(58)
                    on_release: app.open_file(app.cur_path, True)
                BarBtn:
                    text: 'Save'
                    width: dp(62)
                    disabled: not app.sl_dirty
                    disabled_color: T.MUTED
                    color: T.ACCENT_SOFT
                    on_release: app.save_slides()
            SlidePreview:
                id: sl_prev
                size_hint_y: None
                height: self.width / self.ratio + dp(16)
            ScrollView:
                bar_width: dp(3)
                bar_color: .42, .52, 1, .6
                BoxLayout:
                    id: sl_olbox
                    orientation: 'vertical'
                    size_hint_y: None
                    height: self.minimum_height
                    padding: dp(12), dp(4), dp(12), dp(8)
                    spacing: dp(8)
            Label:
                id: sl_msg
                text: 'Swipe slide to change  \u00b7  tap text below or on slide to edit'
                size_hint_y: None
                height: dp(24)
                font_size: sp(12)
                color: T.MUTED
            BoxLayout:
                size_hint_y: None
                height: dp(50)
                padding: dp(16), dp(4)
                spacing: dp(10)
                FlatBtn:
                    text: '\u2039 Prev'
                    on_release: app.show_slide(app.sl_i - 1)
                Label:
                    id: sl_count
                    color: T.TEXT
                    font_size: sp(14)
                FlatBtn:
                    text: 'Next \u203a'
                    on_release: app.show_slide(app.sl_i + 1)
            ScrollView:
                id: sl_sv
                size_hint_y: None
                height: dp(100)
                do_scroll_y: False
                bar_width: dp(3)
                bar_color: .42, .52, 1, .6
                BoxLayout:
                    id: sl_strip
                    size_hint_x: None
                    width: self.minimum_width
                    padding: dp(12), dp(12)
                    spacing: dp(10)
    Screen:
        name: 'viewer'
        BoxLayout:
            orientation: 'vertical'
            padding: 0, app.inset_top, 0, app.inset_bottom
            BoxLayout:
                size_hint_y: None
                height: dp(60)
                padding: dp(10), dp(9)
                spacing: dp(8)
                BarBtn:
                    text: '\u2039'
                    font_size: sp(26)
                    on_release: app.close_viewer()
                Label:
                    text: 'Pinch to zoom'
                    color: T.MUTED
                    font_size: sp(13)
                    text_size: self.size
                    halign: 'left'
                    valign: 'middle'
            FloatLayout:
                id: vbox
                canvas.before:
                    Color:
                        rgba: 0, 0, 0, 1
                    Rectangle:
                        pos: self.pos
                        size: self.size
"""

SKIP_DIRS = {"android", "data", "obb", "cache", "lost.dir"}


from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.textinput import TextInput


class FileRow(ButtonBehavior, BoxLayout):
    path = StringProperty("")
    name = StringProperty("")
    meta = StringProperty("")
    ext = StringProperty("")
    badge = ListProperty([.7, .6, 1, 1])


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return "%.0f %s" % (n, unit) if unit == "B" else "%.1f %s" % (n, unit)
        n /= 1024.0
    return "%.1f TB" % n


class DocReaderApp(App):
    font_sp = NumericProperty(16)
    inset_top = NumericProperty(0)      # status bar height (edge-to-edge)
    inset_bottom = NumericProperty(0)   # navigation bar height
    err_text = StringProperty("")
    sl_dirty = BooleanProperty(False)
    sl_i = NumericProperty(0)
    progress = NumericProperty(0)       # reading progress 0..1
    BATCH = 6  # content blocks added per lazy-load step

    def build(self):
        self.title = "DocReader"
        self.files = []
        self.chunks = []
        self.next_i = 0
        self._busy = False
        self.cur_path = None
        # PDF page mode state
        self.pdf = None
        self.pdf_mode = None          # None | 'pages' | 'text'
        self.pdf_zoom = 1.0
        self.slots, self.loading, self.want = [], set(), set()
        self.failed = set()
        self.gen = 0                  # bumped to invalidate in-flight background work
        self._vis_ev = None
        self.pool = ThreadPoolExecutor(max_workers=1)      # page thumbnails + PDF open
        self.pool_big = ThreadPoolExecutor(max_workers=1)  # full-screen page renders
        self.cache_dir = os.path.join(self.user_data_dir, "cache")
        shutil.rmtree(self.cache_dir, ignore_errors=True)
        os.makedirs(self.cache_dir, exist_ok=True)
        Window.clearcolor = theme.BG
        Window.bind(on_keyboard=self._on_key)
        return Builder.load_string(KV)

    def on_start(self):
        self.request_permissions()
        self.scan()
        Clock.schedule_once(self._update_insets, 0.3)

    def on_resume(self):
        self.scan()
        Clock.schedule_once(self._update_insets, 0.3)

    def _update_insets(self, dt=None, tries=0):
        """Keep content clear of the status/navigation bars (Android forces edge-to-edge)."""
        if platform != "android":
            return
        try:
            from jnius import autoclass
            act = autoclass("org.kivy.android.PythonActivity").mActivity
            wi = act.getWindow().getDecorView().getRootWindowInsets()
            if wi is None:
                if tries < 10:
                    Clock.schedule_once(lambda d: self._update_insets(tries=tries + 1), 0.3)
                return
            self.inset_top = wi.getSystemWindowInsetTop()
            self.inset_bottom = wi.getSystemWindowInsetBottom()
        except Exception as e:
            print("insets failed:", e)

    # ---------------- permissions ----------------
    def request_permissions(self):
        if platform != "android":
            return
        from android.permissions import request_permissions, Permission
        request_permissions([Permission.READ_EXTERNAL_STORAGE,
                             Permission.WRITE_EXTERNAL_STORAGE])
        try:
            from jnius import autoclass
            if autoclass("android.os.Build$VERSION").SDK_INT >= 30:
                Env = autoclass("android.os.Environment")
                if not Env.isExternalStorageManager():
                    Intent = autoclass("android.content.Intent")
                    Settings = autoclass("android.provider.Settings")
                    Uri = autoclass("android.net.Uri")
                    act = autoclass("org.kivy.android.PythonActivity").mActivity
                    i = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                               Uri.parse("package:" + act.getPackageName()))
                    act.startActivity(i)
        except Exception as e:
            print("All-files permission request failed:", e)

    # ---------------- listing ----------------
    def roots(self):
        if platform == "android":
            from android.storage import primary_external_storage_path
            return [primary_external_storage_path()]
        return [os.path.expanduser("~")]

    def scan(self):
        self.root.ids.status.text = "Scanning..."
        threading.Thread(target=self._scan, daemon=True).start()

    def _scan(self):
        found = []
        for base in self.roots():
            base_depth = base.rstrip(os.sep).count(os.sep)
            for dirpath, dirs, names in os.walk(base):
                if dirpath.count(os.sep) - base_depth >= 6:
                    dirs[:] = []
                dirs[:] = [d for d in dirs
                           if not d.startswith(".") and d.lower() not in SKIP_DIRS]
                for n in names:
                    if n.lower().endswith(readers.SUPPORTED) and not n.startswith("."):
                        p = os.path.join(dirpath, n)
                        try:
                            st = os.stat(p)
                            found.append((p, st.st_size, st.st_mtime))
                        except OSError:
                            pass
        found.sort(key=lambda f: f[2], reverse=True)  # newest first
        Clock.schedule_once(lambda dt: self._set_files(found))

    def _set_files(self, found):
        self.files = found
        self.apply_filter(self.root.ids.search.text)

    def apply_filter(self, query):
        q = (query or "").lower().strip()
        rows = []
        for p, size, _ in self.files:
            name = os.path.basename(p)
            if q and q not in name.lower():
                continue
            ext = os.path.splitext(name)[1][1:].upper()
            rows.append({
                "path": p,
                "name": name,
                "ext": ext,
                "badge": theme.badge_color(ext),
                "meta": "%s  \u00b7  %s" % (
                    human(size), os.path.basename(os.path.dirname(p))),
            })
        self.root.ids.rv.data = rows
        self.root.ids.status.text = "%d document%s" % (len(rows), "" if len(rows) == 1 else "s")

    # ---------------- reader: common ----------------
    def _reset_reader(self, name):
        ids = self.root.ids
        self.gen += 1
        self._close_pdf()
        ids.content.clear_widgets()
        self._text_layout()
        ids.title.text = name
        ids.pageinfo.text = "Loading..."
        self.progress = 0
        ids.mode_btn.width = 0
        self.chunks, self.next_i, self._busy = [], 0, False
        self.pdf_mode = None
        self.slots, self.loading, self.want = [], set(), set()
        self.failed, self.err_text = set(), ""

    def _set_mode_btn(self, text):
        self.root.ids.mode_btn.text = text
        self.root.ids.mode_btn.width = dp(72)

    def _text_layout(self):
        ids = self.root.ids
        ids.content.size_hint_x = 1
        ids.scroll.do_scroll_x = False
        ids.scroll.scroll_x = 0

    def _pages_layout(self):
        ids = self.root.ids
        ids.content.size_hint_x = None
        ids.content.width = ids.scroll.width * self.pdf_zoom
        ids.scroll.do_scroll_x = self.pdf_zoom > 1.01

    def _close_pdf(self):
        if self.pdf:
            try:
                self.pdf.close()
            except Exception:
                pass
            self.pdf = None

    def open_file(self, path, text=False):
        if path.lower().endswith(".pptx") and not text:
            return self.open_slides(path)
        self._reset_reader(os.path.basename(path))
        self.cur_path = path
        self.pdf_zoom = 1.0
        self.root.current = "reader"
        if path.lower().endswith(".pdf") and platform == "android":
            self.pool.submit(self._open_pdf, path, self.gen)
        else:
            threading.Thread(target=self._load, args=(path, self.gen), daemon=True).start()

    # ---------------- reader: text/blocks mode ----------------
    def _load(self, path, gen):
        try:
            chunks = readers.to_chunks(readers.extract(path, self.cache_dir))
        except Exception as e:
            chunks = [("text", "Could not open file:\n%s" % e)]
        Clock.schedule_once(lambda dt: self._show(chunks, gen))

    def _show(self, chunks, gen):
        if gen != self.gen:
            return
        ids = self.root.ids
        self.chunks, self.next_i, self._busy = chunks, 0, False
        ids.content.clear_widgets()
        self._add_chunks(self.BATCH * 2)
        ids.scroll.scroll_y = 1

    def _make_widget(self, kind, val):
        try:
            if kind == "heading":
                return Factory.HeadingLabel(text=val)
            if kind == "image":
                return blocks.PictureBlock(source=val, on_tap=self.show_picture)
            if kind == "table":
                return blocks.TableBlock(val)
            if kind == "chart":
                return blocks.ChartBlock(val)
        except Exception as e:
            return Factory.ChunkLabel(text="[Could not display %s: %s]" % (kind, e))
        return Factory.ChunkLabel(text=val)

    def _add_chunks(self, n):
        box = self.root.ids.content
        for _ in range(n):
            if self.next_i >= len(self.chunks):
                break
            kind, val = self.chunks[self.next_i]
            box.add_widget(self._make_widget(kind, val))
            self.next_i += 1
        self.progress = self.next_i / float(max(len(self.chunks), 1))
        self.root.ids.pageinfo.text = "%d%% loaded" % (100 * self.next_i // max(len(self.chunks), 1))

    def maybe_more(self):
        """Text mode: append the next batch near the bottom. Page mode: load visible pages."""
        if self.pdf_mode == "pages":
            self._sched_visible()
            return
        sv, box = self.root.ids.scroll, self.root.ids.content
        if self._busy or self.next_i >= len(self.chunks) or sv.scroll_y > 0.25:
            return
        self._busy = True
        dist_top = (1 - sv.scroll_y) * max(box.height - sv.height, 0)
        self._add_chunks(self.BATCH)
        Clock.schedule_once(lambda dt: self._restore(dist_top), 0.1)

    def _restore(self, dist_top):
        """Keep the reading position steady after content was appended."""
        sv, box = self.root.ids.scroll, self.root.ids.content
        extra = box.height - sv.height
        if extra > 0:
            sv.scroll_y = max(0.0, min(1.0, 1 - dist_top / extra))
        self._busy = False

    # ---------------- reader: PDF page mode (Android) ----------------
    def _open_pdf(self, path, gen):
        """Runs on the worker thread."""
        try:
            import pdfrender
            doc = pdfrender.PdfDoc(path)
        except Exception as e:
            print("PdfRenderer unavailable, using text mode:", e)
            self._load(path, gen)
            return
        Clock.schedule_once(lambda dt: self._show_pages(doc, gen))

    def _show_pages(self, doc, gen):
        if gen != self.gen:
            doc.close()
            return
        ids = self.root.ids
        self.pdf, self.pdf_mode = doc, "pages"
        self._set_mode_btn("Text")
        self._pages_layout()
        ids.content.clear_widgets()
        self.slots = []
        for i, (pw, ph) in enumerate(doc.sizes):
            slot = blocks.PictureBlock(aspect=ph / pw, native_cap=False,
                                       on_tap=lambda b, i=i: self.open_pdf_page_viewer(i))
            self.slots.append(slot)
            ids.content.add_widget(slot)
        ids.scroll.scroll_y = 1
        ids.pageinfo.text = "Page 1 / %d" % doc.count
        self._sched_visible(0.3)

    def _page_px(self):
        return int(min(self.root.ids.scroll.width * self.pdf_zoom - dp(24), 2600))

    def _sched_visible(self, delay=0.12):
        if self._vis_ev is None:
            self._vis_ev = Clock.schedule_once(self._update_visible, delay)

    def _update_visible(self, *a):
        self._vis_ev = None
        if self.pdf_mode != "pages" or not self.pdf:
            return
        sv, box = self.root.ids.scroll, self.root.ids.content
        vh = sv.height
        top_off = (1 - sv.scroll_y) * max(box.height - vh, 0)  # content top -> viewport top
        lo, hi = top_off - vh, top_off + 2 * vh
        far_lo, far_hi = top_off - 3 * vh, top_off + 4 * vh
        want, first = set(), None
        for i, slot in enumerate(self.slots):
            off = box.top - slot.top
            if off < hi and off + slot.height > lo:
                want.add(i)
                if first is None and off + slot.height > top_off:
                    first = i
            elif slot.texture is not None and (off > far_hi or off + slot.height < far_lo):
                slot.clear_texture()  # free memory for pages far from the viewport
        self.want = want
        if self.err_text:
            self.root.ids.pageinfo.text = self.err_text
        elif first is not None:
            self.root.ids.pageinfo.text = "Page %d / %d" % (first + 1, len(self.slots))
            self.progress = (first + 1) / float(len(self.slots))
        for i in sorted(want):
            if i not in self.loading and i not in self.failed and self.slots[i].texture is None:
                self.loading.add(i)
                self.pool.submit(self._render_job, self.pdf, i, self._page_px(), self.gen)

    def _render_job(self, doc, i, wpx, gen):
        """Worker thread: render one page image."""
        out, err = None, ""
        if gen == self.gen and i in self.want:
            try:
                out = doc.render(i, wpx, self.cache_dir)
            except Exception as e:
                print("page render failed:", i, e)
                err = "Render error p%d: %s" % (i + 1, str(e)[:120])
        Clock.schedule_once(lambda dt: self._page_ready(i, out, gen, err))

    def _page_ready(self, i, out, gen, err=""):
        self.loading.discard(i)
        if gen != self.gen or i >= len(self.slots):
            return
        if err:
            self.failed.add(i)
            self.err_text = err
            self.root.ids.pageinfo.text = err
        elif out:
            self.slots[i].set_source(out)
            if self.slots[i].texture is None:
                self.failed.add(i)
                self.err_text = "Could not load image for page %d" % (i + 1)
                self.root.ids.pageinfo.text = self.err_text

    def toggle_pdf_mode(self):
        path = self.cur_path
        if not path:
            return
        was_pages = self.pdf_mode == "pages"
        self._reset_reader(os.path.basename(path))
        if was_pages:
            self.pdf_mode = "text"
            self._set_mode_btn("Pages")
            threading.Thread(target=self._load, args=(path, self.gen), daemon=True).start()
        else:
            self.pool.submit(self._open_pdf, path, self.gen)

    # ---------------- full-screen pinch-zoom viewer ----------------
    def show_picture(self, block):
        if block.texture is not None:
            self._open_viewer(block.texture)

    def open_pdf_page_viewer(self, i):
        if not self.pdf:
            return
        self._open_viewer(None)
        wpx = int(min(Window.width * 3, 2800))
        self.pool_big.submit(self._render_big, self.pdf, i, wpx)

    def _render_big(self, doc, i, wpx):
        try:
            out = doc.render(i, wpx, self.cache_dir)
        except Exception as e:
            print("big render failed:", e)
            out = None
        Clock.schedule_once(lambda dt: self._viewer_from_path(out))

    def _open_viewer(self, texture):
        vb = self.root.ids.vbox
        vb.clear_widgets()
        self.root.current = "viewer"
        if texture is not None:
            Clock.schedule_once(lambda dt: self._viewer_texture(texture), 0.15)
        else:
            vb.add_widget(Label(text="Rendering page..."))

    def _viewer_from_path(self, path):
        if self.root.current != "viewer":
            return
        tex = None
        if path:
            try:
                tex = CoreImage(path, nocache=True).texture
            except Exception:
                tex = None
        if tex is not None:
            self._viewer_texture(tex)
        else:
            vb = self.root.ids.vbox
            vb.clear_widgets()
            vb.add_widget(Label(text="Could not render page"))

    def _viewer_texture(self, tex):
        if self.root.current != "viewer":
            return
        vb = self.root.ids.vbox
        vb.clear_widgets()
        sc = Scatter(do_rotation=False, scale_min=0.9, scale_max=10,
                     size_hint=(None, None), size=vb.size, pos=vb.pos)
        sc.add_widget(blocks.FitPicture(tex, size=vb.size))
        vb.add_widget(sc)

    def close_viewer(self):
        self.root.ids.vbox.clear_widgets()
        self.root.current = "reader"

    # ---------------- navigation / zoom ----------------
    def zoom(self, d):
        if self.pdf_mode == "pages":
            self.pdf_zoom = max(1.0, min(3.0, self.pdf_zoom + d * 0.25))
            self.gen += 1  # drop in-flight renders at the old resolution
            self.loading.clear()
            self.failed.clear()
            self.err_text = ""
            for s in self.slots:
                s.clear_texture()
            self._pages_layout()
            self._sched_visible(0.2)
            return
        self.font_sp = max(10, min(30, self.font_sp + d))

    # ---------------- slides (pptx preview + edit) ----------------
    dlg = None

    def _dialog(self, title, body, buttons, h=dp(320)):
        dlg = ModalView(size_hint=(.92, None), height=h, pos_hint={"top": .96}, auto_dismiss=False,
                        background="", background_color=(0, 0, 0, 0))
        card = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(12))
        with card.canvas.before:
            Color(*theme.SURFACE)
            rr = RoundedRectangle(radius=[dp(20)])
        card.bind(pos=lambda w, v: setattr(rr, "pos", v), size=lambda w, v: setattr(rr, "size", v))
        t = Label(text=title, bold=True, font_size=sp(17), color=theme.TEXT, size_hint_y=None, height=dp(28),
                  halign="left")
        t.bind(size=lambda w, s: setattr(w, "text_size", s))
        card.add_widget(t)
        card.add_widget(body)
        row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(10))
        for label, cb in buttons:
            b = Factory.FlatBtn(text=label)
            b.bind(on_release=lambda *a, cb=cb: (dlg.dismiss(), cb() if cb else None))
            row.add_widget(b)
        card.add_widget(row)
        dlg.add_widget(card)
        self.dlg = dlg
        dlg.open()
        return dlg

    def open_slides(self, path):
        self.gen += 1
        gen = self.gen
        self.cur_path, self.deck, self.sl_i, self.sl_dirty, self.sl_out, self.thumbs = path, None, 0, False, None, []
        ids = self.root.ids
        ids.sl_title.text = os.path.basename(path)
        ids.sl_strip.clear_widgets()
        ids.sl_prev.clear()
        ids.sl_count.text = "Loading..."
        self.root.current = "slides"

        def work():
            try:
                deck, err = slides.load(path, self.cache_dir), None
            except Exception as e:
                deck, err = None, str(e)
            Clock.schedule_once(lambda dt: self._slides_ready(deck, err, gen))
        threading.Thread(target=work, daemon=True).start()

    def _slides_ready(self, deck, err, gen):
        if gen != self.gen:
            return
        ids = self.root.ids
        if err or not deck["slides"]:
            ids.sl_count.text = "Could not open slides: %s" % (err or "empty")
            return
        self.deck = deck
        r = deck["w"] / float(deck["h"])
        ids.sl_prev.ratio = r
        ids.sl_prev.on_swipe = lambda d: self.show_slide(self.sl_i + d)
        for i in range(len(deck["slides"])):
            t = slideui.Thumb(i, r, self.show_slide)
            ids.sl_strip.add_widget(t)
            self.thumbs.append(t)
        self.show_slide(0)
        self._fill_thumbs(0, gen)

    def _fill_thumbs(self, i, gen):
        if gen != self.gen or i >= len(self.thumbs):
            return
        for t in self.thumbs[i:i + 3]:
            t.fill(self.deck, self.deck["slides"][t.index])
        Clock.schedule_once(lambda dt: self._fill_thumbs(i + 3, gen), 0.03)

    def show_slide(self, i):
        if not self.deck:
            return
        i = max(0, min(len(self.deck["slides"]) - 1, int(i)))
        self.sl_i = i
        ids = self.root.ids
        ids.sl_prev.show(self.deck, self.deck["slides"][i], self.edit_shape)
        ids.sl_count.text = "%d / %d" % (i + 1, len(self.deck["slides"]))
        ids.sl_olbox.clear_widgets()
        for sh in self.deck["slides"][i]["shapes"]:
            txt = "\n".join("".join(r[0] for r in p["runs"]) for p in sh["paras"]).strip()
            if sh["editable"] and txt:
                row = slideui.OutlineRow(txt)
                row.bind(on_release=lambda w, sh=sh: self.edit_shape(sh))
                ids.sl_olbox.add_widget(row)
        for t in self.thumbs:
            t.selected = t.index == i
        try:
            ids.sl_sv.scroll_to(self.thumbs[i], padding=dp(40), animate=False)
        except Exception:
            pass

    def edit_shape(self, shape):
        text = "\n".join("".join(r[0] for r in p["runs"]) for p in shape["paras"])
        ti = TextInput(text=text, multiline=True, background_normal="", background_active="",
                       background_color=theme.SURFACE2, foreground_color=theme.TEXT,
                       cursor_color=theme.ACCENT, padding=[dp(12)] * 4, font_size=sp(16))

        def ok():
            i = self.sl_i
            slides.set_text(self.deck["slides"][i], shape, ti.text)
            self.sl_dirty = True
            self.show_slide(i)
            self.thumbs[i].fill(self.deck, self.deck["slides"][i])
        self._dialog("Edit text", ti, [("Cancel", None), ("Apply", ok)])
        Clock.schedule_once(lambda dt: setattr(ti, "focus", True), .25)

    def save_slides(self, then=None):
        base, ext = os.path.splitext(self.cur_path)
        out = self.sl_out or (base + " (edited)" + ext)
        ids = self.root.ids
        ids.sl_msg.text = "Saving..."

        def work():
            try:
                slides.save(self.deck, self.cur_path, out)
                err = None
            except Exception as e:
                err = str(e)
            Clock.schedule_once(lambda dt: done(err))

        def done(err):
            if err:
                ids.sl_msg.text = "Save failed: %s" % err
                return
            self.sl_out, self.sl_dirty = out, False
            ids.sl_msg.text = "Saved a copy: %s" % os.path.basename(out)
            if then:
                then()
        threading.Thread(target=work, daemon=True).start()

    def _slides_close(self):
        self.gen += 1
        self.deck, self.thumbs = None, []
        self.root.ids.sl_strip.clear_widgets()
        self.root.ids.sl_prev.clear()
        self.root.current = "list"

    def slides_back(self):
        if not self.sl_dirty:
            return self._slides_close()
        self._dialog("Unsaved changes", Label(text="Save an edited copy before leaving?", color=theme.MUTED),
                     [("Discard", self._slides_close), ("Cancel", None),
                      ("Save", lambda: self.save_slides(self._slides_close))], h=dp(190))

    def back(self):
        self.gen += 1
        self._close_pdf()
        self.pdf_mode = None
        self.root.ids.content.clear_widgets()
        self.slots = []
        self.root.current = "list"

    def _on_key(self, window, key, *args):
        if key == 27:  # Android back button
            if self.root.current == "viewer":
                self.close_viewer()
                return True
            if getattr(self.dlg, "_is_open", False):
                return True
            if self.root.current == "slides":
                self.slides_back()
                return True
            if self.root.current == "reader":
                self.back()
                return True
        return False


if __name__ == "__main__":
    DocReaderApp().run()
