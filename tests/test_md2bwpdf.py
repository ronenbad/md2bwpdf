import argparse
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import md2bwpdf  # noqa: E402


class TestMd2BwPdf(unittest.TestCase):
    def test_ensure_blank_line_before_lists(self):
        src = "Intro paragraph\n1. First\n   - Nested\n2. Second\n"
        out = md2bwpdf.ensure_blank_line_before_lists(src)
        self.assertIn("Intro paragraph\n\n1. First", out)
        self.assertIn("1. First\n    - Nested", out)

    def test_ensure_blank_line_ignores_fences(self):
        src = "```\nIntro\n- not a list\n```"
        self.assertEqual(md2bwpdf.ensure_blank_line_before_lists(src), src)

    def test_detect_doc_dir_and_lang(self):
        self.assertEqual(md2bwpdf._detect_doc_dir_and_lang("<h1>Hello</h1>"), ("ltr", "en"))
        self.assertEqual(md2bwpdf._detect_doc_dir_and_lang("<h1>שלום</h1>"), ("rtl", "he"))
        self.assertEqual(md2bwpdf._detect_doc_dir_and_lang("<h1>مرحبا</h1>"), ("rtl", "ar"))
        # Leading <pre> code block should not override a Hebrew document's direction.
        self.assertEqual(
            md2bwpdf._detect_doc_dir_and_lang("<pre><code>int x = 1;</code></pre><p>שלום</p>"),
            ("rtl", "he"),
        )
        # Neutral content defaults to LTR.
        self.assertEqual(md2bwpdf._detect_doc_dir_and_lang("<p>12345</p>"), ("ltr", "en"))

    def test_inject_bidi_attributes_explicit_list_dir_and_no_duplicates(self):
        html_in = '<ol><li>First</li></ol><ul><li>שלום</li></ul><pre><code>x</code></pre><p dir="rtl">hi</p>'
        html_out = md2bwpdf.inject_bidi_attributes(html_in)
        self.assertIn('<ol dir="ltr">', html_out)
        self.assertIn('<ul dir="rtl">', html_out)
        self.assertIn('<pre dir="ltr">', html_out)
        self.assertIn('<p dir="rtl">hi</p>', html_out)
        self.assertNotIn('dir="rtl" dir="auto"', html_out)

    def test_build_page_css_options(self):
        with_num = md2bwpdf.build_page_css(landscape=False, font_scale_percent=100, show_page_numbers=True)
        without_num = md2bwpdf.build_page_css(landscape=True, font_scale_percent=80, show_page_numbers=False)
        self.assertIn("size: A4 portrait;", with_num)
        self.assertIn("@bottom-center", with_num)
        self.assertIn("--base-font-size: 10.500pt;", with_num)
        self.assertIn("size: A4 landscape;", without_num)
        self.assertNotIn("@bottom-center", without_num)
        self.assertIn("--base-font-size: 8.400pt;", without_num)

    def test_parse_font_size_percent(self):
        self.assertEqual(md2bwpdf._parse_font_size_percent("85"), 85.0)
        self.assertEqual(md2bwpdf._parse_font_size_percent("120%"), 120.0)
        with self.assertRaises(argparse.ArgumentTypeError):
            md2bwpdf._parse_font_size_percent("0")
        with self.assertRaises(argparse.ArgumentTypeError):
            md2bwpdf._parse_font_size_percent("abc")

    def test_parse_args_defaults(self):
        args = md2bwpdf.parse_args(["doc.md"])
        self.assertEqual(args.font_size, 100.0)
        self.assertFalse(args.landscape)
        self.assertIsNone(args.page_numbers)

        forced_on = md2bwpdf.parse_args(["doc.md", "--page-numbers", "--font-size", "110%"])
        self.assertTrue(forced_on.page_numbers)
        self.assertEqual(forced_on.font_size, 110.0)

        forced_off = md2bwpdf.parse_args(["doc.md", "--no-page-numbers"])
        self.assertFalse(forced_off.page_numbers)


if __name__ == "__main__":
    unittest.main()
