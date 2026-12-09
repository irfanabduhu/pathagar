import json
import tempfile
import unittest
from pathlib import Path

from scripts.lib.books import load_books


class TestBooks(unittest.TestCase):
    def test_load_and_validate_book(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bdir = root / "sample-book"
            (bdir / "src").mkdir(parents=True)
            (bdir / "bn").mkdir(parents=True)

            (bdir / "meta.json").write_text(
                json.dumps(
                    {
                        "id": "sample-book",
                        "source_type": "text",
                        "lang": "fr",
                        "dir": "ltr",
                        "name": "Essai",
                        "author": "Auteur",
                        "printed_pages": [1],
                        "headings": [{"title": "Chapitre I", "level": 1, "page": 1}],
                    }
                ),
                encoding="utf-8",
            )
            (bdir / "book.json").write_text(
                json.dumps(
                    {
                        "title_bn": "প্রবন্ধ",
                        "author_bn": "লেখক",
                        "category": "প্রবন্ধ",
                        "style": "literary",
                        "added": "2026-12-09",
                    }
                ),
                encoding="utf-8",
            )
            (bdir / "src" / "0001.txt").write_text("## Chapitre I\n\nBonjour le monde.\n", encoding="utf-8")
            (bdir / "bn" / "0001.md").write_text("## প্রথম অধ্যায়\n\nপৃথিবীকে শুভেচ্ছা।\n", encoding="utf-8")

            books, errors = load_books(root, validate=True)
            self.assertEqual(errors, [])
            self.assertEqual(len(books), 1)
            self.assertEqual(books[0].lang_dir, "ltr")
            self.assertEqual(books[0].translated, {1})
            self.assertEqual(books[0].chapters[0].title_bn, "প্রথম অধ্যায়")

    def test_invalid_date_and_style_fail_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bdir = root / "bad-book"
            (bdir / "src").mkdir(parents=True)
            (bdir / "bn").mkdir(parents=True)
            (bdir / "meta.json").write_text(
                json.dumps({"id": "bad-book", "lang": "en", "printed_pages": [1], "headings": []}),
                encoding="utf-8",
            )
            (bdir / "book.json").write_text(
                json.dumps({"title_bn": "ভুল", "style": "unknown", "added": "2026/12/09"}),
                encoding="utf-8",
            )
            (bdir / "src" / "0001.txt").write_text("Hello\n", encoding="utf-8")

            _, errors = load_books(root, validate=True)
            self.assertEqual(len(errors), 2)


if __name__ == "__main__":
    unittest.main()
