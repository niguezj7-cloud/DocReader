import os
import threading

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.factory import Factory
from kivy.lang import Builder
from kivy.properties import StringProperty, NumericProperty
from kivy.uix.button import Button
from kivy.utils import platform, escape_markup

import readers

KV = """
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp

<FileRow>:
    size_hint_y: None
    height: dp(64)
    markup: True
    halign: 'left'
    valign: 'middle'
    text_size: self.width - dp(24), self.height
    background_normal: ''
    background_color: .13, .14, .17, 1
    on_release: app.open_file(self.path)

<ChunkLabel@Label>:
    size_hint_y: None
    height: self.texture_size[1]
    text_size: self.width, None
    halign: 'left'
    valign: 'top'
    font_size: sp(app.font_sp)

ScreenManager:
    Screen:
        name: 'list'
        BoxLayout:
            orientation: 'vertical'
            BoxLayout:
                size_hint_y: None
                height: dp(52)
                padding: dp(6)
                spacing: dp(6)
                TextInput:
                    id: search
                    hint_text: 'Search documents'
                    multiline: False
                    on_text: app.apply_filter(self.text)
                Button:
                    text: 'Rescan'
                    size_hint_x: None
                    width: dp(80)
                    on_release: app.scan()
            Label:
                id: status
                size_hint_y: None
                height: dp(24)
                font_size: '12sp'
                color: .7, .7, .7, 1
            RecycleView:
                id: rv
                viewclass: 'FileRow'
                RecycleBoxLayout:
                    default_size: None, dp(64)
                    default_size_hint: 1, None
                    size_hint_y: None
                    height: self.minimum_height
                    orientation: 'vertical'
                    spacing: dp(2)
    Screen:
        name: 'reader'
        BoxLayout:
            orientation: 'vertical'
            BoxLayout:
                size_hint_y: None
                height: dp(48)
                Button:
                    text: '< Back'
                    size_hint_x: None
                    width: dp(80)
                    on_release: app.back()
                Label:
                    id: title
                    shorten: True
                    shorten_from: 'right'
                    text_size: self.width - dp(12), None
                    halign: 'left'
                Button:
                    text: 'A-'
                    size_hint_x: None
                    width: dp(48)
                    on_release: app.zoom(-2)
                Button:
                    text: 'A+'
                    size_hint_x: None
                    width: dp(48)
                    on_release: app.zoom(2)
            ScrollView:
                id: scroll
                do_scroll_x: False
                bar_width: dp(6)
                scroll_type: ['bars', 'content']
                on_scroll_y: app.maybe_more()
                BoxLayout:
                    id: content
                    orientation: 'vertical'
                    size_hint_y: None
                    height: self.minimum_height
                    padding: dp(12)
            Label:
                id: pageinfo
                size_hint_y: None
                height: dp(24)
                font_size: '12sp'
                color: .7, .7, .7, 1
"""

SKIP_DIRS = {"android", "data", "obb", "cache", "lost.dir"}


class FileRow(Button):
    path = StringProperty("")


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return "%.0f %s" % (n, unit) if unit == "B" else "%.1f %s" % (n, unit)
        n /= 1024.0
    return "%.1f TB" % n


class DocReaderApp(App):
    font_sp = NumericProperty(16)
    BATCH = 6          # sections added per lazy-load step

    def build(self):
        self.title = "DocReader"
        self.files = []       # list of (path, size, mtime)
        self.chunks = []
        self.next_i = 0
        self._busy = False
        Window.bind(on_keyboard=self._on_key)
        return Builder.load_string(KV)

    def on_start(self):
        self.request_permissions()
        self.scan()

    def on_resume(self):
        self.scan()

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
                "text": "%s\n[size=12sp][color=999999]%s  |  %s  |  %s[/color][/size]" % (
                    escape_markup(name), ext, human(size),
                    escape_markup(os.path.basename(os.path.dirname(p)))),
            })
        self.root.ids.rv.data = rows
        self.root.ids.status.text = "%d document(s)" % len(rows)

    # ---------------- reader ----------------
    def open_file(self, path):
        ids = self.root.ids
        ids.title.text = os.path.basename(path)
        ids.content.clear_widgets()
        ids.pageinfo.text = "Loading..."
        self.chunks, self.next_i = [], 0
        self.root.current = "reader"
        threading.Thread(target=self._load, args=(path,), daemon=True).start()

    def _load(self, path):
        try:
            text = readers.extract(path)
        except Exception as e:
            text = "Could not open file:\n%s" % e
        chunks = readers.paginate(text, 1200)
        Clock.schedule_once(lambda dt: self._show(chunks))

    def _show(self, chunks):
        ids = self.root.ids
        self.chunks, self.next_i, self._busy = chunks, 0, False
        ids.content.clear_widgets()
        self._add_chunks(self.BATCH * 2)
        ids.scroll.scroll_y = 1

    def _add_chunks(self, n):
        box = self.root.ids.content
        for _ in range(n):
            if self.next_i >= len(self.chunks):
                break
            box.add_widget(Factory.ChunkLabel(text=self.chunks[self.next_i]))
            self.next_i += 1
        self.root.ids.pageinfo.text = "%d%% loaded" % (
            100 * self.next_i // max(len(self.chunks), 1))

    def maybe_more(self):
        """Append the next batch of sections when the user nears the bottom."""
        sv, box = self.root.ids.scroll, self.root.ids.content
        if self._busy or self.next_i >= len(self.chunks) or sv.scroll_y > 0.25:
            return
        self._busy = True
        dist_top = (1 - sv.scroll_y) * max(box.height - sv.height, 0)
        self._add_chunks(self.BATCH)
        Clock.schedule_once(lambda dt: self._restore(dist_top), 0.05)

    def _restore(self, dist_top):
        """Keep the reading position steady after content was appended."""
        sv, box = self.root.ids.scroll, self.root.ids.content
        extra = box.height - sv.height
        if extra > 0:
            sv.scroll_y = max(0.0, min(1.0, 1 - dist_top / extra))
        self._busy = False

    def zoom(self, d):
        self.font_sp = max(10, min(30, self.font_sp + d))

    def back(self):
        self.root.current = "list"

    def _on_key(self, window, key, *args):
        if key == 27 and self.root.current == "reader":  # Android back button
            self.back()
            return True
        return False


if __name__ == "__main__":
    DocReaderApp().run()
