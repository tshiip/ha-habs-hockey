"""Automatic Canadiens score tracker. No network or game metadata at inference."""

import numpy as np
from pathlib import Path

HERE = Path(__file__).resolve().parent


def unit(x):
    x = x.astype("f").reshape(len(x), -1)
    x -= x.mean(1, keepdims=True)
    return x / np.maximum(1, np.linalg.norm(x, axis=1, keepdims=True))


class Reader:
    def __init__(self):
        self.badges = []
        self.digits = {}
        with np.load(HERE / "prototypes.npz") as z:
            for key in z:
                f, k, x, y, last = key.split("_")
                if z[key].ndim == 3:
                    self.badges.append((f, int(x), int(y), int(last), z[key]))
                    if f == "wide":
                        self.badges.append((f, 122, int(y), int(last), z[key]))
                else:
                    self.digits.setdefault(f, []).append((int(k), z[key]))
        self.templates = {}
        for f, items in self.digits.items():
            labels, tiles = zip(*items)
            self.templates[f] = (np.array(labels), unit(np.stack(tiles)).T)

    def number(self, im, f, x, y):
        a = im[y - 1 : y + 15, x - 8 : x + 8, 1].astype("f")
        if f == "stack" and y < 25:
            a = 255 - a
        crops = np.lib.stride_tricks.sliding_window_view(a, (14, 14)).reshape(
            -1, 14, 14
        )
        labels, templates = self.templates[f]
        scores = (unit(crops) @ templates).max(0)
        choice = labels[scores.argmax()]
        if scores.max() < 0.76 or scores.max() - scores[labels != choice].max() < 0.045:
            return None
        return int(choice)


class Tracker:
    def __init__(self):
        self.score = None
        self.opponent = None
        self.last = None
        self.run = 0
        self.layout = None
        self.last_t = None
        self.other_last = None
        self.other_run = 0

    def update(self, t, reading):
        if self.last_t is not None and (t <= self.last_t or t - self.last_t > 1.2):
            self.run = self.other_run = 0
        self.last_t = t
        if reading is None:
            self.run = self.other_run = 0
            return
        f, m, o = reading
        self.run = self.run + 1 if self.last == (f, m) else 1
        self.last = f, m
        self.other_run = self.other_run + 1 if self.other_last == (f, o) else 1
        self.other_last = f, o
        if (
            self.other_run >= 3
            and o is not None
            and (self.opponent is None or o == self.opponent + 1)
        ):
            self.opponent = o
        if self.run < 3:
            return
        self.layout = f
        if self.score is None:
            self.score = m
            return "baseline"
        if m == self.score + 1:
            self.score = m
            return "goal"
        if m > self.score + 1 and self.run == 20:
            self.score = m
            return "resync"
        # Never decrement on a replay. Start a new tracker for each game.


class RevisedReader(Reader):
    def __init__(self):
        super().__init__()
        # Without shot totals the second team slides left. During the incoming
        # goal graphic it can also appear briefly in the middle.
        _, _, y, w, ref = next(row for row in self.badges if row[0] == "wide")
        self.badges.extend(("wide", x, y, w, ref) for x in (187, 150))

    def read(self, im):
        best = 0.73
        found = None
        for f, x, y, w, ref in self.badges:
            if x + 11 > im.shape[1]:
                continue
            # Avoid a global red filter. The adjacent team may be blue.
            roi = im[y - 3 : y + 17, x - w - 3 : x - 4]
            peak, u, v = match(roi, ref)
            if peak > best:
                best = peak
                found = (f, x + u - 3, y + v - 3)
        if found is None:
            return
        f, x, y = found
        m = self.number(im, f, x, y)
        if m is None:
            return
        if f == "stack":
            ox, oy = x, y + (14 if y < 25 else -14)
        else:
            ox, oy = (
                x
                + (
                    (37 if f == "sn" else 90)
                    * (1 if x < (108 if f == "sn" else 160) else -1)
                ),
                y,
            )
        if f == "wide" and 175 <= x <= 193:
            ox = x - 65
        if f == "wide" and 145 <= x <= 155:
            return f, m, None
        if ox + 8 > im.shape[1]:
            return f, m, None
        other = self.number(im, f, ox, oy)
        if (
            other is None
            and f == "wide"
            and im[oy : oy + 14, ox - 7 : ox + 7, 2].mean() > 150
        ):
            patch = im[oy - 1 : oy + 15, ox - 8 : ox + 8, 2]
            inv = im.copy()
            inv[oy - 1 : oy + 15, ox - 8 : ox + 8, 1] = 255 - patch
            other = self.number(inv, f, ox, oy)
        return f, m, other


class LiveReader:
    def __init__(self):
        self.reader = RevisedReader()
        self.candidate = None
        self.since = None
        self.active = None
        self.last_valid = None

    def read(self, im):
        rd = self.reader.read(im)
        if rd is None:
            return
        f, m, o = rd
        if f == self.active:
            self.last_valid = self.now
            self.candidate = None
            return rd
        # Short appearances of a different layout are often clips from previous games.
        if self.candidate != f or self.now - self.last_candidate > 1.25:
            self.candidate = f
            self.since = self.now
        self.last_candidate = self.now
        if self.now - self.since < (5 if m == 0 else 12):
            return
        if self.active is not None:
            return  # Stay on this broadcast through intermission highlights.
        self.active = f
        self.last_valid = self.now
        self.candidate = None
        return rd


class Banner:
    def __init__(self):
        self.reader = LiveReader()
        self.tracker = Tracker()
        self.refs = {**np.load(HERE / "animation.npz"), **np.load(HERE / "banners.npz")}
        self.team_time = self.last_hit = self.last_alert = -100
        self.lower = 0

    def matches(self, name, patch, threshold):
        return (unit(patch[None])[0] @ self.refs[name].T).max() > threshold

    def translated(self, name, patch, shape, threshold):
        # Broadcast encoders can shift the graphic by a pixel or two.
        return any(
            match(patch, ref.reshape(shape))[0] > threshold for ref in self.refs[name]
        )

    def visible(self, t, im, layout):
        if layout == "wide":
            return self.translated(
                "mtl", im[17:35, 65:117], (14, 48, 3), 0.80
            ) and self.translated("goal", im[16:36, 158:233, 1], (16, 71), 0.72)
        if layout == "stack":
            return self.matches("crest", im[17:44, 31:58], 0.79) and self.matches(
                "name", im[18:29, 78:151, 1], 0.72
            )
        if layout == "sn":
            patch = im[20:43, 60:186]
            b, g, r = patch.mean(axis=(0, 1))
            if self.matches("team", patch[:, :, 1], 0.68):
                self.team_time = t
            if r - g < 65 or r - b < 40:
                return False
            return t - self.team_time < 3 and self.matches(
                "sn", patch[:, 29:98, 1], 0.70
            )
        return False

    def update(self, t, im):
        self.reader.now = t
        rd = self.reader.read(im)
        tr = self.tracker
        event = tr.update(t, rd)
        if event == "goal":
            event = "score"
        if (
            rd
            and tr.score is not None
            and rd[1] == tr.score - 1
            and rd[2] is not None
            and rd[2] == tr.opponent
        ):
            self.lower += 1
            if self.lower >= 20 and tr.run >= 20:
                tr.score = rd[1]
                self.lower = 0
                event = "reversal"
        else:
            self.lower = 0
        if self.visible(t, im, self.reader.active):
            if 0 < t - self.last_hit < 0.45 and t - self.last_alert > 8:
                event = "animation"
                self.last_alert = t
            self.last_hit = t
        return rd, event


def match(image, ref):
    # Per-channel normalized cross-correlation on tiny scoreboard patches.
    if image.ndim == 2:
        image = image[..., None]
        ref = ref[..., None]
    h, w = ref.shape[:2]
    r = ref.astype("f")
    r -= r.mean(axis=(0, 1))
    windows = np.lib.stride_tricks.sliding_window_view(
        image.astype("f"), (h, w), axis=(0, 1)
    )
    a = windows - windows.mean(axis=(-2, -1), keepdims=True)
    dot = np.einsum("ijchw,hwc->ij", a, r)
    norm = np.sqrt(np.einsum("ijchw,ijchw->ij", a, a) * (r * r).sum())
    scores = dot / np.maximum(norm, 1e-6)
    y, x = np.unravel_index(scores.argmax(), scores.shape)
    return scores[y, x], int(x), int(y)
