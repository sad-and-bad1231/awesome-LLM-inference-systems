"""Regression checks for the three reading layers and legacy bookmarks."""
import unittest
from pathlib import Path

from scripts.check_catalog import (TOPICS, anchors, layer_issues, paper_chapters,
                                   question_issues)


class ReadingLayerTests(unittest.TestCase):
    def setUp(self):
        self.docs = {
            "topics/a.md": '[工业](a/industry.md) [平台](a/platform.md) [研究](a/papers/README.md)\n'
                           '- <a name="prior"></a><a name="current"></a>[位置](a/industry.md#current)',
            "topics/a/industry.md": '<a id="prior"></a>\n## Current\n## Other',
            "topics/a/platform.md": "# 平台",
            "topics/a/papers/README.md": "# 研究",
        }

    def test_inline_and_standalone_aliases(self):
        self.assertIn("prior", anchors(self.docs["topics/a.md"]))
        self.assertIn("prior", anchors(self.docs["topics/a/industry.md"]))
        self.assertEqual(layer_issues(self.docs, "topics/a", "topics/a.md"), [])

    def test_existing_but_misdirected_bookmark(self):
        self.docs["topics/a.md"] = self.docs["topics/a.md"].replace("#current", "#other")
        issues = layer_issues(self.docs, "topics/a", "topics/a.md")
        self.assertTrue(any("incorrect compatibility" in item for item in issues))

    def test_missing_layer(self):
        del self.docs["topics/a/platform.md"]
        self.assertTrue(layer_issues(self.docs, "topics/a", "topics/a.md"))

    def test_question_link_must_match_chapter(self):
        menu = "### 问题速查\n[路径](02.md#路径)（1）\n## Papers (1)"
        chapters = {"01.md": "##### 路径？\n**同题辨析** · 对照。\n| 2026 | 论文 |"}
        self.assertTrue(question_issues(menu, chapters))
        self.assertEqual(question_issues(menu.replace("02.md", "01.md"), chapters), [])

    def test_chapter_order_and_partial_card(self):
        self.docs["topics/a/papers/02.md"] = "# 续篇"
        self.docs["topics/a/papers/01.md"] = (
            "##### 选择？\n**同题辨析** · 分支。\n| 2026 | 论文 | **[problem]** 路径。 |"
        )
        chapters = paper_chapters(self.docs, "a")
        self.assertEqual(list(chapters), ["01.md", "02.md"])
        menu = "### 问题速查\n[选择](01.md#选择)（1）\n## Papers (1)"
        self.assertTrue(any("paper card" in e for e in question_issues(menu, chapters)))

    def test_frontier_routes_connect_three_layers_to_topic_evidence(self):
        root = Path(__file__).resolve().parents[1] / 'frontiers'
        landing = (root / 'README.md').read_text(encoding='utf8')
        industry = (root / 'industry.md').read_text(encoding='utf8')
        for name in ('agent', 'evolution', 'diffusion', 'shared-evidence', 'interactive'):
            with self.subTest(paradigm=name):
                path = f'papers/{name}.md'
                chapter = (root / path).read_text(encoding='utf8')
                row, = [line for line in landing.splitlines() if f']({path})' in line]
                for layer in ('industry', 'platform'):
                    link = row.split(f']({layer}.md#', 1)[1].split(')', 1)[0]
                    self.assertIn(f'](../{layer}.md#{link})', chapter)
                self.assertIn(f']({path})', industry)
                self.assertIn('](../../topics/', chapter)

    def test_existing_questions_have_landing_links(self):
        topics = Path(__file__).resolve().parents[1] / "topics"
        for name in TOPICS:
            landing = anchors((topics / (name + ".md")).read_text(encoding="utf8"))
            for file in (topics / name / "papers").glob("*.md"):
                for heading in file.read_text(encoding="utf8").splitlines():
                    if heading.startswith("##### "):
                        self.assertTrue(anchors(heading) <= landing, f"{file}: {heading}")
