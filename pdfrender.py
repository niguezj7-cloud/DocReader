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
                bmp = self._draw(page, pw, ph, width_px, h)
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

    def _draw(self, page, pw, ph, width_px, h):
        """Render a page into a bitmap of width_px x h, trying several strategies.

        Some Android versions reject the (null clip + Matrix) call with an
        IllegalArgumentException, so fall back to a plain 72-dpi render that is
        scaled up afterwards.
        """
        j = self._j
        errors = []
        # 1) scaled via Matrix, explicit full-size clip rect
        try:
            Rect = self._rect_cls()
            bmp = j["Bitmap"].createBitmap(width_px, h, j["Config"].ARGB_8888)
            bmp.eraseColor(-1)
            m = j["Matrix"]()
            m.setScale(float(width_px) / pw, float(h) / ph)
            page.render(bmp, Rect(0, 0, width_px, h), m, 1)
            return bmp
        except Exception as e:
            errors.append("A:" + str(e))
        # 2) scaled via Matrix, no clip
        try:
            bmp = j["Bitmap"].createBitmap(width_px, h, j["Config"].ARGB_8888)
            bmp.eraseColor(-1)
            m = j["Matrix"]()
            m.setScale(float(width_px) / pw, float(h) / ph)
            page.render(bmp, None, m, 1)
            return bmp
        except Exception as e:
            errors.append("B:" + str(e))
        # 3) native-size render (no transform), then scale the bitmap up
        try:
            bw, bh = max(1, int(pw)), max(1, int(ph))
            small = j["Bitmap"].createBitmap(bw, bh, j["Config"].ARGB_8888)
            small.eraseColor(-1)
            page.render(small, None, None, 1)
            big = j["Bitmap"].createScaledBitmap(small, width_px, h, True)
            small.recycle()
            return big
        except Exception as e:
            errors.append("C:" + str(e))
        raise RuntimeError(" | ".join(errors))

    @staticmethod
    def _rect_cls():
        from jnius import autoclass
        return autoclass("android.graphics.Rect")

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
