# 研究前沿 · 组织与固定平台

[← 前沿入口](README.md) · [工业实现](industry.md) · [研究问题与论文](papers/README.md) · [版本、设备与记录方法](../topics/README.md#固定实验平台)

**先选一个 CPU 实验。** 下列五条路径都能从公开源码或归档开始，不需要模型权重。

- [Agent 回放与前缀恢复](#agent-回放与前缀恢复) · [逐题算 JCT](#逐题复算程序耗时) · [SWE 回放](#先在-cpu-上复现等待和排空)
- [引擎演化与 RSI](#区分搜索继承与跨任务迁移) · [搜索并发上限](#自动调参漏掉的并发点) · [验收候选算子](#验收一个候选算子) · [复算四档缓存](#复算四个缓存候选)
- [扩散推理](#在固定版本追踪-canvas) · [逐步看输出](#逐步检查发出的-id) · [查图回放掩码](#复查图回放的掩码)
- [共享证据](#一份文档中的多个判断能否重排) · [换序后重算组数](#换序会改变几次读取)
- [实时交互](#一边说话一边等工具结果) · [测提交时限](#回调恰好赶上截止点) · [查视频停步](#块内推进与失败回收)

有 910B2 时先按[固定版设备步骤](../topics/README.md#固定实验平台)核对[前缀事件](#核对命中引用和驱逐)、[工具回调](#工具调用怎样进入下一轮)和[首字时钟](#为什么两处首字延迟不同)。另查[检查点](#恢复时先查状态是否有效)、[扩散模型](#在固定版本追踪-canvas)、[实时双工](#一边说话一边等工具结果)。跨项目可按[配对判分](#把候选程序和搜索器分开评分)、[公开结果复算](#复算三份公开实验记录)、[对照重排与实时反馈](#对照重排与实时反馈)复核。

**固定版**为 vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`。设备数据均来自上游。CPU 复核只覆盖归档、控制逻辑或模拟服务。后续版本和组织配方单列，不混装。

<details>
<summary>环境与复现前提 · 固定版、升级版、主线和原始记录</summary>

**先锁定环境。** 以下设备命令是待验证步骤。数值来自链接中的项目原跑数。标为「CPU 复核」的工作只在 Python 3.12 上执行控制逻辑、模拟服务或归档复算，未运行模型或设备实验。

| 版本线 | 可复核的边界 |
|---|---|
| 910B2 固定版 | [Core `v0.32.0`](https://github.com/vllm-project/vllm/tree/5df63a7203cdb9328d824a27b682e77c7b9928be) + [Ascend `v0.32.0rc1`](https://github.com/vllm-project/vllm-ascend/tree/24487f4f48ee99cf45d86d1c504e645549b8c1ef)。[设备映射](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L58)为 910B2 → A2、950 → A5。[矩阵](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)与[Core 的 Python 要求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/pyproject.toml#L23-L35)的交集为 Python 3.11 或 3.12。配套 CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7、Triton Ascend 3.6.0.post2、Mooncake 0.3.14.rc1。 |
| 同卡升级 | [`v0.35.0rc2` 对应 Core `v0.35.0`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/community/versioning_policy.md#L20-L29)，[镜像用 3.12，A2 轮包用 3.11 或 3.12](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L9-L16)。CANN `9.3.0_20261222201300`、PyTorch 2.13.0、torch_npu `2.13.0.post1+dev20261216`、Triton Ascend `3.6.0+dev20261215`。单独建环境。先复跑该版原生，再加候选，保留旧版原生。 |
| 跟踪上游 | 截至 2026-12-31 UTC，[Ascend 主线 CI 标签](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit)指向 [Core `v0.36.0`](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/model_executor/models/diffusion_gemma_sampler.py#L606-L621)，[发布矩阵](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/community/versioning_policy.md#L20-L29)列到 `v0.35.0rc2`。下文分别定位 [Core 主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/models/diffusion_gemma_sampler.py#L606-L621)和 [Ascend 主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/models/config.py#L270-L286)，未验证两份主线可以直接配套。R11、StateAxis 与 Omni 配方各用原宿主。 |

从实际服务进程所在的环境执行 `python -m pip show vllm vllm-ascend torch torch-npu` 和 `vllm serve --help=all`。保存包路径、源码 SHA 或 wheel 摘要、驱动、CANN、镜像与启动参数。另存模型和 tokenizer 修订、聊天模板、精度、并行度、图模式、块大小与容量、请求计划和压测端版本。先用相同输入校验结果，再独立跑性能，详细 trace 与正式计时分开。只发布汇总、匿名编号及必要的计数。各项目使用独立环境。外链指向固定版本时，先检出链接中的提交再执行命令，避免继承上一个仓库的 `PYTHONPATH`。

</details>

## Agent 回放与前缀恢复

一条任务可能发出多次请求。`program_id` 标记程序，`branch_id` 与父分支标记分叉，`turn`、`request_id`、`attempt` 标记一次尝试，`tool_call_id` 关联工具回调。这些是建议的回放字段，按各引擎接口映射。最后一个 HTTP 请求结束、最后一个子任务退出、最后一个缓存引用解除可能相隔很久。

**先算每个程序的完成时间（JCT）。** vLLM-HUST 在两张 A6000 上部署 Qwen2.5-7B-Instruct，用 ThunderAgent 对照真实工具调用。28 道不同的 SymPy 题，比较原生 vLLM 和 Ray 限流入口。按程序计时，包含触及轮次或上下文上限的退出。

- **程序耗时。** 原生 ND2 → 限流 BD2，中位数 570.83 → 352.97 秒，p95 为 714.41 → 572.64 秒，整批 822.44 → 579.51 秒。
- **请求与答案。** 续轮首字 p95 从 20.48 升到 39.35 秒，两组各解决 1 道。

按题号配对，**6 道用时更长**。[程序计时](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/distinct/benchmark_fixed.py#L159-L195)从屏障放行后到程序退出，限流侧还等 `/programs/release`。[公开评分](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/swe-thunderagent-9455/README.md#L64-L94)另算。要比较按时成功率，用原始到达作起点，超时、工具失败、答案错误都留在分母。

<details>
<summary>CPU · 直接读取 28 对原始轨迹，复算程序 p95 和变慢题数</summary>

### 逐题复算程序耗时

下载[原始归档](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/distinct/observations.tar.xz)，在文件所在目录运行 Python 3.12。只读归档成员，不执行其中的命令。这里用第 `ceil(0.95 × 28) = 27` 个有序值作程序 p95。[上游 summary.json 的 p95](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/distinct/benchmark_fixed.py#L213-L225)用有首字的模型调用，样本不同。

```python
import json, tarfile
from collections import Counter
from math import ceil
from statistics import median

with tarfile.open("observations.tar.xz") as archive:
    def arm(label):
        rows = [json.load(archive.extractfile(f"{label}/{i}.json")) for i in range(28)]
        times = sorted(r["seconds"] for r in rows)
        print(label, *(round(t, 2) for t in (median(times), times[ceil(.95*len(times))-1], max(times))))
        print(Counter(r["status"] for r in rows))
        return {r["id"]: r["seconds"] for r in rows}
    a, b = arm("ND2"), arm("BD2")
    assert a.keys() == b.keys() and len(a) == 28
    print("BD2 更慢", sum(b[k] > a[k] for k in a))
```

两组 `Submitted` 分别 11、10，`LimitsExceeded` 分别 16、17，各有 1 个 `ContextLengthExceeded`。提交补丁不保证测试通过。再看工具输出摘要与首字样本是否逐题匹配。

</details>

<details>
<summary>原始对照 · 28 题的工具输出、回放脚本、两种首字延迟和跨机 Echo 故障测试</summary>

**有真实工具的对照。** [vLLM-HUST 对 ThunderAgent 的 SWE-bench Verified 实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/swe-thunderagent-9455/README.md#L3-L12)让 mini-swe-agent 在隔离工作树中实际修复 SymPy，按 SWE-bench 4.1.0 测试评分。两张 A6000 各一个 Qwen2.5-7B-Instruct 副本。看[固定环境的 28 道独立题](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/swe-thunderagent-9455/README.md#L64-L83)，每题一次，30 轮上限、每轮至多 512 token、温度 0、16K 上下文。[引擎开启前缀缓存、eager、batch invariance，每卡 2,048 块](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/swe-thunderagent-9455/README.md#L34-L42)。两侧固定目录时间、时区、Python 哈希种子与字节码行为，参考补丁 28/28、空补丁 0/28。[调用与释放入口](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/distinct/benchmark_fixed.py#L110-L174)把实际工具执行与限流侧的释放计入程序时间。整批取各程序耗时最大值，环境创建、删除及离线评分在外。

| 固定环境 | 整批 | 解决题目 | 首轮 TTFT p95 | 续轮 TTFT p95 |
|---|---:|---:|---:|---:|
| 原生 vLLM，ND2 | 822.4 s | 1/28 | 3.67 s | 20.48 s |
| Ray 限流，BD2 | 579.5 s | 1/28 | 3.57 s | 39.35 s |

按[复算说明](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/distinct/README.md#L3-L8)把公开归档解到 `distinct/observed`，在父目录运行 [`python3 fixed_analysis.py`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/fixed_analysis.py)。**CPU 复核。** 读取两组共 114 份归档文件，按[逐题配对规则](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/paired.py#L6-L32)重算。结果与[公开汇总](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/distinct/fixed-comparison.json)完全相同。最终补丁 28/28 相同，退出状态匹配 27/28，工具动作与返回码匹配 25/28，逐次输出摘要匹配 24/28。上表两个 p95 均只取有首字的调用，按升序第 `ceil(0.95 × n)` 个值。两侧有首字的调用数为 639 和 657。整批更快、续轮更慢可以同时发生。这一比较连服务入口也变了，不能归因给单个调度开关。另一个七题各重复四次的压力组应单列，[不可当作 28 道独立题](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/swe-thunderagent-9455/README.md#L32-L45)。

**只验路由与取消。** 另一个[跨机实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/placement-scale/README.md#L3-L23)用 Ray 2.60.0、两节点四个 CPU Echo 副本。每批 64、256 或 512 个程序，每程序四轮，每档三次。**CPU 复核**在 `archive/swe-thunderagent-9455/placement-scale` 运行 [`python3 analyze.py`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/placement-scale/analyze.py#L8-L39)。按程序与轮次核对决策、执行副本和客户端回复，9 组共 9,984 次调用通过，含审计的整批时间中位数分别为 0.927、3.983、9.084 s。另看[策略进程故障测试](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/swe-thunderagent-9455/placement-scale/run_recovery.py#L64-L94)，项目将 128 个请求挂起，终止策略进程后取消 64 个，替代进程只让其余 64 个各执行一次。此项没有在本地重跑。对接模型时要另测已开始生成后取消、KV 预留和限流状态恢复。超时也要穿过实际入口验证，项目将 HTTP 超时设为 `-1`，在入口上下文等 20 ms 仍触发 408。

</details>

### 先在 CPU 上复现等待和排空

把输入、到达计划、工具等待和分支依赖固定。用 SWE 探针看按时发出的会话能否排空。用 AIPerf 只拖慢后台子请求的最后一包，测前台完成、整棵树排空、下一棵树获准三个时刻。再换成各自真实输出，检查工具动作与最终答案。按计划与实际派发各算一次[符合 SLO 的吞吐](../topics/benchmarking-analysis/platform.md#固定平台实验)。

<details>
<summary>SWE 回放 · 安装与临时 SSE 探针、8 条未排空样例、AIPerf、AgentX 和 RIDE</summary>

在空目录准备[独立的 Python 3.10+ 客户端环境](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/pyproject.toml#L9-L16)，下方探针只需 aiohttp 和测试依赖。以下命令只启动本机临时 SSE 服务。回放器把第一轮真实返回的 token ID 加进第二轮输入，下一轮最早发出时间为上一轮通过协议校验的完成时刻加合成等待。新会话仍按冻结的[到达计划](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_plan.py#L61-L92)投放。

```sh
git clone https://github.com/vLLM-HUST/swe-prefix-reuse.git
cd swe-prefix-reuse
git checkout --detach ef43ced21e870e2faa1122f89f831ddf39443bf6
python3 -m venv .venv
. .venv/bin/activate
python -m pip install 'aiohttp>=3.9,<4' pytest==8.4.2
export PYTHONPATH="$PWD/src"
env -u OPENAI_API_KEY python -m pytest -q tests/test_arrival_plan.py tests/test_arrival_runner.py
env -u OPENAI_API_KEY python scripts/probe_arrival_client.py --sessions 8 --rate 8 --prompt-tokens 128 --output probe.json
```

**CPU 复核。** aiohttp 3.14.5，6 项测试通过。[续轮测试](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/tests/test_arrival_runner.py#L28-L60)检查三条会话的 token 拼接、DP 亲和性和 15 ms 间隔。[探针](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/scripts/probe_arrival_client.py#L47-L103)有意把第二轮放在 1 秒窗口外，`probe.json` 必须是新文件。本次 `valid=true`、启动 8、到期未发 0、排空后未完成 8。`valid` 检查投放协议，[有应发未发时吞吐置空](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_runner.py#L220-L246)。即使有效，也要另判任务是否完成、工具是否调用正确。

**同一请求算两次首字延迟。** 按[实际派发与计划到达](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_runner.py#L149-L179)分别计到首 token。晚发 40 ms 再等 40 ms，70 ms 目标按派发算达标，按到达算是 80 ms。先查序列化、连接池等待、`headers_lateness_s`，再查服务队列。用同一组请求 ID 比两种达标数。切到真服务时，用[同一份 workload、plan 和上下文上限](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/docs/SESSION-ARRIVALS.md#L44-L95)分别回放原生与入选的服务器。沿用上面的 `PYTHONPATH`，按[准备与回放示例](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/docs/SESSION-ARRIVALS.md#L62-L95)先准备真实素材，构造语料另装 `prepare` 和 `data` 可选依赖。安装项目后也可用[命令 `swe-session-arrivals`](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/pyproject.toml#L18-L20)。本机探针清除 API key，真实回放前另核端点与凭据。该版本[记录过源分片 TLS 失败](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/docs/SESSION-ARRIVALS.md#L72-L82)，八条协议样例不能充当 512 条真实轨迹。保留到期未发和排空后未完成两列，并单独验答案，才能比较符合 SLO 的吞吐。

**从探针切到固定计划。** 下例每秒启动 0.1 个会话，持续 1,800 秒。按[到达数和去重条件](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_plan.py#L52-L79)需要至少 180 条独立轨迹，不能循环利用 8 条样例。[合成等待](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_plan.py#L81-L99)从相邻调用首输出的间隔抽样，再放到上一轮完成之后，不代表实测工具耗时。[`ENDPOINT`](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_cli.py#L56-L74) 必须是无凭据、以 `/v1/completions` 结尾的完整 URL。确认上下文上限覆盖最长会话，计划内的 `workload_sha256` 与当前工作负载文件一致。

```bash
# 只生成一次。PLAN 为新文件，PROFILE 为 TraceLab 观测档案
python -m swe_prefix_reuse.arrival_cli prepare \
  --workload "${WORKLOAD:?}" --profile "${PROFILE:?}" --provider codex \
  --rate 0.1 --duration 1800 --seed 20261002 --output "${PLAN:?}"

# 每臂各跑一次。OUT 为新目录，指定实际端点、模型、芯片数与服务上下文上限
python -m swe_prefix_reuse.arrival_cli run \
  --workload "$WORKLOAD" --plan "$PLAN" --endpoint "${ENDPOINT:?}" \
  --model "${MODEL:?}" --chips "${CHIPS:?}" --server-max-context "${CTX:?}" \
  --connections 256 --output "${OUT:?}"
```

| 想控制的变量 | 启动与观测 | 不能混用的计数 |
|---|---|---|
| 子树是否排空 | [AIPerf v0.15.0 Weka](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/docs/tutorials/weka-trace.md#L87-L124) 用 HTTP。准备两个根及其脱敏轨迹，执行 `aiperf profile --url localhost:8000 --model "$MODEL" --endpoint-type chat --streaming --input-file "$TRACES" --agentic-replay-lifecycle finite --concurrency 1 --dataset-sampling-strategy sequential --export-level raw`。去掉预热、时长和请求上限，不开取消和压缩时间。只推迟最后一个后台子请求响应体的 EOF，保持父回复不变。 | 记录前台末条回复、`profile_export.jsonl` 的 `metadata.response_body_eof_ns`、[树排空回调](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/timing/strategies/agentic_replay.py#L405-L439)及下一根开始。在同一 worker 的原始导出中用 `response_body_eof_perf_ns` 与 `start_perf_ns` 相减。EOF 可能晚于末条 SSE，前台延迟不变也可能推迟下一根。 |
| 固定时窗下的会话树数 | [vLLM-HUST AgentX](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/README.md#L1-L35) 锁定[官方 harness、256k 数据集修订和种子](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/protocol.json#L2-L18)。配好目标后先用 [`uv run --frozen python bench.py plan --target .cache/target.json --profile smoke --concurrency 8`](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/README.md#L55-L78) 查看计划。 | 并发 8 棵树，393 条来源会话是采样池。每通道预热 10 请求，smoke 900 s、formal 3,600 s，另有预热与最多 30 s 排空。模型窗口要容纳 256k 加模板开销，不够就停止，不能删长会话换分。 |
| 首 token 是否归还全部名额 | 在 [RIDE](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/src/ride/sdk/streaming.py#L26-L62) 根目录执行 `PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_streaming_admission.py'`。检查 `first_content()` 只在首个非空内容调用一次，流关闭时才归还租约。 | [CPU 复核 5 项通过](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/tests/test_streaming_admission.py#L23-L93)。取消排队者、重复标记、异常关闭都在测试内。[C24](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/examples/c24_admission.py#L10-L54) 只在显式隔离、固定短输出模板全匹配时爬升，混合模板启动走 FIFO，运行中改负载须先排空。它是客户端准入示例，与下文 RTC 分开计。 |

</details>

### 工具调用怎样进入下一轮

**一次只读查表。** 固定 `lookup("A") → "17"`。第一轮验证函数、参数和调用 ID，第二轮回填结果并核对答案。推迟回调或加入并行分支时，按会话和调用 ID 去重，拒绝把已取消的结果送进兄弟分支。

<details>
<summary>客户端与固定版服务 · 两轮完整脚本、失败样例、自动选择与 Responses 历史恢复</summary>

**单独启动工具服务。** 在已分配的单张 910B2 上，用固定版和本地 Qwen3-0.6B，`MODEL_PATH` 指向模型目录。普通 HF tokenizer 即使指定了函数名也会走[解析器检查](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/renderers/online_renderer.py#L243-L280)。只填解析器名会在[选择器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/parser/parser_manager.py#L25-L37)处返回空值。两个开关一起给，使用[Qwen3 JSON 解析器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/tool_parsers/__init__.py#L197-L205)。服务允许自动选择，下面两轮仍显式指定函数和 `none`。

```bash
vllm serve "${MODEL_PATH:?请设置本地模型目录}" --served-model-name probe \
  --host 127.0.0.1 --port 8000 --max-model-len 2048 \
  --enable-auto-tool-choice --tool-call-parser qwen3_json
```

在另一终端执行 `curl -fsS http://127.0.0.1:8000/health` 确认就绪。完成两轮后关闭自己的服务，再用下节命令启动 KV 事件实验。

先用只读的本地查表工具，例如给 `lookup("A")` 固定返回 `"17"`。向 `/v1/chat/completions` 发送带 JSON Schema 的 `tools`，先用 [`tool_choice={"type":"function","function":{"name":"lookup"}}`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/tool_calling.md#L88-L103) 让协议可重复。[请求校验](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/chat_completion/protocol.py#L937-L962)在有工具而没传 `tool_choice` 时会默认选 auto。下面只允许一次只读调用，按工具 ID 回填。先确认模型模板支持工具和关闭思考。`stream=false` 下打点包含读取整条响应的耗时，无法给出首字延迟。

```python
import json
from time import monotonic
from urllib.request import Request, urlopen

url = "http://127.0.0.1:8000/v1/chat/completions"
name = {"name": "lookup"}
fn = {"type": "function", "function": name}
schema = {"type": "object", "required": ["key"], "additionalProperties": False,
          "properties": {"key": {"type": "string", "enum": ["A"]}}}
tool = {"type": "function", "function": {**name, "parameters": schema}}
messages = [{"role": "user", "content": "请调用 lookup 查询 A，只回答查到的数字。"}]

def chat(choice):
    body = dict(model="probe", messages=messages, tools=[tool], tool_choice=choice,
                stream=False, temperature=0, max_tokens=128,
                chat_template_kwargs={"enable_thinking": False})
    req = Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urlopen(req, timeout=90) as resp:
        reply = json.load(resp)
    print(reply["id"], round(monotonic() - start, 3), reply["usage"])
    return reply["choices"][0]["message"]

start = monotonic()
assistant = chat(fn)
call, = assistant["tool_calls"]
f = call["function"]
assert call["id"] and f["name"] == "lookup"
args = json.loads(f["arguments"])
assert args == {"key": "A"}
result = {"A": "17"}[args["key"]]
messages.extend([assistant, {"role": "tool", "tool_call_id": call["id"],
                             "content": result}])
answer = chat("none")
assert not answer.get("tool_calls") and answer["content"].strip() == "17"
```

**CPU 复核。** 隔离执行 Core 0.32、0.35 和 0.36 的解析器选择与请求校验代码，用替身注册表和普通 HF tokenizer 条件测试。缺两项或只给解析器名时，指定 `lookup` 被拒。两项齐全时两轮通过入口检查。另用两次模拟 HTTP 回复验证客户端。正确回填通过，错函数、错参数、空 ID、重复调用或最终答案错误均触发失败。脚本用普通模式的 Python 断言检验固定样例。加入重试时按会话和调用 ID 持久化结果，再次收到相同调用时复用结果。此例没有在模型上运行。

换到自动选择时单独验证[启动开关、解析器和模板](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/tool_calling.md#L161-L173)。[Chat 服务](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/chat_completion/serving.py#L1016-L1076)区分指定函数、required、auto 和普通文本。合法 JSON 仍可能选错工具。另用 Responses API 时先查 [`VLLM_ENABLE_RESPONSES_API_STORE`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/responses/serving.py#L165-L192)，禁用存储会改写 `store`，找不到 [`previous_response_id`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/responses/serving.py#L352-L369) 会报错。恢复消息历史和复用 KV 要分别取证。

**把工具回调与准入分开。** 为同一工具固定返回值与等待，分别记录模型末包、工具开始/结束、回调入队、实际放行、下一轮首字、任务完成。再只改一项，依次试慢回调、重复回调、取消后晚到、父分支改写而兄弟分支仍活跃。期望同一调用最多生效一次，取消的结果不能串入新分支。失败和重试沿用最初任务时钟。

</details>

### 核对命中、引用和驱逐

**相同 513 个输入 ID，依次切换上报方式与盐。** 同盐复用时 `full` 可以再发 `BlockStored`。对照真实分配才能判断是否新写。再单独施加缓存压力，比较最后一个分支解除引用和物理块被复用的时刻。

<details>
<summary>910B2 待测 · 固定版订阅端、服务命令、四次请求与逐块诊断</summary>

**固定版设备步骤。** 单张 910B2，准备本地 Qwen3-0.6B 权重，单实例、单全注意力组，关闭投机与外部连接器。先在同机启动订阅端。此版[本机 TCP 地址让发布者主动连接](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_events.py#L432-L455)，因此订阅端要 `bind`。不要把带原始 token 的事件暴露给其他机器。本次只用固定版数据结构和模拟事件复核了 MessagePack 编解码。测试环境不允许 ZMQ 绑定，发布订阅链路未实测。

```python
import msgspec
import zmq
from vllm.distributed.kv_events import KVEventBatch

sub = zmq.Context.instance().socket(zmq.SUB)
sub.setsockopt(zmq.SUBSCRIBE, b"")
sub.bind("tcp://127.0.0.1:5557")
decode = msgspec.msgpack.Decoder(type=KVEventBatch).decode
while True:
    topic, seq, payload = sub.recv_multipart()
    batch = decode(payload)
    for event in batch.events:
        print(int.from_bytes(seq, "big"), batch.data_parallel_rank,
              type(event).__name__, getattr(event, "group_idx", None),
              getattr(event, "session_id", None),
              len(getattr(event, "block_hashes", ())), flush=True)
```

另开终端，`MODEL_PATH` 指向已校验的模型目录。使用[事件配置](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/kv_events.py#L11-L27)和[逐请求用量与计时开关](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/launchers/cli_args.py#L148-L151)。这两个开关都在[服务初始化](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/api_router.py#L157-L169)传入。

```sh
vllm serve "$MODEL_PATH" --served-model-name probe --host 127.0.0.1 --port 8000 \
  --max-model-len 2048 --enable-prefix-caching --enable-prompt-tokens-details --enable-per-request-metrics \
  --kv-events-config '{"enable_kv_cache_events":true,"publisher":"zmq","endpoint":"tcp://127.0.0.1:5557"}'
```

等 `/health` 返回成功，在第三个终端串行发四次相同输入。先确定 tokenizer 中 100 是有效普通 ID，记录服务实际块长 `B`。四次请求通过[ `session_id` 字段](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/protocol.py#L154-L161)共用一个[会话 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/base/serving.py#L243-L255)，用返回的请求 ID 区分各次尝试。`cache_salt` 单独控制前缀隔离。

```python
import json
from urllib.request import Request, urlopen

url = "http://127.0.0.1:8000/v1/completions"
for salt, mode in [("a", "incremental"), ("a", "incremental"),
                   ("a", "full"), ("b", "full")]:
    body = dict(model="probe", session_id="cache-probe", prompt=[100] * 513, temperature=0, max_tokens=1,
                cache_salt=salt, vllm_xargs={"kv_cache_report_mode": mode})
    req = Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urlopen(req, timeout=60) as resp:
        result = json.load(resp)
    print(body["session_id"], salt, mode, result["id"], result["usage"], result.get("metrics"),
          result["choices"][0]["text"])
```

1. **先看命中。** [`vllm_xargs`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/protocol.py#L379-L410) 进入 [`Request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/request.py#L119-L130)。检查 [`usage.prompt_tokens_details.cached_tokens`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L602-L615) 和 [`/metrics` 的前缀命中增量](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L660-L679)。单实例无其他请求时，分别取前后两次 `vllm:prefix_cache_hits_total` 和 `vllm:prefix_cache_queries_total` 之差。冷启动无同盐前缀时第 1、4 次预计为零。无驱逐时第 2、3 次应相同，上限为 `floor((513−1)/B)×B`，因为[最后一个位置要算 logits](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L282-L300)。缺字段当未知，检查日志和实际模板，不能填零。
2. **再看是否新写。** [`full` 且本地命中](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L302-L310)会把复用的整块也发成 [`BlockStored`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/block_pool.py#L356-L397)。同一事件可能含多块。CPU 在替换缓存查找、固定命中 512 个 token、块长 128 时，`incremental` 未重报，`full` 报一条含 4 块的事件。未传会话标识时该字段为 `None`。对比第 2、3 次的命中、`get_new_blocks` 实际分配和[按序列号发布的批次](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_events.py#L494-L501)。只有事件数多，不能解释成多写了 KV。订阅刚连接可能漏包，先预热其他盐，序号按批次检查，缺失就重采。
3. **再施加压力。** 用其他盐的长输入逐步挤占缓存，重复第 3 次。区分[引用计数归零、进入空闲链](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/block_pool.py#L787-L803)与[复用物理块时移除原哈希](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/block_pool.py#L729-L748)。[空闲的缓存块仍可能命中](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/design/prefix_caching.md#L196-L208)。[事件中的 `session_id`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_events.py#L89-L94)只标记触发上报的会话，共享块可能有多个持有者。诊断时在 EngineCore 的调度进程记录组号、块号、代次、事件时刻和持有分支，按回放计划给出的真实最后使用时刻累计无用驻留字节秒。仍被兄弟分支使用的父前缀不能算浪费。

冻结模型、分支树、到达、工具等待、压缩改写点、P:D 比和缓存预算。一次提供分支 ID 和显式结束事件，一次只据前缀推断。比较无用驻留字节秒、活分支下次需重算的 token、含工具等待的任务 p95 和按原始到达计的正确按期完成率。驻留下降而重算或尾延迟上升，先查是否误删，再独立改变放行策略。

</details>

### 为什么两处首字延迟不同

分开客户端首个有效内容、引擎排队和调度后首 token。两个 p95 相减得不到排队 p95。按请求 ID 和[执行步数](../topics/benchmarking-analysis/platform.md#固定平台实验)对齐 trace，关采集后再计时。

<details>
<summary>时钟与 NPU 诊断 · 逐请求字段、直方图、CPU 注入与 profiler 采集步骤</summary>

先取一次只生成一个 token 的成功请求。相同的“首字”有多个时钟，先确认起点再比较。

| 读数 | 起点到终点 | 延迟突然升高时先查 |
|---|---|---|
| [`metrics.queue_time_ms`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/base/serving.py#L60-L85) | 引擎排队到首次调度 | 队列、KV 预算、可运行槽位 |
| [`metrics.time_to_first_token_ms`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L619-L652) | 首次调度到引擎首 token，包含[预填充中间被抢占的等待](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L592-L600) | 前缀命中、重算、抢占、设备时间线。多个 prompt 或 `n>1` 时不返回这组逐请求计时 |
| [`vllm:time_to_first_token_seconds`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L930-L938) | 服务侧 `arrival_time` 到[处理首轮输出的迭代时间](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L501-L524)，[按引擎记入直方图](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L1284-L1285) | 前端开销、队列、预填充。不能用两组 p95 相减推算排队 p95 |
| 客户端首个有效内容 | 按计划到达或实际发出分别计到客户端解析出内容 | 投放延迟、网络、代理缓冲、思考或工具输出。上面的非流式脚本只看整包 |

**CPU 复核。** 单独取出[固定版计算函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/base/serving.py#L45-L97)，用普通对象代替请求和返回容器。注入排队、调度、首末 token 时间 `1.000、1.040、1.050、1.050` 秒，得到排队 40 ms、首 token 10 ms、平均 ITL 为空。[0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/generate/base/serving.py#L64-L89)和[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/entrypoints/generate/base/serving.py#L65-L90)同样返回这三个值。0.36 的 Chat 流还可记 `time_to_first_content_token_ms`，从调度计到[首次解析出非空内容的那批输出的末 token](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/openai/chat_completion/serving.py#L725-L735)。设 `n=1`、`stream_options.include_usage=true` 看[尾部用量包](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/openai/chat_completion/serving.py#L900-L916)。只返回工具调用时该项可空，不能等同于客户端工具参数收齐。

**从首字偏差追到 NPU。** 只在隔离的本机诊断服务操作。在上面的启动命令加 [`--profiler-config '{"profiler":"torch","torch_profiler_dir":"./probe-traces","torch_profiler_with_stack":false}'`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L36-L56)，使用新目录。固定版默认 [NPUWorker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1360-L1379) 与 [TorchNPU 封装](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L42-L75)要求关闭 `msmonitor_use_daemon`。用其他盐预热模型，将四请求脚本保存为 `prefix_probe.py`，确保 a、b 在本次服务内尚未使用。

```sh
(
  set -e
  curl -fsS -X POST http://127.0.0.1:8000/start_profile
  trap 'curl -fsS -X POST http://127.0.0.1:8000/stop_profile' EXIT
  python3 prefix_probe.py
)
```

接口未注册时先查[启动配置](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/profile/api_router.py#L35-L65)。worker 在[调用 runner 之前](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L905-L909)推进采集器，限定窗口按执行步数核对。对实际生成的每个 `*ascend_pt` 目录按[官方步骤](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L88-L115)运行 `torch_npu.profiler.profiler.analyse`。在 `ASCEND_PROFILER_OUTPUT/trace_view.json` 标出四个串行请求的执行区间，用 `kernel_details.csv` 看注意力、矩阵乘和拷贝次数及耗时。先核对冷、热两次真实调度的 token 数与图桶，再比较第二和第三次的执行步。若只多出上报事件而图和执行步一致，应先查主机端发布和队列。另起无采集服务重测延迟。

</details>

### 从放行记录识别真正的瓶颈

**请求和程序的尾延迟会给出相反结论。** R11 的预选 P01 用 2×910B2，112 个三轮程序同时到达。[默认 RTC 限流](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/README.md#L11-L32)使 336 条请求从发送到完成的 p99 由 295.14 升至 320.01 秒。从程序到达算到第三轮完成，程序 p99 却由 390.92 降至 341.13 秒，仍有 [25 个程序变慢](#分别计算请求和程序的尾延迟)。反序 P02 的两项 p99 都下降。

另一组 48 个程序中，收紧预算后 600 秒内 11 个走完 16 轮，30 个连首轮都没完成。先为首轮留名额再复测，别漏算饥饿的程序。见[固定窗口与整批的区别](../topics/distributed-serving/industry.md#多轮请求跑得更快是放行时机变了还是选对了副本)。

<details>
<summary>R11 原始对照 · P01、G01、B01、续轮只匹配 67/224 与 48 程序的饥饿负例</summary>

**RIDE 控制的 R11 重载。** [SWE-smith 三轮对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/README.md#L3-L30)用 Qwen3.5-35B-A3B BF16，2×910B2、TP2、MTP2、FULL、E36/R54，物理 KV 707 块 × 2,048 token，留一块。RIDE 管理模型服务和独立 RTC 限流器。[112 个程序同时到达](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/README.md#L97-L99)，种子 17，首轮隔盐冷启动，续轮接各自真实输出，带工具等待，共 336 个流式 completions，不重试。吞吐分子均为 43,516 个输出 token，分母为整批实耗。下表是项目测量。

| 配对 | 每次各自的直连 → 限流，输出 token/s | 哪个解释仍待验证 |
|---|---:|---|
| 预先选定的 P01，默认 RTC | 109.69 → 125.98 | 平均 TTFT 90.59 → 73.60 s，请求端到端 p99 却从 295.14 升至 320.01 s。 |
| G01，model-guided | 111.78 → 227.96 | [反馈](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/myc-r11-g01/feedback.json#L12-L37)有 336 次释放，其中 112 次终轮。预算从 663,552 升至 884,736 token，最大预测 522 页，按页数否决 0 次。 |
| B01，普通 RTC 固定预算 | 109.65 → 225.01 | [预算取 G01 上限](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/README.md#L36-L55)，但普通 RTC 的程序标记和显式释放与 `rtc1` 不同，不能从两行差值估算预测收益。 |

[相同 prompt 摘要](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/myc-r11-g01/pair.json#L1-L14)共 179 条，扣除 112 个首轮，续轮仅 67/224 匹配。下一步固定续轮 token、`rtc1`、预算变化轨迹和顺序，只切换页数检查。先确认边界附近的提案真被否决，再看放行和按时完成数。另做各自真实输出的闭环验证。[固定题集 QA01](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/README.md#L69-L77) 中 MMLU-Pro 从 150/200 降至 147/200，两个公开轨迹的 HTTP p99 都上升，轨迹回放没有运行代码判题。

**谁等不到第一轮？** [另一次 48 程序 RIDE 对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-35b-c48-budget-20261126/README.md#L3-L23)用一台热 Qwen3.5-35B-A3B BF16 实例、双 Ascend、TP2，初始约 40k，物理 913 块，调度预算收紧到 160 × 2,048 token，每种配置一次。16 轮负载各续自己的输出，前 600 s 收紧组引擎记 221 步，客户端记 222 次返回，最后采样在 599.645 s。11 个程序完成 16 轮，30 个程序仍未完成首轮。保持等待、到达和总预算，单独为首轮预留名额。一起报告 48 个到达中按时完成首轮的数目、总步数和完整任务数。另一个三轮整批用固定历史，两种窗口也不能混作副本路由收益。

</details>

<details>
<summary>CPU · R11 的两种 p99 与逐个程序的快慢</summary>

### 分别计算请求和程序的尾延迟

在[四组原始请求](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227)所在的 `reports/controller-r11-20261227` 目录用 Python 3.12 运行。按程序 ID 配对直连和限流两组。每条请求从发送计到完成。每个程序从到达计到第三轮完成，包含工具等待。这批数据没有失败或重试，换负载前先检查断言。

```python
import json
from pathlib import Path
from statistics import quantiles

def p99(values):
    return round(quantiles(values, n=100, method="inclusive")[98], 2)

for pair in ("p01", "p02"):
    root = Path("myc-r11-" + pair)
    arms = []
    for arm in ("direct", "controller"):
        rows = json.loads((root / f"{arm}-requests.json").read_text())
        assert len(rows) == 336 and all(r["status"] == "ok" for r in rows)
        tt = [r["finished_seconds"] - r["sent_seconds"] for r in rows]
        jct = {r["session_id"]: r["finished_seconds"] - r["program_arrival_seconds"]
               for r in rows if r["round_idx"] == 2}
        hashes = {(r["session_id"], r["round_idx"]): r["prompt_token_ids_sha256"] for r in rows}
        assert len(jct) == 112 and hashes.keys() == {(k, t) for k in jct for t in range(3)}
        print(pair, arm, p99(tt), p99(jct.values()))
        arms.append((jct, hashes))
    (a, x), (b, y) = arms
    assert a.keys() == b.keys() and all(x[k, 0] == y[k, 0] for k in a)
    print("程序更慢", sum(b[k] > a[k] for k in a),
          "三轮输入都相同", sum(all(x[k, t] == y[k, t] for t in range(3)) for k in a))
```

**CPU 复核。** 每组的两项 p99 依次对应请求和程序，单位为秒。P01 直连为 295.14、390.92，限流为 320.01、341.13。P02 先跑限流，仍按直连 → 限流比较，请求 320.39 → 303.53，程序 374.66 → 328.21。限流后 P01、P02 各有 **25、29** 个程序变慢，三轮输入哈希都相同的分别只有 **10、16** 个。首轮一致，后续沿各自生成的历史运行，不能把逐程序差异全归给网关。逐请求 `control_admission_seconds` 为空，无法单独还原网关排队。

**对不上数字时先查百分位算法。** 本例对两种样本都用[流式报告的线性插值](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/README.md#L97-L102)。P01 [客户端摘要](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/myc-r11-p01/pair.json#L18-L60)保留另一种算法，直连请求和程序 p99 分别为 295.86 和 389.13 秒。请求列要与 [`streaming` 的毫秒值](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/myc-r11-p01/pair.json#L66-L102)核对。

</details>

### 恢复时先查状态是否有效

<details>
<summary>CPU · 分别跑 Ascend 续轮准入和 SGLang 分叉函数</summary>

### 续轮准入和分叉位置

工具结果发回后，分别检查本地命中能否节省工作，分叉位置能否建立检查点。下面是两个独立栈的局部测试。在同一父目录分别准备 [`vllm-ascend`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/decoder_append_prefill_scheduler.py#L61-L85)、[`sglang`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/mem_cache/prefill_checkpoint.py#L36-L50) 两个链接所示提交。Python 3.12 只取出三个原函数，使用合成对象，无需安装引擎。

```python
import ast
from pathlib import Path
from types import SimpleNamespace as Obj

def load_functions(path, wanted, owner=None):
    nodes = ast.parse(Path(path).read_text()).body
    if owner:
        nodes = next(x.body for x in nodes if isinstance(x, ast.ClassDef) and x.name == owner)
    picked = [n for n in nodes if getattr(n, "name", "") in wanted]
    scope = {}
    exec("from __future__ import annotations\n" + ast.unparse(ast.Module(body=picked, type_ignores=[])), scope)
    return {k: scope[k] for k in wanted}

gate = load_functions("vllm-ascend/vllm_ascend/core/decoder_append_prefill_scheduler.py",
                      {"_requires_decoder_cache_hit", "_should_reject_decoder_cache_miss"},
                      "DecoderCacheAdmissionMixin")
req = Obj(sampling_params=Obj(extra_args={}))
model = Obj(prefix_replay_tokens=16, _requires_decoder_cache_hit=gate["_requires_decoder_cache_hit"])
reject = gate["_should_reject_decoder_cache_miss"]
for strict in (0, 1):
    req.sampling_params.extra_args["require_decoder_cache_hit"] = strict
    print(strict, [reject(model, req, hit) for hit in (0, 16, 32)])

branch = load_functions("sglang/python/sglang/srt/mem_cache/prefill_checkpoint.py",
                        {"branch_checkpoint"})["branch_checkpoint"]
print([branch(8, pos, 24, 8) for pos in (15, 16, 24)])
```

**CPU 复核。** 关闭 D 端强制命中后，三项均为假。开启后对 0、16、32 个命中 token 依次为 `True, True, False`。真表示此项检查会拒绝，假仍需通过[其余条件和分配](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/decoder_append_prefill_scheduler.py#L160-L199)。SGLang 返回 `None, 16, None`，分叉须严格位于两端之间且与前缀的差为整块。能形成候选位置，仍须查[完整选择条件](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/mem_cache/prefill_checkpoint.py#L93-L109)和实际写入。

</details>

**先核对失败条件。** IntelliStream 的 StateAxis 程序调度在独立宿主上 234/234 请求输出一致，普通请求 TPOT p99 却恶化 **8.082%**，超过 5% 上限。另一个 [GDN State Codec](../topics/quantization-compression/platform.md#组织资源--公开-mod) 的 `replace` 模式推进编码槽后，旧 dense 副本已失效，不能直接回退。

<details>
<summary>StateAxis · 共享持有者、17 槽压力、68 槽程序调度与性能否决</summary>

**状态还能认出原来的持有者吗？** IntelliStream 的两个 StateAxis 实验都用 Qwen2.5-14B BF16、256 个物理缓存块、vLLM-Ascend `v0.23.0rc1-openeuler` 镜像里的独立宿主，NPU 两臂各三次新进程。两组容量和负载不同。

| 先复核哪一条规则 | 项目原结果 | 重放时保留的反例 |
|---|---|---|
| [会话生命周期](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/src/stateaxis_session_lifecycle/__init__.py#L10-L31)把状态代次、共享持有者和租约分开。释放其中一个持有者后，让另一个继续。 | [17 个状态槽的压力测试](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/evidence/ISSUE11_SESSION_PRESSURE_CLOSURE_20260815.md#L38-L66)中，两侧各发生 6 次压力驱逐，软保护使重算输入从 12 降至 0 token，TTFT p99 却从 63.965 升至 65.091 ms（+1.76%）。 | 对照的 `409 StaleState` 失败尝试要计时，不能多算一次服务。[修正后](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/evidence/ISSUE11_SESSION_PRESSURE_CLOSURE_20260815.md#L85-L90)每次两侧都是 19 项逻辑操作，各臂吞吐中位数 8.8560 → 8.9009 次/s。 |
| [按程序调度](https://github.com/intellistream/stateaxis-program-aware-scheduling/blob/c5cf1cf0abfacd48c35f823c55f71782dd68333f/src/stateaxis_program_aware_scheduling/__init__.py#L10-L31)在请求边界按已获服务量选线程。[68 槽、batch 1](https://github.com/intellistream/stateaxis-program-aware-scheduling/blob/c5cf1cf0abfacd48c35f823c55f71782dd68333f/evidence/ISSUE12_PROGRAM_PERFORMANCE_CLOSURE_20260815.md#L17-L32)，每次含 4 个已有进度的四路分叉程序、12 个新程序、4 个普通请求及 ToolBench 三步拓扑。 | [正式结果](https://github.com/intellistream/stateaxis-program-aware-scheduling/blob/c5cf1cf0abfacd48c35f823c55f71782dd68333f/evidence/ISSUE12_PROGRAM_PERFORMANCE_CLOSURE_20260815.md#L41-L66)中 234/234 请求输出精确匹配，候选三轮共改变选择 29 次，零回退。程序吞吐中位数只提高 0.355%，程序完成 p95 仅降 0.378%，普通请求 TPOT p99 恶化 8.082%，超过 5% 限制。 | 即使普通请求 TTFT p99 下降，仍未通过性能门槛。[此 MOD 默认关闭](https://github.com/intellistream/stateaxis-program-aware-scheduling/blob/c5cf1cf0abfacd48c35f823c55f71782dd68333f/README.md#L31-L51)，需同时规划会话依赖并核对研究清单摘要，移除调度 MOD 可退回普通调度。 |

在各仓库的 [issue11 目录](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/evidence/issue11-session-pressure-20260815-r3/result_corrected_r3c.json)和 [issue12 目录](https://github.com/intellistream/stateaxis-program-aware-scheduling/blob/c5cf1cf0abfacd48c35f823c55f71782dd68333f/evidence/issue12-program-performance-20260815-r7/result-r9.json)运行 `sha256sum -c SHA256SUMS`，读 `result_corrected_r3c.json` 或 `result-r9.json`。**CPU 复核**各 16 项摘要通过，两种配置都拒绝 `fail_closed=False`。本次软件源没有相容的 `vllm-hust-ext>=0.3,<0.4`，未跑 Manager 激活测试。不能用登记记录代替宿主执行证据。

</details>

**把基线补齐。** RIDE 在 4×910B2 上回放 100 个 ShareGPT 会话。动态 PPD 对整段 PD 是 3.29 倍输出吞吐，改用[增量 PD](../topics/distributed-serving/platform.md#组织资源--公开-mod)作基线只高 **1.24%**。静态与动态 PPD 都把 352 次续轮留在 D，选路算法本身的收益仍未知。

<details>
<summary>PPD 复算 · 原协议、四个对照、会话尾部、正确性与故障注入</summary>

**解码端真的还持有这些块吗？** [RIDE PPD 复算入口](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/README.md#L3-L16)用 Python 3.11/3.12。将[作者 PPD 源码](https://github.com/freelulul/vllm-ppd/blob/28aaa63c6d7a0a0e00d97f8c958291bb6b6a4367/ppd/optimizer/ppd_decision_engine.py#L410-L424)固定到 [指定提交](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/README.md#L49-L52)，`PPD_SRC` 指向其仓库根。在 `pd-kv-transfer-opt` 根目录运行。

```sh
(cd results/2026-12-28-ride-ppd && sha256sum -c SHA256SUMS)
PYTHONPATH="$PPD_SRC" python3 -B ride-ppd/test_protocol.py -v
python3 -B ride-ppd/reproduce.py --dest ./ppd-tables
```

**CPU 复核。** 1,355 项摘要及 15 项测试通过，未提供作者模块会跳过 3 项。读 `primary_runs.csv`、`transport_effect.csv` 和 `by_request.csv`。项目在[四张 910B2、两对 TP1 的 P/D 实例](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L71-L78)上跑 Qwen2.5-14B-Instruct BF16。用[原环境回执](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/raw/platform.json#L3-L40)核对，Core `0.28.1.post1.dev103`、Ascend `0.25.1rc2.dev125`、RIDE `0.3.4`，每实例 KV 129,792 token，块长 128，上下文 8,192，调度上限 4,096。首轮冷启动，每会话固定实例对，单机回环 TCP 共享 1 Gbit/s，无额外 RTT。100 个 ShareGPT 会话按均值 1 会话/s 的泊松过程到达，452 次请求，温度 0.8，固定输出长度、忽略 EOS，续接各自真实输出。[124,713 个输出 token 从首条计划到达到末条完成计时](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L7-L17)。TTFT 从发出请求起算，TPOT 只计首字之后，两者都对续轮取均值。按时完成数含首轮，迟到请求继续跑。

| 方式 | 输出 token/s | 续轮 TTFT（s） | 续轮 TPOT（ms） | 30 s 内完成 | 传输 GB |
|---|---:|---:|---:|---:|---:|
| 整段 PD | 240.91 | 45.589 | 29.12 | 117/452 | 63.208 |
| [只发缺失部分的 PD](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L35-L53) | 783.66 | 0.727 | 35.64 | 447/452 | 10.069 |
| 静态 PPD | 794.89 | 0.131 | 36.01 | 448/452 | 2.436 |
| 动态 PPD | 793.39 | 0.128 | 35.96 | 448/452 | 2.436 |

动态相对整段 PD 为 3.29 倍，但续轮 TPOT 上升 23.5%。整段发送中 [53.05 GB 已在 D 上](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L29-L33)。相对增量 PD，动态吞吐只高 1.24%，30 秒内仅多完成一个请求。静态、动态都把 352 次续轮留在 D，尚未测出在两条路径间选择的独立收益。

**换成会话时钟。** 对照 [`completion.py`](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/completion.py#L16-L51) 和[分位数插值](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/ride_ppd/evidence.py#L38-L44)。在重建的 `session_end.csv` 取 `stable1r000 / cutshare000 / stable1r001 / stable1r002`，依次对应上表四行。每个会话从首轮计划到达到末轮结束，CPU 复算的 `p95_session_s` 依次为 435.96、75.88、74.03、73.97 秒。30 秒完成数按请求算，不能把 448 当作完成的会话数。

**正确性另测。** [固定完整输入和缓存隔离的 26 对冷重算](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/validation.md#L18-L25)共 832 个贪心位置相同。换成[同种子、首轮输入和输出各 128 token 的批次对照](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/validation.md#L26-L41)，每个 D 从单路变成并发 8 路，16 个请求中首 token 全同，整段只有 4 条一致，降温到 0 也只有 6 条一致。保留[两类作废记录](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/SNAPSHOTS.md#L39-L51)，包括读完 SSE 结束帧后控制器仍遇断连，以及静态复测向 D 提交时断连。客户端收到足额 token 仍要核对控制器的完成回执。

**故障注入。** [`Policy.choose`](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/ride_ppd/policy.py#L22-L77)遇到未测的子表项会拒绝，`dynamic` 关闭了 `source` 的 512 阈值捷径。[`HostTCP.start_load_kv`](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/ride_ppd/connector.py#L179-L185)发现实际命中与承诺区间不符会抛错。固定会话上限和块预算，用同一长历史及回调分别走 D 本地追加、P 远端预填充和动态选择。依次只动一个条件，令回退点跨过检查点、改变 D 占用、在等待中驱逐一块、P 排队后故障。记下状态写入、补发字节、重算、D 停顿、恢复到首字和按期完成数，失败重试不重置时钟。

</details>

<details>
<summary>GDN · 编码状态拒绝旧副本、主线内部检查点和 P/D 限制</summary>

**混合模型还得核对循环状态。** GDN State Codec 的单请求 `replace` 解码只推进编码槽。[读取旧 dense 副本的续轮](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L567-L615)会被拒绝。有任一活编码槽时，[混合批或多请求解码](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/tests/test_runtime_fallback.py#L43-L104)也不能安全切回原生。[新 prefill 可覆盖对应槽](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/README.md#L84-L97)，不会自动写回或恢复。让同一回调单独来、与新 prefill 同批来，再用 `shadow` 对照，计入拒绝和重建。仓库根运行 `PYTHONPATH=src python3 -m pytest -q tests/test_runtime_fallback.py`，CPU 复核 11 项通过，覆盖状态判断，未加载 NPU 算子。

**上游变化。** 另查 12 月 31 日合入的 [Ascend #25596](https://github.com/vllm-project/vllm-ascend/pull/25596)。这是原生 GDN 内部检查点，和上面的编码 MOD 分开验证。主线默认关闭。只加 `--additional-config '{"gdn_internal_prefill_checkpoints":true}'`，先启用前缀缓存，确认 [Mamba 缓存模式为 `align`、BF16、K=V=128、PCP=1、不开 ubatching](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/gdn_checkpoint.py#L41-L72)。做 P/D 时先查[生产端限制](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/gdn_checkpoint.py#L22-L39)，只接非池化的 MooncakeConnectorV2 拉取模式，需 eager、DCP=1 等条件。先看 [FLA 算子和宿主页映射](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn.py#L203-L211)，再查每层 `_ascend_gdn_prefill_backend` 与 `_ascend_internal_checkpoint_enabled`。缺少 FLA 条件，本地与 A2/A3 的生产端可走 Triton，[A5 生产端则保留调度器切分](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/configuration/additional_config.md#L611-L628)。从[分派测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/test_gdn_checkpoint_dispatch.py#L178-L230)和[缓存往返、恢复尾段的设备用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/one_card/test_gdn_checkpoint_states.py#L31-L118)入手，比较相同命中量下的状态误差、实际 forward 次数和回调 TTFT。任一层无法导出，先确认切分路径。此开关不能移植为固定版参数。

</details>

<details>
<summary>英文实验记录 · 生命周期、排空、前缀与交接条件</summary>

**Test the lifecycle signal, not just the hit rate.** Replay the same tool waits, forks and compactions twice, first with explicit branch IDs and end events, then with prefix-inferred identity, keeping model, arrivals, P:D split and cache budget fixed. Measure (i) byte-seconds retained after a branch really ended, (ii) live-prefix re-prefill at its next turn, and (iii) successful task completions within deadline, including tool waits. A retained parent prefix that a sibling still needs is not waste. If byte-seconds fall but re-prefill or task p95 rises, the intervention reclaimed the wrong state. Only then vary the planner separately.

**When can the next root start?** In [AIPerf v0.15.0 finite Weka replay](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/docs/tutorials/weka-trace.md#L87-L124), a background child can outlive its parent's reply. The [scheduler](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/timing/strategies/agentic_replay.py#L405-L439) admits another root on that lane only after the tree drains. To test this with one lane, keep foreground replies fixed and delay the last child’s HTTP response-body EOF until after the parent finishes. Log the last visible reply, tree drain and next root start separately. A later start can reflect the replay policy even if foreground latency stays flat.

**Which release ends a program?** In [vLLM-HUST’s R11 SWE-smith replay with RIDE](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/README.md#L3-L30) (Qwen3.5-35B-A3B BF16, TP2, 2×910B2), [G01](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/myc-r11-g01/feedback.json#L12-L37) logged 336 releases, 112 final, and no admission blocked by the page estimate. The control plane managed the service and a separate admission controller. Guided throttling raised throughput from 111.78 to 227.96 output tok/s. [Fixed-budget throttling](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/README.md#L36-L55) reached 225.01 tok/s at the guided ceiling with a different release protocol. Of G01’s 179 matching prompt hashes, [112 were first turns](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/README.md#L97-L99), leaving only 67/224 matching continuations. Replay identical turns under G01’s `rtc1` protocol, toggle only the page check and count changes in admissions and on-time program completions.

**Which blocks survived?** On the [fixed platform](../topics/README.md#固定实验平台), enable KV events and set [`kv_cache_report_mode="full"`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L302-L310). A prefix hit can now [re-emit `BlockStored`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/block_pool.py#L356-L397) without a new allocation. Trace [when the reference count reaches zero](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/block_pool.py#L787-L803) and [when the block is evicted](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/design/prefix_caching.md#L196-L208) separately. In IntelliStream’s separate [StateAxis pressure test](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/evidence/ISSUE11_SESSION_PRESSURE_CLOSURE_20260815.md#L38-L66) (Qwen2.5-14B BF16, 17 state slots, three NPU runs per arm), soft protection cut recomputed prompt tokens from 12 to 0 while p99 TTFT rose 1.76%. The [corrected comparison](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/evidence/ISSUE11_SESSION_PRESSURE_CLOSURE_20260815.md#L85-L90) keeps the control’s `409 StaleState` attempt on the clock and counts 19 logical operations per run on both sides.

**Will the decoder still have the promised blocks?** In a [four-card 910B2 replay](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L35-L53), static and dynamic PPD both kept all 352 follow-ups on the decoder. With [incremental transfer](../topics/distributed-serving/platform.md#组织资源--公开-mod) over rate-limited loopback TCP, the P/D baseline sends only missing KV. The [connector](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/ride_ppd/connector.py#L179-L185) raises an error if residency has changed. Evict one block during a tool wait and measure recovery bytes and time to first output, including any failed attempt.

**Can a returning call use the dense state?** In [GDN State Codec](../topics/quantization-compression/platform.md#组织资源--公开-mod), single-request `replace` decode advances the encoded slot alone. The [runtime](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L567-L615) rejects a continuation that would read its stale dense copy. Even one live encoded slot [blocks native fallback for a mixed batch](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/tests/test_runtime_fallback.py#L43-L104). Replay the same return alone and beside a fresh prefill. Count rejected resumes and include any reconstruction in time to first output.

**Who gets a first turn?** In the [48-program RIDE replay](../topics/distributed-serving/industry.md#多轮请求跑得更快是放行时机变了还是选对了副本), the [600 s window](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-35b-c48-budget-20261126/README.md#L3-L23) let each arm continue its own outputs on a warm Qwen3.5-35B-A3B instance (BF16, TP2, two Ascend cards). Under the tighter scheduler budget, 11 programs finished all 16 turns while 30 never finished their first. To test a first-turn reservation, hold arrivals, tool waits and the block budget fixed. Report first turns completed by the deadline alongside total steps and completed programs. Keep every arrival in the denominator.

**Test the handoff.** Replay identical long histories and tool returns. Compare local append on D, remote prefill on P and adaptive routing. Hold the session cap and page budget fixed. Move the rewind across a checkpoint, vary D occupancy independently, then fail P *after* queueing. Record state writes, replayed tokens, transferred bytes, D stalls and tasks completed by deadline per arrival, including retries on the original task clock.

</details>

## 区分搜索继承与跨任务迁移

### 把候选程序和搜索器分开评分

把原生引擎、常规调参、候选程序和搜索器分别编号。重启后用未参与搜索的请求做[整引擎验收](../topics/benchmarking-analysis/industry.md#昇腾算子评测与整引擎验收)。只继承补丁能否领先？只继承经验能否更快找到可用解？两代搜索器再各自改一次策略，后代在另一批新任务上各自比父代进步多少？这三问需要三套对照。

- [vLLM 并发搜索](#自动调参漏掉的并发点)在合成曲线上把 6 报为边界，漏掉同样达标的 12。先检验单调性再用二分结果。
- [NVIDIA KDA](#验收一个候选算子) 的三组模拟请求中只有一组执行候选，恰好这一组变慢。即使整体中位数改善也应拒绝。
- [InferRSI 缓存搜索](#复算四个缓存候选)在 8×910B1 上预选四档配置，胜出配置单独起服务复验，只覆盖标称 5 秒的视频。
- [InferRSI 检索搜索](#复跑没有改进的搜索)四轮开发集 Hit@1 都是 6/8。没有改进，保留 H0。留出评测 0 次，结果未知。
- [SwarmEvolve](#程序分数与验收规则) 在 R11 三项任务共 15 对中取得 12 胜 3 平。另一项 MMLU-Pro Quick 200 只答对 120 题，直答 148 题。

<details>
<summary>实验设计 · 补丁与经验交叉、同预算递归测试、程序分数与配对反例</summary>

### 程序分数与验收规则

把引擎版本、候选程序档案、经验库、优化器与评测器分别编号。一次搜索得到更好的程序，只够回答第一行。检验递归自改进（RSI）还要测下一代优化器怎样学习。

| 本轮改变了什么 | 同预算对照 | 必须保留的证据 |
|---|---|---|
| 程序或引擎补丁 | 同一基线、评测器和留出流量，重新起进程比较原生、常规调参和入选补丁 | 正确性、SLO 内完成数、首次有效结果耗时、失败轮和被人工放行的轮次 |
| 检索来的经验 | 继承引擎补丁开/关 × 经验库开/关，每个组合从相同兼容基线启动。另放一组等长无关历史，排除目标任务和别名 | 补丁单开检验现成实现，经验单开检验重新搜索。固定提议模型、裁判、硬件、停止规则和多组种子，记录检索命中与实际采用的修改 |
| 搜索策略本身 | 原版与修订版优化器拿到同一批新失败和相同预算，各自再改一次自己的策略。随后冻结两个后代，清空程序档案及试验缓存 | 在第二套未见过的引擎任务上，各自与**自己的父代**配对，用独立裁判比较改进量。计墙钟、设备小时、模型 token 和人工审核 |
| 在线控制器 | 流量由短变长再恢复。等设备小时比较固定配置、周期回放和每次切换用线上留出组复验的控制器 | 计搜索、排空、失败灰度、回滚与恢复时间。分别报全程达标请求数和达标输出 token 数除以设备秒 |

**有程序分数的例子。** 从 [SwarmEvolve 目录](https://vllm-hust.sage.org.ai/plugins.html#swarmevolve)和[扩展任务页](https://vllm-hust.sage.org.ai/bonus.html#swarmevolve)进入，按[公开实验报告](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/swarmevolve-r11-20261210/README.md#L14-L29)核对。G4 从程序档案选父代，在隐藏状态并行探索改法，再合成代码，隔离执行和评分后将合法候选放回档案。[R11 实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/swarmevolve-r11-20261210/README.md#L14-L29)用 SDK 2026.11.26.11、Qwen3.5-35B-A3B BF16、TP2、2×910B2、HBM 上限 96%。同任务同种子配对，预热后双方各 3,600 s，都保留初始程序，取预算内已评分入档的最高分。

[15 对原始分数](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/swarmevolve-r11-20261210/scores.csv#L1-L16)按任务、种子和重复序号匹配，G4 对直接编写程序共 12 胜 3 平。第二自相关与 Helmholtz 用 `0.1.0.dev12+speed2`、只开 Parent Prep 并加任务补丁，种子 45–47，分别 3 胜。Convex-14 用优化前 dev12，每种子重复三次，6 胜 3 平。三平全在种子 47，按绝对差不超过 `1e-12` 判平。不要跨题平均裸分。另看 MMLU-Pro Quick 200，G4 只答对 120 题，直答 148 题。再筛的 56 题中三种分支配置分别答对 36、43、34 题，均少于直答的 47 题且耗时更长。公开 CSV 可复算胜负，无法据此重新搜索、独立评分或证明优化器已递归改进。

**一组会令结论反转的单测。** [InferRSI 构造例](https://github.com/InferMatrixLab/InferRSI/blob/d61c89f1e9073d8d648f31ee7b92caec4b473738/tests/benchmark/test_evaluation_compare.py#L21-L58)中，旧组 `z,x,y` 的收益为 `100,1,100`，新组 `x,y,z` 为 `2,3,200`。分组取中位数再相除得 0.03。按键相除得到 `2,0.03,2`，中位数为 2。事前冻结工作负载、设备、种子和配对键，不能看过结果才选统计量。查[按键配对](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/src/inferrsi/benchmark/evaluation/comparison.py#L122-L145)、[保护任务回归](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/src/inferrsi/benchmark/evaluation/comparison.py#L213-L234)及[缺失轮次不补配](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/tests/benchmark/test_evaluation_compare.py#L60-L87)。打乱、重复交付不得改变结论。输出计划对数、有效对数和缺失原因，参见整引擎验收。

</details>

<details>
<summary>CPU · vLLM 自动搜索并发，何时会漏掉更高的可行点</summary>

### 自动调参漏掉的并发点

在 [vLLM 主线快照](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tools/recipes/sweep/adaptive_concurrency.py#L119-L190)根目录运行。用 Python 3.12 取出原始搜索和判分函数，替换启动服务与实际压测。并发种子 4、上限 16、增长倍数 2，每档三轮。假设 1 至 6 和 12 可以达标，其他点都不通过。第二次让所有并发都失败。

```python
import ast, shlex
from contextlib import nullcontext
from pathlib import Path
from statistics import median
from types import SimpleNamespace

p = Path("tools/recipes/sweep/adaptive_concurrency.py")
args = SimpleNamespace(seed_concurrency=4, max_concurrency_cap=16, growth_factor=2.,
                       num_runs=3, minimum_compliance=.95, ttft_sla_ms=100., tpot_sla_ms=None,
                       input_tokens=128, output_tokens=16, results_dir=".", dry_run=False,
                       serve_cmd="mock", bench_cmd="mock", server_ready_timeout=1,
                       show_stdout=False, continue_on_error=False)
def measure(*args, workload_value, **kwargs):
    visited.append(workload_value)
    good = workload_value in passing
    return [dict(completed=100, failed=0, duration=10, request_goodput=10 if good else 9,
                 p99_ttft_ms=80 if good else 140)] * 3

scope = dict(Path=Path, shlex=shlex, median=median, ParameterSweepItem=dict,
             parse_args=lambda: args, run_server=lambda *a, **kw: nullcontext(),
             run_comb_workload=measure)
nodes = [n for n in ast.parse(p.read_text()).body if isinstance(n, ast.FunctionDef)
         and n.name in {"_number", "_num_prompts", "_sla_eligible", "main"}]
exec("from __future__ import annotations\n" + ast.unparse(ast.Module(body=nodes, type_ignores=[])), scope)
search = scope["main"]
for passing in ({1, 2, 3, 4, 5, 6, 12}, set()):
    visited = []
    print("exit", search(), "visited", visited)
```

**CPU 复核。** 第一次走 `1 → 4 → 8 → 6 → 7`，报告 `PASS=6, FAIL=7`。[二分](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tools/recipes/sweep/adaptive_concurrency.py#L206-L262)没有访问 12。第二次走 `1 → 4 → 2`，没有达标点，两次退出码却都是 0。这是人为构造的非单调曲线。实机先核对 `--seed-concurrency` 与 `--max-concurrency-cap`，代码取两者最大值作为上界。若边界附近更换图档位或批形状，额外测两侧和更高档，按相同请求与质量门槛复验。

</details>

<details>
<summary>CPU · 运行 KDA 的原始比较器，制造全局改善但实际命中组变慢的反例</summary>

### 验收一个候选算子

在 [KDA 固定提交](https://github.com/NVlabs/kda/blob/0fdb470214e5ffe2e299f7b915c5a637dbbbd1ce/engine/workflows/kernel_to_engine/check.py#L241-L315)的 `engine/workflows/kernel_to_engine` 目录运行。Python 3.12、Pydantic 2.13.4。这里用虚构的调用、摘要和质量结果，直接调用 `compare`。跳过真实制品审核、编译和测量。

```python
from check import Intake, Comparison, compare

def verdict(hit_ms, hits):
    note = dict(summary="synthetic", evidence=["fixture"])
    plan = Intake(**note, ledger=None, objective="ms", direction="lower",
                  candidates={"K": dict(submission="s", solution="K",
                                        files=["k.cu"], allow_fallback=["shape"])})
    ctx, patch, code = "a"*64, "b"*64, "c"*64
    pairs = []
    for i, (ms, h) in enumerate(zip([80, 90, hit_ms], hits, strict=True)):
        cfg = dict(context=ctx, workload=str(i)*64, requests=1, errors=0)
        route = dict(artifact=code, calls=1, hits=h, fallbacks={"shape": 1-h})
        pairs.append(dict(
            stock=dict(**cfg, run=f"A{i}", candidate_hits=0, metrics={"ms": 100}),
            patched=dict(**cfg, run=f"B{i}", patch_sha256=patch,
                         routes={"K": route}, metrics={"ms": ms})))
    rows = Comparison(**note, decision="accept", quality="pass", pairs=pairs)
    try:
        return compare(plan, {"K": code}, patch, ctx, rows)
    except ValueError as e:
        return str(e)

print(verdict(110, [0, 0, 1]))
print(verdict(95, [0, 0, 1]))
print(verdict(95, [0, 0, 0]))
```

**CPU 复核。** 三组基线均为 100 ms，前两组形状不适用，走回退，观测 80 和 90 ms。若唯一命中组用 110 ms，整体配对改善中位数仍有 10 ms，但命中组倒退 10 ms，第一例被拒。改成 95 ms 得到 `{'K': 1}`。最后移除全部命中，被判为候选未执行。真实计时还要解释回退组为何变快。未验证候选的数值或设备性能。

</details>

<details>
<summary>CPU · 从四个实测候选追到复验提交，查计时、质量和退出状态</summary>

### 复算四个缓存候选

在 [InferRSI 固定提交](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/trace/evidence/h3-ref2va-ascend-293/results/cache-range-selection.json#L1-L27)根目录运行。读 MiniMax-H3 Ref2VA 的媒体检查退出码和生命周期回执，不下载模型。检查发生在相同标称 5 秒负载的四个候选之间，`control` 是搜索对照，完整复验另有 dense 基线。

```python
import json
from pathlib import Path
from statistics import mean

root = Path("trace/evidence/h3-ref2va-ascend-293/results")
pilot = json.loads((root / "cache-range-selection.json").read_text())
eligible = {}
for name, arm in pilot["arms"].items():
    t, q = arm["timing"], arm["quality"]
    ok = (t["completed"] == len(t["samples_ms"]) == len(q) == 3
          and t["failed"] == t["missing"] == 0
          and arm["lifecycle"]["status"] == "pass"
          and all(x["exit_code"] == 0 for x in q))
    if ok:
        eligible[name] = mean(t["samples_ms"]) / 1000
print({k: round(v, 3) for k, v in eligible.items()})
assert len(eligible) == 4 and min(eligible, key=eligible.get) == pilot["selected_profile"]
print("筛选结果", pilot["selected_profile"])
final = json.loads((root / "final-5s/measurements.json").read_text())
print("预选与复验版本", pilot["final_candidate_revision"][:8], final["context"]["candidate_revision"][:8])
```

**CPU 复核。** 依次得到 `control / mc8r12 / mc8r24 / mc8r48` 平均 142.261、121.233、106.730、105.324 秒。每档同一服务三次，前两名仅相差约 1.3%，不能确认优劣稳定。预选记录写的是 `c18fff65`，[最终计时](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/trace/evidence/h3-ref2va-ascend-293/results/final-5s/measurements.json#L1-L15)用 `098b51f6`。[启动配置](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/trace/evidence/h3-ref2va-ascend-293/results/final-5s/candidate-profile.json#L1-L10)选 `cache_dit`、最多连续复用 8 步、残差阈值 0.48。按[复测命令](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/trace/evidence/h3-ref2va-ascend-293/results/final-5s/README.md#L49-L66)确认客户端没有覆盖启动配置。

最终 A/B/B/A 等权进程均值见[完整 MP4 与 HBM 复算](industry.md#一次搜索到底改进了什么)。[覆盖样例](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/trace/evidence/h3-ref2va-ascend-293/results/final-5s/README.md#L18-L34)中一项音频频谱余弦 0.813411，接近 0.80 门槛。检查只覆盖规定的媒体指标。[另一个音频候选](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/trace/evidence/h3-ref2va-ascend-293/results/audio-owner-selection.json#L1-L14)质量通过却慢 1.23%，已撤回。原始音视频、权重和宿主日志未随复算包公开。

</details>

<details>
<summary>CPU · 运行 InferRSI 四轮确定性搜索，核对 H0、预算与从未触发的留出评测</summary>

### 复跑没有改进的搜索

**把检索搜索跑一遍。** 在 [InferRSI 固定提交](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/README.md#L18-L44)的干净检出目录，准备独立环境。本例用 Python 3.12.16、PyYAML 6.0.3、pytest 8.4.2，直接读仓库的公开语料。按[示例搜索空间](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/docs/guides/indexer-evolution.md#L126-L155)创建新文件 `space.json`，先冻结[开发与留出集](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/docs/guides/indexer-evolution.md#L161-L172)。[八条开发查询与四条留出查询](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/tests/fixtures/indexer/README.md#L1-L12)都只标了部分正例。

```sh
python3 -m pip install PyYAML==6.0.3 pytest==8.4.2
PYTHONPATH=src python3 -m pytest -o addopts= -q \
  tests/benchmark/test_evaluation_compare.py tests/benchmark/test_indexer_evolution_rules.py
cat > space.json <<'JSON'
{
  "version": 1,
  "bounds": {
    "title": [4.0, 6.0, 0.5],
    "summary": [3.0, 5.0, 0.5],
    "tags": [3.0, 5.0, 0.5],
    "findings": [3.0, 5.0, 0.5],
    "applicability": [1.0, 4.0, 0.5]
  }
}
JSON
PYTHONPATH=src python3 -B -m inferrsi benchmarks indexer-evolve \
  --mode deterministic --dev-queries tests/fixtures/indexer/development.json \
  --heldout-queries tests/fixtures/indexer/heldout.json \
  --space-file space.json --baseline default --max-rounds 4 \
  --budget-units 10 --call-reservation-units 1 \
  --skill-root src/inferrsi/knowledge/data/skill_library --output evo-det-run
```

**CPU 复核。** 配对判分 84 项、[选择与留出规则](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/tests/benchmark/test_indexer_evolution_rules.py#L167-L201) 6 项通过。[确定性搜索](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/docs/guides/indexer-evolution.md#L292-L313)无外部模型调用。核对 `evo-det-run/plan.json` 的数据和语料摘要，再读 `state.json` 的 `rounds` 和 `budget`。四轮依次仅改 `applicability` 到 2.5、1.5，或仅改 `findings` 到 4.5、3.5。每轮 Hit@1 均为 6/8，其他三项比较指标也无变化。合计用 4/10 个预算单位，四次 `development_no_change`，状态 `completed_h0_retained`，`budget.reruns` 和 `budget.holdout_evaluations` 都为 0。

[开发集未过](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/src/inferrsi/benchmark/indexer_evolution.py#L352-L383)就会留下基线 H0。只有候选复跑一致并冻结后，才[核对留出集和语料](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/src/inferrsi/apps/workflows/indexer_evolution.py#L750-L775)并尝试一次[留出判定](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/src/inferrsi/benchmark/indexer_evolution.py#L505-L530)。按默认规则，整体改善但有单例回退仍保留 H0。若没有候选，不应补一轮留出结果。复验另开输出目录。

**再看真实引擎任务。** 完整安装后先运行 `inferrsi benchmarks list`，在 vLLM-Omni 检出目录用 `inferrsi doctor --repo . --repo-type vllm_omni --backend cpu` 核对环境。进入设备评测前看 `inferrsi benchmarks compare --help`。[知识开关实验](https://github.com/InferMatrixLab/InferRSI/blob/781846b5d5054d7098c5eb3eadd4037619e55d67/docs/benchmarks/benchmark-comparison.md#L1-L26)每次重复在两个默认任务上共做四次独立优化。`--focus indexer` 比两套冻结排序策略，两侧都开知识库。用声明了 `knowledge_delivery` 的 `qwen21-denoise-npu`，同版 `moe-forward-npu` 和 `qwen3-tts-npu` 在准备阶段会拒绝该模式。离线检索分数、知识交付、服务提升和搜索器自改进需要各自的对照。

</details>

### 服务进程实际执行了候选吗

**让候选确实执行一次。** IntelliStream 的 EPLB 实验里父进程已安装补丁，`spawn` 的子进程却还用旧规划器。触发一次专家放置变化，按 PID 找 `runtime_effective`。再关补丁，或保持放置不变。主进程是否阻塞决定了后台规划耗时能否影响[前台延迟](../topics/moe-sparse-execution/platform.md#组织资源--公开-mod)。

<details>
<summary>IntelliStream EPLB · 宿主版本、子进程安装、激活开关、证据与回退</summary>

**IntelliStream EPLB。** [宿主记录](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L12-L40)是 vLLM-HUST `0.28.1.post1.dev143`、Ascend-HUST `0.25.1rc2.dev125`，Qwen3.5-35B-A3B、TP2 + EP、两张 910B2。第一次只改父进程，[spawn 拉起的子进程](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L42-L55)仍用旧规划器。修复后的 [`_child_entry`](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L164-L177)先安装补丁，再进宿主 `worker_process`。宿主源码标志不匹配会拒绝安装。

1. 在插件仓库运行 `python3 -m pytest -q tests/test_activation.py tests/test_child_bootstrap.py tests/test_guards.py`。**CPU 复核**这 11 项通过，覆盖[入口可序列化及开关](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/tests/test_child_bootstrap.py#L18-L67)，不包含依赖 torch 的随机放置等价性测试。
2. 对应宿主先启用动态 EPLB（`DYNAMIC_EPLB=true`，`additional_config.eplb_config.dynamic_eplb=true`）。按[插件说明](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L73-L85)置 `VLLM_HUST_EPLB_CONTROL_PLANE_ENABLE=1` 和 `VLLM_HUST_EPLB_CONTROL_PLANE_EVIDENCE=1`。冷启后让一层专家放置改变。对齐每个 EPLB 子进程 PID 的 [`runtime_effective` 首次事件](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L45-L59)，再看逐层耗时。只有父进程打印 `installed` 不够。
3. 分别以 `VLLM_HUST_EPLB_CONTROL_PLANE_KILL_SWITCH=1` 和[放置不变](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L108-L153)作负对照。核对发送与接收计划，包括键顺序。规划器在后台，只有超过热度采集后的允许间隔、主进程真阻塞在 `block_update_q.get()`，才可能影响前台延迟。项目未给等负载开关的端到端收益。

</details>

### 热更新后怎样恢复服务

**重启、热改、撤回分别跑。** RSInfer 在代码切换期间可能拒绝新请求，撤回也要重建缓存。Dynamo Retune 的模拟按达标输出 token 选优，线上报告按[每 GPU 秒的达标请求数](../topics/benchmarking-analysis/industry.md#industry-practice--engineering-developments)。保留相同负载的旧配置，计入排空、失败灰度与恢复开销。

<details>
<summary>RSInfer 与 Dynamo · 有限状态反例、容量回执、建议模式和两小时配对回放</summary>

[RSInfer 热更新规则](https://github.com/open-agent-infra/RSInfer/blob/b5016a046f2c729582c828cd7b02e8106e4c1e42/doc/specs/empty-apply.md#L17-L47)只让标成 `live` 的配置在忙时直接改。提交代码默认遇忙拒绝，`--wait-empty` 等待排空并向新请求回 503 与 `Retry-After`，`--force` 中止已有请求，不能当无损更新。固定两个 rank，延后一个新容量回执，再注入旧回执。[提交和撤回](https://github.com/open-agent-infra/RSInfer/blob/b5016a046f2c729582c828cd7b02e8106e4c1e42/engine/core/sched/drain.py#L48-L91)都清掉前缀记录，提交还清空旧容量。先检查[新身份的容量是否收齐](https://github.com/open-agent-infra/RSInfer/blob/b5016a046f2c729582c828cd7b02e8106e4c1e42/tests/framework/formal/test_recovery.py#L122-L150)，再比较新进程、热改及撤回后相同输入的输出与时间。中止、重试和缓存重建均计入服务成本。

**CPU 复核。** 在上述提交根目录，Python 3.12、pytest 8.4.2、pytest-timeout 2.4.0、msgspec 0.23.0、pyzmq 27.3.0。本次用 JDK 21，项目[完整说明](https://github.com/open-agent-infra/RSInfer/blob/b5016a046f2c729582c828cd7b02e8106e4c1e42/tests/framework/formal/README.md#L24-L36)使用 JDK 17。这里只跑三组协议模型和恢复测试。先用[运行器](https://github.com/open-agent-infra/RSInfer/blob/b5016a046f2c729582c828cd7b02e8106e4c1e42/tests/framework/formal/run.py#L439-L456)生成轨迹，首次下载并校验 TLC 1.7.4，也可用 `--jar` 指向已校验的本地文件。直接运行后一行会缺少 [`.runs` 中的轨迹](https://github.com/open-agent-infra/RSInfer/blob/b5016a046f2c729582c828cd7b02e8106e4c1e42/tests/framework/formal/replay.py#L17-L32)。

```sh
export OMP_NUM_THREADS=1
python3 tests/framework/formal/run.py --bootstrap --jobs 2 \
  --module CapacityGate --module Rebase --module Recovery
python3 -m pytest -o addopts= -q tests/framework/formal/test_recovery.py
```

本次 3 个正常配置通过，34 个变体或见证产生预期反例，51 项 Python 回放与恢复测试通过。这里的反例用来检查错误假设能否被发现。有限状态验证不能给出真实请求的中断比例。

**在线调参的对照。** NVIDIA Dynamo [实验性 Retune](https://github.com/ai-dynamo/dynamo/blob/4724d457fb7379368c524a330ee8fadb3971981f/docs/fern/pages/kubernetes/auto-deployment/planner-live-retune.md#L12-L29)先用 `advisory: true`。查 [`dynamo_planner_retune_ready` 及 Lease 决策历史](https://github.com/ai-dynamo/dynamo/blob/4724d457fb7379368c524a330ee8fadb3971981f/docs/fern/pages/kubernetes/auto-deployment/planner-live-retune.md#L433-L450)。切回建议模式后，确认 `router_converged=1` 且 `rollback_pending=0` 才算路由配置恢复。模拟按[每 GPU 秒同时满足 TTFT 和 ITL 目标的输出 token 数](https://github.com/ai-dynamo/dynamo/blob/4724d457fb7379368c524a330ee8fadb3971981f/docs/fern/pages/blog/2026/planner-retune.mdx#L110-L117)选优，实机报告用每 GPU 秒的达标请求数。[项目单次配对](https://github.com/ai-dynamo/dynamo/blob/4724d457fb7379368c524a330ee8fadb3971981f/docs/fern/pages/blog/2026/planner-retune.mdx#L255-L298)为 Qwen3-32B、vLLM 0.33、每臂 4×H200，AIPerf 回放两小时 Mooncake 会话，0.4 倍速，去掉超过 40,960 token 的 5%。首小时同配置，回放 108 种设置，第二小时第 7 分钟将 `prefill_load_scale` 从 1 改为 16。切换后每 GPU 达标请求速率高 13.1%，达标率 51% → 58%。[下一窗口仍做模拟](https://github.com/ai-dynamo/dynamo/blob/4724d457fb7379368c524a330ee8fadb3971981f/docs/fern/pages/blog/2026/planner-retune.mdx#L337-L346)，没有根据实机回归自动撤销的机制，复验时要保留切回旧配置的对照。

</details>

<details>
<summary>英文实验记录 · 候选进程、递归搜索与在线适应</summary>

**Which process ran the candidate?** In [IntelliStream’s EPLB trial](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L42-L55), a patched parent could still spawn workers using the original planner. With evidence logging enabled, the [first-use event](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L45-L59) fires once per process and [unchanged placements bypass it](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L108-L153). Start fresh workers, force one placement change and match `runtime_effective` to each planner PID. Repeat with the patch disabled and with placement unchanged. Compare ordered transfer plans before measuring [foreground wait and request latency](../topics/moe-sparse-execution/platform.md#组织资源--公开-mod).

**How to test recursion in serving.** Version the engine, search history and harness separately. Give the original and revised harnesses the same new failures and budget for one more revision. Freeze both descendants and score each **against its own parent** on a second unseen engine suite, with clean archives and an independent judge.

**What would establish transfer?** On held-out targets, cross inherited engine patch **on/off** with experiment memory **on/off**. Reset to the same compatible base. Exclude aliases of the target from retrieval and add unrelated histories of equal length as a control. Fix the proposer, judge, hardware, traffic and stopping rule, then compare with conventional tuning. Report time to the first valid result, final serving metric and failed trials across seeds. Charge human review, wall time, GPU-hours and model tokens. A gain confined to the patch arm supports artifact reuse. The memory-only arm tests whether experience improves search.

**Which search runs form a pair?** In [InferRSI's constructed test](https://github.com/InferMatrixLab/InferRSI/blob/d61c89f1e9073d8d648f31ee7b92caec4b473738/tests/benchmark/test_evaluation_compare.py#L21-L58), the old runs carry keys `z, x, y` and the new runs `x, y, z`. Matching by key reverses the conclusion drawn from independent medians. Freeze the workload, seed and device pairing before either search starts. Shuffle result delivery and check that the score stays fixed. Preserve failed rounds in the ledger and report how many planned pairs survived. See the [worked comparison](../topics/benchmarking-analysis/industry.md#昇腾算子评测与整引擎验收).

**Which clock decides whether a request met its target?** Freeze a held-out [SWE session plan](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_plan.py#L61-L92) and replay it against the baseline and the selected server. Fix the planned arrivals of new sessions. Start each synthetic wait when the preceding response finishes. [Score first output from both planned send and dispatch](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_runner.py#L149-L179). For example, if dispatch slips by 40 ms and the first token takes another 40 ms, the same request meets a 70 ms target from dispatch and misses it from planned arrival (80 ms). Count [missed requests and sessions still incomplete after draining](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_runner.py#L220-L246) separately. The runner withholds throughput if any due request was missed. Compare the two SLO pass counts on identical request IDs before crediting a [goodput gain](../topics/benchmarking-analysis/platform.md#固定平台实验). Test task correctness independently.

**Organization practice · [SwarmEvolve](https://vllm-hust.sage.org.ai/plugins.html#swarmevolve) ([experiment cases](https://vllm-hust.sage.org.ai/bonus.html#swarmevolve)).** G4 explores edits in parallel hidden states and combines branches into code. An isolated evaluator scores programs for the next round’s parent pool. In the [R11 search experiment](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/swarmevolve-r11-20261210/README.md#L14-L29) (Qwen3.5-35B-A3B BF16, 2×910B2, one hour per arm after warm-up), G4’s best archived program outscored direct writing in 12 of [15 paired runs](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/swarmevolve-r11-20261210/scores.csv#L1-L16) across three tasks. Both arms retained the initial program. All three ties were repeats of Convex-14 seed 47. On MMLU-Pro Quick 200, G4 answered 120 correctly versus 148 for direct answers. To test recursion, give successive optimizers the same budget to improve their own search policy. Evaluate the resulting policies on unseen tasks with empty program archives and a fixed scorer.

**Test adaptation.** Shift to long prompts and back. At equal GPU-hours compare frozen settings, periodic replay and a controller that checks each switch against a live holdout. Include search, drain, failed canaries and rollback. Report both [goodput measures](../topics/benchmarking-analysis/industry.md#industry-practice--engineering-developments) over the full run and time to recover after a bad switch.

</details>

## 在固定版本追踪 canvas

### 从哪次 forward 拿到答案

**普通生成与只读各走一遍。** 固定版的 DiffusionGemma 在同一块位置反复去噪。每次记请求、块号、有效宽度、去噪步、注意力相位和发出的 ID 数。到达上限时，普通生成要再跑一次因果提交，只读直接结束。自回归目标验证草稿和视频 latent 更新采用各自的完成条件。

<details>
<summary>固定版 Core · 调度器选择、请求宽度、受限读取、提交与两种平均步数</summary>

先分开三种计数。离散扩散语言模型可在同一块待填位置（canvas）上多次去噪。自回归模型的扩散草稿仍由目标模型验收。视频 DiT 的一步通常更新连续潜变量，最终还需解码和播放。只有第一种适用下表。

| 观测点 | 固定版 Core 的判据 |
|---|---|
| 选调度器 | [HF 配置中的 `canvas_length`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/model.py#L1944-L1947) 标识模型。传 `--diffusion-config` 后，若未指定自定义调度器，在[平台钩子确定异步配置后](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L1993-L2005)选 `DiffusionScheduler` 或 `DiffusionAsyncScheduler`。确认日志中的实际类。 |
| 选宽度和模板 | [`DiffusionSampler.add_request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L1204-L1251)处理单请求上限、宽度、种子、固定位置和受限词表。种子长度必须等于有效宽度，受限读取缺 `logprob_token_ids` 或 TP > 1 会报错。异步调度按[请求宽度截掉填充](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/diffusion_scheduler.py#L37-L59)，[不预留 AR 额外 token](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L150-L159)。 |
| 去噪与提交 | 多个 prefill 分块都用因果注意力。去噪双向可见，达到收敛条件或步数上限，普通生成在下一次[因果提交](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L1091-L1104)时输出。[固定版发射条件](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L573-L584)允许 [`diffusion_read_only`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/README.md#L3-L14) 在最后一次去噪直接给出 argmax，跳过提交 forward。[Core 0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/model_executor/models/diffusion_gemma_sampler.py#L606-L621)保留这一区别。 |
| 归并指标 | [调度器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2110-L2135)在无返回 ID 的去噪轮也可计数。[日志项 `Mean denoising steps per canvas`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L139-L168)实际用评估过的位置数除以提交 token 数，分母为零返回 NaN。单独数去噪、提交 forward、已交付 token 和完成的 canvas。 |

**CPU 复核。** 单独执行固定版[日志函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L139-L174)。假设同一窗口内宽 8 的块跑两次、宽 4 的块跑一次，全部提交。日志给出 `(8×2+4)/12 ≈ 1.67`，每块平权均值是 `(2+1)/2 = 1.5`。如果要比较调度，按请求和块编号追踪至完成，再按宽度分层。不能把窗口末尾尚未提交的工作删掉。

**占位何时阻止再发一步？** 固定版[异步调度器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/diffusion_scheduler.py#L20-L67)的 `_read_in_flight` 要求只读并显式给出非零 `diffusion_max_steps`，当 `num_output_placeholders ≥ 步数 × 有效宽度` 时跳过本次调度，保留更长的流水等待。CPU 取宽 16、一步和占位数 0、15、16、32，判定依次为假、假、真、真。普通生成或未传步数时还要查[通用长度与可调度步检查](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L664-L684)。逐步记录 `current_step`、`next_decode_eligible_step`、占位数、实际 forward 阶段、发出 ID 和交付 ID。

**提交数可能大于交付数。** 固定版先[按本步草稿位置和返回 ID 计数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2110-L2169)，再按[请求停止条件截尾](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2493-L2510)。用合成调度输出，假定宽 16、无额外采样、无提前 EOS、`max_tokens=2`。单步发 16 个 ID，统计比值为 16/16。若前面另有一次同宽且不发 ID 的 forward，比值为 32/16。两例最终都只交付 2 个 ID。这个反例只核统计顺序，真实请求还要查该步的有效宽度与实际返回量。

</details>

<details>
<summary>CPU · 用合成张量运行 Core 0.36.0 的 PyTorch 参考函数</summary>

### 逐步检查发出的 ID

在[Core 0.36.0 源码](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/model_executor/models/diffusion_gemma_sampler.py#L509-L622)根目录运行，使用 Python 3.12、PyTorch 2.10.0+cpu。用 AST 取出 [模型在非 CUDA 路径调用](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/model_executor/models/diffusion_gemma.py#L1752-L1803)的参考函数，跳过 Triton 等依赖。进入实验时假定 prefill 已结束。设宽度 4，有效位置 3，历史容量 3，最多去噪 2 步。置信度条件不满足，强制走步数上限。小张量只用于测试函数。

```python
import ast
from pathlib import Path
import torch

p = Path("vllm/model_executor/models/diffusion_gemma_sampler.py")
fn = next(n for n in ast.parse(p.read_text()).body
          if getattr(n, "name", "") == "sample_step_reference")
env = {"torch": torch}
exec(compile(ast.Module(body=[fn], type_ignores=[]), str(p), "exec"), env)

def zeros(*shape):
    return torch.zeros(shape, dtype=torch.long)

for read in (False, True):
    state = dict(decode_slots=zeros(1), decode_idx=zeros(1), valid_canvas_len=torch.tensor([3]),
                 canvas=zeros(1,4), argmax_canvas=zeros(1,4), history=zeros(1,3,4),
                 pin_mask=zeros(1,4).bool(), seed_canvas=zeros(1,4), step=zeros(1),
                 is_encoder_phase=zeros(1).bool(), confident=zeros(1).bool(),
                 history_len=zeros(1), max_steps=torch.tensor([2]), read_only=torch.tensor([read]),
                 sampled=zeros(1,4), num_sampled=zeros(1))
    for t in (11, 21, 91):
        ids = torch.tensor([[t, t+1, t+2, 0]])
        env[fn.name](new_tokens=ids, argmax_tokens=ids, token_entropy=torch.ones(1,4),
                     random_tokens=zeros(1,4), confidence_threshold=.1, entropy_bound=4., **state)
        n = state["num_sampled"].item()
        print(read, t, state["is_encoder_phase"].item(), n, state["sampled"][0,:n].tolist())
        if n:
            break
```

**CPU 复核。** 输出列为只读开关、模拟输入首 ID、下一步因果标志、发出数量与有效 ID。普通组数量是 `0 → 0 → 3`。第三次虽然传入 91 开头的一组数，实际发出第二次的 `[21, 22, 23]`。只读组 `0 → 3` 直接发出同样结果。只检验状态与发射，不含模型前向、引擎截断和网络交付。

</details>

### 先检查模型与硬件是否匹配

**按版本决定能跑到哪一步。** 910B2 固定版只确认 V2 状态解析入口。0.35 候选版和主线的 DiffusionGemma 路径要求 950DT，910B2 切 eager 也不能绕开。先验 CPU 上的阶段掩码，再到支持的设备核对实际算子和图档位。

<details>
<summary>Ascend 支持边界 · 固定版、0.35 两个候选版、主线启动拒绝及 950DT 原 PR</summary>

- **910B2 固定版。** [Ascend V2 解析器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_states/__init__.py#L54-L61)优先用模型提供的 [`DiffusionGemmaModelState`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L172-L174)。这里只能确认类的来源，未验证在 910B2 上完成装载、混合注意力、图回放或生成。不要把后面的设备命令当成这个组合的成功记录。
- **0.35 候选版。** [rc1 对应 Core 0.35.0](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/community/versioning_policy.md#L20-L28)。[rc1](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/worker/v2/model_states/__init__.py#L55-L68) 与 [rc2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/v2/model_states/__init__.py#L55-L68) 的 V2 解析器都在通用模型钩子之前检查架构和设备，失败提示要求 950DT。`is_950()` 实际只比较 [A5](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/device/device_config.py#L60-L62)，[名称映射](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/device/hardware.py#L53-L61)不能单独证明 950PR 已通过 950DT 的验证。910B2 不满足条件，切 eager 不能绕开。
- **主线。** 从[早先的启动检查](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/models/config.py#L256-L272)追到 [`check_and_update_config`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/platform.py#L696-L706) → [`validate_model_constraints`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/models/config.py#L316-L321) → [模型校验](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/models/config.py#L270-L286)。PCP > 1、细粒度 LM head TP > 1 或设备不匹配会在 worker 启动前报错。确认该分支后再追 worker。
- **950DT 看图内的两条注意力。** [rc1](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/attention/attention_v1.py#L1418-L1435) 与 [rc2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/attention/attention_v1.py#L1418-L1435) 在 `diffusion_causal` 是张量时，对同一份已写入的 KV 各调用一次因果和双向 FIA，再按 token 选输出。记录真实查询行数、捕获桶、相位掩码、两次 FIA 耗时和选取开销。[原 PR #22665](https://github.com/vllm-project/vllm-ascend/pull/22665) 的 950DT、BF16、TP1、Core `c410543` 验证中，三并发的 FULL 记录有六次 192 个真实 token 对 256 个捕获行的回放。另一轮 `top_k=1` 的三种执行模式 token ID 相同，但返回的所选对数概率全为 0，不能证明未截断分布一致。先看[相位、补齐和窗口边界测试](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/ut/attention/test_diffusion_gemma_cpu.py#L36-L170)，再检查实际设备 trace。

</details>

<details>
<summary>CPU · 五个 Ascend 用例核对同址翻转、偏移、块表和滑窗边界</summary>

### 复查图回放的掩码

在 [Ascend 主线快照](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_diffusion_gemma_cpu.py#L15-L76)根目录，用只包含下列三个文件的副本避开整仓 pytest 初始化。需 Python 3.12、PyTorch 2.10.0+cpu、NumPy 2.3.5 与 pytest。

```sh
(
  set -e
  tmp=$(mktemp -d)
  git archive 51133d998eea2dbfb16d14cadbcc75c7df652dd5 \
    vllm_ascend/worker/v2/model_states/diffusion_gemma.py \
    vllm_ascend/attention/attention_v1.py \
    tests/ut/attention/test_diffusion_gemma_cpu.py | tar -x -C "$tmp"
  cd "$tmp"
  python3 -m pytest -q tests/ut/attention/test_diffusion_gemma_cpu.py
)
```

**CPU 复核。** 同提交三份原文件共 5 项通过。两条请求长度 2、3，`idx_mapping=[1,0]`。[阶段掩码](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_states/diffusion_gemma.py#L40-L52)从 `11000` 变为 `00111`，地址不变。[补齐测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_diffusion_gemma_cpu.py#L88-L152)还覆盖没有空请求行的情况，7 行补到 8 行时，给 FIA 增加长度 1 的 KV 行和空块表行，保留原偏移与真实行数。[窗口 1024](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_diffusion_gemma_cpu.py#L155-L170)的左界参数是 1023。测试用替身构造元数据，没有执行 NPU 图或融合算子。

</details>

### 一条结构化读取的最小路径

在已支持的环境先跑示例代理，再对照[同名原生接口](#一份文档中的多个判断能否重排)。保留同一模板、种子和步数，变更只读或词表约束时一次只动一项。

<details>
<summary>固定版命令 · 启动 8000 引擎、8011 代理，核对请求参数与标签质量</summary>

在**已支持该模型的环境**按[固定版示例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/README.md#L16-L45)准备 `google/diffusiongemma-26B-A4B-it` 和对应 tokenizer。先用示例代理观察种子和约束，再按下一节检查同名原生路由。以下演示两个仅监听本机、无鉴权的独立测试进程。先检查[代理的 `API_KEY`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/structured_server.py#L100-L102)，已启用鉴权时按实际认证要求发请求。两个进程分别运行，`DG` 是同一份本地快照路径。显式对齐服务名、端口和宽度，[代理默认上游端口是 8010、模型名是 dgemma](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/structured_server.py#L1496-L1516)。固定版 GPU 示例会按支持情况选 FlashAttention 4 或 Triton，强制 FlashInfer 会被拒绝，不能据此推断 NPU 后端。

```sh
vllm serve "$DG" --served-model-name dgemma --host 127.0.0.1 --port 8000 \
  --tensor-parallel-size 1 --diffusion-config '{"canvas_length":64}' \
  --max-logprobs 32 --enable-prefix-caching
```

```sh
python3 examples/features/structured_diffusion/structured_server.py \
  --host 127.0.0.1 --port 8011 --upstream http://127.0.0.1:8000 \
  --tokenizer "$DG" --model dgemma --canvas 64
```

```sh
curl -fsS http://127.0.0.1:8011/v1/systemone -H 'Content-Type: application/json' \
  -d '{"model":"jev-latest","samples":1,"steps":1,"seed":42,"state":{"ticket":"线上支付全部失败"},"questions":{"urgent":{"type":"noul","instructions":"是否需要立即处理？"}}}'
```

**先锁住读取次数。** [代理参数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/structured_server.py#L216-L250)中的 `steps` 控制一次读取的去噪上限，[`seed`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/structured_server.py#L1321-L1330) 用于构造初始 canvas。代理的[自动采样](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/structured_server.py#L943-L981)可能在第一次的熵超过阈值时追加读取。CPU 用模拟读取验证，返回集合仅含两个标签，概率为 0.99/0.01 和 0.97/0.03 时默认分别读 1 次和 4 次，上例 `samples=1` 都只读 1 次。按[返回字段](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/structured_server.py#L1035-L1049)核对 `diagnostics.samples.n` 与 `diagnostics.timing.reads`，关联上游请求 ID 和实际 seed canvas。

从 [`one_read`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/structured_server.py#L536-L575) 记录实际发给上游的 `vllm_xargs` 和标签 ID，按[宽度取整与固定位置](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/structured_server.py#L396-L427)核对。**CPU 复核**单独执行该函数组，默认 16 对齐，模板长度从 15 改到 16 时有效宽度从 16 变成 32，因为还需结束标记。多步读取要固定所有非答案位置。代理把 `diffusion_read_only` 固定为真。做只读对照时，取代理发给上游的请求，两侧都去掉 `diffusion_constrained`，保留同一模板、种子、步数和输出上限。只切 `diffusion_read_only`，比较同一首块的 token 和 forward 数。

再单独试代理的 `--no-constrained`。默认限制到标签集合，关闭后按完整词表计算，不能直接比较两者的[标签总概率质量](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/structured_server.py#L578-L594)。固定同一模板、噪声种子和步数，保存标签概率、实际有效槽位、前向时间和完整判定。标签分成多 token 时先改模板，不能只取首 token 充当完整答案。

**从开关追到乘法。** 先查[本步槽位选择](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L1039-L1047)，需有草稿 token 和请求映射。检查当步所有 `num_logits > 0` 槽的[标签 ID 元组](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L809-L821)。仅当元组相同且顺序一致，`step_allowed` 才能缩小[输出投影](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L323-L338)。CPU 隔离调用 `batch_allowed`，两个槽同为 `(17,29)` 时返回这两列。一个改为 `(29,17)`、不同标签或无约束时都返回 `None`。此时走[全词表投影和逐行掩码](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L1436-L1458)。在同一批次记录实际 logits 列数、标签顺序及约束覆盖率，避免把混批回退算成小词表核的耗时。

</details>

### 910B2 上已经有哪种扩散实测

**vLLM-HUST 的 U2 文本试验。** R11 单卡 910B2，开启稀疏注意力后，14K 四块双针首字从 646.01 降到 547.13 ms，但只恢复 **1/2** 个事实。多块合计 6/6 → 5/6，整组耗时反而升高。双针须全对时拒绝该配置。先[复算结果](#复算三份公开实验记录)，再按桶核查实际命中。

<details>
<summary>U2 原宿主 · 二进制接口、worker 开关、实际分派、单针与多块质量退化</summary>

[vLLM-HUST 的 InternLumina-U2 原报告](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/u2-ops-internlumina-910b2-20261217/README.md#L9-L23)用 R11、CANN 9.1.0、Core `0.28.1.post1.dev89`、插件 `0.25.1rc2.dev140`、InternLumina `0.2.0`、U2 Ops `0.1.0`。单卡 910B2、TP1、同时一条文本序列、贪心，块长 32、步数 32。公开证据为二进制包接口和脱敏数据。12 月 31 日的 [Lumina 预览版登记](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/public-reproduction-v1/records.json#L6528-L6546)已是 Lumina `0.1.0.dev3`、U2 `0.5.0`，不能沿用这组性能。

1. 如已有对应运行环境，先用 `vllm-hust-u2-ops-check` 确认版本。默认关闭，需 `HUST_U2_OPS_ENABLE=1` 和 `--worker-cls hust_u2_ops.worker.U2OpsWorker`。按[在线 SSE 对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/u2-ops-internlumina-910b2-20261217/README.md#L77-L103)设 `--max-num-seqs 1 --max-model-len 16384`，两臂同用 W8A8、Ascend C、置信度阈值 0.95，`HUST_U2_OPS_KV_BUCKETS=4096,8192,16384`。只切 `HUST_U2_OPS_SPARSE_ATTN=0/1`，`keep_blocks=24`、`min_seq_len=8192`。非贪心或越界回退 eager，多卡及图像不在该验证内。
2. 每题重复两轮。[worker 记录](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/u2-ops-internlumina-910b2-20261217/evidence/serve_long_context_paired.json#L45-L106)两臂各 40 次块事件、0 回退。稀疏侧 4K 桶 0/11、8K 桶 11/11、16K 桶 18/18 实际选稀疏。先核对桶命中，再解释速度。
3. [单针两侧都通过 12/12](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/u2-ops-internlumina-910b2-20261217/evidence/serve_long_context_paired.json#L9-L44)，但三个多块用例合计命中从 6/6 降到 5/6，总耗时 1.6132 → 1.6773 s。[14K 四块双针](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/u2-ops-internlumina-910b2-20261217/evidence/serve_long_context_paired.json#L292-L303)的 TTFT 从 646.01 降到 547.13 ms，整题从 864.38 降到 793.55 ms，事实恢复却从 2/2 变成 1/2。逐题保存完整答案正确性与首块时延，要求双针全对时该配置不通过。

</details>

<details>
<summary>英文实验记录 · canvas 提交与固定版设备边界</summary>

**When can a canvas be emitted?** In [vLLM 0.32.0](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L573-L584), DiffusionGemma normally emits on a [causal commit](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L1091-L1104) after the denoiser converges or hits its step cap. A [read-only request](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/examples/features/structured_diffusion/README.md#L3-L14) emits on that last denoising step and skips the commit forward. [v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/model_executor/models/diffusion_gemma_sampler.py#L606-L621) retains the distinction. Count denoising passes, commit forwards and delivered tokens separately.

**How does canvas width affect the mean?** In read-only mode, vLLM 0.32.0 [uses each request’s canvas width](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/diffusion_scheduler.py#L37-L59) and [reserves no AR bonus](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L150-L159). Its [scheduler](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2110-L2135) counts an uncommitted pass even when it returns no IDs. The [diffusion logger](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/spec_decode/metrics.py#L139-L168) divides evaluated canvas positions by committed tokens for `Mean denoising steps per canvas`. Suppose an eight-position canvas takes two passes and a four-position canvas takes one, both fully emitted in the same window. The log gives 20/12 ≈ 1.67, while the mean over two canvases is 3/2 = 1.5. To weight each completed canvas equally, record its pass count and group results by width.

The [vLLM-Ascend 0.32.0rc1 V2 resolver](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_states/__init__.py#L54-L61) returns [DiffusionGemma’s own state](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/diffusion_gemma.py#L172-L174). Execution on 910B2 remains unverified for this pair. [Ascend 0.35.0rc1](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/worker/v2/model_states/__init__.py#L55-L68) requires 950DT for this model and [pairs with vLLM 0.35.0](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/community/versioning_policy.md#L20-L28). Its adapter [runs causal and bidirectional attention](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/attention/attention_v1.py#L1418-L1435) over the same KV and selects the result per token. [Main](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/models/config.py#L256-L272) checks the device before worker startup. Both later paths reject 910B2 without an eager fallback. The [authors’ 950DT trace](https://github.com/vllm-project/vllm-ascend/pull/22665) distinguishes 192 real tokens from 256 captured query rows.

**What has run on 910B2?** [vLLM-HUST’s R11 U2OpsWorker](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/u2-ops-internlumina-910b2-20261217/README.md#L77-L103) serves greedy InternLumina-U2 text on one card with one active sequence and 32-token blocks. Non-greedy or out-of-range requests fall back to eager execution. With W8A8 and a fixed confidence threshold of 0.95, dense and sparse runs each passed [12/12 single-needle cases](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/u2-ops-internlumina-910b2-20261217/evidence/serve_long_context_paired.json#L9-L44). On the [14K four-block query](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/u2-ops-internlumina-910b2-20261217/evidence/serve_long_context_paired.json#L292-L303), the sparse run (`keep_blocks=24`) cut TTFT from 646 to 547 ms while fact recovery fell from 2/2 to 1/2. Check the complete answer alongside first-block latency.

</details>

## 对照重排与实时反馈

### 一份文档中的多个判断能否重排

**把同一文档逐题读一次，联合读一次，再把题序反转。** 固定版的原生请求没有 `joint`。换到 Core 0.36.0，[`/v1/systemone`](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/generate/structured_decisions/serving.py#L130-L155)按题目 ID 记 `joint.canvases` 和诊断，[`/v1/decisions`](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/openai/decisions/protocol.py#L185-L188)返回答案数组和用量。后者要在引擎侧记录实际组数。两者都逐题对齐，还要看整组能否按时完成。

上游 H200 压力集正确数从 165/176 升至 167/176，常规集却从 85/85 降至 84/85。先同序重复，再改变邻题，查[下游动作变化](../topics/benchmarking-analysis/papers/05-correctness.md#缓存改变后怎样验证决策保持一致)。

<details>
<summary>CPU · 四题只改次序，为什么引擎读取从四组变两组</summary>

### 换序会改变几次读取

在 [Core 0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/openai/decisions/strategies.py#L647-L665)源码根目录，用 Python 3.12 标准库运行。模拟两类题目的行前缀分别为 6 和 2 个 token，再各加标签位与换行。直接执行分组函数，未调用真实 tokenizer。

```python
import ast
from pathlib import Path
from types import SimpleNamespace as Obj

p = Path("vllm/entrypoints/openai/decisions/strategies.py")
cls = next(n for n in ast.parse(p.read_text()).body
           if isinstance(n, ast.ClassDef) and n.name == "DiffusionGemmaCanvasStrategy")
fn = next(n for n in cls.body if getattr(n, "name", "") == "_joint_chunks")
scope = {"Question": Obj}
exec(compile(ast.Module(body=[fn], type_ignores=[]), str(p), "exec"), scope)
lengths = {"L": 6, "S": 2}
mock = Obj(served=16, line_prefix={(k, t): [1]*n for k in range(1, 5)
                                   for t, n in lengths.items()})
for order in ("LLSS", "LSLS"):
    qs = [Obj(type=Obj(label_set=t)) for t in order]
    groups = scope["_joint_chunks"](mock, qs)
    print(order, [(start, len(chunk)) for start, chunk in groups])
```

**CPU 复核。** `LLSS` 返回四个单题组，`LSLS` 返回 `[(1, 2), (3, 2)]`，数字是起始题号与题数。宽 16 要留结束符和至少一个填充位。按顺序均分时，前两道长题的答案行就占 16 个位置，试分成 2 或 3 组都放不下。换序后每组只占 12 个位置。真实题序是否改变组数取决于分词。固定各题长度仍需测联合可见性对答案的影响。

</details>

<details>
<summary>原生接口 · 8000 与 8011、按块准入、H200 上的翻转与重排对照</summary>

**先分清两个同名入口。** 在上节的示例里，8011 是代理。固定版 8000 上还有[原生 `/v1/systemone`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/structured_decisions/api_router.py#L36-L56)。保留示例的 `state` 和 `questions`，端口改成 8000，模型改成 `dgemma`。去掉代理专用的 `samples`、`steps`、`seed`，按原生接口的采样参数核对行为。若接口禁用，排查[架构、生成任务和 logprobs 模式](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/structured_decisions/strategies.py#L817-L848)以及[初始化异常](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/structured_decisions/api_router.py#L74-L90)。DiffusionGemma 的原生实现把[题数换算成引擎请求数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/structured_decisions/strategies.py#L113-L115)，在[读取前检查准入](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/structured_decisions/serving.py#L93-L110)。每题宽 16、一步只读，要求提供的 canvas 至少为 16，有 pad 且结束标记是单 token。查返回的 [`label_mass` 与 `argmax_is_label`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/structured_decisions/protocol.py#L70-L86)。

**CPU 复核。** 单独执行[固定版的采样参数构造](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/structured_decisions/strategies.py#L358-L413)，用模拟词表、结束符和参数容器，同一组提示 ID 两次产生相同的 16 个起始 ID，`max_tokens=2`、步数 1。未执行模型。固定版[请求定义](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/structured_decisions/protocol.py#L24-L43)没有 `joint`，即便请求返回成功也不能据此判断多题合并。

**换到 [Core 0.36.0 原生接口](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/docs/models/structured_decisions_models.md#L171-L193)时，**直接向引擎 `/v1/systemone` 或 `/v1/decisions` 传 `joint: true`，先用两道单 token 标签题。DiffusionGemma 最多 64 题，关闭思考。按[原顺序均衡切成能放下的最少组](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/openai/decisions/strategies.py#L647-L665)，按块数检查引擎准入，[一步只读](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/openai/decisions/strategies.py#L771-L784)。`/v1/systemone` 可读取返回的 `joint.canvases`、问题 ID、有效宽度和槽号。`/v1/decisions` 使用 `input` 和问题列表，响应不含这个布局。单题仍独立读，不能凭传参判断成功合并。

[上游 #62437](https://github.com/vllm-project/vllm/pull/62437)在一张 H200、26B-A4B-it BF16、TP1、前缀缓存开启、最大上下文 32,768、画布 256 的 31 份上下文中比较逐题和联合读取。8–40 题的压力组，每个决策平均引擎请求数 19.6 → 1，延迟中位数 94 → 40 ms，正确 165/176 → 167/176。常规有标注题则是 85/85 → 84/85。全体 265 题有 9 题改变答案，其中 6 题来自同一字母计数案例。反序又有 3 题改变，原序重复没有改变。

选一题概率靠近行动阈值，先同序重复估算噪声，依次只换无关邻题、反转顺序、将目标题移过画布边界。加入同模型共享前缀但逐题读取的批处理对照。固定负载。若能在内部注入相同噪声，再做一次对照。默认按提示 ID 生成噪声，换序也可能改变它。记录校准误差、逐题翻转、下游动作变化以及每次到达是否在截止前拿到全部正确判断。超时或缺一题都不算成功。

</details>

### 一边说话一边等工具结果

**把释放资源和交付结果分开。** 转写暂停时，Core 仍可能保留 runner 行。Omni 双工则要等工具提交成功、结果进入模型，还要听到正确回答。让流 B 在 A 静默、结束和断线时分别到达，检查 B 何时获槽。另用同一合成答案测 A 被打断前后的播放。

<details>
<summary>协议与资源 · 固定版转写单槽实验、Omni 双工调用和取消</summary>

**固定版先做转写槽位实验。** 仅在验证过实时转写的模型和后端上运行。Ascend 固定版[已停止支持 Qwen3-ASR-1.7B](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/models/Qwen3-ASR-1.7B.md)。按 [Core 0.32 协议](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/serving/online_serving/speech_to_text.md#L169-L199)装好音频依赖，服务设 `--max-num-seqs 1`，连接 `/v1/realtime`。收到 `session.created` 后用 `session.update` 指定正确模型，发送非 final 的 `input_audio_buffer.commit` 启动生成，append 16 kHz 单声道 PCM16 的 base64 分片。[连接实现](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/speech_to_text/realtime/connection.py#L144-L177)未通过模型校验时拒绝 commit，final 只写入音频结束标记。

让流 A 在相同音频后分别暂停、发 final、断开，再让流 B 到达。可续请求在无待处理更新时进入 [`WAITING_FOR_STREAMING_REQ`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2480-L2491)，虽从[未完成数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2803-L2811)扣除，[仍占 runner 名额](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L920-L924)。断开时检查[引擎 abort](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/speech_to_text/realtime/connection.py#L285-L305)是否成功。分开计 B 的排队到准入和准入到首条 `transcription.delta`，同时核对 A 的最终文本与槽位释放。

**Omni 另有双工协议。** 在 [vLLM-Omni 0.36.0](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/docs/serving/realtime_duplex_api.md#L658-L709) 创建会话时固定工具列表。模型处于听取状态也可能完成调用。检查 `response.output_item.done` 中类型为 `function_call` 的条目及 `call_id`，校验名称和参数，由客户端执行，回传 `conversation.item.create` 的 `function_call_output`。MiniCPM-o 的结果随下一输入单元进入模型，还要记录首次采用结果的回答与播放时间。

[原生双工超时](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/docs/serving/realtime_duplex_api.md#L1265-L1290)默认关闭，建会话时可设正数 `tool_result_timeout_s`。服务用单调钟从调用暴露开始算。[入口检查后还需等待前序追加](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/vllm_omni/engine/duplex/session/control.py#L600-L624)，[分词后提交前再次检查](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/vllm_omni/engine/duplex/session/control.py#L657-L682)。前一次追加失败时，只有明确未应用且调用仍 pending 才重交同一结果，不能再执行一次工具。对照[截止边界](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/tests/engine/duplex/test_tool_call_ledger.py#L192-L212)和[等待期间换代](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/tests/engine/duplex/test_tool_call_ledger.py#L267-L310)。打断时按会话策略判定，默认取消，显式保留模式则[把未决调用移到新代次](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/vllm_omni/engine/duplex/session/tool_calls.py#L486-L504)。

</details>

<details>
<summary>CPU · 在第 4 秒进入，4.999 秒、5 秒或打断后提交同一回调</summary>

### 回调恰好赶上截止点

**CPU 复核。** 下例只需 Python、`regex` 和 Omni [调用记录](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/vllm_omni/engine/duplex/session/tool_calls.py#L371-L445)、[契约](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/vllm_omni/engine/duplex/contracts.py#L378-L398)、[定时接口](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/vllm_omni/engine/duplex/session/timers.py)三个原文件。在 vLLM-Omni 仓库用下列命令取出它们，在新建、未安装完整 Omni 的虚拟环境运行，避免加载模型包。只验证提交临界点和去重，没有 WebSocket、模型或真实定时器。

```sh
python3 -m venv .tool-env
. .tool-env/bin/activate
python -m pip install regex
work=$(mktemp -d)
git archive 5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4 \
  vllm_omni/engine/duplex/contracts.py \
  vllm_omni/engine/duplex/session/tool_calls.py \
  vllm_omni/engine/duplex/session/timers.py | tar -x -C "$work"
cd "$work"
```

```python
from vllm_omni.engine.duplex.session.tool_calls import (
    ToolCallLedger, ToolCallOrigin, ToolCallRejection
)

for end, interrupt in [(4.999, False), (5.0, False), (4.999, True)]:
    now, settled = 0.0, []
    ledger = ToolCallLedger(max_calls=2, clock=lambda: now, timeout_s=5,
                            on_settle=settled.append)
    ledger.register(ToolCallOrigin("c1", 0, 0, "r1", "i1"))
    now = 4.0
    ticket = ledger.begin_accept("c1")
    now = end
    if interrupt:
        ledger.invalidate_epoch(1)
    ok = ledger.commit_accept(ticket, epoch=int(interrupt))
    assert ok == (end < 5 and not interrupt)
    assert ledger.begin_accept("c1") is ToolCallRejection.NOT_PENDING
    assert len(settled) == 1
    print(ledger.record("c1").state.value)
    ledger.close()
```

本次依次得到 `accepted`、`timed_out`、`cancelled`。三次都在第 4 秒拿到准入凭证，最终提交时刻或代次不同。再提交同一 ID 都被拒绝，各只结算一次。集成测试另查[一个工具超时不应取消另一个](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/tests/engine/duplex/test_tool_call_settlements.py#L218-L285)和[等待工具时音频仍能进入](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/tests/engine/duplex/test_tool_result_recovery.py#L35-L68)。

</details>

<details>
<summary>上游短语音配方 · 910B2 与 950DT 的外部依赖、阶段部署和 PCM 核验</summary>

**910B2 和 950DT 的语音起点。** 两份[上游双工配方](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/docs/serving/realtime_duplex_api.md#L764-L801)只覆盖短音频问答。Linux aarch64，Python 3.12、PyTorch 2.13.0、torch_npu `2.13.0.post1+dev20261216`、带 [MiniCPM-o 5.5 补丁](https://github.com/vllm-project/vllm/pull/76852) 的 Core 0.36.0、支持 V2 混合状态的 Ascend 构建。语音还依赖外部 `minicpmo-utils[tts] 2.0.2` 的 NPU 移植，包括 StepAudio2、Flow、HiFT。仓库未提供该移植，原版解码器用 CUDA。缺少依赖就停在协议检查，不把文本通过当作语音成功。

| 原配方 | 部署差异 | 单会话验证边界 |
|---|---|---|
| [两张 64 GiB 的 910B2](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/recipes/OpenBMB/MiniCPM-o-5_5-910B2.md#L3-L39)，驱动 26.1.1.1，CANN 9.3.0.P036 | [三阶段](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/recipes/OpenBMB/MiniCPM-o-5_5-910B2.yaml)并行启动，BF16 Thinker TP2，Talker 和 Code2Wav 分别与卡 0、1 共置。`TAIL=2`。 | 项目中文首都问题返回北京和 3 块非空音频。 |
| [一张 950DT](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/recipes/OpenBMB/MiniCPM-o-5_5-950DT.md#L3-L39)，驱动 25.6.rc3，CANN 9.3.0.P253，可见约 80 GiB | [覆盖配置](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/recipes/OpenBMB/MiniCPM-o-5_5-950DT.yaml)依赖前一份 YAML，三阶段同卡、TP1。并行初始化超预算，改串行。`TAIL=0.5`。 | 尾静音 2 s 时可能在 final 前就回答，客户端再等一次。缩短后作者记录 4 块非空音频。 |

两份配方都关视频、Thinker 上下文 8,192、会话上限 2，使用 NPU Flow 回放、10 步 FP16 Flow、FP32 HiFT。按对应配方的 `vllm-omni serve` 及 [`realtime_duplex_demo.py`](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/docs/serving/realtime_duplex_api.md#L783-L801)启动，核对 `result.json` 的 `ok`、转写、`audio_bytes` 与 24 kHz 单声道 `output.wav`。分块数可能随输入变化，不能拿两次 smoke 做卡间速度排名，也未证明工具链或视频可用。

</details>

### 视频到包、解码和显示相差多久

用同一客户端时钟记录输入、首个匹配媒体包、解码和实际显示。跟踪 `started_event_ids → generation_chunk_index → output_chunk_index`，等首张反映动作的帧上屏才停表。改变播放回执的节奏，按全部输入算[动作时限](../topics/runtime-scheduling/papers/06-agent-3.md#端侧动作语音和持续变化输入如何改变调度)内可见比例，列出从未出现、被替换和已过期的输入。

<details>
<summary>CPU · 让视频 worker 正常前进或停在原步，检查何时退出和回收</summary>

### 块内推进与失败回收

在 [Omni 主线快照](https://github.com/vllm-project/vllm-omni/blob/369b2784b3e421c7b80cc353d418709aa7ad1637/vllm_omni/diffusion/worker/diffusion_model_runner.py#L1959-L2029)根目录用 Python 3.12 运行。取出 [`ChunkStepPlan`](https://github.com/vllm-project/vllm-omni/blob/369b2784b3e421c7b80cc353d418709aa7ad1637/vllm_omni/diffusion/distributed/member_batch.py#L38-L56) 和 [`advance_chunk`](https://github.com/vllm-project/vllm-omni/blob/369b2784b3e421c7b80cc353d418709aa7ad1637/vllm_omni/diffusion/worker/chunk_executor.py#L67-L148) 等函数。模拟单 rank、四步、第一步已执行，回收函数只记录 ID。

```python
import ast
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace as Obj

base = Path("vllm_omni/diffusion")
env = dict(dataclass=dataclass, DiffusionOutput=Obj, get_chunk_consensus_world_group=lambda: None)
for file, names in [
    ("distributed/member_batch.py", {"ChunkStepPlan"}),
    ("worker/chunk_executor.py", {"_chunk_step_pending", "sync_chunk_step_decision", "advance_chunk"}),
]:
    src = (base / file).read_text()
    nodes = [n for n in ast.parse(src).body if getattr(n, "name", "") in names]
    exec("from __future__ import annotations\n" + ast.unparse(ast.Module(body=nodes, type_ignores=[])), env)

for delta in (1, 0):
    steps, freed = [1], []
    state = Obj(chunk_index=0, chunk_num_steps=4, step_in_chunk=1)
    row = Obj(finished=False, result=None)
    output = Obj(get_request_output=lambda key: row)
    def advance():
        state.step_in_chunk += delta
        steps.append(state.step_in_chunk)
        return output
    env["advance_chunk"]("x", {"x": state}, output, advance,
                         previous_step=0, release_request=freed.append)
    print(steps, row.finished, freed, getattr(row.result, "error", None))
```

**CPU 复核。** 正常组 `[1, 2, 3]`，未结束，无回收。调度器有机会在下一次调用处理交互。卡住组 `[1, 1, 1, 1]` 返回步数耗尽错误并回调一次 `x`。真实 runner 还需核对[状态、批次和分页 KV 的释放](https://github.com/vllm-project/vllm-omni/blob/369b2784b3e421c7b80cc353d418709aa7ad1637/vllm_omni/diffusion/worker/diffusion_model_runner.py#L1578-L1599)。未运行多 rank 通信、去噪网络或播放。

</details>

<details>
<summary>视频联调 · Helios 收包、LingBot 相机更新、播放背压、首帧与布局</summary>

1. **先验证单向视频。** 在支持相应模型的独立环境，按 [Omni 0.36.0 的 Helios 示例](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/examples/online_serving/streaming_video_generation/README.md#L17-L28)启动 `vllm serve BestWishYsh/Helios-Distilled --omni --diffusion-streaming-output --host 127.0.0.1 --port 8000`。在示例目录用[客户端参数](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/examples/online_serving/streaming_video_generation/README.md#L86-L119)固定 640×384、16 FPS、99 帧、guidance 1.0、种子 42。另记实际去噪步数、精度和质量判据。逐块核对声明帧数、接收字节、解码器最终排空总帧数及可播放时长。保留的原始字节未必能播放。
2. **再验证交互。** 换到注册了相机控制的 LingBot World 2.0，固定首帧和动作序列。按 [`--camera-updates` 示例](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/examples/online_serving/streaming_video_generation/README.md#L147-L160)向 [`/v1/realtime/video`](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/examples/online_serving/streaming_video_generation/streaming_video_client.py#L660-L675) 发速度和目标。`session.interaction.queued` 只代表入队。[有节拍控制的窗口](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/examples/online_serving/streaming_video_generation/README.md#L51-L59)用引擎时钟。在[临界值单测](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/tests/diffusion/streaming_interactive_generation/test_interaction_timing.py#L110-L128)中，截止为 1 s，0.999 s 的速度更新生效，1.000 和 1.001 留到下个窗口。被替换的目标只记入 `coalesced_event_ids`，短按的开始和结束仍要保留。
3. **给播放进度制造停顿。** 使用支持逐步执行的单阶段、`max_num_seqs=1` 路径。用能发送播放回执的客户端按[背压协议](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/docs/serving/streaming_video_output_api.md#L224-L271)在 `session.start` 设 `streaming_pacing.enabled=true`、`mode="client_playhead"` 和至少容纳一个整块的 `max_lead_ms`，持续回传 `session.playback.position_seconds`。普通 `/v1/videos` 不支持。只有“已生成时长 + 下一整块时长 − 已播放时长”不超过上限才开始下一块。暂停回执、重复同一位置、提交超前位置分别测试。超前值会被截断，重复位置不能续命。看 `pacing.lead_seconds`、`wait_seconds`、`retained_bytes` 和超时后槽位回收。字节上限不约束模型工作区和进程 RSS。
4. **确认变化真的上屏。** 用输入 ID 对齐 [`started_event_ids`、`generation_chunk_index` 和 `output_chunk_index`](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/vllm_omni/entrypoints/openai/serving_video_output_stream.py#L1548-L1580)。编码器或封装器可能把这批帧推迟到下个二进制包，尾包也可能排出缓存帧。客户端同一单调钟打点，依次记录输入、首个匹配媒体到达、解码、第一张反映动作的帧呈现。引擎时间只在引擎内相减。保留过期输出、欠载、被替换和从未出现的输入，按全部输入报按期可见比例，另报从未出现的比例和可见子集的延迟分位数。在同画质和负载下比较动作时限。

[原视频基准客户端](https://github.com/vllm-project/vllm-omni/blob/3fac0d0cbff6b12350bbb51a958bef5c993e2d3a/vllm_omni/benchmarks/realtime_video/client.py#L149-L199)和 [0.36.0 客户端](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/vllm_omni/benchmarks/realtime_video/client.py#L149-L199)从请求发完开始计到首个标为 media 的二进制消息。[ShowNow 回放脚本](https://github.com/showlab/ShowNow/blob/132e1780069c90a3be12c566336506ab757e0d9e/shownow/eval/latency_harness.py#L35-L40)区分潜变量提交与 16 FPS 软件播放时钟，后者不含网络和物理屏幕延迟。不能直接比较这三个终点。

**先排查“帧数变少”的假象。** [Omni #12215](https://github.com/vllm-project/vllm-omni/pull/12215)统一了[计数与编码器的布局规则](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/vllm_omni/entrypoints/openai/video_api_utils.py#L488-L522)。CPU 单独执行计数函数，`(3,8,16,16)` 的 CTHW 有 8 帧，`(16,16,3)` 有 1 帧，`(3,8,16,3)` 末轴优先，按 3 帧计，`(3,0,16,16)` 为 0 帧。没有运行编码器。完整环境再跑[布局一致性测试](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/tests/entrypoints/openai_api/test_serving_video_output_stream.py#L2401-L2443)与[首帧前只有音频的错误路径](https://github.com/vllm-project/vllm-omni/blob/5bbcefc8c974816cc599f1b8e336c6ea8a45eeb4/tests/entrypoints/openai_api/test_serving_video_output_stream.py#L2450-L2499)，核对错误发生在发布元数据之前，不能将空载荷计成有效首帧。

</details>

<details>
<summary>英文实验记录 · 重排与实时输入的时间戳</summary>

**Can a scheduler repack near a deadline?** Keep one threshold-sensitive question fixed. Vary unrelated neighbors, reverse order, then move the question across a canvas boundary. Repeat with the same model’s independent reads batched with prefix sharing. Measure calibration and [downstream action changes](../topics/benchmarking-analysis/papers/05-correctness.md#缓存改变后怎样验证决策保持一致) against repeat noise. Count complete, correct decisions returned by deadline per arrival.

**A falsifiable replay.** Timestamp input, first matching output received, and playback/render progress on the client clock. Keep superseded inputs, stale output and underruns in the log. [vLLM-Omni’s video client](https://github.com/vllm-project/vllm-omni/blob/3fac0d0cbff6b12350bbb51a958bef5c993e2d3a/vllm_omni/benchmarks/realtime_video/client.py#L149-L199) starts its timer after sending the request and stops at the first binary chunk. ShowNow’s software display clock excludes network and physical display delay. Compare [action deadlines](../topics/runtime-scheduling/papers/06-agent-3.md#端侧动作语音和持续变化输入如何改变调度) at equal quality and load, reporting the fraction of inputs that never appeared alongside latency for those that did.

</details>

### 复算三份公开实验记录

用同一份 vLLM-HUST 公开数据，复算 R11 的续轮匹配与吞吐、SwarmEvolve 的逐任务胜平负、U2 的事实恢复。

<details>
<summary>CPU · 只读四个文件的完整脚本、期望输出与跨版本复算包</summary>

在 [`llm-workloads-and-benchmarks` 的同一提交](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/08a41eb21c22ec356f96f63e14275c9725921663)根目录运行。只读四个文件，[G01 计时](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/myc-r11-g01/pair.json#L66-L100)、[反馈](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r11-20261227/myc-r11-g01/feedback.json#L12-L37)、[程序搜索分数](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/swarmevolve-r11-20261210/scores.csv#L1-L16)、[U2 在线配对](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/u2-ops-internlumina-910b2-20261217/evidence/serve_long_context_paired.json#L9-L44)，不需下载权重。

```python
from pathlib import Path
import csv, json

root = Path("reports")
g = root / "controller-r11-20261227/myc-r11-g01"
f = json.loads((g / "feedback.json").read_text())
p = json.loads((g / "pair.json").read_text())
n = f["final_releases"]
assert n == f["distinct_programs"] == 112
print("续轮匹配", p["result"]["matched_prompt_token_hashes"] - n,
      "/", f["complete_releases"] - n, "页否决", f["blocked_by_pages"])
for name in ("direct", "controller"):
    arm = p["streaming"][name]
    print(name, round(arm["output_tokens"] / arm["elapsed_seconds"], 2))

scores = root / "swarmevolve-r11-20261210/scores.csv"
with scores.open() as fp:
    rows = list(csv.DictReader(fp))
assert len({(r["task"], r["seed"], r["repeat"]) for r in rows}) == len(rows)
for task in sorted({r["task"] for r in rows}):
    d = [float(r["g4"]) - float(r["naive"]) for r in rows if r["task"] == task]
    print(task, "胜平负", sum(x > 1e-12 for x in d),
          sum(abs(x) <= 1e-12 for x in d), sum(x < -1e-12 for x in d))

u = root / "u2-ops-internlumina-910b2-20261217/evidence/serve_long_context_paired.json"
data = json.loads(u.read_text())
for arm in ("dense_summary", "sparse_summary"):
    a = data[arm]
    print(arm, "单针", a["niah_hits"], "多块事实", a["multi_facts_hit"],
          "/", a["multi_facts_total"], "多块总秒数", a["multi_total_wall_s"])
```

**CPU 复核。** 对应上文的 67/224、0 次页否决、111.78 与 227.96 输出 token/s，第二自相关、Convex-14、Helmholtz 的胜平负分别为 3/0/0、6/3/0、3/0/0，双针合计 6/6 与 5/6。回放器归档能支持这些计算，不能代替实际回调或重新运行模型。

补查跨版本结果时，另用 [12 月 31 日公开复算包](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/public-reproduction-20261231/README.md#L3-L20)。在 `website-publication/data/public-reproduction-v1` 运行 [`python3 recompute.py records.json --csv ratios.csv`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/public-reproduction-v1/recompute.py#L187-L217)，CSV 用新路径。本次得到 80 组配对比，76 个单臂速率可由 token 和实测时间复算，另核对 168 个历史速率字段与 42 个 C15 变化量。[补充计时附件](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/README.md#L7-L24)区分窗内、排空和整批，复用对照不能算作新试验，裁判流量与答题吞吐分开。

</details>
