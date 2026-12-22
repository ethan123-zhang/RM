import unittest

from vision_diagnostics.health_core import level_for


class LevelForTest(unittest.TestCase):

    def test_thresholds(self):
        self.assertEqual(level_for(1.0, 2.0, 3.0), 0)
        self.assertEqual(level_for(2.0, 2.0, 3.0), 1)
        self.assertEqual(level_for(3.0, 2.0, 3.0), 2)


if __name__ == '__main__':
    unittest.main()
