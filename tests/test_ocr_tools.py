import tempfile
import unittest
from pathlib import Path

from scripts.check_quran import Quran
from scripts.ocr_mistral import write_pages


class TestOcrTools(unittest.TestCase):
    def test_write_pages_applies_offset_and_refuses_overwrite(self):
        response = {"pages": [{"index": 0, "markdown": "cover"}, {"index": 1, "markdown": "# T ![a](b.jpg)"}]}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(write_pages(response, Path(tmp), start=2), 1)
            self.assertEqual((Path(tmp) / "0001.txt").read_text(encoding="utf-8"), "## T\n")
            with self.assertRaises(SystemExit):
                write_pages(response, Path(tmp), start=2)

    def test_mushaf_text_replaces_only_certain_quotations(self):
        quran = Quran([(1, "قُلْ هُوَ اللَّهُ أَحَدٌ"), (2, "اللَّهُ الصَّمَدُ")])
        self.assertEqual(quran.mushaf("﴿قل هو الله احد ۝١﴾"), "﴿قُلْ هُوَ اللَّهُ أَحَدٌ ۝١﴾")
        self.assertEqual(quran.mushaf("﴿قل هو الرحمن﴾"), "﴿قل هو الرحمن﴾")

    def test_quran_check_and_numbering(self):
        quran = Quran([(1, "قُلْ هُوَ اللَّهُ أَحَدٌ"), (2, "اللَّهُ الصَّمَدُ")])
        self.assertEqual(quran.renumber("اللَّهُ الصَّمَدُ ۝"), "اللَّهُ الصَّمَدُ ﴿٢﴾")
        self.assertEqual(quran.missing("قُلْ هُوَ اللَّهُ أَحَدٌ"), [])
        self.assertEqual(len(quran.missing("قُلْ هُوَ الرَّحْمَنُ الرَّحِيمُ")), 1)
