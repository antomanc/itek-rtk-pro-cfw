import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch, Mock

import numpy as np
import measure as m


def simulate(rgb):
    basis = np.array([[.33, .09, .04], [.08, .42, .05], [.02, .10, .35]])
    return .002 + basis @ ((np.array(rgb)/255)**[2.1, 2.2, 2.3])


class CurveTests(unittest.TestCase):
    def mock_output(self):
        guard = patch.object(m, "check_output")
        guard.start()
        self.addCleanup(guard.stop)

    def setUp(self):
        self.samples = {k: np.tile(simulate(rgb), (3, 1)) for k, rgb in m.PATCHES.items()}

    def test_recovers_mixed_channels_and_offset(self):
        result = m.analyze(self.samples)
        self.assertEqual(result["gamma_rgb"], [2.1, 2.2, 2.3])
        self.assertEqual(result["gamma_median"], 2.2)

    def test_rejects_bad_series(self):
        for label in ["clip", "drift", "repeat", "black", "singular", "inverted", "nonadditive"]:
            with self.subTest(label=label), self.assertRaises(ValueError):
                samples = {k: x.copy() for k, x in self.samples.items()}
                if label == "clip":
                    samples["white"][:] = .96
                if label == "drift":
                    samples["white2"] *= 1.15
                if label == "repeat":
                    samples["128"][2] *= 1.4
                if label == "black":
                    samples["black2"] += .02
                if label == "singular":
                    samples["B"] = samples["R"]
                if label == "inverted":
                    samples["80"] = samples["224"]
                if label == "nonadditive":
                    samples["R"] *= .65
                m.analyze(samples)

    def test_sequence_and_exposure(self):
        self.mock_output()
        proc = Mock()
        proc.poll.return_value = None
        self.n = 0

        def show(_, rgb):
            self.rgb = rgb

        def shot(exposure):
            self.n += 1
            if self.n == 1:
                return 1, 25, exposure, [1, 1, 1], 500
            return self.n, 25, exposure, simulate(self.rgb).tolist(), 0

        with patch.object(m, "show", show), patch.object(m, "shot", shot), patch("builtins.print"):
            report = m.measure(proc, aim_seconds=0)
            self.assertEqual(report["result"]["gamma_median"], 2.2)
            self.assertEqual(report["exposure_ns"], 7500000)
            self.assertEqual(self.n, 65)

    def test_cube_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"curve.cube"
            m.export_cube({"samples": self.samples}, path)
            table = m.read_cube(path)
            np.testing.assert_array_equal(table[0], [0, 0, 0])
            np.testing.assert_array_equal(table[255], [255, 255, 255])
            self.assertTrue(np.all(np.diff(table, axis=0) >= 0))
            self.assertTrue(table[128, 0] < 128 < table[128, 2])
            with self.assertRaises(FileExistsError):
                m.export_cube({"samples": self.samples}, path)

    def test_changing_exposure(self):
        self.mock_output()
        proc = Mock()
        proc.poll.return_value = None
        shots = [(n, 25, n*1000000, [.4]*3, 0) for n in range(1, 4)]
        with patch.object(m, "show"), patch.object(m, "shot", side_effect=shots):
            with self.assertRaisesRegex(ValueError, "esposizione"):
                m.measure(proc, aim_seconds=0)


if __name__ == "__main__":
    unittest.main()
