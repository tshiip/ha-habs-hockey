"""Read the broadcast countdown independently of goal detection."""
from collections import deque
from .timing import TAP_WINDOW
from pathlib import Path
import numpy as np

# Keep the goal detector's original branch, append three small clock windows.
WINDOWS = {"stack": (142, 96, 17, 72), "sn": (445, 83, 15, 69),
           "wide": (714, 72, 18, 74)}
FILTER = (
    "fps=4,crop=iw*0.51:ih*0.18:0:0:exact=1,split=2[a][b];"
    "[a]scale=288:57:flags=area,format=bgr24[board];"
    "[b]scale=864:171:flags=area,format=bgr24,split=3[x][y][z];"
    + "".join(f"[{label}]crop=96:36:{x-48}:{y-18}[{name}];"
              for label,(name,(x,y,_,_)) in zip("xyz",WINDOWS.items()))
    + "[stack][sn][wide]hstack=inputs=3[row];[board][row]vstack=inputs=2"
)


def normalize(rows):
    a = rows.astype('f').reshape(len(rows), -1)
    a -= a.mean(1, keepdims=True)
    return a / np.maximum(1, np.linalg.norm(a, axis=1, keepdims=True))


def read(strip, layout, templates):
    if layout not in WINDOWS:
        return None
    i = list(WINDOWS).index(layout) * 96
    _, _, pitch, right = WINDOWS[layout]
    img = strip[:, i:i+96, 1]
    windows = np.lib.stride_tricks.sliding_window_view(img, (24,14))
    # Compare adjacent alignments for variable digit widths and clock centering.
    for count in (4, 3):
        end = right + 4 - (pitch // 2 if count == 3 else 0)
        centers = [end - pitch*j - (8 if j >= 2 else 0) for j in range(count)]
        patches = np.stack([windows[4:9, c-10:c-3] for c in centers])
        scores = (normalize(patches.reshape(-1,24,14)) @ templates[layout]).reshape(count,35,10).max(1)
        values = scores.argmax(1)
        if scores.max(1).min() < .72 or np.min(scores.max(1)-np.partition(scores,-2)[:,-2]) < .025:
            continue
        seconds = int(values[0]+10*values[1])
        minutes = int(values[2]) + (10*int(values[3]) if count == 4 else 0)
        if seconds < 60 and 0 < minutes <= 20 and minutes*60+seconds <= 1200:
            return minutes*60+seconds
    return None


def read_any(strip, templates, preferred=None):
    """Use a known badge layout when available, otherwise require agreement."""
    if preferred in WINDOWS:
        value = read(strip, preferred, templates)
        if value is not None:
            return value
    candidates = {read(strip, name, templates) for name in WINDOWS if name != preferred}
    candidates.discard(None)
    return candidates.pop() if len(candidates) == 1 else None


def display(value):
    return None if value is None else f"{value//60}:{value%60:02d}"


FRESH_SECONDS = 1.25
HISTORY_SECONDS = TAP_WINDOW + 5


def reading_at(history, when):
    """Return the latest confirmed observation at this instant, never across a gap."""
    for stamp, value in reversed(history):
        if stamp <= when:
            return value if when - stamp <= FRESH_SECONDS else None
    return None


class GameClock:
    def __init__(self):
        with np.load(Path(__file__).with_name("clock_digits.npz")) as z:
            self.templates = {k:normalize(z[k]).T for k in z}
        self.history = deque()
        self.value = self.target = self.crossed = None
        self.seen = self.changed = -100
        self.steps = 0
        self.previous = None
        self.last_frame = -100

    def update(self, now, value):
        # Once observed, the TV can still be approaching this timestamp
        # while the upstream broadcast has already cut away or stopped.
        target, crossed = self.target, self.crossed
        while self.history and now - self.history[0][0] > HISTORY_SECONDS:
            self.history.popleft()
        self._read(now, value)
        if crossed is not None and now-crossed <= TAP_WINDOW:
            self.target, self.crossed = target, crossed

    def _read(self, now, value):
        if self.previous is not None and now - self.last_frame > FRESH_SECONDS:
            self.previous = None
        self.last_frame = now
        if now-self.seen > FRESH_SECONDS:
            self.target = self.crossed = self.value = None
            self.steps = 0
        if value is None or value != self.previous:
            self.previous = value
            self.first = now
            return
        if value != self.value:
            if self.value == value+1 and .55 <= self.first-self.changed <= 1.55:
                self.steps += 1
            else:
                self.steps = 0
                self.target = self.crossed = None
            self.changed = self.first
            self.value = value
            # Timestamp the first frame of a confirmed pair.
            self.history.append((self.changed, value))
            if value == self.target:
                self.crossed = self.first
        # Repeated readings confirm that a stopped clock is still visible.
        self.history.append((now, value))
        self.seen = now
        if now-self.changed > 1.8:
            self.steps = 0
            self.target = self.crossed = None
        if self.crossed is not None and now-self.crossed > TAP_WINDOW:
            self.target = self.crossed = None
        if self.steps >= 2 and self.target is None and value >= 75:
            self.target = value-7
