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
SCOPES = ("本版观测", "代理实验", "额外条件")
EXPERIMENT = re.compile(r"<br>\*\*(" + "|".join(SCOPES) + r")\*\* · ([^|\n]+)$")


EXPLICIT = re.compile(r'<a (?:name|id)="([^"]+)"></a>')
CARD = re.compile(r"\*\*\[(problem|gap|approach|evidence|takeaway)\]\*\*")


def prose_lines(markdown):
    """Ignore fenced examples, where a shell comment can look like a heading."""
    fence = None
    for line in markdown.splitlines():
        if fence:
            if fence.fullmatch(line):
                fence = None
        elif match := re.match(r"^ {0,3}(```+|~~~+)", line):
            marker = match[1]
            fence = re.compile(r" {0,3}" + marker + marker[0] + r"*[ \t]*")
        else:
            yield line


def anchors(markdown):
    seen = Counter()
    result = set()
    for line in prose_lines(markdown):
        result.update(EXPLICIT.findall(line))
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


def paper_group_counts(body):
    """Yield (heading, declared, observed) for H3 directions in the paper section."""
    body = body.partition("\n## ")[0]
    for block in re.split(r"(?=^### )", body, flags=re.M):
        head, _, rest = block.partition("\n")
        match = GROUP.fullmatch(head)
        if match:
            yield head[4:], int(match[1]), sum(bool(ROW.match(line)) for line in rest.splitlines())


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


def paper_chapters(docs, name):
    """Chapters are numbered in reading order. A direction may span several files."""
    prefix = f"topics/{name}/papers/"
    return {path[len(prefix):]: docs[path] for path in sorted(docs)
            if path.startswith(prefix) and path != prefix + "README.md"}


def question_issues(content, chapters=None):
    """Check question membership, the actual chapter destination and evidence notes."""
    problems = []
    if "### 问题速查" not in content or "## Papers (" not in content:
        return ["missing question menu or paper section"]
    menu = section(content, "### 问题速查", "## Papers (")
    if chapters is None:
        chapters = {"": section(content, "## Papers (")}
    counts, notes, files = Counter(), Counter(), {}
    for filename, body in chapters.items():
        current = None
        for line in body.splitlines():
            if line.startswith(("### ", "#### ")):
                current = None
            elif line.startswith("##### "):
                current = next(iter(anchors(line)))
                if current in counts:
                    problems.append(f"duplicate question {current}")
                counts[current] = 0
                files[current] = filename
            elif line.startswith("**同题辨析** · "):
                notes[current] += 1
            elif ROW.match(line):
                if not current:
                    problems.append("paper outside question group")
                else:
                    counts[current] += 1
                if bool(PENDING.search(line)) != ("**待核问题** " in line):
                    problems.append(f"pending marker and follow-up disagree: {line[:70]}")
                labels = CARD.findall(line)
                if labels and labels != ["problem", "gap", "approach", "evidence", "takeaway"]:
                    problems.append(f"incomplete or misordered paper card: {line[:70]}")
    for slug, n in counts.items():
        if not n or notes[slug] != 1:
            problems.append(f"empty question or missing/duplicate analysis: {slug}")
        if menu.count(f"]({files[slug]}#{slug})（{n}）") != 1:
            problems.append(f"question menu count mismatch: {slug}")
    if len(re.findall(r"\]\([^)\n]*#[^)]+\)（\d+）", menu)) != len(counts):
        problems.append("question menu has missing or extra entries")
    return problems


def layer_issues(docs, root, landing):
    """Compatibility links must point to the same section, including old aliases."""
    problems = []
    text = docs.get(landing, "")
    if not text:
        return [f"missing {landing}"]
    prefix = "" if root == "frontiers" else root.split("/")[-1] + "/"
    for file in ("industry.md", "platform.md", "papers/README.md"):
        if not docs.get(f"{root}/{file}") or f"]({prefix}{file})" not in text:
            problems.append(f"{landing}: missing reading layer {file}")
    seen = set()
    targets = {}
    for line in text.splitlines():
        keys = EXPLICIT.findall(line)
        if not keys:
            continue
        link = LINK.search(line)
        path, _, slug = link[1].partition("#") if link else ("", "", "")
        target = f"{root}/{path.removeprefix(prefix)}"
        if target not in targets:
            targets[target] = anchors(docs.get(target, ""))
        if (not path.startswith(prefix) or not slug or slug not in keys
                or not set(keys) <= targets[target]):
            problems.append(f"{landing}: incorrect compatibility link for {keys[-1]}")
        if seen.intersection(keys) or len(set(keys)) != len(keys):
            problems.append(f"{landing}: duplicate compatibility anchor {keys[-1]}")
        seen.update(keys)
    if not seen:
        problems.append(f"{landing}: missing compatibility index")
    return problems


def fixed_experiment(text):
    return text.partition("### 固定平台实验\n")[2].partition("\n## ")[0]


def release_pins(index):
    """Read both version labels and immutable source refs from the visible index."""
    return re.findall(
        r"\[(vLLM(?:-Ascend)?) `(v[\w.]+)`\]"
        r"\(https://github\.com/vllm-project/(vllm(?:-ascend)?)/tree/([0-9a-f]{40})\)",
        index.partition("## 固定实验平台\n")[2].partition("\n## ")[0])


def platform_issues(docs):
    index = docs["topics/README.md"]
    pins = release_pins(index)
    if [(label.lower(), repo) for label, _, repo, _ in pins] != [
            ("vllm", "vllm"), ("vllm-ascend", "vllm-ascend")]:
        return ["topics/README.md: missing or ambiguous fixed release pair"]
    refs = {repo: sha for _, _, repo, sha in pins}
    pair = " + ".join(f"{label} `{version}`" for label, version, _, _ in pins)
    problems = []
    counts = Counter()
    for path in ("README.md", "topics/attention-fusion-map.md"):
        if pair not in docs.get(path, ""):
            problems.append(f"{path}: release pair differs from topic index")
    for name in TOPICS:
        path = f"topics/{name}/platform.md"
        lab = fixed_experiment(docs.get(path, ""))
        if pair not in lab or f"({name}/platform.md#固定平台实验)" not in index:
            problems.append(f"{path}: missing experiment or inconsistent release pair")
        sources = re.findall(r"github\.com/vllm-project/(vllm(?:-ascend)?)/blob/([^/]+)/", lab)
        if not sources or any(refs[repo] != ref for repo, ref in sources):
            problems.append(f"{path}: missing or mismatched pinned source")
        path = f"topics/{name}/papers/README.md"
        cases = docs.get(path, "").partition("## 同题对照\n")[2].partition("### 问题速查")[0]
        for line in cases.splitlines():
            if line.startswith("| **"):
                matches = EXPERIMENT.findall(line.removesuffix(" |"))
                if len(matches) != 1 or line.count("<br>**") != 1 or not matches[0][1].strip():
                    problems.append(f"{path}: expected one verification scope: {line[:50]}")
                else:
                    counts[matches[0][0]] += 1
    for scope in SCOPES:
        if f"**{scope}（{counts[scope]} 组）**" not in index:
            problems.append(f"topic index scope count mismatch: {scope}")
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
    issues.extend(platform_issues(docs))
    topic_index = docs["topics/README.md"]
    aliases = defaultdict(list)
    issues.extend(layer_issues(docs, "frontiers", "frontiers/README.md"))
    total = questions = 0
    n_groups = 0
    cases = pending = cards = 0
    n_found = 0
    n_topic_surveys = 0
    for name in TOPICS:
        root_path = f"topics/{name}"
        issues.extend(layer_issues(docs, root_path, f"{root_path}.md"))
        path = f"{root_path}/papers/README.md"
        for page in (root_path + ".md", root_path + "/industry.md", root_path + "/platform.md", path):
            if any(ROW.match(line) for line in docs.get(page, "").splitlines()):
                issues.append(f"{page}: dated paper outside the question chapters")
        content = docs.get(path, "")
        chapters = paper_chapters(docs, name)
        listed = re.findall(r"^- \[.+?\]\(([^)]+\.md)\)（(\d+) 篇）$", content, re.M)
        actual = [(filename, str(sum(bool(ROW.match(line)) for line in chapter.splitlines())))
                  for filename, chapter in chapters.items()]
        if not chapters or actual != listed:
            issues.append(f"{path}: chapter list, order or count mismatch")
        body = "\n".join(chapters.values())
        questions += len(re.findall(r"^##### ", body, re.M))
        rows = [line for line in body.splitlines() if ROW.match(line)]
        total += len(rows)
        issues.extend(f"{path}: {item}" for item in question_issues(content, chapters))
        if "## Papers (" not in content or "## 同题对照" not in content:
            issues.append(f"{path}: missing papers or comparison section")
            continue
        cases += section(content, "## 同题对照", "### 问题速查").count("？**<br>")
        pending += sum(bool(PENDING.search(row)) for row in rows)
        cards += sum("**[problem]**" in row for row in rows)
        stated = re.search(r"^## Papers \((\d+)\)$", content, re.M)
        if not stated or int(stated.group(1)) != len(rows):
            issues.append(f"{path}: paper heading != {len(rows)} rows")
        groups = list(paper_group_counts(body))
        n_groups += len(groups)
        for heading, declared, observed in groups:
            if declared != observed:
                issues.append(f"{path}: {heading} contains {observed} dated rows")
        if sum(observed for _, _, observed in groups) != len(rows):
            issues.append(f"{path}: dated paper outside a counted direction")
        item = re.search(r"^\| \[[^\]]+\]\(" + re.escape(name) +
                         r"\.md\) \|\s*(\d+)\s*\|\s*(\d+)\s*\|", topic_index, re.M)
        if not item or int(item[1]) != len(rows):
            issues.append(f"{path}: topic index count != {len(rows)} rows")
        if not item or int(item[2]) != len(groups):
            issues.append(f"{path}: topic index subgroup count != {len(groups)}")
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
        for filename, chapter in chapters.items():
            for row in chapter.splitlines():
                if ROW.match(row) and (uid := first_source_id(row)):
                    aliases[uid].append(f"{root_path}/papers/{filename}")
        for row in foundation_rows + survey_rows:
            if uid := first_source_id(row):
                aliases[uid].append(path)
    inventory = (f"{total} source-curated papers across {n_groups} engineering directions "
                 f"and {questions} questions")
    if inventory not in topic_index:
        issues.append("topic index paper, direction or question count mismatch")
    index_total = re.search(
        r"^\| \*\*Total\*\* \| \*\*(\d+)\*\* \| \*\*(\d+)\*\*", topic_index, re.M
    )
    if not index_total or int(index_total.group(1)) != total:
        issues.append(f"topic index total != {total}")
    if not index_total or int(index_total.group(2)) != n_groups:
        issues.append(f"topic index directions != {n_groups}")
    # Live landing pages must not silently drift from canonical topic rows.
    home = docs["README.md"]
    for label in (f"{cases} 组重点对照",
                  f"{pending} 篇全文待核", f"{cards} 篇有五段记录", f"{total-cards} 篇为简述"):
        if label not in topic_index:
            issues.append(f"topic index missing current count: {label}")
    global_surveys = [line for line in section(home, "## Surveys — start here", "\n## ").splitlines() if re.match(r"^\| [^|]+\| \[", line)]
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
        for match in LINK.finditer("\n".join(prose_lines(content))):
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
          f"{questions} questions, {n_found} foundations, {cn+us} organizations, {sum(observed)} OSS repos")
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
