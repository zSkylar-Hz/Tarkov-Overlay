"""OCR backends. All return lines of Words in *capture* pixel coordinates."""
import sys
from dataclasses import dataclass

from PIL import Image, ImageOps


@dataclass
class Word:
    text: str
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h


def _prep(img: Image.Image, scale: float, invert=False) -> Image.Image:
    g = ImageOps.grayscale(img)
    if scale and abs(scale - 1.0) > 0.01:
        g = g.resize((int(g.width * scale), int(g.height * scale)), Image.Resampling.BICUBIC)
    g = ImageOps.autocontrast(g, cutoff=1)
    if invert:
        g = ImageOps.invert(g)
    return g


class OcrBackend:
    name = "base"

    def recognize(self, img: Image.Image, scale: float) -> list[list[Word]]:
        raise NotImplementedError

    def read_line(self, img: Image.Image) -> str | None:
        """Read one known line of text (no text detection). None = not supported."""
        return None


class RapidOcr(OcrBackend):
    """RapidOCR (PaddleOCR models on onnxruntime): best accuracy on Tarkov's tiny item text.
    pip-installable, runs on the CPU, capped to a couple of threads so the game keeps its FPS."""
    name = "rapidocr"

    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        import numpy as np
        self._np = np
        import os
        threads = min(4, max(2, (os.cpu_count() or 4) // 3))
        try:
            self._eng = RapidOCR(intra_op_num_threads=threads, inter_op_num_threads=1)
        except TypeError:  # older versions don't take thread options
            self._eng = RapidOCR()

    def read_line(self, img):
        try:
            res = self._eng(self._np.array(img.convert("RGB")), use_det=False, use_cls=False, use_rec=True)
        except TypeError:
            return None
        res = res[0] if isinstance(res, tuple) else res
        return " ".join(str(r[1]) for r in (res or []) if len(r) > 1)

    def recognize(self, img, scale):
        im = img.convert("RGB")
        if scale and abs(scale - 1.0) > 0.01:
            im = im.resize((int(im.width * scale), int(im.height * scale)), Image.Resampling.LANCZOS)
        try:
            res, _ = self._eng(self._np.array(im), use_cls=False)   # text is never upside down
        except TypeError:
            res, _ = self._eng(self._np.array(im))
        lines = []
        for box, text, score in res or []:
            text = (text or "").strip()
            if not text or float(score) < 0.5:
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            x0, y0, w, h = min(xs) / scale, min(ys) / scale, (max(xs) - min(xs)) / scale, (max(ys) - min(ys)) / scale
            # One box per text region; split into words with proportional positions.
            parts = text.split()
            total = max(1, len(text))
            words, pos = [], 0
            for part in parts:
                start = text.find(part, pos)
                words.append(Word(part, x0 + w * start / total, y0, w * len(part) / total, h))
                pos = start + len(part)
            lines.append(words)
        return lines


class WindowsOcr(OcrBackend):
    """Uses the OCR engine built into Windows 10/11 (fast, no install). Needs `pip install winocr`."""
    name = "windows"

    def __init__(self):
        import winocr  # noqa: F401
        self._winocr = winocr

    def recognize(self, img, scale):
        g = _prep(img, scale).convert("RGBA")
        # Windows OCR refuses images larger than 10000px on a side.
        res = self._winocr.recognize_pil_sync(g, "en")
        lines = []
        for ln in _get(res, "lines") or []:
            words = []
            for w in _get(ln, "words") or []:
                r = _get(w, "bounding_rect") or {}
                words.append(Word(
                    text=_get(w, "text") or "",
                    x=_get(r, "x") / scale, y=_get(r, "y") / scale,
                    w=_get(r, "width") / scale, h=_get(r, "height") / scale,
                ))
            if words:
                lines.append(words)
        return lines


class TesseractOcr(OcrBackend):
    """Needs Tesseract installed (https://github.com/UB-Mannheim/tesseract/wiki)."""
    name = "tesseract"

    def __init__(self):
        import pytesseract
        if sys.platform == "win32":
            import os
            default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
            if os.path.exists(default):
                pytesseract.pytesseract.tesseract_cmd = default
        pytesseract.get_tesseract_version()  # raises if not installed
        self._pt = pytesseract

    def recognize(self, img, scale):
        g = _prep(img, scale, invert=True)
        d = self._pt.image_to_data(g, config="--psm 11", output_type=self._pt.Output.DICT)
        groups: dict[tuple, list[Word]] = {}
        for i, txt in enumerate(d["text"]):
            txt = (txt or "").strip()
            if not txt or float(d["conf"][i]) < 40:
                continue
            key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
            groups.setdefault(key, []).append(Word(
                txt, d["left"][i] / scale, d["top"][i] / scale,
                d["width"][i] / scale, d["height"][i] / scale))
        return [sorted(ws, key=lambda w: w.x) for ws in groups.values()]


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def make_backend(pref: str) -> OcrBackend:
    order = {"rapidocr": [RapidOcr], "windows": [WindowsOcr], "tesseract": [TesseractOcr]}.get(
        pref, [RapidOcr, WindowsOcr, TesseractOcr])
    errors = []
    for cls in order:
        try:
            return cls()
        except Exception as e:
            errors.append(f"{cls.name}: {e}")
    raise RuntimeError("No OCR backend available -> " + " | ".join(errors))
