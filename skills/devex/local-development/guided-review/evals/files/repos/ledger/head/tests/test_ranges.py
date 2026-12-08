import unittest

from ledger.ranges import merge_ranges


class MergeRangesTest(unittest.TestCase):
    def test_overlapping(self):
        self.assertEqual(merge_ranges([(1, 4), (2, 6)]), [(1, 6)])

    def test_disjoint(self):
        self.assertEqual(merge_ranges([(5, 6), (1, 2)]), [(1, 2), (5, 6)])

    def test_adjacent(self):
        self.assertEqual(merge_ranges([(1, 3), (3, 5)]), [(1, 5)])
