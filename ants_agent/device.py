"""Pilotage Android par ADB : capture, toucher, glisser, retour, application au premier plan."""
import io
import re
import subprocess


class DeviceError(Exception):
    pass


class Adb:
    def __init__(self, adb_path="adb", serial="", runner=None):
        self.base = [adb_path] + (["-s", serial] if serial else [])
        self.runner = runner or self._run
        self._size = None

    @staticmethod
    def _run(cmd, timeout=20):
        try:
            done = subprocess.run(cmd, capture_output=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DeviceError(f"adb injoignable ({type(exc).__name__})") from exc
        if done.returncode != 0:
            raise DeviceError("adb : " + (done.stderr.decode("utf-8", "ignore").strip()[:160] or f"code {done.returncode}"))
        return done.stdout

    def sh(self, *args):
        return self.runner(self.base + ["shell", *args])

    def screenshot(self):
        data = self.runner(self.base + ["exec-out", "screencap", "-p"])
        if not data.startswith(b"\x89PNG"):
            raise DeviceError("capture illisible (écran verrouillé ?)")
        return data

    def size(self):
        if self._size is None:
            out = self.sh("wm", "size").decode("utf-8", "ignore")
            m = re.search(r"(\d+)x(\d+)", out.splitlines()[-1] if out else "")
            if not m:
                raise DeviceError("taille d'écran inconnue")
            self._size = (int(m.group(1)), int(m.group(2)))
        return self._size

    def to_px(self, x, y):
        """Coordonnées normalisées 0..1000 -> pixels."""
        w, h = self.size()
        return int(round(min(max(x, 0), 1000) * (w - 1) / 1000)), int(round(min(max(y, 0), 1000) * (h - 1) / 1000))

    def tap(self, x, y):
        px, py = self.to_px(x, y)
        self.sh("input", "tap", str(px), str(py))

    def swipe(self, x1, y1, x2, y2, ms=350):
        a, b = self.to_px(x1, y1), self.to_px(x2, y2)
        self.sh("input", "swipe", str(a[0]), str(a[1]), str(b[0]), str(b[1]), str(int(ms)))

    def back(self):
        self.sh("input", "keyevent", "4")

    def foreground(self):
        out = self.sh("dumpsys", "window").decode("utf-8", "ignore")
        m = re.search(r"mCurrentFocus=Window\{[^ ]+ [^ ]+ ([\w.]+)/", out) or re.search(r"mFocusedApp=.*? ([\w.]+)/", out)
        return m.group(1) if m else ""

    def launch(self, package):
        self.sh("monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")

    def packages(self, needle=""):
        out = self.sh("pm", "list", "packages").decode("utf-8", "ignore")
        names = [l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("package:")]
        return [n for n in names if needle.lower() in n.lower()]


def prepare_image(png, width=540, quality=72):
    """Réduit la capture (moins de jetons) et renvoie (octets JPEG, empreinte 8x8 pour détecter un changement d'écran)."""
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    small = im.resize((8, 8)).convert("L")
    px = list(small.getdata())
    avg = sum(px) / 64
    fingerprint = "".join("1" if p > avg else "0" for p in px)
    ratio = width / im.width
    out = io.BytesIO()
    im.resize((width, max(1, int(im.height * ratio)))).save(out, "JPEG", quality=quality)
    return out.getvalue(), fingerprint


def distance(a, b):
    return sum(x != y for x, y in zip(a, b))
