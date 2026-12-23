"""Generate a live UTC timecode without FFmpeg font or drawtext dependencies."""
import time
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


def feed(proc):
    frame = np.zeros((360, 640), dtype=np.uint8)
    render(frame, "UTC", 78, 7, 175)
    deadline = time.monotonic()
    try:
        with proc.stdin as pipe:
            while proc.poll() is None:
                stamp = time.time_ns() // 100_000_000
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
