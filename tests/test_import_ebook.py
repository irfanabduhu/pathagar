import unittest

from scripts.import_ebook import chunk_blocks, extract_headings_from_pages


class TestImportEbook(unittest.TestCase):
    def test_chunk_blocks_preserves_headings(self) -> None:
        blocks = [
            "## Chapter One",
            "A" * 500,
            "B" * 500,
            "## Chapter Two",
            "C" * 500,
        ]
        pages = chunk_blocks(blocks, target_chars=1200)
        self.assertEqual(len(pages), 2)
        headings = extract_headings_from_pages(pages)
        self.assertEqual(
            headings,
            [
                {"title": "Chapter One", "level": 1, "page": 1},
                {"title": "Chapter Two", "level": 1, "page": 2},
            ],
        )

    def test_chunk_blocks_splits_long_chapter(self) -> None:
        blocks = ["## Long Chapter", "A" * 600, "B" * 600, "## Next", "C" * 300]
        pages = chunk_blocks(blocks, target_chars=900)
        self.assertEqual(len(pages), 3)
        headings = extract_headings_from_pages(pages)
        self.assertEqual(
            headings,
            [
                {"title": "Long Chapter", "level": 1, "page": 1},
                {"title": "Next", "level": 1, "page": 3},
            ],
        )


if __name__ == "__main__":
    unittest.main()
