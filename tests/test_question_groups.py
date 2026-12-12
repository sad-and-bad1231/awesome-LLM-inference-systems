"""Keep the fine-grained question index attached to actual evidence."""
import unittest

from scripts.check_catalog import question_issues


EXAMPLE = """### 问题速查

- [哪里慢？](#哪里慢)（1）

## Papers (1)
### Direction (1)
#### Family
##### 哪里慢？

**同题辨析** · 看等待。

| 2025 | [Paper](https://example.org/) | Conference | **全文待重核。**<br>**待核问题** 基线相同吗？ |
"""


class TestQuestions(unittest.TestCase):
    def test_valid_membership(self):
        self.assertEqual(question_issues(EXAMPLE), [])

    def test_stale_count(self):
        self.assertTrue(question_issues(EXAMPLE.replace("（1）", "（2）")))

    def test_orphan_paper(self):
        changed = EXAMPLE.replace("| 2025", "#### Other\n| 2025")
        self.assertIn("paper outside question group", question_issues(changed))

    def test_pending_even_with_five_fields(self):
        changed = EXAMPLE.replace("**待核问题** ", "**[problem]** ")
        self.assertTrue(any("pending" in item for item in question_issues(changed)))

    def test_duplicate_question(self):
        changed = EXAMPLE.replace("##### 哪里慢？", "##### 哪里慢？\n##### 哪里慢？")
        self.assertTrue(any("duplicate question" in item for item in question_issues(changed)))

    def test_missing_summary(self):
        self.assertTrue(question_issues(EXAMPLE.replace("同题辨析", "其他")))

    def test_missing_menu(self):
        self.assertTrue(question_issues(EXAMPLE.replace("问题速查", "其他")))
