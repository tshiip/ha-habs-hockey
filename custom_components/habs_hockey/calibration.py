"""Generate a live UTC timecode without FFmpeg font or drawtext dependencies."""
import time
import threading
from statistics import median
import numpy as np

GLYPHS = dict(zip("0123456789:. UTC", (
    "75557", "26227", "71747", "71717", "55711",
    "74717", "74757", "71111", "75757", "75717",
    "02020", "00002", "00000", "55557", "72222", "74447",
)))


def render(frame, text, top, scale, color):
    left = (640 - scale * (4 * len(text) - 1)) // 2
    for char in text:
        for row, bits in enumerate(GLYPHS[char]):
            y = top + row * scale
            for col in range(3):
                if int(bits) & (4 >> col):
                    x = left + col * scale
                    frame[y:y+scale, x:x+scale] = color
        left += scale * 4


def feed(proc, timing):
    frame = np.zeros((360, 640), dtype=np.uint8)
    render(frame, "UTC", 78, 7, 175)
    deadline = time.monotonic()
    try:
        with proc.stdin as pipe:
            while proc.poll() is None:
                stamp = time.time_ns() // 100_000_000
                timing.generated(stamp, time.monotonic())
                label = time.strftime("%H:%M:%S", time.gmtime(stamp // 10))
                frame[145:225] = 0
                render(frame, f"{label}.{stamp % 10}", 145, 15, 255)
                data = memoryview(frame).cast("B")
                while data:
                    n = pipe.write(data)
                    if not n:
                        return
                    data = data[n:]
                deadline = max(deadline + .1, time.monotonic())
                time.sleep(max(0, deadline - time.monotonic()))
    except BrokenPipeError:
        pass


class Timing:
    """One calibration session. Match zero-latency H264 PES starts to input frames."""

    def __init__(self):
        self.lock = threading.Lock()
        self.frames = {}
        self.warmup = []
        self.index = 0
        self.tail = b""
        self.first_pts = self.first_generated = self.first_delay = None
        self.target = self.target_index = self.sent = None
        self.baseline = None
        self.values = {"samples": 0}

    def generated(self, stamp, now):
        with self.lock:
            i = self.index
            self.index += 1
            if i == 0:
                self.first_generated = now
            self.frames[i] = now
            self.frames.pop(i - 1200, None)
            self.values.update(elapsed=int(now-self.first_generated),
                               generation=round(1000*(now-self.first_generated-i/10)))
            if self.target and stamp//10 == self.target and self.target_index is None:
                self.target_index = i

    def written(self, chunk, now):
        # HTTP writes can split a 188-byte MPEG-TS packet.
        buf = self.tail + chunk
        end = len(buf) - len(buf) % 188
        self.tail = buf[end:]
        for i in range(0, end, 188):
            if buf[i] != 71 or not buf[i+1] & 64 or not buf[i+3] & 16:
                continue
            j = i + 4
            if buf[i+3] & 32:
                j += 1 + buf[j]
            if j+14 > i+188 or buf[j:j+4] != b"\x00\x00\x01\xe0" or not buf[j+7] & 128:
                continue
            a,b,c,d,f = buf[j+9:j+14]
            pts = ((a&14)<<29)|(b<<22)|((c>>1)<<15)|(d<<7)|(f>>1)
            with self.lock:
                if self.first_pts is None:
                    self.first_pts = pts
                index = round(((pts-self.first_pts) % (1<<33))/9000)
                generated = self.frames.pop(index, None)
                if generated is None:
                    continue
                delay = now-generated
                if self.first_delay is None:
                    self.warmup.append(delay)
                    if len(self.warmup) >= 10:
                        self.first_delay = median(self.warmup)
                if self.first_delay is not None:
                    self.values["delivery"] = round(1000*(delay-self.first_delay))
                self.values.update(output_ms=round(1000*delay), matched=index+1)
                if index == self.target_index:
                    self.sent = (generated, now)

    def snapshot(self):
        with self.lock:
            utc = int(time.time())
            if self.target is None or utc > self.target + 45:
                self.target = utc + 12
                self.target_index = self.sent = None
            return dict(self.values, target=time.strftime("%H:%M:%S", time.gmtime(self.target)))

    def tap(self, target):
        now = time.monotonic()
        with self.lock:
            if (not self.sent or time.time() > self.target+45
                    or target != time.strftime("%H:%M:%S", time.gmtime(self.target))):
                return False
            generated, sent = self.sent
            lag = now-sent
            if self.baseline is None:
                self.baseline = lag
            self.values.update(playback=round(1000*(lag-self.baseline)),
                               tv_ms=round(1000*lag), total_ms=round(1000*(now-generated)),
                               last_target=target, samples=self.values["samples"]+1)
            self.target = self.sent = None
            return True
