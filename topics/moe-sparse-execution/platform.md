<a name="moe-与稀疏执行实验平台"></a>

# MoE 与稀疏执行 · 组织与固定平台

[← 专题入口](../moe-sparse-execution.md) · [工业实现](industry.md) · [研究问题与论文](papers/README.md)

[专题索引](../README.md) · [同题对照](papers/README.md#同题对照) · [问题速查](papers/README.md#问题速查)

固定路由，重算每个 rank 的有效行、补齐行与收发矩阵。 [版本、设备与记录方法](../README.md#固定实验平台)

**先复算一条负结果。** 双 910B2 的一轮[历史筛选](#双卡-ep-筛选与请求配对)中，TP2+EP2 相对 TP2 有 10/12 格输出吞吐下降。384 对输出都等长，却只有 27 对 token 序列完全一致。两组用卡和时段不同。先做同卡重测，再固定逻辑路由解释某一层的差异。

| 手边的条件 | 先做什么 | 应交付的证据 |
|---|---|---|
| 只有 CPU | [检查归并](#cpu-复现一次分发和归并) → [复算双卡筛选](#组织资源--公开-mod) → [重放两次热点](#用两个窗口检验放置) | 逐请求配对、吞吐分母、放置前后收发清单与下一窗负载 |
| 两张 910B2 | [启动 TP2 与 EP2](#固定平台实验) → [跟一层到归约](#从路由走到最后一次归约) → [检查 EPLB](#观察重排何时生效) | 同步后的长度、实际通信、每专家行数、最晚可消费时刻和映射版本 |
| 有长上下文或混合模型 | [分开验证两种稀疏注意力](#稀疏注意力的两条路径) | 选中的历史位置、真实读回量、输出误差与任务质量 |
| 准备升级或换平台 | [升级前后逐项核对](#上游与跨平台资料) → [跨平台复现实验](#跨平台复现实验) | 固定输入和拓扑，先核对分支与计数单位，再比较耗时 |

本文的**本地复核**只含公开记录的离线复算、CPU 测试与源码分支检查。各项目的设备结果均注明原始条件。下面的设备命令是待验证步骤，本轮未启动推理服务或设备实验。引用的主线快照与 PR 状态核至北京时间 2027-01-01。

**按现象定位**　[EP 后吞吐下降](#双卡-ep-筛选与请求配对) · [卡在取计划](#后台计划与前台等待) · [没有快照](#把动态重排与固定放置拆开) · [两条流没有重叠](#a2-和-a3-在等什么) · [950 回退](#换到-950-时先看硬件组与驻留槽) · [负载统计与接收数不符](#sglang-的分派和有效计数)

<a name="固定版本源码"></a>

## 910B2 上的执行路径

### 固定平台实验

[固定实验平台](../README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

**910B2 双卡打开 EP，哪一步变了？** 以 A2、TP2、DP1、PCP1、PP1、无 LoRA 为例，只切换 `--enable-expert-parallel`。[vLLM 的 MoE 并行配置](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/config.py#L1189-L1235)把 DP × PCP × TP 展平。不开 EP 时两个 rank 分片计算同一专家，开启后 routed FFN 的 TP 变成 1、EP 变成 2，各卡持有完整专家。用 [linear 映射](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/expert_map_manager.py#L62-L84)、256 个专家且无冗余，预期每卡 128 个。两组都可显示 `ALLGATHER`，但权重分片和放置已变。核对本地专家表、权重形状与实际 collective，不能把整步差值直接归给通信。

**最短路线。** 无设备时先跑[下方 CPU 算例](#cpu-复现一次分发和归并)，确认映射和权重一致。有设备时先用同一对物理卡、同一模型和请求做下面两组。第一轮查路径，第二轮独立采 trace，正式计时去掉采样、DEBUG 和 profiler。按[单变量对照](#怎样判断改动值得保留)区分链路、偏斜、算子与重叠。

#### 先跑一格小负载

小负载用 Qwen3.5-35B-A3B BF16，eager、MRv1、并发 8，预热 8 条，正式 32 条，每条输入 512、输出 128。每组都应成功 32 条，成功输出合计 4,096 token。先看有没有短输出、失败或分支回退。

<details>
<summary>双卡命令 · 核对环境，在两个终端分别启动服务和客户端</summary>

[Core 提交](https://github.com/vllm-project/vllm/tree/5df63a7203cdb9328d824a27b682e77c7b9928be) · [插件提交](https://github.com/vllm-project/vllm-ascend/tree/24487f4f48ee99cf45d86d1c504e645549b8c1ef) · [设备识别](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L58) · [配套软件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L24-L26)。结合[Core 的 Python 要求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/pyproject.toml#L23-L35)，固定版用 Python 3.11 或 3.12、CANN 9.2.1、PyTorch 2.10.0、torch-npu 2.10.0.post7、Triton Ascend 3.6.0.post2。910B2 属于 A2，950 属于 A5。每轮保存权重与 tokenizer 的 revision、两个仓的提交和未提交改动、镜像、驱动、算子包、物理卡及 HCCS 拓扑、CPU 亲和性、KV 块数和图档位。更换一项后重跑原生基线。

下例在两张已分配、显存足够的 910B2 上使用本地 Qwen3.5-35B-A3B BF16 文本路径，先用 eager 和 MRv1 看调用，再单独切图或 MRv2。小批请求只确认路径，和下文历史 Small 的图模式与输入不同。分别在两个终端设置同一个 `MODEL` 与 `ARM`，每次测完退出自己的服务再启动下一组。压测用单独目录，复测更换 `RUN`。

```bash
export MODEL=/path/to/Qwen3.5-35B-A3B
export ARM=tp2 RUN=r1                   # 第二组改为 ARM=ep2
export ASCEND_RT_VISIBLE_DEVICES=0,1    # 按实际分配修改
python3 -m pip show vllm vllm-ascend torch torch-npu
npu-smi info
vllm serve --help=all | grep -E 'expert-parallel|eplb|profiler-config|async-scheduling'
```

**服务端**按[并行参数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1269-L1326)、[runner 选择](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L703-L739)和[日志级别](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/logger.py#L333-L352)检查最终生效值。若容器有预设插件或 EPLB 参数，先在独立环境恢复原生配置。

```bash
set -o pipefail
unset DYNAMIC_EPLB EXPERT_MAP_RECORD
export VLLM_USE_V2_MODEL_RUNNER=0 VLLM_LOGGING_LEVEL=DEBUG
ep=()
case "$ARM" in
  tp2) ;;
  ep2) ep=(--enable-expert-parallel --expert-placement-strategy linear) ;;
  *) exit 2 ;;
esac
vllm serve "$MODEL" --host 127.0.0.1 --port 8010 --language-model-only \
  --dtype bfloat16 --tensor-parallel-size 2 --data-parallel-size 1 \
  --pipeline-parallel-size 1 --max-model-len 4096 --max-num-seqs 32 \
  --max-num-batched-tokens 4096 --gpu-memory-utilization 0.85 \
  --no-enable-prefix-caching --no-async-scheduling --enforce-eager \
  --seed 20261023 "${ep[@]}" 2>&1 | tee "$ARM-$RUN.log"
```

**客户端**等 `/health` 就绪，固定[随机请求长度与种子](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1885-L1908)，在[并发上限](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1631-L1643)内尽快发出，`--random-range-ratio 0` 固定长度（本版要求该值小于 1）。另存[原始响应、错误和分位数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1732-L1754)。此处每组 32 条，P99 只作排障提示。

```bash
export VLLM_USE_RUST_BENCH=0 PYTHONHASHSEED=0
curl -fsS http://127.0.0.1:8010/health &&
vllm bench serve --backend openai --base-url http://127.0.0.1:8010 \
  --model "$MODEL" --tokenizer "$MODEL" --dataset-name random \
  --random-input-len 512 --random-output-len 128 --random-range-ratio 0 \
  --seed 20261023 --temperature 0 --ignore-eos --num-warmups 8 \
  --request-rate inf --max-concurrency 8 --num-prompts 32 \
  --percentile-metrics ttft,tpot,itl,e2el,client_queue_time \
  --metric-percentiles 50,95,99 --save-result --save-detailed \
  --result-filename "$ARM-$RUN.json"
```

</details>

<details>
<summary>结果 JSON 与独立 trace · 分清客户端等待、CPU 下发和设备完成</summary>

**怎么看结果。** 打开[详细 JSON](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1280-L1302)，核对 `completed=32`、`failed=0`、`errors` 和逐请求 `input_lens`、`output_lens`。分别看 `queue_times` 与 `ttfts`，再按[成功请求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L602-L638)算 `(latency − TTFT) / (output_len − 1)`，输出不满两枚 token 时跳过 TPOT。后端未提供长度时会重新分词，SSE 可能一次带来多个 token，ITL 样本数不一定等于输出长度减一。保存的是生成文本，[缺少完整的输出 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2380-L2407)，逐 token 比对请用下文的冻结客户端。

检查服务日志中的 [`MoE comm method selected`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L443-L452)、`is_draft_model`、`policy`、`method`、`num_tokens`、`mc2_capacity`，排除启动 profile、dummy、捕图和预热步。若日志只有启动阶段打印，不能拿它代替业务步。用 worker 内实际加载的模块路径、runner 类型和[当步的 `_EXTRA_CTX.moe_comm_type` 枚举与 `type(_EXTRA_CTX.moe_comm_method)` 实例类型](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L167-L181)补证。参照 [A2 阈值单测](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/test_ascend_forward_context.py#L276-L314)在匹配的 Ascend 测试环境运行 `python3 -m pytest -q tests/ut/test_ascend_forward_context.py -k select_moe_comm_method`，它替换了设备依赖，只检验选择器。

**另跑一次 trace。** 服务命令追加 `--profiler-config '{"profiler":"torch","torch_profiler_dir":"./trace-ep2-r1","torch_profiler_with_stack":false}'`，每组换路径。客户端追加 `--profile`，缩到几条短请求。也可在预热后手动 POST `/start_profile`，发送一批，再 POST `/stop_profile`，两套控制只用一套。[未配置时端点返回 404](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L51-L68)，[Ascend 的 Level1 采集](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L36-L76)与 `msmonitor_use_daemon` 互斥且不记录算子实参。若只有 `*_ascend_pt` 原始目录，按[解析指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L88-L112)将实际目录传给 `torch_npu.profiler.profiler.analyse`。在 [`ASCEND_PROFILER_OUTPUT`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L99-L115) 用 `step_trace_time.csv` 找慢步，按 `kernel_details.csv` 过滤 MoE 和 HCCL，再在 `trace_view.json` 对齐 CPU 下发、NPU stream、event 与下一层。路由 ID、权重、物理表要另外采样，正式计时关闭调试日志、采样和 profiler。

**核算吞吐。** [固定版汇总函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L744-L752)以 `duration` 为分母。只有成功请求计入已完成量。逐个核对 `total_output_tokens / duration`、`(total_input_tokens + total_output_tokens) / duration` 和 `completed / duration`，分别对应输出 tok/s、总 tok/s 与成功请求/s。诊断用的 `queue_times` 是客户端排队，不替代引擎调度等待。若 `output_len ≤ 1`，[此版本](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L623-L639)在 TPOT 分布中跳过，在 goodput 的 TPOT 检查里按 0 处理。短输出要另报，不能让它们掩盖解码退化。

</details>

#### 从路由走到最后一次归约

保存[组成员](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2291-L2317)和 `(worker, 全局 rank, TP/DP/EP 组内序号, 物理卡, 主机, NUMA, 链路)`，再沿[工业页的手算例](industry.md#双卡上一个-token-怎样回到原位)逐项对齐。

1. 取同一层、同一微批的有效 token、逻辑 top-k 与权重、物理映射及版本。普通路由无丢弃时，总分配数为有效 token 数乘 k。同一批被多个 rank 看见时只数一次，去掉图填充与另行拼接的共享行。
2. 双卡示例确认关闭 MoE 序列并行时，两卡输入相同，按本地专家筛选。用 [group_list](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L419-L454) 还原每组 M，对照[两次 GMM 间的激活](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_mlp.py#L69-L79)。只量本地排列不会看到全部通信。
3. 沿 [runner 的相加与裁剪](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/fused_moe.py#L211-L242)找到[当步最后的归约](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/register_custom_ops.py#L153-L181)。让各 rank 对齐起点，记录到下一层可读的时间，取最晚完成者。不能把各段在不同卡上的最大值相加。

<details>
<summary>逐断点记录 · 门控、映射、MC2 容量、收发计数和加权参考</summary>

从 [Qwen3.5 的稀疏 MLP](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/qwen3_5.py#L169-L182)进入 [Qwen3NextSparseMoeBlock](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/qwen3_next.py#L223-L277)。`self.experts` 的 `router_logits` 参数在这里可以还是 hidden states。顺着 [Ascend 的内部 gate](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/fused_moe.py#L456-L521)找到真正的投影，再在 [BaseRouter](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/router/base_router.py#L287-L305) 的 `_compute_routing` 返回后、`_apply_eplb_mapping` 前采一份逻辑 ID 与权重。到 [AscendRoutedExperts](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L627-L680) 末尾再取最终 ID，注意共享专家拼接、强制均衡和 profile 的随机覆盖。即使逻辑选择相同，后一次计数也可能不同。

**通信分支。** [入口](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L419-L453)先判 EP 关闭或组大小为 1（`ALLGATHER`），再判多 rank EP 配 LoRA（`ALLTOALL`）。其余按 [SoC 策略](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L295-L326)选择。[A2 普通 MC2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L312-L330)要求 `ep_world_size = world_size_across_dp // PP` 至少为 16、`num_experts // ep_world_size <= 24`，且 token 数未给出或不超[初始化容量](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L258-L289)，否则回到 `ALLGATHER`。这条 A2 分支没有 A3 的融合优先判断。保留日志里的 policy、method、num_tokens 和 mc2_capacity。

**边界示例**　假设 EP16、384 个专家、容量 256。MRv1 [先按执行模式对齐](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L3697-L3723)，[正常跨 DP 同步](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L876-L892)取各 rank 填充长度的最大值。DP2 的两个 rank 同步前输入从 `[192,256]` 变为 `[192,264]`，即使首个 rank 的输入没变，A2 也从 MC2 切到 ALLGATHER。若仍为 256 但有 400 个专家，每卡 25 个也不走 MC2。满足[跳过同步条件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L1332-L1389)的 KV 消费端不套用此例。

**怎样复查一层的计时和计数？** 固定权重、top-k、有效行数和图档位，先在同一放置下回放均匀与热点分配，再恢复真实路由。逐 rank 记录每专家的行数、分组 GEMM 和最后完成时间。

| 观测位置 | 如何区分耗时与计数 |
|---|---|
| 逻辑选择 → 物理放置 | [vLLM 的 capture_fn](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/router/base_router.py#L287-L305)在映射前只接收逻辑 ID，重放还要另存 top-k 权重。在 `bias_vl` 为空且[分组或 top-k 形状不满足](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/router/fused_topk_router.py#L122-L154)时，融合路由回退到父类。随后核对 [MRv2 的物理映射](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_fused_moe.py#L75-L107)或 [MRv1 的 log2phy](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L636-L680)。固定版 `enable_force_eplb` 用[确定性轮转](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/force_eplb.py#L110-L144)覆盖 ID，不能用来验质量。下文可调峰均比来自后续版本。 |
| `ALLGATHER` → 最后一次归约 | [prepare](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/prepare_finalize.py#L373-L399)按 MoE sequence parallel 分流。启用时核对 [EP all-gather 与 reduce-scatter](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/register_custom_ops.py#L56-L129)。关闭且 DP=PCP=1 时，[prepare](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/prepare_finalize.py#L452-L483)跳过这两个组的收集，[本地 dispatch/combine](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L419-L464)按 expert map 将非本地专家的路由权重置零，再按逆排列加权还原。计时还要包括[输出侧的 TP all-reduce](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/register_custom_ops.py#L153-L171)。按 rank 记录每次收集的激活、路由分数和可选尺度。每份输入按含填充的 `numel() × element_size()` 算字节数，链路实传量另测。 |
| MC2 → combine | [dispatch_v2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L242-L275)返回逐专家负载和单独的 `ep_recv_counts`。后者随辅助信息传给 [combine_v2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L305-L349) 的 `ep_send_counts`。对照 [group_list_type](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L56-L65)，1 直接读行数，0 先差分前缀和。逐专家行数用于解释 GEMM 的 M，跨卡字节另取链路计数。 |
| `ALLTOALL` → 两次变长交换 | [预处理](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L643-L686)统计每源发往各目的的 `input_splits` 和每目的从各源收到的 `output_splits`。逐对检查 `send[i,j] = recv[j,i]`，保留零行 rank。再查[可选 scale 交换与 token 交换的等待](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L509-L549)，W8A8 LoRA 还可能保留浮点激活到本地 GMM 前。[反向交换](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L586-L605)调换 splits，恢复源序再归并。固定版[一个 dispatch 用例显式跳过](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/ops/test_token_dispatcher.py#L1021-L1046)，不要把整套测试的绿色状态当作跨卡验证。 |

**先做数值自检。** 对标准输出加权的 routed 分支，令一个 token 选中两位专家，输出分别为 2、6，权重 0.75、0.25。期望 3，漏乘得 8，重复乘得 1.5。再加入乱序、一个空专家、一个全空来源和重复目的地，检验逆排列、有限值、scale 与 token 行一一对应，和按逻辑专家逐项计算的参考对齐。模型若在输入端乘权，按其[实际乘权位置](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L150-L175)建立参考。共享输出单独算并只加一次。

按 rank 保存 `请求/步/层、P/D/verify、有效 token、填充长度、逻辑 ID 与权重、物理 slot→expert 表及版本、每专家 M、源×目的矩阵、收发字节、首个可算时刻、最后归并时刻、规划等待、权重和 scale 迁移字节、提交层数、可用 KV 块`。对 ALLGATHER 后的重复路由表，按原始 token 所有者去重。无丢弃且每 token 固定选 k 个 routed 专家时，每层有效行之和应等于有效 token 数乘 k。所有 rank 都参与的最迟完成点才是下一层的约束，跨机要先校准时钟。

</details>

#### CPU 复现一次分发和归并

**先用标准库检查两张卡的部分和。** 两条路由的权重随原 token 保留。第二次把专家 3 和 131 的槽及权重对调。两条分配都落在卡 1，结果应不变。再故意只移动映射，验证会读错权重。

```python
from math import isclose

routes = [(3, .75), (130, .25)]
values = {3: 2, 130: 6, 131: 10}     # 仅列会访问的专家输出
shared = [.2, .3]                     # 已做共享门控的 TP 部分和

def layer(slot_of, weight_at):
    local, rows = shared.copy(), [0, 0]
    for expert, w in routes:
        slot = slot_of[expert]
        rank, offset = divmod(slot, 128)
        rows[rank] += 1
        local[rank] += w * values[weight_at[128 * rank + offset]]
    return rows, sum(local)

old = list(range(256))
new = old.copy()
new[3], new[131] = new[131], new[3]
for weights in (old, new):
    slot_of = {expert: slot for slot, expert in enumerate(weights)}
    counts, result = layer(slot_of, weights)
    print(counts, result)
    assert isclose(result, 3.5)
    # 另测两个独立来源，每条分配发送一行
    send = [[0, 0], [0, 0]]
    for src, ids in enumerate(([3, 130], [8, 9])):
        for e in ids:
            send[src][slot_of[e] // 128] += 1
    recv = list(zip(*send))
    remote = send[0][1] + send[1][0]
    # 此处每个源恰好只有一个 token，跨卡目的也只有一个
    copies = sum(send[i][1-i] > 0 for i in (0, 1))
    assert copies == 2
    print(send, list(map(sum, recv)), remote, remote * 4096 * 2 // 1024)
assert isclose(layer(slot_of, old)[1], 9.5)   # 新表配旧权重
```

- 第一个 token 的本地行数 `[1,1] → [0,2]`，两次都返回 3.5。新表配旧权重得到 9.5，分配数仍然守恒。
- 另算[两个独立来源](industry.md#双卡上一个-token-怎样回到原位)的变长交换。旧表下 rank 0 按 `[1,1]` 发、按 `[1,2]` 收，回程调换这两个列表。换表后目的行数 `[3,1] → [2,2]`，远端分配 `3 → 4`，逐分配发送时单程 24 → 32 KiB。若同一 token 发往同一目的地只发一次，两组均为 16 KiB。这里只算激活载荷，没有测量链路。

<details>
<summary>PyTorch 分组计算 · 空来源、空专家、两张放置表和故意错位的权重</summary>

无需设备和模型，仅需 CPU 版 PyTorch。四个 token，top-2，三个 rank 各两个物理槽，rank 2 不发送任何 token，但能接收并计算。先逐路由算 SwiGLU 参考，再按物理槽重排并成组计算。故意让输出权重漏掉相同的排列，作为应当检出的错误。

```bash
python3 -B - <<'PY'
import torch
from torch.nn.functional import silu

torch.manual_seed(17)
x = torch.randn(4, 3)
gate, up = torch.randn(2, 6, 3, 5)
down = torch.randn(6, 5, 3)
src = torch.tensor([0, 0, 1, 1])
ids = torch.tensor([[0, 1], [3, 2], [1, 4], [0, 3]])
p = torch.tensor([[.7, .3], [.8, .2], [.9, .1], [.6, .4]])

def f(z, e):
    return (silu(z @ gate[e]) * (z @ up[e])) @ down[e]

ref = torch.stack([sum(p[t,j] * f(x[t], ids[t,j]) for j in range(2)) for t in range(4)])
token = torch.arange(4).repeat_interleave(2)
for layout in ([0,1,2,3,4,5], [0,2,1,4,3,5]):
    phys = torch.tensor(layout)                 # 物理槽 -> 逻辑专家
    slot = phys.argsort()[ids.flatten()]
    pairs = 3 * src[token] + slot // 2
    send = torch.bincount(pairs, minlength=9).view(3,3)
    order = slot.argsort(stable=True)
    groups = torch.bincount(slot, minlength=6)
    rows = x[token[order]].split(groups.tolist())
    out = torch.cat([f(z, phys[s]) for s,z in enumerate(rows)])
    def combine(weights):
        return torch.zeros_like(x).index_add_(0, token[order], out * weights[:,None])
    result = combine(p.flatten()[order])
    torch.testing.assert_close(result, ref, rtol=1e-5, atol=1e-5)
    assert not torch.allclose(combine(p.flatten()), ref)
    print(send.tolist(), groups.tolist(), (send.sum()-send.trace()).item())
PY
```

本地两种放置都通过 FP32 参考，权重错位都被检出。`send` 按行读来源、按列读目的。两次目的行数从 `[4,3,1]` 变为 `[3,3,2]`，跨 rank 分配数从 5 变为 4。两次 rank 2 都要参加，专家 5 均为空组。这里每条路由展开一行，只模拟行置换、分组和加权。若后端会合并同一 token 到同一目的地的多条路由，应再按 `(源, token, 目的)` 去重统计传输行，不能把 5 与 4 直接乘 hidden 当网络负载。

</details>

#### 分辨小矩阵和流间等待

先量本地 GMM，再恢复收发和共享专家。固定同一组路由，分别记主流何时发出、共享流何时产生结果、主流何时等待完毕。能早发但不能早读时，优先查共享流的最后一段。

<details>
<summary>只改每组 M 或共享流开关 · 看 GMM2 前的事件和归约后的等待</summary>

- **分组 GEMM。** 用 [dispatch → MLP → combine](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_comm_method.py#L150-L194) 返回的 `group_list_type` 解释行数。非量化路径查 [gate/up](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L227-L242) 和 [down](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L290-L305) 的两次 `npu_grouped_matmul`。单卡先固定输入 dtype、权重、N/K、布局和总有效 M，只换每专家 M。例子中 32 个 token、top-2 共 64 行，若每专家独立对齐到 16，`[16,16,16,16]` 与 `[31,31,1,1]` 分别调度 64、96 行。16 是假设粒度，实际补齐要查所选 kernel。记录每次 GMM 时长、非空专家数、有效行与实调度行，再把相同分布放回完整 step。
- **共享支路重叠。** 用有独立共享专家的层，只切 `--additional-config '{"multistream_overlap_shared_expert":true}'`。先核[配置是否被关闭](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_config.py#L811-L817)及[混合放置互斥](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_config.py#L1015-L1018)。[阶段事件单测](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/ops/test_fused_moe.py#L103-L107)区分 MC2 / AllToAll 在 dispatch 后就能释放共享激活，而 AllGather 等到 routed GMM2 前。沿[辅助流等待](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/shared_experts.py#L346-L372)到[输出汇合](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/shared_experts.py#L727-L774)，看两个分支的最后完成时间和下一层开始时刻。融合算子可能无中间事件，缺少必要事件也可能[直接报错](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/ops/test_fused_moe.py#L1365-L1407)。若两流交叠更长但汇合更晚，检查 Cube、带宽竞争或额外归约。不要把两个流上的 kernel 时长相加当作层时延。可从[双卡 DeepSeek-V3-Pruning 样例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/two_card/test_deepseek_multistream_moe.py#L22-L39)起步，运行 `python3 -m pytest -q tests/e2e/pull_request/two_card/test_deepseek_multistream_moe.py`。该样例只生成 5 个 token，无数值断言，仍需添加同图档位的单流对照。

</details>

#### 观察重排何时生效

固定版 A2 的两个 runner 都要零冗余。MRv1 先查规划队列，再查逐层迁移。MRv2 先确认本轮真的采到样本，再查全组就绪、权重提交与路由表刷新。零冗余能拆开同卡的两个热点，无法分摊一个专家自身的过载。先用[两个窗口](#用两个窗口检验放置)判断热点是否持续。

<details>
<summary>MRv1 与 MRv2 的采样差异 · 热度窗口、STAIR、有效掩码和前台等待</summary>

**EPLB 统计了谁，又在哪一步生效？** [官方指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L24-L66)要求 A2 的两种 runner 都设 `num_redundant_experts=0`。可用相同专家总数检验重排，不能照抄[四卡 W8A8 回归](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/four_card/test_qwen3_mrv2_eplb.py#L66-L95)的 4 个冗余槽。

- **MRv1**　用 `DYNAMIC_EPLB=true` 配合 `additional_config.eplb_config.dynamic_eplb=true`。按阶段采样时，[阈值](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L616-L619)是 `max_num_reqs × uniform_decode_query_len`，有跨 DP 元数据就取[各 rank 的最大填充长度](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L4669-L4685)，不超过阈值归入 decode。[主进程](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/eplb_updator.py#L79-L143)在热度窗口末唤醒规划器。当 `cur_iterations = expert_heat_collection_interval + algorithm_execution_interval − 1` 时，在 `forward_before` 调用 `block_update_q.get()`，下一步起每步处理一层。单列取计划阻塞与[等待 D2D、更新映射和权重](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/core/eplb_device_transfer_loader.py#L97-L122)的时间。设置 `expert_map_record_path` 时跳过后者，导出映射不能证明迁移生效。
- **MRv2**　开 EP 后用 `--enable-eplb` 和 `--eplb-config`。[配置检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1067-L1140)对[指南称会拒绝的旧环境开关](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L236-L246)告警并忽略，把同步请求改为异步，遇到通用权重卸载或预取则报错。Ascend [默认选 `stair`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_eplb.py#L283-L314)。[STAIR 的 `load_collection_phase`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L199-L225)按批次采样，[阶段判别](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/eplb.py#L21-L29)将含 prefill 的混批归入 prefill。
- **切换策略**　在 A2 上显式选[上游策略 `policy=default`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/eplb/policy/factory.py#L10-L16)，控制器[在过滤和标记新样本前返回](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/eplb.py#L93-L113)。另一处[写入新样本标志](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/eplb/eplb_state.py#L462-L475)依赖[仅 A5 分配的掩码状态](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/eplb/eplb_state.py#L295-L305)。即使[周期计数归零](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/eplb/eplb_state.py#L682-L695)，若全组新样本标志仍为假，常规重排会[跳过本轮](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/eplb/eplb_state.py#L569-L618)。对比两种策略前先查 `_has_fresh_recorded_load`、规划器调用次数和实际提交层数。
- **MRv2 异步提交**　按[各 rank 就绪](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/eplb/eplb_state.py#L659-L696)、[权重和映射提交](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_eplb.py#L730-L754)、[刷新路由表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_eplb.py#L845-L877)区分在途与已生效的层。启动时自动选择通信器，[任一 rank 缺少 HIXL 绑定或绑定类型不一致就选 Gloo](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_eplb.py#L204-L239)。HIXL 的 rank 0 日志中，`foreground_wait_ms` 累加前台等待上一轮就绪归约的时间，不能代替整次迁移耗时。

**同一 `ALLGATHER` 标签，计数来源可能不同。** MRv2 的[有效行重计开关](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/eplb.py#L11-L18)要求 [A5 的策略](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L355-L365)，用[源端掩码和物理 ID 重计](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/eplb/eplb_state.py#L125-L155)。A2 走[算子返回值](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L761-L788)，在[采样开启时累加本地物理专家行数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/eplb.py#L37-L59)。保留逐层去掉 padding 的源端路由，按当步映射汇总一次，与算子计数对照。两者不符时先查图填充、共享行与采样窗口。

**均衡度可以直接用来触发迁移吗？** 两层的 rank 行数为 `[8,0]`、`[0,8]`，合计看似均匀。vLLM [先逐层求均值和最大值再各自求和](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/eplb/eplb_state.py#L66-L71)，[日志](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/eplb/eplb_state.py#L596-L644)的 `balancedness = (4+4)/(8+8) = 0.5`，两层全空则记 0。打开日志也可能改变[采样时机](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/eplb/eplb_state.py#L697-L717)，两组保持相同设置。

STAIR 则逐层按[时间桶的样本数加权峰均比](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/eplb/policy/stair.py#L348-L377)，再取倒数。以单层为例，两个等权桶各含一步，rank 行数是 `[8,0]`、`[4,4]`，其值为 `1 / ((2+1)/2) = 2/3`，逐步日志均值却是 `(0.5+1)/2 = 0.75`。[筛选候选层](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/eplb/policy/stair.py#L398-L433)还要看上次实际提交时保存的预测值，整窗全空则跳过。

</details>

<details>
<summary>双卡 EPLB 命令 · 同一 runner 的开关对照、导出与冻结计划</summary>

**最小改动。** 保持前述 EP2，在服务脚本的 `unset` 之后替换环境变量行。先用同一 runner 的无 EPLB 组做对照。不要在一次比较中同时换 runner 和开关。固定版[双卡 Qwen3.5 W8A8 用例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/two_card/test_qwen3_5_35b_a3b_w8a8.py#L29-L44)关闭 EP，仅检查生成非空。[旧双卡动态 EPLB 用例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/two_card/test_qwen3_moe_eplb.py#L27-L43)被整文件跳过，其[两枚冗余槽](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/two_card/test_qwen3_moe_eplb.py#L62-L79)也不适用 A2。MRv1 主要验证过 DeepSeek-V3.1/R1，[MRv2 的 BF16 路径开放](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L54-L74)仍要核验当前模型。

- **MRv1 动态**　在服务命令前配置 `export VLLM_USE_V2_MODEL_RUNNER=0 DYNAMIC_EPLB=true`，加 `--additional-config '{"eplb_config":{"dynamic_eplb":true,"num_redundant_experts":0}}'`。[热度与算法间隔](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L268-L278)以迭代计。按[默认间隔与周期公式](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L314-L318)，一轮要 600 + 50 + MoE 层数个前向步。32 条请求的短测可能看不到完整计划。记录实际间隔并覆盖下一窗口。
- **MRv2 异步**　清掉旧环境变量，配置 `export VLLM_USE_V2_MODEL_RUNNER=1`，加 `--enable-eplb --eplb-config '{"window_size":200,"step_interval":200,"num_redundant_experts":0,"use_async":true}'`。200 是[短窗示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L127-L149)。查 [Ascend 配置补丁](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_eplb.py#L242-L279)是否加载、通信器全组是否达成一致、样本标志、计划数和提交数。不要由 `provisionally selected` 判断最终通信器。
- **只有负载问题**　关闭 EPLB，只加 `--additional-config '{"enable_force_eplb":true}'` 做轮转对照，再恢复原生路由。若只是分布改变后 step 缩短，尚无法证明原映射可重排或质量不受影响。用同一输入及冻结的逻辑 top-k 做静态重放确认。

**固定版如何冻结放置？** 在 MRv1 EP2 基础上，按[旧版记录与导入协议](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L391-L435)，仅设 `export EXPERT_MAP_RECORD=true` 并加 `--additional-config '{"eplb_config":{"expert_map_record_path":"/tmp/map-v1.json","num_redundant_experts":0}}'`。选全新绝对路径。查[周期末导出](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/eplb_updator.py#L79-L89)和[热度计数条件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/eplb_updator.py#L129-L143)，默认要累积 600 + 50 + MoE 层数次有效计数，前期不是每次 forward 都会计数。检查全局 rank 0 文件、每层槽数和记录窗口。记录模式会跳过常规权重提交，[提交前的异步传输](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/eplb_updator.py#L106-L136)要另查。然后清掉两个旧环境开关，重启时只用 `--additional-config '{"eplb_config":{"expert_map_path":"/tmp/map-v1.json"}}'`。对照原生 EP 的同批请求，验证每层权重与逻辑专家对齐。下文 rc2 的快照协议不同，升级后重新校准。

**换槽后，掩码按哪套 ID 查表？** 用上文的 CPU 例子作反例，限 MRv1、EP2、无冗余、BF16、静态导入且实走 `ALLGATHER`。[初始化](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/core/eplb_utils.py#L115-L133)用逻辑专家编号索引各卡的本地槽表。交换 3 和 131 后，[`log2phy`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L635-L642)把 `[3,130]` 变为 `[131,130]`。检查[BF16 传入的 `ascend_expert_map`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L160-L172)在[实际分发点](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L419-L438)是否仍按逻辑编号索引，以及 ID 是否仍为物理槽号。

CPU 用 NumPy 替代张量，隔离执行建表、换号和掩码计算。**若这两个条件同时成立**，rank 1 查 `[131,130]` 得 `[假,真]`，把第一项权重 0.75 清零。再按物理范围 `[128,256)` 取行，假定槽内权重正确且共享项为 0.5，合计变成 `0.5 + 0.25 × 6 = 2`，正确参考为 3.5，区别于权重未换的 9.5。此为待验证风险。真机逐 rank 记录[表的更新](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L586-L603)、换号前后 ID、掩码、乘权前后数值、激活范围、各槽权重与尺度摘要。若中途已换表或改用别的分发实现，就不能套用此反例。先核逐层输出与归约，再谈重排收益。

</details>

### 怎样判断改动值得保留

**一次只改一个因素。** 先用相同输入复现差异。恢复服务时，同一对物理卡按 A/B/B/A 交替重启并重复多轮。

- **链路慢**　固定卡池、进程组、逻辑路由、槽表与批次，只交换逻辑 rank 到物理设备的绑定。核对 CPU 亲和性和 NUMA 距离。同一收发矩阵下比较跨机行数、各链路实传字节和占用时间。两张卡若只有一条互联路径，互换编号无法检验跨机问题。
- **热点集中**　固定拓扑和每源有效 token 数，只改变每个专家分得的行数。再用同一份真实路由只换静态表。逐层报告各卡行数的峰均比、非空专家数、对齐行、首块可算和最晚可读时刻。改变逻辑选择的实验只用于诊断。
- **通信阻塞**　同一 token 的有序 ID、系数、原始行号、物理表、精度和图档位保持相同，只在支持的组合内换传输实现。记录 split 等待、首块到达、回程排空及每个方向的有效载荷与实传字节。若后端连带更改计算核或布局，另做通信库单测。
- **算子慢或重叠无效**　固定已分组输入与两次投影的权重，单独换 GMM。回到原路径再单独切共享流。对比两次投影耗时、消费者等待与完整 step。时间线有重叠时，仍需比较开关两组同步后的总时长。

**如何计时。** 单层回放在热身后对齐参与者。用设备事件标记数据就绪和消费结束，计时流要先等所有相关流的完成事件，再等终点完成后读时长。对独立 worker 的稳态回放，热身后各卡做 `torch.npu.synchronize()` 并对齐起点。用 `time.perf_counter()` 夹住一串 step 和末尾的 `torch.npu.synchronize()`，汇总各 rank 经过时间的最大值。跨机绝对时间先校准。不要在每个算子后强行同步。线上另测客户端墙钟。

**怎样算服务收益。** 固定输出长度测调度与吞吐，恢复真实路由、自然 EOS 和同一评分集测质量。设同一测量窗为 T 秒，成功请求共输入 I、输出 O 个 token。报告 输出吞吐 `O/T` 和总吞吐 `(I+O)/T`，另列满足预设时延门槛的成功请求数除以 T。保留失败、超时、冷启动和排空时间。

<details>
<summary>拓扑和重叠的算例 · 哪些字节跨机，哪些等待消失</summary>

**只改物理绑定。** 假设两台主机各两卡，DP4、TP1、PP1、PCP1、EP4。四个 rank 都只给一个对端发 10 行，0 与 1 互发，2 与 3 互发。按 `[0,1] / [2,3]` 部署时 40 行全在机内。改成 `[0,2] / [1,3]`，40 行全部跨机。各卡仍收 10 行，跨 rank 分配数仍是 40。按每行 4,096 个 BF16 元素逐行发送，整个组单程跨机有效载荷由 0 变为 320 KiB。把这个数和网卡上的 TX 对照，先分离转发、回程、控制消息和填充。把发送与接收的链路计数相加会把同一段载荷算两次。

**只改调度。** 假设同一 rank 的一轮回放中，通信占用 `[0,4]` ms，计算占用 `[2,7]` ms，重叠了 2 ms。若等待共享分支和末尾归约后直到 10 ms 才能消费，和串行对照的 9 ms 相比仍慢 1 ms。用同一时钟合并各自区间后再取交集。传输有效带宽的分母可用通信区间并集的长度，融合层则另报整层耗时。不要用发起到归并的整个区间反推链路峰值。

</details>

<details>
<summary>保留与回滚条件 · 同卡 ABBA、误差检查、KV 容量与服务分位数</summary>

- **路径先过关。** 每个实验保留生效参数、可公开的输入摘要、请求配对键、每层有效行数和映射版本，标出回退率、无样本窗口、跳过和失败。复现一条请求，用相同逻辑 ID、权重和输入逐层对齐到最终归并。先查漏行、重行和 NaN，再按后端的数值合同判误差。强制路由只用于定位瓶颈。
- **再看服务。** 同卡同环境交替重启 A/B/B/A，多轮复用同一到达序列和预热规则。先控制可用 KV 块数，再恢复各自自然容量。分别报预填充、解码、混批和含推测验证的结果，列出成功率、超时、输出长度、TTFT、逐 token 间隔、TPOT 的分布。稳定流量下另报满足事先约定延迟目标的成功请求数除以测量秒数。统计不确定性以独立服务轮次配对，保留退化的桶和原始分母。
- **解释分歧。** 均衡度提升、最晚归并不变时，优先查 GMM 补齐、远端字节与共享流收尾。层变快、服务变慢时，核对 KV 容量、排队、迁移和图回退。恢复真实路由与自然 EOS 后重新做任务质量对照。缺少可比的服务轮次和质量证据时，只保留机制判断。

</details>

## 上游与跨平台资料

### 先分清版本和分支

把固定版、rc2 和独立主线快照分开记录。固定版的 MRv1 插件没有直接迁移到 rc2 的入口。比较前先按[工业页的容量检查](industry.md#从批量门槛查到实际收发)核对实际选择器。共享激活的[最早放行事件](industry.md#负载和完成时刻怎样对齐)也变了，普通 MC2 旧版能在分发后放行，主线要等到 GMM2 前。

<details>
<summary>配套版本与选择矩阵 · 256 和 257 行分别落到哪里</summary>

| 选择 | 需要重建的条件 |
|---|---|
| 固定版 | 留一份完整的 `v0.32.0 + v0.32.0rc1` 结果。升级前先在固定版对照两种 runner，便于归因。 |
| 发布候选 | [vLLM v0.35.0](https://github.com/vllm-project/vllm/commit/4cc0dd4cb95e7cbe783e2532778520cfda95b914) + [Ascend v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/commit/1a362d60227e697c28fd72467549adb497275036)。按[矩阵](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/community/versioning_policy.md#L24-L29)和[Core 0.35 的安装要求](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/pyproject.toml#L23-L35)选 Python 3.11 或 3.12（[rc2 发布说明](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L9-L16)的镜像用 3.12），配 CANN `9.3.0_20261222201300`、PyTorch 2.13.0、torch-npu `2.13.0.post1+dev20261216` 和 Triton Ascend `3.6.0+dev20261215`。rc1 的 CANN 构建日期不同。[#22244](https://github.com/vllm-project/vllm-ascend/pull/22244) 已移除 MRv1 的 EPLB，旧规划插件失去接入点。 |
| 主线排查 | Ascend `51133d99` 的 [CI 绑定](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit)用 vLLM [`49130c54`](https://github.com/vllm-project/vllm/commit/49130c548905a096cc70e91a16de356e1ac4b834)。[发布版对照](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit)是 `v0.36.0`，看 [PR 工作流](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/pr_test.yaml#L233-L245)与[实际选版函数](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/scripts/pr_ci_prepare.py#L356-L382)，主线设备任务加 `main2main` 才追加该对照。后文另读的 [vLLM `051b29b9`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/serving/expert_parallel_deployment.md) 是独立快照。保留原配套镜像便于回滚。 |

**同样记录为 `FUSED_MC2`，到底用了哪个算子？** [rc2 的 A2 选择器](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ascend_forward_context.py#L362-L387)先问 `use_cann_megamoe`，再看归一化后的 `enable_fused_mc2=1` 且 EP ≤ 32，最后才看固定版的容量与专家密度。在[实际调用](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/moe_comm_method.py#L736-L755)核对 `_EXTRA_CTX.use_mega_moe`。普通 `dispatch_ffn_combine` 要求两组 scale-bias，输出容量固定 65,536。不要把 MegaMoE 的自动容量配置套过来。

[主线逐批判断](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L160-L176)增加了限制。A2、无 KV 传输配置、未融合共享专家时，已通过 MegaMoE 外层检查的批次还要满足 `0 < num_tokens ≤ max_num_seqs × (1 + num_speculative_tokens)`。超出时[走普通 MC2 或 ALLGATHER](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L412-L437)，跳过中间的 `elif`。本地提取三个版本的 A2 选择函数，用 CPU 执行，模拟设备类型、外层准入和配置对象，设置普通容量 256、序列上限 64、推测长度 3，分别传入 256 和 257。结果仅检验选择逻辑，未验证模型准入、算子加载或设备容量。

| EP / 逻辑专家数 / 模拟 MegaMoE 准入 | 固定版 | rc2 | 主线 |
|---|---|---|---|
| 2 / 256 / 关 | AG → AG | AG → AG | AG → AG |
| 16 / 384 / 关 | MC2 → AG | MC2 → AG | MC2 → AG |
| 16 / 400 / 关 | AG → AG | AG → AG | AG → AG |
| 8 / 384 / 开 | AG → AG | FUSED_MC2 → FUSED_MC2 | FUSED_MC2 → AG |

AG 表示 ALLGATHER。这些例子没有 LoRA。[rc2 多 rank EP + LoRA](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ascend_forward_context.py#L484-L496)选 ALLTOALL。[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L537-L556)遇到 FULL 或 NONE 且正在捕图时改选 AG，其余仍选 ALLTOALL。要求每条路由在 GMM2 后独立归一化时与该 LoRA 组合直接报错。验收时分开保存 capture、replay 与 eager 的路径。

</details>

### 热点能否解释慢层？先做受控路由，再恢复真实分布

关闭动态均衡和混合放置，先固定专家数和线性映射。用合成路由扫负载时，按有效行实算 `max(各 rank 行数) / mean(各 rank 行数)`，保留零行 rank，全空步单列。相同的目标 1.5 在下面的例子中可得到 1.5 或 2。

<details>
<summary>rc2 的受控路由命令和两组小批量取整反例</summary>

在 rc2 关闭 EPLB 和混合放置，使用 linear、专家数整除 EP 的模型。加 [`--additional-config '{"enable_force_eplb":true,"force_eplb_peak_to_mean":1.5}'`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L258-L285)，其余相同，扫描 1.0、1.25、1.5。大于 1 时[检查放置](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ascend_config.py#L1018-L1035)并向 rank 0 倾斜。上限为 `EP × min(k, E / EP) / k`，确保单个 token 选到不同专家。若显式配置了融合接收缓冲，按最热 rank 核容量。

**小批量的陷阱。** 运行 `python3 -m pytest -q tests/ut/ops/test_force_eplb.py`，在[聚合用例](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/ut/ops/test_force_eplb.py#L76-L104)加两行参数。EP4、E16、top-2、目标 1.5，CPU 直接调用该版本的 [`_build_round_robin_topk`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/force_eplb.py#L122-L143) 得到下面两个结果。

| 各源 rank 独立输入 token 数 | 各目的 rank 的分配数 | 实际峰均比 |
|---|---|---|
| `[2,2,2,2]` | `[8,3,3,2]` | 2.0 |
| `[1,3,1,3]` | `[6,4,3,3]` | 1.5 |

每源先把热点配额取整，再跨源汇总。总量与参数相同也可能得到不同的峰值。[共享列表的 AG](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/routed_experts.py#L568-L575)在有倾斜时[统一用 rank 0 的合成序列](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/force_eplb.py#L43-L58)，不能按上表拆成四个独立来源。用去掉掩码行后的目的分配数核算，空 rank 也进分母。若峰值增加而最慢 GMM 没变，再检查链路、共享专家和收尾。若合成路由改变了优化分支，切换到相同后端的冻结路由回放。

</details>

### 把动态重排与固定放置拆开

先用校准流量导出已提交的表，换独立流量比较原生 EP 和静态 EP。验证表和权重一致后再加动态组，同时记录实际换层次数。无快照时先分清初次采样、没改善和未提交。

<details>
<summary>rc2 实操 · 何时写文件、怎样导入、如何确认重排生效</summary>

1. **先确认收益空间。** rc2 [指南](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L12-L22)提示短于 1,024 的 P 端，或 D 端每 die 超过 8 个专家（950DT 超过 16）、每 die 少于 128 个 token，都可能不划算。双卡 256 专家的例子适合观察开销。检查[格式准入](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L37-L58)，A2 仍为零冗余，W8A8 有模型回归，BF16 等需另验，分块 FP8 和 W4A16 会被拒绝。
2. **在校准流量导出。** 用 EP2、MRv2，关闭强制路由。加 `--enable-eplb --eplb-config '{"num_redundant_experts":0}' --additional-config '{"eplb_config":{"expert_placement_path":"/tmp/placement.json"}}'`，每次选独立新路径。[至少覆盖两轮重排](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L231-L245)。首轮只记初值。用[非空层步的 rank 峰均比](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/eplb/eplb_state.py#L488-L515)求均值，只有严格降低且存在[待导出的已提交映射](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/eplb/placement.py#L342-L381)时才写文件。全局 rank 0 上区分 `Recorded initial` 与 `Exported committed`。没有文件时先查负载和提交记录。
3. **另起服务导入。** 保持 `--enable-eplb` 和零冗余，只将附加配置改为 `--additional-config '{"eplb_config":{"mode":"static","expert_placement_path":"/tmp/placement.json"}}'`。[加载前](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L135-L165)核 `version=1`、EP、逻辑和冗余数、全模型层数、物理到逻辑表及适用的 draft。各 rank 对齐 checkpoint 的实际槽位，查 [`Ascend static EPLB placement loaded`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/v2/eplb.py#L106-L124)。静态模式没有迁移通信器，默认也不连续记负载。
4. **换独立流量验证。** 依次比较原生 EP、静态表、动态 EPLB。同一映射要确认权重、scale 与输出一致，再看最慢 rank、尾延迟和 KV 容量。动态表可能在测量中再次改变，两组时延之差不能直接当作搬运耗时。[自动回落到 Gloo](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L169-L189)会把未显式配置的 STAIR 迁移限制收紧至 1，显式配置保留。HIXL 初始化或运行中失败会中止。[#28490](https://github.com/vllm-project/vllm-ascend/pull/28490) 还需关注两次等待，先等[上次消费完成才复用 READ 缓冲](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/eplb/eplb_communicator.py#L878-L895)，再等[传输流事件后发布 pending_result](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/patch/platform/patch_eplb.py#L670-L690)。发布后仍要确认前台真正提交。

</details>

### A2 和 A3 在等什么

A2 的源端选路可能因[安装路由回调](industry.md#采样为什么会改变路由)而消失，正式计时须重启验证。A3 的量化 AllToAllV 可以把部分计算移到主机取回 splits 之前。两者都应量第一块可算和最后一块可用。

<details>
<summary>A2 的 W4A8 源端路由和 SDMA 流水 · 作者仅生成一个 token</summary>

**A2 的 W4A8 源端路由。** 先用 DP4、PCP2、EP8、TP1 做路径检查。[rc2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/routed_experts.py#L620-L639)要求 [flat EP](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/prepare_finalize.py#L448-L456)，即 TP1、DP 与 PCP 都大于 1、EP = DP × PCP，并检查跨组长度与 LoRA。主线 [#25737](https://github.com/vllm-project/vllm-ascend/pull/25737) 增加 [TP1、PCP1、DP = EP > 1](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/prepare_finalize.py#L478-L509)。在输入所属 rank 先做 top-k 并量化，打包路由和逐 token 尺度，再看 EP gather 的数据与收尾的 reduce-scatter。检查[完整条件](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/routed_experts.py#L645-L666)，包括原生 `sqrtsoftplus` 路由、无 SP、无 EPLB、无强制均衡。**挂上 `router.capture_fn` 也会改变路径。** 调试轮保留逻辑选择，性能轮撤掉钩子，另查 `pack_owner_routes`、下发形状和 stream。前面的 BF16、TP2 示例不满足此路径。

**只隔离 SDMA 流水。** 在已经命中源端路由的主机上，对照 [#25741](https://github.com/vllm-project/vllm-ascend/pull/25741) 前后。用 `python3 -m pytest -q tests/ut/ops/test_ffn_dual_overlap.py` 查[边界测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/test_ffn_dual_overlap.py#L72-L126)，再给服务送入能覆盖 2,048、2,049、4,097 的批次。观察 [A2 阈值](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/device/hardware_profile.py#L500-L509)对应的 `stride = max_tokens_across_dp`，这个量可能不同于提示词长度。只有严格超过 2,048 且[其余条件](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/ffn_dual_overlap.py#L39-L78)满足才切 [`min(4, ceil(stride/2048))` 片](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/ffn_dual_overlap.py#L130-L138)。要求独立共享专家，禁用原共享多流重叠，不在捕图中，排除 LoRA、AIV 和 AIV_ONLY 等情形。包括局部零行的 rank，逐片与未拆分参考比 ID、scale 和输出，再看[时间线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/ffn_dual_overlap.py#L183-L238)中的准备与 gather、GMM 与 reduce-scatter、尾片与共享计算，以及最终的流等待。

两份 PR 的作者报告使用 8 × 910B3 64 GB、CANN 9.2.1、40 层 DeepSeek-V4.1-Flash-1017-W4A8，HTTP、DP8/EP8、eager、SWA bounded replay、APC 开、`enable_fused_mc2=0`、步预算 8,192、显存比例 0.94、C8。16K 输入、greedy 出 1 token，三轮中位 TTFT 按 #25741 表中基线、加源端路由、再加流水依次为 **2.9879、2.7334、2.5335 秒**，首 token 对齐 8/8。两份 PR 标注的 vLLM 提交分别为 `cd32c411` 与 `15ed2a49`，复测要先统一宿主。没有长输出质量或 910B2 同条件结论。

</details>

<details>
<summary>A3 的量化变长交换 · 两轮 TTFT 均下降，TPOT 方向相反</summary>

**A3 的 AllToAllV。** 主线 [#25975](https://github.com/vllm-project/vllm-ascend/pull/25975) 把量化提前到等待 splits 之前。[同一 dispatcher](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L604-L637)先发可选的尺度交换，再发 token 交换，在途构造目的端专家索引，最后等各自 handle。用上文的逐对 splits 检查空源、非均匀源和连续两步不同长度，避免上一批 combine 读错缓冲。trace 从排列完成看到 GMM1 开始，重点查 CPU 同步和两次下发的间隙。只有量化 AllToAllV 能验证两次交换的顺序。

作者用一台 A3、8 张双 die 卡 16 rank、TP4/DP4/EP16、P/D 合设、DeepSeek-V4.1-Flash W4A8 (1017)、DSpark 5、CANN 9.3.0.P257、torch-npu 2.10.0.post7，比较 nightly `43fd43d1` 和仅应用三份生产源码改动的版本。均关融合，另外确认 8,192 预填充分块命中量化路径。两轮 ABBA，各服务新启，预热一条，再串行测四条，按 DP rank 用 `Random(1025+rank).randrange(512,30000)` 生成 131,072 个输入 ID。每条 1,024 输出、temperature 0、seed 1024、忽略 EOS、独立 cache salt、前缀零命中。每组每轮 8 条。第二轮各服务均关闭透明大页。按轮内均值，客户端首个流式 token 的 TTFT 由 20.346 降到 20.170 秒、20.290 降到 20.104 秒。首末 token 时间差除以 1,023 的 TPOT 为 **7.80 → 6.47、5.84 → 6.33 ms**，方向相反。输出与接受率也有变化，保留两轮，不推断 decode 收益或默认融合路径收益。

</details>

<details>
<summary>换到 950 · 硬件组准入、融合回退、单卡卸载和图捕获上限</summary>

### 换到 950 时先看硬件组与驻留槽

- **路由宽度。** [固定版 A5](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L351-L391)先判融合。草稿量化布局不支持时收紧普通容量，SP 草稿还跳过普通 MC2。其余多 rank EP 在容量内可用 MC2，再退时 EP ≤ top-k 选 AG，EP > top-k 选 ALLTOALL。试同等超容量输入下的 EP 与 top-k 边界，目标模型和草稿模型各记一次。
- **DeepGEMM-Ascend。** rc2 [请求后端](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ascend_config.py#L70-L92)用 `--kernel-config '{"moe_backend":"deep_gemm_mega_moe"}'`，会[设 `enable_fused_mc2=3`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ascend_config.py#L2386-L2388)。查[每层打包与分派](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/moe_comm_method.py#L72-L90)，要有 EP > 1、W4A8MXFP、非空 packed weights 和硬件支持。核对 `DeepGemmFusedMC2CommImpl`，仅看到 FUSED_MC2 不够。rc2 允许[32/36 Cube 核](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/deepgemm_mega_moe.py#L23-L26)，按 [EP 全组判断](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/deepgemm_mega_moe.py#L54-L81)。[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L77-L98)又列入 W8A8MXFP，优化后端仍要求 `fp8xfp4`。[#29530](https://github.com/vllm-project/vllm-ascend/pull/29530) 支持 28 核 950DT。[组内协商](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/deepgemm_mega_moe.py#L54-L103)遇 28 与 32/36 混用或已知不支持的核数，整组退回常规选择。核数未知会告警并继续，缺运行库或必要符号会报错。用 `python3 -m pytest -q tests/ut/ops/fused_moe/test_deepgemm_mega_moe.py -k device_support` 核对[矩阵](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/fused_moe/test_deepgemm_mega_moe.py#L462-L490)。
- **单卡权重卸载。** 另建 950、MRv2、eager、受支持量化模型，所有并行度为 1，关闭 EP、EPLB、DBO 和 sleep。[准入检查](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/expert_transfer/expert_offload_config.py#L39-L73)通过后可试 `--additional-config '{"expert_offload_config":{"enabled":true,"num_device_experts":84}}'`，前提是 top-k ≤ 84 < 专家总数。[保持原生路由](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/configuration/additional_config.md#L85-L103)，不填两项 DSpark 限制字段，限制候选会改变质量。固定输入，对照全驻留和 84 槽。[eager](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/expert_transfer/expert_offload_manager.py#L265-L303)下预填充加载整层，decode 先回读 ID，去重后超槽也回退整层。若有[统计](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/expert_transfer/expert_offload_manager.py#L321-L345)，回退调用不计入 hits/misses，另看 `fallback_calls`、`loads`、`h2d_bytes` 与 D2H 等待。换允许的 FULL_DECODE_ONLY 图时，[捕获准入](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/expert_transfer/expert_offload_manager.py#L633-L649)按填充行乘 k 计上界，16 × 6 > 84，实际只命中几个专家也不够。[A2 BF16 提案 #28457](https://github.com/vllm-project/vllm-ascend/pull/28457) 核对时仍未合并，不能据此给 910B2 打开同一功能。

</details>

## 组织资源 · 公开 MOD

用公开仓库做[历史配对](#双卡-ep-筛选与请求配对)、[控制面检查](#后台计划与前台等待)和[选页参考](#先在-cpu-检验-quest)。部署 MOD 时另查宿主接口和正式请求窗。LatchMoE 能检查换入是否触发，Colonels 在给定宿主上只能检查接口缺失。

<details>
<summary>官网目录如何筛选 · 区分在列 MOD、历史代码和复现设施</summary>

先看[官网锁定版本](https://github.com/vLLM-HUST/vllm-hust-website/blob/c3bcc50d2e6601b8b85c0f462e5ea12a494830ca/.github/benchmark-publication.toml#L1-L3)。它用 benchmark 仓库 `68b15c0` 的登记表和分类表，经[发布过滤](https://github.com/vLLM-HUST/vllm-hust-website/blob/c3bcc50d2e6601b8b85c0f462e5ea12a494830ca/.github/workflows/deploy-benchmark-pages.yml#L110-L126)后再交给[目录函数](https://github.com/vLLM-HUST/vllm-hust-website/blob/c3bcc50d2e6601b8b85c0f462e5ea12a494830ca/assets/ecosystem-catalog.js#L4-L36)。本地仅用这两份 JSON，调用 [`project_json`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/scripts/build_public_site.py#L674-L722) 做两遍过滤，再按[处理顺序](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/scripts/build_public_site.py#L1033-L1050)补回允许展示的项目，运行 `EcosystemCatalog.summarize`。这是对目录逻辑的 CPU 复核，未重建全站或核查线上页面。

- [LatchMoE](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/scripts/build_public_site.py#L237-L265) 在发布时补回受限说明。当前功能范围是单卡 TP1 PIECEWISE，[旧版四卡吞吐](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/website-publication/data/ecosystem.json#L923-L943)来自另一版软件。
- [Colonels MoE](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/website-publication/data/ecosystem.json#L5273-L5292) 在列，R11 只能探测。另一个 [Expert NZ and Linear ND](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/website-publication/data/ecosystem.json#L7005-L7029) 保留专家层布局，只改普通线性层加载，历史对照未达整模型吞吐门槛。
- Unified Communication 在[旧分类](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/data/mod-taxonomy.json#L55)为 retired，在[锁定版分类](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/website-publication/data/mod-taxonomy.json#L460-L469)改为受限运行时（`implemented_restricted`，宿主已集成、硬件验证待完成），但又命中[发布过滤](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/scripts/build_public_site.py#L23-L39)，两表重放的最终列表中没有它。保留下面的旧版检查，不能由此推出当前宿主已多卡验收。[Activation Sparsity](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/website-publication/data/mod-taxonomy.json#L479-L488) 为 retired。
- Weight Layout Research 提供原始请求。IntelliStream 的插件另有宿主版本要求。Benchmark 仓库可核对 LatchMoE 的真实回执。下面的 41 项使用旧快照，测试文件和配对核验器与锁定版的 Git 文件哈希分别一致。

</details>

下面各条都从**对应公开仓库的固定提交**开始。可在仓库链接选 Download ZIP，或在干净 checkout 运行 `git switch --detach 提交号`，用 `git rev-parse HEAD` 核对。离线复核用 Python 3.12.16、PyTorch 2.10.0+cpu、NumPy 2.3.5、pytest 8.4.2。权重布局核算只需标准库。设备实验另外使用项目注明的成套环境。

### 双卡 EP 筛选与请求配对

下载 [Weight Layout Research](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/README.md#L3-L17) 的 [`28e7e3e` 源码包](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/archive/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811.zip)。解压到新目录，在根目录运行 `python3 -B tools/verify_evidence.py`。它会核验文件并重写派生表。再运行下方的配对脚本，只需 Python 标准库。该项目用 `v0.23.0` 的双卡 Small 筛选。[协议](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/PROTOCOL.md#L19-L30)记录 B0 用物理卡 6/7、W1 用 4/5，时段也不同。以下是历史复算，无法隔离 EP 的因果效应。

| 复核问题 | 结果 | 对下一次实验的影响 |
|---|---|---|
| 每格是否提速 | 10/12 格输出吞吐下降，等权几何平均比 0.9820。并发 32 的四格全退。 | 不用一个平均数代替退化的桶。分开报告吞吐、TTFT 和 TPOT。 |
| 是否生成同一串 token | 128 个输入 × 3 档并发。384 对等长，375 对首 token 相同，仅 27 对整串相同。B0 内 C1 对 C8 也仅 9/128 对完全一致。 | 已有记录没有逐层 top-k。定位首个分叉时固定相同的输入前缀，再比较 gate 分数、逻辑选择、物理表和归并结果。 |
| 是否影响答题 | 另用正常 EOS 的 70 题。B0 答对 48，W1 答对 47，两题答案变化，其中一题两组都错。 | 保留逐题结果。等长、整串匹配和任务正确率分别统计。 |

<details>
<summary>还原原实验 · 固定模型、数据、预热和图档位，查看逐格结果与时延反例</summary>

**开 EP 后，输出等长就能复现同一条路由吗？** vLLM-HUST [Weight Layout Research](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/README.md#L3-L17) 在双 910B2、Qwen3.5-35B-A3B BF16 上对照 B0（TP2）和 W1（TP2+EP2）。[W1 启动日志](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/w1-small-r1/servers/W1-r1-ctx4096/server.log#L36-L85)显示引擎为 `v0.23.0`，采用 linear 放置，每 rank 128/256 个专家。[Small 单轮筛选](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/RESULTS.md#L3-L42)用 P1–P4 × 并发 1/8/32，每格 32 条。按[核算脚本](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/tools/verify_evidence.py#L47-L61)复算双卡输出 tok/s，12 格中 10 格下降，W1/B0 比值的等权几何平均为 0.9820。B0 和 W1 所用物理卡与测试时段不同，未进行同卡交替复测。

[性能请求](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/client_snapshot.py#L221-L258)忽略 EOS。按桶、并发和请求 ID 对齐 [B0](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/tree/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/b0/cells) 与 [W1](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/tree/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/w1-small-r1/cells) 的 `requests.jsonl`，复算 384 对 `output_token_ids`，长度全部相同，首个 token 相同的有 375 对，整串相同的只有 27 对。仅在 B0 内按桶和 ID 对齐并发 1 与 8，也只有 9/128 对整串相同。不能把分叉单独归因于 EP。这些记录没有逐层 top-k，不能直接判定路由何时改变。要隔离放置开销，先固定 token 和路由回放。作者另测 70 道质量筛选题，B0 答对 48 题，W1 答对 47 题。

**复现 Small 的控制变量。** [冻结协议](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/PROTOCOL.md#L5-L17)与[负载清单](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/dataset/README.md#L3-L24)规定固定的输入/输出 token 数。P1–P4 依次为 512/128、1,024/1,024、8,192/256、32,768/256，服务上下文上限分别设为 4,096、4,096、16,384、65,536。输入来自 `evidence/dataset/small/performance.requests.jsonl.gz` 的 `prompt_token_ids`，使用 MMLU-Pro 素材拼成定长请求。真实质量集另用 validation 70 题、正常 EOS、最多 16 token。用[冻结客户端](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/client_snapshot.py#L221-L258)的 completions 输入、`add_special_tokens=false`、`return_token_ids=true`、temperature 0、seed 20261023 及 SSE。移植时改成本轮服务的模型名和端口，不要直接执行依赖历史工作区的启动脚本。

- TP2/DP1/PP1，关闭 MTP、APC、异步调度，开启 chunked prefill。32 个序列槽、每步预算 4,096、显存比例 0.85，`FULL_AND_PIECEWISE` 捕获 1/2/4/8/16/32，较大 prefill 可走 NONE。对照 [B0 实际配置](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/b0/PROTOCOL.md#L5-L15)，请求 block 128 曾被混合状态对齐改为 2,048，换版本后重新读取，不能按命令行值算 KV 容量。
- [每格预热与分母](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/client_snapshot.py#L269-L314)按并发数先预热同桶完整请求，正式闭环处理 32 条。吞吐用成功输出 token 总数除以该格从发起到排空的墙钟秒数。按[客户端代码](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/client_snapshot.py#L221-L266)，首个带 ID **或** 非空文本的片段触发 TTFT，TPOT 用这类片段的首末到达时间差除以输出数减一，单 token 无 TPOT。合包和只带文本的尾片都会影响观测。脚本不强制 `finish_reason` 和 `[DONE]`，且输出长度可回退到 ID 数。复跑时另存原始流，逐次核对同一响应 ID、无错误、唯一合法终态、最终 usage 与 ID 数相符、末尾恰一条 `[DONE]`。逐格保留错误、短输出、超时和不完整流。历史 JSONL 没有原始事件时，不能补判流完整。
- **本地复算。** 在 [`28e7e3e` 快照](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/tree/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811)的可写副本运行 `python3 -B tools/verify_evidence.py`，会重写 `verification/` 下的派生表。[校验逻辑](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/tools/verify_evidence.py#L14-L44)在本次源码包核过 610 个文件，[完整 profiler 附件](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/releases/tag/experiments-2026-10)另发，未计入。逐格双卡吞吐比几何平均按并发 1/8/32 分组分别为 **0.9889 / 0.9866 / 0.9706**，C32 的四格都回退。P4-C32 从 68.39 降到 64.30 输出 tok/s。W1 止于 Small，不能拿 B0 的 Medium 预算 8,192 或预备的 Mini 脚本补成配对结果。

下表按[逐格派生表](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/verification/w1-small-comparison.csv)列出 `100 × (W1 / B0 − 1)`，每个数的单位为 %。正值表示本格 W1 吞吐更高。

| Small | C1 | C8 | C32 |
|---|---:|---:|---:|
| P1 | −2.80 | −1.49 | −3.70 |
| P2 | −1.26 | −2.07 | −1.07 |
| P3 | +0.20 | +0.60 | −0.92 |
| P4 | −0.55 | −2.38 | −5.98 |

P3-C8 的[原生 TP](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/b0/cells/small-P3-C8/summary.json)与[打开 EP](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/w1-small-r1/cells/small-P3-C8/summary.json)恰好给出一个反例。双卡吞吐 136.21 → 137.02 tok/s，[线性插值得到的 P95](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/client_snapshot.py#L74-L82) TTFT 却由 5.764 增至 5.908 秒，P95 TPOT 由 55.27 降至 54.20 ms。只有 32 条请求，不能据此估计长期分位数。重跑时保留峰值时刻、同时活跃请求数和 KV 余量，先查预填充是否推迟了首 token。

</details>

<details>
<summary>复算 24 格的请求记录 · 首次分叉、P95 时延和吞吐分母</summary>

在同一目录执行下面的配对检查，三列依次为等长、首 token 相同、整串相同的对数。复核得到 B0 对 W1 为 `384 / 375 / 27`，B0 内 C1 对 C8 为 `128 / 124 / 9`，W1 内则为 `128 / 126 / 11`。这里 384 是 128 个输入跨三种并发的配对数。匹配率不代表任务得分。

```bash
python3 -B - <<'PY'
from pathlib import Path
import gzip, json, math, statistics

with gzip.open("evidence/dataset/small/performance.requests.jsonl.gz", "rt") as f:
    prompts = {r["id"]: r for r in map(json.loads, f)}
assert len(prompts) == 128

def read(root, p, c):
    path = Path("evidence", root, "cells", f"small-P{p}-C{c}", "requests.jsonl")
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8-sig").splitlines()]
    assert len(rows) == 32 and all(r["success"] for r in rows)
    data = {r["id"]: r["output_token_ids"] for r in rows}
    assert len(data) == 32 and all(data.values())
    assert all(len(data[r["id"]]) == r["output_tokens"] == prompts[r["id"]]["output_tokens"]
               and r["input_tokens"] == len(prompts[r["id"]]["prompt_token_ids"]) for r in rows)
    return data

def tally(left, right):
    assert left.keys() == right.keys()
    return [sum(test(left[k], right[k]) for k in left) for test in (
        lambda a,b: len(a) == len(b), lambda a,b: a[0] == b[0], lambda a,b: a == b)]

A, B = "b0", "w1/w1-small-r1"
for x, y, cs in [(A,B,[(1,1),(8,8),(32,32)]), (A,A,[(1,8)]), (B,B,[(1,8)])]:
    counts = [tally(read(x,p,c),read(y,p,d)) for p in range(1,5) for c,d in cs]
    print(x,y,32*len(counts),list(map(sum, zip(*counts))))

def load(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8-sig"))

ratios, first, seconds = [], [], [0., 0.]
nin = nout = 0
for p in range(1, 5):
    for c in (1, 8, 32):
        a, b = read(A,p,c), read(B,p,c)
        assert a.keys() == b.keys()
        dirs = [Path("evidence", r, "cells", f"small-P{p}-C{c}") for r in (A,B)]
        specs = [load(d, "spec.json") for d in dirs]
        assert specs[0] == specs[1] and set(specs[0]["request_ids"]) == a.keys()
        for k in a:
            assert len(a[k]) == len(b[k])
            if a[k] != b[k]:
                first.append(next(i for i,(x,y) in enumerate(zip(a[k],b[k]),1) if x != y))
        inp = sum(len(prompts[k]["prompt_token_ids"]) for k in a)
        out = sum(map(len, a.values()))
        nin += inp
        nout += out
        rates = []
        for j,d in enumerate(dirs):
            s = load(d,"summary.json")
            assert s["failures"] == 0 and s["successes"] == 32
            assert (s["input_tokens"],s["output_tokens"]) == (inp,out)
            if (p,c) == (3,8):
                rows = (d / "requests.jsonl").read_text(encoding="utf-8-sig").splitlines()
                for field in ("ttft_seconds", "tpot_seconds"):
                    ts = [json.loads(r)[field] for r in rows]
                    print(d, field, "p95", statistics.quantiles(ts, n=100, method="inclusive")[94])
            seconds[j] += s["seconds"]
            rates.append(out / s["seconds"])
            assert math.isclose(rates[-1], s["dual_card_output_tokens_per_second"])
        ratios.append(rates[1] / rates[0])
        print(p, c, round(100*(ratios[-1]-1),2))
print(len(first), sum(i <= 16 for i in first), statistics.median(first))
print(sum(r < 1 for r in ratios), statistics.geometric_mean(ratios))
print(nin, nout, [(t, nout/t, (nin+nout)/t) for t in seconds])
PY
```

357 对不完全一致，其中 94 对在前 16 个输出 token 内首次分叉。对这 357 对，从 1 开始的首个不同位置中位数为 34。用同一前缀再前向一次，才能避免先前不同的生成结果干扰本步。即使所有输出相同，也需要单独核验中间路由。

**换一个分母会怎样？** [冻结客户端](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/client_snapshot.py#L269-L315)预热后才计每格正式队列的时间。两组各有 4,079,616 个输入和 159,744 个输出 token。把 12 格测量秒数分别相加得到 1,855.679 与 1,883.462 秒。合计输出吞吐 **86.08 → 84.81 tok/s**，总吞吐 **2,284.53 → 2,250.83 tok/s**，比值均为 0.9852。这里长时间的格子影响更大，只回答按此工作量逐格运行的成本。它与原来的等权几何平均 0.9820 可以同时成立，不能代替并发混合流量的稳态测试。

</details>

<details>
<summary>质量复算 · 同一批题按 ID 配对，区分答案变化和得分变化</summary>

**把 70 道质量题也配起来。** 按[原评分逻辑](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/client_snapshot.py#L317-L333)对齐 ID，核验成功并且去空白后只剩一枚范围内的大写选项。[B0](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/b0/cells/small-quality/summary.json) 和 [W1](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/w1/w1-small-r1/cells/small-quality/summary.json) 均为 C8，均无失败与无效选项。本地复算 47 题两组都对、22 题两组都错、1 题仅 B0 对、0 题仅 W1 对。两题答案字母有变化，其中一题两组都错。只记录此筛选集上的差异，不能据此判定精度等价。在同一仓库根目录运行下面的 Python 代码。

```python
import gzip, json
from pathlib import Path
from collections import Counter

A, B = "b0", "w1/w1-small-r1"

def records(root):
    with Path("evidence", root, "cells/small-quality/requests.jsonl").open(encoding="utf-8-sig") as f:
        return {r["id"]: r for r in map(json.loads,f)}
def dataset_field(part, field):
    with gzip.open(f"evidence/dataset/small/quality.{part}.jsonl.gz", "rt") as f:
        return {r["id"]: r[field] for r in map(json.loads,f)}

a, b = records(A), records(B)
gold = dataset_field("answers", "answer")
options = dataset_field("requests", "num_options")
assert len(a) == 70 and a.keys() == b.keys() == gold.keys() == options.keys()
def answer(row):
    t = row["text"].strip()
    assert row["success"] and len(t)==1 and 'A' <= t < chr(65+options[row["id"]])
    return t
print(Counter((answer(a[k])==gold[k], answer(b[k])==gold[k]) for k in gold))
print(sum(answer(a[k]) != answer(b[k]) for k in gold))
```

</details>

<details>
<summary>另一组共享专家融合实验 · 两个 TPOT 区间均跨零，保留异常轮与非有限输出</summary>

**隔离共享专家。** 同仓[另一组 B0/B1](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/fusion/README.md#L3-L34)测的是共享 Linear–SwiGLU 融合。双 910B2、Qwen3.5-35B-A3B BF16、TP2、batch-invariant、Graph、C1，20 或 939 token 输入、64 输出，三对独立服务，每种输入每服务预热 3 次、测 5 次。按[服务生命周期均值](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/fusion/README.md#L36-L52)配对复算，短输入 TPOT 15.1753 → 14.8757 ms，长输入 15.0076 → 14.9066 ms。B0 减 B1 的描述性 95% t 区间分别为 [−0.4903, 1.0894] 和 [−0.5358, 0.7379] ms，均跨零。MMLU-Pro 固定 20 题各轮都答对 13 题。C2 没有独立预热，保留异常轮，不据此报加速。复核融合时先确认 gate/up 在激活前恢复输入 dtype 舍入，再用变化输入和 NaN 预填输出做图重放。原项目将 `zeros` 换为 `empty` 时曾在输入 (20,2048)、权重 (6144,2048) 下产生非有限值，保留清零路径。

</details>

### 先确认 HCCL 是否接通

若双卡还没进入 GMM 就阻塞，先查进程组与通信。[当前登记](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/website-publication/data/ecosystem.json#L1910-L1938)仍待多卡验收。下方保留旧版宿主的四项检查，未覆盖变长交换和 MC2。

<details>
<summary>Unified Communication 历史环境 · 两卡启动、四项预期值与服务范围</summary>

如果 EP2 在进入分组矩阵乘之前就阻塞，兼容 HUST 宿主的用户可以从 [Unified Communication](https://github.com/vLLM-HUST/vllm-hust-unified-comm/blob/b76ea8a25205edc7224f559eae384f3f079d2b39/README.md#L46-L76) 的独立 smoke 开始。安装该仓和提供 communication provider 接口的宿主，保留 CANN 的 Python 路径。仅在分配好的两卡环境运行。

```bash
VLLM_HUST_COMMUNICATION_PROVIDER=vllm_hust_unified_comm.provider.UnifiedCommunicationProvider \
  python3 -m torch.distributed.run --nproc-per-node 2 scripts/hccl_mount_smoke.py
```

[用例](https://github.com/vLLM-HUST/vllm-hust-unified-comm/blob/b76ea8a25205edc7224f559eae384f3f079d2b39/scripts/hccl_mount_smoke.py#L48-L90)输入 rank + 1，预期 all-reduce 得 3、all-gather 得 `[1,2]`、reduce-scatter 每卡得 3、broadcast 得 37。[provider](https://github.com/vLLM-HUST/vllm-hust-unified-comm/blob/b76ea8a25205edc7224f559eae384f3f079d2b39/src/vllm_hust_unified_comm/provider.py#L29-L52)复用宿主通信器。该脚本显式加载类，服务中还要核对两个 worker 日志。去掉服务环境变量并重启可回到原生路径。[历史服务记录](https://github.com/vLLM-HUST/vllm-hust-unified-comm/blob/b76ea8a25205edc7224f559eae384f3f079d2b39/evidence/model-serving-smoke-20261107.json)使用旧版接口修复、vLLM 0.23.0 / Ascend 0.23.0.post1、Python 3.12.13、CANN 9.1.0、torch 2.10.0+cpu、torch-npu 2.10.0.post4，在双 910B2 上跑 Qwen3-0.6B TP2/PP1、eager，上下文 256、并发槽 1、显存比例 0.2，Chat Completions 输入 16 输出 32、Completions 输入 9 输出 8，均返回 HTTP 200。该模型没有验证 EP。四项通过后若只在专家交换上超时，再查分组、各 rank 调用顺序、splits 和输出缓冲。这里没有 AllToAllV、MC2 或当前固定版的性能证据。

</details>

### 后台计划与前台等待

IntelliStream 的旧版控制面插件把作者报告的 CPU 规划中位数从 108 ms 降至 2.0 ms。若旧计划已经先于前台取队列到达，节省的时间可能全在后台。先确认每个子进程实际执行了补丁，再看主线程阻塞和迁移。

<details>
<summary>EPLB Control Plane · 73 项 CPU 测试、spawn 命中和两个未采用的优化</summary>

**计划算完时，前台还在等吗？** IntelliStream [EPLB Control Plane](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L12-L40) 面向旧版动态 EPLB，默认关闭。[实现](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L118-L154)按层预建两张索引表，先查首个发送方，查不到再取首个持有方，保留原收发列表顺序。[差分测试](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/tests/test_equivalence.py#L54-L85)核对收发列表及键序。[CPU 微测](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/bench/microbench.py#L28-L59)设 world=2、256 个专家、40 层，每层以 10% 概率重抽放置。[随机布局](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/tests/test_equivalence.py#L23-L36)允许副本，不能照搬到 A2 的零冗余配置。作者报告 7 次 CPU 规划用时的中位数从 108 ms 降到 2.0 ms。另见[分布式专题的前台等待测量](../distributed-serving/platform.md#组织资源--公开-mod)。

作者使用 vLLM-HUST `0.28.1.post1.dev143` 与 vLLM-Ascend-HUST `0.25.1rc2.dev125`，在双 910B2、Qwen3.5-35B-A3B TP2+EP 上验证了[两个子进程都命中补丁](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L15-L24)。仅改父进程时，[spawn 子进程仍执行原函数](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L42-L55)。按[开关与证据说明](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L75-L95)核对 PID 和 `runtime_effective`，再看[取计划的阻塞时间](#固定平台实验)。若原计划已按时到达，缩短后台计算未必减少 step 等待。作者未做服务开关对照。

**换到固定版能直接用吗？** 静态比对[插件测试参照](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/tests/_host_reference.py#L16-L65)与[固定版 MRv1 规划函数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/core/eplb_worker.py#L155-L210)，参数和函数体的 Python 语法树一致。[规划器和启动器的两项源码检查](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L65-L88)也能匹配该函数及[子进程入口](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/core/eplb_worker.py#L403-L410)。[HUST 快照](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/c21c18abf8e7408e76f917554c0f61443e054e5e/vllm_ascend/eplb/core/eplb_worker.py#L155-L210)的这一文件与固定版相同。仍需验证实际加载、子进程执行和计划等价，不能外推到 MRv2。

**动手验证。** 在 [IntelliStream 固定提交](https://github.com/intellistream/vllm-hust-eplb-control-plane/tree/0cc25e75de26d56bec3bef27722eb4ad2147f361)运行 `python3 -m pytest -q tests/`。本次 CPU **73 项通过**，复核了参照函数与固定版的语法树和启动器标记。设备验证另需匹配 MRv1 宿主和动态 EPLB，安装后让 general plugin `eplb_control_plane` 可发现，设置 `VLLM_HUST_EPLB_CONTROL_PLANE_ENABLE=1` 和 `VLLM_HUST_EPLB_CONTROL_PLANE_EVIDENCE=1`，用 `VLLM_HUST_EPLB_CONTROL_PLANE_KILL_SWITCH=1` 禁用并重启对照。若父进程显示安装而某个子进程没有 `runtime_effective`，先确认该 PID 有发生变化的层，再检查 spawn 入口和源码守卫。未知宿主拒绝适配时保留原生方案。

按相同层、重排周期和 PID 对齐 `timing part=greedy_plan_layer`、[主线程取队列](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/eplb_updator.py#L106-L136)和 [`EPLB weight D2D wait`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/core/eplb_device_transfer_loader.py#L97-L125)。记录计划完成时刻与前台需要计划的时刻，连同每层等待、提交与后续 step 变化一起比较。原项目[另两项未采用的改动](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L57-L70)也解释了为何不能只优化 Python 循环。批量打包约 1.0×，热点仍在 `generate_log2phy_map`。复用 CPU 缓冲在每周期约 18 ms 的热度收集中只省约 20 µs。

</details>

### 用两个窗口检验放置

**静态校准可能把下一窗变得更差。** 对四个逻辑专家各留一个槽，两卡各两个。只用校准窗求表并冻结。再输入未参加求表的另一组合成流量。下表是 CPU 复核，行数按物理 rank 汇总。

| 逻辑专家 0、1、2、3 的有效行 | 原表 `[0,1] / [2,3]` | 校准表 `[0,3] / [1,2]` |
|---|---|---|
| 校准窗 `[8,7,1,0]` | 15∶1 | 8∶8 |
| 独立窗 `[8,0,1,7]` | 8∶8 | 15∶1 |

总分配数一直是 16。校准窗最重 rank 少了 7 行，独立窗却多了 7 行。仅按两窗各自的峰值相加，两张表都是 23 行。这个代用指标没有计算迁移或通信时间，无法推出 step 持平。

<details>
<summary>DeepSeek EPLB 与 IntelliStream · 穷举 576 对零冗余布局，核对实际计划和两窗负载</summary>

在上述 IntelliStream 仓库根目录，将 `EPLB_DIR` 设为 [DeepSeek EPLB 固定提交](https://github.com/deepseek-ai/EPLB/tree/d52c72d5b2f2fb4c41afbf8eb21366820239913d)根目录。这个微例把[按热度生成放置](https://github.com/deepseek-ai/EPLB/blob/d52c72d5b2f2fb4c41afbf8eb21366820239913d/eplb.py)与[依据旧、新映射生成收发计划](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L94-L158)接起来。前者的 `num_replicas` 是物理专家总数，取 4 表示四个专家各一份。后者接收 `[层, rank, 逻辑专家]` 的本地槽号表，−1 表示不持有。只在 CPU 上转换表，不向引擎安装补丁。

```bash
PYTHONPATH="$PWD/src:$PWD/tests:$EPLB_DIR${PYTHONPATH:+:$PYTHONPATH}" python3 -B - <<'PY'
import itertools, types, torch
from eplb import rebalance_experts
from _host_reference import ref_compose_expert_update_info_greedy as original
from vllm_hust_eplb_control_plane.plugin import _make_compose

plan = _make_compose(types.SimpleNamespace(torch=torch))
def slots(order):
    x = torch.full((1, 2, 4), -1, dtype=torch.long)
    for pos, expert in enumerate(order):
        x[0, pos // 2, expert] = pos % 2
    return x

maps = [slots(p) for p in itertools.permutations(range(4))]
for old, new in itertools.product(maps, repeat=2):
    a, b, m, i = next(original(None, new, old))
    c, d, n, j = next(plan(None, new, old))
    assert list(a.items()) == list(c.items()) and list(b.items()) == list(d.items())
    assert torch.equal(m, n) and i == j

train = torch.tensor([[8, 7, 1, 0]])
future = torch.tensor([[8, 0, 1, 7]])
p, inverse, counts = rebalance_experts(train, 4, 1, 1, 2)
assert counts.eq(1).all() and torch.equal(p.gather(1, inverse[..., 0]), torch.arange(4)[None])
print(len(maps)**2, p.tolist())
print(next(plan(None, slots(p[0].tolist()), maps[0]))[0])
for rows in (train, future):
    print(rows.view(2, 2).sum(1).tolist(), rows.gather(1, p).view(2, 2).sum(1).tolist())
PY
```

本次 CPU 对照的 24 × 24 = **576** 对零冗余布局均与插件测试参照一致，含字典顺序、层号与更新表。静态放置从 `[0,1 | 2,3]` 换成 `[0,3 | 1,2]`，rank 1 发 E3 给 0，rank 0 发 E1 给 1。校准窗的有效行从 `[15,1]` 变为 `[8,8]`，下一窗却从 `[8,8]` 变为 `[15,1]`。**先在未参与规划的窗口回放，再决定是否迁移。** 这里没有设备复制、真实预测器或请求计时。即使改善持续，也需用同一计时范围内累计节省的 step 时间抵扣未被重叠隐藏的等待，另报驻留或副本挤掉的 KV 容量。

</details>

### 换入专家与插件接入边界

在正式请求前后各读一次 worker 计数。若只在预热命中，不能把后续吞吐归给插件。LatchMoE 的历史 TP4 图回放地址检查全通过，输出吞吐却从 23.57 降到约 2.91 tok/s。

<details>
<summary>接入限制与公开负结果 · LatchMoE、Colonels、Activation Sparsity</summary>

- [LatchMoE](https://vllm-hust.sage.org.ai/plugins.html#latchmoe) 在主机与设备间换入换出专家权重。[SAGE 项目卡](https://workbench.sage.org.ai/#/group-mods/latchmoe)限定单卡 TP1 PIECEWISE 功能验证。[官网历史记录](https://github.com/vLLM-HUST/vllm-hust-website/blob/6cf3cd1e4c013f4e26e1c0e063e8963ddecaaa03/data/ecosystem.json#L516-L520)另列 Qwen3-30B-A3B TP4 图回放，48/48 项地址稳定性检查通过，输出吞吐却从无插件的 23.57 降到约 2.91 tok/s。缺少公开逐请求记录，不能据此推算 TP1 搬运成本。
- [Colonels MoE 910B](https://vllm-hust.sage.org.ai/plugins.html#colonels-moe) 按每专家行数、中间维度和临时缓冲预算选流水、分段累加或全量写回。作者对照 CPU FP32 参考检查了这三条路径。R11 缺少逐专家钩子，探测返回 `host_hook_unavailable`，没有 NPU 执行证据。[Activation Sparsity](https://github.com/vLLM-HUST/vllm-hust-activation-sparsity/blob/7354d757dc455f2fa31dd2c030e9b6b74e26a984/README.md#L1-L17) 只验证 TEAL / LaRoSA 的配置与兼容性，仍缺[投影变换和稀疏算子接口](https://github.com/vLLM-HUST/vllm-hust-activation-sparsity/blob/7354d757dc455f2fa31dd2c030e9b6b74e26a984/HOST_CONTRACT.md#L3-L18)，不能用来检验专家均衡。

**补查公开范围。** LatchMoE 的[新发布源](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/ecosystem.json#L923-L931)还记录了四路并发输出、取消和异常恢复。Colonels 的[公开记录第 9 项](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/public-reproduction-v1/records.json#L347-L369)仅给出 G、R、S 三条路径对 CPU FP32 参考的核对范围。

</details>

<details>
<summary>组织实验设施 · 41 项夹具、真实回执、DeepLinkEngine 预演和 profiler 导出</summary>

把 **是否实际触发** 做成可重复的检查。vLLM-HUST [公开负载仓](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/README.md#L1-L29)的 [LatchMoE 配对协议](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/docs/LATCHMOE-FIVE-DATASETS.md#L22-L61)用于离线审核，原[五数据集报告](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/latchmoe-five-datasets-20261010/README.md#L1-L6)没有发布实测得分。用下列命令从固定提交验证夹具，有真实回执时再调用核验器。

```bash
PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}" python3 -m pytest -q tests/test_latchmoe_dataset_pair.py
PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}" python3 -m vllm_hust_benchmark.latchmoe_dataset_pair verify-pair \
  --contract CONTRACT.json --b0 B0/receipt.json --b1 B1/receipt.json
```

本次仅运行[夹具测试](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/tests/test_latchmoe_dataset_pair.py#L108-L165)，**41 项通过**。[核验器](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/src/vllm_hust_benchmark/latchmoe_dataset_pair.py#L309-L368)按请求清单、参数摘要、worker 身份及正式请求窗的 `calls/waves` 增量核对。B0 前后都须为零，B1 若只在预热命中则为 `not-exercised`，计数回绕、重置或两个增量只有一项为零会拒绝。失败请求保留，`matched-evidence` 也不产生质量分。这里的 waves 只适用于对应固定槽协议，不能套作所有 MoE 的通信计数。

[`vllm-hust-benchmark experiment`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/src/vllm_hust_benchmark/cli.py#L925-L947)会把参数交给另行检出的 DeepLinkEngine，缺少 `deeplink.py` 返回 2。已有站点可显式指定 `DEEPLINKENGINE_ROOT`，先按[单组示例](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/README.md#L15-L32)用 `--dry-run` 核对配置和实际引擎，两组各跑一次。若只拿到历史 msServiceProfiler 导出，可在 [vllm-hust-profiling](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/README.md) 运行 `python3 scripts/analyze_top10.py --data-root "$RUN_DIR"`，先核对[目录约定](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L125-L166)。脚本需要 benchmark JSON 与对应 `parsed/` 下的表，不能直接解析上面的原生 NPU trace。默认随机场景也没有证明触发两卡 MoE。

</details>

### 稀疏注意力的两条路径

MoE 的 top-k 决定 FFN 使用哪组权重。稀疏注意力的 top-k 决定当前 query 读取哪些历史位置。二者都可能遇到填充与索引开销，但 token→专家分配数不能当作 KV 页数。

#### 先在 CPU 检验 Quest

CPU 先比较候选页和实际读到的内容。移植到设备后，先比 dense 与插件全页模式，隔离接入和搬运。再比全页与限额模式，观察少读的收益能否覆盖选页和缺页成本。

<details>
<summary>Retrieval-DSA · 25 项 CPU 测试通过、4 项设备测试跳过</summary>

vLLM-HUST [Retrieval-DSA](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/README.md#L1-L18) 用每页 RoPE 后 key 的逐维极值给候选页打分。[`select`](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/src/hust_quest/cache.py#L8-L19) 按 query 每维正负分别乘上界或下界，选择至多 `budget − 1` 张已完成的页，尾页保留。标量参考会将索引移到 CPU，实际路径要另查向量化准入、共享热池与回填。运行前在该公开提交根目录准备 CPU 版 PyTorch 和 NumPy。

```bash
QUEST_TEST_DEVICE=cpu PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}" python3 -m unittest discover -s tests -v
```

本地 29 项中 **25 项通过，4 项设备测试跳过**。[参考测试](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/tests/test_cache.py#L12-L50)逐头对照页集合和稀疏输出，在 15/16/17 等跨页边界核验 `unique = hits + misses` 与 `restore_bytes = misses × unit`。FP32 的 atol/rtol 均为 1e−5，BF16 均为 0.02，只用于该参考。再看[32K 热池测试](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/tests/test_qwen35.py#L14-L30)的首批驻留比例和淘汰。通过这些检查仍需对原生 dense 单独测任务质量。

</details>

<details>
<summary>910B3 的候选实验 · 32K 调用计数、选页预算、热池和连续回放</summary>

**复现入口。** [项目环境](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/docs/ascend.md#L1-L18)是 910B3、CANN 9.1.0、PyTorch 2.10.0、torch-npu 2.10.0.post4、NumPy 1.26.4，两个 HUST 宿主各有本地改动。按说明准备 `QUEST_RUNTIME`、两份宿主和独立解释器。下例要求模型目录名含 `Qwen3.5-35B-A3B`。这是移植候选，固定版 910B2 尚无同配置执行证据。

```bash
ASCEND_RT_VISIBLE_DEVICES=0,1 bash scripts/run_ascend.sh \
  "$MODEL" --qwen35 --length 32768 --steps 32 --rounds 3 --batch 1 --tp 2
```

1. [启动器](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/scripts/run_ascend.sh#L7-L47)先跑设备单测，再顺序跑 dense、quest、full。[实际脚本](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/scripts/bench_model.py#L24-L77)使用 TP2 BF16、MRv1、eager、APC 与异步关闭、chunked prefill 预算 4,096，seed 17 合成输入，greedy、忽略 EOS。每组预热一次再测三轮。`quest` 与 `full` 都加载 `ascend,hust_quest`、`HUST_QUEST=1` 和 [`QuestWorker`](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/src/hust_quest/worker.py#L7-L21)。full 允许全页，仍经插件的数据管理路径。先用 full 对 dense 看接入及搬运，再用 quest 对 full 看减少访问后选择和缺页的净成本。
2. **别把选页率当成驻留率。** 单请求脚本每页 16 token，每头预算 **205** 页，热池 613 页加尾页，初始驻留 **614/2,048**。按 [`summarize_q35.py`](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/scripts/summarize_q35.py#L21-L78) 查每 rank 的 30 个线性注意力层、10 个稀疏层。每个插件组的每个 rank 应有 `3 × 8 × 10 = 240` 次 prefill、`3 × (32−1) × 10 = 930` 次 sparse 调用，首个输出来自 prefill。检验 `restore_bytes = misses × 16,384`，分别记录 prefill 回填、每步恢复 MiB、选中 token 比例、TTFT、TPOT、每轮 `32 / wall_s` 和逐 token 一致率。缺一组、漏 rank、零调用或计数不符，先停在覆盖检查。这里还要**独立验收身份**。[汇总脚本](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/scripts/summarize_q35.py#L27-L63)允许缺 `full.json`，只核两份 worker 和两份计数，按列表顺序配对。用合成数据，缺 full 或重复 rank 都能通过。另核三组齐全，每组实际 TP rank 恰为 `{0,1}`，同轮按 rank、进程和设备绑定前后快照，再做差分。[插件统计](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/src/hust_quest/worker.py#L16-L32)没有显式附上这些身份时在 worker 侧补记。缺少证据就停止比较。这里没有设备跑分。
3. [连续 SWE 回放](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/docs/ascend.md#L47-L54)另需至少 1,500 个合规的 16K–32K 历史，使用每头 **103** 页、共享热池 25%、自然 EOS、最多 512 token。不能混用两种预算。通用 Worker 还[限制 MRv1、eager、同步调度等条件](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/README.md#L20-L47)，不与 KV connector 或 kv-tiering 叠加。退回 dense 时恢复原 worker、插件列表与环境并重启。连续回放另看完成率、输出长度和任务得分，公开仓没有随附历史原始结果。

</details>

#### 再核对模型原生索引

在[模型原生索引](industry.md#稀疏注意力要跟到哪一页)上，先固定同一批 query 和历史位置对照稀疏核，再恢复选择算法与 dense 比。分别记有效位置数、不同物理页数、读回字节和任务质量。

<details>
<summary>固定版 SFA 和 SM90 回归 · 空行、非有限值与下一步复用</summary>

固定版有 SFA 路径时，在 Ascend 测试环境运行 `python3 -m pytest -q tests/ut/attention/test_sfa_v1.py -k 'indexer or sparse_flash_attention'`。[索引元数据缺失应报错](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/attention/test_sfa_v1.py#L335-L360)，[算子测试有 mock](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/attention/test_sfa_v1.py#L400-L427)。服务上跟随 [`AscendSFAImpl`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/sfa_v1.py#L2024-L2073)，取有效 query 数、索引器自己的 block table、cache write 和选择输出。`skip_topk` 可以复用索引，MTP 层仍可能更新 key。再查 [NoPE、量化和设备分派](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/sfa_v1.py#L1650-L1684)。DeepSeek-V4 另有[索引器的串行、多流、复用分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/models/deepseek_v4/indexer.py#L437-L490)，不要把 Quest 的页预算当成原生选项。

固定同一 KV、query、位置和因果边界，先将所选索引逐项 gather 做参考，检查越界、未来位置、空行和非有限输出。再对比 dense，分列索引、读回、attention 和整步代价。12 月 31 日合入的 [SGLang #59099](https://github.com/sgl-project/sglang/pull/59099) 提供了 [BF16 回归](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/test/registered/kernels/ops/attention/test_tilelang_dsa_zero_rope.py#L559-L619)。在 SM90 的 SGLang 环境运行 `python3 -m pytest -q -rs test/registered/kernels/ops/attention/test_tilelang_dsa_zero_rope.py -k single_pass_ignores_nonfinite`。65 token、8 头、KV 长度 64，RoPE 尾维与 top-k 取 `(0,2112)`、`(64,2304)`。首行全掩码，其余行仅 13 个有效位置，填充值 −1，首尾 KV 行注入 NaN 或 Inf。只把分数掩掉仍可能发生 `0 × NaN`。保持图档位，移动全掩码行并改输入后回放，检查输出全部有限且与参考的 atol/rtol 均为 0.04。该改动针对 SM90 单遍 TileLang，作者提交时 GPU 编译与数值验证待做，不能当作 NPU 修复。

</details>

## 跨平台复现实验

下面用相同问题串起各引擎。先钉住各自的版本，按项目环境分别运行。比较同一平台下一个改动造成的差异，跨平台只对齐路由、通信和计时定义。

<details>
<summary>CUDA 复现 · vLLM、DeepEP 的微批句柄、DeepGEMM 布局和共享流</summary>

### vLLM 和 DeepEP 的交接

1. **确认谁负责交换。** 在支持的 CUDA 模型上用相同 DP 和 EP，固定 eager，分别指定 `--all2all-backend allgather_reducescatter`、`--all2all-backend deepep_v2`。[参数列表](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/parallel.py#L83-L103)与[实际解析](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/parallel.py#L167-L191)要一起看。旧值 `pplx`、`naive` 会告警回退，`auto` 受硬件、模型、拓扑约束。某些 [FlashInfer MoE-EP 后端](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/serving/expert_parallel_deployment.md#L34-L46)内部完成 dispatch 和 combine，框架绑定 `passthrough`，没有单独的框架 AllToAll。
2. **先跑通信库。** [vLLM 文档](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/serving/expert_parallel_deployment.md#L14-L20)列出的 NCCL 下限 2.30.4 不够覆盖这里的 [DeepEP 提交](https://github.com/deepseek-ai/DeepEP/blob/009ee50ae7f076c2e73a15318a4429a442971c5f/README.md#L51-L63)。后者要求 Hopper 或更新、CUDA ≥ 13.1、PyTorch ≥ 2.10、NCCL ≥ 2.32.3、支持 `std::format` 的 C++20，机内 NVLink、跨机 RDMA。保留运行期编译器，核对实际加载的 NCCL。按[开发和测试说明](https://github.com/deepseek-ai/DeepEP/blob/009ee50ae7f076c2e73a15318a4429a442971c5f/README.md#L92-L112)运行 `bash develop.sh`、`python3 tests/ep/test_ep.py`。该脚本自己拉起本机 worker，多机时 WORLD_SIZE 和 RANK 按节点填。排除首次编译后再计稳态，[超时](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/parallel.py#L438-L451)也可能来自慢编译，deepep_v2 会终止进程。
3. **回到集成层。** [`_do_dispatch`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L152-L224)按跨 DP 最大 token 数及 SP 切分，向上取 2 的幂再受缓冲容量限制。选未到上限且 SP=1 的 256/257 两格，看容量是否跳至 512。检查 `do_cpu_sync`，捕图中不能同步 CPU 计数。DBO 用两个微批句柄槽。[combine](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L437-L476)先取对应槽并完成加权，要求 BF16，DBO 有自己的接收时序。非 DBO 的异步路径追到 receiver 的 `event.current_stream_wait()`。只量 Python 返回会漏掉等待。
4. **再加冗余。** 在同一 NVLink 域分别跑 `python3 tests/ep/test_lb_get_redundancy_mapping.py` 和 `python3 tests/ep/test_prefetch_weights.py`。[映射与预取](https://github.com/deepseek-ai/DeepEP/blob/009ee50ae7f076c2e73a15318a4429a442971c5f/README.md#L345-L355)用域内专家编号，空槽 −1。每个参与者分配同形同序的独立 LB 缓冲，即使没有副本也参加 collective。将权重与量化尺度用同一映射搬入，等待返回事件 `.wait()` 后才能消费。再把副本 ID 映回原专家逐 token 比较。这些原语没有证明 vLLM 默认就会逐批调它们。

**单独核对 grouped GEMM。** 在 [DeepGEMM 的 SM90/SM100 环境](https://github.com/deepseek-ai/DeepGEMM/blob/09e7d8e7edfb12b84042526bff814844b2c1dbbf/README.md#L31-L38)编译后，从仓根运行 `PYTHONPATH="$PWD/tests${PYTHONPATH:+:$PYTHONPATH}" python3 -m pytest -qs tests/test_fp8_fp4.py -k test_m_grouped_gemm_masked`。对照 [masked 与前缀和布局](https://github.com/deepseek-ai/DeepGEMM/blob/09e7d8e7edfb12b84042526bff814844b2c1dbbf/tests/test_fp8_fp4.py#L211-L259)，固定权重、量化 recipe、N/K 与每专家行数，分别按两种布局编码。检查 `valid_mask` 上的重复确定性、参考误差和实际有效 M。再将热点行数推过 `expected_m_per_group`，看实际 kernel 与补齐变化。脚本有随机生成，严格配对需保存并复用同一份数据，不能直接用相邻两行时间作差。

**单独检查共享流。** vLLM [共享专家分支](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/runner/shared_experts.py#L141-L172)通过输入就绪与输出就绪两个 event 交接。[回归](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/kernels/moe/test_shared_experts_stream.py#L17-L40)可在 CUDA/ROCm 运行 `python3 -m pytest -q tests/kernels/moe/test_shared_experts_stream.py`，检查进入嵌套流后 vLLM 和 PyTorch 的当前流一致、wait 后输出等于 `2x`。此用例验证流状态恢复。收益还要回到启用共享专家的真实层量汇合时间。

</details>

### 同一台 950 的两种带宽

DeepEP-Ascend 按接收的逻辑字节计算，含本地 token。DeepGEMM-Ascend 只计远端拉取和推送，时间却含整段融合计算。二者的 GB/s 不能直接相除。

<details>
<summary>DeepEP-Ascend · 八卡交换命令与作者的计量范围</summary>

**只看交换。** [DeepEP-Ascend 准备条件](https://github.com/deepseek-ai/DeepEP-Ascend/blob/574659ecb8808515d9c7dc1e42a49dfc0f4ddf71/README.md#L25-L36)要求 A5、UBMEM 与域内通路，多 rank 用偶数，跨域另需 UB_RTP。按[项目样例](https://github.com/deepseek-ai/DeepEP-Ascend/blob/574659ecb8808515d9c7dc1e42a49dfc0f4ddf71/README.md#L269-L287)激活对应 CANN 并构建扩展，在空闲端口、已分配八卡上执行。首次 JIT 单列。

```bash
export EP_AVOID_RECORD_STREAM=1 TASK_QUEUE_ENABLE=0 HCCL_IF_BASE_PORT=48361
export ASCEND_GLOBAL_LOG_LEVEL=1 ASCEND_PROCESS_LOG_PATH=/tmp/deepep-ascend-logs
mkdir -p "$ASCEND_PROCESS_LOG_PATH"
python3 tests/ep/test_ep.py --num-processes 8 --num-ai-cores 32 \
  --num-tokens 16384 --hidden 7168 --num-topk 6 --num-experts 256 \
  --dispatch-dtype fp8 --test-first-only
```

[作者报告](https://github.com/deepseek-ai/DeepEP-Ascend/blob/574659ecb8808515d9c7dc1e42a49dfc0f4ddf71/README.md#L9-L21)在 950DT、CANN 9.2.0、专用 PoC HDK、netlayer 1 外部 Clos，Python 3.12、PyTorch 2.13.0+cpu 与 torch-npu 2.13.0rc1 验证。用上述 EP8 形状，16,384 为每 rank 容量，32 AI Core / 64 AIV，专家对齐 128、无 bias，FP8 dispatch 配行主序 scale，BF16 combine，每 rank 预热 10、采样 50、刷缓存。各 rank dispatch **373–375 GB/s**、combine **345–347 GB/s**，含发起和排空，不含最终 epilogue。[分子](https://github.com/deepseek-ai/DeepEP-Ascend/blob/574659ecb8808515d9c7dc1e42a49dfc0f4ddf71/tests/ep/test_ep.py#L412-L430)按接收 token 的逻辑张量字节，**包括本地 token**。复测把 dtype 换成 bf16，分别留 [URMA、epilogue、cached](https://github.com/deepseek-ai/DeepEP-Ascend/blob/574659ecb8808515d9c7dc1e42a49dfc0f4ddf71/tests/ep/test_ep.py#L446-L485) 和整层结果。不能据此推断 910B2 的 HCCL 线速。

</details>

<details>
<summary>DeepGEMM-Ascend · 均匀和偏斜的融合核校验</summary>

**再看融合。** [DeepGEMM-Ascend](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/README.md#L22-L48) 当前构建说明要求 CANN 9.3.0。另建兼容环境，验证两个扩展可共同加载，按[参考实现](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/tests/test_mega_moe.py#L120-L144)准备 DeepEP-Ascend、TileLang 及子模块。在该仓根目录跑两次，只换路由。

```bash
for dist in uniform skew; do
  python3 tests/test_mega_moe.py --num-processes 8 --hidden 5120 \
    --intermediate-hidden 2304 --num-experts 384 --num-topk 6 \
    --num-tokens 256 --routing "$dist"
done
```

[保留默认的共享专家和正确性检查](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/tests/test_mega_moe.py#L405-L436)，`--skip-baseline` 在此还会跳过参考校验。默认参考有 BF16 局部舍入差异，[整体与最差 token 的误差](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/tests/test_mega_moe.py#L18-L34)都要小于 5e−6。按[计数公式](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/tests/test_mega_moe.py#L295-L321)远端每条分配只记 FP8 拉取与 BF16 推送，`字节 = 远端分配数 × hidden × 3`，不含本地、scale、元数据和缓存影响。分子取 rank 均值，分母取最慢 rank 的完整 kernel 时间。上一个实验的带宽与这里不能直接相除。

</details>

<details>
<summary>同一热点 · DeepInfer 权重搬迁与 TensorRT-LLM 辅助槽复用对照</summary>

### 同一热点的迁移方式

**DeepSeek DeepInfer。** 先把[两窗例子](#用两个窗口检验放置)按 `[step, 层, 逻辑专家]` 组织。读 [`schedule_experts`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/eplb/policy.py#L47-L87)，先决定副本，再按每层「各步最重 rank 的行数之和」贪心安排物理槽。对 `[8,0]`、`[0,8]` 两步，先合并再取最大是 8，逐步求最大再相加是 16。输入若只剩窗口总量，就丢掉了这个差别。对照[合成倾斜的作用域测试](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/tests/unit/test_moe_profile_scope.py#L25-L42)，异常退出也要恢复真实路由。

在该项目编译完成的环境运行 `python3 -m pytest -q -rs tests/distributed/test_expert_shuffle.py::test_expert_shuffle_intranode`。[CUDA 分支](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/tests/distributed/test_expert_shuffle.py#L139-L158)需 8 卡，测 IPC。[NPU 分支](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/tests/distributed/test_expert_shuffle.py#L169-L187)用 4 卡、每 rank 8 槽、两层，构造非对称镜像地址，[往返变更布局](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/tests/distributed/test_expert_shuffle.py#L211-L240)，每步核验两个权重张量。跟随[机内搬运](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/eplb/shuffle.py#L139-L164)记录写镜像和同步、远端读与卡内复制、wait、重复槽本地补齐及组同步。通过只说明该合成映射下权重搬对，线上路由、拓扑和迁移预算仍需自己的证据。

**NVIDIA TensorRT-LLM。** [HALO-Q 的配置样例](https://github.com/NVIDIA/TensorRT-LLM/blob/2b49149c116ba72d7abb21646825f3d29114b798/examples/wide_ep/ep_load_balancer/README.md#L282-L318)适用于 SM100/103/107、同一可 multicast 的 NVLink 域、受支持 NVFP4 模型、attention DP、纯 EP，EP 为 2–32 的偶数。先设置 `CUDA_SCALE_LAUNCH_QUEUES=4x` 再初始化 CUDA。以 384 个专家、EP8 为例，在[压测命令](https://github.com/NVIDIA/TensorRT-LLM/blob/2b49149c116ba72d7abb21646825f3d29114b798/examples/wide_ep/ep_load_balancer/README.md#L35-L45)改用 `--tp 8 --ep 8 --config ./config_per_layer_dynamic.yaml`。配置按样例设 `MEGAMOE_CUTEDSL`、`mode: per_layer_dynamic`、`num_slots: 416`、`auxiliary_sms: 4` 和 `cuda_graph_config: null`，每卡额外 4 槽。保持相同路由，仅把 `helper_slot_mode` 从 `per_layer_resident` 换为 `shared_banks`。前者能复用同层上次专家，后者轮换两套共享缓冲并重新搬运。对照[计划与就绪代次](https://github.com/NVIDIA/TensorRT-LLM/blob/2b49149c116ba72d7abb21646825f3d29114b798/tensorrt_llm/_torch/moe/fused_moe/per_layer_dynamic_eplb/layer.py#L344-L380)，统计实际拷贝量、最后一个槽就绪时刻、等待和 KV 余量。该模式关闭 decode 图，对照组也要关图。模型、draft 或专家布局不支持时保留失败信息。

</details>

<details>
<summary>SGLang 低时延接收、双 910C 原始计数复算与 FlashRebalance 生效判断</summary>

### SGLang 的分派和有效计数

参照 [GLM-5.1 W4A8 的两节点 A3 样例](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/docs/src/snippets/configs/zai-org/glm-5.1-ascend.jsx#L91-L134)核对完整环境和拓扑。`--moe-a2a-backend deepep --deepep-mode auto` 是其中两个开关。确认启动日志最终仍为 auto 后，分别送纯 decode 与带 extend 的批次。按 [`resolve`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/utils.py#L403-L421) 和 [`_get_impl`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L1384-L1392)，前者 low_latency，后者 normal。低延迟的 [`dispatch_b`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L1062-L1077)还要执行 hook 或等事件，才能消费 `masked_m`。CUDA 对照遇 [FlashInfer CuteDSL FP4](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/arg_groups/moe_hook.py#L814-L849) 会强制 auto 走低延迟，显式 normal 会被拒绝。通常显式 normal 也会关图，直接比较默认吞吐会混入捕图差异。

**两卡都收到 64 份分配，真实路由也可能是 64∶0。** [SAGE 分布式并行 · P5](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization?view=analysis&problem=p5&card=pr-sglang-47574) 对应的 [SGLang 双 910C 微测原始计数](https://github.com/AkiYangDev/sglang/blob/b091064f791ab77afd47b9ffb2e8f49b58dd4c67/eplb-micro-20261031/deepep_counts.json)里，每卡预留 8 行、4 行有效，top-8。两种构造下 DeepEP 接收计数都是 64∶64。从发送端剔除 padding、按目的 rank 汇总，均衡组是 32∶32，偏斜组却是 64∶0。把有效行降到零，接收计数仍是 64∶64。[NPU DeepEP 的默认统计路径](https://github.com/sgl-project/sglang/blob/9f4ee2cc165b2072890fac5c90afa2a4550fefce/python/sglang/srt/eplb/expert_distribution.py#L413-L418)改用屏蔽后的 TopK ID，是为了让 EPLB 看清有效分配，不代表实际搬运也变少。此处图回放的是计数器，dispatch/combine 走 eager。诊断慢层还要对照物理接收量和最后完成的 rank。

在[原 JSON](https://github.com/AkiYangDev/sglang/blob/b091064f791ab77afd47b9ffb2e8f49b58dd4c67/eplb-micro-20261031/deepep_counts.json#L1-L21)中，隐藏维 7,168、64 专家、容量 128、HCCL 缓冲 512 MiB，torch 2.10.0+cpu、torch-npu 2.10.0.post6、sgl-kernel-npu 2026.9.0、deep-ep `1.0.0+00db6cd6.cann.9.1.0.b243`，未加载模型。把 `deepep_counts.json` 下载到当前目录，按[均衡](https://github.com/AkiYangDev/sglang/blob/b091064f791ab77afd47b9ffb2e8f49b58dd4c67/eplb-micro-20261031/deepep_counts.json#L1168-L1217)与[偏斜](https://github.com/AkiYangDev/sglang/blob/b091064f791ab77afd47b9ffb2e8f49b58dd4c67/eplb-micro-20261031/deepep_counts.json#L2354-L2402)两段复核。每卡 2 行有效时本地复算分别为 16∶16 和 32∶0，接收端仍为 64∶64。[主线](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/eplb/expert_distribution.py#L439-L456)的 NPU 默认 DeepEP 统计也取掩码后的路由，另选 recorder 模式须重新检查。

```bash
python3 -B - <<'PY'
import json
with open("deepep_counts.json", encoding="utf-8") as f:
    data = json.load(f)
for mode, run in data["runs"].items():
    for row in run["summary"]:
        n = row["valid_rows_per_rank"]
        send = [row[f"sender_rank{i}"] for i in range(2)]
        recv = [row[f"receiver_rank{i}"] for i in range(2)]
        assert sum(send) == 2 * n * data["topk"]
        assert row["recorder_graph_replay"] and row["combine_exact"]
        print(mode, n, send, recv)
PY
```

**验证重排。** 固定同一旧表、新表和层集合，区分 [NPU 的 `migrate_expert_weights`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/eplb/expert_location_updater.py#L159-L188) 与非弹性 CUDA 的 FlashRebalance。后者[检查 EP 是否覆盖 WORLD](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/eplb/flash_rebalance.py#L265-L322)。达到投票条件时各 rank 核对布局和传输格式。映射不一致会报错，个别 rank 不支持、显式限制 P2P 分块或启用 `SGLANG_EXPERT_LOCATION_UPDATER_LOG_METRICS` 都可能使快路径失效。查 `FlashRebalance: EPLB fused transfer` 和完成归约，保存迁移层数、实际复制的权重与尺度、尾部等待和前后台时延。没有这条日志时先排除零变更及错误设备分支。

</details>
