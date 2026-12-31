"""Exercise the visible fixed-version contract without network access."""
import unittest
from pathlib import Path

from scripts.check_catalog import TOPICS, platform_issues, release_pins

ROOT = Path(__file__).resolve().parents[1]


class TestPlatform(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = ["README.md", "topics/README.md", "topics/attention-fusion-map.md"]
        paths.extend(f"topics/{name}/{layer}" for name in TOPICS
                     for layer in ("platform.md", "papers/README.md"))
        cls.docs = {path: (ROOT / path).read_text(encoding="utf8") for path in paths}

    def changed(self, path, old, new):
        self.assertIn(old, self.docs[path])
        return platform_issues({**self.docs, path: self.docs[path].replace(old, new, 1)})

    def test_complete_platform(self):
        self.assertEqual(platform_issues(self.docs), [])

    def test_stale_homepage(self):
        tag = release_pins(self.docs["topics/README.md"])[0][1]
        self.assertTrue(self.changed("README.md", tag, "v0.0.0"))

    def test_floating_experiment_source(self):
        sha = release_pins(self.docs["topics/README.md"])[1][-1]
        self.assertTrue(self.changed("topics/kernels-compilers/platform.md", f"/blob/{sha}/", "/blob/main/"))

    def test_missing_or_duplicate_scope(self):
        for replacement in ("", "<br>**本版观测** · A<br>**代理实验** · "):
            with self.subTest(replacement=replacement):
                issues = self.changed("topics/kernels-compilers/papers/README.md", "<br>**本版观测** · ", replacement)
                self.assertTrue(any("verification scope" in issue for issue in issues))

    def test_wrong_scope_total(self):
        self.assertTrue(self.changed("topics/README.md", "**代理实验（", "**代理实验（0"))
