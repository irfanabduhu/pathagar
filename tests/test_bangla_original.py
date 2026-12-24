import unittest
from pathlib import Path

from scripts.lib.books import bn_path


class TestBanglaOriginal(unittest.TestCase):
    def test_bangla_book_reads_src(self):
        self.assertEqual(bn_path(Path("b"), "bn", 1), Path("b/src/0001.txt"))
        self.assertEqual(bn_path(Path("b"), "ur", 1), Path("b/bn/0001.md"))
