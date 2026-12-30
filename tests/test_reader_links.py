"""Reader link regressions. The catalog-only test suite has no Mistune dependency."""
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(find_spec('mistune'), 'install the optional reader dependency')
class ReaderLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scripts = Path(__file__).resolve().parents[1] / 'scripts'
        with patch.object(sys, 'path', [str(scripts), *sys.path]):
            import build_reader
        cls.reader = build_reader

    def test_relative_links_and_searchable_text(self):
        raw = '[local](#topic) and [other](other.md#question)'
        row = dict(note=raw, gap='[report](https://example.org/?x=1&y=2)')
        self.reader.InlineLinks('topics/test.md').add_to(row, 'note', 'gap')
        self.assertEqual(row['note'], raw)
        for url in ('test.md#topic', 'other.md#question'):
            self.assertIn(f'href="{self.reader.BASE}topics/{url}"', row['note_html'])
        self.assertIn('href="https://example.org/?x=1&amp;y=2"', row['gap_html'])
        self.assertIn('target="_blank" rel="noopener noreferrer"', row['gap_html'])

    def test_unsafe_destinations_html_and_images_are_inert(self):
        row = dict(plan='[<em>X</em>](JaVaScRiPt&#58;bad) [Y](data:text/html,bad) '
                        '[Z](file:///tmp/test) [F](ftp://example.org) [P](//example.org) '
                        '![alt](https://example.org/image) <script>bad</script>')
        self.reader.InlineLinks('topics/test.md').add_to(row, 'plan')
        self.assertEqual(row['plan_html'], '&lt;em&gt;X&lt;/em&gt; Y Z F P alt &lt;script&gt;bad&lt;/script&gt;')

    def test_question_aliases_and_comparison_links(self):
        data = self.reader.catalog()
        questions = data['groups']
        cases = [c for t in data['topics'] for c in t['cases']]
        keys = [(g['topic'], key) for g in questions for key in g['anchors']]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertGreater(len(keys), len(questions))
        for rows, fields in [(questions, ['note']), (cases, ['evidence', 'gap', 'plan'])]:
            links = [(row, key) for row in rows for key in fields if '](' in row[key]]
            self.assertTrue(links)
            for row, key in links:
                self.assertIn('<a href="', row[key + '_html'])
