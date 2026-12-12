#!/usr/bin/env python3
"""Offline Markdown quality checks. No crawler, generated bibliography, or dependencies.

Usage: python3 scripts/check_catalog.py [--root .]
"""
import argparse
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

TOPICS = ("kernels-compilers", "kv-cache-memory", "decoding-acceleration",
          "quantization-compression", "moe-sparse-execution", "runtime-scheduling",
          "distributed-serving", "benchmarking-analysis")
ROW = re.compile(r"^\|\s*(?:19|20)\d\d\s*\|")
GROUP = re.compile(r"^### .+? \((\d+)\)\s*$", re.M)
LINK = re.compile(r"(?<!!)\[[^\]\n]+\]\(([^\n]+?)\)")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")


def anchors(markdown):
    seen = Counter()
    result = set()
    for line in markdown.splitlines():
        match = HEADING.match(line)
        if not match:
            continue
        title = re.sub(r"!?\[([^]]+)\]\([^)]+\)", r"\1", match.group(1))
        title = re.sub(r"<[^>]+>|[\x60*_~]", "", title).lower().strip()
        title = "".join(c for c in title if c in "-_ " or unicodedata.category(c)[0] not in "PS")
        slug = title.replace(" ", "-")
        idx = seen[slug]
        result.add(slug if idx == 0 else f"{slug}-{idx}")
        seen[slug] += 1
    return result


def section(text, start, end=None):
    a = text.index(start)
    b = text.find(end, a + len(start)) if end else -1
    return text[a:] if b == -1 else text[a:b]


def first_source_id(row):
    match = LINK.search(row)
    if not match:
        return None
    url = urlsplit(match.group(1).strip().split(' "')[0])
    path = unquote(url.path).rstrip("/")
    arxiv = re.search(r"/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$", path)
    if url.hostname and url.hostname.endswith("arxiv.org") and arxiv:
        return "arxiv:" + arxiv.group(1)
    if url.hostname in ("openreview.net", "www.openreview.net"):
        paper_id = parse_qs(url.query).get("id", [])
        if paper_id:
            return "openreview:" + paper_id[0]
        return "url:" + url.netloc.lower() + path.lower() + "?" + url.query
    if url.hostname in ("doi.org", "dx.doi.org"):
        return "doi:" + path.lower().lstrip("/")
    return "url:" + url.netloc.lower() + path.lower()


def is_existing_non_markdown_target(path):
    """Allow relative links to actual code/assets/directories, not nonexistent files."""
    return path.is_dir() or (path.is_file() and path.suffix.lower() != ".md")


PENDING = re.compile(r"全文待重?核|full-text pending", re.I)


def question_issues(content):
    """Check question membership, local navigation and pending evidence notes."""
    problems = []
    if "### 问题速查" not in content or "## Papers (" not in content:
        return ["missing question menu or paper section"]
    menu = section(content, "### 问题速查", "## Papers (")
    body = section(content, "## Papers (")
    current = None
    counts = Counter()
    notes = Counter()
    for line in body.splitlines():
        if line.startswith(("### ", "#### ")):
            current = None
        elif line.startswith("##### "):
            current = next(iter(anchors(line)))
            if current in counts:
                problems.append(f"duplicate question {current}")
            counts[current] = 0
        elif line.startswith("**同题辨析** · "):
            notes[current] += 1
        elif ROW.match(line):
            if not current:
                problems.append("paper outside question group")
            else:
                counts[current] += 1
            if bool(PENDING.search(line)) != ("**待核问题** " in line):
                problems.append(f"pending marker and follow-up disagree: {line[:70]}")
    for slug, n in counts.items():
        if not n or notes[slug] != 1:
            problems.append(f"empty question or missing/duplicate analysis: {slug}")
        if menu.count(f"](#{slug})（{n}）") != 1:
            problems.append(f"question menu count mismatch: {slug}")
    if len(re.findall(r"\]\(#[^)]+\)（\d+）", menu)) != len(counts):
        problems.append("question menu has missing or extra entries")
    return problems


def check(root):
    issues = []
    docs = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(root.rglob("*.md")) if ".git" not in p.parts}
    required = ["README.md", "topics/README.md", "organizations/README.md", "communities/README.md"]
    for path in required:
        if path not in docs:
            issues.append(f"missing {path}")
    if issues:
        return issues
    topic_index = docs["topics/README.md"]
    aliases = defaultdict(list)
    total = 0
    n_groups = 0
    questions = cases = families = pending = cards = 0
    n_found = 0
    n_topic_surveys = 0
    for name in TOPICS:
        path = f"topics/{name}.md"
        if path not in docs:
            issues.append(f"missing {path}")
            continue
        content = docs[path]
        rows = [line for line in content.splitlines() if ROW.match(line)]
        total += len(rows)
        issues.extend(f"{path}: {item}" for item in question_issues(content))
        if "## Papers (" not in content or "## 同题对照" not in content:
            issues.append(f"{path}: missing papers or comparison section")
            continue
        body = section(content, "## Papers (")
        local_questions = body.count("\n##### ")
        local_cases = section(content, "## 同题对照", "### 问题速查").count("？**<br>")
        questions += local_questions
        cases += local_cases
        families += body.count("\n#### ")
        pending += sum(bool(PENDING.search(row)) for row in rows)
        cards += sum("**[problem]**" in row for row in rows)
        marker = f"({name}.md#问题速查) | {local_questions} | [{local_cases} 组对照]"
        if marker not in topic_index:
            issues.append(f"{path}: comparison or question count mismatch")
        stated = re.search(r"^## Papers \((\d+)\)$", content, re.M)
        if not stated or int(stated.group(1)) != len(rows):
            issues.append(f"{path}: paper heading != {len(rows)} rows")
        groups = [int(n) for n in GROUP.findall(content)]
        n_groups += len(groups)
        if sum(groups) != len(rows):
            issues.append(f"{path}: {sum(groups)} subgroup papers != {len(rows)} rows")
        item = re.search(r"^\| \[[^\]]+\]\(" + re.escape(name) +
                         r"\.md\) \|\s*(\d+)\s*\|", topic_index, re.M)
        if not item or int(item.group(1)) != len(rows):
            issues.append(f"{path}: topic index count != {len(rows)} rows")
        if "## Foundations\n" in content:
            foundations = section(content, "## Foundations\n", "\n## ")
            foundation_rows = [line for line in foundations.splitlines() if line.startswith("| [")]
            n_found += len(foundation_rows)
        else:
            foundation_rows = []
        if "## Surveys\n" in content:
            survey_rows = [line for line in section(content, "## Surveys\n", "\n## ").splitlines() if re.match(r"^\| [^|]+\| \[", line)]
            n_topic_surveys += len(survey_rows)
        else:
            survey_rows = []
        for row in rows + foundation_rows + survey_rows:
            uid = first_source_id(row)
            if uid:
                aliases[uid].append(path)
    index_total = re.search(
        r"^\| \*\*Total\*\* \| \*\*(\d+)\*\* \| \*\*(\d+)\*\*", topic_index, re.M
    )
    if not index_total or int(index_total.group(1)) != total:
        issues.append(f"topic index total != {total}")
    if not index_total or int(index_total.group(2)) != n_groups:
        issues.append(f"topic index directions != {n_groups}")
    # Live landing pages must not silently drift from canonical topic rows.
    home = docs["README.md"]
    for label in (f"{questions} 个小问题", f"{cases} 组重点对照", f"{families} 个阅读组",
                  f"{pending} 篇全文待核", f"{cards} 篇有五段记录", f"{total-cards} 篇为简述"):
        if label not in topic_index:
            issues.append(f"topic index missing current count: {label}")
    if f"{questions} 个小问题" not in home or f"{cases} 组同题对照" not in home:
        issues.append("homepage question counts out of date")
    home_total = re.search(r"^\*\*(\d+) source-curated papers", home, re.M)
    if not home_total or int(home_total.group(1)) != total:
        issues.append(f"homepage current corpus count != {total}")
    strict = docs.get("STRICT_REVIEW.md", "")
    strict_total = re.search(r"The catalog contains \*\*(\d+) source-curated\*\*", strict)
    if not strict_total or int(strict_total.group(1)) != total:
        issues.append(f"STRICT_REVIEW current corpus count != {total}")

    global_surveys = [line for line in section(home, "## Surveys — start here", "## Technical Topics").splitlines() if re.match(r"^\| [^|]+\| \[", line)]
    for row in global_surveys:
        uid = first_source_id(row)
        if uid:
            aliases[uid].append("README.md")
    for uid, where in sorted(aliases.items()):
        if len(where) > 1:
            issues.append(f"duplicate first-source identity: {uid} ({', '.join(where)})")

    declared_found = re.search(r"plus (\d+) historical foundations", topic_index)
    declared_surveys = re.search(r"and (\d+) topic-specific surveys", topic_index)
    declared_global = re.search(r"\*\*(\d+) global surveys\*\*", home)
    if not declared_found or int(declared_found.group(1)) != n_found:
        issues.append(f"topic index foundation count != {n_found}")
    if not declared_surveys or int(declared_surveys.group(1)) != n_topic_surveys:
        issues.append(f"topic index survey count != {n_topic_surveys}")
    if not declared_global or int(declared_global.group(1)) != len(global_surveys):
        issues.append(f"homepage survey count != {len(global_surveys)}")
    org = docs["organizations/README.md"]
    cn = sum(x.startswith("| [") for x in section(org, "## China", "## United States").splitlines())
    us = sum(x.startswith("| [") for x in section(org, "## United States", "## Historical source notes").splitlines())
    declared_org = re.search(r"These \*\*(\d+) China/US profiles\*\*", org)
    if not declared_org or int(declared_org.group(1)) != cn + us:
        issues.append(f"organization index declared total != {cn + us}")
    community = docs["communities/README.md"]
    declared_oss = re.search(r"\*\*(\d+) unique source repos\*\*", community)
    observed = []
    for i in range(1, 6):
        match = re.search(rf"^### {i}\. .+$", community, re.M)
        if not match:
            issues.append(f"missing OSS execution group {i}")
            continue
        remainder = community[match.end():]
        stop = re.search(r"^#{2,3} ", remainder, re.M)
        group = remainder[:stop.start()] if stop else remainder
        observed.append(sum(x.startswith("| [") for x in group.splitlines()))
    if not declared_oss or int(declared_oss.group(1)) != sum(observed):
        issues.append(f"OSS index declared total != {sum(observed)}; group sizes {observed}")

    lookup = {p: anchors(s) for p, s in docs.items()}
    for origin, content in docs.items():
        for match in LINK.finditer(content):
            raw = match.group(1).strip().split(' "')[0].strip("<>")
            if not raw or raw.startswith(("https://", "http://", "mailto:", "data:")):
                continue
            url = urlsplit(raw)
            if url.scheme or url.netloc:
                continue
            dest = (root / origin).parent / unquote(url.path) if url.path else root / origin
            resolved = dest.resolve()
            try:
                target = resolved.relative_to(root).as_posix()
            except ValueError:
                issues.append(f"{origin}: link outside repository: {raw}")
                continue
            if target not in docs:
                if is_existing_non_markdown_target(resolved):
                    continue
                issues.append(f"{origin}: missing internal link target: {raw}")
            elif url.fragment and unquote(url.fragment).lower() not in lookup[target]:
                issues.append(f"{origin}: invalid internal heading anchor: {raw}")
    print(f"Checked {len(docs)} Markdown files, {total} papers, {n_groups} directions, "
          f"{n_found} foundations, {cn+us} organizations, {sum(observed)} OSS repos")
    return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    root = parser.parse_args().root.resolve()
    errors = check(root)
    for error in errors:
        print("FAIL:", error, file=sys.stderr)
    print("PASS" if not errors else f"FAIL ({len(errors)} issues)")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
