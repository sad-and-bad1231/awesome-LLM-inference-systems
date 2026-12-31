# 解码加速 · 组织与固定平台

[← 专题入口](../decoding-acceleration.md) · [工业实现](industry.md) · [研究问题与论文](papers/README.md)

**把同一请求追到下一轮，再量每个有效输出的成本。** 固定平台是 910B2（A2）。设备结果均来自原项目。下文把 CPU 复算、源码分支与待上机实验分开，未另跑 NPU 或 GPU。

| 要解释的现象 | 先做哪个对照 |
|---|---|
| 只有 CPU，想知道 MTP2 到底算了几行 | [按预填充标记拆开 894 个批次](#核对-mtp-每步的真实行数)，再看[验证器的加速上界](#验证再快能否收回提案成本)。 |
| 910B2 上接受变多却没有提速 | [跑相同权重和请求](#固定平台实验) → [检查两轮游标](#从草稿追到下一次目标前向) → [分开采 trace 和计时](#只变并发再单独采-trace)。 |
| 图已捕获，哪些步真的复用 | [目标与草稿各自的图](#decode-图回放了究竟跑了几行) → [Exact-Chunk 的 4095 / 4096 行反例](#图档与负载工具)。 |
| 换版本或加 MOD 后接受率跳变 | [逐步计数](#把接受率还原成计数) → [升级时核对客户端](#升级后重算同一个分母) → [vSpec 切档](#复算-vspec-双卡实验)或 [DiffSpec 检索](#复查-diffspec-的检索边界)。 |

[引擎实现](industry.md#open-source-ecosystem) · [各版计数器](industry.md#what-the-serving-code-actually-controls) · [版本、设备与记录方法](../README.md#固定实验平台) · [组织实测](#组织资源--公开-mod) · [版本与设备差异](#版本与设备差异) · [跨框架对照](#跨框架对照) · [同题对照](papers/README.md#同题对照)

## 固定版本源码

### 固定平台实验

[固定实验平台](../README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

**最小对照。** 沿 [SAGE 的联合预算问题](https://workbench.sage.org.ai/#/topics/speculative-decoding?view=analysis&problem=physical-budget)，锁定模型、精度、采样、拓扑和到达流。先以纯目标 AR 验证输出，再开固定深度 DSpark，最后只改变自适应验证开关。每轮草稿上限记 K，客户端并发记 C，批量或其上限记 B。MRv1 / MRv2 是两代 model runner。

<details>
<summary>固定版读数约定 · 采样、联合预算与跨轮计数</summary>

**每轮多提交的 token 能否抵消验证成本？** 同模型、同精度、同采样参数与到达流，先比纯目标模型与该模型支持的一种固定 K 投机配置，再只变并发。查看[调度器接收与回滚](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2113-L2147)、[无效候选扣减](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2961-L2978)和[统计定义](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L26-L49)。普通 AR 投机的[平均接受长度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L106-L117)按 `1 + 接受的草稿 token / 草稿轮数` 报告，不能用它直接推算每秒交付量。

**先对齐两轮。** 沿 [SAGE 的联合预算问题](https://workbench.sage.org.ai/#/topics/speculative-decoding?view=analysis&problem=physical-budget)，分开记录本轮待验槽、无效槽、实际 query 边界、图填充、下一轮提案数和最终输出。固定版日志没有独立的物理验证行计数，需从 runner 和 trace 核实。未指定 runner 时，[普通文本通常走 V2，`ngram` 与独立 `draft_model` 默认走 V1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L98-L132)。[单卡 n-gram 示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/one_card/spec_decode/test_ngram.py#L13-L29)用查找长度 3–5、K=3。对照 V1 提案器时可将纯目标也设为 `VLLM_USE_V2_MODEL_RUNNER=0`。若 PA 同时改走 FIA，先对齐可用的共同 attention 路径，否则报告组合变化。以下按 910B2 核查源码，不含本地设备计时。

</details>

1. **先确认能跑。** 有匹配的 Qwen3-8B 目标和 block7 草稿时，按下方单卡示例检查显存与实际图捕获。无专用草稿权重时，另做 [MRv1 n-gram 对照](#从草稿追到下一次目标前向)。原生 MTP 可查 [Qwen3.8-Flash-Next 同机 TP8](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/models/Qwen3.8-Flash-Next.md#L420-L457)，多机 DSpark 可查 [DeepSeek-V4.1 双机 DP2/TP8](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/models/DeepSeek-V4.1-Flash.md#L2637-L2650)。两组都须另建同拓扑基线。
2. **再确认进入目标分支。** 固定 K 与自适应组均用 MRv2、目标 FULL_DECODE_ONLY 和草稿 eager。找出同批量、同上下文长度下送验行数确实缩短的步。如果全程都验满，不能据此评价裁剪收益。固定版日志没有逐步物理行数，要读 runner 和 trace。
3. **最后判收益。** 无采集进程按 AR / 固定 K / 自适应轮换顺序起服务。定长生成比成本，自然停止另比质量。正确性、尾延迟和失败率都满足同一约束后，再比较每秒合格完成数。

#### 单卡先跑通一次验证

用 `PROBE=1` 保存重复请求的 ID，投机组另取明细。`PROBE=0 TRACE=0` 重启做计时。诊断再用 `TRACE=1` 单独启动，不把抓取、编译和捕获时间混入稳态。

<details>
<summary>环境、权重与服务启动 · ar、dspark、adaptive、dflash 每次只选一个</summary>

按[配套矩阵](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)准备 Python 3.10–3.12、CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7，涉及 Triton 时核对 triton-ascend 3.6.0.post2。先记 `npu-smi info`、两仓 SHA、镜像摘要、`python -m pip show vllm vllm-ascend torch torch-npu`、worker 实际导入位置、模型与 tokenizer 修订。用分配给本次试验的空闲卡，固定同一张卡、同一份目标权重。公开示例给出配置，具体卡型、内存和图捕获仍须现场验证。

用 Bash 在服务端和客户端两个终端设相同的 `MODEL`（本地 Qwen3-8B 路径）、`ARM`（先 `ar`，随后 `dspark`、`adaptive`，最后可单测 `dflash`）和 `OUT`（每次启动独立的新目录）。`DRAFT` 指向与目标配套的本地 [DSpark block7](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L433-L467) 或 [DFlash b16](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L262-L272) 目录。下例把 DFlash 的并发上限也收至 8，便于对齐。先用 `PROBE=1` 诊断，计时另起进程并在各组都设 `PROBE=0`。服务终端每次只启动一组。

```bash
set -eu
: "${MODEL:?}" "${ARM:?}" "${OUT:?}"
mkdir -p "$OUT"
args=()
case "$ARM" in
  ar) ;;
  dspark|adaptive|dflash)
    spec=$(python3 - "$ARM" "${DRAFT:?}" <<'PY'
import json, sys
arm, path = sys.argv[1:]
cfg = dict(method="dflash" if arm == "dflash" else "dspark",
           model=path, num_speculative_tokens=7)
if arm != "dflash":
    cfg.update(enforce_eager=True, enable_adaptive_verification=arm == "adaptive")
print(json.dumps(cfg))
PY
)
    args+=(--speculative-config "$spec")
    if [[ ${PROBE:-1} == 1 ]]; then
      args+=(--per-request-spec-decode-metrics detailed)
    fi ;;
  *) echo "unknown ARM" >&2; exit 2 ;;
esac
if [[ ${TRACE:-0} == 1 ]]; then
  args+=(--profiler-config '{"profiler":"torch","torch_profiler_dir":"./decode-trace","torch_profiler_with_stack":false}')
fi
VLLM_USE_V2_MODEL_RUNNER=1 vllm serve "$MODEL" --served-model-name decode-check \
  --host 127.0.0.1 --port 18032 --tensor-parallel-size 1 \
  --max-model-len 4096 --max-num-seqs 8 --gpu-memory-utilization 0.8 \
  --seed 17 --generation-config vllm --no-enable-prefix-caching \
  --compilation-config '{"cudagraph_mode":"FULL_DECODE_ONLY"}' \
  "${args[@]}" >"$OUT/serve.log" 2>&1
```

`dspark → adaptive` 只改变验证预算开关。两组都保持[草稿 eager](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/dspark/speculator.py#L138-L146)，目标允许 FULL 回放。先看 [`init_speculator` 的实际类](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/__init__.py#L62-L95)，再看 [`use_confidence_head`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dspark/speculator.py#L106-L114) 和[写入的逐位置信度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dspark/speculator.py#L182-L199)。缺头或读不到有效置信度时，保留固定 K 组，不把其他估计器当成这一组。按[插件限制](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L391-L396)排除 PP、PCP、DCP、LM head TP、LoRA 及目标纯 eager / PIECEWISE，另核对权重许可。DFlash 换了权重与生成算法，需单独与纯目标比较。[Ascend 指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L469-L482)提示低延迟负载可能变慢，高并发还要排除 API 瓶颈和本来就很高的接受率。

</details>

<details>
<summary>客户端发两次相同的贪心请求，核对 ID、usage 与每步计数</summary>

客户端先检查单请求。保留返回的 ID、停止原因和用量。投机组送一条 prompt、`n=1` 才能归属[逐请求字段](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L581-L636)。`detailed` [要求已启用投机](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L1659-L1666)，流式模式还要[显式索取 usage](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/speculative_decoding/acceptance_metrics.md#L70-L86)。

下列检查适用于 `PROBE=1`。客户端的 `ARM` 必须与当次服务一致。投机报告缺字段时保留响应并以非零状态结束，零步单列为未触发。

```bash
base=http://127.0.0.1:18032
set -eu
curl -fsS "$base/health"
for n in 1 2; do
  curl -fsS "$base/v1/completions" -H 'Content-Type: application/json' \
    -d '{"model":"decode-check","prompt":"1, 2, 3, 1, 2, 3, 1, 2,","temperature":0,"max_tokens":32,"n":1,"return_token_ids":true}' \
    -o "$OUT/one-$n.json"
done
python3 - "$OUT" "${ARM:?}" <<'PY'
import sys, json
from pathlib import Path
arm = sys.argv[2]
if arm not in {"ar", "dspark", "adaptive", "dflash"}:
    raise SystemExit("unknown ARM")
missing = False
ids, requests = [], set()
for n in (1, 2):
    x = json.loads((Path(sys.argv[1])/f"one-{n}.json").read_text())
    assert x["id"] and x["id"] not in requests, "duplicate response id"
    requests.add(x["id"])
    seq = x["choices"][0]["token_ids"]
    assert seq and len(seq) == x["usage"]["completion_tokens"]
    ids.append(seq)
    spec = (x.get("metrics") or {}).get("speculative_decoding")
    print(n, x["choices"][0]["finish_reason"], len(seq), spec)
    if arm == "ar":
        assert spec is None, "纯目标组意外返回投机报告"
        print("纯目标组，逐步报告不适用")
        continue
    required = ("num_spec_steps", "num_draft_tokens", "num_accepted_draft_tokens")
    if not isinstance(spec, dict) or any(spec.get(k) is None for k in required):
        print(arm, "投机报告缺失或缺少计数字段，无法验收")
        missing = True
        continue
    assert all(type(spec[k]) is int and spec[k] >= 0 for k in required)
    a, d = spec.get("per_step_accepted"), spec.get("per_step_drafted")
    if spec["num_spec_steps"] == 0:
        assert spec["num_draft_tokens"] == spec["num_accepted_draft_tokens"] == 0
        assert a in (None, []) and d in (None, [])
        print(arm, "有零步记录，未触发")
    elif not a or not d:
        print(arm, "逐步数组缺失或为空，无法验收")
        missing = True
    else:
        assert len(a) == len(d) == spec["num_spec_steps"]
        assert all(type(x) is int and type(y) is int and 0 <= x <= y
                   for x, y in zip(a, d, strict=True))
        assert sum(a) == spec["num_accepted_draft_tokens"]
        assert sum(d) == spec["num_draft_tokens"]
        print(arm, "逐步报告有效")
from itertools import zip_longest
print("首处分叉（从 0 计）", next((i for i, (x, y) in
      enumerate(zip_longest(*ids)) if x != y), None))
if missing:
    raise SystemExit("投机报告不完整，请核对 ARM、PROBE 和服务端启动参数")
PY
```

</details>

先比较纯目标两次的 `choices[0].token_ids`，再逐一与投机组比。遇差异，保留首个分叉前的相同前缀，重放该前缀的下一步 logits，排查近似并列、分支状态与采样条件。补测不重复文本、首位拒绝、全接受、EOS、文本 stop、长度截断、取消后槽位复用。非贪心单列分布和任务质量，不能把不同随机轨迹的逐 ID 差异直接判成错误。

#### 只变并发，再单独采 trace

先跑 C=1、4、8，每档 32 条，输入 512、输出 128，预期总输出为 4,096 token。计时和逐 ID 正确性分两轮核对。`request-rate inf` 以完成速度补位，适合找退化点。固定流量复测用[带时间戳的相同请求轨迹](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2141-L2154)，同时保存排队时间。

<details>
<summary>无采集计时 · 预热、三档并发、同窗计数器和延迟复算</summary>

```bash
for c in 1 4 8; do
  vllm bench serve --backend vllm --base-url http://127.0.0.1:18032 \
    --model "$MODEL" --served-model-name decode-check \
    --dataset-name random --random-input-len 512 --random-output-len 128 \
    --random-range-ratio 0 --ignore-eos --temperature 0 --repetition-penalty 1 --seed 17 \
    --num-prompts 32 --num-warmups 4 --request-rate inf --max-concurrency "$c" \
    --percentile-metrics ttft,tpot,itl,e2el --metric-percentiles 50,95 \
    --save-result --save-detailed --result-dir "$OUT" --result-filename "c$c.json"
done
```

**明细能证明什么？** [固定版客户端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L252-L288)累加文本并取 usage，[结果文件](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1278-L1302)不保存逐 token ID、停止原因或 `[DONE]`。即使 `--extra-body` 要求 `return_token_ids`，客户端也未收集它们。[计数回退](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L605-L632)还可能重分词。`--seed` 固定客户端负载，采样另固定温度和重复惩罚。

**单独查正确性。** 在仓库根目录用[标准库客户端](../../scripts/check_stream.py)生成一次冻结题单，确认整数 ID 在词表内。每组都用同一文件，按[固定版流式协议](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L401-L424)保存各段 ID、结束原因、usage、`[DONE]` 和错误。仅访问本机，按行读取单个 `data:` 事件。先启动纯目标，再换投机服务，分别执行对应采集行。

```bash
python3 scripts/check_stream.py make 32 512 > plan.jsonl
python3 scripts/check_stream.py capture plan.jsonl 128 18032 decode-check > ar.jsonl
# 服务切至候选后
python3 scripts/check_stream.py capture plan.jsonl 128 18032 decode-check > candidate.jsonl
python3 scripts/check_stream.py compare plan.jsonl 128 ar.jsonl candidate.jsonl
```

这里只核对固定版直连服务。每条非错误事件的 [响应 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L135-L145) 都应为 `cmpl-{request_id}`。长度结束后只收[一条空 choices 的 usage](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L480-L503)，再收 `[DONE]`。查看每行的 `response_id`、`prompt_echo` 和 `error`。输入回显缺失（`missing`）时无法核验，回显不符（`mismatch`）时输入有差异，两者都不能通过。旧采集文件缺这些证据时重新采集。

按 case 配对，排除组内或跨组重复的请求号、缺帧、非定长结束和计数异常后，定位每条首个不同的输出位置。重复 token 合法。串行合成校验与随机并发压测使用不同输入，不能据此前推压测逐条正确。要核验特定并发，另在同一发送端冻结实际题单、顺序与时钟并记录每条原始流。

1. **核对负载。** [随机长度参数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1887-L1907)固定时，32 条各 128 个输出应合计 4,096。失败、提前结束和非预期重分词要逐条查。客户端[优先取 usage，缺失时可能重分词](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L605-L624)。保留原始计数和墙钟。详细结果可能含响应内容，只在本地保管。
2. **核对分母。** [压测前后取差](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1092-L1132)，读结果 JSON 的 [`spec_decode_num_drafts`、`spec_decode_draft_tokens`、`spec_decode_accepted_tokens`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1335-L1345)，分别记为 R、D、A。总接受率为 `A/D`，JSON 中报百分数，平均接受长度为 `1+A/R`。分母为零时标为不可用，纯目标本来就没有这组字段。`/metrics` 的 [`vllm:spec_decode_num_*_total`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L180-L195) 必须同模型、同进程、按 engine 区分，排除重启与其他流量。[Ascend 工具](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tools/spec_decode_metrics.py#L31-L66)可在预热后抓基线，`position="0"` 是[首位](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L249-L263)。
3. **判定收益。** 交替启动对照与候选，按独立启动报告每轮输出量、墙钟、TTFT、TPOT、端到端延迟和失败率。用相同题单再做自然停止及评分。正确性达标、相同延迟约束下每秒完成的合格请求增加，才支持对应负载的服务收益。32 请求只用于排查，尾延迟需扩大样本。

**先用下面的脚本查三份结果。** 对照[结果字段](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1278-L1301)。`bench serve` [会汇总端点内所有匹配的计数器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L196-L246)，所以压测窗口应独占。任一侧拿不到指标或者 D 没增长，结果会缺整组投机字段。先单独核对 `curl -fsS "$base/metrics" | grep '^vllm:spec_decode'`。这里的逐位置值是 0–1 比例，总接受率才乘 100。固定版客户端的完整位置统计之和应为 `A/R`。

```bash
python3 - "$OUT" <<'PY'
import json, math, sys
from pathlib import Path

for c in (1, 4, 8):
    x = json.loads((Path(sys.argv[1]) / f"c{c}.json").read_text())
    print(c, "done/failed", x["completed"], x["failed"],
          "out/s", x["total_output_tokens"] / x["duration"],
          "p95 ms", x["p95_ttft_ms"], x["p95_tpot_ms"])
    if (x["completed"], x["failed"], x["total_output_tokens"]) != (32, 0, 4096):
        print("check workload and failures")
    if x["input_lens"] != [512] * 32:
        print("check input lengths")
    if x["output_lens"] != [128] * 32:
        print("check output lengths")
    if ((x["completed"], x["failed"], x["total_output_tokens"]) != (32, 0, 4096)
            or x["input_lens"] != [512] * 32 or x["output_lens"] != [128] * 32
            or x["total_input_tokens"] != 32 * 512 or any(x["errors"])):
        print("整轮排除定长比较，保留原始异常报告", c)
        continue
    samples = [(end-first)*1000/(n-1) for end, first, n in
               zip(x["latencies"], x["ttfts"], x["output_lens"], strict=True) if n > 1]
    if samples:
        print("mean TPOT ms", sum(samples)/len(samples))
        assert math.isclose(sum(samples)/len(samples), x["mean_tpot_ms"], abs_tol=1e-6)
    keys = ("num_drafts", "draft_tokens", "accepted_tokens")
    r, d, a = (x.get("spec_decode_" + k) for k in keys)
    if None in (r, d, a) or r <= 0 or d <= 0 or not 0 <= a <= d:
        print("no usable spec counters", r, d, a)
        continue
    pos = x.get("spec_decode_per_position_acceptance_rates", [])
    print("R/D/A", r, d, a, "accepted %", 100*a/d, "mean length", 1+a/r)
    if not pos or not math.isclose(sum(pos), a/r, abs_tol=1e-8):
        print("check positions, engine labels and reset")
PY
```

</details>

**如何读结果。** [固定版 TPOT](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L605-L632) 对输出超过一个 token 的成功请求逐条用 `(latency−ttft)/(output_len−1)` 计算，再看分位数。[输出吞吐](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L744-L754)按成功输出总数除以整轮墙钟。两者还要与非空内容的间隔分开。一次返回多个 ID 可以降低 TPOT，同时让用户等更久才看到下一段。

<details>
<summary>单独采集 · 从本机启停 profiler 到每个 rank 的 trace_view.json</summary>

把上面服务脚本放在单独的新工作目录运行，设 `TRACE=1`，端口只监听回环。先按探针命令预热，再从同一目录执行下列命令。[采集说明](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L34-L94)中的接口若报 404，先查服务是否启用 profiler。[NPU profiler](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L29-L61)不能与 `msmonitor_use_daemon` 同开。以下两条串行请求只检查链路，重现高并发退化时把循环替换成同一批触发请求。

```bash
set -eu
base=http://127.0.0.1:18032
(
  curl -fsS -X POST "$base/start_profile"
  trap 'curl -fsS -X POST "$base/stop_profile"' EXIT
  for i in 1 2; do
    curl -fsS "$base/v1/completions" -H 'Content-Type: application/json' \
      -d '{"model":"decode-check","prompt":"1, 2, 3, 1, 2, 3, 1, 2,","temperature":0,"max_tokens":32,"n":1,"return_token_ids":true}' \
      -o "$OUT/trace-$i.json"
  done
)
python3 - <<'PY'
from pathlib import Path
from torch_npu.profiler.profiler import analyse
runs = [p for p in Path("./decode-trace").rglob("*ascend_pt") if p.is_dir()]
assert runs, "check server working directory and profiler configuration"
for p in runs:
    analyse(str(p.resolve()))
PY
```

到 [ASCEND_PROFILER_OUTPUT](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L90-L115) 查 `trace_view.json` 与 `kernel_details.csv`。按相同原调度步对齐各 rank，先标记目标回放、logits 通信、验收与写回，再找草稿首步、后续步及 D2H 事件。看最慢 rank 暴露在关键路径上的等待，避免把重叠工作相加。[单独采调度进程](industry.md#从哪条时间线看真实请求)才能把 worker 的空档与调度区间配对。

</details>

#### 从草稿追到下一次目标前向

一次 `sample_tokens` 跨了两轮。以普通自回归 MRv2 为例，第 t 步先验证上一步留下的候选，更新本轮状态，再为 t+1 提案。只按日志出现顺序把相邻的 K 和接受数相除，容易配错轮次。用 `(原调度步, request_id, rank)` 关联事件，每步另存 `idx_mapping` 和活跃请求数。下列内部量需断点或短暂插桩，普通 profiler 不会自动给出数组值。

| 在哪儿看 | 留什么证据 | 哪个反例最有用 |
|---|---|---|
| **draft** · [Ascend 重建提案器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L233-L241) → [Core 写入下一步草稿](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L2225-L2269) | 保存实际类、上限 K、本次 `num_spec_tokens`、有效列与置信度。DSpark [逐位用前一个 token 修正 logits](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dspark/speculator.py#L175-L198)，把块前向和串行选词分开计时。 | 只改变下一步批大小，检查尚在验证的旧候选。草稿列被置为 −1 时，回查首步前向是否已经发生。 |
| **verify** · [NPU execute_model](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L706-L755) → [协商图档](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1750-L1815) → [输入压紧](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L953-L1028) → [FULL 回放或调用模型](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1993-L2021) | 对照 `scheduled_spec_decode_tokens`、`cu_num_logits.diff()`、真实 query 边界和 [`num_tokens_after_padding`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1112-L1129)。纯 decode、每请求 1 个基础行时，目标验证草稿行数等于真实 logits 行数减 1。 | [成本表和预算](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L309-L349)缩短逻辑验证后，检查 FULL 描述符是否真缩小。若开 [LM head TP](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1193-L1211)，还需查 padding 后投影的行数。 |
| **commit** · [采样分支](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1635-L1653) → [更新状态](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L2212-L2225) → [调度器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2110-L2149) | 对照 `num_sampled`、`num_rejected`、调度器游标、设备游标、最后一个已算位置和最后一个已输出 ID。整批无待验草稿时查普通采样分支。 | 贪心时在测试夹具中构造首位不匹配，检查[普通验收只保留匹配前缀并返回目标纠正词](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/rejection_sampler_utils.py#L111-L149)。全接受则追加 bonus。两者末尾新输出都可能仍待目标前向。下一步不能读到被拒的后缀。抢占后另查 `output_is_stale`。 |

<details>
<summary>没有专用草稿权重时做 n-gram，换原生 MTP 或 DeepSeek-V4.1 时核对部署条件</summary>

未指定 runner 时，[普通文本通常走 V2，`ngram` 与独立 `draft_model` 默认走 V1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L98-L132)。[单卡 n-gram 示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/one_card/spec_decode/test_ngram.py#L13-L29)使用查找长度 3–5、K=3，该组[整组跳过了默认 CI](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/one_card/spec_decode/test_ngram.py#L9-L13)，这里只取参数。

**没有专用草稿权重时。** 在同一目标上另做一对 MRv1 对照。两组都设 `VLLM_USE_V2_MODEL_RUNNER=0`，实验组加 `--speculative-config '{"method":"ngram","prompt_lookup_min":3,"prompt_lookup_max":5,"num_speculative_tokens":3}'`，分别发重复和不重复的前缀。查 [V1 的 CPU 查找与 NPU 分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L2037-L2067)。若显式指定 MRv2，[工厂](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/__init__.py#L43-L53)接入已更新的历史，未匹配处[填上次采样值](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/ngram/speculator.py#L136-L148)。先比查找到的长度和填充值，不能用送验槽数代替命中数。

**换原生 MTP 时。** 从 [Qwen3.8-Flash-Next 的 A2 同机命令](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/models/Qwen3.8-Flash-Next.md#L420-L457)复核 W4A8、TP8/DP1、EP、上限 8 请求、APC + `mamba-cache-mode align`、异步和目标 FULL_DECODE_ONLY。先移除该命令的 `--speculative-config` 建基线，再依次用 K=1、3。示例 `qwen3_5_mtp` 在 [Core 规范化为 `mtp`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/speculative.py#L1141-L1149)，确认 `AscendMTPSpeculator` 和实际 MTP 层调用次数。不要将 K=3 当成三个独立权重头。另看 [DeepSeek-V3.2-Exp 的单层复用提醒](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L198-L222)和 [FIA TND 的 K+1 ≤ 16 检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L273-L282)。手设 FULL 图时复核捕获大小是否为 K+1 的整数倍。

**换 DeepSeek-V4.1 时。** 即使权重前缀是 `mtp.*`，[也要选 DSpark](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/speculative.py#L1365-L1375)。发布摘要列 W8A8，[固定版模型表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/models/DeepSeek-V4.1-Flash.md#L45-L74)还区分 W4A8。按 [A2 双机同部署脚本](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/models/DeepSeek-V4.1-Flash.md#L2637-L2650)核对 W4A8、DP2/TP8/EP16、[K=5、草稿 eager、目标 FULL_DECODE_ONLY](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/models/DeepSeek-V4.1-Flash.md#L2683-L2707)。指南确认启动、图文短测和 16K 输入服务，未验证长上下文高并发。单卡 Qwen 示例不能替代这条链。

</details>

#### 分开改变提案深度和验证预算

普通 GQA 先对齐 attention。固定版 [`using_paged_attention`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L288-L306) 有投机配置即返回 false，纯目标还看设备、头维度、图模式和 `pa_shape_list`。在 [`attention_v1`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1296-L1307) 上逐步核对 `forward_paged_attention` / `forward_fused_infer_attention` 与实际 kernel。观察到 PA→FIA 时，另做同样采用 FIA 的纯目标对照。若不能对齐，只能报告组合变化。

一次只改变提案深度或验证预算。跨过批量门槛时，先看本轮验几行，再看下一轮草稿首步是否仍执行。运行时 K=0 仍有可能加载权重、更新 KV、切换 attention 路径，需另起纯 AR 对照。

<details>
<summary>按批定 K、K=0 与按请求缩短验证 · 用 2→3 和 4→5 请求触发边界</summary>

| 改动 | 固定版本中从哪里核实 |
|---|---|
| 按批切 K | [批量表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L779-L814) `num_speculative_tokens_per_batch_size` 按[本步排入的请求数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1485-L1490)查表。异步调度用它填[下一轮占位](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/async_scheduler.py#L25-L50)，本轮仍验旧候选。按文档示例，排入 64→65 条请求时，新 K 从 3 降至 1，在途请求本轮仍可有 3 个待验槽。该表不支持 DSpark。[Core](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L1039-L1075) 在 DP>1 清表并回退到固定 K，MRv1 保留动态表时会把 FULL 图改为 PIECEWISE。[Ascend](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L2118-L2135) 遇 DCP>1 且表仍在则报错。 |
| K 降为 0 | MRv2 [普通 MTP](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/__init__.py#L80-L95) 经[插件版本分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/target_dependent_ar/speculator.py#L589-L611)调用[共享草稿循环](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/mtp/speculator.py#L17-L29)，先回放首步图或[执行草稿前向和采样](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L450-L472)，再[填 −1 返回](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L276-L300)。[普通 DFlash](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/dflash/speculator.py#L248-L278) 收到运行时 K，但[每请求宽度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dflash/speculator.py#L58-L63)仍按配置上限加一[选择图档](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/dflash/speculator.py#L454-L469)。[对外只交回 K 列](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L2238-L2269)不代表省掉相同数量的前向。另设不加载草稿的纯 AR 对照，分别计时草稿首步和后续步。 |
| 改验证长度 | [MRv1 的 DSpark / DFlash 探索路径](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L708-L733) 用 `additional_config.dynamic_spec_config`，Qwen DSpark 读置信头，DFlash 用最大词概率，[取回候选时](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L2323-L2344)按请求切前缀，未给长度则原样返回。[MRv2 的 DSpark 示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L446-L467) 用带置信头的权重和 `enable_adaptive_verification`。[缺 FULL 图、启用 LoRA 或 PP>1](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L3001-L3028) 会报错，另查[后端是否支持设备变长](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L465-L502)。 |

**在小批量复现边界。** 支持按批切 K 的 MTP 组可把表缩成 `[[1,2,3],[3,4,1],[5,8,0]]`，上限 K=3、最大请求数 8。用足够长的解码分别跨过 2→3、4→5，核对每步实际排入数。另跑同负载固定 K=3、1 和纯目标。要试 MRv1 的置信度方案，按[配置示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L747-L770)把 `dynamic_spec_config.method` 设成与草稿一致，初始预算 5、更新间隔 50、阈值 0.7。至少跨一次更新时间，再读裁剪前后长度。不要同时改另一个开关。

</details>

<details>
<summary>单测长前缀滑窗、验收算法与 synthetic 的使用边界</summary>

**长前缀下单测草稿滑窗。** 本版[加窗口会影响默认 runner](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L69-L89)，[显式环境变量优先](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L99-L133)。按[窗口说明](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L496-L532)给对照和候选都设 `VLLM_USE_V2_MODEL_RUNNER=0`，都把上下文上限提到 8,192，先跑长前缀的 DSpark 或 DFlash，再只给候选加 `--additional-config '{"draft_window_size":2048}'`。核对原生训练窗口与逐段接受长度。[MTP 会忽略窗口，DeepSeek-V4 原生 DSpark 另有退化告警](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/spec_decode/llm_base_proposer.py#L416-L453)。DFlash 和 DSpark 已把 query 计入序列长度，偏移取 0，EAGLE3 的上下文长度另加 K。

[滑窗是块对齐的](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/spec_decode/utils.py#L63-L112)。本页用 CPU 数组模拟，块长 128、窗口 2,048、偏移 0 时，序列长度 4,223→4,224 会使首块列从 16 移到 17，窗口内长度从 2,175 跳到 2,048。DSpark 要在[换成分组块表后再裁](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/spec_decode/llm_base_proposer.py#L2598-L2617)，否则序列变短却仍可能读到最老的块。[写入槽位](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/spec_decode/llm_base_proposer.py#L2109-L2118)还要按完整块表寻址。比较裁剪前后的首尾块、绝对写入槽和目标完整上下文，不能只看平均接受长度。

**验收器也要对齐。** [MRv2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L852-L882) 的 `rejection_sample_method="block"` 用[累积联合比与残余质量](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/spec_decode/rejection_sampler_utils.py#L150-L185)，[与 synthetic 互斥](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/rejection_sampler.py#L162-L175)。同一 EAGLE3、K=3，先在温度 0 确认贪心分支不变，再在相同非零温度（如 0.8）对比 standard 与 block 的输出分布、任务得分、接受长度和采样时长。[MRv1 的 Block / Entropy Verify](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L884-L912) 从 `additional_config.rejection_sampler_config` 进入，可能改变精度，必须另设质量约束。

**只测验收开销时。** 另开 K=3 代理组，按[合成验收说明](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/speculative_decoding.md#L1008-L1030)添加 `"rejection_sample_method":"synthetic","synthetic_acceptance_rates":[0.9,0.6,0.3]`。[逐位无条件生存率](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/speculative.py#L537-L543)之和为 1.8，理想完整轮的平均接受长度为 2.8，截短和无效槽会改变观察值。它绕过概率匹配，不能用于报告自然接受率、答案质量或无损加速。

</details>

#### 把接受率还原成计数

**复现[两请求示例](industry.md#从一次提议追到下一轮输入)。** 甲乙各排 3 个草稿，另各有 1 个待算 token。普通 MRv2 纯 decode，无语法过滤、抢占、截停和无效槽。假设[主机按滞后置信度和耗时表](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L309-L350)只给两个草稿槽。当前置信度按甲、乙为 `(0.9,0.9,0.5)` 和 `(0.6,0.7,0.8)`，[前缀连乘排序](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L46-L72)后最高的 0.90、0.81 都属于甲。甲接受 1 个，乙只采一个目标词。

| 哪个观测点 | 数值 | 解释 |
|---|---|---|
| [CPU 临时均分](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L371-L390) | query 暂为 `[0,2,4]`，`cu_num_logits_np` 仍为 `[0,4,8]` | 部分准入时主机 logits 数组保留上界，不可拿它做逐请求减法。 |
| [设备重排](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L411-L446) → [Ascend runner](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1112-L1126) | 设备 `query_start_loc` 与 `cu_num_logits` 的真实部分为 `[0,3,4]` | `num_draft_tokens_per_req=[3,3]` 仍是排入数，整批 `num_draft_tokens=2` 已是准入数。 |
| [采样器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/rejection_sampler.py#L455-L461) → [实际 logits 行减采样数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/input_batch.py#L520-L533) | `[3,1]−[2,1]=[1,0]` | [设备游标](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/input_batch.py#L603-L614)从真实 query 数扣掉拒绝数，净增 `[2,1]`。 |
| [调度器预记](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1616-L1630) → [排入数减接受数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2110-L2135) | `[4,4]−[2,3]=[2,1]` | 未准入的四个槽也要撤回。两个拒绝数不同，两端有效前缀相同。 |

**反例与判据。** 用 CPU 版 PyTorch 调用[分配函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L46-L72)和[主机压紧函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L352-L390)，预算 0、2、6 时按容量累加基础行可得 `[0,1,2]`、`[0,3,4]`、`[0,4,8]`。交换请求槽后按 ID 还原。若下一步读到拒绝后缀，先查行到槽的映射、前缀边界和历史写回。此处只核对数组，未运行设备内核。

固定版看[调度器接收与回滚](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2113-L2147)、[无效候选扣减](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2961-L2978)和[统计定义](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L26-L49)。只统计这一步，按请求投机轮数 `R=2`、计入草稿 `D=6`、实际送验 `V=2`、接受 `A=1`。日志 `A/D=1/6`，送验后 `A/V=1/2`，[平均接受长度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L106-L117)为 `1+A/R=1.5`。本例中调度器撤回数减设备拒绝数即为未准入量，不能把回滚量全算成采样失败。

<details>
<summary>语法全滤仍记一轮、文本 stop 缺直方图与 5 个 ID 只产生一次 ITL</summary>

**边界示例**　同一调度步，A 排 4 槽、语法过滤 1 槽、接受 2 个，B 排 1 槽、接受 0 个。按请求计 2 次草稿，总接受率为 2/4，平均接受长度为 1 + 2/2 = 2。第 2 位只有 A 提出且通过，[日志逐位置接受率](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L107-L118)仍是 1/2，分母不是提出该位置的次数。统计后调度器还会[按停止条件截短输出](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2493-L2510)，吞吐要另数实际交付。

**再加一个全被过滤的请求。** 上例中另有 C 排 1 槽，被语法过滤 1 槽，仍返回一个目标 ID。按 [`make_spec_decoding_stats`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2961-L2978) 的顺序，检查非空在前，扣减在后，传给 `observe_draft` 的是 `(0,0)`。因此 R 从 2 变 3、D 保持 4、A 保持 2。总接受率仍为 50%，平均接受长度降为 `1+2/3`。这能区分“没排入候选”和“排入后全部失效”。另查 `log_stats`，关闭统计时没有这些样本。

**一次回传 5 个 ID，用户到底拿到多少？** 固定 Core 版本里，投机接受计数先于 scheduler 的 EOS／长度截断；即使过了这关，[frontend 也先记 generation tokens 和 ITL，再检测文本 stop string、移除尾部 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L717-L775)。CPU 对照：同一个 runner 返回 5 个 ID，无停止条件时 engine 计 5、最终保留 5；若第 3 个 ID 补全文本 stop string，engine 仍计 5、最终只保留 3，且 [stop string 本身可以不出现在文本里](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/detokenizer.py#L132-L153)；若 scheduler 的剩余长度上限只有 2，则 engine 和最终都计 2。[Chat Completions 非流式 usage](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/chat_completion/serving.py#L1148-L1157) 按最终 ID 数，不是把可见文本重新 tokenize。

可见文本重新分词后的长度可能与最终保留的 ID 数不同，usage 字段和内容间隔要分别核对。

**ITL 也要看观察点。** [Core 统计](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L547-L554)对请求每次回传记一次间隔：距上次 125 ms 的回传即使含 5 个 ID，也只产生一个 125 ms 样本，不是五个 25 ms 样本。比 MTP 配置时，分别报告对齐时间窗内的墙钟／最终 ID 数，以及用户端有内容的 chunk 间隔；后者不要和 engine ITL 混为一个分布。

**请求结束却找不到接受直方图。** 固定版[仅在 Core 有结束原因时随输出传统计](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2275-L2280)。先用长度终止，再把同前缀的末段改为文本 stop。若第二组先在 frontend 结束，即使 `/metrics` 增长也可能缺逐请求记录。保留两份响应与终止位置，切勿把缺字段补成零。

</details>

<details>
<summary>两种拒绝数的逐请求验算 · 从槽位到游标</summary>

**为什么同一轮会有两个拒绝数？** 以 MRv2 自适应验证的纯 decode 为例，A、B 各排 3 个草稿，各另有 1 个待算 token。无语法过滤、抢占或截停。假设[主机按滞后置信度和耗时表](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L309-L350)只给两个草稿槽，[CPU 临时均分](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L371-L390)的 query 边界是 `[0,2,4]`。若两请求当前置信度为 `(0.9,0.9,0.5)` 和 `(0.6,0.7,0.8)`，[前缀连乘排序](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L46-L72)让 A 的 0.90、0.81 胜出。[设备重排](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L411-L446)后边界是 `[0,3,4]`，B 只剩基础行。[Ascend runner](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1112-L1126) 的 `num_draft_tokens_per_req` 仍是 `[3,3]`，整批 `num_draft_tokens` 已是 2。

若 A 接受 1 个、B 接受 0 个，返回 ID 数为 `[2,1]`。[采样器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/spec_decode/rejection_sampler.py#L455-L461)按[实际 logits 行减采样数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/input_batch.py#L520-L533)得拒绝数 `[1,0]`，[设备游标](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/input_batch.py#L603-L614)推进 `[3,1] − [1,0] = [2,1]`。调度器先[预记](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1616-L1630) `[4,4]`，再按[排入数减接受数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2110-L2135)回滚 `[2,3]`，净推进相同。若日志窗口只含这一步，接受率为 **1/6**，按准入草稿槽重算为 **1/2**。按请求 ID 和原调度步对齐净推进，再比下一步 logits。未准入的槽没有发生目标拒绝采样。

</details>

### Decode 图回放了，究竟跑了几行？

在上述固定版本的 **MRv2** 上，以下是源码分支和 CPU 最小反例，不是设备计时。先分开看请求阶段、图输入形状、attention 参数和最终输出。

图内额外的段既不产生新请求，也不能计入送验。

**压紧后还等什么？** [目标层使用 FIA](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L597-L605) 时，自适应验证会[读回真实 query 边界](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1013-L1034)和[序列长度](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1069-L1070)。FULL 图若只多 token 行、没有多余请求行，还会[追加一段填充](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1563-L1584)。例如将 `[0,3,4]` 填至两请求、6 行的图，FIA 用 `[0,3,4,6]`。另一路是采样后[异步复制已算长度、下一步等事件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1444-L1487)，仅[满足指定模型及 backend 条件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1348-L1415)才省去这条依赖。分别标注两次读回和下一步实际等待，比较相同图档的墙钟时间，不累加重叠区间。

<details>
<summary>末段 prompt 仍可匹配 Decode 图，20 行图仅 10 行归属真实请求</summary>

| 现象 | 可复核的最小对照 |
|---|---|
| 回放 Decode 图的请求仍在填 prompt | [Core 阶段判定](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1298-L1351)在未启用 PCP 时，把已有上下文、这步只补 **1 个真实 prompt token** 的请求纳入 Decode 图候选。例：prompt 101，已算 100，本轮 1 个 prompt token + 4 个占位草稿，可以得到均匀宽度 5，`has_prefill` 仍为真；从 0 开始或这步补 2 个真实 token 都不满足该分支。能否回放还要匹配[捕获描述符](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L106-L133)，而 Ascend [仍从 prompt 缓冲取真实输入](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1043-L1058)。 |
| 图有 20 行，不代表验证了 20 行真实数据 | 非自适应验证时，两个各有 5 行的真实请求若命中四请求、每请求 5 行的 FULL 图，[runner 输入](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L895-L914)有 10 个归属真实请求的输入行和 10 个图填充行；[FIA 对齐](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1503-L1546)将累积 query 边界从 `[0,5,10]` 补到 `[0,5,10,15,20]`。普通 GQA 的 [FIA 查询边界](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L340-L371) 和 [KV 写入切片](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1226-L1239) 分开计，填充行不代表额外提交；实际 kernel 做了多少工作还要看 backend 和 trace。 |

**图档怎么选。** 动态 K 下，[Core 按每种 K+1 的最大请求数分别生成候选大小](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L2389-L2440)。将 trace 按 `(K, 真实请求数, 实际 query 行, 图行, backend)` 分组，比较同一图档内和跨档的耗时。若从 K=3 降到 1 后两组仍然执行同样大小的图，先看填充和选词，再决定是否需要增补捕获档位。

</details>

910B2 属 A2。先看目标与草稿各自的实际 backend。即使同为昇腾，950 的专用分支和 A3 的实测也不能直接代入。

<details>
<summary>A2 与 A5 的选择条件、FA3、CANN FlashAttn 与索引写入</summary>

**910B2 会用 950 的草稿核吗？** [设备映射](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L58)把 910B2 归入 A2，950 归入 A5。[本版发布说明](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/release_notes.md#L3-L12)中，MiniMax-M3.1-Flash 只列 A3 和 950DT。下列 MiniMax-M3 系列 DSpark 普通 GQA 草稿仅用于核对选核条件。A2 验证 DSpark 可另选发布表中的 DeepSeek-V4.1-Flash，仍须核对 W8A8 权重和卡数。

若改用 W4A8，请按对应权重重新核对拓扑及卡数，不能沿用 W8A8 的部署配置。

[A2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L297-L313) 有[可选 FA3 路径](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1754-L1815)，要匹配架构、安装 `flash_attn_npu_3`，且 PP、PCP、DCP 均为 1，关闭自适应验证，Q 为 FP16/BF16 且 KV 不量化。[A5](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L355-L375) 的[设备长度 CANN FlashAttn](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1687-L1721) 同样限制 Q 和 KV，另查加载标签。`dspark_head` 加载 [MiniMax Flash 的两种指定草稿](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1724-L1751)时还要求草稿 `enforce_eager`。普通非 PCP 的 GQA 未命中专用分支时，[选择器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L306-L355)回到 `attention_v1`。分别核对目标和草稿的实际 backend，不能从型号推出命中。

**分配预算会读回索引吗？** [Ascend worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/worker/__init__.py#L81-L85) 在[分配器作用域内](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/worker/patch_adaptive_verification.py#L13-L37)接管写入入选标记的 `index_fill_`。按[设备分派](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L2096-L2105)，[910B2 保留原操作](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L1018-L1026)，[950 改用 scatter_](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L1998-L2031)，避开该版 A5 原生路径把索引转到主机的同步。测这一段时固定候选和预算，单独查 top-k 后的索引写入，不把后面 FIA 的长度读回算进去。

</details>

**测量顺序。** 同一组请求先分开报纯 decode 与混入短 prefill 两类步数。逐步记录真实请求的 query 边界、图档填充后形状、实际 backend 与 replay，再用**无采集 decode 墙钟 / 实际提交 token**比较配置；诊断 trace 单独采。仅看到 FULL 标记、同一日志中的 token 数或相同接受长度，都不能给验证成本归因。

## 组织资源 · 公开 MOD

从 [SAGE 项目卡](https://workbench.sage.org.ai/#/group-mods) 找适用条件，按下表区分组件、离线生成和服务。以下引用各项目的公开记录。复测时按项目锁定宿主、补丁及权重，不能直接外推到固定平台。

E24/R36 指 24 个执行位与 36 个驻留位，单独 R 才表示请求上的投机轮数。先查公开版本和实际触发，再决定是否能在本机重放。

[双卡动态调深](#复算-vspec-双卡实验) · [MTP 行数复算](#核对-mtp-每步的真实行数) · [图档与负载](#图档与负载工具) · [DiffSpec 检索](#复查-diffspec-的检索边界) · [验证成本](#验证再快能否收回提案成本) · [状态与采样](#状态重用和采样首调用)

<details>
<summary>八项公开项目的宿主、激活条件、历史实测和失败记录</summary>

| 一轮中改变了什么 | 公开项目 | 对照重点 |
| --- | --- | --- |
| 草稿读取的历史 | [DiffSpec 昇腾适配](https://github.com/vLLM-HUST/vllm-ascend-hust-diffspec/blob/ff87ed12432e58e676a4295de7b0b5624b478a39/README.md#L27-L71) · [检索计数](https://github.com/vLLM-HUST/vllm-ascend-hust-diffspec/blob/ff87ed12432e58e676a4295de7b0b5624b478a39/diffspec/runtime.py#L1170-L1214) | `draft_context_policy=diffspec` 才启用，遇 prefill 或混合批跳过，FULL 回放报错。线性验证取[最后已提交 query](https://github.com/vLLM-HUST/vllm-ascend-hust-diffspec/blob/ff87ed12432e58e676a4295de7b0b5624b478a39/diffspec/runtime.py#L1245-L1297)，剔除拒绝后缀再跨 TP 合并块分数。完整原始 KV 仍在。[合并版回归](https://github.com/vLLM-HUST/vllm-ascend-hust-diffspec/blob/ff87ed12432e58e676a4295de7b0b5624b478a39/docs/validation-20261115.md#L8-L20)在四张 910B2、TP4、K4、PIECEWISE 的两请求快照上人为加填充行，21 个相关周期均排除填充和拒绝后缀，4 个 rank 在全部 24 个周期选择一致。 |
| 动态 MTP 与补位 | [vSpec](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/e41fbb076056a707eb4c53a15bf59f3afbaf1447/README.md#L88-L105) · [切档条件](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/e41fbb076056a707eb4c53a15bf59f3afbaf1447/src/vllm_hust_vspec/adaptive/runtime.py#L244-L262) | 异步 MTP 默认等运行队列排空才重新选档。[插件 0.15.3](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/e41fbb076056a707eb4c53a15bf59f3afbaf1447/README.md#L3-L5) 默认逐个补位，无草稿步仍保留 GDN 历史。[历史三轮](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/0ce4365692c335f31e2cbbb043d251e7f3d185ec/reports/runtime-mod-review-20261027/research/speculative-mmlu-pro/gamma4/RESULTS.md#L6-L34)在双 910B2、Qwen3.5-35B-A3B BF16、TP2+EP、B16、MMLU-Pro 固定 56 题，匹配原生 MTP4 的 target FULL 档位。候选[三轮均未切档](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/0ce4365692c335f31e2cbbb043d251e7f3d185ec/reports/runtime-mod-review-20261027/research/speculative-mmlu-pro/gamma4/results.json#L173-L320)，生成时间中位数 192.175→187.615 s，输出吞吐中位数 811.05→795.60 tok/s，输出量和截断数不同。[新版复测入口](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/e41fbb076056a707eb4c53a15bf59f3afbaf1447/examples/issue18_frozen56/README.md#L1-L9)还换了图模式和档位。 |
| 原生 MTP 跨流水段 | [CUDA MTP](https://github.com/vLLM-HUST/vllm-hust-cuda-mtp/blob/f55b8bd73d16158829984d0d6c9e13fb22104b64/README.md#L15-L34) · [A6000 对照](https://github.com/vLLM-HUST/vllm-hust-cuda-mtp/blob/f55b8bd73d16158829984d0d6c9e13fb22104b64/experiments/a6000-pp4/RESULTS.md#L13-L61) | Qwen3.5-35B-A3B、PP4×TP1，`probe` 检查宿主，`qualify` 比输出。随机 128 入 / 256 出、贪心 C4、12 条请求，单轮从 120.69 到 159.85 输出 tok/s。MTP1 同时关闭 APC，KV 容量下降 34.1%，另有一条长答不同。 |
| 全词表选词 | [BF16 Greedy](https://github.com/vLLM-HUST/vllm-hust-greedy-bf16-native/blob/5930e2becfe295cfc1aad3f16756fdb2e2780ab4/patches/greedy-bf16-native.patch#L34-L101) · [R10 安装与核验](https://github.com/vLLM-HUST/vllm-hust-greedy-bf16-native/blob/5930e2becfe295cfc1aad3f16756fdb2e2780ab4/README.md#L32-L44) | 纯贪心、草稿长 1–2、无惩罚且不请求 logprobs 等条件下，一次 argmax 再分取目标和补位 ID，否则走原路径。[v2 同卡对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/greedy-bf16-v2-20261124/README.md#L3-L28)用双 910B2、Qwen3.5-35B-A3B BF16、TP2，MMLU-Pro 200 题相对冻结 R10 输出吞吐 +1.88%，平均 TTFT +5.83%，答对 149→147。先核对两个 rank 的激活标记，再查 22 道由对转错和 20 道由错转对的题。 |
| 接受计数写回 | [Accepted State Fusion](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/tools/build_overlay.py#L9-L46) · [激活条件](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/README.md#L16-L32) | [双 910B2，R10，Qwen3.5-35B-A3B BF16，TP2，FULL，MTP2](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/evidence/summary.json#L8-L55)。H2D 后融合收集、写回与尾部填充。8 个活跃行的 eager 同步完成时间 162.89→69.22 μs，图内事件仅 18.74→18.18 μs。[整模十题](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/evidence/summary.json#L58-L131)输出吞吐 −6.39%，答对 10→6，原生两次也有 7 和 10 的波动。未通过筛选。 |
| 混合状态 | [Hybrid Spec MOD](https://vllm-hust.sage.org.ai/plugins.html#hybrid-spec) · [SAGE 公开卡](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/data/group-research/research-atlas.v1.json#L2408-L2416) | 按槽位、归属和代次检查 KV、卷积及 GDN 的提交与回收。Qwen3.5-35B-A3B、Ascend TP2 的两条短输入、单请求 eager、深度 1，18/18 次输出与纯目标一致。仅测 GDN 元数据快速路径，公开卡标为 `import_only`，完整 MTP2 服务仍待验证。 |
| KV 压力下的验证预算 | [SpecBudget](https://vllm-hust.sage.org.ai/plugins.html#specbudget) · [公开汇总](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/specbudget-website-814/README.md#L7-L20) | [维护者说明](https://github.com/vLLM-HUST/vllm-hust-website/issues/814)要求开启自适应验证，核实 `decided>0`、`fallbacks=0`。KV 压力项只收紧单步预算。双 910B2、Qwen2.5-14B/7B、C8、每请求 2,782 输入 token，各跑一次，权重 0→1，全程草稿数从 642 增至 1,068，接受数 294→151（45.8%→14.1%），总耗时 15→18 s。还需逐步预算、轮数和 KV 余量才能检验容量收益。 |
| 验证组件能否支撑端到端加速 | [IntelliStream StateAxis](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/src/stateaxis_speculative_decoding/__init__.py#L8-L41) · [离线证据链](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/EVIDENCE.md#L3-L12) | Qwen2.5-14B BF16，物理 B32，[默认关闭，仅允许组件检查](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/README.md#L5-L24)。只验 K=1–8 的目标输出，不含提案、接受事务、回滚和在线服务。[V163 实机](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/evidence/historical-v163-v168/qwen14b-speculative-verify-component-v163-r07_audit.json#L162-L182)中 K=8 验 9 行，五次耗时中位数从对照的 338.44 ms 降至 82.30 ms（4.112×）。能否节省目标前向要另算，见下方上界。 |

**复算这些结果还需要哪些条件？**

- DiffSpec 两个请求分别输入 4,096 和 4,352 个 token，各输出 256。第二次启动在真实快照上加填充行。vSpec 的 1–16 条请求各占 5 行，PIECEWISE 档位仍不同。
- CUDA MTP 使用四台 RTX A6000，上下文 131,072、显存比例 0.90。种子 42，忽略 EOS。实际先测 ON 再测 OFF，表中按 OFF → ON 列出。那条不同的长答从 314 变为 315 个 token。
- BF16 Greedy 的分场次对照为 1,502.98 → 1,531.21 tok/s。Accepted State Fusion 的输出总量从 28,592 降到 25,888，P95 TPOT 增加 3.22%，文本完全一致 0/10。
- SpecBudget 的宿主为 `0.31.1.post1.dev1+g186a081`。`VLLM_HUST_SPECBUDGET_WEIGHT` 分别取 0 和 1，两组各重启测一次。

</details>

### 让对照组走一遍同样的检查

先做会让优化退出的请求。给贪心采样加 logprobs，给混合状态插入一次取消与同槽重用，或保持负载不变只改压力权重。先验证分支确实切换，再看无采集结果。

<details>
<summary>CUDA 跨段 MTP、R10 两个覆盖件、Hybrid Spec 与 SpecBudget 的检验方法</summary>

- **跨段 MTP**。在同一隔离镜像按 [CUDA MTP 的宿主检查](https://github.com/vLLM-HUST/vllm-hust-cuda-mtp/blob/f55b8bd73d16158829984d0d6c9e13fb22104b64/README.md#L37-L56)运行 `vllm-hust-cuda-mtp probe`，将 JSON 保存为 `host.json`。用本机回环、Ray、PP4 的原始参数数组执行 `vllm-hust-cuda-mtp plan --baseline-argv baseline.json --host-report host.json`，检查补位模型 `Qwen3_5MoeMTP` 的实际加载和 APC 差异。有两套独立资源才跑配对 `qualify`。A6000 记录中 ON 的 7/7 仅是自身检查，混合请求接受 387/603，与 C4 定长随机负载的 1,525/1,542 分开。长答、缓存和取消恢复都要单独复查。
- **R10 采样**。两个覆盖件分开测，底座均为 `2026.11.21.10`。按 [BF16 构建说明](https://github.com/vLLM-HUST/vllm-hust-greedy-bf16-native/blob/5930e2becfe295cfc1aad3f16756fdb2e2780ab4/README.md#L32-L43)用原版 `rejection_sampler.py` 生成独立文件，哈希不合即停。两 rank 检查 `R10_EXPERIMENT_GREEDY_BF16_NATIVE` 和实际 logits dtype。[分支](https://github.com/vLLM-HUST/vllm-hust-greedy-bf16-native/blob/5930e2becfe295cfc1aad3f16756fdb2e2780ab4/patches/greedy-bf16-native.patch#L34-L101)也接受连续 FP32。只给相同请求增加 logprobs，应该回到通用采样，核对首次分叉的 token、argmax 和 top-2 间距。公开评测未列齐所有启动参数，不能按名称认定命中。
- **R10 写回**。在获准使用对应 SDK 的环境按 [构建与验收](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/README.md#L16-L32)运行 `python tools/build_overlay.py /path/to/admitted/r10/sdk ./build` 和 `python -m unittest discover -s tests -v`。E36/R54 下两 rank 既要有预编译 `accepted_state_publication: 1`，也要有真实预热标记 `R10_RESEARCH_ACCEPTED_STATE_PUBLICATION`。检查重排后的活跃前缀和哨兵尾部。[组件覆盖 7 个形状，各 3 次图重放](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/README.md#L7-L14)。[整模首启失败](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/evidence/summary.json#L93-L111)为 `kernel cache miss after JIT seal`，候选用回读的 Triton 缓存恢复，沿用新启的原生对照，计时排除启动。复测应另列冷启动失败率，退出隔离进程恢复原版。
- **证据只到公开卡片时**。Hybrid Spec 用取消后立即重用槽位的短请求，核对旧代状态不会写回新请求。SpecBudget 在同一输入顺序、K 和自适应验证设置下，只改压力权重，逐步保存预算、实际验证数、余量、抢占和完成数。若只有全程计数，无法判断单步预算是否起效。以上是验证设计，公开摘要不足以重建这两套服务。

</details>

### 复算 vSpec 双卡实验

**先查实际切档数。** 双 910B2、Qwen3.5-35B-A3B BF16、TP2，历史 56 题的三轮都没有切档。R11 配对长测的 [MMLU-Pro 两轮](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/eeb8d247d54fbdc4c6a191c981b45e6a7bebb3d6/vSpec0.15.3.post1-result/results.json#L143-L274)则分别切换 23、22 次。按两轮合计，固定 MTP4 为 `1,374,808 / 865.835 s`，vSpec 为 `1,397,484 / 761.317 s`。两者输出量不同，要同时保留分子和墙钟。

2026-12-31 合入的 [vSpec #26](https://github.com/vLLM-HUST/vllm-hust-vSpec/pull/26) 增加 R11 双卡入口。[公开结果](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/eeb8d247d54fbdc4c6a191c981b45e6a7bebb3d6/vSpec0.15.3.post1-result/README.md#L5-L26)把 `0.15.3.post1` 的**安装短测**和 `0.15.3rc1` 的**配对长测**分开。下表为长测。MMLU-Pro 有排队，另两套题 C16。保留自然停止与长度截断。后两套题平均 TPOT 降低，平均 TTFT 却上升。

| 每轮题单 | 原生 4 / 6 / 8 输出 tok/s | vSpec 输出 tok/s | 相对 MTP4 | 两轮平均 TTFT 变化 | 两轮平均 TPOT 变化 |
|---|---:|---:|---:|---:|---:|
| MMLU-Pro 200 | 1,587.84 / 1,542.56 / 1,411.46 | 1,835.61 | 1.156× | −7.83% | −15.09% |
| FrontierScience 160 | 1,136.27 / 1,052.89 / 1,080.04 | 1,288.24 | 1.134× | +7.98% | −10.62% |
| HLE-Verified 纯文本 177 | 1,222.62 / 1,206.99 / 1,221.47 | 1,475.18 | 1.207× | +8.89% | −12.53% |

MMLU-Pro 每轮 200 题，固定 MTP4 答对 150、142，vSpec 为 147、148。HLE 两轮 P95 TTFT 均升高。原生对照随深度调整图档，不能把吞吐比单独归因于切档，更不能视为等质量结论。

<details>
<summary>CPU 验证摘要、两轮输出总量和切换数 · 无需设备或题目原文</summary>

在空目录运行。先核对脚本与清单，保留测量版本。

```bash
set -eu
url=https://raw.githubusercontent.com/vLLM-HUST/vllm-hust-vSpec/eeb8d247d54fbdc4c6a191c981b45e6a7bebb3d6/vSpec0.15.3.post1-result
for name in SHA256SUMS README.md results.json post1-smoke.json verify_summary.py; do
  curl -fsSL "$url/$name" -o "$name"
done
sha256sum -c SHA256SUMS
python3 -BI verify_summary.py
python3 -BI - <<'PY'
import json
rows = json.load(open("results.json"))["rounds"]
for method in ("MTP4", "vSpec"):
    items = sorted((r for r in rows if r["dataset"] == "MMLU-Pro"
                    and r["stage"] == "full" and r["method"] == method),
                   key=lambda r: r["round"])
    print(method, sum(r["tokens"] for r in items), sum(r["wall_s"] for r in items),
          [r.get("switches") for r in items])
PY
```

[校验脚本](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/eeb8d247d54fbdc4c6a191c981b45e6a7bebb3d6/vSpec0.15.3.post1-result/verify_summary.py#L15-L86)可核对 20 组长测和 13 组短测的题数、顺序摘要和收据哈希去重，复算有评分项的分母及吞吐，另一个 `post1-smoke.json` 只随文件清单验摘要。本页用 CPU 复算了上表。摘要未提供原始请求、回答和设备 trace。

</details>

<details>
<summary>长测轮次与评分、旧对照、post1 退出异常及 R11 分支复查</summary>

先分清三份记录。旧版的 56 题没有实际切档。[旧测试](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/0ce4365692c335f31e2cbbb043d251e7f3d185ec/reports/runtime-mod-review-20261027/research/speculative-mmlu-pro/gamma4/RESULTS.md#L6-L17)用同一 14 题各预热 16 token，生成上限 4,000、温度 0、top_p 1、上下文 16,384、批 token 上限 8,192、显存比例 0.9，开启 APC、异步、分块 prefill 和 FULL_AND_PIECEWISE。原生为 A、候选为 B，每组重启，顺序 AB / BA / AB。计时含 generate 和逐请求结果落盘，排除加载、编译、捕图和预热。三轮均从 4 起步、切换 0 次，不能归因于动态调深。

**长测条件。** [记录中的 wheel 与宿主](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/eeb8d247d54fbdc4c6a191c981b45e6a7bebb3d6/vSpec0.15.3.post1-result/results.json#L1-L75)为 `0.15.3rc1`（`0d595aa`）和 `full-answer-b1-20261126-r11`，双 910B2、Qwen3.5-35B-A3B BF16、TP2，36 个服务并发位、批 token 上限 4,096、上下文 32,768、温度 0、服务种子 17。原生对照按实验深度调整图，固定 4/6/8，R11 默认 B1 是 2。vSpec 从 6 起步，候选 2/4/6/8。MMLU-Pro 一次提交 200 题、请求种子 0、输出上限 8,192。另两套题 C16、请求种子 17、关闭思考、输出上限 16,384。种子和上限取自[复现协议](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/2cf7487de96a6e0bc9f9435ed656619e4141b900/examples/r11/README.md#L66-L85)。

[吞吐用各轮输出总和除以客户端耗时总和](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/eeb8d247d54fbdc4c6a191c981b45e6a7bebb3d6/vSpec0.15.3.post1-result/README.md#L28-L53)，排除启动和离线判分。MMLU-Pro 四组各两轮，其余两套题的 MTP6/8 各一轮，MTP4 和 vSpec 各两轮。延迟是请求均值按轮等权平均，MMLU-Pro 的 TTFT 包含排队。自然停止导致输出量不同，后两套题首字更慢。[质量和尾延迟](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/eeb8d247d54fbdc4c6a191c981b45e6a7bebb3d6/vSpec0.15.3.post1-result/README.md#L71-L88)也有限制。HLE 排除 23 题图像输入，MTP4 评分，两轮正确数 54/41 对 44/52，首轮 vSpec 有一条未决，另行补判为错。HLE 两轮相对 MTP4 的 P95 TTFT 增加 6.1% 和 17.4%。FrontierScience 用 MTP2 评分，竞赛题每轮 100 道，原生 60、57 对候选 66、60。研究题 60 道，达到 7/10 算成功，原生 3、5 对候选 3、3，未解析仍进分母。不能据此推定等质量。

**短测和退出异常。** [`post1` 记录](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/eeb8d247d54fbdc4c6a191c981b45e6a7bebb3d6/vSpec0.15.3.post1-result/post1-smoke.json#L1-L49)用 `c850fe8`，同模型、硬件和 R11，新 Python 3.12 环境复用系统依赖，宿主 vLLM 与 Ascend 是各自的 0.28.1、0.25.1rc2 开发构建。22 分 04 秒后出现服务启动日志，一次服务顺序跑 36、17、16 题，69 条请求完成，分别切换 13、26、22 次。后两组未评分，未重跑原生组。退出时两个 worker 超时被强制结束，API 记 `EngineDeadError`。启动器退出码为零，双卡释放。另有 4 次 AOT 缓存保存告警，持久复用未验证。要同时检查服务退出、设备释放和有效输出，不能只查启动器返回码。

**在有配套 SDK 的环境里定位原因。** 按 [R11 预检](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/2cf7487de96a6e0bc9f9435ed656619e4141b900/examples/r11/README.md#L5-L53)区分短测提交和带 Qwen2 EAGLE 兼容修复的 `62563c7`，核对 wheel、实际导入路径、设备映射和题单哈希。先 `mmlu.py --check`，再用 [`vllm-hust-vspec-serve-r11 ... --dry-run`](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/2cf7487de96a6e0bc9f9435ed656619e4141b900/README.md#L9-L20) 生成计划，正式运行换独立输出目录。按 [`native.py --depth 4` 和自适应启动方式](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/2cf7487de96a6e0bc9f9435ed656619e4141b900/examples/r11/README.md#L55-L74)分开启动。双 rank 均应出现 `score_pairs=49 parity=True`，再取 `Online Adaptive summary` 的选择次数及切换差值。缺 SDK 只能做摘要校验，不可在固定版直接套用。

[相邻档控制器](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/2cf7487de96a6e0bc9f9435ed656619e4141b900/src/vllm_hust_vspec/adaptive/adjacent_trial.py#L31-L76)忽略切换后的两次在途完成，同批量下比较 `Σ提交 token / Σ耗时`，批量变化时丢弃旧试探。候选需[超过前后两段原档的较好值并留出余量](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/2cf7487de96a6e0bc9f9435ed656619e4141b900/src/vllm_hust_vspec/adaptive/adjacent_trial.py#L123-L151)。用 [CPU 单测](https://github.com/vLLM-HUST/vllm-hust-vSpec/blob/2cf7487de96a6e0bc9f9435ed656619e4141b900/tests/test_r11_adaptive.py#L23-L64)理解为什么试用不等于晋级。窗口 8、余量 5%、每样本 10 ms、36 行时，原档每步交付 100 个，候选 120 个。回原档若变成 118 个，则仍保留原档。看不到切换时先查请求数是否稳定、候选是否可行和旧反馈是否被丢弃。

</details>

### 核对 MTP 每步的真实行数

**为什么 MTP2 两步的行数不同？** [工作负载仓库 #299](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/pull/299) 的历史 B1 归档是双 910B2、Qwen3.5-35B-A3B BF16、TP2、200 条定长请求的诊断实验。按全程总数，首步行数是次步的 17.54 倍。按首步各层 `num_prefills` 分组后，差异主要集中在带预填充标记的批次。以下在 CPU 解析原始事件，两个 rank 各自得到同一张表。

| 首步的 `num_prefills` | 草稿前向上下文数 | 首步主机有效行 | 次步主机有效行 | 上下文含填充行 |
|---|---:|---:|---:|---:|
| 等于 0 | 745 | 47,880 | 15,960 | 53,218 |
| 大于 0 | 149 | 291,856 | 3,410 | 351,744 |
| 合计 | 894 | 339,736 | 19,370 | 404,962 |

**看最常见的批形。** 无预填充标记的 745 次逐次都是 3∶1，其中 597 次是首步 72、次步 24、外层填充到 80。带标记的 149 次占首步 85.91% 的行。[固定版的草稿路径](industry.md#从一次提议追到下一轮输入)解释为何先处理整段再按请求推进。归档记录的是历史宿主元数据，[主机范围仍不能给出实际设备路由行数](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/vllm-hust-midterm-20261019/m01-recovery/token-accounting-r2/step-summary.json#L80-L90)，最后一列也不能分摊到每个算子。

验收另算。`R=19,038，D=38,076，A=32,141`，接受率 84.41%，平均接受长度 2.6883。`R+A=51,179`，客户端输出 51,200。相差 21，须按请求核对非投机首词、尾步和停止截断。894 个批次和 19,370 个次步行都不能替代 R。

<details>
<summary>CPU 从归档逐条重建 · 核对哈希、时间窗、层间一致性与两张卡</summary>

**同一批请求有三组答案。** 项目历史 [Qwen3.5-35B-A3B BF16、双 910B2、TP2、MTP2、FULL 的 Microflow 负载](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/vllm-hust-midterm-20261019/%E4%B8%AD%E6%9C%9F%E6%B5%8B%E8%AF%95%E6%8A%A5%E5%91%8A.md#L357-L364)采用 E24/R36、KV 重算、APC 和异步调度，使用 MMLU-Pro 200 条突发请求、输出固定 256。[r2](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/edcef7fc0d7236baa143f9e91d01f8be0c6a2996/reports/vllm-hust-midterm-20261019/%E4%B8%AD%E6%9C%9F%E6%B5%8B%E8%AF%95%E6%8A%A5%E5%91%8A.md#L447-L452) 未限客户端并发，成功 200，失败 0。本页在 CPU 上核对了归档摘要及[原始事件配对、各层一致性与尾部](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/tests/test_midterm_mtp_steps.py#L44-L107)。

[`llm-workloads-and-benchmarks@7aa7cdd`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/vllm-hust-midterm-20261019/m01-recovery/token-accounting-r2/step-summary.json#L1-L48) 的 `token-accounting-r2` 是复算输入。先检出该提交，确保 [测试文件](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/tests/test_midterm_mtp_steps.py#L15-L42)、[清单](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/vllm-hust-midterm-20261019/m01-recovery/token-accounting-r2/archive.json#L1-L9)、`step-summary.json` 和 `.part000` 都在。仓库根目录运行以下脚本，只输出计数。

```bash
python3 -BI - <<'PY'
import json, runpy, tarfile
test = runpy.run_path("tests/test_midterm_mtp_steps.py")
test["test_archived_step_counts_and_lifecycle"]()
root = test["ROOT"]
summary = json.loads((root / "step-summary.json").read_text())
with tarfile.open(root / "accounting-v2-evidence.tar.gz.part000", "r:gz") as archive:
    def read(name):
        return archive.extractfile("microflow-token-accounting-r2/" + name).read()
    result = json.loads(read("mmlu-pro.json"))
    start = summary["request_phase"]["start_wall"]
    end = json.loads(read("receipt.json"))["bench_ended_wall"]
    for rank in summary["ranks"]:
        groups = {False: [], True: []}
        for line in read(rank["file"]).splitlines():
            x = json.loads(line)
            if (x["event"] != "forward_enter" or x["role"] != "draft"
                    or not start <= x["wall"] <= end):
                continue
            first, second = x["draft_steps"]
            flags = {v["scalars"]["num_prefills"] for v in first["layers"]}
            assert len(flags) == 1 and None not in flags
            groups[flags.pop() > 0].append((first["actual_tokens"],
                                            second["actual_tokens"], x["padded_tokens"]))
        for flag, group in groups.items():
            print(rank["rank"], flag, len(group), *map(sum, zip(*group)))
        assert all(a == 3*b for a, b, _ in groups[False])
        print("72 / 24 / 80", groups[False].count((72, 24, 80)))
r = result["spec_decode_num_drafts"]
d = result["spec_decode_draft_tokens"]
a = result["spec_decode_accepted_tokens"]
print("R D A", r, d, a, "A/D", a/d, "1+A/R", 1+a/r)
print("R+A", r+a, "output", result["total_output_tokens"])
PY
```

沿归档测试使用首请求到 `bench_ended_wall` 的进场时间窗，含最后响应之后的计算尾部。目标有效行共 339,736，含填充 405,170。不要跨层或跨 TP rank 累加。这个归档用来定位行数，性能仍要用无插桩样本。报告中[另一次 r8 记录](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/vllm-hust-midterm-20261019/%E4%B8%AD%E6%9C%9F%E6%B5%8B%E8%AF%95%E6%8A%A5%E5%91%8A.md#L1505-L1519)有 888 个上下文，MTP 两步分别为 339,871 和 19,417，投影行数均为 19,417。[不同轮次不能拼成一次前向](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/vllm-hust-midterm-20261019/%E4%B8%AD%E6%9C%9F%E6%B5%8B%E8%AF%95%E6%8A%A5%E5%91%8A.md#L1545-L1555)。

</details>

### 图档与负载工具

**Exact-Chunk 到底加速哪一步？** [公开版 0.2.1rc1](https://github.com/vLLM-HUST/Exact-Chunk/blob/7f8e58005cf7f026f4b067b8ee8d52212af7ee57/README.md#L15-L37)默认关闭。目标原生分派先选图，再由扩展决定是否保留满预算的 PIECEWISE。草稿的两个图管理器仍用 FULL_DECODE_ONLY。它不改 K、采样与验收。

假设一条 prefill 加八条各 5 行的 MTP4 decode，原生返回 4,096 行 PIECEWISE。[select](https://github.com/vLLM-HUST/Exact-Chunk/blob/7f8e58005cf7f026f4b067b8ee8d52212af7ee57/src/hust_exact_chunk/runtime.py#L89-L111) 的 CPU 对照用合成描述符，未加载模型。

| 目标实际输入 | 额外条件 | 最终描述符 |
|---|---|---|
| 4,056 行 prefill + 40 行 decode | 无多余请求槽，且未设标记变量或指定文件存在 | 保留 PIECEWISE 4,096 |
| 4,055 + 40 | 只差一行，原生图仍是 4,096 | NONE 4,095 |
| 4,056 + 40 | 额外请求槽，或指定的标记文件不存在 | NONE 4,096 |
| 原生 FULL 或 NONE | 通过适用的宿主和配置检查 | 原样保留，不会因行数相同升级为 PIECEWISE |

**用三个进程分离开销。** 常规解码图、同样捕获但关闭分派、允许分派。[R19 原型](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/exact-chunk-20261220/README.md#L12-L25)中 Terminal 48 条、C8、每条 96 输出，六组总墙钟分别为 41.827、46.930、36.971 秒。相对前两种对照节时 11.61%、21.22%，共用一个实验臂，不能相加。[调度页](../runtime-scheduling/platform.md#批执行里的复制切片与图)另列 GDN 对照与 SWE 回放。每卡捕图内存 0.44→1.07 GiB，捕获 9→22 秒，均不含在计时内。

[R20 0.2.0 自然回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/exact-chunk-20261220/README.md#L27-L54)每臂一次启动，Terminal-Bench 2.1 每轮 48 条、两轮、C8、输出上限 2,048，平均 TPOT 31.45→30.42 ms，墙钟缩短 7.67%，输出却从 30,806 降到 27,623，吞吐 **258.46→251.00 tok/s**。这组只回放推理，不判题。[CPU 复算](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/exact-chunk-20261220/recompute.py#L90-L112)能核汇总和图表，无法还原逐步命中。

<details>
<summary>双 910B2 上复查 Exact-Chunk · 核对源码与两端模式，分开诊断和计时</summary>

1. 按[安装与启动参数](https://github.com/vLLM-HUST/Exact-Chunk/blob/7f8e58005cf7f026f4b067b8ee8d52212af7ee57/README.md#L34-L67)准备 Linux AArch64、Python 3.12、CANN 9.2.1、固定版两仓、MRv2，Qwen3.5-35B-A3B BF16、TP2/EP、`HCCL_OP_EXPANSION_MODE=AIV`、MTP4、APC 关，容量 16、上下文 20,480、步预算 4,096。目标 FULL_AND_PIECEWISE，逐项核[完整捕获列表、模型和并行配置](https://github.com/vLLM-HUST/Exact-Chunk/blob/7f8e58005cf7f026f4b067b8ee8d52212af7ee57/src/hust_exact_chunk/runtime.py#L13-L86)。CPU 核对了四份宿主文件的 SHA256，与包装器一致。宿主、布局或[双端保护](https://github.com/vLLM-HUST/Exact-Chunk/blob/7f8e58005cf7f026f4b067b8ee8d52212af7ee57/src/hust_exact_chunk/runtime.py#L170-L210)不匹配会报错。
2. 诊断进程设 `HUST_EXACT_CHUNK_TRACE=1`。两 rank 查 `kind=draft` 的实际模式，再匹配[selection](https://github.com/vLLM-HUST/Exact-Chunk/blob/7f8e58005cf7f026f4b067b8ee8d52212af7ee57/src/hust_exact_chunk/runtime.py#L131-L164)中的 `requests / logical_tokens / native_tokens / native_mode / actual_tokens / actual_mode`。保留图要求 1–16 请求、原生请求容量为空或等于真实请求数、逻辑与原生图行同时为 4,096。尾步及额外请求槽必须按表回退。`actual_tokens` 只是描述符行数，回放需用 trace 确认。
3. 普通 FULL 直接返回，不会逐步打印 selection。按 rank 关联原调度步，另从 runner 取所有真实 prefill / 混合步作分母，排除捕图、热身和 dummy。统计最终保留且实际回放的步数、尾步回退、剩余 KV 和抢占。没有满步时，该负载没有检验满步复用。
4. 仅在设备空闲时，使用 `HUST_EXACT_CHUNK_MARKER` 指向不存在的路径作为已捕图但关闭分派的对照。正式计时关闭 trace 并用新进程，同请求顺序、同固定输出核对 token。按[撤销说明](https://github.com/vLLM-HUST/Exact-Chunk/blob/7f8e58005cf7f026f4b067b8ee8d52212af7ee57/README.md#L69-L84)恢复原配置与插件环境。当前 rc1 尚待独立设备复测。

</details>

<details>
<summary>TraceLoom 扩档的 32 与 128 两套协议 · 仅改配置能检验什么</summary>

**先隔离图覆盖率。** [TraceLoom Graph Capture Coverage](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/README.md#L10-L34) 在独立环境执行 `python -m pip install .` 后跑 `traceloom-graph-coverage examples/base.json --enable`，只打印构造 LLM 的参数。对比去掉 `--enable` 的输出，差异应仅为档位。[参数检查](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/src/traceloom_graph_coverage/__init__.py#L14-L38)要求最大请求数 4、分块 prefill、关 APC、图执行、批 token 预算 32 或 128。有冲突档位会报错，不覆盖原配置。本页在 CPU 检查了默认配置、扩档和拒绝路径。

[历史协议](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/evidence/protocol.json)用 910B2、Qwen3-0.6B FP16、TP1、Core `0fc695f`、Ascend `f4a08bd`、torch_npu `2.10.0.post4`、异步调度、APC 关闭。四条输入同时到达，8 / 48 / 96 / 160 入，各 16 出。预算 32 不变，`[1,2,4]` 扩到 `[1,2,4,8,16,32]`。五对独立进程，各预热一批，测八批，不采 profiler。[进程内中位数再取中位数](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/evidence/result.json#L80-L87)，批完成时间 978.66→420.66 ms，下降 57.02%，输出 token 一致。这是历史配置对照，曾有观测用覆盖件。[安装示例与另一轮预算 128 的记录](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/docs/EVIDENCE.md#L3-L19)不能混入。该结果只能用于设计图档实验。投机组须按 K+1 重新列档，另报捕获时间、图内存、剩余 KV 和命中率。

</details>

<details>
<summary>工作负载与采集工具 · 题单、AgentX 到达流和 msServiceProfiler 的文件要求</summary>

| 要排查的混杂因素 | 可操作入口 | 结果怎么验 |
|---|---|---|
| 吞吐题单与判分题单混用 | [MMLU-Pro 客户端](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/README.md#L68-L103)不负责起服务。按 `hust-eval-mmlu-pro` 的 `mmlu-pro prepare` 冻结模板和顺序，`receipt` 对照启动日志副本，`mmlu-pro run --limit 20` 冒烟后再正式评分。单独 `mmlu-pro materialize --sample 200` 与 `mmlu-pro bench`，最后 `summary`、`seal check`。 | [逐字段看](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/README.md#L163-L176) `receipt/effective.json`。`verified` 表示参数与日志一致，`argv_only` 只说明传入过，`ok=true` 仍可能缺证。跨版日志需复核解析，失败请求保留在分母。 |
| 合成长上下文把接受率抬高 | [AgentX 回放](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/README.md#L3-L29)从 393 个源会话和子任务关系取样。准备目标配置后，[离线预览](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/README.md#L60-L82) `uv run --frozen python bench.py plan --target .cache/target.json --profile smoke --concurrency 8`，不发请求。先查 256,000 token 加模板开销，通常需要至少 262,144 原生窗口。 | 15 分钟开发回归与 60 分钟正式测量分开，固定客户端数。[合成输入要求](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/README.md#L117-L123)同模型、草稿、长度和思考模式的 SPEED-Bench 接受证据与服务端强制接受设置。条件不足就关闭投机并披露，不估自然命中。 |
| 端到端慢，图内 kernel 很快 | [vLLM-HUST Profiling](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/README.md#L85-L98)在已有归档上运行 `python scripts/analyze_top10.py --data-root "$RUN_DIR"`。 | 需要压测 JSON、msServiceProfiler 的 `request.csv`、`batch.csv`、`chrome_tracing.json` 和 `profiler.db`。先由请求定位批次，再看重排、采样、跨卡等待。上文 torch profiler 目录不能直接代入，旧版基准比较脚本也不构成本版对照。 |

</details>

### 复查 DiffSpec 的检索边界

**检索用的是哪一行？** [线性检索分支](https://github.com/vLLM-HUST/vllm-ascend-hust-diffspec/blob/ff87ed12432e58e676a4295de7b0b5624b478a39/diffspec/runtime.py#L1200-L1271)先按活跃槽排除图填充，再按每请求已提交数取最后一行。复用[甲乙两请求](#把接受率还原成计数)，累积终点 `[3,4,6]`，前两条是真实请求，采样数 `[2,1]`，含验窗的序列长度 `[103,101,2]`。用 CPU 张量和快照替身运行该段到检索前，选中的零基行是 `[1,3]`，检索长度 `[102,101]`。若用 `[2,3]`，甲会带入已拒绝的行。

用带快照的 prefill 后接四次纯 decode，设检索间隔 4。预填充不推进检索周期，前三次 decode 记为间隔跳过，第四次才应检查提交量。若两请求都零提交，仍应跳过。上机时另核四个 rank 的最终块号。完整 KV 仍在，受预算限制的是草稿工作集。

<details>
<summary>合并版的 TP4 回归与冻结性能对照 · 分清 128K 输入和输出</summary>

按 [模型、补丁和能力表](https://github.com/vLLM-HUST/vllm-ascend-hust-diffspec/blob/ff87ed12432e58e676a4295de7b0b5624b478a39/README.md#L27-L68)核对 Core `762f85b`、Ascend `4e57439`、插件基础 `1294c95` 及各自补丁。Qwen3.5 MoE 要保留 Eagle3 草稿输出头、`d2t` 和辅助层边界 `[4,24,36]`。安装插件不会自动补齐宿主。照 [完整启动参数](https://github.com/vLLM-HUST/vllm-ascend-hust-diffspec/blob/ff87ed12432e58e676a4295de7b0b5624b478a39/README.md#L86-L115)以 `VLLM_PLUGINS=ascend,diffspec` 启动，目标与草稿 TP4、PP1，关 APC 和异步。显式指定块长 64、预算 2,048、间隔 4，保持自适应关闭。先用 `draft_context_policy=full`，再只改为 `diffspec`，保持 `PIECEWISE` 和线性验证。FULL 可能绕过目标快照回调，拒绝启动时应回到支持的图模式。TP2、量化、MoE 树验证及原生 MTP2 混合路径均不在这份证据内。

[在 worker 读取](https://github.com/vLLM-HUST/vllm-ascend-hust-diffspec/blob/ff87ed12432e58e676a4295de7b0b5624b478a39/README.md#L135-L153) `drafter.diffspec_cache.retrieval_status()`。先核对尝试数、实际检索数、选中槽位数，再按 prefill、轮次间隔、缺快照、零提交排除跳过项。构造有拒绝后缀的两请求批，检查最后提交的 query 下标和各 TP rank 的块编号。用原生 Eagle3、检索版、纯目标轮换启动，分别计检索、跨卡合并、草稿 attention 和目标验证。若要重建历史实验，还须按下文锁定当时的独立补丁。

**DiffSpec 的 128K 指哪一段？** [SC26 演示第 11 页](https://sc26.supercomputing.org/proceedings/papers/paper_files/pap547s4-file2.pdf#page=11)给的是最长输出。[CGCL 的 8B 复现脚本](https://github.com/CGCL-codes/DiffSpec/blob/f50b5213e7d9978ee334004a4dd45eb0ccaba9c2/benchmarks/reproduce_llama31_8b.py#L453-L465)在 `full` 预设下用 GovReport、PG-19，输入目标为 50,000 或 128,000，生成参数设为 4,096。[配对脚本](https://github.com/CGCL-codes/DiffSpec/blob/f50b5213e7d9978ee334004a4dd45eb0ccaba9c2/benchmarks/paired_inference_benchmark.py#L533-L619)用 FP16、`cuda:0` 和[单条输入](https://github.com/CGCL-codes/DiffSpec/blob/f50b5213e7d9978ee334004a4dd45eb0ccaba9c2/benchmarks/common.py#L81-L84)比较 Auto 与 DiffSpec，默认用 decode 速度判定是否达标。[模型内计时](https://github.com/CGCL-codes/DiffSpec/blob/f50b5213e7d9978ee334004a4dd45eb0ccaba9c2/diffspec/draft/diffspec_model.py#L574-L634)在分配缓存后开始，`decode_time` 还跳过 prefill 和首轮起草，[外层墙钟](https://github.com/CGCL-codes/DiffSpec/blob/f50b5213e7d9978ee334004a4dd45eb0ccaba9c2/benchmarks/paired_inference_benchmark.py#L177-L196)另计。不能用这套默认参数补齐 SC26 的实验条件。

**缩短草稿历史，代价落在哪一段？** [DiffSpec 2026-10-30 冻结配对](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/diffspec/historical/REPORT-20261030.md#L3-L25)用独立补丁、4×910B2、Qwen3.5-35B-A3B 与 Specforge Eagle3、BF16、TP4、B4、K4、PIECEWISE，关 APC 与异步调度。草稿历史预算 2,048 token，每块 64，每 4 轮检索一次。用 MMLU-Pro 材料拼接成 32K 输入，强制生成 8192 token，[三次启动](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/diffspec/PERFORMANCE.md#L14-L26)中位输出吞吐从原生线性 Eagle3 的 65.75 到 97.35 tok/s（含 prefill），TTFT 中位数却从 15.947 升到 16.609 s。[完整序列](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/diffspec/historical/REPORT-20261030.md#L61-L75)与纯目标逐 token 相同为 0/12，纯目标自身跨启动也为 0/8。先查首次分叉，这些差异还不能归因于检索。该历史吞吐与合并版回归、[SC26 作者演示](papers/04-serving-1.md#硬件专家集合视觉历史与输出进度如何改变验证预算)中的 H100 数据（正文待核）分别报告。

**这组冻结配对的复测条件。** 目标与草稿均用 TP4，上下文 40,960，温度 0，种子 17，关闭思考和自适应。每条输入 32,768 token，`ignore_eos=True`，吞吐分母排除加载、编译和预热。

[相同协议的短输入](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/diffspec/historical/REPORT-20261030.md#L6-L24)用 2,048 入、4,096 出，Eagle3→DiffSpec 仅 105.35→111.01 tok/s（1.05×）。32,768 入、8,192 出时，接受率 16.49%→41.92%，平均接受长度 1.659→2.677。两者都是拼接材料的定长性能试验，不能报告为答题准确率。

</details>

### 验证再快能否收回提案成本

若基线每批需 32 次前向，提案后只省一次，即使提案和额外验证都免费，串行上界也只有 `32/31≈1.0323`。先用真实提案轨迹查能省几步，再决定是否优化验证核。

<details>
<summary>StateAxis · 组件准入、14 条同步轨迹和 1.20× 门槛</summary>

[组件配置对象](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/src/stateaxis_speculative_decoding/__init__.py#L8-L23)中的 `enabled=True` 描述已激活的合同，扩展本身默认关闭。先按 [StateAxis 组件检查](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/README.md#L5-L24)安装项目，设置 `VLLM_HUST_EXT_CONFIG=evidence/ecpa-contract-20261011/manager-config.json`，执行 `vllm-hust-ext extension check org.vllm-hust.stateaxis-speculative-decoding`。逐个宽度比较目标 logits 和 token，组件准入后仍应拒绝在线启动。

**即使多验的行免费，能过门槛吗？** [StateAxis V167](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/evidence/historical-v163-v168/qwen14b-suffix-decoding-b32-cpu-v167-r01.json#L1-L35) 把历史后缀提案的 CPU 时间与目标组件计时串行相加。每请求每步最多提 3 个草稿 token，同步 B32 的两组留出轨迹各重复 7 次，[相对纯目标的串行加速比中位数](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/evidence/historical-v163-v168/qwen14b-suffix-decoding-b32-cpu-v167-r01.json#L1260-L1269)仅 0.696×。[V168 上界](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/evidence/historical-v163-v168/qwen14b-suffix-decoding-b32-bound-v168-r01.json#L1-L24)把额外验证行和调度集成成本都置零，每批仍需 31 次基础前向。令单次成本 T = 37.64 ms，相对纯目标 32 次前向的加速上界为 `32T / (31T + 提案 CPU 时间)`，[14 个样本](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/evidence/historical-v163-v168/qwen14b-suffix-decoding-b32-bound-v168-r01.json#L597-L608)仅 1.0164–1.0187×，均达不到[预设的 1.20× 门槛](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/evidence/ISSUE7_SPECULATIVE_DECODING_CLOSURE.md#L11-L19)。结论限这组同步轨迹，换提案器或允许重叠须重算。

[第一条样本](https://github.com/intellistream/stateaxis-speculative-decoding/blob/adae8aa827525dc47bc8ebc0060371955b86d29e/evidence/historical-v163-v168/qwen14b-suffix-decoding-b32-bound-v168-r01.json#L20-L60)按 ns 代入，`32×37643650 / (31×37643650 + 17960340) ≈ 1.0166`。本页在 CPU 上复核了 14 组上界。

</details>

### 状态重用和采样首调用

<details>
<summary>混合状态槽的代次与生命周期、设备采样首调用和热态差异</summary>

**回滚边界。** [IntelliStream 的混合状态约定](https://github.com/intellistream/stateaxis-typed-hybrid-state-groups/blob/d8d1c6c807aa9e898cfff7773e815d94d9b703e8/README.md#L9-L28)把 Qwen3.8 的 48 层递归状态与 16 层全 KV 作为一组准入和发布。用给出的配置执行 `vllm-hust-ext extension check` 和 `extension plan`，检查 `org.vllm-hust.stateaxis-typed-hybrid-state-groups`，再按[工作进程探针](https://github.com/intellistream/stateaxis-typed-hybrid-state-groups/blob/d8d1c6c807aa9e898cfff7773e815d94d9b703e8/README.md#L39-L53)设计一个容量只剩一槽的用例。释放源请求、占回同槽、注入旧代写回，期望拒绝、快照不变、最终两类状态均回收。当前无通过准入的设备性能结果。另一个 [vLLM-HUST GDN 项目](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/README.md#L15-L52)的 `native-delayed` 仍禁止激活。`static-decay` 只涉及系数缓存，先做 `tools/check_host_contract.py` 和 `pytest -q`，逐 rank 核对安装、缓存准备、首个 kernel 的 `VLLM_HUST_GDN_RECEIPT`。它不能替代延迟提交验收。

**只把选词留在设备上就够了吗？** [StateAxis 设备采样](https://github.com/intellistream/stateaxis-on-device-sampling/blob/d370ca3485582252708ba9ce2a64ef013d51832c/README.md#L5-L25)只回传选中 token 和有界排名前缀，续跑身份还绑定采样参数和 RNG 偏移。[历史 R5](https://github.com/intellistream/stateaxis-on-device-sampling/blob/d370ca3485582252708ba9ce2a64ef013d51832c/evidence/ISSUE59_ON_DEVICE_SAMPLING_CLOSURE_20260816.md#L23-L58)用 Qwen2.5-14B、单 NPU、`v0.23.0rc1-openeuler` 镜像，交错执行对照与候选，各 3 个新进程、每个 8 请求，额外 beam 检查移出计时。48 个请求通过限定的精确性检查。此前一次排名差来自上游 BF16 差 1 ULP，只有参考 logits 完全相等时才允许组内次序变化。[按进程取中位数](https://github.com/intellistream/stateaxis-on-device-sampling/blob/d370ca3485582252708ba9ce2a64ef013d51832c/evidence/ISSUE59_ON_DEVICE_SAMPLING_CLOSURE_20260816.md#L60-L82)，16.9508→14.4669 请求/s，P95 从 63.120 升至 113.699 ms。候选每次启动的第一次 ACLNN 采样需 76.801–79.728 ms，随后各次运行的中位数仅 0.356–0.359 ms。重做时分开首用、长驻热态和服务时延。[当前模拟 worker 检查](https://github.com/intellistream/stateaxis-on-device-sampling/blob/d370ca3485582252708ba9ce2a64ef013d51832c/EVIDENCE.md#L3-L15)只验激活与生命周期。

</details>

## 版本与设备差异

核查至 2026-12-31 UTC。对照[上游与跨平台资料](industry.md#上游与跨平台资料)，保留固定版镜像、权重和请求轨迹，另起环境试装。先单请求比纯目标和固定 K，再逐项恢复图、并发、动态预算和多卡。各 rank 留实际 runner、提案器、attention、图形状、原始计数和前后两步的 ID。

### 可成对试装的 v0.35

可配对的发布版为 Core v0.35.0 与 Ascend v0.35.0rc2。对照固定版，先确认设备、驱动栈和模型，再核实默认 runner、零深度时的 KV 与图。

<details>
<summary>v0.35 配套矩阵、A2 与 950DT 的差异、n-gram 和 K=0 的实际行为</summary>

[版本表](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/community/versioning_policy.md#L24-L28)给出 Core `v0.35.0`（`4cc0dd4`）与 Ascend `v0.35.0rc2`（`1a362d6`）。[12 月 30 日的发布说明](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L3-L25)指定官方镜像 Python 3.12，A2/A3/A5 wheel 构建用 3.11 或 3.12。CANN 基础镜像从 rc1 的 `9.3.0_20261203200000` 换到 `9.3.0_20261222201300`，ops-transformer 仍须按硬件选用 9.3.0 **12 月 17 日**构建。PyTorch `2.13.0+cpu`、torch_npu `2.13.0.post1+dev20261216`、Triton Ascend `3.6.0+dev20261215`。不要复用固定版编译产物。

| 复测问题 | 与固定版的差异及观察点 |
|---|---|
| 910B2 可以试什么？ | rc2 沿用 [rc1 支持表](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L39-L49)。MiniMax-M3.1-Flash 新列 A2 W4A8。[两台 A2、DP4×TP4、EP16](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/tutorials/models/MiniMax-M3.1-Flash.md#L342-L353)的[服务命令](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/tutorials/models/MiniMax-M3.1-Flash.md#L410-L421)用 DSpark K7、草稿 eager、目标 FULL_DECODE_ONLY。复查各节点的 TP/DP 组和实际选核。卡数或权重不符时不要缩成单卡宣称复现。 |
| 950DT 的结果能迁回 A2 吗？ | 新表中 DeepSeek-V4.1-Flash 的 MXFP、FlashMLA 和优化 DSpark 对应 950DT。与固定版 A2 W4A8 路径分开。[rc2 修复](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L27-L35)包括 36 核 950DT 的 FlashMLA 预构建算子误按 32 核处理、`weight_nz_mode=2` 的 V4.1 首请求 500、A2/A3 MegaMoE 的 DP 同步缺失。依次测首次长 prefill、冷启第一条、双 DP 不对称负载，先排除空答和失败再看吞吐。 |
| n-gram 又回到旧 runner 了吗？ | [普通 worker](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/worker.py#L784-L799)直接构造 V2。[n-gram 与 suffix 的类映射](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/v2/spec_decode/__init__.py#L31-L45)不同，[二者都要请求历史](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/v2/spec_decode/__init__.py#L96-L105)。打印实际类和更新后的历史长度。固定版 MRv1 对照不能只换包复用。 |
| 多副本能各切各的 K 吗？ | [Core 的 DP 分支](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/config/vllm.py#L1224-L1245)允许非 MoE 的独立副本保留动态表。MoE 且 DP>1 时仍告警、清表并退回静态 K，防止集体通信分歧。给两个副本不同批量，先核对归一化后的表，再比逐 rank 的 K。 |
| K=0 跳过了什么？ | [Ascend MTP](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/v2/spec_decode/target_dependent_ar/speculator.py#L583-L595)向下传 `skip_sample`。[非 FULL 的草稿首步](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L228-L252)仍[做前向同步 KV 后跳过采样](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/v1/worker/gpu/spec_decode/target_dependent_ar/speculator.py#L358-L372)，FULL 仍可整图回放。[普通 DFlash](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/v2/spec_decode/dflash/speculator.py#L355-L374)传入运行时 K，[上游 K=0](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/v1/worker/gpu/spec_decode/dflash/speculator.py#L603-L610)只存隐藏状态、预计算上下文 KV，略过 query。用同一个请求跨过 0→正 K，分别核对 KV、首个新候选和后续目标 logits。 |

</details>

### 升级后重算同一个分母

[Ascend 的采样入口](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/v2/model_runner.py#L442-L464)调用父类，见 [Core 发起异步回传前写入计数](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/v1/worker/gpu/model_runner.py#L2373-L2387)。[Core v0.35 MRv2](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/v1/worker/gpu/model_runner.py#L2482-L2497) 在下一轮覆盖草稿前，用 `idx_mapping` 取回当前请求的非 −1 列数 D。实际验证数 `V = min(D, cu_num_logits.diff() − 每步基础采样数)`。[调度器](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/v1/core/sched/scheduler.py#L2511-L2546)仍按**排入槽数减接受数**回滚。没有 runner 上报的两个计数字段时，D 和 V 都会退回排入槽数。先核对宿主输出和[逐请求详细字段](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/docs/features/speculative_decoding/acceptance_metrics.md#L65-L81) `per_step_drafted / per_step_verified / per_step_accepted`，检查每步 `D ≥ V ≥ A`，再看汇总。V 也不包含图填充。

CPU 上对 `v0.35`、`v0.36` 和 [Core `7aa615d`](https://github.com/vllm-project/vllm/blob/7aa615db27a40ecf94b9fb9e6e9c82759bc898cb/vllm/v1/worker/gpu/model_runner.py#L2644-L2671) 的计数函数传入相同的 PyTorch 张量，模拟普通模型的状态。六个非空提案、`cu_num_logits=[0,3,4]`、每请求基础采样数为 1，得到 `D=[3,3]`、`V=[2,0]`。若 V 报 6，先查 runner 是否上报，再查预算。特别留意[同样 260 个草稿被旧客户端计成 520](industry.md#what-the-serving-code-actually-controls)的跨版本问题。

### 发布标签之外的回归入口

[Core v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0) 仍可查到[上述实现](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/worker/gpu/model_runner.py#L2558-L2573)和[详细字段](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/docs/features/speculative_decoding/acceptance_metrics.md#L65-L81)。[Ascend 开发分支的 CI 标签](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit)指向它，不能代替已发布的配套矩阵。下列回归按 Core `051b29b`、Ascend `51133d9` 两份独立快照阅读。回归时先用相应仓库的测试依赖和硬件，不能把两个分支头直接当成支持组合。

<details>
<summary>n-gram 零命中仍全收、frontend 停止、置信度越界与 DP 空闲副本</summary>

| 可能误判的现象 | 最小回归和预期 |
|---|---|
| 查找从未命中，接受率却是 100% | [Core #74924](https://github.com/vllm-project/vllm/pull/74924) 后，[普通查找分支](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/model_runner.py#L2644-L2671)按提案器返回的真实长度裁掉补位，但已被接受的补位仍计入。[单 GPU 用例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/e2e/spec_decode/ngram_suffix/test_ngram_suffix.py#L134-L162)把 n-gram 查找上下限都设为 64，输入 `" a" * 32`，K=3、贪心、忽略 EOS、生成 16。上下文不足以命中，重复末词恰好被接受，断言 `D=A>0`。另计真实查找长度，勿将 A/D 当检索命中率。 |
| frontend 文本停止时缺直方图 | [Core #70292](https://github.com/vllm-project/vllm/pull/70292) 由[调度器保存分步三元组](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L2873-L2880)交给[前端累计](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/output_processor.py#L895-L909)。[回归](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/e2e/spec_decode/ngram_suffix/test_ngram_suffix.py#L285-L308)给 Qwen3-0.6B 输入 12 个 x，限制只能输出 x，K=3，停止串为 9 个 x。应收到 `1+4+4`，停止后仍有 `per_step_accepted=[3,3]`。 |
| 无效置信度挤占验证预算 | [Core #69440](https://github.com/vllm-project/vllm/pull/69440) 在[前缀连乘前](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/spec_decode/adaptive_verification.py#L91-L101)把不在 `(0,1]` 的概率归零。[CUDA 回归](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/spec_decode/test_adaptive_verification.py#L731-L748)给两行各 5 槽，一行全 0.9，一行含 NaN、无穷或越界值，扫预算 1–9，第一行先获至多 5 个，其余给第二行。它检查总数和排序，迁至 NPU 要另验内核。 |
| 跳过提案时某个 DP 副本不返回 | [Ascend #28817](https://github.com/vllm-project/vllm-ascend/pull/28817) 的[两卡 DFlash 回归](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/two_card/model_runner_v2/test_spec_decode_data_parallel.py#L102-L142)用 [Qwen3.6-35B-A3B 和配套 AEON 草稿](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/two_card/model_runner_v2/test_spec_decode_data_parallel.py#L27-L30)，DP2、TP1、embedding 与 LM head TP2、K3、eager、异步、关 APC。两请求均限 1 个输出触发跳过，再让长短输入并排生成至多 16 个。核对两个 rank 的集合通信顺序。测试只断言均有非空文本和 ID，逐 token 等价另测。 |

**校准能否证明线上生成了草稿？** 同一 PR 的作者另测 A3、CANN 9.3.0、DP2、批预算 256，Qwen3-8B + DSpark K4、自适应验证、FULL_DECODE_ONLY，图档 1、2、4。360 次成本探测和 2 次启动 `profile_run` 都运行全 K。真实请求设 `max_tokens=1` 或进入未完成的分块 prefill 时，协商到 K=0，仍走 `_precompute_context_kv`，但跳过 query。复查时分别统计校准、单输出、641 token 输入分块及正常 decode，核对两 rank 的 `allow_skip_drafts`、实际 K 和 `_generate_draft` 调用。这是 A3 路径证据，不能移作 A2 计时。

</details>

**树越宽，接受更长，TPOT 也可能更高。** 950DT 上 K=15，树预算从 16 到 64，平均接受长度 8.93→10.51，TPOT 4.61→6.47 ms。需另计构树、分支掩码与状态压紧。910B2 不继承这个结论。

<details>
<summary>MegaTree 的主线准入、节点身份与 950DT 的四组作者数据</summary>

**树验证还要提交节点身份。** [v0.35 插件普通 DFlash2 映射](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/v2/spec_decode/__init__.py#L53-L58)与[开发分支的 MegaTree 分派](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/spec_decode/__init__.py#L113-L121)分开看。后者用 `method=dflash`、`DFlash2DraftModel` 和树配置选择 `AscendDFlash2TreeSpeculator`。[准入](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/tree_attention/common_tree.py#L46-L79)要求 BF16 `Qwen3_5ForConditionalGeneration`、固定 K 不超过节点预算，关闭 APC、自适应、仅预填 KV、ReplaySSM，PP/PCP/DCP 为 1。[FA3 自定义 mask 不可用](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/backend_selector.py#L195-L225)会报错，不能视作普通 attention 回退。先跑 [CPU 历史提交用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/worker/v2/test_megatree.py#L97-L103) `pytest -q tests/ut/worker/v2/test_megatree.py -k history_tracks_nodes`。路径 `[0,2,5]` 经映射落到槽 2，历史期望 `[2,4,7]`。用同样长度、不同节点的路径复测，下一轮状态不能仅按接受长度连续拷贝。

[Ascend #23324](https://github.com/vllm-project/vllm-ascend/pull/23324) 给出 `--additional-config '{"tree_spec_config":{"budget":32}}'`。K=15 时草稿有 16 个 query，32 个非根节点允许目标最多验 33 行。总提案数按节点，逐位置仍按深度。PR 文字提及 ReplaySSM，但上链源码的校验仍拒绝该组合，按实际快照处理。

作者在 **950DT、Qwen3.8-27B + DFlash2、B1、FULL_DECODE_ONLY、上下文 4,096、输出上限 2,048、温度 0、全量 GSM8K** 的记录中给出以下反例。表中没有多次启动方差。先比树内相同 K，跨到线性组时深度也变了。

| 方案 | 平均接受长度 | TPOT（ms） | 正确率 |
|---|---:|---:|---:|
| 线性 K7 | 6.17 | 5.50 | 95.91% |
| 树 K15，预算 16 | 8.93 | 4.61 | 96.29% |
| 树 K15，预算 32 | 9.85 | 4.94 | 96.44% |
| 树 K15，预算 64 | 10.51 | 6.47 | 96.13% |

预算从 16 提到 64 后，平均接受长度增加，TPOT 反而高于线性组。复测要拆候选构树、目标分支 mask、KV 压紧与 GDN 状态提交。另一个 [DeepSeek-V4.1 DSpark 树验证提案 #29569](https://github.com/vllm-project/vllm-ascend/pull/29569) 截至北京时间 2027-01-01 04:17 仍是草案，标记 `merge-conflicts`，不能把 DFlash2 的适配结论移过去。

</details>

## 跨框架对照

[Atlas](https://infra.tokendancehub.com) 用于发现项目。以下按同一执行问题选取对照，各节使用原项目的分母和设备。

### DeepInfer 的一步吞吐和有效吞吐

固定宽度按全收折算时，发生拒绝就会高估实际交付量。先从同一计时窗取真实提交，再和容量口径比较。公开离线实现只列 SM100 和 Ascend 950。

<details>
<summary>DeepInfer 离线计时、满批 SPS 与生产估算的边界</summary>

[DeepSeek 公开引擎](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L32-L52)支持 NVIDIA SM100 和 aarch64 主机上的 Ascend 950。完整服务的 KV 缓存系统、分离部署及副本间负载均衡未随这份代码交付。按 [构建与离线入口](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L54-L83)在 Python 3.12、GCC ≥13、CANN 9.3 的 950 环境设置 `DEEPINFER_ACCELERATOR=ascend` 和本地 `DEEPINFER_MODEL_DIR`（DeepSeek-V4.1-Flash-1017），运行 `./build.sh`、`python examples/offline_inference.py`。SM100 另用 CUDA ≥13.2 和 `nvidia`。按[并行示例](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/README.md#L97-L119)固定已分配设备、节点、EP 及 CP，检查实际生效的冗余专家数。910B2 不在这个支持表。

在同一批大小下只变 `DEEPINFER_USE_NEXTN_DECODE`。例如配置好资源后，用以下循环分别启动两个进程，事先把 `OUT` 指向新的输出目录。

```bash
for k in 0 5; do
  DEEPINFER_USE_NEXTN_DECODE="$k" python examples/benchmark.py \
    --decode_num_requests 64 --context_length 32768 --non_cached_tokens 4096 \
    --prefill_batch_size 32768 --result_jsonl "$OUT/nextn-$k.jsonl"
done
```

- [计时窗口](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/README.md#L83-L95)跳过 50 步 decode 预热和 60 步日志区间，用最后 61 个满批采样点形成 60 个间隔，排除与负载均衡统计刷新冲突的间隔。额外用 `PROFILE=1` 看[目标选行、图回放或 eager 准备与验收](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/target_sampling.py#L400-L421)。导出 trace 将独立的 2 步 prefill、3 步 decode 拼接，不能用来反推 SPS。
- [脚本输出](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/benchmark.py#L412-L418)按全接受算 `avg_SPS × 64 × (1+nextn) / CP`。nextn=5 时每步按 384 token 折算。保留实际步数、`avg_SPS` 和 [`mtp_varlen`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/benchmark.py#L546-L556)。固定宽度结果仅是容量口径，变长模式下不能再盲乘接受长度。有效吞吐须另用相同区间实际交付量重算。
- [部署问答](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L299-L316)报告 Open-PerfectBlend、EP64/DP64，固定 5 与置信头分配前缀预算对比，吞吐按每 rank **估算**。16 / 60 / 96 条并发序列时，动态平均验证长度 4.44 / 3.58 / 3.24，吞吐变化 −1.5% / +5.4% / +11.0%。60 条时平均接受长度 3.30→3.21，估算吞吐仍从 13,730 到 14,466 tok/s/rank。复测要按并发分别看验证成本曲线，公开离线脚本不复现生产调度。

</details>

### SGLang 的图档和前缀长度

同一 DSpark 权重下，如果缩短候选仍命中完整图档，调度器可以直接全验。若接受长度也异常，另查 replay 时前缀张量是否被覆盖。

<details>
<summary>SGLang 的静态与压紧模式、图档选择和 A3 Kimi 回归</summary>

在同一 DSpark 模型和卡型上，把 [`SGLANG_RAGGED_VERIFY_MODE`](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/speculative/ragged_verify.py#L13-L26) 从 `static` 改为 `compact`，后者要有置信头或在线估计器。[核对 rank 0 日志](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/speculative/dspark_components/dspark_planner.py#L150-L221)的 `sps_table`、滞后步数和 `graph_tier`。未初始化的平坦成本表退化成全验，先用 `--speculative-dspark-sps-table-path` 提供同硬件实测表。对 `graph_tier=dynamic`，固定前缀改变批量，打印[最短、预算方案、完整方案各自落到的档位](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/speculative/dspark_components/dspark_planner.py#L322-L357)。若压短仍回放完整档，调度器可直接全验。省下逻辑行却只换来填充时，不应预期相应的设备加速。

图回放还可能影响**正确性**。[SGLang #62653](https://github.com/sgl-project/sglang/pull/62653) 作者报告 Kimi K3 W4A8、四节点 Ascend A3、TP64、DP4、DSpark 块长 7、开启 NPU 图，修复前后各用同样 8 条贪心请求，每条生成 256。平均接受长度 1.35→4.33，验证步数 1,519→473。没有完整速度基准。[#63375](https://github.com/sgl-project/sglang/pull/63375) 随后修正捕图时的属性拼写。先核对 [`dense_mla_dcp_target` 分支及捕图分配](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/hardware_backend/npu/attention/ascend_backend.py#L1745-L1765)，再看[回放前原地更新](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/hardware_backend/npu/attention/ascend_backend.py#L2213-L2218)。在受影响路径比较 `metadata.seq_lens` 和原始前缀是否共用存储，写入 KV 长度后前缀应保持不变。用相同前缀交替长短批，分别对 eager、首轮捕获和多次回放查首个分叉。

</details>

### NVIDIA TensorRT-LLM 的草稿投影

窄草稿可把适配器预乘进目标词表头的副本。复测时既数 GEMM，也查常驻副本占去了多少 KV 空间。

<details>
<summary>DFlash 投影折叠的加载条件、退出路径、权重刷新和内存代价</summary>

[NVIDIA #24261](https://github.com/NVIDIA/TensorRT-LLM/pull/24261) 把较窄 DFlash 草稿的 `output_adapter` 预乘进目标 LM head 的副本。按 [DFlashDecodingConfig 示例和权重要求](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/docs/source/features/speculative-decoding.md#L175-L209)选单卡普通 DFlash、`max_draft_len=4`，先用 `TRTLLM_DFLASH_FOLD_LM_HEAD=0`，再去掉变量，其他参数相同。注意示例页的 `TRTLLM` 草稿 attention 后端仅支持 SM100/103。看加载日志和[拒绝理由](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tensorrt_llm/_torch/models/modeling_dflash.py#L1573-L1613)。适配器和目标头须为 BF16，头不能量化、带 bias、LoRA 或局部权重分片。条件不符时仍是两次 GEMM。DFlash2 和 DSpark 不支持该异宽配置。

[作者的 Qwen3-8B 算例](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/docs/source/features/speculative-decoding.md#L212-L231)中，词表 151,936，目标宽度 4,096，草稿 2,048，新增头约 `151936×2048×2` 字节。每次只读较小的头，代价是额外常驻约 620 MB。`free_gpu_memory_fraction=0.9` 时 KV 少约 560 MB。用[折叠和权重刷新测试](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tests/unittest/_torch/speculative/hw_agnostic/test_dflash2_semantics.py#L1439-L1465)检查 FP32 乘积转 BF16 和捕获地址稳定，再查 trace 中 GEMM 数量、可容纳的 KV、抢占、首次分叉及最终质量。舍入可能改变草稿和输出。仅做上下文处理的分离实例不读这个头，宜关闭折叠。

</details>
