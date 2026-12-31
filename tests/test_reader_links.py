"""Reader link regressions. The catalog-only test suite has no Mistune dependency."""
import re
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
        cls.data = build_reader.catalog()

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
        self.assertEqual(self.reader.render(row['plan'], 'topics/test.md'), f"<p>{row['plan_html']}</p>\n")

    def test_question_aliases_and_comparison_links(self):
        data = self.data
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

    def test_chapters_redirects_and_frontiers(self):
        paths = {r['path']: r['sections'] for r in self.data['resources']}
        for old, (path, slug) in self.data['legacy'].items():
            self.assertIn(slug, paths[path], old)
        self.assertEqual(self.data['legacy']['topics/kv-cache-memory.md#固定平台实验'],
                         ['topics/kv-cache-memory/platform.md', '固定平台实验'])
        self.assertIn('frontiers/industry.md', paths)
        self.assertIn('frontiers/platform.md', paths)
        self.assertIn('frontiers/papers/agent.md', paths)
        for group in self.data['groups']:
            self.assertTrue(set(group['anchors']) <= paths[group['path']].keys())
            for key in group['anchors']:
                slug = self.data['topics'][group['topic']]['slug']
                self.assertEqual(self.data['legacy'][f'topics/{slug}.md#{key}'],
                                 [group['path'], group['anchors'][0]])

    def test_project_indexes_are_searchable_and_distinct_from_profiles(self):
        resources = self.data['resources']
        indexes = {r['path']: r for r in resources if r['kind'] == '工程索引'}
        self.assertIn('投机解码计数', indexes['organizations/global-engineering.md']['sections'])
        self.assertIn('结构化输出', indexes['communities/engineering-map.md']['sections'])
        self.assertIn('KernelBench', indexes['communities/engineering-map.md']['html'])
        self.assertIn('小红书', indexes['organizations/china-engineering.md']['html'])
        self.assertIn('用公开数据复算', indexes['communities/research-labs.md']['sections'])
        org = (self.reader.ROOT / 'organizations/README.md').read_text()
        listing = org.split('## China', 1)[1].split('## Historical source notes', 1)[0]
        profiles = re.findall(r'^\| \[[^]]+\]\(([^)]+)\)', listing, re.M)
        self.assertCountEqual([r['path'] for r in resources if r['kind'] == '企业'],
                              ['organizations/' + p for p in profiles])

    def test_nested_paths_and_line_breaks_in_tables(self):
        rendered = self.reader.render('| A | B |\n|---|---|\n| [X](../../a.md#b) | L<br>R |',
                                      'topics/x/papers/README.md')
        self.assertIn(f'href="{self.reader.BASE}topics/a.md#b"', rendered)
        self.assertIn('<td>L<br>R</td>', rendered)

    def test_history_disclosure_keeps_markup_escaped(self):
        body = '<details>\n<summary>旧版 <script></summary>\n\n[对照](platform.md)\n\n</details>'
        html = self.reader.render(body, 'topics/x/industry.md')
        self.assertIn('<details><summary>旧版 &lt;script&gt;</summary>', html)
        self.assertIn('topics/x/platform.md', html)
        self.assertNotIn('<script>', html)
        unsafe = self.reader.render(body.replace('<details>', '<details open>'), 'topics/x/industry.md')
        self.assertNotIn('<details', unsafe)

    def test_platform_code_does_not_shift_reader_headings(self):
        md = '# A\n\n```bash\n# comment\n```\n\n## B'
        self.assertEqual(self.reader.resource('platform.md', md)['sections'], {'a': 0, 'b': 1})
        for resource in self.data['resources']:
            if resource['kind'] != '平台':
                continue
            count = len(re.findall(r'<h[1-6]>', resource['html']))
            self.assertEqual(set(resource['sections'].values()), set(range(count)), resource['path'])

    def test_alias_before_title_is_not_the_article_name(self):
        entry = self.reader.resource('industry.md', '<a name="old"></a>\n\n# 工业实现\n')
        self.assertEqual(entry['name'], '工业实现')
        self.assertEqual(entry['sections']['old'], 0)
