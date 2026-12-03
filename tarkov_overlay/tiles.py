"""Measure each item's real tile on screen instead of assuming its normal size.

The short name sits in the tile's top-right corner. From there we look for the
tile's actual borders in the screenshot:
  * right / top edges: snap to the strongest border line right next to the text
  * left / bottom edges: the nearest border line at 1 slot, the item's width, or
    its height (rotated) - borders never sit anywhere else
This handles items squeezed into a single slot (special slots, equipment slots),
rotated items, and normal items alike. If no border is found, the item's normal
size from tarkov.dev is used.
"""
import numpy as np

from .matcher import resolve

EDGE_DIFF = 10        # brightness jump that counts as an edge pixel
EDGE_FRACTION = 0.6   # share of a line's pixels that must be edge pixels


class EdgeMap:
    def __init__(self, img):
        g = np.asarray(img.convert("L"), dtype=np.int16)
        self.h, self.w = g.shape
        # vertical edges at column x: |g[:, x+1] - g[:, x-1]|
        self.vx = np.zeros(g.shape, dtype=bool)
        self.vx[:, 1:-1] = np.abs(g[:, 2:] - g[:, :-2]) > EDGE_DIFF
        # horizontal edges at row y
        self.hy = np.zeros(g.shape, dtype=bool)
        self.hy[1:-1, :] = np.abs(g[2:, :] - g[:-2, :]) > EDGE_DIFF

    def _clip(self, a, lo, hi):
        return max(lo, min(hi, int(round(a))))

    def vprofile(self, x0, x1, y0, y1):
        """Edge fraction for each column x in [x0, x1) over rows [y0, y1)."""
        x0, x1 = self._clip(x0, 0, self.w), self._clip(x1, 0, self.w)
        y0, y1 = self._clip(y0, 0, self.h), self._clip(y1, 0, self.h)
        if x1 <= x0 or y1 - y0 < 4:
            return np.zeros(0), x0
        return self.vx[y0:y1, x0:x1].mean(axis=0), x0

    def hprofile(self, y0, y1, x0, x1):
        y0, y1 = self._clip(y0, 0, self.h), self._clip(y1, 0, self.h)
        x0, x1 = self._clip(x0, 0, self.w), self._clip(x1, 0, self.w)
        if y1 <= y0 or x1 - x0 < 4:
            return np.zeros(0), y0
        return self.hy[y0:y1, x0:x1].mean(axis=1), y0


def _snap(profile, start, near, radius):
    """Strongest edge within `radius` of `near` (absolute coords), or None."""
    if profile.size == 0:
        return None
    lo, hi = max(0, int(near - radius - start)), min(profile.size, int(near + radius - start) + 1)
    if hi <= lo:
        return None
    i = int(np.argmax(profile[lo:hi])) + lo
    return start + i if profile[i] >= EDGE_FRACTION else None


def refine(matches, edges: EdgeMap, slot: float):
    for m in matches:
        if m.tile_rect is None:
            continue
        x, y, w, h = m.tile_rect
        right, top = x + w, y
        band_y0, band_y1 = top + slot * 0.2, top + slot * 0.8          # rows inside the first slot
        # snap right / top border
        prof, s0 = edges.vprofile(right - slot * 0.15, right + slot * 0.15, band_y0, band_y1)
        right = _snap(prof, s0, right, slot * 0.15) or right
        prof, s0 = edges.hprofile(top - slot * 0.15, top + slot * 0.15, right - slot * 0.8, right - slot * 0.2)
        top = _snap(prof, s0, top, slot * 0.15) or top
        band_y0, band_y1 = top + slot * 0.2, top + slot * 0.8

        # Real borders only sit at whole-slot distances: 1 slot (squeezed into a single slot,
        # e.g. special slots), the item's width, or its height (rotated). Take the nearest
        # candidate that has a real border line; lines inside the item's picture are ignored.
        cands = sorted({1} | {d for c in (m.candidates or [m.item]) for d in (c.width, c.height)})
        tol = slot * 0.18
        width = None
        for k in cands:
            near = right - k * slot
            prof, s0 = edges.vprofile(near - tol, near + tol, band_y0, band_y1)
            edge = _snap(prof, s0, near, tol)
            if edge is not None:
                width = right - edge
                break
        col = min(width or slot, slot)
        bx0, bx1 = right - col * 0.8, right - col * 0.2
        height = None
        for k in cands:
            near = top + k * slot
            prof, s0 = edges.hprofile(near - tol, near + tol, bx0, bx1)
            edge = _snap(prof, s0, near, tol)
            if edge is not None:
                height = edge - top
                break
        measured_ok = width is not None and height is not None
        if width is None:
            width = m.item.width * slot
        if height is None:
            height = m.item.height * slot
        m.tile_rect = (right - width, top, width, height)
        if measured_ok:
            resolve(m, (width, height), slot)   # pick the candidate whose size fits
    return matches
