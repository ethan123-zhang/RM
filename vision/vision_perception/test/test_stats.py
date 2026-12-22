import unittest

import numpy as np

from vision_perception.stats_core import compute_stats


class ComputeStatsTest(unittest.TestCase):

    def test_flat_image_has_no_edges(self):
        gray = np.full((32, 32), 128, dtype=np.uint8)
        mean, std, edge_ratio = compute_stats(gray, downscale=1)
        self.assertAlmostEqual(mean, 128.0)
        self.assertAlmostEqual(std, 0.0)
        self.assertAlmostEqual(edge_ratio, 0.0)

    def test_split_image_has_edges_and_mid_mean(self):
        gray = np.zeros((32, 32), dtype=np.uint8)
        gray[:, 16:] = 255
        mean, std, edge_ratio = compute_stats(gray, downscale=1)
        self.assertAlmostEqual(mean, 127.5)
        self.assertGreater(std, 100.0)
        self.assertGreater(edge_ratio, 0.0)


if __name__ == '__main__':
    unittest.main()
