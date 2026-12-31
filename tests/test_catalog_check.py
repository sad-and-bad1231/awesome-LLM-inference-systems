"""Minimal offline regression tests for the curated Markdown checker."""
import tempfile
import unittest
from pathlib import Path

from scripts.check_catalog import anchors, first_source_id, is_existing_non_markdown_target, paper_group_counts


class CatalogIdentityTests(unittest.TestCase):
    def test_existing_code_and_directory_links_are_valid_but_missing_are_not(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            code = root / "checker.py"
            code.write_text("print('ok')", encoding="utf-8")
            markdown = root / "readme.md"
            markdown.write_text("# Heading", encoding="utf-8")
            self.assertTrue(is_existing_non_markdown_target(code))
            self.assertTrue(is_existing_non_markdown_target(root))
            self.assertFalse(is_existing_non_markdown_target(root / "missing.py"))
            self.assertFalse(is_existing_non_markdown_target(markdown))

    def test_openreview_forum_and_pdf_are_one_paper(self):
        forum = "| 2026 | [One](https://openreview.net/forum?id=AbC_12) | Venue | ..."
        pdf = "| 2026 | [One](https://openreview.net/pdf?id=AbC_12) | Venue | ..."
        other = "| 2026 | [Two](https://openreview.net/forum?id=Different) | Venue | ..."
        self.assertEqual(first_source_id(forum), "openreview:AbC_12")
        self.assertEqual(first_source_id(forum), first_source_id(pdf))
        self.assertNotEqual(first_source_id(forum), first_source_id(other))

    def test_arxiv_versions_alias(self):
        abstract = "| 2026 | [Paper](https://arxiv.org/abs/2611.00967) | Preprint | ..."
        pdf = "| 2026 | [Paper](https://arxiv.org/pdf/2611.00967v2.pdf) | Preprint | ..."
        self.assertEqual(first_source_id(abstract), "arxiv:2611.00967")
        self.assertEqual(first_source_id(abstract), first_source_id(pdf))

    def test_foundation_and_topic_identity(self):
        foundation = "| [Paper](https://arxiv.org/abs/2611.00967) | arXiv | Lab | Mechanism |"
        canonical = "| 2026 | [Paper](https://arxiv.org/pdf/2611.00967v2.pdf) | Preprint | Mechanism |"
        self.assertEqual(first_source_id(foundation), first_source_id(canonical))

    def test_doi_identity(self):
        row = "| 2026 | [Paper](https://doi.org/10.1145/123.456) | Venue | ..."
        self.assertEqual(first_source_id(row), "doi:10.1145/123.456")

    def test_direction_counts_expose_offsetting_errors(self):
        body = "## Papers (2)\n### A (2)\n#### reading group\n##### question\n| 2020 | a |\n### B (0)\n| 2021 | b |"
        self.assertEqual(list(paper_group_counts(body)), [("A (2)", 2, 1), ("B (0)", 0, 1)])

    def test_direction_count_stops_at_sibling_or_end_of_papers(self):
        body = "## Papers (1)\n### A (1)\n| 2020 | a |\n### Notes\n| 2021 | b |\n## After\n### B (1)\n| 2022 | c |"
        self.assertEqual(list(paper_group_counts(body)), [("A (1)", 1, 1)])

    def test_fenced_comments_are_not_anchors(self):
        md = '# A\n````bash\n# comment\n```\n# still code\n````\n~~~\n## B\n~~~\n## After'
        self.assertEqual(anchors(md), {'a', 'after'})

    def test_github_heading_slug_and_duplicate(self):
        heads = "## Surveys — start here\n## Sample Title\n## Sample Title\n"
        self.assertEqual(
            anchors(heads),
            {"surveys--start-here", "sample-title", "sample-title-1"},
        )


if __name__ == "__main__":
    unittest.main()
