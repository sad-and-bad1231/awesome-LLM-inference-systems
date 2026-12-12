# 八专题同题对照核验 · 2026-12-12 UTC

[问题索引](../topics/README.md#按问题找论文) · [前次全文核验](EIGHT_TOPIC_EVIDENCE_REVIEW_20261211.md) · [维护口径](../CURATION.md#离线同题比较)

基于仓库 `30ef4a9`，沿用全部 977 篇日期条目、44 个方向与 154 个原阅读组。五级标题给出 235 个小问题。正文归属按首要技术机制划分，跨专题只做对照，不新增论文行。所有旧标题锚点及论文首链接都保留。调整部分论文在原组内的顺序、重复标点、待核提示和正文链接。

## 证据边界

- 原目录的 955 篇五段记录中，有 10 篇仍缺全文核验。加上 22 篇简述，合计 32 篇，与前次审核的 945/977 对应。DepCache 和 FlashGen 先前用制品或报告补齐了五段分析，现按审核记录显式标为待核。每篇待核条目附一项具体问题。
- 61 组重点对照关联 132 篇论文。本轮对其中 131 篇取得对应的可检索文本，检查标题与正文中的数值线索，重点抽读下表等实验上下文。按问题组检索到相同小数只能帮助定位，不能自动验证基线、分母或因果归属。PPPR 正文仍待重核，对照仅描述储能削峰的问题边界。其余论文沿用目录既有证据，未逐篇重审所有版本。没有独立运行论文实验、测量生产流量或认证设备兼容性。
- 指向同篇论文的可用正文优先。HexGen-2 使用 ICLR 正式稿，EAGLE 和 DFlash 使用 PMLR 论文集正文，GPTQ、MemServe 和 SpotServe 增加原 arXiv 的 PDF 定位。TileLang 的正式稿和早期预印本分开判断。

## 容易读错的对照

| 复核位置 | 观察 | 如何限制引用 |
|---|---|---|
| [TileLang §5](https://proceedings.iclr.cc/paper_files/paper/2026/file/76fb92288bf90360c527efb0d1c2aba6-Paper-Conference.pdf) | H100 的 MLA 对 Triton 为 4.06–10.59×。MI300X 上对 AITER 为 1.05×。 | 先问是通用编译基线还是本机手调实现。 |
| [ShadowKV 表 3](https://raw.githubusercontent.com/mlresearch/v267/main/assets/sun25b/sun25b.pdf) | 122K 这一行的 80.78 与 245.90 后面分别标注 4 和 24。 | 3.04× 包含扩大批量。 |
| [EAGLE-2](https://arxiv.org/html/2406.16858v2#S5) | Vicuna-7B 的接受长度 3.79→4.68，速度对 AR 为 2.78×→3.39×。 | 后者是对共同基线的两项比值。 |
| [GPTQ 表 6](https://arxiv.org/pdf/2210.17323) | 230 和 71 ms/token 对应 5 张和 1 张 A100。 | 不能当成同卡纯算术加速。 |
| [KTransformers](https://madsys.cs.tsinghua.edu.cn/publication/ktransformers-unleashing-the-full-potential-of-cpu/gpu-hybrid-inference-for-moe-models/SOSP25-chen.pdf#page=11) | 对 Fiddler 为 2.42–4.09×，对 llama.cpp 为 1.25–1.76×。 | 要保留对照名称和 deferral 开关。 |
| [Delta Tokenizer](https://arxiv.org/pdf/2610.19801) | Zen 5 服务器的 100K 中位数约 136.8→53.7 ms，8K 为 29.1→29.2 ms。 | 长暖会话的结论不推广到全部输入。 |
| [HexGen-2 图 4 与表 3–4](https://proceedings.iclr.cc/paper_files/paper/2025/file/0b941a1e5fbce23fe46b049999d04ed0-Paper-Conference.pdf) | 350 与 256 tok/s 的每小时预算接近，卡型和数量不同。 | 同机 OPT-30B 的双重负载还有 683 对 692 的反例。 |
| [SPEED-Bench 表 1](https://raw.githubusercontent.com/mlresearch/v306/main/assets/abramovich26a/abramovich26a.pdf) | 同为 2.44 的平均接受长度对应 1.60× 与 1.90×。 | 验证树与草稿花费仍影响速度。 |
