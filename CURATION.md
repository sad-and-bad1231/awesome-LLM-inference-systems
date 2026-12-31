# Curation policy

Use this page to decide **what belongs, where it belongs, and what its evidence supports**. The [topic index](topics/README.md) owns the current inventory. [Review receipts](reviews/README.md) preserve dated decisions and unresolved cases.

## 三层维护与旧链接

- [工业实现](topics/kv-cache-memory/industry.md)沿一次执行写清入口、选择条件、状态变化、回退和可观测量。优先核对 vLLM 与 vLLM-Ascend 的具体版本，再比较 SGLang 和相关企业。通过 [AI Infra Atlas](https://infra.tokendancehub.com/) 发现团队后，逐项回查项目、源码或一手报告。只有报告时简述工作负载和披露范围，未公开的部署选择保持未知。
- [组织与固定平台](topics/kv-cache-memory/platform.md)先查已有公开实现、负结果与触发条件，再写能区分两种解释的最小对照。固定版实验正文只引用约定的两仓提交，其他版本另起二级标题。记录设备、环境、正确性、分母和缺测项，保留失败和无收益条件。
- [论文索引](topics/kv-cache-memory/papers/README.md)保留同题对照、问题速查、基础文献与综述。分册按文件名前缀依次读取。三级方向可以跨册，续册从完整四级阅读组开始。题名、五段记录、原始证据和待核问题只在所属分册维护。更新分册清单、方向和问题计数时一并核对同题对照指向的论文。
- [中国推理工程索引](organizations/china-engineering.md)、[海外推理工程对照](organizations/global-engineering.md)、[全球实验室与开源团队](communities/research-labs.md)和[推理工程社区地图](communities/engineering-map.md)按执行问题链接一手材料。已有档案直接回链，精选条目与企业档案、上游仓库分别计数。PR 状态要注明目标分支，旧版实验保留版本、负结果和适用边界。
- 旧专题页与 [Frontiers](frontiers/README.md)保存旧标题和别名。移动段落时把原锚点及其历史别名留在入口同一条引导链接上，实际页面也保留这些别名。新引用直接链接实际文件与标题。相对路径从当前文件计算。离线阅读器从入口读取相同映射。

## Choose one home

| Material | Where to put it |
|---|---|
| Research paper | One full entry in the [technical topics](topics/README.md#classification-boundaries), under the problem its decisive mechanism solves. Cross-link from other topics; do not create a second row for a new venue, title or version. |
| Survey or foundation | Broad field surveys go on the [homepage](README.md). Keep a focused survey in its topic when it contributes a distinct taxonomy; keep a historical foundation there when a present mechanism depends on it. Neither is a dated serving result. |
| Engine, backend, PR or release | Use the relevant topic’s engineering section for the execution path. The [community directory](communities/README.md) identifies upstream projects; it need not repeat their implementations. |
| Industrial system | The [organization profile](organizations/README.md) covers work that organization owns or leads. Link the first-party engineering source from the topic when it explains a particular bottleneck. Coauthorship alone does not establish ownership. |
| Unsettled direction | Use [Frontiers](frontiers/README.md) for a new execution contract and the observation that would settle its value. When a paper qualifies, link its single topic entry. |
| Experiment or editorial history | Project-specific scripts, raw traces and run logs belong in the research project. Record routine decisions in the PR; use a dated receipt only when a batch decision, dispute or open evidence gap will be useful later. Keep private materials out of this repository. |

## Admission gates

Search by title, authors and arXiv/DOI aliases across topics, foundations, surveys and prior holds before adding a row. Proceedings, original manuscripts and authors’ artifacts support admissions; digests, scraped indexes and news are discovery leads. There is no target admission rate.

| Gate | What to settle |
|---|---|
| **G0 · Identity** | Check the title, authors and manuscript version. Verify a claimed venue and track against the paper-specific publisher or proceedings record; otherwise label the preprint. Flag uncertain dates. Hold conflicting identities rather than combining their results. |
| **G1 · Scope** | Name the inference-time work, state or resource affected. Training-only gains, model quality alone and generic application packaging do not qualify. |
| **G2 · Mechanism** | State the bottleneck, the intervention and how it differs from the closest relevant alternative. A renamed heuristic or headline speedup does not establish a contribution. |
| **G3 · Evidence** | Find the measurement, trace, model or proof that tests the mechanism. Record the comparator, observable and decisive conditions or assumptions. |
| **G4 · Traceability** | Point to the method and table, figure, section or proof; link the relevant artifact revision if public. Distinguish author measurements, source inspection and independent reproduction. |
| **G5 · Value** | Say what an engineer can learn: a reusable mechanism, a failure or trade-off, or a next test that discriminates between explanations. |

### Two-speed publication review: arXiv discovery vs. conference references

- **KEEP_PREPRINT_EXPLORE**: one inspectable, falsifiable pilot, microbenchmark, trace, transparent simulation/analytical model or proof is enough for an in-scope preprint. Name the missing control or next test. Neither public code, venue acceptance, a local Ascend run nor end-to-end serving data is mandatory.
- **KEEP_PREPRINT_EVIDENCED**: the paper’s comparisons support its stated, bounded claim. **KEEP_REFERENCE**: the method and matched baselines provide a durable reference. Venue alone confers neither grade. Older receipts may use **KEEP_STRICT**. Upgrade the existing row when evidence or publication status changes.
- **KEEP_FOUNDATIONAL / KEEP_ADJACENT**: explain the specific dependency or transferable execution mechanism. For adjacent world models, interactive video or VLA, require credible measured real-device execution or end-to-end inference as well. For agent-generated kernels, require compiled, executed kernels; kernel benchmark gains alone say nothing about serving speed.
- **HOLD_IDENTITY / HOLD_EVIDENCE / HOLD_STORY_ONLY**: name what is missing and what would change the verdict. Frontier WATCH is an option for a promising direction, not an admission. Merge duplicate aliases into the verified row; for removals, preserve the primary link and reason in the PR or the relevant receipt. Do not prune by age, venue, platform or an unavailable PDF alone.

## Seven-question full-text review

Read the matching full manuscript: problem and related work, design, evaluation, and limitations or relevant appendix. Prefer the final version; identify an earlier author version if that is what you read. Write five short, labeled sentences next to the paper:

1. **[problem]** (Q1–2) In which workload does which bottleneck or failure appear?
2. **[gap]** (Q3) Why does the closest relevant alternative miss it?
3. **[approach]** (Q4–5) What is the key idea, and where does the design change execution or state?
4. **[evidence]** (Q6) What comparison tested it, on what model or device, with which metric and outcome? Point to the experiment or proof and name a missing control if it matters.
5. **[takeaway]** (Q7) What transfers to another setting, and where does the conclusion stop applying?

For existing partial records, identify the source actually read and the specific question left open. An abstract, talk, artifact or five-label layout is not a full-text check. Keep historical admission, manuscript access and independent reproduction separate. A later full text replaces the partial card in place.

## Reuse public SAGE topic analysis

Start from the relevant [SAGE topic](https://workbench.sage.org.ai/#/topics) before searching more broadly. Look for a sharper failure mode, a counterexample, or an experiment that separates competing explanations. Recheck the decisive claim against the original paper, pinned implementation, or first-party report. Then replace the affected comparison or explanation in its existing home; link the public SAGE analysis for the reasoning and the primary source for the fact. Do not duplicate whole surveys or import internal material. If sources disagree, record the version or workload boundary rather than averaging the claims.

## Engineering sources and performance claims

For a feature claim, link the official documentation and the implementation at a tag or commit. Identify the entry point, selection condition and fallback that determine whether it runs. Separate a proposed PR, merged main, released backend and the installed stack; a GPU implementation is not evidence for an Ascend code path. Note device generation and required software when they change the conclusion.

Attribute industry claims to the public artifact, report or API contract that supports them. A documented endpoint does not expose a proprietary scheduler. A released component does not establish how a company deployed the whole system.

Keep units and denominators beside numbers. Match model, precision or quality, hardware, workload and offered load where they affect the comparison. For example, low-bit KV can admit a larger batch: compare the same active requests to isolate per-request cost, then compare capacity or SLO-qualified goodput separately. Do not promote a simulation to a device measurement, a kernel result to serving throughput, or a changed quality contract to lossless acceleration.

## Submit a change

Edit the existing row, problem group or engineering paragraph first. Add a group only when a distinct bottleneck deserves its own comparison. Keep useful old implementations with version labels; replace stale links or claims and drop duplicates that add no distinct evidence. Update affected topic headings, subgroup counts and the [topic inventory](topics/README.md) together. Avoid a generated bibliography, per-paper review files and routine batch reports.

Run from the repository root:

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
python3 scripts/check_catalog.py
```

These checks validate Markdown links, known source-ID forms, inventory and problem-group structure. Inspect mixed DOI/arXiv aliases, external sources and scientific claims yourself; passing CI cannot verify them.

## 离线同题比较

在仓库根目录运行以下命令。目录检查只用 Python 标准库。未安装 Mistune 时会跳过阅读器测试。CI 先检查目录，再在临时环境安装以下固定版本、运行全部测试并构建离线页面。

```sh
python -m pip install mistune==3.1.4
python -m unittest discover -s tests -p 'test_*.py'
python scripts/build_reader.py inference.html
```

浏览器直接打开生成的 HTML。默认进入「工程资料」，可按工业、平台、前沿、专题、工程索引、上游、企业与研究导读筛选。按专题、方向、小问题、年份和全文状态筛选，勾选论文并排看证据，或在工程资料中查框架和企业。进入「实验平台」查看同版本对照和执行条件。进入「重点对照」可按本版观测、代理实验或额外条件筛选。页面包含现有分析与出处，访问外部论文和源代码仍需联网。生成文件不作为另一份书目入库。

在原有四级阅读组内使用五级问句标题，紧接一段以 **同题辨析** 开头的判断和标准论文表。问句只标识首要机制，工作负载和厂商可跨组检索。保留原有引用、证据限定与旧标题。更改问句时同步更新问题速查和同题对照中的链接，新增来源仍遵守前述收录门槛。运行目录检查、单元测试及页面构建，核对统计、问题归属和待核标记。


## 维护实验平台

[固定实验平台](topics/README.md#固定实验平台)保留两个标签及对应提交。八个专题的「固定平台实验」引用这一对提交的源文件，主线跟踪放在「上游与跨平台资料」。改动版本时按对应标签复查调用条件、回退与计数口径，保留企业披露和论文的原始实验环境。

对照表末栏在分析后追加 `<br>**本版观测** · 具体方法`，也可按[验证范围](topics/README.md#验证范围)选择「代理实验」或「额外条件」。每行只给一个主要判断，描述可识别的变化量、观测或缺少的条件。目录检查核对版本、引用的提交和标签数量。手工复查时仍需定位到对应提交的实际分支，性能结论需另附实测。
