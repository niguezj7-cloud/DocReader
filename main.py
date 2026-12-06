import os
import threading

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.properties import StringProperty, NumericProperty
from kivy.uix.button import Button
from kivy.utils import platform, escape_markup

import readers

KV = """
#:import dp kivy.metrics.dp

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

<Bar@Button>:
    size_hint_y: None
    height: dp(48)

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
                Label:
                    id: body
                    size_hint_y: None
                    height: max(self.texture_size[1] + dp(24), scroll.height)
                    text_size: self.width - dp(24), None
                    halign: 'left'
                    valign: 'top'
                    padding: dp(12), dp(12)
                    font_size: app.font_sp
            BoxLayout:
                size_hint_y: None
                height: dp(48)
                Button:
                    text: '< Prev'
                    on_release: app.turn(-1)
                Label:
                    id: pageinfo
                Button:
                    text: 'Next >'
                    on_release: app.turn(1)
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

    def build(self):
        self.title = "DocReader"
        self.files = []       # list of (path, size, mtime)
        self.pages = []
        self.page = 0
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
        ids = self.root.get_screen("reader").ids
        ids.title.text = os.path.basename(path)
        ids.body.text = "Loading..."
        ids.pageinfo.text = ""
        self.root.current = "reader"
        threading.Thread(target=self._load, args=(path,), daemon=True).start()

    def _load(self, path):
        try:
            text = readers.extract(path)
        except Exception as e:
            text = "Could not open file:\n%s" % e
        pages = readers.paginate(text)
        Clock.schedule_once(lambda dt: self._show(pages))

    def _show(self, pages):
        self.pages, self.page = pages, 0
        self._render()

    def _render(self):
        ids = self.root.get_screen("reader").ids
        ids.body.text = self.pages[self.page]
        ids.pageinfo.text = "%d / %d" % (self.page + 1, len(self.pages))
        ids.scroll.scroll_y = 1

    def turn(self, d):
        n = self.page + d
        if 0 <= n < len(self.pages):
            self.page = n
            self._render()

    def zoom(self, d):
        self.font_sp = max(10, min(40, self.font_sp + d))

    def back(self):
        self.root.current = "list"

    def _on_key(self, window, key, *args):
        if key == 27 and self.root.current == "reader":  # Android back button
            self.back()
            return True
        return False


if __name__ == "__main__":
    DocReaderApp().run()
