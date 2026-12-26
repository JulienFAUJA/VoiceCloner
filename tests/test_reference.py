import unittest

from voicecloner.engine import reference_blocks


class Reference(unittest.TestCase):
    def test_partition_has_no_gap_or_short_tail(self):
        for frames in (24000, 240000, 240001, 480000, 480001, 24000 * 263):
            blocks = list(reference_blocks(frames, 24000))
            self.assertEqual(sum(blocks), frames)
            self.assertTrue(all(24000 <= size <= 240000 for size in blocks))
            self.assertLessEqual(max(blocks) - min(blocks), 1)
