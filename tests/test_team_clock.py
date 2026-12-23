import sys, types, unittest
from pathlib import Path
from unittest.mock import patch

pkg = types.ModuleType("clock_test_pkg")
pkg.__path__ = [str(Path(__file__).resolve().parents[1]/"custom_components"/"habs_hockey")]
sys.modules[pkg.__name__] = pkg
from clock_test_pkg import game_clock as clock
import numpy as np


class ClockTest(unittest.TestCase):
    def test_no_badge(self):
        for i, (name, (_, _, pitch, right)) in enumerate(clock.WINDOWS.items()):
            c = clock.GameClock()
            for second in range(10):
                strip = np.zeros((36,288,3), dtype=np.uint8)
                for j, digit in enumerate(map(int, str(1239-second)[::-1])):
                    x = 96*i+right+4-pitch*j-(8 if j>=2 else 0)-7
                    template = c.templates[name][:,digit].reshape(24,14)
                    strip[6:30,x:x+14,1] = ((template-template.min())*255/np.ptp(template)).astype('uint8')
                value = clock.read_any(strip,c.templates)
                self.assertEqual(value,759-second,name)
                for k in range(4):
                    c.update(second+k/4,value)
            self.assertEqual(c.crossed,9)
            self.assertIsNone(clock.read_any(np.zeros_like(strip),c.templates))

    def test_ambiguous(self):
        with patch.object(clock,'read',side_effect=[None,450,340]):
            self.assertIsNone(clock.read_any(None,None))
