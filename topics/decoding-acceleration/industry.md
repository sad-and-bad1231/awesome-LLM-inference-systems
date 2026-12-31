# 解码加速 · 工业实现

[← 专题入口](../decoding-acceleration.md) · [组织与固定平台](platform.md) · [研究问题与论文](papers/README.md)

目标一次算了 `x a b c`，只交付 `a d`。**下一轮应从 `d` 开始，目标 KV 新增的有效部分却是 `x a`。** 从这里倒查两件事。拒绝后的状态是否正确？为交付这两个 token，草稿和目标各执行了多少工作？

[跟两条请求读源码](#从一次提议追到下一轮输入) · [查图与 attention](#图档和长度读回) · [解释接受率](#what-the-serving-code-actually-controls) · [对读新版](#上游与跨平台资料) · [查缓存](#草稿-kv命中一块究竟承诺了什么) · [跨引擎](#industry-practice--engineering-developments) · [上机复核](platform.md#固定平台实验) · [同题对照](papers/README.md#同题对照)

## Overview & principles

沿 [SAGE 的单轮示例](https://workbench.sage.org.ai/#/topics/speculative-decoding)，`x` 已输出、尚待目标计算。用 `x` 行预测 `a`，用 `a` 行检验 `b`。假如第二位改成 `d`，后续分布已依赖错误前缀，哪怕某个 ID 碰巧相同也要丢弃。以下只看链式、纯 decode，排除停止、抢占、语法过滤与无效槽。

| 目标实际读入 | 判定 | 本轮输出 | 新增有效目标状态 | 下轮待算 |
|---|---|---|---|---|
| `x a b c` | 首位拒绝，改为 `d` | `d` | `x` | `d` |
| `x a b c` | 接受一位，改第二位 | `a d` | `x a` | `d` |
| `x a b c` | 全收，另采 `z` | `a b c z` | `x a b c` | `z` |
| `x a` | 只准入一位且接受，另采 `z` | `a z` | `x a` | `z` |

第二、四行都交付两个 token，前者的目标 query 却多一倍。每请求本轮排入 `S` 个草稿，实际送验 `V` 个，连续接受 `A` 个。**调度器预记 `1+S` 再撤回 `S−A`，设备从 `1+V` 扣去 `V−A`，均应净增 `1+A`。** 这是可读前缀的变化，无需假设被拒槽已物理清零。用纯 AR 重放同一前缀，比对下一步 logits。[树验证](#验证一整窗拒绝后究竟留下了什么)另查节点路径。

<details>
<summary>候选生成、验证、历史状态与负载的原始对照资料</summary>

DFlash 用扩散模型提案，仍由自回归目标验证。独立扩散或其他非自回归生成改变了生成过程，不能直接套用上表。

| 工程问题 | 需要对齐什么 | 入口 |
|---|---|---|
| 候选怎么生成 | 同目标和负载比较检索、原生 MTP、隐状态条件草稿、并行或半自回归块的提议成本和接受前缀。 | [EAGLE-3](https://proceedings.neurips.cc/paper_files/paper/2025/hash/c7b5a35ea98b62512a869c19ea7b03cb-Abstract-Conference.html) · [DFlash](https://openreview.net/forum?id=Oz335dV48X) · [DSpark](https://arxiv.org/abs/2607.05147) |
| 目标验几行 | 链或树、逐请求准入、图填充、后端及实际 query。 | [SpecInfer](https://doi.org/10.1145/3620666.3651335) · [CAST](https://proceedings.iclr.cc/paper_files/paper/2026/hash/7f9923be721e32592466d9a49c6364e1-Abstract-Conference.html) · [vLLM Adaptive Verification](https://docs.vllm.ai/en/latest/features/speculative_decoding/adaptive_verification/) |
| 下轮读何种状态 | 已输出与已算前缀，紧凑工作集、局部窗口或共享目标 KV 加稀疏索引。 | [ReplaySSM](../kernels-compilers/papers/05-communication.md#communication-memory--io-19) · [DiffSpec](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap547.html) · [Windowed-MTP](https://arxiv.org/abs/2607.21535) · [DFly2](https://arxiv.org/abs/2611.34776) |
| 服务何时受益 | 同一流量下，以调优后的纯目标和固定 K 为基准，查饱和前后的延迟、吞吐、正确性与两端工作量。 | [vLLM Dynamic Speculative Decoding](https://docs.vllm.ai/en/latest/features/speculative_decoding/dynamic_speculative_decoding/) · [ForeSpark](https://arxiv.org/abs/2611.13442) · [SpecSearch](https://arxiv.org/abs/2611.22296) |

</details>

## Open-source ecosystem

### 从一次提议追到下一轮输入

以 [vLLM v0.32.0](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L860-L876) 和 [vLLM-Ascend v0.32.0rc1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/release_notes.md#L3-L12) 的 Model Runner V2（MRv2）为准。普通文本，异步调度，先排除流水线和上下文并行。[runner 选择器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L98-L132)优先看 `VLLM_USE_V2_MODEL_RUNNER`。自动选择时 n-gram、独立 `draft_model`、非 eager 的 DFlash2 草稿等退到 V1。保留实际 runner 和提案器类，否则对比 n-gram 与 MTP 时可能同时换了执行器。

**在第 t 步打断点，先找 t−1 留下的候选。** 设甲、乙各排三个，甲候选为 `a b c`，乙的待算末词为 `u`。自适应预算仅够验两位，且都给甲。跟踪原调度步、请求 ID、rank 和 `idx_mapping`，不能把行号当成持久请求槽。

| 顺序与断点 | 两请求样例中应看到什么 |
|---|---|
| ① 草稿 · [NPUModelRunner](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L233-L241) → [init_speculator](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/__init__.py#L29-L105) | 上一步末，`propose` 按槽写入 `req_states.draft_tokens`。普通 MTP 逐步生成，DFlash 一次算块，DSpark 算块后逐位修正选词。先查有效列，再查置信头。 |
| ② 排入 · [Scheduler.schedule](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L860-L876) → [scheduled_spec_decode_tokens](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/output.py#L242-L251) | 按已算长度、当前请求长度、在途占位与新排 token 数裁尾。这里 `S=[3,3]`。[num_spec_tokens_to_schedule](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1485-L1520)决定下一轮深度，[异步占位](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/async_scheduler.py#L25-L50)可先填 `−1`，本轮候选不随新 K 立即缩短。 |
| ③ 选图与排布 · [execute_model](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L706-L756) → [协商图档](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1750-L1815) → [_prepare_inputs_impl](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L952-L985) | 先定总预算和图描述符，再压紧。主机暂排 `[0,2,4]`，[reallocate_drafts](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1013-L1034) 用当前分数重排成 `[0,3,4]`。[combine_sampled_and_draft_tokens](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1068-L1092) 拼出 `x a b / u` 和 `logits_indices`。 |
| ④ 目标验证 · [AscendInputBatch](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1111-L1127) → [目标前向与 ExecuteModelState](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L2006-L2069) | 查真实请求的 `query_start_loc` 与设备 `cu_num_logits` 相邻差。这里两者都是 `[3,1]`，各减一个基础行得 `V=[2,0]`。混入 prefill 时 query 和待采样行数可以不同。图可能另有填充。 |
| ⑤ 验收 · [sample_tokens](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L408-L445) → [sample](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1592-L1653) → [RejectionSampler](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/rejection_sampler.py#L244-L287) | 选行算 logits，按需加语法掩码。**整批**无草稿或无拒绝采样器才走普通 sampler。甲接受 `a`、拒绝 `b`、纠正为 `d`。乙只采一个目标词。`num_sampled=[2,1]`，设备 `num_rejected=[1,0]`。 |
| ⑥ 提交与回滚 · [设备写回](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/input_batch.py#L579-L614) / [update_from_output](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2110-L2148) | 设备按槽更新历史、末 ID 和已算长度。调度器按返回数减基础输出得 `A=[1,0]`，撤回 `[2,3]`，两端均推进 `[2,1]`。甲的 `c` 没验，乙也没丢掉有效前缀。抢占前的过期结果不能再次回滚。 |
| ⑦ 再提案 · [postprocess_sampled → propose](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L2217-L2269) | worker 用目标隐状态、采样数、拒绝数和最新末词生成新草稿，超深列填 `−1`，按需登记置信度。下一步甲从 `d` 起算。调度器与设备异步更新，表中顺序表示数据依赖。 |

**改动一个量试试。** 把预算降至零，核对普通采样是否接管。恢复到 2，只交换两条请求的置信度，核对验证行换了请求、总数不变。若只看批量汇总，两次都可能显示四行。[复算临时边界、图填充和回滚](platform.md#把接受率还原成计数)。

<details>
<summary>MTP、DFlash 和 DSpark 的分派、模型配置与下一轮输入</summary>

| 先读一份可定位的配置 | 追到真正执行的工作 |
|---|---|
| [MTP 示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L200-L215) 用 `method="mtp"`、`num_speculative_tokens=2`、`disable_padded_drafter_batch=false`。DeepSeek-V3.2-Exp-W8A8，TP16、EP、FULL_DECODE_ONLY | [`AscendMTPSpeculator`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/mtp/speculator.py#L17-L29) 接入[插件草稿循环](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/target_dependent_ar/speculator.py#L589-L611)。[首步](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L276-L299)吸收目标状态并生成首个候选，[后续步](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L339-L362)依次推进，可以合图。有些模型在 PCP=1 且支持 [`index_share_for_mtp_iteration`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/mtp/speculator.py#L27-L59) 时，首步自行计算稀疏索引，压紧至各请求末行，后续复用，退出时恢复。检查索引来源和调用次数。 |
| [DFlash 配置](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L265-L286) 需核对 draft checkpoint 架构 | [`init_speculator`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/__init__.py#L29-L105) 先看 DSpark，再在 DFlash 分支按 `DFlash2DraftModel` 分流。[普通 DFlash](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dflash/speculator.py#L282-L317) 对块做一次前向，再取 `num_reqs × K` 个隐状态一并选词。区分[图中预留宽度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dflash/speculator.py#L454-L469)、本步交回列数和目标送验数。 |
| [DSpark 示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L446-L467) 为 Qwen3-8B + `dspark_qwen3_8b_block7`，`method="dspark"`、K=7、`enable_adaptive_verification=true`、V2、FULL_DECODE_ONLY | [`_sample_sequential`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dspark/speculator.py#L156-L200) 的普通分支并行算各位置的基础 logits，从锚点开始逐位加入前一个已选 token 的 Markov 偏置。置信头另给预算器打分。看 trace 时把一次骨干前向、串行选词和置信头分开。只有带该头的权重才能照用这份示例。 |

这些是选代码路径的例子。910B2 对照应先查固定版 A2 发布表和具体模型卡数，例如 DeepSeek-V4.1-Flash W8A8 的 DSpark、Qwen3.8-Flash-Next 的 MTP。MiniMax-M3.1-Flash 在这份表里只列 A3 和 950DT。另有 [MRv1 的 `dynamic_spec_config`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L708-L733)，不能拿它判断 V2 的自适应验证已开启。

**MTP 两步为何宽度不同？** 普通目标依赖型 MTP 的 [首步准备](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L194-L236)保留目标输入跨度，含被拒位置，避免先等主机取得拒绝数。[首步前向后](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L442-L478)按 `last_token_indices` 选每请求末行，再把隐状态压到前部。[下一步](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L306-L329)按每请求一个 query 重新分派，[插件元数据](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/target_dependent_ar/speculator.py#L712-L731)还可能记录填充后的请求数。对照 [MTP2 归档的 72→24 行](platform.md#核对-mtp-每步的真实行数)，版本和测量层次需分开。

**回到开头未裁剪的 `x a b c`。** 假设已算到 `a` 的绝对位置 10，纠正词 `d` 在 11，草稿上限为 3，未接近长度上限。固定版 [DFlash](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/dflash/speculator.py#L218-L228) 与 [DSpark](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/dspark/speculator.py#L246-L259) 都接入插件的输入准备函数。先按 [`ctx_end−num_rejected`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/v2/spec_decode/prepare_dflash_inputs.py#L143-L205) 排除 `b c`，再查[采样下标与预测位置](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/v2/spec_decode/prepare_dflash_inputs.py#L221-L242)。下表中 `_` 表示 mask，行号从 0 开始。

| 草稿配置 | 本请求的草稿 query | 选取的隐状态行 | 预测的绝对位置 |
|---|---|---|---|
| [普通 DFlash](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dflash/speculator.py#L61-L86) | `d _ _ _` | 1、2、3，预测当前位置 | 12、13、14 |
| [DSpark，`sample_from_anchor=true`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dspark/speculator.py#L40-L55) | `d _ _` | 0、1、2，预测下一位置 | 12、13、14 |
| 同一 DSpark 类，checkpoint 配置该项为 false | `d _ _ _` | 1、2、3，预测当前位置 | 12、13、14 |

都能给出 3 个候选。若下一轮全部送验，目标均需 4 行。按行对比时先扣掉[填充的采样映射和空 KV 槽](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/v2/spec_decode/prepare_dflash_inputs.py#L281-L297)，再按预测位置对齐。自适应验证下 [Ascend DSpark](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/dspark/speculator.py#L439-L455) 还可独立协商草稿形状，直接沿用目标的 DP 行数会漏掉这种差异。

若开启插件 LM-head TP，[目标端](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1193-L1250)补齐索引后裁回真实 logits，[DSpark 端](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/dspark/speculator.py#L106-L136)在 `compute_draft_logits` 外对齐通信行数。这两种填充与 attention 图填充分别计。

</details>

<details>
<summary>贪心、随机、缩减词表与合成验收的边界</summary>

**抽样正确性与预算分开判定。** [`draft_sample_method`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/speculative.py#L600-L610) 默认 greedy，草稿分布 `q` 当作单点。若改 probabilistic，要为[温度处理前的草稿 logits](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/speculator.py#L179-L192)预留 `max_num_reqs × K × vocab_size` 个元素。置信头预测的是前缀能走多远，不能拿它替换采样分布。

- 目标为 greedy 时，沿[目标 argmax](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/rejection_sampler_utils.py#L552-L591) 查第一次不匹配。标准随机路径用目标分布 `p` 与实际提议分布 `q` 做[逐位比值检验](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/rejection_sampler_utils.py#L631-L668)，候选 `y` 的接受概率为 `min(1, p(y)/q(y))`。首拒处按[正残差归一化](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/rejection_sampler_utils.py#L835-L886)恢复，单点草稿只需排除被拒词。全收则从目标分布采奖励 token。
- 若 DSpark 使用缩减词表，[greedy 先取 draft ID 再映到目标 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dspark/speculator.py#L116-L135)，随机路径则先把 logits 散回目标词表，[未覆盖列初始化为负无穷](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dspark/speculator.py#L89-L105)。对应词在 `q` 中概率为零，仍可能从恢复分布采到。Qwen3 DSpark 使用草稿 TP=1 时还可配置 [`dspark_draft_topk`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dspark/speculator.py#L201-L235)，Markov 修正只算基础 logits 的前 k 个候选，拒绝采样也要用截断后的实际提议分布。
- [`rejection_sample_method`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/speculative.py#L529-L551) 的 `block` 做联合验证，`synthetic` 按预设概率模拟进度。复测时同时记录两种采样开关。用 synthetic 对齐工作量能研究成本，不能据此比较权重的自然接受率。

</details>

### 图档和长度读回

[固定平台的图回放例子](platform.md#decode-图回放了究竟跑了几行)可按以下顺序逐层检查。把目标验证图、草稿首步图和后续多步图分别记一行。

1. **实际分派。** [`_is_compatible`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L106-L133) 比总行数、请求容量、均匀宽度、最长 query、活跃 LoRA 和微批数。[dispatch](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L518-L548) 按优先级选第一个兼容项，无匹配则按真实尺寸返回 `NONE`。[FULL 直接回放，其他模式调用模型](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L2002-L2046)，后者还可能在内部走分段图。记录最终描述符和回放事件。[任一 prefill 使 max_query_len 置空](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1753-L1763)，会挡住要求长度上界的变长图，仍可能匹配均匀图。
2. **算子拿到什么长度？** 固定插件普通 GQA 的 [`forward_impl`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1286-L1307) 仅在 DecodeOnly、无滑窗且满足 PA 条件时走 Paged Attention。[`using_paged_attention`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L288-L306) 看到投机配置就返回 False，运行时 K=0 也可能已改走 FIA。这里的 [TND 限制](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L273-L282) 检查 `1+配置上限 K≤16`，不因实际只验一位而放宽。检查 [取 `query_start_loc_cpu` 的后续元素](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L340-L371)、[FIA 参数提供器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L519-L550)、[捕获时是否有 sinks](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L920-L933)和[普通 FIA 调用](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L726-L740)。例如 `[0,3,4,6]` 在该参数中是累积终点 `[3,4,6]`，逐请求 KV 长度另传。可更新 ACLGraph 还要看 [`resolve_tasks → run_fullgraph → graph.update`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/aclgraph_utils.py#L192-L199) 及更新流依赖。
3. **等的是哪次读回？** 固定版由[目标层判断 `use_fia`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L597-L605)，在自适应分配后[读回 query 边界](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1013-L1034)。主线 [`_sync_adaptive_fia_query_start_loc`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1899-L1936) 仅在部分准入时读。用记录 `.cpu()` 次数的替身，6 个已排候选准入 0、2、6 个，分别调用 0、1、0 次。部分准入时设备给出 `[0,3,4]`，同请求数填到 6 行得 `[0,3,4,6]`。这是分支检查。还要单列[本步 `seq_lens` 读回](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1321-L1326)与[采样后异步复制已算长度、下一步等事件](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1750-L1789)，不能据零次 query 读回断言本步没有同步。

**查一次没有收益的裁剪。** 两请求从全验八行减到四行，若命中的图仍为八行，先看实际 FIA 参数、logits 行数与新增的长度等待。即使图不变，变长算子仍可能少做工作。若档位也缩小，另量目标前向、草稿和等待各省多少。[混合步 4095 与 4096 行的分派](platform.md#图档与负载工具)又是另一项判断。

<details>
<summary>上游图覆盖 · H20 多步草稿图、A3 的 FA3、A5 的 CANN 后端</summary>

主线[动态 AR 草稿多步图](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/autoregressive/cudagraph_utils.py#L37-L93)只捕获可达的 `(描述符, K)`，同一填充档可以需要多个 K。[单测](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/cudagraph/test_cudagraph_manager.py#L1573-L1623)中，2 请求和 3 请求都用 4 行图，分别需要 K=4 和 2，未捕获的 K=3 返回 NONE。K≤1 不进多步循环。[#74881](https://github.com/vllm-project/vllm/pull/74881) 在单 H20、Qwen2.5-0.5B-Instruct 同时作目标和独立草稿、BF16、MRv2 FULL_DECODE_ONLY 下，评审前预热缓存后各起三次进程，捕获期间显存消耗 258→126 MiB。评审后各一次，图数 42→12，86 条请求各 24 个输出 ID 一致。显存差值只覆盖这段捕获，不能据此推算稳态吞吐。

**同为昇腾，两个不同的草稿后端。** A5 的 [CANN FlashAttn 选择器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/backend_selector.py#L71-L116) 查设备能力、架构、加载标签、Q 及 KV 类型等。[`flash_attn_metadata`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/fa_v1.py#L93-L138) 用带首个 0 的 `cu_seqlens_q` 和单独的 `seqused_kv` 生成调度计划，回放时复用捕获地址，按当前批量取视图。[`flash_attn`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/fa_v1.py#L240-L265) 要拿到同一组长度、掩码与布局。别把上面的 FIA 累积终点直接抄给它。

另看 [A3 的 DFlash FA3 分派](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/backend_selector.py#L253-L262) 和[公共约束](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/backend_selector.py#L159-L179)。[选择测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_minimax_fa3.py#L979-L1015)中 A2、DFlash2 或缺包均不命中这个分支。即使目标侧用 INT8 KV，非量化草稿层仍可单独命中，沿 [`update_draft_decode_metadata`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/flash_attention_v3.py#L370-L386) 查图内原位更新。

[Ascend #27476](https://github.com/vllm-project/vllm-ascend/pull/27476) 早期对照在 A3 单机 P、D 各八卡，各 DP2×TP4+EP，Qwen3.5-397B-A17B W4A8C8 目标保持 QFA，BF16 DFlash5 草稿从 FIA 切到 FA3。Core `07cf640ad`、CANN 9.3.0.P250、FA3 0.6.0.post2，D 端 FULL_DECODE_ONLY。每次 64 条、并发 16、输入 4,096（共享 4,032）、输出 2,048、T=0.6、top-p=0.95、忽略 EOS。先 FIA 后 FA3，各连续两次，稳态平均接受长度 5.279→5.277，端到端输出 1,511.29→1,586.36 tok/s。两边都带本地 DFlash 与 KV 集成改动，切换还包含 FIA 页号转换。可据此定位草稿侧开销，不能单独归功于某一个核。

</details>

### What the serving code actually controls

**先看客户端。** 单请求、稳定纯 decode 下，若每轮交付由 2 增至 3、无重叠的轮耗时由 10 增至 18 ms，摊到每个输出反而从 5 增至 6 ms。这个算例不含排队与首词。[固定版 bench serve](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L605-L632) 对每条成功且输出 `N>1` 的请求算 `TPOT=(完成耗时−TTFT)/(N−1)`，输出仅一个 token 的请求不进 TPOT 分布，判 goodput 时按 0 处理。[输出吞吐](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L742-L754)用同窗成功输出总数除墙钟。并发下各请求时间重叠，不能取平均 TPOT 的倒数当系统吞吐。

**再看引擎。** [vLLM acceptance metrics](https://docs.vllm.ai/en/latest/features/speculative_decoding/acceptance_metrics/) 将提议、实际验证和接受前缀分开。记请求上的投机轮数为 R、计入的草稿数为 D。上述甲乙若只跑这一步，`R=2，D=6，V=2，A=1`，平均接受长度 `1+A/R=1.5`，含纠正或奖励的一位。`A/D=1/6` 衡量提议利用，`A/V=1/2` 衡量送验后接受。若 runner 未上报，[有的调度器](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/core/sched/scheduler.py#L2691-L2704)会把 D 和 V 都回填成排入量。二者相等不能证明全验。

**同一位置的三个分母。** 100 个请求轮次中 60 轮提出第 3 位，20 轮送验，12 轮接受。固定版日志报 12/100，[12 月 29 日的 vLLM 主线](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/v1/metrics/spec_decode.py#L137-L148) 报 12/60。[尚未合入的 #78603](https://github.com/vllm-project/vllm/pull/78603) 在送验少于提议时拟[另报 12/20](https://github.com/vllm-project/vllm/blob/1d78cae731bd65875bdb062ea59e16994449c892/vllm/v1/metrics/spec_decode.py#L146-L163)。后者偏向预算选中的候选。跨版本先看生产计数的服务，再看读取指标的客户端。

| Core 版本 | 第 3 位周期日志 | 计数产生的位置 |
|---|---|---|
| [v0.32.0](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L106-L118) | 12/100 = 0.120 | [请求明细](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/speculative_decoding/acceptance_metrics.md#L62-L80)只有 `per_step_drafted` 和 `per_step_accepted`。调度器扣掉语法无效项，候选数仍可能包含未准入的槽，明细中不能还原 V。 |
| [v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/spec_decode/metrics.py#L130-L134) | 12/100 = 0.120 | [runner](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/worker/gpu/model_runner.py#L2558-L2573)在覆盖旧草稿前数非 `−1` 列，送验取它与 `diff(cu_num_logits)−基础采样数` 的较小值。[请求明细](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/speculative_decoding/acceptance_metrics.md#L65-L80)加入 `per_step_verified`，提出数包含语法淘汰项。[逐位送验计数器](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/spec_decode/metrics.py#L282-L301)已能作分母。 |
| [主线 `051b29b`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/metrics/spec_decode.py#L143-L160)、[`7aa615d`](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/metrics/spec_decode.py#L143-L160) | 12/60 = 0.200 | [`_get_num_drafted_and_verified`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/model_runner.py#L2644-L2671) 优先消费模型状态专用计数，通用分支再看有效 ID、实际草稿上限和已接受数。[调度器缺数时仍回填排入量](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L2844-L2876)，回滚也仍按排入量。查第 3 位用 `position="2"`。 |

**旧客户端连新版服务，接受率可能减半。** 合成 `/metrics` 中总草稿 260，另有[三条逐位置草稿计数](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/metrics/spec_decode.py#L319-L340) 100、100、60。CPU 调用 [v0.32](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L221-L245)、[v0.35](https://github.com/vllm-project/vllm/blob/v0.35.0/vllm/benchmarks/serve.py#L256-L282) 和 [v0.36](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/benchmarks/serve.py#L256-L282) 的解析函数，三者按子串匹配，把两类行都加进 D，得到 520。[主线解析器](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/benchmarks/serve.py#L290-L326)先分离逐位置项，得到 260。接受 36 个时为 **6.92% 对 13.85%**。匹配各自发布版服务时，旧端点没有那三条额外的草稿计数。反过来，新客户端缺逐位 D 时[该位报 NaN](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/benchmarks/serve.py#L1263-L1293)。先精确匹配 `vllm:spec_decode_num_draft_tokens_total` 的增量，再归因到模型。

<details>
<summary>CPU 复算 · 100 轮、三类分母、跨版本客户端的校验步骤</summary>

**将这 100 轮交给日志器。** 每轮都提出且送验前两位。前 60 轮另提第 3 位，前 20 轮送验第 3 位。前 12 轮全收，其他轮均在首位拒绝。按位置汇总，提出 `D=[100,100,60]`，送验 `V=[100,100,20]`，接受 `A=[12,12,12]`。各版 `SpecDecodingStats` 与 `SpecDecodingLogging` 的 CPU 函数检查均得平均接受长度 `1 + 36/100 = 1.36`。全局草稿接受率为 `36/260`，实际送验中被接受的比例为 `36/220`。各自先累加分子和分母，别平均三个位次的百分比。

以下在可信的 [Core 主线 `051b29b`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/metrics/spec_decode.py#L28-L181) 源码根目录执行，只取出统计类，不加载模型。换到[固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L17-L137)或 [v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/spec_decode/metrics.py#L18-L155) 时，`sed` 的文件都改为 `vllm/v1/spec_decode/metrics.py`，范围分别改成 `17,137p` 和 `18,155p`。行号只适用于链接中的提交。打印的每秒计数取决于本地调用间隔，不作性能数据。

```bash
{
  cat <<'PY'
from dataclasses import dataclass, field
import logging
import time
import numpy as np
logger = logging.getLogger('spec')
PY
  sed -n '28,181p' vllm/v1/metrics/spec_decode.py
  cat <<'PY'
s = SpecDecodingStats.new(3)
for i in range(100):
    d = 3 if i < 60 else 2
    v = 3 if i < 20 else 2
    a = 3 if i < 12 else 0
    if hasattr(s, "observe_draft"):
        s.observe_draft(d, a)
    else:
        s.observe_draft_stats_per_req(d, a, v)
log = SpecDecodingLogging()
log.observe(s)
log.log(lambda fmt, *args: print(fmt % args))
PY
} | python3 -B -
```

同一脚本在 `7aa615d` 用相同区间，在 #78603 的 `1d78cae` 用 `18,186p`，后者额外得到 0.600。另用以下文本作为取差后的合成输入。对旧版 `fetch_spec_decode_metrics` 以返回 200 的本地响应替身提供文本，对新版直接调用 `parse_spec_decode_metrics(text)`，各跑一次含与不含最后三行的版本。只验证解析，不连接服务。

```text
vllm:spec_decode_num_drafts_total 100
vllm:spec_decode_num_draft_tokens_total 260
vllm:spec_decode_num_accepted_tokens_total 36
vllm:spec_decode_num_verified_tokens_total 220
vllm:spec_decode_num_accepted_tokens_per_pos_total{position="0"} 12
vllm:spec_decode_num_accepted_tokens_per_pos_total{position="1"} 12
vllm:spec_decode_num_accepted_tokens_per_pos_total{position="2"} 12
vllm:spec_decode_num_draft_tokens_per_pos_total{position="0"} 100
vllm:spec_decode_num_draft_tokens_per_pos_total{position="1"} 100
vllm:spec_decode_num_draft_tokens_per_pos_total{position="2"} 60
```

[v0.36 客户端](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/benchmarks/serve.py#L1201-L1245)已经读 V，总轮数仍是逐位置分母。旧口径的逐位置比例之和应为 `A/R`。新口径用 `Σ(逐位比例 × Dᵢ) / R` 还原，未提出的位置跳过。跨引擎比较还要分清[拒绝次数、实际提交与槽位回退](../../organizations/global-engineering.md#投机解码计数)。

</details>

<details>
<summary>逐请求记录、位置计数器和时间窗 · SGLang 的两种平均</summary>

**实际采集。** [主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/features/speculative_decoding/acceptance_metrics.md#L13-L38)启动参数 `--per-request-spec-decode-metrics detailed`，用 `n=1`，流式请求打开 `stream_options.include_usage=true`，在[最后的 usage chunk](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/features/speculative_decoding/acceptance_metrics.md#L68-L91)取 `metrics.speculative_decoding`。零验证轮次、停止和请求取消要单列。逐请求、逐调度步拼回下表，再聚合到相同时间窗。

| 想回答的问题 | 最少保留的字段与操作 |
|---|---|
| 工作有没有减少 | 步号、请求 ID、请求槽及代次、rank、真实 prefill 行、`S/D/V/A`、目标和草稿各自的图档与实际 replay、attention 后端。查 `S−V` 时区分空占位、语法淘汰和预算裁剪。 |
| 省在何处 | 单独采一段诊断 trace。标记目标前向、logits 通信、拒绝采样、状态提交、草稿首步和循环、D2H 及事件等待。固定 `A` 比成本，固定图档比 `V`，只累加关键路径上未重叠部分。 |
| 线上是否值得 | 另跑无采集对照。用同一时间窗中的最终输出 ID 数除墙钟时间，同时报首 token 延迟、客户端非空 chunk 间隔、满足时延目标的完成请求数。若单轮时间涨幅超过平均有效推进的涨幅，单请求 decode 就可能变慢。 |
| 接受率为什么变了 | 在同一模型、版本和流量组上按[位置计数器](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/metrics/spec_decode.py#L324-L339)取[同窗增量](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/metrics/spec_decode.py#L368-L395)，逐位算 `Aᵢ/Dᵢ`、`Aᵢ/Vᵢ`、`Vᵢ/Dᵢ`。前者等于后两者相乘，零分母留空。查草稿质量时回放同一批前缀、关掉裁剪，避免把预算偏好当成模型能力。 |

[SGLang #58374](https://github.com/sgl-project/sglang/pull/58374) 合入的 [adaptive benchmark](https://github.com/sgl-project/sglang/blob/4f72fe1cb4bb90901efab60d61f0c83cf0f775b4/benchmark/bench_adaptive_speculative.py#L119-L126) 中，只对有验证步的请求计算 `Σ completion_tokens / Σ spec_verify_ct`，零验证请求仍计入吞吐和时延。[DSpine #67094 的 GSM8K 结果](https://github.com/vllm-project/vllm/pull/67094)也说明分母的重要性。单 H100 80 GB、Qwen3.8-27B BF16、FA3、K=15、并发 8、T=0，开启思考且关闭前缀缓存，1,319 条回答的接受长度逐条平均为 6.93，合并轮次后为 5.90。该表使用草稿 `5f54174`，启动示例已换成 `260a6c2`。

</details>

#### 从哪条时间线看真实请求

**固定版的开发环境采集路线。** 仅对本地诊断实例，在现有启动参数上加 `--profiler-config.profiler=torch --profiler-config.torch_profiler_dir=/tmp/spec-trace`。预热后用不带请求体的 [`POST /start_profile` 和 `POST /stop_profile`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/profile/api_router.py#L35-L66) 包住一个短对照窗口。前述配置决定路由是否挂载。[Core 对非空的迭代数覆盖项检查 worker 签名](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/executor/abstract.py#L285-L308)，[固定 Ascend worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1360-L1388)接收启停和名称前缀，首次按 rank 命名，重新开始沿用首次名称。需要分开各轮时另选输出目录。

[TorchNPUProfilerWrapper](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L62-L76) 同采 CPU 与 NPU。先按 rank 找目标回放、草稿提案和长度传输，再与同一步的请求映射对齐。若单独采调度进程，可在进程启动前启用 [`VLLM_CUSTOM_SCOPES_FOR_PROFILING=1`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/envs.py#L2024-L2026)，让[作用域标记](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/utils.py#L784-L799)走 `record_function`，查 [`schedule: allocate_slots`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L775-L781) 和 [`schedule: update_after_schedule`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1551-L1556)。[EngineCore 的启停请求转给执行器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L842-L855)，不能假定 worker 文件已有调度进程的 CPU 区间。[上机步骤](platform.md#只变并发再单独采-trace)将诊断和无采集计时分开。此处未采集设备 trace。

<details>
<summary>校准成本表与线上时间线的区别</summary>

**启动时的校准。** 固定版[图捕获后](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1103-L1114)用 `_dummy_run` 填表，[目标事件与草稿事件](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L924-L965)记录在 [`StepTimingCollector.collect`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/async_utils.py#L48-L110) 的作用域内，退出时统一等最后一个事件。不能把成本表中的两项相加当线上单步时延。插件 CI 对应的 Core [又记录了样本的 KV 长度](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/async_utils.py#L101-L112)，[仅用目标 FULL 图样本拟合草稿曲线](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L491-L508)，避免 eager 主机下发造成的空隙抬高估计。可从 [`DSpark cost tables`](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L529-L539) 同时找出按 KV token 计的成本系数。

**为什么部分校准样本被丢掉？** Ascend 主线针对 DeepSeek-V4.1 的 [`C2Calibration`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/models/deepseek_v41/calibration.py#L20-L61) 把共享池末尾若干非零页留给状态环写入，其他模拟 KV 读取避开这些页。所有 rank 都[先跑校准步再筛实际请求数](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L823-L842)，只保留 `0 < num_reqs < num_blocks` 的样本。看到拟合曲线缺某档时，先核对有效样本和可写页数。

</details>

### 上游与跨平台资料

**按 2026-12-31 UTC 的源码快照对照。** 复查时从 [Core `051b29b`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/model_runner.py#L2644-L2671) 前进到 [`7aa615d`](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/worker/gpu/model_runner.py#L2644-L2671)，另查 [Ascend `51133d9`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1251-L1287)。插件[主线 CI 选版](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/scripts/resolve_vllm_refs.py#L72-L89)优先读 [`49130c5`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit#L1)，另有 [`v0.36.0`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit#L1) 标签。以下两列用于定位各仓代码，未作为一组发行版联合运行。试装看[配套矩阵](platform.md#可成对试装的-v035)。

| 同一步 | Core `7aa615d` | Ascend `51133d9` |
|---|---|---|
| 候选与执行器 | [裁旧候选](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/core/sched/scheduler.py#L1118-L1136) → [定新 K](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/core/sched/scheduler.py#L1997-L2013) → [占位](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/core/sched/async_scheduler.py#L21-L51)。异步日志里仍有两个深度。 | [先看是否重建提案器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L307-L324)。[类映射和编译模式](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/spec_decode/__init__.py#L81-L92)允许复用时可能根本不进工厂。重建时 DFlash2 先查树配置，[未知普通类报错](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/spec_decode/__init__.py#L108-L151)，自定义方法另走自己的入口。 |
| 目标与采样 | [选图后再补预算](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/worker/gpu/model_runner.py#L2038-L2079) → [目标执行](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/worker/gpu/model_runner.py#L2310-L2362) → [验收](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/worker/gpu/model_runner.py#L1877-L1899)。无本地请求的分片也可能参与 gather。 | [use_upstream_inputs](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1414-L1436) 为真则沿父类准备输入，否则查插件重排与 FIA。[采样包装](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1451-L1505)分流 LM head TP，有树时另提交节点。 |
| 回写与下一轮 | [先读本轮 D/V](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/worker/gpu/model_runner.py#L2519-L2533) → [更新历史、生成、屏蔽并写回](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/worker/gpu/model_runner.py#L2573-L2629)。[调度器](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/core/sched/scheduler.py#L2843-L2876)仍按 S 回滚。 | [force_draft](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L900-L906) 可让空闲副本也参加集合通信。另查 [PA 门槛](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/utils.py#L431-L444)，即使本步 K 为零，存在投机配置仍排除这一路 PA。 |

<details>
<summary>发布版、开发快照与训练资料的适用范围</summary>

[vLLM 2026 年鉴](https://yearbook.vllm.ai/)可按月定位功能，能否启用还要查发布标签中的实际分派。[vLLM v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0) 于 12 月 25 日发布，[vLLM-Ascend v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc1) 配套的是 Core v0.35.0。实验仍以上方固定组合为准。

12 月 30 日的 [Ascend v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2) 仍配 Core v0.35.0，[发布表](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/user_guide/release_notes.md#L3-L24)要求区分 CANN 基础镜像 `9.3.0_20261222201300` 和 ops-transformer `9.3.0` 的 `20261217` 构建。rc2 对 DFlash2 仍走[普通映射](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/worker/v2/spec_decode/__init__.py#L49-L56)，插件主线才在[按类名分派前检查树配置](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/spec_decode/__init__.py#L103-L125)。

[vLLM](https://docs.vllm.ai/en/latest/features/speculative_decoding/) · [vLLM-Ascend](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/speculative_decoding.html) · [SGLang](https://docs.sglang.io/docs/advanced_features/speculative_decoding) · [TensorRT-LLM](https://nvidia.github.io/TensorRT-LLM/advanced/speculative-decoding.html) · [DeepInfer](https://github.com/deepseek-ai/DeepInfer) · [DeepSpec](https://github.com/deepseek-ai/DeepSpec) (DSpark, DFlash and EAGLE-3 training/evaluation; not a serving runtime). For the four-part systems treatment and community changes, see the [SAGE topic](https://workbench.sage.org.ai/#/topics/speculative-decoding).

</details>

**到底缩短了哪一步？** 按批选 K、提前结束提案、缩短送验、接受后截停，分别改动不同的工作。

<details>
<summary>按批切 K、草稿提前退出、目标准入与 DP 空闲副本</summary>

| 控制点 | 可读的判定与反例 |
|---|---|
| 按批定 K | [固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L1039-L1075) DP>1 清除动态表，MRv1 保留表时把 FULL 改为 PIECEWISE。MRv2 查表用排入的请求数，不能用图填充后的数量。对照[固定平台 64→65 请求](platform.md#分开改变提案深度和验证预算)。 |
| 草稿提前停 | Core 主线的 [`draft_early_exit`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/speculative.py#L669-L675) 针对自回归草稿。估算下一位置的前缀存活率，只把超过当前预算入选门槛的部分算作[边际收益](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/draft_early_exit.py#L263-L317)，全批相加不足成本阈值即停。[配置](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/speculative.py#L1669-L1699)要求自适应验证、K≥2，排斥动态表、DP>1、PCP>1。还须满足[原位更新、融合 FULL 草稿图和接受率估计器](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/draft_early_exit.py#L76-L91)。这是 CUDA 图 WHILE 路径，不能由此推定 ACLGraph 支持。 |
| 目标准入 | 固定版 [`_validate_adaptive_verification`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L3001-L3028) 拒绝 LoRA、没有 FULL 图和 PP>1，[目标后端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L465-L502)还得支持设备侧变长及对应上界的图回放。候选已生成，准入只决定目标侧检查多少。 |
| 接受和交付 | 首拒截断连续前缀，正常纯 decode 多产生一个纠正或奖励 token。固定版[先统计](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2110-L2148)再按[停止条件](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2493-L2510)截断。保留原返回 ID 数、截断后 ID 数和客户端有效输出时间戳。 |

**升级后再核对 K=0。** [Core v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/config/vllm.py#L1270-L1290) 与[主线快照](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/config/vllm.py#L1284-L1304)放开了非 MoE 的 DP 按批切档。v0.36.0 在 K=0 时，目标依赖型 AR 草稿[未回放 FULL 首步图的分支](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L228-L252)可以[只更新 KV、跳过采样](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L358-L372)。[DFlash](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/worker/gpu/spec_decode/dflash/speculator.py#L671-L678) 保留上下文 KV 写入，跳过 query 前向。从 [Ascend v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/user_guide/release_notes.md#L3-L15) 升级前，复查插件对首步图和 KV 写入的处理。

还有两种使 K 看起来为零的情况。主线 [`_drafts_unused`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L558-L600) 在非末段 prefill 或确定本步已达到 `max_tokens` 时可以预知下一轮用不到草稿。走 [DP 协商](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/dp_utils.py#L76-L107)时要求各 rank 全部同意，再由 [Core runner](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/model_runner.py#L2380-L2404) 把新 K 设为零。若 [MoE 草稿需要跨 DP 的 EP 集合通信](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/utils.py#L1755-L1766)，插件在满足[固定 DSpark 等跳过元数据协商的条件](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L167-L177)时，反而会置 [`force_draft`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L900-L905)，[即使本地结果会被屏蔽也执行提案](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/spec_decode/dspark/speculator.py#L362-L368)。抓空闲 rank 的调用序列，核对 [Ascend #28817](https://github.com/vllm-project/vllm-ascend/pull/28817) 里正常 dummy 与 profile 的区别。

</details>

#### 预算为什么会在回放前改变

先定全批预计送验总数，再按当前置信度分给请求。新版 Core 还可在 DP 图档对齐后补位。**同一批两请求、六个草稿槽，预算从 2 补到 6 时，设备会验满八行。** 即使没有补位，只看总数也不知道是哪条请求拿到预算。

<details>
<summary>从成本表到每请求实际行数 · 含 CPU 复算、DP 补位条件及 DEBUG 日志</summary>

**主机估总量。** [固定版 `get_num_tokens`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L309-L347) 对滞后置信度按位置连乘，把可用前缀分数降序排好。对每个候选预算 `b`，分子是能采样的基础请求数加最高 `b` 个分数之和，分母为草稿成本加目标成本。选预期每毫秒推进量最大的 `b`。数基础请求时需排除还没填完的 prompt。

[插件 CI 所用 Core](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L605-L656) 和 [Core 主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L605-L656) 的这段计算相同，额外加上 `kv_cost_ms_per_token × Σ(已算长度 + 本步非草稿行)`。[两种上下文长度](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L458-L489)帮助把读取历史的成本和增加 query 的成本分开。[`fit_verify_cost_model`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L171-L203) 在目标行数相同的组内估斜率，跨组取中位数并截到非负，缺少可比较的组时置零。

**一个可复算的反例。** 纯 decode 单请求，K=1，置信度 0.5。给草稿 1 ms，目标一行、两行的基础成本分别给 1、2.5 ms，每个 KV token 给 0.01 ms。合成输入下，用上述函数和单 rank 广播替身做 CPU 检查得到下表。KV 项对两个预算是同一个加数，放在分母里却能改变最优点。

| 本步计入的 KV 长度 | 不验草稿的预期 token/ms | 验一位的预期 token/ms | 最优预算 |
|---|---|---|---|
| 50 | 1 / 2.5 = 0.400 | 1.5 / 4 = 0.375 | 0 |
| 200 | 1 / 4 = 0.250 | 1.5 / 5.5 ≈ 0.273 | 1 |

**图档可补位，设备再分配。** [DP 对齐后](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/model_runner.py#L2062-L2078)，[`refill_draft_budget`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L659-L688) 只在兼容的变长 FULL decode 档有空位时补入已排候选。上限取排入量、剩余 logits 容量、剩余图行数的最小值。两请求各有 1 个基础行和 3 个候选，初始预算 2，图容量 8、最大 query 长度 4、logits 上限 8。CPU 调用同一方法，有 DP 同步状态时得到 8 行，无同步时仍是 4 行。此时 [`compact_batch`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L690-L729) 的主机均分只是临时布局。部分准入下，[设备按当前前缀存活率选行并在 TP 内广播每请求容量](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L745-L777)。总行数相等仍可能把另一条请求的 KV 当成自己的。

**读日志时少了一项。** Ascend 主线 DEBUG 的 [`Adaptive verification costs`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1870-L1896) 直接索引 `verify_cost` 表，没把 Core 单列的 KV 项加回去。复算时另存请求槽对应的历史长度，并确认有没有发生补位。再对齐 [`Adaptive verification budget`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1251-L1287) 里的 `scheduled_drafts`、`admitted_drafts`、`padded_tokens`、`graph_mode`。前两者是草稿数，第三个包括基础行和填充行。这两条日志都不能替代本轮实际接受数和设备时间。

</details>

<details>
<summary>实现与负载证据 · DSpine、按批切档、两张 GB10 上代码与聊天吞吐反向变化、Ascend 与 LightSpec</summary>

| 实现 | 源码和测试入口 | 选择条件与边界 |
|---|---|---|
| vLLM / DSpine | [v0.35.0 recipe](https://github.com/vllm-project/vllm/blob/v0.35.0/docs/features/speculative_decoding/README.md#L45-L61) · [candidate scoring](https://github.com/vllm-project/vllm/blob/v0.35.0/vllm/v1/worker/gpu/spec_decode/dspine/speculator.py#L11-L38) | b16 用 `method="dflash"`、K=15。模型元数据选 DSpine，按注入前的状态为锚点和相邻候选之间的转移打分，复用 DFlash2 采样。记录权重修订。 |
| vLLM 按批定 K | [Dynamic Speculative Decoding](https://docs.vllm.ai/en/latest/features/speculative_decoding/dynamic_speculative_decoding/#limitations) · [v0.36.0 lookup](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/spec_decode/dynamic/utils.py#L100-L125) · [DP guard](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/vllm.py#L1270-L1290) | 每批一个 K。上限 3，区间 `[1,16,3]` 与 `[32,128,2]` 之间的 17 沿用 3。显式 0 请求不提议，仍查首步和 KV 写入。MoE DP 回到固定 K，稠密副本可各自选档。 |
| vLLM 自适应验证 | [Host budget using delayed confidences and cost profiles](https://github.com/vllm-project/vllm/blob/e0a4fb81bee6a1a225607fe989cfba6f6e5df06c/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L411-L477) · [device slot assignment](https://github.com/vllm-project/vllm/blob/e0a4fb81bee6a1a225607fe989cfba6f6e5df06c/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L130-L149) · [MRv2 can fill unused rows](https://github.com/vllm-project/vllm/blob/e0a4fb81bee6a1a225607fe989cfba6f6e5df06c/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L481-L510) · [synchronizes per-request counts across TP](https://github.com/vllm-project/vllm/blob/e0a4fb81bee6a1a225607fe989cfba6f6e5df06c/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L574-L605) | [#72500](https://github.com/vllm-project/vllm/pull/72500) 合入版含 SM120 后端与索引器改动。双 GB10、TP2、DFlash2 K7，每轮验证 7.00→4.96，接受 2.45→2.24。C8 输出吞吐，代码 **101.2→94.0**、聊天 **66.8→71.3** tok/s。各单次，少验不能预测收益方向。 |
| vLLM-Ascend | [Adaptive verification](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/speculative_decoding.html#adaptive-verification) · [MRv2 budget diagnostic](https://github.com/vllm-project/vllm-ascend/blob/cf81dfd2835aa865df7797474e7e7b6b799cf8f7/vllm_ascend/worker/v2/model_runner.py#L1838-L1868) · [GDN checkpoint metadata #24605](https://github.com/vllm-project/vllm-ascend/pull/24605) | 要求 FULL decode ACLGraph，排除 eager、纯 PIECEWISE、PP、PCP、DCP 和 LoRA。混合 GDN 还需沿用上轮有步幅的 checkpoint 布局，不能用本轮短窗宽度代替。 |
| LightLLM / [LightSpec](papers/04-serving-1.md#怎样按负载选择开关和验证槽数) | [选择器](https://github.com/ModelTC/LightLLM/blob/c3c694a1cfb9138e482938776e5ec13e130215af/lightllm/server/router/model_infer/mtp_speculative/engine.py#L138-L143) · [预算上限](https://github.com/ModelTC/LightLLM/blob/c3c694a1cfb9138e482938776e5ec13e130215af/lightllm/server/router/model_infer/mtp_speculative/planner/lightspec.py#L99-L133) · [反馈与深度](https://github.com/ModelTC/LightLLM/blob/c3c694a1cfb9138e482938776e5ec13e130215af/lightllm/server/router/model_infer/mtp_speculative/planner/lightspec.py#L170-L207) | 关闭动态规划走 Fixed；启用时 DSpark 单独分流。LightSpec 只给已有草稿的请求增加候选行，混入首轮请求就跳过整批进度更新。[两条测试](https://github.com/ModelTC/LightLLM/blob/c3c694a1cfb9138e482938776e5ec13e130215af/unit_tests/server/router/model_infer/mtp_speculative/test_planner.py#L590-L626)：两请求、上轮深度 3，有草稿的请求从 0 增至 2，冷启动验证行数为 2、5、8；DFlash 深度固定为 7 仍能压缩验证行。[选行例子](https://github.com/ModelTC/LightLLM/blob/ac93a8adb2183ea04ab7b1e4ea904c88bbc89d19/lightllm/common/basemodel/triton_kernel/dynamic_mtp_utils.py#L124-L141)中每请求打包 3 行、保留 4 行物理跨度，紧凑下标 `0,1,2,3` 对应物理行 `0,1,2,4`。 |

</details>

#### SGLang 的标签和成本表怎样影响预算

SGLang 用观测掩码把未验证的位置与已拒绝的位置分开。若打开图后接受长度骤降，先查回放更新 KV 长度时是否改写了前缀。再用[同图档的负载对照](platform.md#sglang-的图档和前缀长度)检查缩短验证是否真能换档。

<details>
<summary>SGLang 的 compact、cap-accept、成本拟合与 A3 上前缀覆盖回归</summary>

- **先问是否看见标签。** [#57240](https://github.com/sgl-project/sglang/pull/57240) 为 DSpark 置信度校准记录[实际采样得到的正确前缀与验证窗口](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/speculative/dspark_components/dspark_observability.py#L845-L858)。[两位置单测](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/test/registered/spec/dspark/test_dspark_sts.py#L172-L192)中，compact 只验第一位，正确前缀掩码为 `[1,0]`，观测掩码为 `[真,假]`。cap-accept 则全部送验后限制交付，[加回 `cap_trim_lens`](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/speculative/dspark_components/dspark_observability.py#L949-L960) 可得到 `[1,1]`。若某位置[完全没有观测](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/benchmark/dspark_sts_fit.py#L61-L82)，拟合会报错，旧数据[缺掩码](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/benchmark/dspark_sts_fit.py#L147-L155)则警告后当全观测处理。把“没验”当成“验错”，会让长前缀看起来越来越不值得验。
- **再问是否测出了斜率。** [#57662](https://github.com/sgl-project/sglang/pull/57662) 修复小范围 SPS 成本采样。请求数固定 4，总验证行 `M=8、16、32` 都落入同一个 64 行桶。以合成耗时 `T=0.014+0.0001M` 秒运行 [`ols_resid_backfit`](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/benchmark/dspark_sps_profiler.py#L1207-L1230)，CPU 得两端相对成本 0、2.4 ms。只给 8 行则退回单桶。若每个批量只测一个 M，[无法分离批量成本和增加验证行的成本](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/test/registered/spec/dspark/test_dspark_sps_table.py#L47-L81)。对照[图档补位](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/speculative/dspark_components/dspark_planner.py#L713-L738)还要先扣每请求保底行数。以上校准和拟合测试没有给出模型加速比。
- **接受率突然掉下去，先查长度是否共用存储。** [#62653](https://github.com/sgl-project/sglang/pull/62653) 中图回放更新 attention KV 长度，覆盖了图内接受逻辑仍需读取的原前缀长度。[捕获时另分配 `seq_lens`](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/hardware_backend/npu/attention/ascend_backend.py#L1747-L1767)，保留 dense MLA DCP 的原分支。作者在四节点 A3、Kimi K3 W4A8、TP64/DP4、DSpark block 7、NPU 图开启、同 8 条 greedy 请求各生成 256 token 下，平均接受长度 1.35→4.33，总验证步 1,519→473。没有报告完整吞吐。复核时先比较回放前后两个张量的地址与值，再调整 K。

</details>

<details>
<summary>采样与图回放边界 · SGLang EAGLE、GLM-5.2、NPU block、ROCm ATOM、AX Engine、DeepSeek-V4.1 和 xLLM</summary>

| 实现 | 源码和测试入口 | 选择条件与边界 |
|---|---|---|
| SGLang / EAGLE | [Chain rejection and reduced-vocabulary limits](https://github.com/sgl-project/sglang/blob/2cf20737abd2756e2ba49bf7bd82818b289147f6/docs/docs/advanced_features/speculative_decoding.mdx#L198-L210) · [scatter draft probabilities onto target IDs](https://github.com/sgl-project/sglang/blob/2cf20737abd2756e2ba49bf7bd82818b289147f6/python/sglang/srt/speculative/spec_utils.py#L300-L318) | 启用提议分布的 EAGLE、top-k=1 时，精简草稿词表漏掉的目标 ID 只有草稿概率为零，拒绝恢复仍可选到。此路径在 P/D 的 D 端不支持精简词表。 |
| SGLang / GLM-5.2 on Ascend | [DSpark NPU gate](https://github.com/sgl-project/sglang/blob/2cf20737abd2756e2ba49bf7bd82818b289147f6/python/sglang/srt/hardware_backend/npu/attention/ascend_backend.py#L614-L649) | [Ascend 上压紧 query](https://github.com/sgl-project/sglang/pull/49547)。[attention DP 测试](https://github.com/sgl-project/sglang/blob/2cf20737abd2756e2ba49bf7bd82818b289147f6/test/registered/unit/spec/test_dspark_npu_dp_attention.py#L75-L100)中真实长度均为 `[4,4]`，档位提示 `[16,7]→[16,−1]` 令布局 18→36 行。缺提示时仍查实际回放。DCP>1 等不支持的组合会[启动失败](https://github.com/sgl-project/sglang/blob/2cf20737abd2756e2ba49bf7bd82818b289147f6/python/sglang/srt/hardware_backend/npu/attention/ascend_backend.py#L623-L649)。 |
| SGLang / block verification | [v1.0.1 gate](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/arg_groups/speculative_hook.py#L231-L240) → [NPU on main](https://github.com/sgl-project/sglang/blob/8eeac6c7acfe27cce7ef0d21a69204d1d052ba6c/python/sglang/srt/arg_groups/speculative_hook.py#L256-L276) · [sgl-kernel-npu 2026.12.0.post11](https://github.com/sgl-project/sgl-kernel-npu/blob/2026.12.0.post11/docs/api/en/operators/speculative/chain_speculative_sampling.md#L52-L59) | 发布核[从长到短扫前缀](https://github.com/sgl-project/sgl-kernel-npu/blob/2026.12.0.post11/python/sgl_kernel_npu/sgl_kernel_npu/implementation/triton/speculative/chain_speculative_sampling.py#L39-L120)并重标纠正分布。SGLang v1.0.1 在 NPU 拒绝该开关，主线 `--speculative-use-block-verification` 接通 EAGLE/EAGLE3/NEXTN（top-k=1）。DSpark 采样时[传入草稿概率](https://github.com/sgl-project/sglang/blob/8eeac6c7acfe27cce7ef0d21a69204d1d052ba6c/python/sglang/kernels/ops/speculative/dspark/dspark_accept.py#L329-L344)，全 greedy 绕开。[#44719](https://github.com/sgl-project/sglang/pull/44719) 在 NPU、DSpark、T=1、C16、随机 32 条 16K 入 1K 出下，classic→block 的输出为 283.45→283.48 tok/s。 |
| ROCm ATOM / MiniMax-M3.1 | [v0.1.13 flags](https://github.com/ROCm/ATOM/blob/v0.1.13/docs/environment_variables.md#L397) · [Markov sampling and dispatch](https://github.com/ROCm/ATOM/blob/v0.1.13/atom/models/minimax_m3/dspark.py#L1105-L1165) | 默认贪心。`ATOM_SPEC_LOSSLESS_SAMPLING=1` 允许 DSpark 采样头输出 q 供块验证，词表分片条件与贪心相同。[#4796](https://github.com/ROCm/ATOM/pull/4796) 实测 MI355X、K7、T=1、top-p=0.95。gfx942 和 gfx1250 仅编译。 |
| AX Engine SGLang, DFlash2 replay | [CUDA replay commit hook](https://github.com/defai-digital/ax-engine-sglang/blob/16bc3411c3932c6b273f9ec220913659056cd0cd/ax-engine-sglang/ax_engine_sglang/ax_gdn_chain_replay.py#L63-L109) · [report](https://github.com/defai-digital/ax-engine-sglang/blob/16bc3411c3932c6b273f9ec220913659056cd0cd/results/sglang_v1_stock_vs_ax_thor_2026-12-10/REPORT.md) · [throughput chart](https://raw.githubusercontent.com/defai-digital/ax-engine-sglang/16bc3411c3932c6b273f9ec220913659056cd0cd/docs/figures/jetson-thor-sglang-v1-throughput.svg) | 支持的 GDN DFlash 路径开 `AX_GDN_CHAIN_REPLAY`，用保存的输入重放已接受前缀并提交。关 speculative replay fold 或用 KDA 状态池时走原路。项目在单 Jetson Thor 120 W、Qwen3.8-27B NVFP4、SGLang 1.0.0、块长 8、贪心 128 输出下测得 C4 合计 81.24→91.48 tok/s，20/20 完全一致，两边均验证 758 轮。C8 为 114.76→139.96，18/20 一致，少验 43 轮。差异均涉及同一条 2,266 token 提示，成本与工作量同时改变。 |
| SGLang / DeepSeek-V4.1 on Ascend | [DSpark mode gate](https://github.com/sgl-project/sglang/blob/a96652ab64d2b52c6f403a7add2e5d63c7a70570/python/sglang/srt/hardware_backend/npu/attention/ascend_dsv4_backend.py#L3025-L3055) · [KV replay rows](https://github.com/sgl-project/sglang/blob/a96652ab64d2b52c6f403a7add2e5d63c7a70570/python/sglang/srt/hardware_backend/npu/attention/ascend_dsv4_backend.py#L2776-L2811) | V4.1 低比例 attention 在 A3/A5 接受 DSpark static 或 compact，排除普通 DFlash 和 CAP_ACCEPT。compact 按捕获的 token 档运行，填充不能写活跃 KV。[#52849 的 A5 测试](https://github.com/sgl-project/sglang/pull/52849) C256、缓存设为 90%，compact / static 输出 7,480 / 6,826 tok/s，不能外推到 A3 或 910B2。 |
| DSpark 的 5 指什么 | [xLLM DeepSeek-V4-Flash-0731](https://github.com/xLLM-AI/xllm/blob/b193369e33f95be66f866a704ad29cdd104ead3b/docs/src/content/docs/en/cookbook/autoregressive_models/deepseek/deepseek_v4.md#L205-L225) · [engine checks](https://github.com/xLLM-AI/xllm/blob/b193369e33f95be66f866a704ad29cdd104ead3b/xllm/core/framework/config/speculative_config.cpp#L78-L105) · [SGLang v1.0.1](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/arg_groups/speculative_hook.py#L1031-L1054) | [xLLM #3223](https://github.com/xLLM-AI/xllm/pull/3223) 后 DSpark 需 `--model_impl=python`。xLLM 的 `--num_speculative_tokens=5` 指每请求草稿 5 行、目标 6 行。SGLang 解析后 gamma=5 时，若指定 `--speculative-num-draft-tokens` 则须为 6，[步数](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/arg_groups/speculative_hook.py#L975-L985)仍为 1。 |

</details>

<details>
<summary>拿 trace 区分主机发起、同步循环、验证回放与图内写回</summary>

- **草稿回放。** [vLLM #68196](https://github.com/vllm-project/vllm/pull/68196) 在 MRv2 为 [FlashInfer XQA](https://github.com/vllm-project/vllm/blob/e14fc1d83988bb88810af62f858af533fbdf05ba/vllm/v1/attention/backends/flashinfer.py#L1274-L1280) 接通原位更新。关闭 DCP 且[所有草稿 attention 组支持](https://github.com/vllm-project/vllm/blob/e14fc1d83988bb88810af62f858af533fbdf05ba/vllm/v1/worker/gpu/spec_decode/speculator.py#L484-L499)时，FULL 图可合并后续 K−1 步，有组不支持时则逐步重建元数据。作者在 GB10、FlashInfer 0.7.4、Qwen3.5-0.8B-Base、K=3、批量 1 上，后两步的 host dispatch 从 182.2 降到 16.4 µs，同步循环却只从 4,731 降到 4,656 µs。
- **哪些开销被异步调度盖住了？** 北京时间 12 月 30 日合入的 [vLLM #77292](https://github.com/vllm-project/vllm/pull/77292) 为 Mistral 5 SparseMQA 在 PCP=1 时[逐步恢复请求行号](https://github.com/vllm-project/vllm/blob/ff5779bc5714b5fddee841320838712ca873dfdd/vllm/models/mistral/mistral5/nvidia/sparse_mqa.py#L393-L400)。若开 DCP，[runner 先更新本地长度](https://github.com/vllm-project/vllm/blob/ff5779bc5714b5fddee841320838712ca873dfdd/vllm/v1/worker/gpu/spec_decode/speculator.py#L815-L834)，[索引器](https://github.com/vllm-project/vllm/blob/ff5779bc5714b5fddee841320838712ca873dfdd/vllm/v1/attention/backends/mla/indexer.py#L1216-L1218)还要求无 PCP 且压缩比为 1。[单张 GB300 的 MTP3 测试](../runtime-scheduling/industry.md#upstream-implementation)捕获了融合图，chunk ITL 变化在 ±30 µs 内。该 PR 的 1.54–3.34× 来自四卡长 prefill 的单层 ShardQ 测试。
- **验证图。** [v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/compilation.py#L101-L117) 的自适应验证默认小图档为 1、2、4、8。12 月 23 日合入的 [#76856](https://github.com/vllm-project/vllm/pull/76856) 在[主线](https://github.com/vllm-project/vllm/blob/874babd4c85e6e365f36e5627d08b3396c13fa50/vllm/config/compilation.py#L101-L117)补齐 3、5、6、7。HY4 Flash FP8、4 张 RTX PRO 5000 Blackwell、TP4 + EP、批量 1、前缀 2,048，作者在同一进程固定 5 个真实 token，把 8 行图换成 5 行图，目标前向 20.633→18.607 ms。4 行对照几乎不变，整套目标 FULL 图捕获中位耗时 7.164→8.273 s。
- **接受与写回。** SGLang 的 [CUDA DFlash DP route](https://github.com/sgl-project/sglang/blob/2cf20737abd2756e2ba49bf7bd82818b289147f6/docs/docs/advanced_features/speculative_decoding.mdx#L676-L705) 可以只给目标验证回放图，草稿仍走 eager。昇腾 [#53224](https://github.com/sgl-project/sglang/pull/53224) 的 [static verify、PP=1](https://github.com/sgl-project/sglang/blob/15875e035f63387ba17d02f4787c601e7b837506/python/sglang/srt/speculative/dspark_components/dspark_worker_v2.py#L523-L531) 允许 attention DP 和图外提案，[全 greedy 且没有改写 logits](https://github.com/sgl-project/sglang/blob/15875e035f63387ba17d02f4787c601e7b837506/python/sglang/srt/speculative/dspark_components/dspark_worker_v2.py#L1337-L1353)时才可能在目标图内接受并写回 KV。采样或语法掩码会改变这条路径。PR 中的设备结果早于 DP 提交逻辑调整，后续 [NPU 捕获检测 #60763](https://github.com/sgl-project/sglang/blob/fa285e323cafe58a0f199edc4d0e8dd4f1a44a00/python/sglang/srt/speculative/dspark_components/dspark_verify.py#L1036-L1046)还要标记图内已提交的 Engram 历史。

</details>

<details>
<summary>词表切分与通信 · HIP 混合批、NVLink 整组回退与 TorchTPU</summary>

**切分词表后，哪一步还要收齐 logits？** [SGLang #59342](https://github.com/sgl-project/sglang/pull/59342) 的 HIP 路径需打开 `SGLANG_INKLING2_DSPARK_SHARDED_VERIFY`，[compact、block verification 或 attention DP](https://github.com/sgl-project/sglang/blob/8465e432dadcb456fb0c14aa64d761edf50cb860/python/sglang/srt/speculative/dspark_components/dspark_worker_v2.py#L1591-L1618)会禁用它。即使启动时允许分片，[批内只混入一条 greedy 或返回 logprobs 的请求](https://github.com/sgl-project/sglang/blob/8465e432dadcb456fb0c14aa64d761edf50cb860/python/sglang/srt/speculative/dspark_components/dspark_verify.py#L713-L741)也会补做 gather。作者同时使用了 PR #55901 的 MoE 路径，在 8 张 MI355X、Inkling-2-Small DSpark、TP8/EP8、并发 64 下各跑四次（256 条随机请求，输入／输出参数 2,048／512，`random-range-ratio=0.8`），T=1 的平均输出吞吐从 4,248 增至 4,379 tok/s，greedy 为 6,008→6,003。跨副本的 [NVLink 版本](https://github.com/sgl-project/sglang/pull/55187)另有[整组回退](https://github.com/sgl-project/sglang/blob/b1308d0f9a3041b68f1045667a2fa3e9a2e6216b/python/sglang/srt/speculative/dspark_components/dspark_vp_shard.py#L137-L175)，空闲 rank 也要参与。

[vLLM TorchTPU](https://github.com/vllm-project/vllm-torchtpu/blob/b6b308e0f356777fbf77c2beb77dc803ed996d44/docs/user_guide/speculative_decoding.md#L58-L67) 省的是 **greedy 草稿选词**的通信。TP 分片的直连 LM head 可只[收集各分片的最大值和 token ID](https://github.com/vllm-project/vllm-torchtpu/blob/b6b308e0f356777fbf77c2beb77dc803ed996d44/src/vllm_torchtpu/layers/adapter/sample/distributed_sampling.py#L188-L207)，并列取最小 ID。[需要重映射词表](https://github.com/vllm-project/vllm-torchtpu/blob/b6b308e0f356777fbf77c2beb77dc803ed996d44/src/vllm_torchtpu/spec_decode/eagle3.py#L1185-L1226)、草稿 TP=1 或有额外 logits 处理时仍取完整 logits。这个分派不读取 GPU 的 `use_local_argmax_reduction`。

</details>

### 验证一整窗，拒绝后究竟留下了什么？

沿同一请求检查**恢复分布、被接受的路径、下一步读取的状态**。树验证里，接受长度相同仍可能走过不同的节点。

**接受长度相同，留下的状态也相同吗？** [GDN 提交](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/worker/v2/spec_decode/tree_utils/commit.py#L67-L85)按路径收集节点，再用原请求槽写回。[上游用例](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/tests/ut/worker/v2/test_megatree.py#L97-L102)中批内第 0 行映到请求槽 2，路径 `[0,2,5]` 对应历史索引 `[2,4,7]`。若只按接受长度取连续三行，会误取 `[2,3,4]`。复核时固定接受长度，只换分支和请求行序，比较下一轮状态及 logits。

<details>
<summary>随机恢复的零残差与 MegaTree 的设备门槛、节点预算和 950DT 对照</summary>

**拒绝后还有词可采吗？** vLLM 主线 [#74688](https://github.com/vllm-project/vllm/pull/74688) 在随机采样的恢复步检查[所有词表块](https://github.com/vllm-project/vllm/blob/2c053d11e23ea1041d709dd8a412f993226510c3/vllm/v1/worker/gpu/spec_decode/rejection_sampler_utils.py#L1148-L1167)。对有效的草稿分布 q，若 FP32 下整行 `max(p−q, 0)` 都为零，就从过滤后的目标分布 p 恢复。[强制首位拒绝测试](https://github.com/vllm-project/vllm/blob/2c053d11e23ea1041d709dd8a412f993226510c3/tests/v1/spec_decode/test_rejection_sampler_utils.py#L1078-L1129)让 p 只保留一个词、保留两个词，或让 q=p。前者只能返回唯一合法词，第二种若草稿压在首选词上仍应按残差选另一个，最后一种对齐同种子目标抽样。这个测试检验支持集与回退，无法估计自然流量的触发率。

**910B2 上能复测 MegaTree 吗？** [固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/__init__.py#L68-L79)和 [Ascend v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/worker/v2/spec_decode/__init__.py#L49-L56) 把 DFlash2 交给普通提案器。[主线 MRv2](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/worker/v2/spec_decode/__init__.py#L113-L121) 才按 `additional_config.tree_spec_config` 另选树分支。[A2 能力表](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/device/hardware_profile.py#L479-L499)列有 FA3，但[树后端](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/attention/backend_selector.py#L196-L227)还要求兼容的解码器和可调用的 `fa3_custom_mask`，不满足就报错。[验证树实验](platform.md#发布标签之外的回归入口)只测了 950DT。PR 中提及的 ReplaySSM 也会被[主线快照的运行时检查](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/attention/tree_attention/common_tree.py#L46-L79)拒绝。按批自适应节点预算仍是[未合入的 #23808 提案](https://github.com/vllm-project/vllm-ascend/pull/23808)。

**草稿深度固定时，给验证树多少节点？** 12 月 29 日合入的 [vLLM-Ascend MegaTree #23324](https://github.com/vllm-project/vllm-ascend/pull/23324) 在 MRv2 用 DFlash2 [转移分数](https://github.com/vllm-project/vllm-ascend/blob/d508cd8e1ab7f10e3275a7de142ec953557bdd53/vllm_ascend/ops/triton/spec_decode/tree/mega_tree.py#L160-L178)选节点。[配置示例](https://github.com/vllm-project/vllm-ascend/blob/d508cd8e1ab7f10e3275a7de142ec953557bdd53/docs/source/user_guide/configuration/additional_config.md#L610-L633)中，K=15 时草稿执行 16 行 query，`tree_spec_config.budget=32` 允许目标验证根加 32 个节点。[运行时校验](https://github.com/vllm-project/vllm-ascend/blob/d508cd8e1ab7f10e3275a7de142ec953557bdd53/vllm_ascend/attention/tree_attention/common_tree.py#L46-L79)要求 BF16 `Qwen3_5ForConditionalGeneration`、固定深度、节点预算在 K 至 128 之间、PP/PCP/DCP 均为 1，关闭前缀缓存和 ReplaySSM。省略整个配置键才关闭树，空对象沿用 K。

[FA3 掩码](https://github.com/vllm-project/vllm-ascend/blob/d508cd8e1ab7f10e3275a7de142ec953557bdd53/vllm_ascend/attention/tree_attention/fa3_tree.py#L22-L50)让节点看见已提交的历史、自身及祖先，屏蔽兄弟分支。验证器从根按[父节点和目标选词](https://github.com/vllm-project/vllm-ascend/blob/d508cd8e1ab7f10e3275a7de142ec953557bdd53/vllm_ascend/worker/v2/spec_decode/tree/rejection_sampler.py#L28-L44)逐层匹配，再沿路径[压紧 KV 并更新 GDN 历史索引](https://github.com/vllm-project/vllm-ascend/blob/d508cd8e1ab7f10e3275a7de142ec953557bdd53/vllm_ascend/worker/v2/spec_decode/tree_utils/commit.py#L49-L85)。[统计](https://github.com/vllm-project/vllm-ascend/blob/d508cd8e1ab7f10e3275a7de142ec953557bdd53/vllm_ascend/core/tree_scheduler.py#L52-L75)的草稿和验证总量按节点计，逐位置数组按深度计。作者在 950DT、Qwen3.8-27B + DFlash2、批量 1、FULL_DECODE_ONLY、GSM8K、T=0、输出上限 2,048 下，固定 K=15，把树预算从 16 增至 32、64，平均接受长度从 8.93 增至 9.85、10.51，TPOT 也从 4.61 增至 4.94、6.47 ms。三组中最小预算的每 token 用时最短。线性基线使用 K=7，同时改变了草稿深度。

</details>

<details>
<summary>状态提交 · 流水级旧请求槽、压缩块跨界、ReplaySSM 环与提交核的分派</summary>

**谁把状态写回哪一行？** [SGLang #40001](https://github.com/sgl-project/sglang/pull/40001) 的末级流水段已提交 KDA 状态，前级只转发验证结果，下一轮便从旧状态出发。延迟返回时，当前批次的行序也可能已经改变；修复用[前向时的请求槽快照](https://github.com/sgl-project/sglang/blob/4407a21f3c390b4c34c367ac8a7eddaa45138f56/python/sglang/srt/managers/scheduler_pp_mixin.py#L53-L69)，在[推进序列长度前按原批次给非末级提交](https://github.com/sgl-project/sglang/blob/4407a21f3c390b4c34c367ac8a7eddaa45138f56/python/sglang/srt/managers/scheduler_pp_mixin.py#L1237-L1289)。作者在 GB300、GLM-5.3-Flash、PP2×TP2、MTP 的 200 道 GSM8K 上，准确率从 74.5% 恢复到 99.0%，平均接受长度反从 3.51 降到 3.39。复测时交错两条接受长度不同的请求，逐级核对请求槽、提交位置和下一步输出。

**验证窗口跨过了压缩块，接受前缀也跨过了吗？** 北京时间 12 月 30 日合入的 [SGLang #62363](https://github.com/sgl-project/sglang/pull/62363) 中，DSpark 在调度流上[先处理 Mamba，再提交 attention 状态](https://github.com/sgl-project/sglang/blob/60d23a1ef6c6791cfe9a70d26666fe45c3f03a03/python/sglang/srt/speculative/dspark_components/dspark_worker_v2.py#L1925-L1944)。[Ling CSA](https://github.com/sgl-project/sglang/blob/60d23a1ef6c6791cfe9a70d26666fe45c3f03a03/python/sglang/srt/layers/attention/ling/csa_attention.py#L69-L82) 按请求槽、前缀和提交长度更新索引。设每 4 个 token 合一块，上一轮留下 3 个，本轮验证 8 行、只提交 2 行。按[完整块判定](https://github.com/sgl-project/sglang/blob/60d23a1ef6c6791cfe9a70d26666fe45c3f03a03/python/sglang/kernels/ops/attention/ling/csa_verify_commit.py#L51-L74)，合并后只写一个索引键，[尾部保留 1 行](https://github.com/sgl-project/sglang/blob/60d23a1ef6c6791cfe9a70d26666fe45c3f03a03/python/sglang/kernels/ops/attention/ling/csa_verify_commit.py#L133-L179)。重用同一槽还要核对请求代次。作者报告了 CPU 对照，[实际提交核要求 CUDA](https://github.com/sgl-project/sglang/blob/60d23a1ef6c6791cfe9a70d26666fe45c3f03a03/python/sglang/srt/layers/attention/ling/csa_ops.py#L155-L167)，未验证在线服务。

**Qwen GDN 的状态不等于一排 KV。** [vLLM #69180](https://github.com/vllm-project/vllm/pull/69180) 把 [ReplaySSM](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/docs/features/automatic_prefix_caching.md#L105-L120) 扩到投机验证。打开 `--use-replayssm` 后，[GDN 层](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/model_executor/layers/mamba/gdn/qwen_gdn_linear_attn.py#L2691-L2741) 只取第 0 列的活跃 checkpoint 槽，用环中的更新量、key 和累计衰减重建历史；不开则走原来的 recurrent update。缓冲长度为 B、草稿深度为 K 时，环为历史和本轮预留 B + K + 1 行，不必给每个候选写一份完整矩阵。

1. **何时折回 checkpoint？** [worker 取实际 query 长度与接受行数](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/v1/worker/replayssm_utils.py#L232-L251)，[推进游标](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/v1/worker/replayssm_utils.py#L329-L351)。令 B=16，当前验证 4 行，采样后保留 2 行（含基础行）。旧历史为 12 时恰好放下，提交后有 14 行；旧历史为 13 时，虽然 13+2 仍小于 16，验证前却要容纳 13+4，故先折回旧历史，提交后仅留 2 行。让两批接受长度相同、只改变旧历史，查 flush 次数与下一轮 logits，才能看出拒绝后的状态成本。
2. **还是同一个验证核吗？** [verify 的宽度上限和行数](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/model_executor/layers/mamba/ops/gdn_replayssm.py#L641-L666) 分别来自 K+1 与 `cu_seqlens` 的行数；[选核表](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/model_executor/layers/mamba/ops/replayssm_config.py#L79-L117) 看验证行数 × 本 rank 的 value heads。以 FP32 state、头维 128、32 个 value heads 为例，K=3 时 H200 路径在 16 行切到单 warp FP32 FMA，[capability family 100](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/model_executor/layers/mamba/ops/replayssm_config.py#L15-L21) 在 32 行才切；K=4 则两者都走 whole-tile。改变 K 时不能只看接受率。作者在单 H200、Qwen3.6-35B-A3B-FP8、FP32 state、SPEED-Bench 4K 低熵、并发 128 下，MTP3 从 4,657 到 4,940 **输出 tok/s**，DFlash7 从 4,031 到 4,579；后者相对增益更大，绝对吞吐仍低。各自对照的是不开 replay 的同一投机方法，非 AR。
3. **提交核与验证核分开计。** [SGLang #51053](https://github.com/sgl-project/sglang/pull/51053) 在 [commit](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/kernels/ops/attention/linear/gdn_replayssm_spec_decode.py#L1662-L1706) 才区分更新活跃 checkpoint 与另存指定步快照。即使没有行跨边界，传入两份 track 张量也会改变[分派门槛](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/kernels/ops/attention/linear/gdn_replayssm_spec_decode.py#L55-L108)：SM 10.x、16 行环、半精度 checkpoint 与环、FP fusion 和形状均合格时，tiled 版要求的程序数从每 SM 16 个降至 4 个；FP32 仍走原核。对照应拆成不传 track、传入但不跨界、实际跨界三组，同时核对 checkpoint 和游标。

</details>

<details>
<summary>预填充和融合的反例 · ONNX Runtime 的空树输入与 TokenSpeed 的验证宽度</summary>

**没有草稿，保留树验证输入还会拖慢预填充吗？** 北京时间 12 月 30 日合入的 [ONNX Runtime #34822](https://github.com/microsoft/onnxruntime/pull/34822) 在 CUDA eager 路径中识别[全为 −2 的 `tree_parent_ids`](https://github.com/microsoft/onnxruntime/blob/1a47b500c8a310bef4fe4ada25c70f30049b35a3/onnxruntime/contrib_ops/cuda/bert/varlen_causal_conv_with_state.cc#L260-L271)，让长行因果卷积恢复分段执行。有树分支或正在捕获 CUDA 图时保持原路径。作者在 H200 上测 Qwen3.8-27B INT4，关闭草稿和前缀缓存，按 1,024 token 分块。32K 提示下五次 TTFT 的中位数，不传树输入为 4,794 ms，传入后为 5,573 ms，修复后为 4,842 ms。这组端到端对照只核对了生成的首个 token。

**验证窗口变窄，融合还在吗？** 北京时间 12 月 30 日合入的 [TokenSpeed #5408](https://github.com/lightseekorg/tokenspeed/pull/5408) 在 [MoE 尾部承担门控归一化](https://github.com/lightseekorg/tokenspeed/blob/ac0d7a0b3e0e3ad6a507a88dbb194d0e52d151d7/python/tokenspeed/runtime/models/kimi_k3.py#L6560-L6575)的 KDA 层，尝试把输入投影与验证合为一次启动。[状态提交方式、行数或窗口不匹配](https://github.com/lightseekorg/tokenspeed/blob/ac0d7a0b3e0e3ad6a507a88dbb194d0e52d151d7/python/tokenspeed/runtime/layers/attention/backends/state/kda.py#L1080-L1116)时[分开执行](https://github.com/lightseekorg/tokenspeed/blob/ac0d7a0b3e0e3ad6a507a88dbb194d0e52d151d7/tokenspeed-kernel/python/tokenspeed_kernel/ops/model/kimi_k3/README.md#L53-L64)。作者在 MI355X、Kimi-K3.1、TP8 上交替回放 AgentX，单请求 K=7（验证 8 行）时，两次基线的纯解码单步耗时中位数均为 10.87 ms，改动后分别为 10.57 和 10.55 ms。16 并发 K=5 时未启用融合，这组对照只检验同一提交里的乘加舍入改动。

</details>

<details>
<summary>Ascend 的目标和草稿图形状不同 · DFlash2 私有缓存与 MTP 边界越界</summary>

**Ascend 另查草稿自己的路径。** [Qwen3.8-Flash-Next / DFlash2 #22253](https://github.com/vllm-project/vllm-ascend/pull/22253) 的 [draft 滑窗](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/models/qwen4_exp/cache_config.py#L294-L310) 使用私有存储，不能计作目标 QSA 的共享页。[选择器](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/platform.py#L493-L516) 在加载目标与草稿时仍可能看到同一个目标配置；[A5 的 CANN FlashAttn](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/platform.py#L2147-L2209) 还核对 `dflash_head`、设备能力和非量化 KV 等条件，[A3 的 FlashAttention NPU 3](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/platform.py#L2312-L2324) 另有约束。作者 A3 TP8、FULL_DECODE_ONLY 的 200 道 GSM8K 结果（194/200，平均接受长度 2.92）说明该组合能运行；判读收益还要分别核实 target/draft 的实际 backend 和提交耗时。12 月 29 日合入的 [#24877](https://github.com/vllm-project/vllm-ascend/pull/24877) 为同一模型的 DSpark 识别 `draft_prefix_only`，[另组草稿页并排除 QSA 所有者](https://github.com/vllm-project/vllm-ascend/blob/b605c712e0c3dbfdd30ecf9b35be07e1efcd3419/vllm_ascend/models/qwen4_exp/cache_config.py#L532-L538)。PR 中早期 A2/A5 实测包含后来移除的共享槽方案。另一个容易混淆的例子是 Kimi K3.1 Pro，可按 [Inferact](../../organizations/Inferact.md) 核对草稿 checkpoint 和 K，别把预览版部署配方当作正式权重的评测设置。

**目标图填充，草稿也有这么多行吗？** [vLLM-Ascend #28662](https://github.com/vllm-project/vllm-ascend/pull/28662) 追到 DeepSeek V4 的首步 MTP。单请求 K=3，目标 FULL 图填到 16 行，草稿只有 4 行时，照搬目标 query 边界会让 SWA 在空 KV 请求上越过真实输出范围清零。[草稿未走 FULL 回放](https://github.com/vllm-project/vllm-ascend/blob/bc7c96d073574fbfca6b160c0359f234a56391e4/vllm_ascend/worker/v2/spec_decode/target_dependent_ar/speculator.py#L592-L602)且为带填充的纯 decode 时，[只在草稿副本中截断边界](https://github.com/vllm-project/vllm-ascend/blob/bc7c96d073574fbfca6b160c0359f234a56391e4/vllm_ascend/worker/v2/spec_decode/target_dependent_ar/speculator.py#L357-L386)，使 `[0,4,8,12,16]` 变成 `[0,4,4,4,4]`。作者在 A3、DeepSeek-V4-Flash W4A8、EP、MTP3、greedy、四条提示、未使用 KV 池上，TP2/PCP2 首位接受率 63.28%→95.33%，TP4 无 PCP 的默认草稿在一组配对测试中均为 91.84%。该 PR 同时移除了两处残差复制，未测端到端吞吐。

</details>

### 草稿 KV：命中一块，究竟承诺了什么？

沿 [SAGE 草稿历史](https://workbench.sage.org.ai/#/topics/speculative-decoding?view=analysis&problem=history) 与[状态提交](https://workbench.sage.org.ai/#/topics/speculative-decoding?view=analysis&problem=state-commit) 分开检查内容、读范围与写入完成信号。

1. **内容相同吗？** [vLLM #61589](https://github.com/vllm-project/vllm/pull/61589) 的本地前缀缓存中，EAGLE、EAGLE-3 和单模块 MTP 在块末位置 `e−1` 写入的草稿 KV 还依赖位置 `e`。两条提示恰好在 `e` 分叉，块内 token 完全相同也不能复用这份草稿状态。该版本无 KV connector 且启用 [lookahead hash](https://github.com/vllm-project/vllm/blob/2fb320d8304381e224dd27fbf8c13c30b4e1020f/vllm/v1/core/kv_cache_utils.py#L956-L1025) 时，把后继 token 纳入块键，后继也相同才免去原先保守丢掉的末块。多模块 MTP 看依赖的模块深度，不是本轮提议数。
2. **真会读到吗？** [vLLM #64109](https://github.com/vllm-project/vllm/pull/64109) 中，DFlash/DSpark 普通滑窗草稿层由目标隐状态投影生成上下文 KV，只在请求末端之后做草稿注意力。请求长 `L`、窗口 `W`、命中长度 `h` 时，只需复用覆盖 `[L−W+1, h)` 的草稿块。[上游测试](https://github.com/vllm-project/vllm/blob/8c9e6f919ec6b921d61be9771187bf901bb3d19a/tests/v1/core/test_prefix_caching.py#L5285-L5351) 令 `L=44, W=8`，查找到 32 时不需要任何旧草稿块；查找到 40 只需覆盖位置 37–39。实际[分配尾部](https://github.com/vllm-project/vllm/blob/8c9e6f919ec6b921d61be9771187bf901bb3d19a/vllm/v1/core/single_type_kv_cache_manager.py#L1412-L1446)却要为在途草稿全拒预留回退空间，不能照抄命中窗口。
3. **写完了吗？** [vLLM-Ascend #23540](https://github.com/vllm-project/vllm-ascend/pull/23540) 中，分块 prefill 把当步草稿数设成 0，DSpark 仍写 context KV。跳过 query attention 也跳过了触发末层 `write_finish` 的钩子。修复让普通池中的草稿层在 [speculator 前恢复、结束后保存](https://github.com/vllm-project/vllm-ascend/blob/a0f797cca115be9f94f579173d64e689726a90f1/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/layerwise/pool_worker.py#L1740-L1763)，不接管独立 companion cache。作者在 16 张 A3、DeepSeek-V4-Flash-0731-w8a8、DSpark 配置 K=7、AscendStoreConnector 分层传输下，两组都完成 36/36 个请求，后续 `BatchAddLease/-3101` 错误却从 264 次降到 0。验收要让另一请求再读同一个键。

<details>
<summary>P 端跳过草稿验证与单层 MTP 仅计算末行的条件</summary>

**P 端可少存哪些行？** [Core 的 `prefill_context_kv_only`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/speculative.py#L677-L685) 让 P 端只提供 DFlash 系草稿的上下文 KV。若模型保证有些行以后不会被读，[`_kept_context_rows`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/dflash/speculator.py#L502-L524) 才能按索引减少工作。[单测](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/spec_decode/test_dflash2.py#L1263-L1273)明确同机混部临时 `skip_drafts` 仍存所有行。[#78197](https://github.com/vllm-project/vllm/pull/78197) 的 ROCm DeepSeek-V4.1-Flash 使用有界滑窗重放，最后一段只需每个完成请求末尾 128 行。作者在 MI355X、P 端 DEP4、每 rank 16K 行下，连同减少归一化和清零等，每次 prefill 前向省约 1.65–1.9 ms。其端到端平均 TTFT 降低 21.3% 的组合还换了 UMBP 池并修复存储，未单测这一改动的端到端效果。

**要写全段草稿 KV，哪些行仍需 attention 和 MoE？** 单层 MTP 只消费每请求末行时，先检查能否把缓存写入与末行计算拆开。

- [SGLang DSA NextN #46784](https://github.com/sgl-project/sglang/pull/46784) 在 [v1.0.1](https://github.com/sgl-project/sglang/releases/tag/v1.0.1) 的[CUDA 分支](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/speculative/eagle_worker_v2.py#L1193-L1236)下，先为非末行写 KV，再处理各请求末行。[分流条件](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/speculative/eagle_utils.py#L159-L200)要求每条 extend 都超过 1 个 token，去掉末行的总量严格超过 4,096 和草稿 prefill 图上限，还受 DSA 长度阈值与目标图上限约束。无捕获图且其他条件成立，单条新增 4,097 个 token 仍走原路，4,098 才拆。
- [vLLM-Ascend #26765](https://github.com/vllm-project/vllm-ascend/pull/26765) 在 Qwen4Exp 的[末级单层 MTP](https://github.com/vllm-project/vllm-ascend/blob/9bed6d8a3470a47369c26c6e60bdf720d80e08b7/vllm_ascend/models/qwen4_exp/mtp.py#L175-L205)保留全量 KV 与索引写入，只对末行做 QSA 选择、attention 和 MoE。[专用 KV producer](https://github.com/vllm-project/vllm-ascend/blob/9bed6d8a3470a47369c26c6e60bdf720d80e08b7/vllm_ascend/models/qwen4_exp/qsa.py#L2805-L2836)限 TP1/2、DP1、无 CP、C8 或 BF16，混合批与图回放走原路。作者在 A3、Qwen4-35B-A3B W4A8C8、MTP3、P 端 PP2/TP1、4K 输入、T=0 下，只测 P（并发 3、输出 1）输入吞吐提高 3.79%，接入 D（并发 8、输出 1,024）只提高 0.23%。两组负载不同，不能据差值反推 D 端开销。

</details>

<details>
<summary>跨端缓存与传输 · P/D 预留槽、TensorRT-LLM 窄草稿适配器、llama.cpp 异设备 gather</summary>

| 实现 | 源码和测试入口 | 选择条件与边界 |
|---|---|---|
| P/D split | [vLLM v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/speculative_decoding/README.md#L47-L57) · [producer gate](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/vllm.py#L2568-L2580) · [Ascend P/D constraints](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/speculative_decoding.html#pd-separation) | P 端 `prefill_skip_draft_verification` 令目标预留草稿位为零，仍保留草稿 KV。[MTP3 前缀命中测试](https://github.com/vllm-project/vllm/blob/v0.36.0/tests/v1/e2e/spec_decode/mtp/qwen3_5/test_rejected_placeholders.py#L24-L52)的 K=3，Mamba 草稿块为零，连接器需支持。DFlash 的 [prefill_context_kv_only](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/speculative.py#L636-L648) 另跳过提案与前瞻槽。[仅 P 端压测](https://github.com/vllm-project/vllm/pull/70829)不能给出整群合格吞吐。 |
| TensorRT-LLM / DFlash | [v1.4.0rc8 checkpoint format](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/docs/source/features/speculative-decoding.md#L192-L209) · [width gate](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/models/modeling_dflash.py#L765-L795) | 窄草稿用 `input_adapter` 降维、`output_adapter` 升回目标头。每个捕获层仍给 `fc` 提供完整目标宽度。缺适配器会加载失败。该 RC 的 DFlash2、DSpark、LiLiCorr、Laguna 均拒绝异宽。[SGLang main](https://github.com/sgl-project/sglang/blob/8dbd857be16991d08e798d5db04029d2a4be45d7/python/sglang/srt/models/dflash.py#L1159-L1177) 也排除子类和 Domino。 |
| llama.cpp 异设备 DFlash | [buffer check](https://github.com/ggml-org/llama.cpp/blob/1d113fe07aaf9ab8cd2348b386df10c6df711374/src/llama-context.cpp#L1807-L1844) · [GET_ROWS placement](https://github.com/ggml-org/llama.cpp/blob/1d113fe07aaf9ab8cd2348b386df10c6df711374/src/models/dflash.cpp#L285-L304) | 尽可能在目标设备收集选中行再传给草稿。张量切分的 META 缓冲仍用主机复制，避免搬走整个缓冲。[#35642 的 RPC 案例](https://github.com/ggml-org/llama.cpp/pull/35642)中，未固定 gather 设备导致全量搬运，解码 21→7.5 tok/s。 |

</details>

## Industry practice & engineering developments

### DeepSeek DeepInfer 怎样把旧置信度变成新一轮的长度

[公开引擎](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L3-L15)提供 DeepSeek-V4.1-Flash 离线推理。[开关与范围](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L24-L42)列出 SM100 和 aarch64 主机上的 Ascend 950。`DEEPINFER_USE_NEXTN_DECODE` 限制草稿长度，默认 5，`DEEPINFER_ENABLE_MTP_VARLEN=1` 启用按置信度调度。文档给的确定性采样配方反而关闭变长，另外要求 batch invariant 和固定 `seq_seed`。完整 KV 缓存系统、分离服务和跨 DP 负载均衡没有随此版发布。

**先跟两次长度选择。** 主机用 N−2 置信度定总行数，设备可用 N−1 重新分配。让甲乙的最新分数互换，检查 `seqlens_q` 能否从 `[3,1]` 换成 `[1,3]`，同时图档不变。[如何避免把满接受容量当有效吞吐](platform.md#deepinfer-的一步吞吐和有效吞吐)。

<details>
<summary>DeepInfer 的 CPU 调度器、Ascend 分配核与单 rank 复算</summary>

1. **CPU 先定总行数 Q。** [`MTPVarlen::schedule`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/csrc/engine/mtp_varlen.hpp#L160-L225) 分两个队列。算总量固定看 N−2 的分数，再用手上最近一批分数排各请求 `seqlen_q`。若 `schedule_cnt=process_cnt+1`，最新一次后处理仍在途，CPU 的 `accept_rates` 也只有 N−2。无耗时曲线时保留所有槽。存在曲线时，[采样成本先按相同请求数估，不足再用全局样本](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/csrc/engine/mtp_varlen.hpp#L227-L266)，前向则用[按图档收集的残差](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/csrc/engine/mtp_varlen.hpp#L48-L64)修正启动曲线。
2. **同步的是哪一个量？** [`simple`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/csrc/engine/mtp_varlen.hpp#L279-L325) 取各 rank 最优 Q 的上中位数，至少覆盖最大请求数，再向上取图档。`complex` 在候选档间比较全局期望推进之和与最慢 rank 的预计时间之比。最后[本地按可用候选截断再分配](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/csrc/engine/mtp_varlen.hpp#L325-L337)。不要从相同图档反推各 rank 验了相同数量的草稿。
3. **设备用 N−1 改分配。** 开启零开销调度（ZOS）时，[`_correct_seqlens_qk`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/worker.py#L199-L263) 无前批、前批为占位或没有重叠请求就返回。前批是 prefill 时长度已知，仍需取得首个 decode token。前批是 decode 且打开变长时，按 `remap` 取上一步置信度再计算 Q 边界，另用实际接受数修正 K 长度。这里的 Q/K 指 query/key，区别于草稿深度。
4. **检查写回和等待。** [Ascend 核](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/tilelang_ops/asc/schedule_mtp_varlen.py#L61-L79) 将 `remap=−1` 的分数设为 0，沿位置连乘，按[分数降序、平局取较小展平下标](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/tilelang_ops/asc/schedule_mtp_varlen.py#L102-L138)分配额外槽。在[这个 NPU 包装函数](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/tilelang_ops/schedule_mtp_varlen.py#L36-L41)中有 `n_seq × nextn × 4 ≤ 32 KiB` 的 UB 检查。[参考实现](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/tilelang_ops/schedule_mtp_varlen.py#L87-L115)的 `cu_seqlens_q` 是**不带首个 0** 的累积终点，[末项还含 padding](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/tilelang_ops/schedule_mtp_varlen.py#L170-L174)。[worker](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/worker.py#L114-L155) 启动本轮目标前向，处理上一轮结果，再在本轮采样前等长度修正事件。要测的是没有被前向和后处理遮住的等待。

**CPU 最小复算。** 从上述文件取出调度器，以 C++17 单独编译，给两请求各三个槽，用简化请求结构和单 rank 通信替身，未执行设备核。图档 `Q=2、4、8`，合成成本分别为 `1、1.5、3` ms，无历史耗时修正。给队列的前缀分数“高”为 `[0.90,0.81,0.40]`，“低”为 `[0.20,0.15,0.10]`。若 N−2 为一高一低，三档预计推进量为 2、3.71、4.56，除以各自成本后选 4。

| CPU 可见的 N−2 分数 | 已完成的 N−1 分数 | 返回 `seqlens_q` |
|---|---|---|
| A 高、B 低 | A 高、B 低 | `[3,1]` |
| A 高、B 低 | A 低、B 高 | `[1,3]` |
| A 低、B 低 | A 低、B 高 | `[1,1]` |
| 不提供耗时曲线 | A 高、B 低 | `[4,4]` |

先交换新分数，验证工作换了请求，总量不变。再降低旧分数，总量才变。对照[部署问答的原表](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L303-L324)，Open-PerfectBlend、EP64/DP64 下每 rank 并发 72 与 96，动态方案都平均验证 3.24 个草稿，相对固定 5 的每 rank 估算吞吐增益却分别为 6.7% 和 11%。降到并发 16 反而损失 1.5%。表中的生产策略与公开离线代码要分开引用。

</details>

<details>
<summary>DeepInfer 原始对照 · DP 选档、部署问答与异步时间线修订</summary>

| 实现 | 源码和测试入口 | 选择条件与边界 |
|---|---|---|
| DeepInfer DP verify budget | [MTP graph selection](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/csrc/engine/mtp_varlen.hpp#L279-L325) · [no cost curve](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/csrc/engine/mtp_varlen.hpp#L160-L170) | 有成本曲线时比较上中位数与全局期望进度两种选择，最终受本地候选数限制。缺曲线时保留全部草稿。 |

11 月 28 日的[部署问答](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/doc/inference_deployment_qa.md#speculative-decoding)用置信头与成本曲线选择五位草稿中的验证前缀。Open-PerfectBlend、EP64/DP64，每 rank 并发 16 / 60 / 96 时，动态平均验证 4.44 / 3.58 / 3.24 位，相对固定 5 的估算吞吐变化 −1.5% / +5.4% / +11%。分开查[预算统计](#what-the-serving-code-actually-controls)、[逐请求分配](papers/README.md#同题对照)和[目标采样模式](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/deepinfer/model_executor/layers/target_sampling.py#L400-L419)。同负载可对照 [SGLang DSpark planner](https://github.com/sgl-project/sglang/blob/a96652ab64d2b52c6f403a7add2e5d63c7a70570/python/sglang/srt/speculative/dspark_components/dspark_planner.py)。[发布范围](../../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28)。

[Dec 10 correction to the timeline](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L332-L336) 修订了[open offline engine](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/README.md#L1-L4)的时间线。开 `DEEPINFER_ZERO_OVERHEAD_SCHEDULING` 时[the worker](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/worker.py#L114-L162)在 N 前向后处理 N−1，采样前等长度修正。[Disabling it](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/worker.py#L188-L195)则同步并处理当前步。

</details>

### NVIDIA TensorRT-LLM 为什么在第一步前就拒绝更长的草稿

[TensorRT-LLM #23092](https://github.com/NVIDIA/TensorRT-LLM/pull/23092) 为分离部署的 D 端接通 GLM-5.2 DSA、DeepSeek-V4 的稀疏 KV 卸载与单模型 MTP-Eagle。按[主线能力边界](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/docs/source/features/sparse-attention.md#L336-L355)，只看固定深度、单束、线性链。vanilla MTP、Eagle3、动态树、变长回退和 PP 等会被拒绝。下文用 D 表示单请求的固定草稿深度，避免与每行的稀疏 top-k 混淆。

每个 query 的历史访问可以互不重叠，容量按整窗的最坏读取量预留。平均接受长度下降也不能使超限配置通过启动检查。

<details>
<summary>NVIDIA 稀疏 KV 的读写、GB300 容量反例与性能图限制</summary>

- **读历史。** [KVCacheManagerV2](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tensorrt_llm/_torch/pyexecutor/kv_cache/kv_cache_manager_v2.py#L3836-L3850) 分开估计每请求 `1+D` 个 query 和在途写入。每个 query 的 top-k 选集可能互不重叠。若每行选 `k` 个历史单元、在途单元为 `F`、每页 `P` 个单元，至少需要 `ceil(((1+D) × k + F) / P) × P` 个条目。平均接受几个并不改变本轮最坏的读集合。
- **写本步。** [`prepare_sparse_write_indices`](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tensorrt_llm/_torch/attention/backends/sparse/offload.py#L1478-L1500) 按 `[batch, buffer, in-flight unit]` 预留并保护写入位置。取历史可以和写入重叠。随后[按 `sparse_batch_rows` 和 `new_tokens_lens`](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tensorrt_llm/_torch/attention/backends/sparse/offload.py#L1085-L1138)只推进真实请求留下的前缀，设备先推进供下轮读，主机随后追上。[回收未用槽](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tensorrt_llm/_torch/pyexecutor/kv_cache/kv_cache_manager_v2.py#L15369-L15393)时要按该步原来分配的宽度核算，不能用已经写入下一步的宽度。
- **判定怎么修。** [容量检查](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tensorrt_llm/_torch/pyexecutor/kv_cache/sparse_offload_memory.py#L710-L758)区分配置申请不足和设备 resolve 上限不足。按[上游 CPU 用例](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tests/unittest/_torch/attention/sparse/test_sparse_offload_mtp_kernels.py#L334-L370)复算 GLM 的 D=6，`k=2048、F=19、P=32`，需要 14,368 项。`gpu_cache_factor=0.8` 只申请到 11,488，若硬件容得下可提高该系数。但 GB300 用例的上限 13,872 向下取整页只剩 13,856，系数再大也无效，要减 D。D=7 时为 16,416 对 13,024。因此，PR 图中 D=6、7 两个历史 offload 配置在合入版会启动失败。相反，每行选 3 个、两行、在途 2 个、每页 8 个时，0.8 也能靠取整满足要求。

**怎样读性能图。** 同一 PR 的 GLM-5.2 NVFP4 在 GB300 单机，P 端 TEP2、D 端 DEP2，FP8 KV，关闭块复用，开启重叠调度和 CUDA 图。LongBench-v2 32K 输入、160 输出。offload 峰值 3,784 tok/s/GPU 出现在 D=2，常驻峰值 1,644 在 D=6。仅看 D=2，两边可容纳的请求数就有 182 对 40，KV 显存比例也分别为 0.95 与 0.9。这组峰值回答不同容量下的稳态 decode 上限。要拆解卸载代价，还需固定 D、并发和显存比例，另查传输重叠。

</details>

### 从公开部署和小型实现校对口径

读厂商结果时先确认逐位置条件。上一位已经通过时的下一位接受率，不能直接当作所有请求轮次中的通过比例。

<details>
<summary>昇腾 DSpark 条件概率、火山引擎与面壁配置、Apple MLX 的两份缓存</summary>

**华为昇腾，逐位置的条件到底是什么？** [昇腾 DSpark 训练与评测报告，表 2–4](https://www.hiascend.com/activities/dynamic-news/792) 在 A3 评测 DeepSeek-V4-Flash（Preview），greedy、每步 5 个草稿。GSM8K 的 `[0.937,0.914,0.899,0.887,0.878]` 以**前面都接受**为条件。最后一位通过的联合概率要五项相乘，约 0.600。对各位置的累积乘积求和再加 1 得 4.846，和表中 4.845 的差异在原比率的舍入范围内。若每轮固定提出并送验 5 位，vLLM 日志的末位口径对应 0.600。该草稿在 MT-Bench 的平均接受长度 3.154，低于官方草稿 3.347。含 prefill 的并发 1 GSM8K 时延加速为 2.27×，并发 48 的五集平均吞吐加速为 1.38×。该报告没有公开客户服务的完整验证与调度路径。

**火山引擎，MTP 为什么用 EAGLE 参数？** [GLM-5.4-FP8 双机配方](https://docs.volcengine.com/docs/gpu/gpu-deploy-glm-5-4-model?lang=zh) 用 SGLang、TP16、DSA 的 `flashmla_sparse`、FP8 E4M3 KV，上下文上限 8,192、最多 2 个运行请求，关闭 prefill 和 decode CUDA 图。其 MTP 参数为 `--speculative-algorithm EAGLE --speculative-num-steps 3 --speculative-eagle-topk 1 --speculative-num-draft-tokens 4`。对照 [SGLang 的 MTP 入口](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/docs/docs/advanced_features/speculative_decoding.mdx#L475-L485)与[单链参数归一化](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/arg_groups/speculative_hook.py#L2054-L2063)，top-k=1 时宽度按步数加一。按配方做对照可在两端一起去掉这四项，其余参数相同，先看基线和提议计数差异。这里能核实的是指定镜像的部署参数，镜像与上游 SHA 的对应关系、托管端点策略及独立加速比仍未知。

**面壁 / OpenBMB，同一权重如何跨引擎对齐？** [MiniCPM5-15B-A2.5B 配方](https://github.com/OpenBMB/MiniCPM/blob/29148046773a8a083a690323479c9636fbdffc4e/docs/deployment/minicpm5-15b-a2.5b/vllm.md#L3-L10)使用 vLLM ≥0.35.0，先看[同一服务请求前后的 `vllm:spec_decode_` 增量](https://github.com/OpenBMB/MiniCPM/blob/29148046773a8a083a690323479c9636fbdffc4e/docs/deployment/minicpm5-15b-a2.5b/vllm.md#L31-L50)。[DSpark 调参指南](https://github.com/OpenBMB/MiniCPM/blob/29148046773a8a083a690323479c9636fbdffc4e/docs/deployment/minicpm5-15b-a2.5b/dspark.md#L7-L26)给出纯目标和上限 2、4、7 的起点。MLX-VLM 的 block size 8 含一个目标位置，SGLang 配方从草稿配置取块宽。若无独立上限，只比开关。即使减少返回列数，块草稿仍可能算完整块。

**Apple MLX LM，用几十行代码看为什么两份缓存回退量不同。** 在 [Apple Silicon 本地推理工具 MLX LM](https://developer.apple.com/videos/play/wwdc2026/233/) 中，[`speculative_generate_step`](https://github.com/ml-explore/mlx-lm/blob/bd0c171d51c5791b9640688ae23b915cf3fdf4b5/mlx_lm/generate.py#L632-L673) 直接比较目标和草稿各自选出的 ID，首处不同就停止接受。这里只对照状态，不套用前面的 `p/q` 检验。[检查目标缓存可裁剪](https://github.com/ml-explore/mlx-lm/blob/bd0c171d51c5791b9640688ae23b915cf3fdf4b5/mlx_lm/generate.py#L553-L557)后，[`_rewind_cache`](https://github.com/ml-explore/mlx-lm/blob/bd0c171d51c5791b9640688ae23b915cf3fdf4b5/mlx_lm/generate.py#L608-L610) 对 3 个草稿、接受 1 个的情况，目标裁掉 2 个，草稿只裁掉 1 个。原因是产生最后一个草稿时还没用它做过下一次前向。若全收，下一次喂给草稿的输入要补上最后一个草稿和新奖励 token。可直接对照开头的 `x a b c`，检查[各层裁剪能力](https://github.com/ml-explore/mlx-lm/blob/bd0c171d51c5791b9640688ae23b915cf3fdf4b5/mlx_lm/models/cache.py#L115-L135)。

</details>

**从产品报告能确认到哪一步？** [Cursor 与 Fireworks 的历史案例](https://cursor.com/blog/instant-apply) 在整文件改写中用确定性算法提出很可能不变的代码，按重写字符数与总时延评价。这个案例说明提案器可以利用业务结构。报告未公开线上逐请求预算与状态实现。

<details>
<summary>模型侧 · MiniMax M4 训练锚点、腾讯 Hy4 共享 KV 与变长验证</summary>

**MiniMax M4 · where does the next draft start?** The [December 2026 report, ``2.4.3, 6.4.2 and Fig. 27](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf) describes the switch from pretraining MTP to a five-layer DSpark at the 1M-context stage. Draft gradients stop at the backbone. Uniform supervision misses many block starts caused by actual rejections. In coding RL, frozen-draft expected acceptance length (including bonus) fell from 4.42 to 4.23 across the first and last ten steps. Uniform joint training tracked it closely. Replaying rollout anchors at the same anchor budget kept EAL at 4.4–4.6. Fig. 27 measures adaptation during RL, with no serving TPS comparison. [M4 system map](../../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04).

**腾讯 Hy4。** [DFly2](https://github.com/Tencent-Hunyuan/Hy4/blob/9d7fb8677529acef64e6dd6a7332ad077f6b126c/README.md#L249-L255) 复用目标 KV，每个对应层用至多 2,048 个 DSA 选中位置。[vLLM v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/speculative_decoding/dfly.md#L51-L58) 文档支持 P/D 共享 KV，排除自适应验证。主线 [#77117](https://github.com/vllm-project/vllm/pull/77117) 为 [HY4 and HY4 Flash on NVIDIA](https://github.com/vllm-project/vllm/blob/3392ed8b167c9afae37b7325d24c8cb2b3eb9206/docs/features/speculative_decoding/dfly.md#L59-L69) 接通 `method="dfly"` 与 `enable_adaptive_verification=true`，以[变长元数据](https://github.com/vllm-project/vllm/blob/3392ed8b167c9afae37b7325d24c8cb2b3eb9206/vllm/models/hy_v4/nvidia/flashmla_sparse.py#L498-L508)和[混合 FP8 分支](https://github.com/vllm-project/vllm/blob/3392ed8b167c9afae37b7325d24c8cb2b3eb9206/vllm/models/hy_v4/nvidia/flashmla_sparse.py#L78-L85)避免按等长重排。HY4 MXFP4、8×H20、TP8、K5、B32，每种模式两次，生成 558.5→572.9 tok/s。GSM8K 检查用 B96。

</details>

<details>
<summary>服务侧 · AMD 合成接受长度、AWS 编译宽度冲突与 Fireworks 端点整体时延</summary>

**AMD MI355X。** [12 月 10 日 ROCm 报告，表 1 和 2.2](https://rocm.blogs.amd.com/software-tools-optimization/spec-decode-ultraquant/README.html)在单卡 Qwen3.8-27B、DSpark K7 上比较 FP8 和打包 4 位 UltraQuant 验证。宽度 8 时 FlyDSL 一次复用各 KV tile。AgentX 用合成 token，按**各自**的 SPEED-Bench 编码接受长度 3.6383 与 3.6763 回放。C32 输出 302.5→349.3，C40 为 209.1→327.8 tok/s，各一次 600 秒，两组增并发都变慢。草稿 KV 也从 FP8 改为 BF16。测试用 PR 构建，[MTP 验证核](https://github.com/vllm-project/vllm/pull/67327)已合入，[DSpark 集成](https://github.com/vllm-project/vllm/pull/69606)仍在审。[昇腾 A3 W4A8 分离配方](https://github.com/vllm-project/vllm-ascend/blob/ef59ea5423d9bf558df8d192fc90477c8e6b407c/docs/source/tutorials/models/DeepSeek-V4.1-Flash.md#L1450-L1465)可仅在 D 端合成 4.4 的接受长度。两者都不测自然接受率。

**AWS Trainium2。** [报告图 3–5](https://aws.amazon.com/blogs/machine-learning/accelerating-decode-heavy-llm-inference-with-speculative-decoding-on-aws-trainium-and-vllm/)在 Trn2、T=0 比较 Qwen3-32B 单独生成与融合 Qwen3-1.7B 提案。重复提示端到端延迟下降，开放提示两组均约 45 ms/token。[示例命令](https://github.com/aws-neuron/aws-neuron-eks-samples/blob/d3e32f2c29854c6ec5a6ffaf809d9a5a0ee87758/speculative_decoding_trn2_vllm/README.md#L385-L398)同报告为 K7 融合编译，[部署清单](https://github.com/aws-neuron/aws-neuron-eks-samples/blob/d3e32f2c29854c6ec5a6ffaf809d9a5a0ee87758/speculative_decoding_trn2_vllm/qwen-sd-vllm-deploy.yaml#L39-L66)却指定 K15 和 STEPS15 产物。要同时查编译形状与启动参数。

**Fireworks。** [DeepSeek V4.1 Flash 1017 Ultra-fast](https://fireworks.ai/blog/ultra-fast-now-generally-available) 用原生草稿与目标验证，同时更换 KV 布局、并行和 P/D 方式。mini-swe-agent 并发 2，提示缓存按会话绑定，8 道较难的 SWE-bench Verified 题两边都解出，相对标准 serverless，模型等待 14.8→6.0 分钟。结果覆盖整个端点，未给提案器消融或验证预算。

Read [DeepSeek](../../organizations/DeepSeek.md), [MiniMax](../../organizations/MiniMax.md) and [Tencent](../../organizations/Tencent.md) for model-native MTP, draft paths and engine integration. Track implementation changes in the upstream speculative-decoding code, especially verification and hybrid state handling.

</details>

回到[固定平台](platform.md#固定平台实验)时，先重放一个首拒和一个全收样本，核对下一轮输入、有效缓存与 logits。再用相同到达流观察从低并发到饱和时，谁先发生变化——真实送验行数、图档、每轮墙钟，还是客户端拿到的 token 数。
