# 解码加速 · 研究问题与论文

[← 专题入口](../../decoding-acceleration.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md)

[同题对照](#同题对照) · [问题速查](#问题速查) · [分册目录](#papers-140)

## Research directions (5)

投机解码先明确用哪个模型、哪种采样规则作参照。精确验证能保住目标分布，是否更快还取决于每轮真正交付多少 token，以及起草、验证和状态恢复要花多久。扩散模型则先确定哪些位置可以提交，再看单轮成本与总轮数。

| Direction | Papers | What to work on |
|---|---:|---|
| [Draft Models & Candidate Generation](01-draft.md#draft-models--candidate-generation-34) | 34 | 先问谁生成候选。比较 MTP、并行块与目标状态复用，分开计训练代价、逐位存活率和起草时间。 |
| [Training-Free & Self-Speculation](02-self-speculation.md#training-free--self-speculation-28) | 28 | 减少独立草稿的训练或驻留成本时，怎样选历史、复用权重或检索候选？早退模型另查训练要求。 |
| [Tree & Parallel Verification](03-verification.md#tree--parallel-verification-26) | 26 | 固定候选分布，对照树形、验证规则和跨轮并行。循环深度模型另查最深轮提交与纠错。 |
| [Serving Control & State Management](04-serving-1.md#serving-control--state-management-34) | 34 | 比较固定及自适应预算，跟踪物理行、状态提交和路径重叠如何改变单请求延迟与全批吞吐。 |
| [Diffusion & Non-AR Generation](05-diffusion.md#diffusion--non-ar-generation-18) | 18 | 说明哪个模型决定输出，再比较去噪轮数、缓存有效性、峰值显存与流式可交付前缀。 |
| **Total** | **140** | |

### Find the paper by the failing part of the round

The [SAGE SpecDec analysis](https://workbench.sage.org.ai/#/topics/speculative-decoding) supplies the research questions; this index gives each paper one bibliography home. A paper can inform several questions without becoming several entries.

| If you observe… | Compare these mechanisms | Do not mistake it for… |
|---|---|---|
| The first mismatch cuts off most of the draft. | [Prefix-survival training](01-draft.md#training-for-prefix-survival-and-rollout-alignment): EAGLE-3, REAL Loss and Draft-OPD. Compare survival at each position on the same target/workload, and count draft time. | Better token-level accuracy alone. |
| Drafting consumes most of the round, even when acceptance is good. | [Proposal critical path](01-draft.md#proposal-latency-serial-tails-and-first-token-conditioning) and [system overlap](04-serving-2.md#critical-path-overlap-and-system-optimization): DFlash reduces serial work. Mirror and HeadStart use intermediate verifier states to start early. | An improvement in verification compute or end-to-end goodput. |
| Short draft windows are cheap, but relevant evidence lies far back. | [History access](02-self-speculation.md#long-context-history-access-and-draft-working-sets): Windowed-MTP, MagicDec; compare with [borrowing target state](01-draft.md#长上下文草稿该复用目标的哪些状态) in DFly2, DSparse, LEND, DSpine2 and LinearSpec. Check relevant-token distance as well as total context length. | An interchangeable choice between reclaiming KV and retaining semantic access. |
| A wider tree buys little accepted progress. | [Tree shapes and pruning](03-verification.md#tree-shape-pruning-and-verification-cost): CAST and Sequoia; count logical candidates, target queries actually executed and padded graph rows separately. | A policy for accepting semantically similar but non-identical output. |
| Verification is cheap at low load but expensive when the batch fills. | [Per-request depth](04-serving-1.md#同批请求的起草与验证深度如何分配) and [load-aware control](04-serving-1.md#load-aware-profitability-and-slos): [EVICT](04-serving-1.md#硬件专家集合视觉历史与输出进度如何改变验证预算), ForeSpark and AdaSpec. Check [calibration](04-serving-1.md#如何校准不同负载下的投机收益) with CurveK and TableTune. Compare target-only, tuned static K and adaptive K on the same arrival trace. | A universal benefit inferred from accepted length or single-stream TPS. |
| A rejected suffix changes the next step or leaves state allocated. | [Accepted state and reconstruction](04-serving-1.md#accepting-tokens-and-reconstructing-state): HybridSpec, TurboDecode and SpecMemo; check rejected, partially accepted and fully accepted sequences against a clean reference before timing. | A single KV cursor fix that also restores recurrent or convolution state. |
| Multiple ranks disagree on work or wait for one expert/worker. | [Heterogeneous and distributed placement](04-serving-2.md#heterogeneous-and-distributed-placement), plus [MoE-specific verification cost](04-serving-1.md#architecture-aware-draft-and-verification-budgets). Compare per-rank step times, bytes and collective order, not just global batch size. | A result from one rank or one graph bucket. |
| Constraints or a different sampler change emitted tokens. | [Sampling law and reuse](03-verification.md#sampling-law-tree-traversal-and-probability-reuse). Compare Gumbo’s shared randomness with Traversal’s proposal law and FLy’s relaxed matching. Name the reference law, stopping rule and grammar; distinguish exact sampling, greedy parity and approximate acceptance. | Seed-for-seed equivalence for all samplers, or quality parity inferred from speed. |
| The engine denoises a block instead of verifying drafts with an AR target. | [Diffusion position commit](05-diffusion.md#position-commit-and-denoising-rounds) and [cache validity](05-diffusion.md#cache-validity-sparse-compute-and-peak-memory); report denoising passes, work per committed token and quality. | DFlash-style diffusion drafting, which retains an autoregressive target verifier. |

### Read the comparison before quoting the speedup

- **How much does adaptation add after tuning K?** [CurveK](04-serving-1.md#如何校准不同负载下的投机收益) beats several online controllers. Relative to the hindsight-best fixed K per setting, the [reported means](https://arxiv.org/pdf/2612.05252v1#page=8) are +0.41% for greedy and −0.76% for sampled decoding. Tune K on a separate trace, then time the transition when the workload changes.
- **Which part of a longer queue got faster?** [LinearSpec](01-draft.md#长上下文草稿该复用目标的哪些状态) admits 29 requests versus 16 for DSpark at 32K/C32. The [windowed allocation estimate](https://arxiv.org/pdf/2612.02985v1#page=31) reduces the pool-capacity advantage from 73% to 19%. A matched serving run would have to measure queue time and decode rate again.
- **Where does the overlap come from?** [HeadStart](04-serving-2.md#如何让起草与验证不再全程串行) reports [1.03–1.11× over paired sequential runs](https://arxiv.org/pdf/2612.06227v1#page=10) on a single H200 with batch-1 greedy decoding. Its [GSM8K profile](https://arxiv.org/pdf/2612.06227v1#page=8) shows a 4.6% longer verifier pass. Measure exposed draft time, misses and verifier slowdown together.
- **Long context is not one workload.** [FreeLong v1, Fig. 6](https://arxiv.org/html/2612.03576v1) examines original-drafter speedups after the first token at 32K/128K and separates relevant-evidence distance from total prompt length. It does not measure admission capacity or prefill speedup.

## 同题对照

用同一段稳态窗口的已提交输出数除以墙钟时间。草稿、验证、拒绝后的修复都占时间，只有最终提交的 token 进入分子。先检查采样分布与状态一致性，再讨论速度。

**前沿问题 · 能否同时保证接受概率、验证成本和状态提交？** EAGLE-2 改树形，AdaServe 分配槽，HybridSpec 还原混合状态。[TurboDecode](04-serving-1.md#提交后如何恢复树掩码及循环状态) 把回放限制在最后一块。固定候选和拒绝位置，比较逐步回放与分块检查点，先核下一步 logits，再按拒绝位置到最近检查点的距离画提交耗时。若块内越靠后越慢、跨块又下降，预算就要考虑回放距离。固定回放距离后再改变路由，才能识别专家开销。

**从上游到企业实现**

| [上游决策点（独立快照）](../industry.md#上游与跨平台资料) | [企业公开证据与适用边界](../industry.md#industry-practice--engineering-developments) |
|---|---|
| [vLLM 动态投机](https://docs.vllm.ai/en/latest/features/speculative_decoding/dynamic_speculative_decoding/#limitations)按批量选共享 K，可为 0。自适应验证先定[全批草稿预算](https://github.com/vllm-project/vllm/blob/e0a4fb81bee6a1a225607fe989cfba6f6e5df06c/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L411-L477)，再按前缀存活概率[分配逐请求槽位](https://github.com/vllm-project/vllm/blob/e0a4fb81bee6a1a225607fe989cfba6f6e5df06c/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L130-L149)。 | [DeepInfer 调度器](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/csrc/engine/mtp_varlen.hpp#L172-L180)区分预算与分配所用的置信度。其 [Ascend 核](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/deepinfer/model_executor/layers/tilelang_ops/asc/schedule_mtp_varlen.py#L63-L127)先给每请求留一行，再按累积置信度争取剩余行。例如两请求的置信度分别为 (0.9, 0.8) 和 (0.6, 0.9)，总查询预算 4 时，0.9 与 0.72 胜过 0.6 与 0.54，行数分配为 3 和 1。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](../../README.md#验证范围)针对[固定平台](../platform.md#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **训练改进能否落到目标引擎？**<br>[EAGLE](01-draft.md#目标模型怎样向草稿传递监督与特征) · [EAGLE-3](01-draft.md#目标模型怎样向草稿传递监督与特征) | EAGLE 在 RTX 3090、7B、MT-Bench、贪心 FP16 上把 gpt-fast 从 55.1 提到 100.2 tok/s。EAGLE-3 在 H100、Llama-3.1-8B、B1 的同组 SGLang 对照中，AR/EAGLE-2/3 为 158/244/373 tok/s。 | 只有后组能直接看版本增量。换权重量化、温度和并发后，草稿成本占比会重新排序。<br>**额外条件** · 两套草稿权重须匹配同一目标修订与词表。固定 K、树形和验证实现，再配对看逐位置接受率。仅换 MTP 开关无法区分两种训练。 |
| **并行出草稿能否顶住高并发？**<br>[DFlash](01-draft.md#并行块生成还需要多少串行头) · [DSpark](01-draft.md#并行块生成还需要多少串行头) | B200、SGLang Spec-v1 无调度重叠，GSM8K 并发 1→32，DFlash 块长 10 对 AR 从 2.4× 降至 1.6×，EAGLE-3 验 60 槽从 1.9× 降至 0.6×。DSpark-5 的线上预览则固定每用户速度比较旧 MTP-1 的聚合吞吐。 | 一组隔离实现，一组比较服务曲线。M4 报告的 EAL 还缺每轮时间，不能直接换算线上 TPS。<br>**本版观测** · 选支持的提案器，固定配置 K 和 runner，按并发记录实际提案数、验证行、图填充、轮时与每秒交付的 ID。零提案轮也保留，对照纯目标，报告是否出现收益变号及其负载区间。 |
| **上下文很长还能投机吗？**<br>[TriForce](02-self-speculation.md#怎样从目标验证或检索结果更新草稿历史) · [MagicDec](02-self-speculation.md#长历史草稿只保留什么工作集) · [LinearSpec](01-draft.md#长上下文草稿该复用目标的哪些状态) | TriForce 在 A100、122K 输入贪心下对 AR 为 2.31×，同组小草稿 1.56×。MagicDec 用 SnapKV 自投机，在 8×H100、100K、B41 的 CWE 达 2.51× AR。 | LinearSpec 在 32K、并发 32 时比 DSpark 多容纳 13 个请求，但吞吐仅增 7.7%。要分别记录减读、释放容量和排队缩短。<br>**代理实验** · 固定 K 与并发，分别画随历史长度增长的草稿、验证、纯目标三段耗时。斜率只能说明读历史的压力，不能证明某种检索器有效。 |
| **没有独立小模型时从哪里提案？**<br>[LayerSkip](02-self-speculation.md#能否少跑几层再用深层验证) · [SuffixDecoding](02-self-speculation.md#如何从后缀重复片段或已有计算得到候选) | LayerSkip 依靠训练后的早退，7B HumanEval 最高 1.82×，参照是未经该训练的 AR。SuffixDecoding 从重复串提案，单 H100 B1 AgenticSQL 每输出 token 时间加速 5.3×。 | 一个改变训练，一个依赖可重复文本。换到低重复对话，记录无候选轮次和空查时间。<br>**代理实验** · 按单卡示例固定 V1、ngram 查找长度 3–5、K=3。保持输入长度与采样设置，改变重复片段间距。按调用次数报无提案比例和查找耗时，只检验重复性依赖。 |
| **更大的树值得验证吗？**<br>[EAGLE-2](03-verification.md#节点预算给树宽树深还是动态剪枝) · [Sequoia](03-verification.md#节点预算给树宽树深还是动态剪枝) · [PASTree](03-verification.md#整块并行起草后怎样剪枝或补出树外路径) | EAGLE-2 在 Vicuna-7B 贪心六任务中把接受长度 3.79→4.68，对 AR 从 2.78× 到 3.39×。Sequoia 在 A100、C4 上为 4.04× AR，SpecInfer 为 3.45×，两者节点数不同。 | 固定节点数看选枝，固定验证时间看整树收益。PASTree 逐负载离线选树大小，高到达率下仍落后于链。<br>**代理实验** · 先在固定拓扑的可用方案上改变 K，找验证行数越过图档位的位置。要验证选枝策略，还需同节点数、不同拓扑的树回放。 |
| **高负载下该给谁更多验证槽？**<br>[AdaSpec](04-serving-1.md#怎样按负载选择开关和验证槽数) · [AdaServe](04-serving-1.md#怎样按负载选择开关和验证槽数) · [Cadence](04-serving-1.md#怎样按负载选择开关和验证槽数) | AdaSpec 算法 3 按一轮可能只交付 1 个 token 限制预计轮时；AdaServe §6.1 按请求平均 TPOT 判定，达标请求的输出才计入 goodput。 | 假设门槛 50 ms，预计 70 ms 的轮次过不了前者的检查；若实际每轮 70 ms 交付 2 个 token，平均 35 ms 却能满足后者。若对应 AR 只需 30 ms，按 Cadence 的相对退化口径该请求仍变慢。<br>**本版观测** · 在相同到达流下跑纯 AR 和两个固定 K。分长度桶报告超时轮数占全部验证轮的比例、按请求平均 TPOT 判定的达标率及相对 AR 的逐请求退化，另列 TTFT。单输出请求的 TPOT 不定义，失败请求不计达标。 |
| **验完 token 后什么状态还没交付？**<br>[SpecMemo](04-serving-1.md#提交后如何恢复树掩码及循环状态) · [HybridSpec](04-serving-1.md#提交后如何恢复树掩码及循环状态) | SpecMemo 将每请求树掩码缓冲从 55 降至 19.5 MB，保留 96% 吞吐。HybridSpec 处理混合状态，在 A100 对 DFlash 单请求为 1.30–1.33×，四并发差距缩到 1.10×。 | 分别检查临时树内存和持久状态恢复。强制在不同深度拒绝，再比下一步 logits。<br>**本版观测** · 自然拒绝后，用相同已提交 ID 全量重算，固定批形状、位置与容差，在相同处理阶段取下一步采样前的完整 logits。按拒绝深度报配对数和偏差，无拒绝的桶留空。接口返回的 top-k 不足以验全向量。 |
| **少做去噪轮等于无损投机吗？**<br>[Fast-dLLM](05-diffusion.md#去噪一轮可以安全提交哪些位置) · [Fast-dLLM v2](05-diffusion.md#去噪一轮可以安全提交哪些位置) | Fast-dLLM 在 A100、LLaDA GSM8K 256 token 下由 6.7 到 54.4 tok/s，得分 79.3%→78.5%。v2 的 2.54× 则用重新训练的模型对 Qwen2.5-7B-Instruct AR。 | 冻结模型测缓存与并行提交，再单列重训对照。任务分数接近仍不能证明目标采样分布相同。<br>**额外条件** · 需要相应扩散模型、画布调度与质量评估。单列去噪步、每步提交位置和总墙钟，普通 AR 的“加一”接受长度在这里没有对应含义。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Draft Models & Candidate Generation** · [目标模型怎样向草稿传递监督与特征？](01-draft.md#目标模型怎样向草稿传递监督与特征)（5） · [如何改变草稿结构而控制部署成本？](01-draft.md#如何改变草稿结构而控制部署成本)（4） · [怎样把连续接受和拒绝路径写进训练目标？](01-draft.md#怎样把连续接受和拒绝路径写进训练目标)（5） · [并行块生成还需要多少串行头？](01-draft.md#并行块生成还需要多少串行头)（4） · [如何低成本修正并行依赖或缩短串行尾部？](01-draft.md#如何低成本修正并行依赖或缩短串行尾部)（6） · [长上下文草稿该复用目标的哪些状态？](01-draft.md#长上下文草稿该复用目标的哪些状态)（5） · [提案应该读取哪些状态、一次输出什么单位？](01-draft.md#提案应该读取哪些状态一次输出什么单位)（5）
- **Training-Free & Self-Speculation** · [长历史草稿只保留什么工作集？](02-self-speculation.md#长历史草稿只保留什么工作集)（4） · [怎样从目标验证或检索结果更新草稿历史？](02-self-speculation.md#怎样从目标验证或检索结果更新草稿历史)（5） · [能否少跑几层再用深层验证？](02-self-speculation.md#能否少跑几层再用深层验证)（3） · [目标与草稿能否共享不同精度的权重？](02-self-speculation.md#目标与草稿能否共享不同精度的权重)（3） · [如何在同模型内安排稀疏草拟和验证？](02-self-speculation.md#如何在同模型内安排稀疏草拟和验证)（5） · [如何从后缀、重复片段或已有计算得到候选？](02-self-speculation.md#如何从后缀重复片段或已有计算得到候选)（8）
- **Tree & Parallel Verification** · [节点预算给树宽、树深还是动态剪枝？](03-verification.md#节点预算给树宽树深还是动态剪枝)（6） · [整块并行起草后，怎样剪枝或补出树外路径？](03-verification.md#整块并行起草后怎样剪枝或补出树外路径)（6） · [验证器保住的是目标分布还是任务分数？](03-verification.md#验证器保住的是目标分布还是任务分数)（5） · [跨轮并行时哪些分支状态可以提前准备？](03-verification.md#跨轮并行时哪些分支状态可以提前准备)（6） · [循环模型怎样让起草和深层验证交叠？](03-verification.md#循环模型怎样让起草和深层验证交叠)（3）
- **Serving Control & State Management** · [怎样按负载选择开关和验证槽数？](04-serving-1.md#怎样按负载选择开关和验证槽数)（6） · [如何校准不同负载下的投机收益？](04-serving-1.md#如何校准不同负载下的投机收益)（3） · [怎样根据历史收益改变提案和停止时机？](04-serving-1.md#怎样根据历史收益改变提案和停止时机)（4） · [同批请求的起草与验证深度如何分配？](04-serving-1.md#同批请求的起草与验证深度如何分配)（4） · [硬件、专家集合、视觉历史与输出进度如何改变验证预算？](04-serving-1.md#硬件专家集合视觉历史与输出进度如何改变验证预算)（7） · [提交后如何恢复树掩码及循环状态？](04-serving-1.md#提交后如何恢复树掩码及循环状态)（3） · [如何让起草与验证不再全程串行？](04-serving-2.md#如何让起草与验证不再全程串行)（5） · [草稿和验证放在不同设备有哪些额外成本？](04-serving-2.md#草稿和验证放在不同设备有哪些额外成本)（2）
- **Diffusion & Non-AR Generation** · [去噪一轮可以安全提交哪些位置？](05-diffusion.md#去噪一轮可以安全提交哪些位置)（7） · [哪些位置、头和层可以跨轮复用？](05-diffusion.md#哪些位置头和层可以跨轮复用)（5） · [减少重算就能降低峰值显存吗？](05-diffusion.md#减少重算就能降低峰值显存吗)（3） · [生成单位或采样过程改变后怎样定义正确性？](05-diffusion.md#生成单位或采样过程改变后怎样定义正确性)（3）

<a name="papers-104"></a>

<a name="papers-118"></a>

<a name="papers-141"></a>

## Papers (140)

The [seven-question review](../../../CURATION.md#seven-question-full-text-review) covers 139 full texts. For [DiffSpec](04-serving-1.md#硬件专家集合视觉历史与输出进度如何改变验证预算), the SC26 slides report long outputs. The [public benchmark](https://github.com/CGCL-codes/DiffSpec/blob/f50b5213e7d9978ee334004a4dd45eb0ccaba9c2/benchmarks/reproduce_llama31_8b.py#L453-L465) uses long prompts. The paper’s precision, batch size and timing window still need verification.

- [Draft Models & Candidate Generation](01-draft.md)（34 篇）
- [Training-Free & Self-Speculation](02-self-speculation.md)（28 篇）
- [Tree & Parallel Verification](03-verification.md)（26 篇）
- [Serving Control & State Management · 1/2](04-serving-1.md)（27 篇）
- [Serving Control & State Management · 2/2](04-serving-2.md)（7 篇）
- [Diffusion & Non-AR Generation](05-diffusion.md)（18 篇）

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [Blockwise Parallel Decoding for Deep Autoregressive Models](https://papers.nips.cc/paper/8212-blockwise-parallel-decoding-for-deep-autoregressive-models) | NeurIPS 2018 | Google Brain | **[problem]** 自回归模型把输出位置串在同一条关键路径，无法预先提交后续位置。<br>**[gap]** 直接非 AR 生成可并行，却不保证保住原模型贪心路径。<br>**[approach]** Blockwise Parallel Decoding 用共享解码器预测多个位置，再按目标评分提交最长正确前缀，另测试放宽验收。<br>**[evidence]** WMT14 英德翻译微调加蒸馏，K=8 每轮平均提交 4.7 个词元，实耗快 3.3×；CelebA 超分辨微调加近似验收，K=6 提交 5.3 个，实耗快 4.0×，再增大 K 虽少迭代却更慢（[图 4](https://papers.nips.cc/paper_files/paper/2018/file/c4127b9194fe8562c64dc0f5bf2c93bc-Paper.pdf#page=8)）。<br>**[takeaway]** 精确贪心前缀匹配是投机解码前驱，但两项最佳配置不是原模型随机采样无损的证明。 |
| [Fast Inference from Transformers via Speculative Decoding](https://proceedings.mlr.press/v202/leviathan23a.html) | ICML 2023 | Google Research | **[problem]** 目标 Transformer 为生成 K 个 token 要跑 K 次串行前向。<br>**[gap]** 贪心的等词匹配直接用于随机采样会改变目标分布。<br>**[approach]** 小模型顺序提案，目标并行给出各位置概率：按 min(1,p/q) 接受，首拒绝时从归一化正差 (p−q)₊ 补采；全中则从目标末行再采一个 token。<br>**[evidence]** 单 TPU-v4、batch 1、T5-XXL 英德翻译，T=0、K=7 时将草稿从 T5-small 换成 T5-large，接受率从 0.75 升到 0.82，但墙钟加速从 3.4× 降至 1.7×；T=1 的 small 是 2.6×（[表 2](https://proceedings.mlr.press/v202/leviathan23a/leviathan23a.pdf#page=6)）。<br>**[takeaway]** 分布保证与可盈利性不同；还得量草稿成本、验证时延和可接受前缀。 |
| [Medusa: Simple LLM Inference Acceleration Framework with Multiple Decoding Heads](https://proceedings.mlr.press/v235/cai24b.html) | ICML 2024 | Princeton · Together AI · UIUC · collaborators | **[problem]** 独立草稿模型要求额外权重、部署和数据对齐。<br>**[gap]** 两个模型的表示与训练数据不完全一致，可能难生成目标容易接受的续写。<br>**[approach]** Medusa 在最后隐藏层加并行多步预测头，用树 mask 验证；Medusa-1 冻结目标，Medusa-2 联合微调。<br>**[evidence]** Vicuna-7B 在 MT-Bench 对默认 Hugging Face 的速度分别为 2.18× / 2.83×；对 Medusa-2，3.47 倍的迭代进度要除以 1.22 倍的每步开销，才是约 2.83 倍的实效（[ICML 图 3、表 1](https://raw.githubusercontent.com/mlresearch/v235/main/assets/cai24b/cai24b.pdf#page=7)）。<br>**[takeaway]** 精确验收与 typical acceptance 是不同合同，联合微调结果也不是保留原目标权重的收益。 |
| [SpecInfer: Accelerating Large Language Model Serving with Tree-based Speculative Inference and Verification](https://doi.org/10.1145/3620666.3651335) | ASPLOS 2024 | CMU · Tsinghua · Stanford · collaborators | **[problem]** 分布式或卸载推理每次目标调用都可能带来通信或权重搬运。<br>**[gap]** 只猜一条链在首处拒绝后丢后续，不能利用别的高概率分支。<br>**[approach]** SpecInfer 把小模型提案合成共享前缀树，在 FlexFlow 用因果树掩码一次验收，支持保持分布的随机验证。<br>**[evidence]** 平均逐 token 时延对逐 token 引擎，单机多 GPU 为 1.5–2.5×，多机为 2.4–2.8×；A10 offload 对 FlexGen 的 2.6–3.5× 是另一对照（[v4 图 7–8](https://arxiv.org/html/2305.09781v4)）。<br>**[takeaway]** 八张 A10 跨两台机器跑 LLaMA-65B 时，论文时代的 vLLM/TGI 不支持此 PP 配置，这组不是对二者的胜出；随 batch 增大，树验证与其它请求争抢并行度。 |
