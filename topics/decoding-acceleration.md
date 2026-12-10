# Decoding Acceleration

[← Topics](README.md) · [← Home](../README.md)

## Overview & principles

Speculative decoding proposes a continuation, verifies it with a target model, and commits the state for the accepted prefix. The serving trade-off is useful output per round versus the actual cost of that round, including draft work, target queries, state updates, and synchronization. Independent diffusion or non-autoregressive generation changes the generation process itself. A diffusion drafter such as DFlash still uses an autoregressive target verifier.

| Question | What to compare | Start here |
|---|---|---|
| How do we produce candidates? | Retrieval, native MTP, hidden-state-conditioned drafts, and parallel or semi-autoregressive blocks. Compare draft time and accepted prefix length under the same target and workload. | [EAGLE-3](https://proceedings.neurips.cc/paper_files/paper/2025/hash/c7b5a35ea98b62512a869c19ea7b03cb-Abstract-Conference.html) · [DFlash](https://openreview.net/forum?id=Oz335dV48X) · [DSpark](https://arxiv.org/abs/2607.05147) |
| How much work does the target actually verify? | Chain versus tree, per-request admitted width, graph padding and backend changes. Count executed queries as well as logical drafts. | [SpecInfer](https://doi.org/10.1145/3620666.3651335) · [CAST](https://proceedings.iclr.cc/paper_files/paper/2026/hash/7f9923be721e32592466d9a49c6364e1-Abstract-Conference.html) · [vLLM Adaptive Verification](https://docs.vllm.ai/en/latest/features/speculative_decoding/adaptive_verification/) |
| What state does the next round read? | The accepted prefix owns the valid KV and recurrent/conv state. For long context, compare a compact draft working cache, local draft windows, and shared target KV plus sparse indices. | [ReplaySSM](kernels-compilers.md#communication-memory--io-19) · [DiffSpec](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap547.html) · [Windowed-MTP](https://arxiv.org/abs/2607.21535) · [DFly2](https://arxiv.org/abs/2611.34776) |
| When does serving benefit? | Compare strong target-only and fixed-speculation settings on matched traffic. Track latency, throughput, correctness, and actual draft/verify work as the batch fills. | [vLLM Dynamic Speculative Decoding](https://docs.vllm.ai/en/latest/features/speculative_decoding/dynamic_speculative_decoding/) · [ForeSpark](https://arxiv.org/abs/2611.13442) · [SpecSearch](https://arxiv.org/abs/2611.22296) |

## Open-source ecosystem

[vLLM](https://docs.vllm.ai/en/latest/features/speculative_decoding/) · [vLLM-Ascend](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/speculative_decoding.html) · [SGLang](https://docs.sglang.io/docs/advanced_features/speculative_decoding) · [TensorRT-LLM](https://nvidia.github.io/TensorRT-LLM/advanced/speculative-decoding.html) · [DeepInfer](https://github.com/deepseek-ai/DeepInfer) · [DeepSpec](https://github.com/deepseek-ai/DeepSpec) (DSpark, DFlash and EAGLE-3 training/evaluation; not a serving runtime). For the four-part systems treatment and community changes, see the [SAGE topic](https://lab.sage.org.ai/auto-research-report-website/#/topics/speculative-decoding).

### What the serving code actually controls

| Implementation | Verified entry point | Boundary that matters |
|---|---|---|
| vLLM batch-size policy | [Dynamic Speculative Decoding](https://docs.vllm.ai/en/latest/features/speculative_decoding/dynamic_speculative_decoding/#limitations) | A batch-size table chooses shared draft length, including zero. MoE DP falls back to static length rather than letting ranks independently change collective work. Do not confuse this switch with per-request pruning. |
| vLLM device-side verification budget | [Adaptive verification manager](https://github.com/vllm-project/vllm/blob/a234281b5030b1deb2ec46d09ccbf65c7b5fc5df/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L337-L478) · [requirements](https://docs.vllm.ai/en/latest/features/speculative_decoding/adaptive_verification/#requirements-and-limitations) | Startup timings estimate the cost of executed shapes; per-request survival estimates compete for a shared verification budget. Full CUDA Graph and a compatible backend are gates, not outcomes. |
| vLLM-Ascend | [Adaptive verification](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/speculative_decoding.html#adaptive-verification) · [MRv2 budget diagnostic](https://github.com/vllm-project/vllm-ascend/blob/cf81dfd2835aa865df7797474e7e7b6b799cf8f7/vllm_ascend/worker/v2/model_runner.py#L1838-L1868) · [GDN checkpoint metadata #24605](https://github.com/vllm-project/vllm-ascend/pull/24605) | Full decode ACLGraph is required by this feature; eager/pure PIECEWISE, PP, PCP, DCP and LoRA are excluded in the current guide. Hybrid GDN also needs the prior strided checkpoint layout, not the width of today's short verify query. |
| SGLang | [DFlash/DFlash2 with DP attention](https://docs.sglang.io/docs/advanced_features/speculative_decoding#dflash-and-dflash2-with-dp-attention) · [DSpark planner](https://github.com/sgl-project/sglang/blob/d97c4b8f7fe3eca19e75a01b88366eb753a1d3c2/python/sglang/srt/speculative/dspark_components/dspark_planner.py#L440-L476) · [EAGLE proposal and verifier probabilities #46385](https://github.com/sgl-project/sglang/pull/46385) | For the documented CUDA DP route the draft stays eager, while target verification may use graphs. The EAGLE change moves matching proposal probabilities into the CUDA draft path but explicitly leaves NPU worker-side. |
| DeepInfer DP verify budget | [MTP variable-length scheduler](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/csrc/engine/mtp_varlen.hpp#L290-L326) | The coordinated path sums expected progress and takes the maximum timing across ranks on supported query bounds; this is not independently choosing K per rank. |
| P/D split | [vLLM prefill-only drafter state #70829](https://github.com/vllm-project/vllm/pull/70829) · [Ascend P/D constraints](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/speculative_decoding.html#pd-separation) | Avoid conflating skipping draft verification on P with omitting all draft state: the vLLM P path still builds context K/V for the D drafter. The published P-only pressure experiment does not establish end-to-end fleet goodput. |

For a matched experiment, fix target, precision, topology, graph mode, arrival trace and sampling contract. Compare **target-only, speculation enabled with K=0 where supported, tuned fixed K, and adaptive K**; K=0 can still carry the drafter's state or memory footprint. Keep six counters: configured K, logical drafts, admitted queries, physical graph rows, accepted draft prefix and output actually emitted (including correction or bonus when emitted). Time the critical path through preparation, draft, verification, sampling and commit rather than summing overlapping spans. Use total output divided by total time for throughput; label server ITL separately from client stream-chunk gaps and SLO-qualified goodput. [vLLM acceptance metrics](https://docs.vllm.ai/en/latest/features/speculative_decoding/acceptance_metrics/) explicitly separate draft count from verified count and include a bonus token in its mean acceptance length convention. Longer accepted prefixes can still lose if the next graph bucket, KV/state repair or a rank barrier costs more than the extra progress.

## Industry practice & engineering developments

**MiniMax M4 (Dec 2026; first-party report, §§2.4.3, 6.4.2).** [System map](../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04): five-layer DSpark replaces pretraining MTP, co-trains with a detached backbone; Rollout Anchor Replay selects actual rejection-induced drafting anchors to maintain acceptance under evolving RL policies. Fig. 27 measures EAL, not serving TPS.

**DeepInfer (Nov 28):** [confidence-budgeted Ascend verification kernel](https://github.com/deepseek-ai/DeepInfer/blob/main/deepinfer/model_executor/layers/tilelang_ops/asc/schedule_mtp_varlen.py) computes cumulative acceptance estimates and variable query lengths on device; [target sampling](https://github.com/deepseek-ai/DeepInfer/blob/main/deepinfer/model_executor/layers/target_sampling.py) and verification are captured in device graphs. The [current scheduler](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/csrc/engine/mtp_varlen.hpp#L160-L337) combines startup graph costs, online forward/sampler estimates and DP budget coordination; compare [vLLM MRV2 Adaptive Verification](https://github.com/vllm-project/vllm/blob/main/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py) and [SGLang DSpark planner](https://github.com/sgl-project/sglang/blob/main/python/sglang/srt/speculative/dspark_components/dspark_planner.py). The [deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/main/doc/inference_deployment_qa.md#speculative-decoding) estimates −1.5% to +11% throughput vs fixed-5 across 16–96 sequences/rank (EP64/DP64); reduced verification alone is not a speedup. [Release scope](../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28).

Read [DeepSeek](../organizations/DeepSeek.md), [MiniMax](../organizations/MiniMax.md) and [Tencent](../organizations/Tencent.md) for model-native MTP, draft paths and engine integration. Track implementation changes in the upstream speculative-decoding code, especially verification and hybrid state handling.

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [Blockwise Parallel Decoding for Deep Autoregressive Models](https://papers.nips.cc/paper/8212-blockwise-parallel-decoding-for-deep-autoregressive-models) | NeurIPS 2018 | Google Brain | 候选块并行预测、验证最长正确前缀；投机/并行解码前驱。 |
| [Fast Inference from Transformers via Speculative Decoding](https://proceedings.mlr.press/v202/leviathan23a.html) | ICML 2023 | Google Research | Draft–Verify 和保留目标分布的采样规则；现代 Speculative Decoding 基础。 |
| [Medusa: Simple LLM Inference Acceleration Framework with Multiple Decoding Heads](https://proceedings.mlr.press/v235/cai24b.html) | ICML 2024 | Princeton · Together AI · UIUC · collaborators | 多解码头与 Tree-based Verification，拓展推测解码设计空间。 |
| [SpecInfer: Accelerating Large Language Model Serving with Tree-based Speculative Inference and Verification](https://doi.org/10.1145/3620666.3651335) | ASPLOS 2024 | CMU · Tsinghua · Stanford · collaborators | Token-tree parallel verification 集成到分布式和 Offloading Serving。 |

## Research directions (5)

Engineering directions organize the research literature by primary mechanism; related work may cross topic boundaries.

| Direction | Papers | What to work on |
|---|---:|---|
| [Draft Models & Candidate Generation](#draft-models--candidate-generation-26) | 26 | Draft/Target 组合、MTP、候选生成与相关多模态 Speculation。 |
| [Training-Free & Self-Speculation](#training-free--self-speculation-24) | 24 | N-gram/检索/自投机与模型自身的低成本草稿路径。 |
| [Tree & Parallel Verification](#tree--parallel-verification-15) | 15 | Candidate Tree、并行候选和 Target Verification 效率。 |
| [Serving Control & State Management](#serving-control--state-management-22) | 22 | 动态草稿与验证预算、状态提交与驻留、并发和分布式 Serving。 |
| [Diffusion & Non-AR Generation](#diffusion--non-ar-generation-17) | 17 | 非自回归/扩散解码、并行提交和相邻视觉生成执行。 |
| **Total** | **104** | |

### Find the paper by the failing part of the round

The [SAGE SpecDec analysis](https://lab.sage.org.ai/auto-research-report-website/#/topics/speculative-decoding) supplies the research questions; this index gives each paper one bibliography home. A paper can inform several questions without becoming several entries.

| If you observe… | Compare these mechanisms | Do not mistake it for… |
|---|---|---|
| The first mismatch cuts off most of the draft. | [Prefix-survival training](#training-for-prefix-survival-and-rollout-alignment): EAGLE-3, REAL Loss. Compare survival at each position on the same target/workload, and count draft time. | Better token-level accuracy alone. |
| Drafting consumes most of the round, even when acceptance is good. | [Proposal critical path](#proposal-latency-serial-tails-and-first-token-conditioning) and [system overlap](#critical-path-overlap-and-system-optimization): DFlash replaces serial work; Mirror tries to overlap work. | An improvement in verification compute or end-to-end goodput. |
| Short draft windows are cheap, but relevant evidence lies far back. | [History access](#long-context-history-access-and-draft-working-sets): Windowed-MTP, MagicDec; compare with [target sparsity reuse](#draft-working-sets-and-proposal-units) in DFly2. Check relevant-token distance as well as total context length. | An interchangeable choice between reclaiming KV and retaining semantic access. |
| A wider tree buys little accepted progress. | [Tree shapes and pruning](#tree-shape-pruning-and-verification-cost): CAST and Sequoia; count logical candidates, target queries actually executed and padded graph rows separately. | A policy for accepting semantically similar but non-identical output. |
| Verification is cheap at low load but expensive when the batch fills. | [Physical budgets](#architecture-aware-draft-and-verification-budgets) and [load-aware control](#load-aware-profitability-and-slos): SpecSearch, ForeSpark, AdaSpec. Compare target-only, tuned static K and adaptive K on the same arrival trace. | A universal benefit inferred from accepted length or single-stream TPS. |
| A rejected suffix changes the next step or leaves state allocated. | [Accepted state and reconstruction](#accepting-tokens-and-reconstructing-state): DiffSpec and HybridSpec; check rejected, partially accepted and fully accepted sequences against a clean reference before timing. | A single KV cursor fix that also restores recurrent or convolution state. |
| Multiple ranks disagree on work or wait for one expert/worker. | [Heterogeneous and distributed placement](#heterogeneous-and-distributed-placement), plus [MoE-specific verification cost](#architecture-aware-draft-and-verification-budgets). Compare per-rank step times, bytes and collective order, not just global batch size. | A result from one rank or one graph bucket. |
| Constraints or a different sampler change emitted tokens. | [Sampling law and reuse](#sampling-law-tree-traversal-and-probability-reuse). Name the reference law, stopping rule and grammar; distinguish exact sampling, greedy parity and approximate acceptance. | Seed-for-seed equivalence for all samplers, or quality parity inferred from speed. |
| The engine denoises a block instead of verifying drafts with an AR target. | [Diffusion position commit](#position-commit-and-denoising-rounds) and [cache validity](#cache-validity-sparse-compute-and-peak-memory); report denoising passes, work per committed token and quality. | DFlash-style diffusion drafting, which retains an autoregressive target verifier. |

### Read the comparison before quoting the speedup

- **An adaptive policy is not automatically better than a strong static setting.** [CurveK v1, §6](https://arxiv.org/html/2612.05252v1#S6.SS1) reports average wins over OTF/TurboSpec across six author settings, but vs the hindsight best fixed K per setting it reports +0.41% for greedy and −0.76% for sampled decoding. The oracle is not deployable; it tells us how much headroom remains after tuning K.
- **A larger KV pool is not inherently faster drafting.** [LinearSpec v1, §E.2](https://arxiv.org/html/2612.02985v1#A5.SS2) admits up to 29 requests vs 16 for DSpark in a 32K/C32 comparison. Accounting for a windowed baseline shrinks the claimed pool-capacity gain from 73% to 19%; this adjustment is not a new measured throughput result.
- **Overlapping a draft moves work, it need not remove work.** [HeadStart v1](https://arxiv.org/html/2612.06227v1) gives a paired single-H200, batch-1, greedy result of +3–11%, while the verifier grows 4.6% in its GSM8K profile. To test transferability, compare the same draft with and without overlap at the same graph shape and report any added traffic or synchronization.
- **Long context is not one workload.** [FreeLong v1, Fig. 6](https://arxiv.org/html/2612.03576v1) examines original-drafter speedups after the first token at 32K/128K and separates relevant-evidence distance from total prompt length. It does not measure admission capacity or prefill speedup.

## Papers (104)

Five-line entries use the [seven-question full-text review](../CURATION.md#seven-question-full-text-review). Untouched short entries remain catalog summaries, not completed full-text cards.

### Draft Models & Candidate Generation (26)

Draft/Target 组合、MTP、候选生成与相关多模态 Speculation。

#### Training for prefix survival and rollout alignment

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2023 | [Speculative Decoding: Exploiting Speculative Execution for Accelerating Seq2seq Generation](https://aclanthology.org/2023.findings-emnlp.257/) | Findings EMNLP 2023 | 提出早期 Seq2seq Speculative Execution 与验证方案，是后续损失无关 Draft/Verify 体系的前驱。（KEEP_FOUNDATIONAL） |
| 2024 | [DistillSpec: Improving Speculative Decoding via Knowledge Distillation](https://proceedings.iclr.cc/paper_files/paper/2024/hash/8766fbc68e1ed1cdef712ce273e0a363-Abstract-Conference.html) | ICLR 2024 | 以蒸馏优化 Draft Model 与 Target 的接受概率，减少验证开销。 |
| 2024 | [EAGLE: Speculative Sampling Requires Rethinking Feature Uncertainty](https://proceedings.mlr.press/v235/li24bt.html) | ICML 2024 | 在倒数第二层特征空间预测草稿，修正 Feature Uncertainty；评测生成速度与分布保持。 |
| 2025 | [EAGLE-3: Scaling up Inference Acceleration of Large Language Models via Training-Time Test](https://proceedings.neurips.cc/paper_files/paper/2025/hash/c7b5a35ea98b62512a869c19ea7b03cb-Abstract-Conference.html) | NeurIPS 2025 | 跨层 Feature Fusion 与 Training-time Test 优化 Speculative Drafter，增加高概率接受 Token。 |
| 2026 | [DREAM-S: Speculative Decoding with Searchable Drafting and Target-Aware Refinement for Multimodal Generation](https://aclanthology.org/2026.acl-long.2177/) | ACL 2026 | 相邻 VLM Decoding：针对目标硬件以 NAS 搜索 Draft–Target 交互和 Draft 架构，结合 Attention Entropy 控制知识蒸馏；需要训练，不是 Drop-in Serving Scheduler。（KEEP_ADJACENT / REQUIRES_FINETUNING） |
| 2026 | [PARD: Accelerating LLM Inference with Low-Cost Parallel Draft Model Adaptation](https://openreview.net/pdf/1effe7e77a921bb4b55fe9a203cee43f0674fc6d.pdf) | ICLR 2026 | Conditional Drop-token 训练使单次 Draft Forward 并行产生多个候选 Token，Target-independent Draft 可跨模型复用；作者有 vLLM 实测与公开代码，适合复现。 |
| 2026 | [PRISM: Parametrically Refactor Inference for Speculative Decoding Draft Models](https://openreview.net/forum?id=cvU2HuuxEf) | MLSys 2026 | PRISM（MLSys 2026）对 speculative decoding 中的 draft 模型推理做参数化重构，在保持验证阶段正确性的前提下降低草稿生成的算力与延迟开销，从而提升草稿生成效率与验证吞吐量 **复审证据：**[MLSys 2026](https://proceedings.mlsys.org/paper_files/paper/2026/hash/414fd191b3246a19a55741b938380136-Abstract-Conference.html)：Draft 不同预测步拆分参数/计算路径，作者对优化 Serving Engine 报告 Decode Throughput >2.6×；不等于所有在线 Batch Goodput。 （KEEP_SOURCE_VERIFIED; AUTHOR_REPORTED; NOT_INDEPENDENTLY_REPRODUCED） |
| 2026 | [RepSpec: Structural Re-parameterized Draft Model Training for Speculative Decoding](https://openreview.net/forum?id=bqEi97qzzz) | ICLR 2026 | 训练时在草稿模型旁并联冗余线性支路、推理前以结构重参数化把支路等价折叠回主干，在不增加推理开销的前提下扩大有效容量，从而提高接受序列长度并叠加线性与非线性混合训练。 |
| 2026 | [SpecDiff-2: Scaling Diffusion Drafter Alignment For Faster Speculative Decoding](https://proceedings.mlsys.org/paper_files/paper/2026/hash/041dad5ed2191b44ba3ed0e00cdc3187-Abstract-Conference.html) | MLSys 2026 | 使用离散扩散并行 Drafter 与自回归验证器对齐，提高接受率。 |
| 2026 | [Variational Speculative Decoding: Rethinking Draft Training from Token Likelihood to Sequence Acceptance](https://openreview.net/forum?id=7xO0ADKJu8) | ICML 2026 | 把草稿训练从贪心轨迹的 token 似然改为对潜在草稿路径做变分推断，直接最大化目标模型接受概率并减小与目标分布的散度，使解码相对 EAGLE-3 加速 9.58%。 |
| 2026 | [RCSD: Reinforcement and Continual Learning for Domain-Specific Speculative Decoding](https://arxiv.org/abs/2610.29527) | arXiv 2026 (preprint; Oct 22 announcement) | 从真实 Accept/Reject 轨迹构建隐式偏好，训练 Draft 直接最大化 Acceptance Length；作者相对 HASS 报告平均接受长度 +35%、实际端到端推理 1.35×。需训练专用 Draft，非仅 Runtime 可插拔优化。（KEEP_STRICT；DRAFT_RETRAINING；NOT_REPRODUCED） |
| 2026 | [REAL Loss: Optimizing Real Expected Acceptance Length for Speculative Decoding](https://arxiv.org/abs/2611.14399) | arXiv 2026 (Nov 10 preprint) | 从沿单条验证路径的实际 **Expected Acceptance Length** 推导带 Path Weights 与 Rao–Blackwellization 的 Draft Training Loss，修正部分 Token/Block 代理目标的条件路径偏差。作者在 Qwen3.6-35B-A3B + Domino、9 个任务子集/5 个种子比较 Loss-level EAL；**不是已报告的完整 E2E Serving Speedup**；[参考实现](https://github.com/King-ty/speculators/tree/real-loss)。**KEEP_PREPRINT_EXPLORE / DRAFT_RETRAINING / LOSS_LEVEL / AUTHOR_REPORTED**。 |

#### Proposal latency, serial tails and first-token conditioning

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [DFlash: Block Diffusion for Flash Speculative Decoding](https://openreview.net/forum?id=Oz335dV48X) | ICML 2026 | **[problem]** 交互式自回归服务希望每轮交付更多 token，但逐步生成草稿会在目标验证之外增加串行前向。<br>**[gap]** EAGLE-3 的树能扩大候选覆盖，却要逐层扩展；不读目标特征的小型并行扩散草稿也可能因连续前缀命中率不足而抵消提速。<br>**[approach]** DFlash 把锚点和掩码位置放进一次并行块前向，将冻结目标的多层隐藏特征融合后投影成草稿器逐层 K/V，并保留目标验证。<br>**[evidence]** 在单张 B200 的 SGLang FA4 上，MATH-500 的作者对照显示并发 1 和 32 时相对自回归的吞吐分别为 5.1× 和 2.8×，不是线上尾延迟（[表 3](https://arxiv.org/html/2602.06036v2)）。<br>**[takeaway]** 它适合当并行草稿基线，但要把按目标训练的草稿器、独立上下文 KV 和长输入接受长度一起计入，而不是把少一次草稿前向当成整轮加速。 |
| 2026 | [DSpark: Confidence-Scheduled Speculative Decoding with Semi-Autoregressive Generation](https://arxiv.org/abs/2607.05147) | arXiv 2026 (preprint) | **[problem]** 并行块草稿在各位置独立预测时容易拼出不一致的后缀，高并发时全块验证还会挤占其他请求的目标算力。<br>**[gap]** 只靠并行前向降低提案延迟没有解决块内依赖，而固定验证长度不能随接受概率和服务负载调整。<br>**[approach]** DSpark 用并行骨干与轻量串行头建模块内依赖，用置信头估计前缀存活曲线，再根据实测步速跨请求分配验证长度。<br>**[evidence]** 作者比较 DeepSeek-V4 线上预览的 DSpark-5 和旧生产 MTP-1：在 Flash 每用户 80 tok/s、Pro 每用户 35 tok/s 的服务门槛下，聚合吞吐分别提高 51% 和 52%（[图 7](https://arxiv.org/html/2607.05147v1)）。<br>**[takeaway]** 把草稿物理宽度和目标验证裁剪作独立变量：少验一行不会退回已花掉的草稿算力，裁剪若使用已采样结果还可能引入选择偏差。 |
| 2026 | [HCSpec: Two-Tier Horizontal Cascade Speculative Decoding for High-Efficiency Large Language Model Inference](https://aclanthology.org/2026.acl-long.353/) | ACL 2026 | 根据 Draft 位置边际价值递减采用重/轻双层级 Draft 模块并横向级联；与 EAGLE-3 有端到端加速对照，需计入额外 Draft 训练和维护。 |
| 2026 | [Jakiro: Boosting Speculative Decoding via Decoupled MoE](https://aclanthology.org/2026.acl-long.487/) | ACL 2026 | 将位置共享特征的 Draft 解耦为多 Expert 路径，配合 Contrastive Enhanced Parallel Decoding 增加候选多样性；作者推理实验与 Strong Draft Baseline 对照，未独立复现。 |
| 2026 | [JetSpec: Breaking the Scaling Ceiling of Speculative Decoding with Parallel Tree Drafting](https://arxiv.org/abs/2606.18394) | arXiv 2026 (preprint; earlier version JetFlow, same paper) | 训练由 Frozen Target Hidden States 条件化的 **Causal Parallel Draft Head**，单次 Forward 生成带 Branch-wise 因果条件的 Tree；Target Tree-Verify 保留投机解码的输出分布合同。作者在 H100/B200、Qwen3-8B、**单流及高树预算**报告最高 9.64× vs 普通 AR 解码；不等于高并发 vLLM TPOT/Goodput。公开 [Kernel/独立引擎](https://github.com/hao-ai-lab/JetSpec) 和 [独立 vLLM 集成分支](https://github.com/JetSpec-project/vllm-jetspec)，需额外训练 Draft Head；未在 Ascend 重现。（KEEP_STRICT; REAL_GPU; REQUIRES_FINETUNING; PUBLIC_CODE; AUTHOR_REPORTED） |
| 2026 | [Domino: Decoupling Causal Modeling from Autoregressive Drafting in Speculative Decoding](https://aclanthology.org/2026.emnlp-main.1015/) | EMNLP 2026 Main (ACL Anthology, October) | 用一次并行 Draft Backbone 生成整段初始概率，再以 Lightweight Domino Head 注入 Prefix-dependent Causal Correction，替代高成本 AR Draft；训练采用 Base-anchored Curriculum，使 Parallel Backbone 与 Causal Head 对齐。作者 Qwen3 对照在 **Transformers 端到端最高 5.49×**、**SGLang Serving Throughput 最高 5.8×**（不同 Backend/Metric）。**TRAINED_DRAFTER / BASELINE_AND_SAMPLING_EQUIVALENCE_CONTRACT / AUTHOR_ARTIFACT_NOT_RUN / NOT_REPRODUCED**；非可直接替换的通用 Kernel。（KEEP_STRICT） |
| 2026 | [ChainFlow: Few-Step Latent Flow Matching for Speculative Decoding](https://arxiv.org/abs/2611.08669) | arXiv 2026 (Nov 5 preprint) | 使用 Target Hidden-state 条件化的压缩潜变量 Flow Drafter 和 Token Feedback/Tree Drafting，用 1–2 步代替逐 Token Draft；**需要训练 Drafter**。作者在 **B300、vLLM 0.31.0、Qwen3.5、Greedy Batch1** 对比 EAGLE-3/DFlash，另测试语言适配和部分并发。**TRAINED_DRAFTER / EXACT_TARGET_VERIFICATION / REAL_GPU / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [Give the Drafter a Second Chance to Guess: Parallel Reconsideration for Speculative Decoding](https://arxiv.org/abs/2611.05724) | arXiv 2026 (preprint, Nov 3) | 用 Drafter 自身不确定性驱动 **并行额外 Forward Reconsideration**，训练 Self-query/Mixed-cache Head；保持 Target Verification 不变、输出 Sampling Contract，融合到 Draft Tree。作者相对 **EAGLE-3.1** 在 Llama3.1/Gemma3/Qwen3、Greedy/Nonzero Temperature 多题型测 Acceptance +5.3–10.2%、Wall-clock Speedup +3.5–9.2%，另测 Batch1–16。**需要训练 Draft，不是原模型无损新 Kernel；没有证明线上 SLO Goodput**。**TRAINED_DRAFTER / REAL_GPU / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [Weights That Stay: On-Chip Megakernels for Serial Heads in Speculative Decoding](https://arxiv.org/abs/2611.00506) | arXiv 2026 (Oct 31 submitted; Nov listing) | 保持 Markov/DSpark/Recurrent Speculative Drafter 的 **Vocabulary Projection Shards 常驻 On-chip SM**，Persistent Megakernel 内串行 Draft Walk 并 GPU 端 Sampling/State Advance，避免重复读取 Head Weights 和 Host Launch。作者在 **H100 SXM80GB (SGLang integrated Qwen3-4B/8B)、B200 (Head-only)**，3,030 Prompts/9 Datasets、固定 Concurrency 与同版本 SGLang Baseline 实测 **4B E2E Throughput 最高 +12.3%，8B +8.6%**；**Head-level DSpark up to 11.6× 不等于 Serving 11.6×，只适用带 Serial Head 的特定 Parallel Drafter**。**REAL_GPU_E2E / DRAFTER_SPECIFIC / NOT_REPRODUCED**。（KEEP_STRICT） |

#### Draft working sets and proposal units

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [DFly2: Turbocharging Long-Context Speculative Decoding by Sharing the Target’s Sparsity](https://arxiv.org/abs/2611.34776) | arXiv 2026 (preprint) | **[problem]** 在原生稀疏目标的长上下文和 Agent 任务里，目标已压低历史读取成本，独立草稿的缓存和索引却可能成为系统瓶颈。<br>**[gap]** 全长草稿 KV 成本随提示增长，固定窗口会丢掉远距信息，而逐查询重选索引又会带来额外计算。<br>**[approach]** DFly2 复用配对目标层的 KV 和锚点附近已选的稀疏索引，并用目标层初始化和锚点隐藏态调节并行块草稿，不为历史上下文另建草稿缓存。<br>**[evidence]** 在 DeepSeek-V4.1-Flash 贪心评测中，按相同每用户解码速率与 DSpark 比较，64K CodeSpan 和 SWE 的聚合吞吐分别提高 62% 和 81%，使用 8 个预填充实例供给 1 个解码实例（[图 7](https://arxiv.org/html/2611.34776v1)）。<br>**[takeaway]** 能复用稀疏目标 KV 和索引才有这条路径，复现应分别测量索引带来的接受收益与 KV 共享省下的预填充和驻留开销（同文表 10）。 |
| 2025 | [Accelerating LLM Inference with Lossless Speculative Decoding Algorithms for Heterogeneous Vocabularies](https://proceedings.mlr.press/v267/timor25a.html) | ICML 2025 | 消除 Draft 与 Target 必须共享 Tokenizer/Vocabulary 的约束，保留目标采样分布。 |
| 2026 | [Multi-Scale Local Speculative Decoding for Image Generation](https://openaccess.thecvf.com/content/CVPR2026/html/Peruzzo_Multi-Scale_Local_Speculative_Decoding_for_Image_Generation_CVPR_2026_paper.html) | CVPR 2026 | **MuLo-SD** 在 AR 图像模型上用低分辨率 Draft→Upsampling→高分辨率 Target 并行验证，并用邻域局部拒绝/重采样避免传统 Raster-scan 前缀回退。作者在 GenEval、DPG-Bench、FID/HPSv2 对照中报告特定分辨率最高约 **5× Image Generation 加速**，**只评价图像与视觉质量，不验证文本 LLM 推测解码的概率等价或在线 Goodput**；属于可借鉴的空间感知 Draft/Verify 相邻机制。（KEEP_ADJACENT；AUTHOR_REPORTED） |
| 2026 | [NanoSpec: Accelerating Speculative Decoding using Minimalist In-Context Vocabularies](https://proceedings.mlr.press/v306/chen26fm.html) | ICML 2026 | 动态收缩 Draft 词表，并以异步 Gather/GPU 驻留状态克服稀疏访存瓶颈，报告端到端推测解码收益。 |
| 2026 | [Phrase-Level Speculative Decoding on a Frozen Target](https://arxiv.org/abs/2611.12464) | arXiv 2026 (Nov 9 preprint) | 用独立短 Phrase Vocabulary + 训练得到的轻量 MLP Head 预测 1–3 词短语，再展开回冻结 Target 的 Tokenizer 并用 Prefix-tree Verify；改的是 **Draft Unit** 而非简单增加树宽。作者在单张 A5000、Qwen3-4B、Batch1 的 HuggingFace greedy 基线测 GSM8K/MATH/MT-Bench；仅声称 **Greedy Argmax Identity**，未验证通用采样合同/生产 Serving Goodput。**KEEP_PREPRINT_EXPLORE / TRAINED_HEAD / GREEDY_ONLY / NOT_REPRODUCED**。 |

### Training-Free & Self-Speculation (24)

N-gram/检索/自投机与模型自身的低成本草稿路径。

#### Long-context history access and draft working sets

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Windowed-MTP: Removing the Full-Context Draft-KV Tax at Million-Token Context](https://arxiv.org/abs/2607.21535) | arXiv 2026 (preprint) | 将现有 MTP 草稿头的注意力限制在近期窗口与 attention sink，Target 仍用完整上下文验证。作者在 SGLang 的百万 token 长度实验比较整步成本与接受长度。 |
| 2024 | [TriForce: Lossless Acceleration of Long Sequence Generation with Hierarchical Speculative Decoding](https://arxiv.org/abs/2404.11912) | COLM 2024 | 用目标模型自身的 4-bit 量化 KV 缓存充当草稿：草稿阶段只读量化 KV 并配合稀疏注意力快速产生候选，验证阶段用全精度 KV 校验，从而在长序列上无损加速且无需额外训练草稿模型。 |
| 2025 | [MagicDec: Breaking the Latency-Throughput Tradeoff for Long Context Generation with Speculative Decoding](https://proceedings.iclr.cc/paper_files/paper/2025/hash/13f972adf12bdf886583d48cd528002f-Abstract-Conference.html) | ICLR 2025 | **[problem]** 长上下文、高并发解码的瓶颈可能从读权重转向读随批量和历史长度增长的 KV，导致按短上下文经验设的投机策略不再合适。<br>**[gap]** 缩小草稿模型会省权重读取却不会消除全历史 KV，对每次查询重新检索历史还能让选择成本吞掉更高接受率的收益。<br>**[approach]** MagicDec 把草稿 KV 预算、历史选择算法和草稿长度放入同一个逐 token 成本模型，用裁剪历史的草稿压低读量，目标仍走完整历史验证。<br>**[evidence]** ICLR 正式版表 2 中，作者在 8×H100、Llama-3.1-8B、100K、batch 41 的 CWE 任务上用 SnapKV 自投机测得相对 AR 2.51×（[§5、表 2](https://proceedings.iclr.cc/paper_files/paper/2025/file/13f972adf12bdf886583d48cd528002f-Paper-Conference.pdf#page=9)）。<br>**[takeaway]** 先扫描 batch×上下文找读权重与读 KV 的交叉点，再同时比较草稿成本、验证成本和接受长度；固定批实验不是线上 SLO 好吞吐。 |
| 2025 | [RAPID: Long-Context Inference with Retrieval-Augmented Speculative Decoding](https://proceedings.mlr.press/v267/chen25s.html) | ICML 2025 | 构建基于检索短上下文的 Draft LLM 来推测长上下文 Target 的生成结果。 |
| 2026 | [ASPIRE: Asynchronous Batched Self-Speculative Decoding for Long-Context LLM Inference](https://arxiv.org/abs/2609.17943) | COLM 2026 | 统一 Mixed Forward 允许不同请求异步 Draft/Verify，按 Acceptance Rate 自适应 Draft 长度并在中间层刷新 Sparse Context；正式 COLM 2026 名单与公开 Benchmark+逐请求计时/Token Hash 工程已查证，速度提升仍为作者报告。 |
| 2026 | [Dustin: Draft-Augmented Sparse Verification for Efficient Long-Context Generation with Speculative Decoding](https://proceedings.mlr.press/v306/lee26d.html) | ICML 2026 | 利用 Draft Lookahead 和目标历史 Attention 在长上下文 Speculation 中识别必要 KV，限制重要性评分 Head 数以降低 Verify 的 KV 加载；在 Qwen2.5-72B、32K 上报告端到端实测。 |
| 2026 | [LongSpec: Long-Context Lossless Speculative Decoding with Efficient Drafting and Verification](https://aclanthology.org/2026.acl-long.83/) | ACL 2026 | 使用常数大小 Draft KV、位置索引修正训练与长上下文执行差异，并重构前缀/Tree Attention 计算；论文报告长上下文真实 Wall-clock 收益，需核 Target/Draft 与 Prefix 实测公平性。 **复审证据：**[ACL 2026](https://aclanthology.org/2026.acl-long.83/)：恒定大小 Draft KV、位置修正与 Prefix/Tree Verification；作者 QwQ 数学任务 Wall-clock 最多缩短 2.34×。Lossless 指投机目标分布，不宣称数值逐位恒等。 （KEEP_SOURCE_VERIFIED; AUTHOR_REPORTED; NOT_INDEPENDENTLY_REPRODUCED） |
| 2026 | [Vegas: Self-Speculative Decoding with Verification-Guided Sparse Attention](https://proceedings.mlr.press/v306/yue26a.html) | ICML 2026 | Verify 阶段复用 KV 重要性信息，为后续 Self-speculative Draft 加速。 |
| 2026 | [Prefix Keys and Values Matter Late: RIPE Caching for Self-Speculative Decoding in Looped Language Models](https://arxiv.org/abs/2610.34436) | arXiv 2026 (preprint; Oct 26 announcement) | Looped LM 的多 Loop KV 平面中，仅深层平面全长保留，最近窗口保留全深；作者在 Huginn/Raven 的预注册 GPU 实验报告 Self-speculation 2.58×（deepest plane）、固定内存吞吐 2.24×。模型特定、改变中间 KV 近似，非完全数值等价。（KEEP_STRICT；APPROXIMATE_CACHE；NOT_REPRODUCED） |

#### Cheaper self-draft compute and shared weights

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [LayerSkip: Enabling Early Exit Inference and Self-Speculative Decoding](https://aclanthology.org/2024.acl-long.681/) | ACL 2024 | 训练时对浅层施加低 dropout 并共享 early-exit 损失，推理时从浅层退出草稿、用剩余层自推测验证修正，无需额外草稿模型且共享草稿与验证计算；Llama 上摘要最高 2.16 倍、编码 1.82 倍加速，代码开源。 |
| 2025 | [QSpec: Speculative Decoding with Complementary Quantization Schemes](https://aclanthology.org/2025.emnlp-main.240/) | EMNLP 2025 | 用低精度权重+激活 Draft 与高精度 Weight-only Verify 共享权重及 KV，避免独立 Draft 模型/重训练；作者测试 Batch Decode 质量与性能，旧账本误记 EMNLP 2026。 |
| 2025 | [Utility-Driven Speculative Decoding for Mixture-of-Experts](https://arxiv.org/abs/2506.20675) | arXiv 2025 (preprint; Cascade system) | 在 vLLM 五类 MoE 实测发现投机验证可放大 Expert 权重加载；以短测试窗口估计 Token Gain/Verification Cost，按迭代启停并自适应调整 Draft 长度，避免静态 Speculation 引起的吞吐回退。 |
| 2026 | [Accelerating Large-Scale Reasoning Model Inference with Sparse Self-Speculative Decoding](https://proceedings.mlsys.org/paper_files/paper/2026/hash/66a026c0d17040889b50f0dfa650e5e0-Abstract-Conference.html) | MLSys 2026 | SpecGen 利用 PillarAttn 稀疏 Draft、延迟验证和运行时 KV 管理。 |
| 2026 | [Cassandra: Enabling Reasoning LLMs at Edge via Self-Speculative Decoding](https://doi.org/10.1109/ISCA66397.2026.00022) | ISCA 2026 | 使用剪枝和尾数截断实现无需训练的轻量 Self-speculative Drafter，并在消费级 GPU 验证。 |
| 2026 | [CATS: Cascaded Adaptive Tree Speculation for Memory-Limited LLM Inference Acceleration](https://arxiv.org/abs/2605.11186) | arXiv 2026 (preprint) | 在显存受限设备上按内存预算与参数卸载模式做自推测的级联验证与修正，使峰值显存等于目标模型本身；在五种基准的真实边缘设备上最高 5.08 倍加速，较 SOTA 高 1.45 倍，代码 MIT 开源。 |
| 2026 | [KnapSpec: Self-Speculative Decoding via Adaptive Layer Selection as a Knapsack Problem](https://openreview.net/forum?id=k5nKHWp9VC) | ICML 2026 | 把自投机解码的草稿层选择重构为背包问题，按上下文长度实测 Attention 与 MLP 的硬件时延并用并行动态规划在线求解最优跳层组合，免训练实现最高 1.47× 墙钟加速。 |
| 2026 | [S³R: Fast and Faithful RL Rollouts via Self-Sparse Speculative Decoding](https://arxiv.org/abs/2610.13202) | arXiv 2026 (preprint; Oct 9) | RLVR 多样本 Group-relative Training 的 Rollout 用稀疏 Attention Draft + 完整 Attention Verification/Exact Speculative Sampling 保留 Dense Policy 的采样分布，KV-aware Schedule 避免反复 Offload；作者在 Qwen3-1.7B/8B 报告 **RL 训练端到端吞吐** 约 1.39×/1.35×。**INFERENCE_GENERATION_INSIDE_RL / TRAINING_THROUGHPUT_NOT_ONLINE_SERVING / EXACT_SAMPLING_UNDER_PAPER_ASSUMPTIONS**。（KEEP_ADJACENT；NOT_REPRODUCED） |
| 2026 | [EfficientRollout: System-Aware Self-Speculative Decoding for RL Rollouts](https://arxiv.org/abs/2606.18967) | NeurIPS 2026 (accepted list; preprint Jun 17; [code](https://github.com/furiosa-ai/EfficientRollout)) | RL Rollout Target Policy 持续更新导致固定 Draft Drift；从每轮 Policy 构造 Quantized Self-Drafter，并用 Batch/Length-aware SD Toggle + Acceptance-aware Draft Length 避免大 Batch 的低收益推测。作者在 8×A100、VeRL 0.7 + vendored vLLM 0.11.2 报告 **Rollout Latency 最高 −19.6%、RL 端到端 −12.7%** 对比加速 AR Rollout，按标准 Target Verify 保持目标分布。**RL_TRAINING_ROLLOUT_NOT_ONLINE_SERVING / AUTHOR_ARTIFACT / NOT_REPRODUCED**。（KEEP_ADJACENT；VENUE_CONFIRMED） |
| 2026 | [GPU-Resident Speculative Decoding for In-Browser LLM Inference with WebGPU](https://arxiv.org/abs/2610.39761) | arXiv 2026 (preprint; Oct 29) | Browser WebGPU 的 CPU Readback/Dispatch Barrier 令逐 Token Speculation 失去优势：将 Draft、Verify、Accept 和 KV Maintenance 放入 GPU-resident Loop，配合确定性 Integer Multi-token Kernels 与 Context-mixing Drafter；作者在三种 Client GPU、七模型/11任务相较 WebLLM 报告 3.5–8.6× Decode，且**只声称与同一 Quantized Greedy Runtime 精确一致**。**CLIENT_WEBGPU_HARDWARE / OPTIMIZED_KERNEL_PLUS_SD_COMPOSITE / NOT_SERVER_GPU_OR_SAMPLING_EQUIVALENCE / NOT_REPRODUCED**。（KEEP_ADJACENT） |

#### Retrieval and draft-free candidates

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [Break the Sequential Dependency of LLM Inference Using Lookahead Decoding](https://proceedings.mlr.press/v235/fu24a.html) | ICML 2024 | 以 Jacobi 风格的并行序列修正与 N-gram 验证加速自回归推理，减少独立 Draft Model 依赖。 |
| 2025 | [SuffixDecoding: Extreme Speculative Decoding for Emerging AI Applications](https://openreview.net/forum?id=uwL0vbeEVn) | NeurIPS 2025 | 用后缀树缓存提示与历史输出中的长 token 序列作为无模型草稿来源，按接受可能性自适应决定每次投机的 token 数，在 SWE-Bench 等智能体负载上取得最高 3.9× 加速。 |
| 2026 | [SSSD: Simply-Scalable Speculative Decoding](https://aclanthology.org/2026.acl-long.1530/) | ACL 2026 | 无训练 N-gram Matching 搭配 Hardware-aware Speculation，降低引入辅助 Draft 模型的部署门槛；作者在多领域和长上下文报告延迟收益，非自动保证线上 Goodput。 |
| 2026 | [UniSpec: Training-Free Speculative Decoding for Robust LLM Acceleration Across Languages and Hardware](https://aclanthology.org/2026.acl-long.285/) | ACL 2026 | 设备校准的 Draft 大小、N-gram Confidence Scoring 与 Speculation Tree Expansion，跨语言多硬件免训练投机解码；作者发布代码与 Benchmark，并声称保持自回归输出质量，未复现。 |
| 2026 | [Towards Green Text Generation: Memory-Based Speculative Decoding](https://arxiv.org/abs/2611.16714) | arXiv 2026 (Nov 12 preprint) | **Olifant** 使用 CPU memory-based classifier 低成本预测短窗口的下一 Token，避免第二个 GPU Draft Model；分别测 **有/无 Target KV Cache** 的吞吐与能耗。作者在消费级设备上报告 KV-cached regime 约 1.25× Throughput；无 KV Cache 的 2.43× 属于**另一慢基线**，不得混用。区别于当前 simple n-gram proposer，但未证明可迁移到 vLLM/910B2/高并发。**KEEP_PREPRINT_EXPLORE / CPU_DRAFTER / ENERGY_SCOPED / NOT_REPRODUCED**。 |

### Tree & Parallel Verification (15)

Candidate Tree、并行候选和 Target Verification 效率。

#### Tree shape, pruning and verification cost

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [EAGLE-2: Faster Inference of Language Models with Dynamic Draft Trees](https://aclanthology.org/2024.emnlp-main.422/) | EMNLP 2024 | 依据上下文相关的接受率动态构造 Draft Tree，区别于静态树推测路径。 |
| 2024 | [Sequoia: Scalable and Robust Speculative Decoding](https://proceedings.neurips.cc/paper_files/paper/2024/hash/ea1f5f0878d43ff4fb8bf64ef4a2326c-Abstract-Conference.html) | NeurIPS 2024 | 把投机解码的候选树构造与验证形式化为动态规划：依据目标硬件特性与采样温度离线推导最优树拓扑，使树形验证在多 batch、多温度下保持鲁棒，避免手工设计的固定树在新场景下命中率塌陷。 |
| 2026 | [Goose: Anisotropic Speculation Trees for Training-Free Speculative Decoding](https://arxiv.org/abs/2604.02047) | COLM 2026 (accepted; author preprint) | **GOOSE** 用 Prompt N-gram Match 的可靠 Deep Spine 配合基于历史 Logits 的 Wide Branch，非对称分配固定 Tree Verification Budget；作者在 A40/2×A100、5 模型 × 5 任务、Batch=1 Greedy 下报告严格相同输出与墙钟速度，对比 PLD、Token Recycling、REST、Lookahead、EAGLE-2，代码含 [Test/Benchmark](https://github.com/2kinto/GOOSE_Speculative_Decoding)；未测在线并发/随机 Sampling。 |
| 2026 | [Inference-Cost-Aware Dynamic Tree Construction for Efficient Inference in Large Language Models (CAST)](https://proceedings.iclr.cc/paper_files/paper/2026/hash/7f9923be721e32592466d9a49c6364e1-Abstract-Conference.html) | ICLR 2026 (formal conference paper) | **[problem]** 树形投机在同一模型和任务上换设备或增加 batch 后，扩一层草稿或多验证一批节点的耗时会改变，最划算的树也会变。<br>**[gap]** 只按候选置信度排列能提高接受长度，却不能识别收益小于额外毫秒的分支，论文图 4 给出了接受长度与加速比不一起上升的例子。<br>**[approach]** CAST 用按 batch 和推理形状测得的成本表计算边际收益，先在草稿阶段剪宽度和深度，再在目标阶段重新排序并裁剪待验节点。<br>**[evidence]** 在固定 batch 8、温度 0 的 Llama-3.1-8B HumanEval 上，作者报告 CAST 与 EAGLE-3 相对同一 AR 各为 2.62× 和 1.97×（[§4 与表 2](https://proceedings.iclr.cc/paper_files/paper/2026/file/7f9923be721e32592466d9a49c6364e1-Paper-Conference.pdf#page=9)）。<br>**[takeaway]** 换引擎或图桶后要重测候选节点的物理成本，不能拿固定批里的加速比代替异步在线准入和尾延迟。 |
| 2026 | [Accelerating Speculative Decoding with Block Diffusion Draft Trees](https://arxiv.org/abs/2604.12989) | arXiv 2026 | **DDTree** 把 DFlash Block Diffusion Drafter 的逐 Token 候选概率构造成 **Best-first, Fixed-node-budget Draft Tree**，用祖先 Attention Mask 让 AR Target 单次验证多分支；与普通 DFlash 单序列验证区分。原文给出 Diffusion Draft→Tree→Verify 机制和 Acceptance/Latency 实验信号；**候选概率是 Surrogate，真实 Sampling Contract 由 Target Verification 保证；不宣称任意负载优于 EAGLE-3 或已有 Serving 线上效果**。**KEEP_PREPRINT_EXPLORE / DRAFT_TREE / NOT_REPRODUCED**。 |
| 2026 | [DForkTree: Accelerating Speculative Decoding with Fork-Aware Block Diffusion Draft Trees](https://arxiv.org/abs/2611.12356) | arXiv 2026 (Nov 9 preprint) | Block-parallel Drafter 的 Position Marginals 在树分叉后条件失配；用 Target 输出的 n-gram PMI 重新校准 Branch Scores、在 GPU 构建 Fork-aware Tree。**Tree Construction 免训练，不代表底层 DFlash Drafter 免训练**。作者在 Qwen3.5-4B/9B，共用 Drafter/Verifier 的 Tree 对照中报告比 DFlash 最高 +41.5%、比 DDTree +15.1%；[代码](https://github.com/Perseus037/DForkTree)。**KEEP_PREPRINT_EVIDENCED / MATCHED_TREE_BASELINE / GPU_AUTHOR_ONLY**。 |
| 2026 | [D3Tree: Learning to Prune Block-Diffusion Draft Trees for Efficient Verification](https://arxiv.org/abs/2611.11371) | arXiv 2026 (Nov 8 preprint) | 用训练出的轻量 **Node-survival Head** 为验证树剪枝，并让 Batch-wide Node Budget 对齐 Target GEMM Tile；轻载保留宽树、重载按预期收益分配 Verification Capacity。作者在 6 个 VLM Verifiers、17 个 Text/Multimodal Tasks、72 个 Load Cells 中 70 个最快；需要专用 Head/Target Tree Path，**非通用纯 Runtime 开关**。**KEEP_PREPRINT_EVIDENCED / TRAINED_HEAD / MULTIMODAL_SERVING / NOT_REPRODUCED**。 |

#### Sampling law, tree traversal and probability reuse

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Traversal Verification for Speculative Tree Decoding](https://openreview.net/forum?id=8nOMhDFpkU) | NeurIPS 2025 | 把投机树自根向下的逐层验证改为自叶向根遍历，用候选序列到根的联合接受概率保留会被父节点提前否决的子序列，并证明输出分布与目标模型一致。 |
| 2026 | [Training-Free Loosely Speculative Decoding: Accepting Semantically Correct Drafts Beyond Exact Match](https://proceedings.iclr.cc/paper_files/paper/2026/hash/acb94e709f02895fd98b5867f0b184f3-Abstract-Conference.html) | ICLR 2026 | FLy 将精确匹配放宽为熵门控和延迟验证窗口，利用目标模型自纠正行为接纳语义等价 Draft；在 70B/405B 模型上测得端到端加速，但不保证与严格 Speculative Decoding 的输出分布恒等。（APPROXIMATE_QUALITY_CHECKED） |
| 2026 | [Understanding Target Probability Reuse in Speculative Decoding](https://arxiv.org/abs/2610.29210) | arXiv 2026 (preprint; Oct 22 announcement) | 澄清 Target Tree Verification 的概率无法无条件跨轮精确重用；提前 Target Pass 的 First-token Reranking 与 Sampling 更有效，六个 Target 的 Tree 实验并有作者代码；独立 Target Pass 需要与 Draft Overlap 才有延迟收益。（KEEP_STRICT；AUTHOR_CODE；NOT_REPRODUCED） |

#### Parallel paths, cross-round overlap and branch state

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [SpecBranch: Speculative Decoding via Hybrid Drafting and Rollback-Aware Branch Parallelism](https://openreview.net/forum?id=BrnlCSqO6n) | ICLR 2026 | 借鉴处理器分支预测，在单次前向中并行展开多条投机分支对冲拒绝，并以隐式草稿置信度与目标特征复用联合调整草稿长度，相对自回归解码加速 1.8×–4.5×、回滚 token 减少 50%。 |
| 2026 | [Speculative Speculative Decoding](https://proceedings.iclr.cc/paper_files/paper/2026/hash/1b96f01343ff10150e6719eb163e1536-Abstract-Conference.html) | ICLR 2026 | Saguaro 在目标模型验证当前草稿的同时，由草稿模型预测可能的验证结果并预先准备下一批推测，命中即可立即返回，从而并行化推测与验证；较优化推测解码基线平均快 30%，较自回归解码最高 5 倍。 |
| 2026 | [TiDAR: Think in Diffusion, Talk in Autoregression](https://proceedings.mlsys.org/paper_files/paper/2026/hash/1367d856028f65a9555b0274db09e608-Abstract-Conference.html) | MLSys 2026 | 在一次 Forward Pass 中执行 Diffusion Draft 与自回归采样，用结构化 Attention Mask 实现推测式并行生成。 |
| 2026 | [HIPPO: Accelerating Video Large Language Model Inference via Holistic-aware Parallel Speculative Decoding](https://aclanthology.org/2026.emnlp-main.155/) | EMNLP 2026 Main (ACL Anthology) | Video-LM 轻量 Draft 仍消耗大量视觉 Token，且盲目 Pruning 会降低 Target Acceptance：HIPPO 用全局 Attention 与局部视觉语义选择高价值 Token，并将 Draft 与 Target Verification **并行 Overlap**。作者在四种 Video-LM、六 Benchmarks 相对 Vanilla AR 报告最高 **3.51× 推理加速**。**VIDEO_DRAFT_PRUNING / DRAFT_COST_AND_QUALITY_DEPENDENT / NOT_GENERIC_LLM_SPECULATION / NOT_REPRODUCED**；不把丢弃 Draft 视觉 Token 当成 Target 输出逐位变化证据。（KEEP_ADJACENT） |
| 2026 | [Twig: Parallel and Memory-Efficient Tree Speculative Decoding for Hybrid-Attention LLMs](https://arxiv.org/abs/2608.01651) | arXiv 2026 (Aug 3 v1; Nov 5 v2; HPCA 2027 accepted per author notice) | 在含 Recurrent Linear Attention 的 Hybrid LM 中对 Tree 状态递归作 **Factorization**，GPU 并行验证所有节点、只重建 Accepted State，免去每节点完整状态 Snapshot；集成 SGLang 与跨请求验证预算。作者报告 Tree-Verify Kernel 3.4–7.7×、Offline Decode vs AR 最高 4.72×、Online Agent TPOT 改善，**不可把 Kernel 比率当线上加速**。**KEEP_PREPRINT_EVIDENCED / HYBRID_MODEL_ONLY / STATE_RECONSTRUCTION / NOT_REPRODUCED**。 |

### Serving Control & State Management (22)

动态草稿与验证预算、状态提交与驻留、并发和分布式 Serving。

#### Load-aware profitability and SLOs

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [SpecSearch: Towards Hardware-Aware Efficient Speculative Decoding](https://arxiv.org/abs/2611.22296) | arXiv 2026 (preprint) | 结合硬件/Workload Profiling 与 Token Acceptance 预测，在线选择 Draft 方法、Draft 长度及精度，解决 SpecDec 在高并发或短输出时变成负优化的问题；作者跨 RTX5090/H100/L40/MI300X 报告不同校准条件下的吞吐收益。**适配参数选择，不代表新 Draft Model**。（KEEP_PREPRINT_EVIDENCED; REAL_GPU; HARDWARE_AWARE） |
| 2025 | [AdaSpec: Adaptive Speculative Decoding for Fast, SLO-Aware Large Language Model Serving](https://github.com/cerebellumking/AdaSpec) | SoCC 2025 | 在线感知请求负载与设备环境，动态改变 Draft/Verify 策略，在多 SLO 工作负载下控制投机成本。 |
| 2026 | [AdaServe: Accelerating Multi-SLO LLM Serving with SLO-Customized Speculative Decoding](https://dl.acm.org/doi/10.1145/3767295.3769315) | EuroSys 2026 | 按请求 SLO 设计 Speculative Draft/Verify 策略，将加速与服务目标联动。 |
| 2026 | [Beat the long tail: Distribution-Aware Speculative Decoding for RL Training](https://openreview.net/forum?id=kMeqqPBjSl) | MLSys 2026 | 用增量维护的后缀树从近期 rollout 构建非参数草稿器，并按轨迹长度分配投机预算、把更激进的草稿额度给主导 makespan 的长轨迹，使 RL rollout 时间最多下降 50% 且训练曲线不变。 （KEEP_ADJACENT；优化的是 RL Rollout 的模型生成路径及长尾，不是在线用户请求 Serving。） |
| 2026 | [Learning To Draft: Adaptive Speculative Decoding with Reinforcement Learning](https://proceedings.iclr.cc/paper_files/paper/2026/hash/34345e243156da67605d4b63d71c8d98-Abstract-Conference.html) | ICLR 2026 | 通过两个协同 RL Policy 直接优化 Draft/Verify 实际执行时间，而非仅优化 Acceptance Length；多模型解码评估，政策训练成本需计入。 |
| 2026 | [Not-a-Bandit: Provably No-Regret Drafter Selection in Speculative Decoding for LLMs](https://proceedings.iclr.cc/paper_files/paper/2026/hash/20563b8508ba42e1b688d922e926ee26-Abstract-Conference.html) | ICLR 2026 | 利用一次 Target Verification 的反馈估计多个 Draft 模型，并建立有无遗憾保证的在线选择策略；有算法/系统开销和解码实验，适用多 Drafter 场景。 |
| 2026 | [TableTune: Measured, Self-Correcting Draft-Length Tables for Dynamic Speculative Decoding](https://arxiv.org/abs/2610.38968) | arXiv 2026 (preprint; Oct 28) | 直接在 vLLM 原生 Serving Step 上计时 **Batch Size × Draft Length** 组合，建立最大 Throughput Table，再以实际 Accept Count 在线纠偏，替代手填静态推测宽度；作者 H100 五种 Drafter 中四种达到 Best Fixed 的至少 94% Throughput，MoE 固定表可能损失 18% 而校准表最多损失 3%；四 GPU llm-d 高负载对比所测固定宽度最高 +32%。**vLLM_SPECULATION_SCOPED / SOURCE_BASELINE_SPECIFIC / NOT_NO_SPECULATION_SPEEDUP / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [AgentSpec: Speculative Decoding for Batch Inference of LLM Agents](https://aclanthology.org/2026.emnlp-main.585/) | EMNLP 2026 Main (ACL Anthology, October) | Agent 大 Batch 下传统 SD 因 Draft Rejection 和未利用动态 Token Budget 效率下降：**Structure-isolated Drafting** 在语义工作流段内推测，并按 Agent-level Redundancy 自适应分配 Token Budget；作者在 vLLM 上四模型族、五 Agent Workloads 对照现有 SD，报告优于所测基线，但**官方摘要未提供可采信的统一加速数字**。**AGENT_BATCH_WORKLOAD / TARGET_VERIFICATION_SCOPE / AUTHOR_REPORTED / NO_INDEPENDENT_REPRODUCTION**，不是任意 Batched Serving 的通用收益。（KEEP_STRICT） |

#### Architecture-aware draft and verification budgets

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [D-cut: Adaptive Verification Depth Pruning for Batched Speculative Decoding](https://arxiv.org/abs/2607.14647) | arXiv 2026 (preprint) | 跨请求按 Draft Confidence 分配 Verification Budget，以设备和 Parallelism Cost Model 自适应裁剪 Depth；Dense 和 MoE 高并发实测 Speculation 验证开销与吞吐。 |
| 2026 | [ECHO: Elastic Speculative Decoding with Sparse Gating for High-Concurrency Scenarios](https://proceedings.mlr.press/v306/hu26ar.html) | ICML 2026 | 在 SGLang 统一 Batch Super-tree 上使用 Sparse Confidence Gating 动态分配 Draft 深度/宽度及 Verify 计算预算；覆盖 Qwen3-235B 与高并发吞吐对照。 |
| 2026 | [HeteroSpec: Leveraging Contextual Heterogeneity for Efficient Speculative Decoding](https://aclanthology.org/2026.acl-long.589/) | ACL 2026 | 根据候选 Token 的预测 Entropy 分组，动态决定 Speculative Draft 深度及验证预算，减少高置信 Token 的冗余 Verification；作者报告四模型解码加速且保持输出分布。 |
| 2026 | [Speculative Decoding for Mixture-of-Experts Models: Expert Bytes, Kernel Bandwidth and the Best Draft Length](https://arxiv.org/abs/2610.34440) | arXiv 2026 (preprint; Oct 26 announcement) | 建立 MoE 验证步的 Expert Bytes / Effective Bandwidth 模型选择 Draft Length，并实测 llama.cpp CUDA/Metal、MLX-LM Expert 去重：去重并非必优、只在部分 Draft 长度胜出；提出对 DeepSeek-V2-Lite 的最佳 Draft 长度预测。是测量约束的机制分析，非全引擎加速结论。（KEEP_STRICT；REAL_KERNEL_MEASUREMENT；NOT_REPRODUCED） |
| 2026 | [Seeing What Matters, Verifying What Pays: Load-Adaptive Speculative Decoding for Vision-Language Models](https://arxiv.org/abs/2611.01617) | arXiv 2026 | **Uni-LaSpec:** 用上轮 Verifier Query 对 INT8 Visual Keys 排序，训练 Visual-aware Drafter；负载低时 Tree Widen，高并发时依据 Marginal Verification Cost 截断 Draft。作者在 **Qwen3.5/InternVL3.5/Gemma4 六 Verifier、7 Text+10 Multimodal Bench、6 Load Levels/3 GPU Types** 报 Greedy Concurrency1 相对自回归最高 **5.11× Text、3.24× Multimodal**，Bursty Arrival 相对固定 Linear Verification **Mean E2E Latency −47.6%**；**Drafter 必须训练，仍由 Target Verifier 保持采样合同，轻载峰值与并发胜出率不可混算**。**KEEP_PREPRINT_EVIDENCED / TRAINED_DRAFTER / REAL_GPU_AUTHOR_REPORTED / NOT_REPRODUCED**。 |
| 2026 | [ForeSpark: Joint Draft and Verification Budget Scheduling for Parallel Speculative Decoding](https://arxiv.org/abs/2611.13442) | arXiv 2026 (Nov 10 preprint) | **Work-conserving Speculation** 在 Parallel Drafter 运行前预测候选长度的 Acceptance，并对每请求 **联合分配 Draft 与 Verify Budgets**；运行后继续按收益分配验证资源，避免重载下生成未验证 Draft。作者在定制 vLLM、TP8 H100/B200、Qwen3/GLM 的匹配 per-user 速率对照中报告 vs DSpark Throughput 最高 1.77×、SLO 可承载负载最高 1.51×；[官方实现](https://github.com/facebookresearch/ForeSpark)；**不是 910B2 现成支持**。**KEEP_PREPRINT_EVIDENCED / REAL_GPU_E2E / TRAINED_ESTIMATORS / NOT_REPRODUCED**。 |

#### Accepting tokens and reconstructing state

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [DiffSpec: Accelerating Long Sequence Generation with Differential Speculative Decoding](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap547.html) | SC26 | 按位置收益选择草稿 KV 与树结构，在引擎中结合缓存驻留和拓扑感知验证。原论文在 4×H100、最长 128K 上评测；[HUST Ascend 移植](https://github.com/vLLM-HUST/vllm-ascend-hust-diffspec) 有独立的版本与上线边界。 |
| 2025 | [SpecMemo: Speculative Decoding is in Your Pocket](https://arxiv.org/abs/2506.01986) | arXiv 2025 (preprint) | 以细粒度 Token/Mem Allocation 抑制投机失败造成的冗余 KV 显存占用，并扩展分布式 Batched Draft-Verify；作者在 Titan RTX 与八卡 AMD MI250 实测。 |
| 2026 | [HybridSpec: Throughput-Aware Speculative Decoding for Hybrid GDN-MoE Models](https://arxiv.org/abs/2611.04055) | arXiv 2026 (Nov 2 preprint) | Hybrid GDN-MoE Target 的 Verify Length 增加 Recurrent State + MoE Expert 开销；GPU 端选验证长度，借第一次 Router 的实际 Expert 信息修正 Token Budget，再用 Block-parallel GDN Kernel 重建 Accepted State。作者对三个 Hybrid Target 的 **Single-request Greedy** 报 vs DFlash 1.30–1.33×；**不等于 Dense Qwen、通用采样或高并发收益**。**KEEP_PREPRINT_EVIDENCED / HYBRID_MODEL_SPECIFIC / KERNEL_RUNTIME_CO_DESIGN / NOT_REPRODUCED**。 |

#### Critical-path overlap and system optimization

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Mirror Speculative Decoding: Breaking the Serial Barrier in LLM Inference](https://arxiv.org/abs/2510.13161) | arXiv 2025 (preprint) | 在 GPU/NPU 异构并行执行 Draft 早退路径与 Target 后缀，并用多 Token Speculative Streaming 打破串行 Draft 路径；作者用 14B–66B 模型端到端实测。 |
| 2026 | [MineDraft: A Framework for Batch Parallel Speculative Decoding](https://openreview.net/forum?id=mapFG1BrNv) | ICML 2026 | 维持两个请求批次，让一批的草稿生成与另一批的目标验证在时间上重叠以隐藏草稿时延，并实现为 vLLM 插件，报告吞吐最高提升 75%、端到端时延最高降低 39%。 |
| 2026 | [SpecPilot: Autonomous Algorithm Discovery and Systems Optimization for Speculative Decoding](https://arxiv.org/abs/2611.02501) | arXiv 2026 (Nov 2 preprint) | Agent 在冻结的 **SGLang v0.5.20** 优化 W12 Weight Packing、Hybrid Target Tree Verification、Shared-node Budget 与 Prompt Admission；通过 **Token Forcing** 监督正确性。作者在 **H100 / RTX PRO 6000 Blackwell** 对多 Qwen/Gemma Target 测单请求和 Batched Serving；[公开优化后引擎与验证脚本](https://github.com/StargazerX0/SpecPilot) 覆盖六种部署；README 报告相对同引擎 stock 的 1.93–2.52× 加速（greedy，作者结果）。Cost-model-guided 多 agent 搜索、kernel sub-agent、Token Forcing 与跨轮结构化记忆值得作为 engine-level RSI 参考；发布优化产物不等于发布完整搜索 harness，也不证明 Agent 自身递归改进。**AUTHOR_REPORTED / GREEDY / NOT_REPRODUCED**。（KEEP_STRICT） |

#### Heterogeneous and distributed placement

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Dovetail: A CPU/GPU Heterogeneous Speculative Decoding for LLM inference](https://aclanthology.org/2025.emnlp-main.879/) | EMNLP 2025 | 在消费级异构设备上将 Draft 部署 GPU、Target Verification 放于 CPU，设计减小验证通信粒度的无损投机解码；真实设备 13B 推理，旧账本误记 EMNLP 2026。 |
| 2026 | [WISP: Waste- and Interference-Suppressed Distributed Speculative LLM Serving at the Edge via Dynamic Drafting and SLO-Aware Batching](https://doi.org/10.1145/3805653) | PACM/POMACS 2026 (SIGMETRICS) | 把边缘设备纳入推测解码服务，用 speculation controller、验证时延估计与验证批调度抑制无效 drafting 与验证干扰，实测系统容量与 goodput 较中心化服务及 SLED 最高提升 2.1/4.1 与 1.94/3.7 倍。 （真实正式出版版本：PACM/POMACS 2026 10(2), Article 55, DOI 10.1145/3805653；区别于三页 SIGMETRICS 摘要。） |

### Diffusion & Non-AR Generation (17)

非自回归/扩散解码、并行提交和相邻视觉生成执行。

#### Position commit and denoising rounds

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [DAWN: Dependency-Aware Fast Inference for Diffusion LLMs](https://arxiv.org/abs/2602.06953) | NeurIPS 2026 (author-verified; formal proceedings pending) | 在 Dream/LLaDA DLM 逐步 Unmask 时，从 Attention Map 建立 Token 依赖图，结合 **Anchor-Guided Selection + Conflict-Graph Independent-Set Scheduling** 提高可并行提交位置数，解决纯 Confidence 选点的耦合错误；**无需重训**。作者在真实 **H100 80GB** 报告相对基线 1.80–8.06× 生成加速和任务质量近似保持，但不是严格输出等价或高并发 Serving Goodput。公开 [代码与基准脚本](https://github.com/lizhuo-luo/DAWN)，未在 Ascend 复现。（KEEP_STRICT; REAL_GPU_AUTHOR_ONLY; APPROXIMATE_QUALITY_CHECKED; PUBLIC_CODE） |
| 2026 | [AdaBlock-dLLM: Semantic-Aware Diffusion LLM Inference via Adaptive Block Size](https://openreview.net/pdf?id=0Cv9PwL7cI) | ICLR 2026 | 以语义分隔符置信度和 Volatility Band 动态选择半自回归 DLM 的 Block Size；训练免改造，有 Dream/LLaDA 可执行代码，质量-吞吐需要配套审查。 |
| 2026 | [CDLM: Consistency Diffusion Language Models for Faster Sampling](https://proceedings.mlsys.org/paper_files/paper/2026/hash/054de805fcceb78a201f5e9d53c85908-Abstract-Conference.html) | MLSys 2026 | 通过一致性建模降低 Diffusion LM 的 Refinement Steps，并通过 Block Causal Mask 与微调实现可复用 KV；训练-推理协同加速，开源实验代码，非无需重训练的纯 Runtime 系统。（REQUIRES_FINETUNING） |
| 2026 | [DSB: Dynamic Sliding Block Scheduling for Diffusion LLMs](https://proceedings.mlr.press/v306/luo26o.html) | ICML 2026 | 自适应滑动 Block 和配套 KV Cache 提升扩散语言模型的并行生成效率。 |
| 2026 | [Fast-dLLM: Training-free Acceleration of Diffusion LLM by Enabling KV Cache and Parallel Decoding](https://nvlabs.github.io/Fast-dLLM/) | ICLR 2026 | 为双向 Diffusion LLM 设计 Block-wise Approximate KV Cache，并以置信度策略并行提交 Token；提供 LLaDA/Dream 质量与端到端生成性能对照及公开实现，注意非严格等价解码。（APPROXIMATE_QUALITY_CHECKED） |
| 2026 | [Fast-dLLM v2: Efficient Block-Diffusion LLM](https://arxiv.org/abs/2509.26328) | ICLR 2026 (first preprint 2025) | 以 ~1B Token Fine-tuning 把 AR Qwen2.5 模型改造成 Block-Diffusion，Complementary Mask + Block/Sub-block Hierarchical KV Caches 实现并行 Token Decode；[作者代码及权重](https://github.com/NVlabs/Fast-dLLM/tree/main/v2)，对原 Qwen2.5-7B AR Baseline 作者报告吞吐最多 2.54×、跨 MMLU/GPQA/GSM8K/代码任务同等质量约束；**MODEL_CHANGED，不能当作原始 AR 模型无需训练的 Lossless Kernel Speedup**。与已收录 Training-free Fast-dLLM v1 机制不同。（KEEP_STRICT; ICLR2026; PUBLIC_CODE_MODEL; FINETUNING_REQUIRED; NOT_OUTPUT_EQUIVALENT） |

#### Cache validity, sparse compute and peak memory

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [SparseD: Sparse Attention for Diffusion Language Models](https://openreview.net/forum?id=dwbrZtYP04) | ICLR 2026 | 缓存早期去噪步骤的 Sparse Attention Pattern 并跨 Denoising Iteration 复用；Dream/LLaDA + 64K/1024 step 作者报告 **生成最高 1.50× 加速**、近似质量保持，非严格输出等价。公开 [FlexAttention 实现](https://github.com/INV-WZQ/SparseD)，不是现成 vLLM-Ascend AR Serving 优化。（KEEP_STRICT; REAL_GPU_AUTHOR_ONLY; APPROXIMATE_QUALITY_CHECKED; PUBLIC_CODE） |
| 2026 | [DyLLM: Efficient Diffusion LLM Inference via Saliency-based Token Selection and Partial Attention](https://proceedings.mlr.press/v306/lee26i.html) | ICML 2026 | 通过相邻去噪步骤 Attention Context 相似性挑选 Salient Tokens，仅重算这些 Token 的 Attention/FFN，复用其余激活；LLaDA、Dream 的推理吞吐与准确率实测。 |
| 2026 | [Dynamic-dLLM: Dynamic Cache-Budget and Adaptive Parallel Decoding for Training-Free Acceleration of Diffusion LLM](https://openreview.net/forum?id=SdnkB5pGbq) | ICLR 2026 | Dynamic Cache Updating 按层和扩散步骤调整 KV 更新预算，Adaptive Parallel Decoding 基于 Token 分布动态调整提交门槛；在多模型和推理任务中报告时延/精度权衡并有公开代码。 |
| 2026 | [ES-dLLM: Efficient Inference for Diffusion Large Language Models by Early-Skipping](https://proceedings.iclr.cc/paper_files/paper/2026/hash/6fc63067ef32cfda806afbd8328ab27e-Abstract-Conference.html) | ICLR 2026 | 基于相邻去噪步的 Hidden-State 变化和 Token Confidence 决定早期 Layer Token Skipping；H200 实机推理实验兼顾吞吐与质量。 |
| 2026 | [FlashDLM: Accelerating Diffusion Language Model Inference via Efficient KV Caching and Guided Diffusion](https://proceedings.iclr.cc/paper_files/paper/2026/hash/f930c6e1292a1160189a0734f22b465b-Abstract-Conference.html) | ICLR 2026 | 以 FreeCache 复用稳定 Denoising-step KV，Guided Diffusion 采用轻量 AR 模型减少去噪迭代；作者开源端到端实验，但需计入辅助模型运行开销。 |
| 2026 | [WeDLM: Reconciling Diffusion Language Models with Standard Causal Attention for Fast Inference](https://proceedings.mlr.press/v306/liu26av.html) | ICML 2026 | 用 Topological Reordering 将已知 Token 移至物理 Prefix，同时保持逻辑位置和 Causal Mask，使 Diffusion 解码兼容标准 Prefix KV Cache；Streaming Commit 在与 vLLM 同部署条件下比较生成速度。 |
| 2026 | [Mosaic: Unlocking Over 30× Context Length for Diffusion LLMs Inference via Global Memory Planning and Dynamic Peak Taming](https://proceedings.mlr.press/v306/zheng26o.html) | ICML 2026 | Diffusion LM 的瞬时 Logits/FFN Activation 而非 AR-KV 主导 Peak Memory；Mask-only Logits Kernel、Lazy Chunking 和 Global Virtual-Memory Planner 处理多阶段动态峰值。[Author Code](https://github.com/flashserve/Mosaic)；作者报告同硬件 Context Max +15.30–32.34×、E2E latency -2.5% 至 -55.4%，**DIFFUSION_LM_ONLY / AUTHOR_REPORTED / LOSSLESS_WITHIN_TESTED_MODELS / CUDA**；不同于 ATC'26 CPU-GPU Block-Sparse 同名 Mosaic。 |
| 2026 | [Step-dLLM: Adaptive Step-aware Sparse Attention for Efficient Diffusion LLM Inference](https://arxiv.org/abs/2611.01320) | arXiv 2026 | **Denoising Step Anchor Refresh + Head-adaptive Sparse Budget + IO-aware Triton Block Sparse Attention**；适应 Diffusion LM 跨 Step 的局部 Attention 稳定性，不能套用 AR KV Cache。作者摘要报告 **LLaDA1.5/Dream7B-Instruct** 上无需重新训练，LLaDA1.5 **8K/256 Steps/90% Sparsity 相对 Dense FlashAttention 2.78× E2E**；**原 HTML Full Evaluation 当前无法稳定访问，具体 GPU/Variance/全任务 Quality 尚未逐项审计，因此只能是早期候选，不是 Verified Serving Speedup**。**KEEP_PREPRINT_EXPLORE / ABSTRACT_LEVEL_METRIC / NO_INDEPENDENT_REPRO**。 |

#### Alternative generation and sampling contracts

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Self-Speculative Masked Diffusions](https://openreview.net/forum?id=ogMTEtHO6M) | ICLR 2026 | 把掩码扩散模型最后若干层的注意力掩码由非因果改为因果，在单次前向中得到非因子化预测，并通过模型内建的投机采样并行校验草稿，使所需网络前向次数较标准掩码扩散减少约 2×。 |
| 2026 | [Next-Concept Modeling: Fast, Parallel Coarse-to-Fine Text Generation](https://arxiv.org/abs/2610.14162) | arXiv 2026 (preprint; Stanford Hazy; [code](https://github.com/HazyResearch/ncm)) | NCM 使用**新的 Multi-scale Residual VQ-VAE Text Codes + Hierarchical Transformer**，按概念层级并行生成而非对现有 LLM 做 Drop-in Speculation。作者在 **H100、Batch=16、生成 1024 条序列**下报告 LM1B/OpenWebText/XSum 相对所测 Diffusion Baselines 的 **21×/10×/31×** 生成时间改善，并分别给出 PPL/ROUGE 等任务质量；还测 WMT14、Sudoku。已有 [官方模型/代码](https://github.com/HazyResearch/ncm)；**NEW_MODEL_AND_TOKENIZER / NOT_SAME_CHECKPOINT / DLM_BASELINES_ONLY / OFFLINE_GENERATION_NOT_SERVING_GOODPUT / AUTHOR_REPORTED**。仅作为新 Non-AR Execution Contract 的相邻基础研究（KEEP_ADJACENT）。 |
| 2026 | [SpecCTMC: Exact Speculative Simulation of Diffusion Language Model Continuous-Time Markov Chains](https://arxiv.org/abs/2611.08362) | arXiv 2026 (submitted Nov 5) | 对 Masked dLLM 的 Event-driven Continuous-time Markov Chain 用 **Batched Target Proposal + 顺序 Verify/Positive-residual Correction** 加速，同时证明所定义 CTMC 完整 Marked-path Sampling Law 不变；作者在 **LLaDA-8B/Dream-7B、GSM8K/MATH/MBPP/HumanEval/IFEval** 测 NFE、Wall-clock/准确率。**精确性仅相对 DirectCTMC Sampling Law、非保证与 AR/Different dLLM Sampler 等价；Fast-dLLM-v2 组合检查中有不提速的实验**。**MODEL_SAMPLER_SPECIFIC / REAL_GPU / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_STRICT） [Author source snapshot](https://github.com/kasakh/specctmc/tree/c2cff63396b0446dbfefbc0b062461dd23ee2d77)（src/tests/examples；CPU 测试存在但**未执行**，模型/数据须另行准备）. |
