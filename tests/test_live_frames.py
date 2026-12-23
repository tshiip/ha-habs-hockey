import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"custom_components"/"habs_hockey"))
from live_frames import LiveFrames


class FrameTest(unittest.TestCase):
    def test_split_and_filter(self):
        video = bytes.fromhex("474100300180000001e0").ljust(188, b"\xff")
        audio = video.replace(b"\xe0", b"\xc0")
        continuation = video.replace(b"\x41", b"\x01")
        data = video + audio + continuation + video
        for size in (1, 5, 187, 188, 189, 65536):
            counter = LiveFrames()
            for i in range(0, len(data), size):
                counter.written(data[i:i+size])
            self.assertEqual(counter.latest["frames"], 2)
            self.assertLess(len(counter.tail), 188)
