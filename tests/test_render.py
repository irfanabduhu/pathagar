import unittest

from scripts.lib.render import join_cut_pages, render_blocks, validate_bn_markdown


class TestRender(unittest.TestCase):
    def test_image_block_becomes_a_figure(self) -> None:
        html = render_blocks('![মানচিত্র "১"](map-1.webp)', "../img/b/")
        self.assertIn('<img src="../img/b/map-1.webp" alt="মানচিত্র &quot;১&quot;" loading="lazy">', html)
        self.assertIn("<figcaption>", html)
        self.assertNotIn("<img", render_blocks("![x](../secret.png)"))

    def test_footnotes_run_to_end_of_page(self) -> None:
        html = render_blocks("Body\n\n**টীকা ১:** note\n\nmore note\n\n## Next\n\nBody")
        self.assertIn('<p class="fn">more note</p>', html)
        self.assertTrue(html.endswith("<p>Body</p>"))
        self.assertEqual(render_blocks("Body\n\n---\n\nnote"), '<p>Body</p>\n<p class="fn">note</p>')

    def test_headings_paragraphs_quotes_and_emphasis(self) -> None:
        md = (
            "## প্রথম অধ্যায়\n\n"
            "এটি একটি **গুরুত্বপূর্ণ** এবং *সুন্দর* অনুচ্ছেদ।\n\n"
            "> ﴿بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ﴾\n"
            '> "পরম করুণাময় অসীম দয়ালু আল্লাহর নামে।" *(সূরা আল-ফাতিহা: ১)*'
        )
        html = render_blocks(md)
        self.assertIn("<h2>প্রথম অধ্যায়</h2>", html)
        self.assertIn("<p>এটি একটি <strong>গুরুত্বপূর্ণ</strong> এবং <em>সুন্দর</em> অনুচ্ছেদ।</p>", html)
        self.assertIn('<blockquote><span class="rtl-quote" dir="rtl">﴿بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ﴾</span>', html)
        self.assertIn("<em>(সূরা আল-ফাতিহা: ১)</em></blockquote>", html)

    def test_join_cut_pages(self) -> None:
        self.assertEqual(
            join_cut_pages(["<h2>ক</h2>\n<p>যখন বলে…</p>", "<p>… তখন আল্লাহ...</p>", "<p>...বলেন:</p>\n<p>খ</p>"]),
            [
                '<h2>ক</h2>\n<p class="cut-end">যখন বলে</p>',
                '<p class="cut-start cut-end">তখন আল্লাহ</p>',
                '<p class="cut-start">বলেন:</p>\n<p>খ</p>',
            ],
        )
        for pages in (["<p>ক…</p>", "<p>খ</p>"], ["<p>ক।</p>", "<p>…খ</p>"], ["<p>ক…</p>", ""],
                      ['<p class="fn">ক…</p>', "<p>…খ</p>"], ["<p>ক…</p>", "<blockquote>…খ</blockquote>"]):
            self.assertEqual(join_cut_pages(pages), pages)

    def test_arabic_quote_line_starting_with_ellipsis_is_rtl(self) -> None:
        html = render_blocks("> … وقال العلماء")
        self.assertIn('<span class="rtl-quote" dir="rtl">… وقال العلماء</span>', html)

    def test_inline_arabic_in_bangla_text_is_wrapped(self) -> None:
        html = render_blocks("যেমন ﴿وَسَبِّحُوهُ﴾, ﴿وَاذْكُرِ اسْمَ رَبِّكَ﴾ ও «اِقْرَأْ» (পড়ুন)। নবি ﷺ")
        span = '<span class="ar" dir="rtl" lang="ar">'
        self.assertIn(f"{span}﴿وَسَبِّحُوهُ﴾</span>, {span}﴿وَاذْكُرِ اسْمَ رَبِّكَ﴾</span>", html)
        self.assertIn(f"{span}«اِقْرَأْ»</span> (পড়ুন)", html)
        self.assertTrue(html.endswith("নবি ﷺ</p>"))  # a lone honorific stays as is
        self.assertNotIn('class="ar"', render_blocks("قال رسول الله"))  # Arabic source pages
        self.assertNotIn('class="ar"', render_blocks("> ﴿وَسَبِّحُوهُ﴾\n> অনুবাদ"))  # already styled

    def test_footnote_paragraph(self) -> None:
        html = render_blocks("মূল কথা।\n\n(১) সূরা বাকারা: ২")
        self.assertIn("<p>মূল কথা।</p>", html)
        self.assertIn('<p class="fn">(১) সূরা বাকারা: ২</p>', html)

    def test_escapes_html_and_decodes_turath_entities(self) -> None:
        html = render_blocks("A <script>alert(1)</script> &quot;quote&quot;")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&quot;quote&quot;", html)

    def test_glued_heading_not_split(self) -> None:
        # Turath quirk: a ## glued immediately to the previous line is highlighted text, not a section heading
        text = "حدثنا فلان قال:\n## إنما الأعمال بالنيات"
        html = render_blocks(text)
        self.assertNotIn("<h2>", html)
        self.assertIn("<br>إنما الأعمال بالنيات", html)

    def test_validate_bn_markdown(self) -> None:
        self.assertEqual(validate_bn_markdown("## অধ্যায় ১\n\nসাধারণ অনুচ্ছেদ।", "test.md"), [])
        self.assertTrue(validate_bn_markdown("---\ntitle: bad\n---\nText", "test.md"))
        self.assertTrue(validate_bn_markdown("### Disallowed heading", "test.md"))
        self.assertTrue(validate_bn_markdown("<div>raw html</div>", "test.md"))
        self.assertTrue(validate_bn_markdown("Here is the translation:\n\nবাংলা পাঠ", "test.md"))


if __name__ == "__main__":
    unittest.main()
