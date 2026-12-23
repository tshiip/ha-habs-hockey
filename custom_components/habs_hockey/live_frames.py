"""Count video PES starts in FFmpeg's single-video MPEG-TS output."""
import time


class LiveFrames:
    def __init__(self):
        self.tail = b""
        self.session = time.time_ns()
        self.count = 0
        self.latest = {}

    def written(self, data):
        # FFmpeg emits one video PES per compressed video packet. Count only
        # complete TS packets, even when HTTP writes split the PES header.
        buf = self.tail + data
        end = len(buf) - len(buf) % 188
        self.tail = buf[end:]
        before = self.count
        for i in range(0, end, 188):
            if buf[i] != 0x47 or buf[i+1] & 0xc0 != 0x40 or not buf[i+3] & 16:
                continue
            j = i + 4
            if buf[i+3] & 32:
                j += 1 + buf[j]
            if j+4 <= i+188 and buf[j:j+3] == b"\x00\x00\x01" and 224 <= buf[j+3] <= 239:
                self.count += 1
        if before != self.count:
            self.latest = dict(session=str(self.session), frames=self.count,
                               sent_ms=time.time_ns() // 1000000)
