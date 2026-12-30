import unittest

from scripts.lib.chapters import TocHeading, build_chapters, flat_toc, heading_texts, slice_blocks


class TestChapters(unittest.TestCase):
    def test_heading_texts_and_slice(self) -> None:
        text = "Intro para\n\n## First\n\nBody one\n\n## **Second**\n\nBody two"
        self.assertEqual(heading_texts(text), ["First", "Second"])
        self.assertEqual(slice_blocks(text, None, 0), "Intro para")
        self.assertEqual(slice_blocks(text, 0, 1), "## First\n\nBody one")
        self.assertEqual(slice_blocks(text, 1, None), "## **Second**\n\nBody two")

    def test_build_chapters_splits_mid_page(self) -> None:
        src = {
            1: "Preface\n\n## Chapter One\n\nText A",
            2: "Text B\n\n## Chapter Two\n\nText C",
        }
        bn = {
            1: "ভূমিকা পাঠ\n\n## প্রথম অধ্যায়\n\nপাঠ ক",
            2: "পাঠ খ\n\n## দ্বিতীয় অধ্যায়\n\nপাঠ গ",
        }
        toc = [
            TocHeading(title="Chapter One", level=1, page=1),
            TocHeading(title="Chapter Two", level=1, page=2),
        ]
        chapters = build_chapters(2, toc, src.__getitem__, bn.get)
        self.assertEqual(len(chapters), 3)
        self.assertEqual(chapters[0].title_bn, "ভূমিকা")
        self.assertEqual(chapters[1].title_bn, "প্রথম অধ্যায়")
        self.assertEqual(len(chapters[1].segments), 2)
        self.assertEqual(chapters[1].segments[1].bn, "পাঠ খ")
        self.assertEqual(chapters[2].title_bn, "দ্বিতীয় অধ্যায়")
        self.assertEqual(chapters[2].segments[0].bn, "## দ্বিতীয় অধ্যায়\n\nপাঠ গ")

    def test_heading_only_chapter_merges_into_next(self) -> None:
        src = {1: "> بِسْمِ اللّٰهِ\n\n## Part\n\n## Chapter\n\nText"}
        toc = [TocHeading(title="Part", level=1, page=1), TocHeading(title="Chapter", level=1, page=1)]
        chapters = build_chapters(1, toc, src.__getitem__, lambda n: None)
        self.assertEqual([c.title_src for c in chapters], ["Part - Chapter"])
        self.assertEqual([s.page for s in chapters[0].segments], [1])
        self.assertTrue(chapters[0].segments[0].src.startswith("> "))

    def test_part_stays_on_its_chapter_and_sections_stay_inside(self) -> None:
        src = {1: "## Chapter\n\nText\n\n## Section\n\nMore"}
        toc = [TocHeading("Chapter", 1, 1, part="Book One"), TocHeading("Section", 2, 1)]
        chapters = build_chapters(1, toc, src.__getitem__, lambda n: None)
        self.assertEqual([(c.part, c.title_src) for c in chapters], [("Book One", "Chapter")])
        self.assertEqual([s.title_src for s in chapters[0].subs], ["Section"])

    def test_flat_toc_groups_pages(self) -> None:
        pages = {i: f"{i} - narration text" for i in range(1, 15)}
        toc = flat_toc(14, pages.__getitem__, size=10)
        self.assertEqual(len(toc), 2)
        self.assertEqual(toc[0].title_bn, "অংশ ১–১০")
        self.assertEqual(toc[1].title_bn, "অংশ ১১–১৪")


if __name__ == "__main__":
    unittest.main()
