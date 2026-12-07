"""PDF page rendering through Android's built-in PdfRenderer (no extra libraries).

Renders real page images, so figures, tables and charts look exactly as authored.
Only works on Android (uses pyjnius); callers fall back to text mode elsewhere.
"""
import hashlib
import os
import threading


class PdfDoc:
    def __init__(self, path):
        from jnius import autoclass
        self._j = {
            "Bitmap": autoclass("android.graphics.Bitmap"),
            "Config": autoclass("android.graphics.Bitmap$Config"),
            "Fmt": autoclass("android.graphics.Bitmap$CompressFormat"),
            "FOS": autoclass("java.io.FileOutputStream"),
            "Matrix": autoclass("android.graphics.Matrix"),
            "Canvas": autoclass("android.graphics.Canvas"),
        }
        File = autoclass("java.io.File")
        PFD = autoclass("android.os.ParcelFileDescriptor")
        PdfRenderer = autoclass("android.graphics.pdf.PdfRenderer")
        self._lock = threading.RLock()
        self._closed = False
        self.pfd = PFD.open(File(path), PFD.MODE_READ_ONLY)
        try:
            self.renderer = PdfRenderer(self.pfd)
        except Exception:
            self.pfd.close()
            raise
        self.count = self.renderer.getPageCount()
        self.sizes = []  # (width, height) in points for each page
        self.key = hashlib.md5(
            ("%s|%s" % (path, os.path.getmtime(path))).encode()).hexdigest()[:10]
        self._load_sizes()

    def _load_sizes(self):
        with self._lock:
            for i in range(self.count):
                page = self.renderer.openPage(i)
                try:
                    self.sizes.append((float(page.getWidth()), float(page.getHeight())))
                finally:
                    page.close()

    def render(self, index, width_px, cache_dir):
        """Render one page to a JPEG file and return its path."""
        width_px = max(200, int(width_px))
        out_path = os.path.join(cache_dir, "%s_%d_%d.jpg" % (self.key, index, width_px))
        if os.path.exists(out_path):
            return out_path
        j = self._j
        with self._lock:
            if self._closed:
                raise RuntimeError("document closed")
            page = self.renderer.openPage(index)
            try:
                pw, ph = float(page.getWidth()), float(page.getHeight())
                h = max(1, int(width_px * ph / pw))
                bmp = j["Bitmap"].createBitmap(width_px, h, j["Config"].ARGB_8888)
                # Fill with opaque white. (Bitmap.eraseColor(-1) breaks here: pyjnius picks the
                # eraseColor(long) overload and Android rejects it as an invalid colour space.)
                j["Canvas"](bmp).drawARGB(255, 255, 255, 255)
                # Without a matrix Android draws the page at 72 dpi in the top-left corner,
                # so scale it to fill the whole bitmap.
                m = j["Matrix"]()
                m.setScale(float(width_px) / pw, float(h) / ph)
                page.render(bmp, None, m, 1)  # RENDER_MODE_FOR_DISPLAY
                os.makedirs(cache_dir, exist_ok=True)
                fos = j["FOS"](out_path)
                try:
                    bmp.compress(j["Fmt"].JPEG, 92, fos)
                finally:
                    fos.close()
                bmp.recycle()
            finally:
                page.close()
        return out_path

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self.renderer.close()
                self.pfd.close()
            except Exception:
                pass
