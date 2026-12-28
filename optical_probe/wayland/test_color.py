import unittest
from types import SimpleNamespace
from unittest.mock import patch

from optical_probe.wayland import color


def sample(index=None, value=None):
    rows = [f"{i/255} {i/255} {i/255}" for i in range(256)]
    if index is not None:
        rows[index] = value
    return "# linear\nLUT_1D_SIZE 256\n" + "\n".join(rows)


class ColorTests(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(color.parse(sample()), [(i*257,)*3 for i in range(256)])

    def test_unsafe_input(self):
        for text in ("", sample().replace("256", "257", 1), sample(0, ".01 0 0"),
                     sample(255, "1 1 .99"), sample(64, ".20 .25 .25"),
                     sample(127, ".5 .5 .48"), sample(100, "nan .4 .4"),
                     sample(90, ".35 .35")):
            with self.subTest(text=text[:30]), self.assertRaises(ValueError):
                color.parse(text)

    def test_panel_and_hdr(self):
        info = SimpleNamespace(hdr=False, path=color.Path("card1-DP-2"), crtc=14)
        with patch.object(color, "identity", return_value="paired"):
            self.assertEqual(color.target(info, "paired"), ("DP-2", 14))
            self.assertIsNone(color.target(info, "different"))
            info.hdr = True
            self.assertIsNone(color.target(info, "paired"))
