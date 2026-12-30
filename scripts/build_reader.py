"""Build a self-contained reader from the canonical topic tables."""
import argparse
import json
import re
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import mistune

from check_catalog import EXPERIMENT, GROUP, PENDING, ROW, SCOPES, TOPICS, anchors, check, release_pins

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://github.com/sad-and-bad1231/awesome-LLM-inference-systems/blob/main/'
MD = mistune.create_markdown(escape=True, plugins=['table', 'strikethrough'])
FIELDS = ['problem', 'gap', 'approach', 'evidence', 'takeaway']


def render(value, path):
    value = re.sub(r'^<a name="[^"]+"></a>$', '', value, flags=re.M)
    html = MD(value.replace('<br>', '\n\n'))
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


def catalog():
    topics, groups, papers, resources = [], [], [], []
    index = (ROOT / 'topics/README.md').read_text()
    platform = index.split('## 固定实验平台\n')[1].split('\n## ')[0]
    baseline = dict(
        pair=' + '.join(f'{label} {tag}' for label, tag, _, _ in release_pins(index)),
        scopes=SCOPES,
        summary=render(platform.split('| 专题与固定版本入口')[0], 'topics/README.md'),
        guide=render(platform.split('### 验证范围\n')[1], 'topics/README.md'),
    )
    names = dict((m[2], m[1]) for m in re.finditer(
        r'^\| \[(.+?)\]\(([-a-z]+)\.md#固定平台实验\)', platform, re.M))
    for i, name in enumerate(TOPICS):
        path = f'topics/{name}.md'
        text = (ROOT / path).read_text()
        front, body = text.split('## Papers (', 1)
        intro, compare = front.split('## 同题对照\n', 1)
        experiment = intro.split('### 固定平台实验\n')[1].split('### 上游与跨平台资料\n')[0]
        # The panel supplies a common version line above its topic-specific details.
        experiment = experiment.strip().split('\n\n', 1)[1]
        lead, compare = compare.split('**从上游到企业实现**')
        bridge, compare = compare.split('**重点问题**')
        compare, menu = compare.split('### 问题速查')
        topic = dict(slug=name, name=names[name], experiment=render(experiment, path),
                     lead=render(lead, path), bridge=render(
            re.sub(r'\[([^\]]+)\]\(#[^)]+\)', r'\1', bridge), path), cases=[])
        topics.append(topic)
        lookup = {}
        inline = InlineLinks(path)
        aliases = []
        for line in body.splitlines():
            if not line.strip():
                continue
            # A renamed question retains its previous anchors directly above the heading.
            alias = re.fullmatch(r'<a name="([^"]+)"></a>', line)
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
                if key in lookup:
                    raise ValueError(question)
                group = len(groups)
                lookup[key] = group
                groups.append(dict(id=group, topic=i, direction=direction,
                                   family=family, name=question, anchors=[key, *aliases],
                                   note='', ids=[]))
            elif line.startswith('**同题辨析** · '):
                groups[group]['note'] = line.split(' · ', 1)[1]
                inline.add_to(groups[group], 'note')
            elif ROW.match(line):
                item = paper(line, path, group, len(papers))
                groups[group]['ids'].append(item['id'])
                papers.append(item)
            aliases = []
        for key, g in lookup.items():
            entry = groups[g]
            count = len(entry['ids'])
            if not entry['note'] or not count or f'](#{key})（{count}）' not in menu:
                raise ValueError(entry['name'])
        for line in compare.splitlines():
            if not line.startswith('| **'):
                continue
            label, evidence, gap = line[2:-2].split(' | ')
            scope = EXPERIMENT.search(gap)
            if not scope:
                raise ValueError(f'Missing verification scope: {label}')
            question, links = label.split('<br>')
            targets = [(title, lookup[key]) for title, key in
                       re.findall(r'\[([^\]]+)\]\(#([^)]+)\)', links)]
            resolved = []
            for label, g in targets:
                entries = [papers[k] for k in groups[g]['ids']]
                exact = [p for p in entries if p['title'].split(':')[0].strip() == label.strip()]
                choices = exact or [p for p in entries if p['title'].startswith(label.strip())]
                if len(choices) != 1:
                    raise ValueError(f'Ambiguous comparison: {label}')
                resolved.append((label.strip(), g, choices[0]['id']))
            if not targets:
                raise ValueError(label)
            topic['cases'].append(dict(name=question.strip('*'), evidence=evidence,
                                       gap=gap[:scope.start()], scope=scope[1],
                                       plan=scope[2], targets=resolved))
            inline.add_to(topic['cases'][-1], 'evidence', 'gap', 'plan')
        for part in intro.split('\n## ')[1:]:
            heading, section = part.split('\n', 1)
            resources.append(dict(name=names[name]+' · '+heading, kind='专题', topic=i,
                                  anchor=next(iter(anchors('## ' + heading))), html=render(section, path)))
    for name, body in [
        ('vLLM-HUST 公开项目', index.split('### vLLM-HUST 公开项目')[1].split('\n## ')[0]),
        ('跨专题的六个判断', index.split('### 跨专题的六个判断')[1].split('### 同一问题')[0]),
        ('企业与上游对照', index.split('### 同一问题')[1].split('### 证据怎么读')[0].split('\n', 1)[1]),
        ('证据怎么读', index.split('### 证据怎么读')[1].split('[离线比较器')[0])
    ]:
        resources.insert(0, dict(name=name, kind='专题', topic=-1,
                                 html=render(body, 'topics/README.md')))
    for path, title in [('frontiers/README.md', '研究前沿与待观察方向'),
                        ('topics/attention-fusion-map.md', 'Attention 与融合路径'),
                        ('README.md', '全局综述')]:
        text = (ROOT / path).read_text()
        if path == 'README.md':
            text = text.split('## Surveys')[1].split('## Technical Topics')[0]
        resources.append(dict(name=title, kind='专题', topic=-1, html=render(text, path)))
        if path == 'frontiers/README.md':
            headings = re.findall(r'^#{2,3} .+$', text, re.M)
            resources[-1].update(path=path, sections=[next(iter(anchors(h))) for h in headings])
    for folder in ['communities', 'organizations']:
        for file in sorted((ROOT / folder).glob('*.md')):
            text = file.read_text()
            resources.append(dict(name=text.splitlines()[0].strip('# '), path=file.relative_to(ROOT).as_posix(),
                                  kind='上游' if folder == 'communities' else '企业',
                                  topic=-1, html=render(text, file.relative_to(ROOT).as_posix())))
    return dict(topics=topics, groups=groups, papers=papers, resources=resources,
                baseline=baseline)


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
