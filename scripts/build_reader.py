"""Build a self-contained reader from the canonical topic tables."""
import argparse
import json
import re
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import mistune

from check_catalog import (EXPERIMENT, EXPLICIT, GROUP, HEADING, LINK, PENDING, ROW,
                           SCOPES, TOPICS, anchors, check, fixed_experiment,
                           paper_chapters, prose_lines, release_pins)

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://github.com/sad-and-bad1231/awesome-LLM-inference-systems/blob/main/'
MD = mistune.create_markdown(escape=True, plugins=['table', 'strikethrough'])
FIELDS = ['problem', 'gap', 'approach', 'evidence', 'takeaway']


def render(value, path):
    html = MD(EXPLICIT.sub('', value)).replace('&lt;br&gt;', '<br>')
    # Historical evidence stays available without repeating it in the main reading path.
    # Only restore a plain, attribute-free disclosure. Summary text is already escaped.
    html = re.sub(r'<p>&lt;details&gt;\n&lt;summary&gt;([^<\n]+)&lt;/summary&gt;</p>'
                  r'(.*?)<p>&lt;/details&gt;</p>',
                  r'<details><summary>\1</summary>\2</details>', html, flags=re.S)
    # The downloaded file has no local Markdown siblings.
    def href(m):
        url = urljoin(BASE + path, m[1])
        return f'href="{url}" target="_blank" rel="noopener noreferrer"'
    return re.sub(r'href="([^"]*)"', href, html)


class InlineLinks(mistune.HTMLRenderer):
    """Keep searchable source text alongside escaped, inline-only reader markup."""

    def __init__(self, path):
        super().__init__(escape=True)
        self.base = BASE + path
        self.inline = mistune.InlineParser()

    def link(self, text, url, title=None):
        try:
            target = urljoin(self.base, url)
            parts = urlsplit(target)
            if (url.startswith('//') or parts.scheme not in ('http', 'https')
                    or not parts.hostname or '%' in parts.hostname):
                return text
        except ValueError:
            return text
        return f'<a href="{escape(target)}" target="_blank" rel="noopener noreferrer">{text}</a>'

    def image(self, text, url, title=None):
        return text

    def add_to(self, entry, *fields):
        for field in fields:
            value = entry[field]
            entry[field + '_html'] = self.render_tokens(self.inline(value, {}), mistune.BlockState())


def paper(line, path, group, number):
    year, title, venue, body = line[2:-2].split(' | ', 3)
    match = re.match(r'\[(.+?)\]\((https?://[^ ]+?)\)(?:$| )', title)
    if not match:
        raise ValueError(title)
    parts = re.split(r'\*\*\[(problem|gap|approach|evidence|takeaway)\]\*\*', body)
    if len(parts) > 1 and parts[1::2] != FIELDS:
        raise ValueError(title)
    fields = [render(x.strip().removesuffix('<br>'), path) for x in parts[2::2]]
    if not fields:
        summary, _, question = body.partition('<br>**待核问题**')
        fields = ['', '', '', render(summary, path),
                  render('**待核问题** ' + question, path) if question else '']
    return dict(id=number, group=group, year=year, title=match[1], url=match[2],
                venue=render(venue, path), fields=fields, brief=len(parts) == 1,
                pending=bool(PENDING.search(line)))


def resource(path, text, kind='专题', topic=-1, name=None):
    """Heading offsets include H1–H6 so deep links work in lazy-loaded articles."""
    sections, aliases = {}, []
    offset = 0
    for line in prose_lines(text):
        alias = EXPLICIT.fullmatch(line)
        if alias:
            aliases.append(alias[1])
        if HEADING.match(line):
            key = next(iter(anchors(line)))
            slug = key
            suffix = 0
            while slug in sections:
                suffix += 1
                slug = f'{key}-{suffix}'
            for label in [slug, *aliases]:
                sections[label] = offset
            aliases = []
            offset += 1
    # Bookmark aliases may precede the article title.
    title = re.search(r'^# (.+)$', text, re.M)
    return dict(name=name or (title[1] if title else path), path=path, kind=kind,
                topic=topic, sections=sections, html=render(text, path))


def redirects(path, text):
    """Use the visible compatibility index as the single source for legacy links."""
    for line in text.splitlines():
        keys = EXPLICIT.findall(line)
        if keys and (link := LINK.search(line)):
            dest, _, section = urljoin(path, link[1]).partition('#')
            for key in keys:
                yield path + '#' + key, [dest, section]


def outline(text):
    """Keep chapter introductions and analysis. The dated rows live in the comparison UI."""
    lines = []
    table = False
    for line in text.splitlines():
        if line.startswith('| Year | Paper |'):
            table = True
        if table and not line.startswith('|'):
            table = False
        if not table:
            lines.append(line)
            if line.startswith('##### '):
                lines.append('\n[查看本组论文](#' + next(iter(anchors(line))) + ')')
    return '\n'.join(lines)


def catalog():
    topics, groups, papers, resources = [], [], [], []
    docs = {p.relative_to(ROOT).as_posix(): p.read_text(encoding='utf8')
            for p in sorted((ROOT / 'topics').rglob('*.md'))}
    index = docs['topics/README.md']
    platform = index.split('## 固定实验平台\n')[1].split('\n## ')[0]
    baseline = dict(
        pair=' + '.join(f'{label} {tag}' for label, tag, _, _ in release_pins(index)),
        scopes=SCOPES,
        summary=render(platform.split('| 专题与固定版本入口')[0], 'topics/README.md'),
        guide=render(platform.split('### 验证范围\n')[1], 'topics/README.md'),
    )
    names = dict((m[2], m[1]) for m in re.finditer(
        r'^\| \[(.+?)\]\(([-a-z]+)/platform\.md#固定平台实验\)', platform, re.M))
    legacy = {}
    for i, name in enumerate(TOPICS):
        root = f'topics/{name}'
        landing = root + '.md'
        legacy.update(redirects(landing, docs[landing]))
        path = root + '/papers/README.md'
        lab = root + '/platform.md'
        experiment = fixed_experiment(docs[lab]).strip().split('\n\n', 1)[1]
        compare = docs[path].split('## 同题对照\n', 1)[1]
        lead, compare = compare.split('**从上游到企业实现**')
        bridge, compare = compare.split('**重点问题**')
        compare, menu = compare.split('### 问题速查')
        topic = dict(slug=name, name=names[name], experiment=render(experiment, lab),
                     lead=render(lead, path), bridge=render(bridge, path), cases=[])
        topics.append(topic)
        lookup = {}
        direction = None
        for filename, body in paper_chapters(docs, name).items():
            chapter = root + '/papers/' + filename
            inline = InlineLinks(chapter)
            aliases = []
            family = None
            for line in body.splitlines():
                if not line.strip():
                    continue
                alias = EXPLICIT.fullmatch(line)
                if alias:
                    aliases.append(alias[1])
                    continue
                if GROUP.match(line):
                    direction = line[4:].rsplit(' (', 1)[0]
                elif line.startswith('#### '):
                    family = line[5:]
                elif line.startswith('##### '):
                    question = line[6:]
                    key = next(iter(anchors(line)))
                    if not direction or not family or key in lookup:
                        raise ValueError(question)
                    group = len(groups)
                    lookup[key] = group
                    groups.append(dict(id=group, topic=i, direction=direction, path=chapter,
                                       family=family, name=question, anchors=[key, *aliases],
                                       note='', ids=[]))
                elif line.startswith('**同题辨析** · '):
                    groups[group]['note'] = line.split(' · ', 1)[1]
                    inline.add_to(groups[group], 'note')
                elif ROW.match(line):
                    item = paper(line, chapter, group, len(papers))
                    groups[group]['ids'].append(item['id'])
                    papers.append(item)
                aliases = []
        for key, g in lookup.items():
            entry = groups[g]
            count = len(entry['ids'])
            filename = Path(entry['path']).name
            if not entry['note'] or not count or f']({filename}#{key})（{count}）' not in menu:
                raise ValueError(entry['name'])
        inline = InlineLinks(path)
        for line in compare.splitlines():
            if not line.startswith('| **'):
                continue
            label, evidence, gap = line[2:-2].split(' | ')
            scope = EXPERIMENT.search(gap)
            if not scope:
                raise ValueError(f'Missing verification scope: {label}')
            question, links = label.split('<br>')
            resolved = []
            for title, filename, key in re.findall(r'\[([^\]]+)\]\(([^#)]+)#([^)]+)\)', links):
                g = lookup[key]
                if Path(groups[g]['path']).name != filename:
                    raise ValueError(f'Wrong comparison chapter: {title}')
                entries = [papers[k] for k in groups[g]['ids']]
                exact = [p for p in entries if p['title'].split(':')[0].strip() == title.strip()]
                choices = exact or [p for p in entries if p['title'].startswith(title.strip())]
                if len(choices) != 1:
                    raise ValueError(f'Ambiguous comparison: {title}')
                resolved.append((title.strip(), g, choices[0]['id']))
            if not resolved or len(resolved) != len(LINK.findall(links)):
                raise ValueError(label)
            topic['cases'].append(dict(name=question.strip('*'), evidence=evidence,
                                       gap=gap[:scope.start()], scope=scope[1],
                                       plan=scope[2], targets=resolved))
            inline.add_to(topic['cases'][-1], 'evidence', 'gap', 'plan')
        for file, kind in [(root + '/industry.md', '工业'), (lab, '平台'),
                           (landing, '专题'), (path, '研究导读')]:
            resources.append(resource(file, docs[file], kind, i))
        for filename, body in paper_chapters(docs, name).items():
            resources.append(resource(root + '/papers/' + filename, outline(body), '研究导读', i))
    for path, title in [('topics/README.md', '专题目录与跨专题诊断'),
                        ('topics/attention-fusion-map.md', 'Attention 与融合路径'),
                        ('README.md', '首页与全局综述'), ('CURATION.md', '维护与证据规则')]:
        resources.append(resource(path, (ROOT / path).read_text(), name=title))
    for folder, kind in [('frontiers', '前沿'), ('communities', '上游'), ('organizations', '企业')]:
        for file in sorted((ROOT / folder).rglob('*.md')):
            path = file.relative_to(ROOT).as_posix()
            text = file.read_text(encoding='utf8')
            if path == 'frontiers/README.md':
                legacy.update(redirects(path, text))
            if path in {'communities/engineering-map.md', 'communities/research-labs.md',
                        'organizations/china-engineering.md', 'organizations/global-engineering.md'}:
                category = '工程索引'
            elif path in {'organizations/README.md', 'organizations/SOURCE_CHRONOLOGY.md'}:
                category = '专题'
            else:
                category = kind
            resources.append(resource(path, text, category))
    order = ["工业", "平台", "前沿", "专题", "工程索引", "上游", "企业", "研究导读"]
    resources.sort(key=lambda r: (order.index(r["kind"]), r["path"].endswith("frontier-scan.md")))
    return dict(topics=topics, groups=groups, papers=papers, resources=resources,
                baseline=baseline, legacy=legacy)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    out = parser.parse_args().output
    if out.suffix.lower() != '.html':
        parser.error('output must be an HTML file')
    errors = check(ROOT)
    if errors:
        raise SystemExit('\n'.join(errors))
    data = catalog()
    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    template = Path(__file__).with_name('reader.html').read_text()
    out.write_text(template.replace('<!--DATA-->', payload), encoding='utf8')
    print(out, len(data['groups']), 'questions,', len(data['papers']), 'papers')
