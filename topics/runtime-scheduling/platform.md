<a name="runtime--scheduling--实验平台"></a>

# 运行时与调度 · 组织与固定平台

[← 专题入口](../runtime-scheduling.md) · [工业实现](industry.md) · [研究问题与论文](papers/README.md)

[问题速查](papers/README.md#问题速查) · [同题对照](papers/README.md#同题对照) · [专题索引](../README.md) · [首页](../../README.md)

**先判断延迟发生在哪一段。** 一条短请求从计划到达、实际发送、网关放行、首次调度到首个输出，至少有五个时刻。记录外部和内部请求 ID 的映射，在各自时钟内算差。[版本、设备与记录方法](../README.md#固定实验平台)。

| 手头的问题 | 从哪里开始 | 哪个结果会推翻原判断 |
|---|---|---|
| 吞吐提高就算通过吗？ | [复算公开实验](#先在-cpu-上复算) → [重算请求与程序 P99](#r11-重载为什么先查预算) | 主对照请求尾部变慢，反序后却变快 |
| 长提示挡住短请求？ | [固定平台实验](#固定平台实验) → [一长三短](#回放一长三短) → [看谁获批](#分块与等待顺序) | 步首还没有三条等待，或先因缺块停下 |
| 设备时间变长？ | [批形状与图重放](#批形状与图重放) → [采集指标和 trace](#从日志定位到热点) | 实际行数、历史长度或采样数也变了 |
| 工具等待期间 KV 一直保留？ | [会话与程序准入](#会话与程序准入) → [AgentX 计划](#从单轮压测到会话回放) | 留在原 rank，续轮却零命中 |
| 当前平台能装历史策略？ | [上游与跨平台资料](#上游与跨平台资料) → [组织资源 · 公开 MOD](#组织资源--公开-mod) | 只有配置被接受，宿主未走策略分支 |

下文 C 表示并发，B 表示批大小。TTFT 量首字延迟，TPOT 按每条回复计算首字后的平均每 token 时间，ITL 量相邻输出间隔。各组实验的首字定义、分位数算法和失败分母单列。

## 先在 CPU 上复算

**没有设备时选一条走通。** [RIDE](#首字后再放行) 验证首字前后分别归还什么额度。[StateAxis](#核验两个公开策略) 检查策略接受哪些参数。[组织负载库](#r11-重载为什么先查预算) 能逐请求复算历史结果。三者不需要互相安装。

从 [vLLM-HUST 公开负载库](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/README.md#L1-L15)取脱敏证据。下面在空目录操作，使用 Git 和 Python 3.11+，只读取公开数据，不启动服务。按[稀疏检出说明](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/docs/REPOSITORY_MAINTENANCE.md#L5-L16)只取要用的资料。`wl` 是这里新建的目录名。

<details>
<summary>检出冻结数据并运行六项校验 · 需要 Git 和 Python 3.11+</summary>

```bash
git init -q wl
git -C wl remote add origin https://github.com/vLLM-HUST/llm-workloads-and-benchmarks.git
git -C wl fetch --depth=1 --filter=blob:none origin 7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278
git -C wl sparse-checkout init --no-cone
git -C wl sparse-checkout set --no-cone \
  '/reports/controller-r11-20261227/' '/reports/r11-35b-synthetic-c8-20261230/' \
  '/reports/r11-35b-steady-mixed-1536-full-20261126/summary.json' \
  '/website-publication/data/engine-release-history-v1.json' \
  '/website-publication/data/r11-35b-synthetic-c8-20261230-v1.json' \
  '/website-publication/data/public-reproduction-v1/' \
  '/reports/tech-outcomes-20261117/muxpd/' '/reports/exact-chunk-20261220/' \
  '/reports/offline-inference-controller-20261225/' \
  '/reports/r11-isolated-1226/joint36.json' '/website-publication/data/r11-c24-screen-v1.json'
git -C wl checkout --detach FETCH_HEAD
cd wl
python3 website-publication/data/public-reproduction-v1/recompute.py
python3 reports/controller-r11-20261227/recompute.py
python3 reports/r11-35b-synthetic-c8-20261230/recompute.py
python3 reports/tech-outcomes-20261117/muxpd/recompute.py --check
python3 reports/exact-chunk-20261220/recompute.py
python3 reports/offline-inference-controller-20261225/verify.py
```

| 先看哪项输出 | 怎样判断 |
| --- | --- |
| [公开复核包](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/public-reproduction-20261231/README.md#L3-L23)和[统计代码](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/public-reproduction-v1/recompute.py#L94-L121) | 50 个条目给出 80 组比值，其中只有 **76 个运行臂**能用输出量和计时重算速率。另核 168 个归档速率字段和 42 个相对变化。可加 `--csv 新文件名` 看两列 `*_recomputed`。重复出现的运行只计一次。第 2、8、46 项不能证明同版实现可用。 |
| [R11 三轮回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/recompute.py#L15-L71)与[合成 C8](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-35b-synthetic-c8-20261230/README.md#L26-L38) | 前者应有 B01、G01、G02、P01、P02 五行。每臂 336 条、43,516 个输出 token，校验首轮输入、缓存命中、耗时和分位数。后者逐字节核对网站数据，缺历史汇总或发布索引时先查检出范围。不要用 `python -O` 跳过断言。 |
| [MuxPD](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/muxpd/recompute.py#L201-L244)、[Exact-Chunk](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/exact-chunk-20261220/recompute.py#L91-L117) 和[共享预填充](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/offline-inference-controller-20261225/verify.py#L31-L108) | 分别检查 24 次运行的文件摘要、请求身份和指标，重算历史对照与图表，以及验证 16 组配对的汇总关系。只有第一项能回到这些逐请求事件。三者都不重新执行模型。 |

</details>

**核验范围。** 在空目录执行上述检出和六项 CPU 复算。四请求探针用模拟 SSE 检查，三处日志用固定源码检查插入位置、语法和合成字段。下文的吞吐、时延、正确率来自各自链接的历史记录。未新增设备测量。

<a name="固定版本源码"></a>

## 从请求到设备

### 固定平台实验

[固定实验平台](../README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

**要检验的判断。** 长 prefill 占满 256 行时，三条短提示只能等。若把长提示上限设为 224，能否让三条各 8 行的短提示在同一步获批？先查调度输出，再看首字和整批排空。若仅想调换排队顺序，需另做所有请求都在 waiting 的实验。

#### 启动一个可配对的实例

用单张 910B2、Qwen3-0.6B、4 个运行槽，两笔预算各 256。保持其余配置和预热相同，两次独立启动只改 `CAP=0` 和 `CAP=224`。

<details>
<summary>启动命令与版本核对 · 两臂单独预热，主实验关闭前缀缓存</summary>

按 [A2 镜像示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/getting_started/quick_start/ascend_image/atlas-a2.inc.md#L7-L49)准备本地权重与 tokenizer。镜像标签 `quay.io/ascend/vllm-ascend:v0.32.0rc1`，另记镜像摘要、驱动、固件及权重 revision。[配套矩阵](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)与[Core 的 Python 要求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/pyproject.toml#L23-L35)的交集为 Python 3.11 或 3.12。配套 CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7、Triton Ascend 3.6.0.post2，使用 Mooncake 时对应 0.3.14.rc1。先在容器内确认实际导入路径，源码安装另核 `git rev-parse HEAD` 和工作区改动。下例是原生调度验证，历史 MOD 的宿主与图档位另见[组织实验](#分块与捕图的实证)。

```bash
npu-smi info
python3 -m pip show vllm vllm-ascend torch torch-npu
python3 -c 'import vllm,vllm_ascend; print(vllm.__file__,vllm_ascend.__file__)'
export MODEL=/models/Qwen3-0.6B
CAP=0
vllm serve "$MODEL" --served-model-name sched --host 127.0.0.1 --port 8000 \
  --dtype float16 --tensor-parallel-size 1 --seed 17 --generation-config vllm --max-model-len 4096 \
  --scheduling-policy fcfs --async-scheduling --max-num-seqs 4 \
  --max-num-batched-tokens 256 --max-num-scheduled-tokens 256 \
  --enable-chunked-prefill --no-enable-prefix-caching \
  --no-long-prefill-token-threshold-adaptive --long-prefill-token-threshold "$CAP" \
  --enable-logging-iteration-details --cudagraph-metrics
```

另开终端，用 `curl -fsS http://127.0.0.1:8000/v1/models` 确认 `sched` 已就绪。记录启动日志中的最终调度器、runner、图模式、捕获尺寸与 KV 块数。A 组排空并停服后再起 B 组，确认 KV 容量相同。若启动失败，先核对[参数定义](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1702-L1754)与[长度约束](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/scheduler.py#L314-L342)。例如把分块关掉而仍用 256 的步预算、4096 的上下文，配置校验就会失败。

</details>

#### 回放一长三短

把下面的脚本存为 `probe.py`，运行 `python3 probe.py 50 > cap0-1.jsonl`。50 是短请求相对长请求的计划偏移，单位 ms。每臂先预热两批并排空，正式批次各用新文件名。若长提示已算完，在预试验缩短偏移后锁定两臂。仍凑不齐竞争步就回到[调度单测](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_scheduler.py#L909-L954)。

<details>
<summary>四请求探针 · 逐条保存首包、输出 ID、非空文本、结束原因和失败</summary>

这里用[整数 prompt](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/protocol.py#L51-L72)固定长度，按[每个流式增量的输出 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L409-L422)判定首 token。请求使用合成数据，只查调度，无法验证语义质量。

```python
import json, sys, time, uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen

graph = sys.argv[1] == "graph"
lengths = (8, 48, 96, 160) if graph else (2048, 8, 8, 8)
out = 16 if graph else 32
delay = 0.0 if graph else float(sys.argv[1]) / 1000
clock = time.perf_counter
trial = uuid.uuid4().hex[:8]
t0 = clock() + 0.2

def send(i):
    n, due = lengths[i], (t0 if i == 0 else t0 + delay)
    body = dict(model="sched", prompt=[1000 + i] * n,
                request_id=f"{trial}-{i}", temperature=0, max_tokens=out,
                ignore_eos=True, stream=True, return_token_ids=True,
                stream_options={"include_usage": True})
    req = Request("http://127.0.0.1:8000/v1/completions",
                  json.dumps(body).encode(), {"Content-Type": "application/json"})
    time.sleep(max(0, due - clock()))
    sent = clock()
    row = dict(id=body["request_id"], prompt_len=n, planned=due-t0, sent=sent-t0,
               first_choice=None, first_text=None, events=[], counts=[], ids=[],
               finish=None, usage={}, done=False, error=None)
    try:
        with urlopen(req, timeout=120) as response:
            for raw in response:
                if not raw.startswith(b"data:"):
                    continue
                payload = raw[5:].strip()
                if payload == b"[DONE]":
                    row["done"] = True
                    break
                now = clock() - t0
                msg = json.loads(payload)
                if msg.get("error"):
                    raise RuntimeError("SSE error")
                if msg.get("usage"):
                    row["usage"] = msg["usage"]
                for choice in msg.get("choices", []):
                    if row["first_choice"] is None:
                        row["first_choice"] = now
                    if choice.get("text") and row["first_text"] is None:
                        row["first_text"] = now
                    chunk = choice.get("token_ids") or []
                    if chunk:
                        row["events"].append(now)
                        row["ids"].extend(chunk)
                        row["counts"].append(len(chunk))
                    row["finish"] = choice.get("finish_reason") or row["finish"]
            else:
                raise RuntimeError("missing DONE")
        u = row["usage"]
        if row["finish"] != "length" or (u.get("prompt_tokens"), u.get("completion_tokens"),
                                len(row["ids"])) != (n, out, out):
            raise ValueError("finish, usage or token count")
    except Exception as e:
        row["error"] = f"{type(e).__name__}: {e}"
    row["end"] = clock() - t0
    return row

with ThreadPoolExecutor(4) as pool:
    rows = list(pool.map(send, range(4)))
for row in rows:
    print(json.dumps(row))
if any(row["error"] for row in rows):
    sys.exit(1)
```

</details>

**先过完整性检查。** 每批应有四行 JSON。遇到 HTTP 错误、缺结束标志、断流或长度不符，脚本保留四行并以非零状态退出。先统计 `error`，不要把失败从到达数中扣掉。成功批按 ID 末位配对，对照 `ids` 和 `finish`。时间戳均为相对同一单调钟原点的秒数。

| 取值 | 可区分的现象 |
|---|---|
| `sent - planned`、`events[0] - sent` | 分离发包滞后与发出后等待，两项相加才是从计划到首 ID。 |
| `first_choice`、`events[0]`、`first_text` | 空 choices、空文本、多个 ID 同包会改变观测。缺失正文保留空值。 |
| `counts`、相邻 `events` 差、全批 `max(end)` | 短提示提前不保证流更平稳，也不保证整批先结束。 |

#### 一条请求在哪一步停住

HTTP 503 先查前端是否发出 ADD。已经入队则查首次 SCHEDULED，获批后再追原批 future 和实际输出。按 [Chat 主线](industry.md#固定版请求路径)对照，本探针走 Completions，ID 规则不同。

<details>
<summary>从 Completions 请求 ID 追到原批 future · 前端、调度器与流式输入</summary>

1. [HTTP 入口](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/api_router.py#L35-L62)把请求交给 [Completion 服务](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L125-L209)。`request_id` 会带上 `cmpl-` 和 prompt 序号。[输入处理器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/input_processor.py#L354-L371)保留外部 ID，默认再给内部 ID 加随机后缀。记录外部 ID、内部 ID、子请求序号与目标 engine，别按字符串相等硬拼，也别关掉随机化。
2. [AsyncLLM](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L512-L575) 在登记与提交前检查额度，通过 [CoreClient 的 ADD](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core_client.py#L1296-L1299) 到 [EngineCore.add_request](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L508-L548)。入口拒绝不会出现在引擎排队分布里。
3. [Core 选择步函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L220-L244)。本例 PP=1，[异步时允许两个批次在途](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L577-L587)。`step_with_batch_queue` 可以先提交下一批，[出队时才拿较早批次的 future 和原调度结果](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L720-L786)。异步关闭、PP=1 时看 `step`。对照两条路径须用同一批定义，不能把相邻两条日志配成一批。
4. 在[调度输出构造处](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1501-L1514)临时打点。每个 engine 单独递增诊断序号，关联 `rank / 请求 ID / 本次计算前进度 / num_scheduled_tokens / scheduled_spec_decode_tokens / 抢占与回收`。在 worker 用相同的请求集合、逐请求 token 数和执行顺序核对，重复形状需要额外传递批序号。不要把 [`sched_step_seq`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1549-L1556) 当全局步号，它只在延迟释放且非空步时推进。[进度在下发时已预增](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1616-L1637)，异步还会[记输出占位并在回收时扣回](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/async_scheduler.py#L25-L71)。以 `update_from_output` 后真正保留的 token 判定交付。

| 在哪里等待 | 分支与状态 | 怎样验证 |
| --- | --- | --- |
| 进引擎前 | [AsyncLLM](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L316-L374) 检查未完成请求数加本次 `n` 是否**超过** `max_num_queued_reqs`（有共享统计时读共享值）。再看[本进程仍在 prefill 的完整 prompt 长度之和](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L532-L541)是否**已达** `max_num_queued_tokens`。后者不预加新输入，也不扣命中和分块进度。 | [请求限额 10、已有 7 条](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/engine/test_admission_control.py#L323-L346)，`n=3` 能过第一关。token 限额 1000、已有 999，长输入也能过第二关，[子请求登记](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L532-L575)后可能超限。按原因记录[拒绝次数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/engine/test_admission_control.py#L366-L388)，从同一到达流追踪 [503](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/engine/test_admission_control.py#L513-L527)、重试和最终达标数。 |
| 进本步前 | [先扫 RUNNING](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L640-L688)，其中可能有未做完的 prefill。若发生抢占，本轮不从等待队列接纳请求。[等待循环](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L899-L932)先查持块队列，遇到阻塞请求可跳过它，[KV 分配失败](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1253-L1282)则退出循环。 | 分开记录[调度和输入预算](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L609-L617)，前者[默认取后者](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L132-L144)。新准入请求获批 `q` 个计算 token，[调度余量减 q，输入余量减 q+d](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1343-L1368)。设草稿长度 K，`d` 是[每请求额外草稿槽](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/speculative.py#L1888-L1926)，常规串行 MTP 为 0，DFlash 为 K。输入余量等于 `d` 时，循环在取请求前就退出。 |
| 续轮前 | 对[可恢复流式输入](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L620-L646)，本轮结束时[扣掉未落实的输出占位，丢弃迟到输出](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2465-L2491)。若下一段尚未到达，进入 `WAITING_FOR_STREAMING_REQ`。会话离开 RUNNING 仍占准入槽，[未完成数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2803-L2811)却会扣掉它。 | 设 [`max_num_active_seqs`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/scheduler.py#L69-L77) 为 2，一条运行、一条等输入，新请求仍须等待。[下一段到达](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2616-L2634)后看[会话转回 WAITING](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1678-L1691)。[普通抢占](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1589-L1614)则释放块、清零计算进度，[应交付的在途输出收齐前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L934-L939)跳过重入。外部工具后的独立 HTTP 请求须另查控制器状态。 |

补测边界时，分别把 `n` 从 3 改到 4、存量 token 从 999 改到 1000，并核对输入余量小于或等于 `d` 时的停取行为。

</details>

<details>
<summary>固定源树的测试入口 · 分开触发拒绝、等待输入与抢占</summary>

**在测试环境隔离三个边界。** 以下命令分别在对应固定提交的源码根目录运行，需要匹配环境与测试依赖。它们检验调度和状态转换，不能测设备吞吐。

```bash
# Core
python3 -m pytest -q tests/v1/engine/test_admission_control.py
python3 -m pytest -q tests/v1/core/test_scheduler.py \
  -k 'long_prefill_threshold or max_num_active_seqs or draft_slots_budgeted or preempt_during_execution'
python3 -m pytest -q tests/v1/streaming_input/test_scheduler_streaming.py -k streaming_e2e_lifecycle
# 切到 Ascend 源码根目录
python3 -m pytest -q tests/ut/core/test_short_request_first_scheduler.py
```

- 只加 `--max-num-queued-reqs 2`，先让两条长请求保持在途，再到一条。核对[前端的拒绝原因](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L845-L858)、HTTP 状态与后端是否收到 ADD。单独改为 `--max-num-active-seqs 2`，第三条应能进入等待队列，模型 runner 仍按 4 分配。[运行槽用例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_scheduler.py#L211-L246)给出可检查的队列状态。每组恢复原值后再测下一项。
- [流式输入生命周期用例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/streaming_input/test_scheduler_streaming.py#L417-L478)中分别使下一段早到、迟到，检查等待状态、占位、最终结束和槽归还。客户端只设置 `stream=true` 打开的是输出流，验证不了这条输入路径。
- [抢占用例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_scheduler.py#L1448-L1506)和[草稿槽用例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_scheduler.py#L1861-L1904)分开看。前者跟踪抢占前的在途结果与恢复请求，后者按每个实际获批的请求计额外槽。在设备上用相同到达流逐档收紧 KV 容量，记录分配失败、受害者、重算 token、恢复等待。若没有抢占，无法比较受害者选择策略。

</details>

#### 分块与等待顺序

筛出步首 `before=(1, 3)` 且长提示至少剩 256 行的步。无投机、无特殊对齐、KV 充足时，A 应为 `{长: 256}`，B 为 `{长: 224, 短1: 8, 短2: 8, 短3: 8}`。核对[字典求和与总数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/output.py#L236-L251)，B 合计 248 行，两笔预算都剩 8。按实际入队步配对，没形成竞争的轮次另报。

**为什么只看到 `224 + 8`？** 同样的分配可能来自两道门。固定版先[检查运行槽](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L922-L924)，再为候选[申请 KV](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1255-L1282)。限制为两个运行槽时，第二条短请求还没申请块就停下。四槽时让它的 `allocate_slots` 返回 `None`，也会剩下 24 行。记录该请求是否发起分配、返回值和步首槽数，单看余量分不出两者。

<details>
<summary>固定版的七组 CPU 对照与三处日志 · 从步首快照到物理行数</summary>

在 CPU 上抽出固定版 `schedule`、计数、预留与进度更新方法，模拟队列、KV 和输出对象。长提示 2048，进度 256。除两组基准和上面两种停顿，还核对三种输入。没有等待者时阈值 224 仍排 256，首条短请求缺块时只排长提示 224，启用自适应且阈值 16 时长提示排 `256 // 4 = 64`。在固定版源树复验可用[调度器工厂](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/utils.py#L54-L87)设 `max_model_len=2048, max_num_batched_tokens=256, max_num_seqs=4`，[构造不同 ID 的请求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/utils.py#L249-L260)。若沿用测试默认模型，把长提示缩至 1536，给输出留空间。先让长提示单独调度一步，再加入三条短请求看下一步。

**只调一处，短请求能插进来吗？**　开启 [chunked prefill](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/configuration/optimization.md#L53-L68)，两组都用 [`--max-num-seqs 4 --max-num-batched-tokens 256 --max-num-scheduled-tokens 256 --enable-chunked-prefill`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1702-L1754) 和 `--no-enable-prefix-caching`。选无块对齐约束的纯文本模型，KV 充足，关闭投机与自适应阈值，两组用相同的独立请求预热，排空后开始。先单独送长请求，趁它还剩至少 256 个 prompt token，让三条 8-token 短提示排队。只把 `--long-prefill-token-threshold` 从 0 改到 224。调度器只数到一条时[忽略阈值](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L640-L655)，计数含 [RUNNING 和两个等待队列](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2608-L2610)。同一步确认 1 条运行、3 条等待。阈值为 0 时长请求可取满 256，设为 224 时[长请求最多取 224](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L703-L712)，剩下 32 足够三条短提示。按实际入队步配对，单列未形成四条竞争的轮次。若启用 [`long_prefill_token_threshold_adaptive`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/scheduler.py#L79-L90)，正阈值至少为 `输入预算 // 请求数`。

在 RUNNING 和两个等待队列合计只有一条请求时，固定版会忽略阈值。保留步首快照，另做独占对照。

**拿不到逐请求的步记录怎么办？** 以下三段只用于上面的单实例、TP1、无 PCP、全合成的诊断副本。在已确认实际被加载的固定源码内，按对应方法的缩进插入。它们沿用模块的 `logger`，不读设备张量。正式计时恢复干净源码并重启。

1. 在 [`Scheduler.schedule` 读完队列数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L640-L655)后、扫描 RUNNING 前保存一次快照。后面的同名变量会被复用。

```python
diag_before = (num_running, num_waiting)
```

2. 在[构造 `SchedulerOutput`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1501-L1522) 前插入。`before` 是步开始时的运行数和等待数，`progress` 是每条获批请求尚未加本步增量时的计算位置。以 `scheduled_timestamp` 排本进程内的顺序。

```python
if num_scheduled_tokens or preempted_reqs:
    logger.info(
        "sched_probe t=%.9f before=%s cap=%s progress=%s q=%s left=%s victims=%s",
        scheduled_timestamp, diag_before, long_prefill_token_threshold,
        {k: self.requests[k].num_computed_tokens for k in num_scheduled_tokens},
        dict(num_scheduled_tokens), (token_budget, input_budget),
        [r.request_id for r in preempted_reqs],
    )
```

3. 若为普通 MRv2，在 [`dispatch_cg_and_sync_dp` 返回后](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1783-L1813)、检查零行前插入。核对内部分配与最终描述符。

```python
if not dummy_run and scheduler_output.total_num_scheduled_tokens:
    logger.info(
        "shape_probe dp=%s q=%s rows=%s planned=%s mode=%s",
        self.dp_rank, dict(scheduler_output.num_scheduled_tokens),
        num_toks, batch_desc.num_tokens, batch_desc.cg_mode,
    )
```

先搜 `sched_probe` 的 `before=(1, 3)`，核对长提示的 `progress`，再按同一批请求、分配和先后顺序找 `shape_probe`。若两条都能匹配第二组，预期 `left=(8, 8)`、`rows=248`。`planned` 可能更大。描述符只能说明分派计划，真正的 replay 另看下文。额外打印本身会改变短请求到达时的步次，保留未加日志的对照。

</details>

<details>
<summary>Mamba 对齐 · 3072 和 3584 为什么都只走 2048</summary>

**配置上限等于实际分块吗？**　只看 [Mamba 层且缓存模式为 align](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L375-L379) 的[非末块](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L723-L727)。从位置 0 开始，提示 6144，步预算 4096，块长 2048，无共享前缀或额外检查点。长请求排在另一条请求之前、可用预算充足且关闭自适应阈值时，[首块上限 3072 和 3584 都得到 2048](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L507-L556)。上限只有 1024 时，整块放不下，可先走 1024。单请求独占时再验一次，三档首步均可走 4096。先用[检查点计算](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/kv_cache_interface.py#L1110-L1122)和分块函数做 CPU 核对，再对照设备逐步记录。

在调度器调用对齐分支前截取候选长度，再用下例复核。

在固定 Core 环境运行。CPU 已独立核对[分块函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L443-L556)和[检查点函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/kv_cache_interface.py#L1110-L1122)，未加载模型。不能据此断定某一 GDN 部署实际用了该分支。

```python
from vllm.v1.core.sched.scheduler import Scheduler
from types import SimpleNamespace as S

r = S(num_tokens=6144, num_prompt_tokens=6144, num_computed_tokens=0,
      shared_prefix_boundary=0)
s = S(cache_config=S(block_size=2048), block_size=2048, hash_block_size=2048,
      use_eagle_block_drop=False, mamba_partial_cache_hit=False,
      mamba_has_prefill_checkpoint_blocks=False, mamba_shared_prefix_checkpoint=False,
      max_num_scheduled_tokens=4096)
for cap in (1024, 3072, 3584):
    s.scheduler_config = S(long_prefill_token_threshold=cap)
    # 两列输入分别为受限长度和独占时的全步预算
    print(cap, *(Scheduler._mamba_block_aligned_split(s, r, q)
                 for q in (cap, 4096)))
```

</details>

<details>
<summary>换队列的对照实验 · 把长短请求都留在 waiting</summary>

**谁能越过长请求？**　另起一组，只切换 [ShortRequestFirst](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/short_request_first.md#L15-L39)。固定 FCFS、异步、普通混部，[排除 batch-job 和 KV consumer](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1172-L1196)。它只[替换普通 waiting 队列](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/core/short_request_first_scheduler.py#L331-L365)，默认把不超过 256 个 prompt token 的请求归入短队列。[恢复请求优先，长队首老化后可越过短请求](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/core/short_request_first_scheduler.py#L148-L182)。`long_max_wait_ms=0` 关闭老化。[测试中](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/core/test_short_request_first_scheduler.py#L98-L131)短请求已被 peek 选中，之后即使长请求超时，本次 pop 仍取短请求。用[实际越队次数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/core/short_request_first_scheduler.py#L213-L244)和长请求等待时间 P99 检查公平性。

保持长、短请求**都在普通 waiting**。先占满运行槽再依次排入一长一短，放出一个槽。单独添加 `--additional-config '{"scheduler_config":{"short_request_first_config":{"enabled":true,"threshold":256,"long_max_wait_ms":0}}}'`，先比较 FCFS 与短优先，再把老化时长改成小于实测长队首等待的正值。检查[每条队列的 dispatches 和 aged_long_promotions](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/core/short_request_first_scheduler.py#L89-L108)。只统计老化时确有短请求被越过的情况。若长提示已在 RUNNING，换队列不会收回它刚分到的 256 行。

主线的 SJF 与重排另见[队列探针](industry.md#谁能越过队首)，不在这套固定版本上试该参数。

</details>

#### 批形状与图重放

**调度 token 数相同，为什么设备时间仍不同？**　在 [910B2（A2）](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L34) 上固定请求轨迹、并行度、缓存冷热、图档位和 runner。比较 64 个单 token decode 与 57 个 prefill token 加 7 个单 token decode。总数同为 64，query 长度分布不同。沿 [EngineCore](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L657-L732) 把请求 ID 和执行步对齐，分别核对等待、KV 访问和图覆盖。

这里须另起至少 64 槽的服务。按实际批次分组。两组请求数和 KV 历史不同，只能定位差异，不能隔离图的贡献。

**如何只改捕获档位？** 回到四槽、无投机的普通文本服务，固定 `CAP=0`。单独比较 `--compilation-config '{"cudagraph_mode":"PIECEWISE","cudagraph_capture_sizes":[1,2,4]}'` 与只将列表扩到 `[1,2,4,8,16,32]` 的版本。用 8、48、96、160 个输入 token、各出 16、同时到达的同一组请求，另将两组的步预算和输入预算都设为 32。运行 `python3 probe.py graph`，用同一计划起点发四条。先查[平台是否调整模式](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1335-L1363)、[是否重算并过滤尺寸](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1388-L1415)。采样中若实际 query 全在原来的覆盖范围，新增档没有改变执行。若新增形状只多了编译或填充，单列启动损耗。另起一对同档位的 `FULL_DECODE_ONLY` 与 `--enforce-eager` 可帮助定位主机开销，但后者还改变编译路径。

<details>
<summary>核对图资格与回退 · V1、MRv2、末 token 和 MTP2</summary>

**先确认实际 runner**　A2 上排查普通文本目标模型，先读[选择规则](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L69-L133)和 [worker 分派](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L595-L610)。未指定 `VLLM_USE_V2_MODEL_RUNNER` 时通常用 V2，但 `ngram`、独立 `draft_model` 等会退到 V1。换投机方法时，先排除 runner 也跟着变了。

[显式环境变量优先](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L99-L133)，固定版可在独立进程用 `VLLM_USE_V2_MODEL_RUNNER=0` 作 V1 对照。核实 worker 最终构造的类及[真实 execute_model 调用](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L874-L910)，出现兼容错误则报告失败，不把强制选择当支持证明。

**没看到重放日志，就是 eager 吗？**　只看目标模型的 FULL 步。[V1 非 breakable 路径](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L4853-L4880)进 [ACLGraphWrapper](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/compilation/acl_graph.py#L288-L302)。V2 则[换入图管理器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1587-L1616)，由 [Core 按这一步的描述符分派](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1997-L2009)。若[首个有实现的后端](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/aclgraph_utils.py#L67-L80)是 [AscendAttentionBackend 或其子类](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L1876-L1881)，[更新分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/aclgraph_utils.py#L145-L199)同样调用[父类的 replay](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L550-L563)，却不经过另一分支的 `V2 target model` 一次性日志。

**最后一个 prompt token 能走解码图吗？**　看普通 MRv2 文本路径，关闭 PCP 和投机。[Ascend 先调用 Core](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L867-L872) 判定。若每条未完 prompt 都[已有上下文且只追加一个非草稿 token](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1322-L1352)，可参与统一长度的 decode 图匹配。无历史上下文的单 token 提示不满足这一条。即使匹配，[输入仍从 prompt 取](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1043-L1058)。按[图模式](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/graph_mode.md#L31-L44)检查[请求数、token 数、最长 query、活跃 LoRA 和微批数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L106-L133)，[无兼容描述符返回 `NONE`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L518-L547)。DP>1 且 [o_proj 或 MLP 的细粒度 TP>1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L187-L191) 时，[落到 NONE 会报错](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L874-L897)。

另外构造一条没有历史的单 token 请求作为对照，保存匹配时的描述符。

**换成 MTP2 时**　串行 MTP 的额外草稿槽 `d=0`，新请求仍可能[占用 3 行预算](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1131-L1153)。静态投机、只差一个 prompt token、已有上下文、这步尚未调度 prefill 且模型长度允许时，若请求的可用 token 预算为 2，就退出等待循环，达到 3 才能补齐。核对[对齐后撤销补位的分支](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1172-L1193)和[最终写入的占位符](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1370-L1375)。

**判读**　按 rank 和步记录真实请求数、query 行数、[DP 协调后的 `batch_desc.cg_mode`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1783-L1803)、填充后行数和实际 replay。FULL 且未用自适应验证管理器时，[构造 query 边界](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L988-L1008)会[按统一长度补请求，或给混批追加一条 dummy](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1509-L1546)。分母用稳态目标模型执行步，分开报 FULL、PIECEWISE 和 NONE 的分派占比，排除[零 token 的 connector 路径](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1743-L1748)。草稿另计。客户端记录计划到达、首次有效输出、每次事件的 token 数和最长间隔。[DELTA 可积攒后再发](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L324-L345)，SSE 间隔不能直接当设备 ITL。

</details>

#### 从日志定位到热点

先用 `/metrics` 缩小范围，再抽一批看 NPU 时间线。[直方图](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L930-L1017)看 `vllm:request_queue_time_seconds`、`request_prefill_time_seconds` 和 `request_decode_time_seconds`（后两项同前缀）。[首次调度之后的抢占](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L592-L612)计入 prefill 或 decode。若队列时间没变而首字变慢，仍要查重算。

<details>
<summary>采集指标和 Ascend trace · 对齐实际分派、提交与设备空档</summary>

| 观察层 | 从哪里取数 | 如何交叉验证 |
| --- | --- | --- |
| 客户端与入口 | 压测前、过程中、排空后采集 [`/metrics`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/usage/metrics.md#L3-L26)。按 engine、reason 看 `vllm:admission_rejections_total` 与 `vllm:num_preemptions_total` 增量，采样 `vllm:num_requests_running` 和 [`vllm:num_requests_waiting_by_reason`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L528-L565)。 | `capacity` 表示调度容量等待，`deferred` 还可能是 LoRA、KV 传输或阻塞状态。配合 [`kv_cache_usage_perc` 与前缀查询、命中计数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L620-L682)。等待数是瞬时值，计数器用同一进程的差值，直方图先合并桶再取分位。 |
| EngineCore | [`--enable-logging-iteration-details` 与 `--cudagraph-metrics`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1672-L1686) 开启后，保留统计日志。搜 [`Iteration(`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L185-L214) 看上下文和生成请求数、token 数、dummy 与耗时。 | [计时区间](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L578-L622)在普通步从提交后开始，排队路径在较早批次出队时才计等待。`elapsed_ms` 不能替代核时间。MRv2 在[非 dummy 步](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1805-L1815)用最终描述符和真实行数构造图统计，[实际调用](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1997-L2014)和设备时间线还要另验。 |
| NPU 与主机 | 诊断进程另加 [`--profiler-config '{"profiler":"torch","torch_profiler_dir":"./vllm_profile","torch_profiler_with_stack":false}'`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L34-L69)。仅在本机开发环境预热后用 `curl -fsS -X POST http://127.0.0.1:8000/start_profile`，跑一小段，随即向 `/stop_profile` 同样 POST。 | 无接口先查[是否注册](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/profile/api_router.py#L35-L65)与 [worker 是否启用](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1360-L1387)。P/D 分离要[分别直连并用不同目录](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L117-L130)。按 rank 对齐提交、拷贝、图更新、attention、collective、采样回传。若 CPU 活动缩短却没消除设备空洞，先查跨步重叠。正式跑数关闭 profiler 和高频打点。 |

仅在本地合成流量的诊断副本，按上表加启动参数并预热。进入保存 `probe.py` 的目录，下面用图档实验的请求演示。服务端 `./vllm_profile` 相对其启动目录。

```bash
(
set -e
url=http://127.0.0.1:8000
curl -fsS "$url/metrics" > metrics-before.txt
curl -fsS -X POST "$url/start_profile"
trap 'curl -fsS -X POST "$url/stop_profile"' EXIT
python3 probe.py graph > profile-batch.jsonl
curl -fsS -X POST "$url/stop_profile"
trap - EXIT
curl -fsS "$url/metrics" > metrics-after.txt
)
```

在服务端按[固定版分析步骤](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L88-L115)，将实际 `*ascend_pt` 目录传给 `torch_npu.profiler.profiler.analyse`。先查 `step_trace_time.csv` 是否有有效步号、递增的步边界，`kernel_details.csv` 是否有匹配的 `Step Id`，满足才按[算子页方法](../kernels-compilers/platform.md#用一组短请求定位-attention)选步。固定版 [Ascend wrapper](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L62-L86) 没传 schedule，固定 wheel 的 [torch_npu](https://github.com/Ascend/pytorch/blob/3363ea59d49f3e08cfd8d4a1f532b756ccda0682/torch_npu/profiler/profiler.py#L228-L236) 此时设 `record_steps=False`。[解析器](https://github.com/Ascend/pytorch/blob/3363ea59d49f3e08cfd8d4a1f532b756ccda0682/torch_npu/profiler/analysis/prof_view/_trace_step_time_parser.py#L122-L133)拿不到步时可写空步号占位，表里可能只有汇总。缺列、空值或边界不可信时，改查 `ASCEND_PROFILER_OUTPUT/trace_view.json`，按同一 rank 的关联 ID、stream 和事件起止，把提交与设备任务连起来，沿 `sched_probe`、`shape_probe` 的请求顺序和形状找相邻两批。对不齐就标记无法归步。确认拷贝、图更新与计算有无重叠。若空档跟随最慢 rank 的 collective 到达，先查负载偏斜。若设备已连续忙，缩短主机提交未必能缩短 ITL。

</details>

<details>
<summary>合成到达流与联合达标吞吐 · 避免把客户端限流算到引擎头上</summary>

**扩大负载前先确认时钟。** 下例回到 256 步预算的基线，客户端也使用同一版及本地权重路径。跑固定长度合成流，`--request-rate 4` 是目标到达速率，`--max-concurrency 4` 是[客户端并发上限](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1631-L1642)。再单独去掉并发上限，检查是否把排队从客户端移到了引擎。使用新文件名保存各轮数据。[负载种子](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2012-L2013)不指定[请求温度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2177-L2205)。两臂服务同设 `--generation-config vllm`，显式贪心与重复惩罚 1，记录[预热条数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1732-L1737)（默认 0）。随机采样另记录每请求种子。

```bash
export MODEL=/models/Qwen3-0.6B
vllm bench serve --backend openai --base-url http://127.0.0.1:8000 \
  --endpoint /v1/completions --model "$MODEL" --served-model-name sched \
  --dataset-name random --random-input-len 512 --random-output-len 32 \
  --random-range-ratio 0 --ignore-eos --seed 17 --temperature 0 --repetition-penalty 1 --num-prompts 128 --num-warmups 4 \
  --request-rate 4 --max-concurrency 4 \
  --percentile-metrics ttft,tpot,itl,e2el,client_queue_time,e2el_including_client_queue \
  --metric-percentiles 50,95,99 --goodput ttft:1000 tpot:100 \
  --save-result --save-detailed --result-filename sched-a.json
```

- [随机长度参数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1888-L1907)控制采样目标，核对实际 usage。该版 [OpenAI completions 客户端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L250-L276)遇到首个含 choices 的块即记 TTFT，文本可能为空。它与上面的首个输出 ID、MuxPD 的首个非空文本、R11 的首个有效推理或正文增量必须分列。
- [`--goodput` 的阈值以 ms 为单位](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1799-L1829)，这里的 1000/100 仅为演示。按[实现](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L623-L665)，输出至多一个 token 时，TPOT 在达标判断中按零处理，不进普通 TPOT 样本。额外从计划到达重算端到端达标率，分母为全部逻辑请求，失败、超时、最终拒绝计未达标。合格请求数除以含排空的墙钟秒数才是这套口径的 goodput。
- 至少保留一对反序运行和逐轮值，按独立进程配对。用[冻结题单的 SSE 校验](../decoding-acceleration/platform.md#只变并发再单独采-trace)另存各段 ID、finish、usage 和 `[DONE]`。这里将生成清单改为 `make 128 512`，采集参数改为 `capture plan.jsonl 32 8000 sched`，比较时也传 32。[压测明细](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1278-L1302)缺这些逐请求证据，`--extra-body` 索取 ID 也不会自动保存。定长计时只收 128 条全成功、每条 512 入和 32 出、总输出 4,096 的窗口，异常整轮单列。先比相同输出预算下的 token ID、停止原因和吞吐，再开放 EOS，复查正确率、截断、输出总量和任务完成时间。首处分叉时回到该请求前一已提交位置，比较投机接纳、padding 与采样输入。若尾延迟越界、质量下降、触发为零或样本太少，分别标记，不用平均吞吐盖过失败。

**去掉并发上限后少了两行统计。** [客户端排队时间](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L975-L985)从[发起协程前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1073-L1081)算到请求函数开始，包含调度延迟。[明细和分位数分支](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1280-L1327)中，只有给了并发上限才打印排队分位数，含排队 E2E 还要求到达率有限。两臂从明细按同一行配 `queue_times[i] + latencies[i]`，只对成功行求分位，失败单列。客户端尚未按计划产生的延迟仍需外部到达表。

</details>

## 上游与跨平台资料

### 版本和设备怎么换

先在同一台 A2 上分别跑两个原生版本，再在版本内做开关对照。换设备要重建基线。框架、算子包和后端同时变化的差值无法归给一条 PR。

<details>
<summary>固定版、升级候选和开发快照 · 检出哪两个提交</summary>

看[vLLM 年鉴](https://yearbook.vllm.ai/zh/)时区分默认异步调度（v0.14.0）和投机的异步衔接（v0.19.0）。北京时间 2027-01-01 核对的稳定版为 [Core v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0)。历史 [Ascend v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc1) 配 Core v0.35.0，950DT 验证不覆盖本页的 A2。

| 选择 | 可核的运行条件 | 第一项回归检查 |
| --- | --- | --- |
| 原有 910B2 基线 | 上节 Core `5df63a7` + Ascend `24487f4`。按[硬件映射](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/device/hardware.py#L25-L58)核 A2 与 950/A5。 | 跑一长三短，保存调度字典、输出 ID、runner 选择和编译档位。保留本组的冷启动记录。 |
| 升级候选 | [Ascend v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2) 配 [Core v0.35.0](https://github.com/vllm-project/vllm/tree/4cc0dd4cb95e7cbe783e2532778520cfda95b914)。按[该次发布](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L3-L24)使用 Python 3.12 镜像，CANN 基础镜像 `9.3.0_20261222201300` 与设备匹配的 ops-transformer `9.3.0 build 20261217`，Torch `2.13.0+cpu`、torch_npu `2.13.0.post1+dev20261216`。 | 普通文本 [worker 直接构造 V2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/worker.py#L784-L799)，不能沿用旧版强制 V1 的比较。对照 [rc2 修复](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L26-L35)，长跑 Qwen4 变长 prefill 看 HBM 是否持续增长，A2/A3 的 MegaMoE 另核空输出和 DP 同步，36 核 950DT 的 FlashMLA 先验预填充能否完成。 |
| 开发分支 | Ascend `51133d9` 的[发布对照标签](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit)为 Core `v0.36.0`，[主线验证文件](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit)另指 `49130c5`。独立的 [Core 主线抽样](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L1220-L1243)是 `051b29b`，再核对 [Core `362c923`](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/v1/core/sched/scheduler.py#L1186-L1224)，主调度器未变，分层卸载指标有更新。 |按对应 CI 锁定 Core，核对[该提交的调度分支](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/core/sched/scheduler.py#L1221-L1244)后才谈移植。本页未在 A2 验证这些组合。 |

</details>

<details>
<summary>满槽异步回载与混合 Mamba 缺块 · 回归入口和未合入实验</summary>

**升级后，满槽时能先取回 KV 吗？** 这项差异在升级候选里已经存在。[Core v0.35.0](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/v1/core/sched/scheduler.py#L1097-L1128) 有 `loads_only` 分支，[两个 CLI 参数](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/engine/arg_utils.py#L1777-L1785) `--max-num-inflight-kv-loads` 和 `--max-async-kv-loads-per-step` 分别控制在途加载总量和每步新启动量。运行 `python3 -m pytest -q tests/v1/kv_connector/unit/test_remote_prefill_lifecycle.py -k 'inflight_kv_loads or aborted_kv_load'`。在[满槽单测](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/tests/v1/kv_connector/unit/test_remote_prefill_lifecycle.py#L91-L134)中，运行槽 1 个、在途上限 2，已有 1 条本地请求，4 条远程请求中应先加载 2 条。第一条已收到 KV 仍占额度，等它进 RUNNING 后第三条才开始。用[取消用例](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/tests/v1/kv_connector/unit/test_remote_prefill_lifecycle.py#L172-L207)查中止和实际释放的时间差。

**主线新增了哪一个失败计数？** 在分层 KV 卸载中，把数据从下层搬到 CPU 时，可能在准入前就没有空间。Core `362c923` 的[旧计数](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/docs/usage/metrics.md#L157-L160)漏掉这种拒绝。[新指标](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/docs/features/kv_offloading_usage.md#L440) `vllm:kv_offload_tiering_promotion_failed_requests_total` 按原因计请求。

在 CPU 上抽取[计数方法](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/v1/kv_offload/tiering/metrics.py#L211-L242)，模拟请求和计数器。A 在准入前两次缺空间，B 准入后分配失败一次。旧计数加 1，`reason="no_space"` 加 2。若 B 另有传输失败，`transfer_error` 还会加 1。不能把两项相加当受影响的请求总数。对照[去重与取消用例](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/tests/v1/kv_offload/tiering/test_metrics.py#L412-L479)。固定版查实际暴露的指标。

记录加载启动、KV 就绪和首次执行三项。固定版[先检查运行槽](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L912-L926)，已启动的异步加载会[持块等待，暂不进 RUNNING](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1320-L1345)。[v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L1168-L1225) 和[12 月 29 日 main](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/v1/core/sched/scheduler.py#L1220-L1243)在无暂停、无本步抢占且设置 [`max_num_inflight_kv_loads`](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/config/scheduler.py#L79-L101) 时可另试满槽或预算耗尽。查 [connector 预判可异步加载的队列](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L3172-L3187)、[真实匹配和限额](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L1456-L1473)、[在途限额](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L3241-L3249)和具体 Ascend connector 的完成通知。只设每步上限无法触发。

**复验未合入的 [vLLM #78851](https://github.com/vllm-project/vllm/pull/78851)。** 在 PR 源树跑 `tests/v1/core/test_scheduler.py::test_mamba_reclaims_decode_state_before_preemption`。按[缓存条件](https://github.com/vllm-project/vllm/blob/de5122c42cef2eb6e677ade03647def48113a175/docs/features/automatic_prefix_caching.md#L34-L38)触发[运行请求缺块](https://github.com/vllm-project/vllm/blob/de5122c42cef2eb6e677ade03647def48113a175/vllm/v1/core/sched/scheduler.py#L474-L485)，查[成组回收](https://github.com/vllm-project/vllm/blob/de5122c42cef2eb6e677ade03647def48113a175/vllm/v1/core/single_type_kv_cache_manager.py#L2427-L2475)是否避开在途步骤仍将读取的状态。作者报告两组针对性测试通过，扩到调度与前缀缓存集后，CPU、CUDA 各 3 项失败，主线同样复现。

作者用同一原生构建对比主线 `a072c12` 与补丁 `de5122c`，Python 3.14.7、PyTorch 2.14.0+cu132、驱动 620.73.04，单张 32 GB RTX 5090、Qwen3.8-27B-NVFP4、16 会话随机 token。51 块时抢占 4→0、续轮命中 11/16→5/16。77 块时双方均命中 16/16。高压下两组各自续接生成文本，复测先锁续轮输入。另列的跨块取数脚本是不同负载。

</details>

<details>
<summary>切换设备代际 · Hy4-Flash 的部署约束与 GDN 检查点</summary>

Hy4-Flash 的[rc2 的教程](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/tutorials/models/HY4-Flash.md#L9-L30)仍限 950DT 验证，P/D 分离为实验性方案。[运行时校验](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/models/hy_v4_flash/model.py#L37-L74)要求 MooncakeConnectorV2 pull，PP、PCP、DCP 均为 1。[950 属于 A5](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L53-L58)。验证用的[设备](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/tutorials/models/HY4-Flash.md#L9-L13)不含 910B2。切换到 [Qwen3.8-Flash-Next](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/tutorials/models/Qwen3.8-Flash-Next.md#L13-L35) 还须对齐精度，A2/A3 为 W4A8，950DT 为 W4A8-MXFP。

历史 [v0.35.0rc1 配套 Core v0.35.0](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/user_guide/release_notes.md#L3-L5)，普通文本 [worker 直接构造 V2](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/worker/worker.py#L784-L795)。[分离部署示例](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/tutorials/models/HY4-Flash.md#L610-L621)的 P 用 NONE，D 用 FULL_DECODE_ONLY。[该版校验](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/models/hy_v4_flash/model.py#L37-L73)和[旧主线快照 `3f89025`](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/models/hy_v4_flash/model.py#L39-L70)拒绝其他图模式，未强制 eager 时还要求 FP8 KV。复查旧主线先[核对配套的 Core 提交 15ed2a4](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/.github/vllm-main-verified.commit)。

**为什么跨检查点会多跑一轮 forward？** 区分引擎为了保存可复用状态而截断请求，与算子内部处理一个 chunk 的长度。首选已经支持的 BF16 GDN 模型，固定 APC、`align`、K/V 头维均为 128、PCP=1、无 ubatching。只切换 `--additional-config '{"gdn_internal_prefill_checkpoints":true}'`，先检查所有相关层都能导出。

- [rc2 的实验开关](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/configuration/additional_config.md#L542-L559)默认关闭。[初始化](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/gdn_checkpoint.py#L15-L44)遇到 KV 传输就保留原调度切分。合格的本地预填充使用 Triton 导出状态。
- 12 月 31 日合入的 [Ascend #25596](https://github.com/vllm-project/vllm-ascend/pull/25596) 在[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/configuration/additional_config.md#L611-L628)把 FLA 分割计划放在[每批的元数据构造](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn_attn_builder.py#L718-L738)。核对[硬件、算子和宿主页表接口](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn.py#L203-L211)及[实际调用](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn.py#L1463-L1499)。A2/A3 走 CHUNK64，A5 走 [CHUNK32](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/device/device_op.py#L2451-L2464)。这是内核分块，不是 scheduler 的 32-token 上限。缺 FLA 能力时本地或 A2/A3 合格 P 端可走 Triton，A5 P 端保留调度切分。[P 端准入](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/gdn_checkpoint.py#L16-L74)还要求非池化、非逐层、eager 的 MooncakeConnectorV2 producer、保留间隔 0、PCP=DCP=1 等条件。
- 先看[不支持的 P/D 配置与 CHUNK32 用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/test_gdn_checkpoint_dispatch.py#L157-L238)。已具备 A5 设备条件再按[单卡 roundtrip](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/one_card/test_gdn_checkpoint_states.py#L313-L336) 构造长度 145、偏移 128 的行，对照偏移为 0 或行末的行。[规划器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn_attn_builder.py#L182-L205)只为内部切点生成第二段。记录实际 forward 次数、状态页写回、从缓存恢复后的尾段输出和下一次命中。检查点页缺失、越界或元数据不全分别处理，不能把抛错记成回退成功。

</details>

### 升级后容易跑错的三个用例

满槽时看外部命中增量，投机时核对额外输入行，流式续轮要查是否回滚了被丢弃的输入块。

<details>
<summary>三个回归测试的参数、预期读数与适用设备</summary>

各在表中指定的源树根目录运行 `python3 -m pytest -q` 加下列参数。先核对仓库版本与测试依赖。涉及真实模型的用例只在有设备的实验环境执行。

| 要分辨的现象 | 参数与预期 | 哪个版本容易误判 |
| --- | --- | --- |
| 有 KV 回载，实际却把提示全算了 | [Core `051b29b` 的设备用例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_kv_load_admission_e2e.py#L14-L70) `tests/v1/core/test_kv_load_admission_e2e.py`。OffloadingConnector 用 64 MiB CPU 缓存，eager、ngram 16、块长 16、可用 15 块、上下文 240，输入 232。先跑一次并重置引擎内的前缀缓存，重发时须既得到 4 个输出 token，又见外部命中增量 224。 | [v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L1628-L1639) 对异步回载另留投机块。主线由[调度器](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L1658-L1691)把首个解码步需求交给[分配器](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/kv_cache_manager.py#L763-L782)，先受模型长度限制，再扣其他预留。末块仍有空间时，不该因多预留而错失回载。 |
| DP 分离部署，调度预算没满就停下 | [Ascend `51133d9`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/core/test_dyntra_lb_scheduler.py#L2109-L2172) `tests/ut/core/test_dyntra_lb_scheduler.py -k 'input_budget or decode_progress_after_async_kv_load'`。总输入 32，投机 3。8 条运行请求，独立草稿模型排 6×4+1 个目标 token，另 7 个草稿槽。MTP 可排 8×4。纯异步取回先不占执行行，下一步才查宽度。 | [rc2 的 DyntraLB](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/core/dyntra_lb_scheduler.py#L444-L462) 还未像[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/dyntra_lb_scheduler.py#L466-L475)那样另列输入额度。设备复核先查[已选 DyntraLB](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/platform.py#L1281-L1293)及[单机多 DP 的 D 端约束](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/platform.py#L1481-L1505)。抢占时另核[归还输入和草稿槽](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/dyntra_lb_scheduler.py#L659-L668)。 |
| 流式续轮触发排队 token 上限 | [Core `051b29b` 前端用例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/engine/test_output_processor.py#L1857-L1906) `tests/v1/engine/test_output_processor.py -k 'streaming_input_dropped_chunk or streaming_input_prompt_keeps'`。中间块正常时末轮 prompt 长 8，中间块被丢弃时长 5。 | [v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/engine/output_processor.py#L261-L278) 前端只叠加输入。主线按[已接收的上轮输出保留除末 token 外的部分](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/output_processor.py#L266-L307)，遇到空 `LENGTH` 还回滚。排查限额要同时保存各轮输入、已提交输出和丢弃标志。 |

</details>

### 会话与程序准入

**让一轮工具等待跨过 TTL。** 固定初次绑定、两轮输入和工具结果，在 `program_id` 下区分 `step_id / request_id / attempt`。记录上一轮流结束、工具开始与结束、下轮就绪、发出、放行、首字和完成。确认是否真的暂停，用同一组请求在无竞争和有另一个 Program 等位时各跑一遍。

| 结果 | 接下来查什么 |
|---|---|
| B 先获席，A 返回后等位 | 查 TTL 到期时 A 的在途数、暂停事件和候选 rank。若尚未暂停，核对容量重检与上下文增长。 |
| A 获席却全量重算 | 核对命中的实际块、续轮输入哈希与落点。原 rank 绑定、Router 席位、引擎运行槽和 KV 驻留各自记录。 |
| 每轮首字变快，整条任务变慢 | 按相同工具依赖重放再放开真实工具。工具时长、重试、并行分支和答案质量分开记，并行区间按关键路径核算。 |

<details>
<summary>绑定、准入与 TTL 逐项对照 · Router 版本、诊断字段和 P/D 故障</summary>

对照[工业页的程序准入路径](industry.md#vllm-router-的-program-准入与续轮)。[vLLM-Router v0.1.18.1](https://github.com/vllm-project/router/blob/v0.1.18.1/docs/program_scheduling/program-scheduling.md#L3-L14) 先分带与不带 `vllm_xargs.agentic_context` 两组。[12 月 28 日合入的 #797](https://github.com/vllm-project/router/pull/797) 的 [gRPC 的 `--policy kv_aware` 路径](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/docs/program_scheduling/program-scheduling.md#L77-L97) 需容量优先与 KV 亲和。并发争最后一个名额时，在[提交绑定](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/src/admission/capacity.rs#L117-L153)处复查队首、拓扑版本与容量。

混部按[TTL 到期](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/src/admission/scheduler_lifecycle.rs#L649-L681)和[交还空闲席位，在原绑定上排队](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/docs/program_scheduling/program-scheduling.md#L326-L334)分组。`binding_only` 对照须[同时换回旧绑定策略](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/src/config/validation.rs#L155-L171)。[静态 gRPC P/D](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/docs/program_scheduling/pd-program-scheduling.md#L70-L118) 检查 NIXL pull、D 绑定、P 重选。HTTP warm remote 按 [#814](https://github.com/vllm-project/router/pull/814) 对照仅 D 的 `LocalAppend` 与转远程两组。后者在[申请 P 许可前](https://github.com/vllm-project/router/blob/50e12f79b79fa37aa160adf60fd08efa96ad2c2f/src/routers/http/pd_warm_remote/turn.rs#L284-L308)和拿到许可后各查一次，若 P 不可用应核[返回 503](https://github.com/vllm-project/router/blob/50e12f79b79fa37aa160adf60fd08efa96ad2c2f/docs/program_scheduling/pd-program-scheduling.md#L208-L221)。另记 cold 路径排队。

**在 [Router v0.2.0](https://github.com/vllm-project/router/releases/tag/v0.2.0) 做一组可归因的复验。** 按[启动示例](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/program-scheduling.md#L42-L92)先选普通混部，固定 worker、模型、路由和初次绑定方式。不要混用这里的 `cache_aware` 亲和性实验与上面 gRPC 容量优先方案。

1. 原生 `--policy cache_aware`，然后加 `--enable-program-scheduling --program-scheduling-config-json '{"binding_only":true}'` 看纯亲和性，再把 `binding_only` 改成 `false` 观察完整准入。确认首轮与续轮携带[同一个 program_id、不同 request_id，step_id 递增](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/program-scheduling.md#L161-L197)，明确终轮才置 [`expected_resume=false`](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/agent-integration.md#L101-L123)。另送一条缺少元数据的请求，确认仍走原生路由。
2. 打开 [`/scheduling/diagnostics`](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/program-scheduling.md#L100-L111)。对齐 `program_admit`、`program_pause`、目标 rank、`observation_fresh` 和 `capacity_accounting_source`。容量观测滞后超过三次轮询会退回 Router 账本，需单列。并发争最后一个席位时检查 [commit_binding](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/admission/capacity.rs#L116-L153)，别把候选打分当成最终选址。
3. 保持完整准入。按 [C0 对照](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/ascend-a3-deepseek-v4-flash.md#L98-L120)只把每次请求的 `kv_retention_ttl_seconds` 从省略改到 0，按 attempt 确认前者实际设置了正 TTL、后者来源为 `request_hint`。分别让工具在到期前后返回，[核实到期时无在途请求](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/admission/scheduler_lifecycle.rs#L649-L667)。比较等候、原 rank 复用、实际缓存命中和任务完成时间。单独在 HTTP P/D 试验中撤去可用 P，观察[远程请求申请许可前复查](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/routers/http/pd_warm_remote/turn.rs#L292-L304)与仅用 D 的请求。

</details>

<details>
<summary>真实工具链 · 更多任务跑完，P95 仍被超时占据</summary>

**真实工具链的边界。** Router 团队的 [Ascend A3 示例](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/ascend-a3-deepseek-v4-flash.md#L1-L20)用 JiuwenSwarm 调 DeepSeek V4 Flash，给出的拓扑为一个 worker、TP4 × 内部 DP4。相同顺序的 256 个 SWE-bench 任务，最多 128 个并发，每任务超时 7,200 s。[原生与 TTL 两次运行](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/ascend-a3-deepseek-v4-flash.md#L178-L190)的客户端拿到并发槽后平均耗时 4,325.22→3,665.82 s，包含失败和超时，完成 158→180 个。P95 仍为 7,217.03→7,217.97 s，因为两边超时均超过 5%。[实际输入量不同](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/ascend-a3-deepseek-v4-flash.md#L140-L150)，工具路径也会变。这里缺同轮纯亲和性与 C0 结果，不能把这 15.25% 全归给 TTL。任务跑完也不代表补丁通过评测。公开表未锁定这两轮的完整引擎构建和精度，不能拿来估计 910B2 收益。

</details>

### 对照 Router、SMG 和 Dynamo

先选比较对象。要测路由，用同一 vLLM worker，更换前端并检查轨迹摘要。要测后端准入，固定单 rank，只改变首 token 前名额。

<details>
<summary>三套前端的同负载测试 · 服务拓扑、控制请求与两个吞吐分母</summary>

[Router #798](https://github.com/vllm-project/router/pull/798) 在 `v0.2.0` 发布后才合入。用[含测试的提交](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/e2e/perf/router_policy/README.md#L325-L361) `2492f96`。这是三套路由前端配 vLLM worker 的同负载验证入口，SMG 经 Python vLLM gRPC servicer，不能把它当成 SGLang 推理后端的跑分。官方 nightly 为三组各用隔离的四张 L4、Qwen3-4B-Instruct-2507、每 worker 12 GiB GPU KV、eager、16-token 块。锁定 CI 镜像内的 vLLM 版本后，在各自新环境的 Router 根目录选一组运行。

```bash
testfile=tests/python/e2e/perf/router_policy/test_router_policy_scenarios.py
python3 -m pytest -sv "$testfile" --program
# 另开独立环境。再换一个新环境把 smg 改成 dynamo
competitor=smg
bash tests/python/e2e/perf/router_policy/competitors/install.sh "$competitor"
python3 -m pytest -sv "$testfile" --competitor "$competitor"
```

- [混部](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/e2e/perf/router_policy/cases/pd_merge_program_kv_aware.json)四 worker、64 请求、每目标最多 2 个 Program。[分离](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/e2e/perf/router_policy/cases/pd_disagg_program_kv_aware.json)是 2P2D、NIXL、34 请求、每目标 4 个 Program。均为两波、每波 8 个 session，Router 的请求保留时间为 2 s。只在同一拓扑内比，核对 `trace_sha256`、`sample_seed`、`gap_scale`、`max_inflight`。沿[校验用例](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/unit/test_router_policy_log_summary.py#L1527-L1550)取 dispatch 数、TTL、stored KV 事件与 placement lookup，缺一项就先查是否走到了目标策略。
- [生成速率](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/e2e/perf/router_policy/log_summary.py#L645-L684)是请求输出量除以从第一次生成开始至最后一次生成回复的时间，含两波间等待。[全回放速率](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/e2e/perf/router_policy/log_summary.py#L761-L778)还要覆盖 Dynamo 最后一次 `session-final`。每个 session × actor 须各有一次成功收尾。[缺失、重复、身份错误或失败](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/e2e/perf/router_policy/log_summary.py#L438-L490)会让控制请求计数和全回放速率为空。若控制数正确但缺结束时间，保留计数，速率仍为空。[计时单测](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/unit/test_router_policy_log_summary.py#L1482-L1525)里两次生成到第 6 秒结束，控制回复到第 8 秒，两个分母分别为 6 和 8。不能把空值补成零或沿用生成速率。
- `worker_requests` 包含到引擎的成功重试和控制调用。[SMG 的命中比例](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/e2e/perf/router_policy/README.md#L379-L391)按预填充 worker 计数增量汇总。其他分支还要看[是否直接读 after 快照](https://github.com/vllm-project/router/blob/2492f96a60966fb2104456655c3d656c46c0ce12/tests/python/e2e/perf/router_policy/log_summary.py#L651-L676)，跨进程复用时统一起止边界。提交中的计时和控制覆盖用例已在 CPU 上抽出核对，未跑四卡 nightly。

</details>

<details>
<summary>Dynamo Rust 准入测试与 SGLang 动态上限</summary>

**单测 Dynamo 后端准入。** 在[有 gate 的 worker](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/docs/fern/pages/kubernetes/fault-tolerance/admission-control.md#L8-L33) 上设 `DYN_BACKEND_ADMISSION_ENGINE_REQUEST_LIMIT=2`、`DYN_BACKEND_ADMISSION_ENGINE_REQUEST_WAITING_LIMIT=1`、`DYN_BACKEND_ADMISSION_REQUEST_QUEUE_LIMIT=4`，固定单 rank。配好构建依赖后跑 `cargo test -p dynamo-backend-common the_first_token_admits_a_queued_request_while_its_stream_continues`。在 [Rust 单测](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/lib/backends/common/src/admission_gate.rs#L5034-L5068)中先只报元数据，再发首个生成 token。三元组（引擎内、等首 token、外部排队）应从 `(1,1,1)` 变到 `(2,1,0)`。第二条获准时第一条流尚未关闭。

另设外部队列为 0 验超载，默认 HTTP 529。取消一条流检查[许可归还](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/lib/backends/common/src/admission_gate.rs#L1973-L1988)。只配正队长且不设引擎限制会令有 gate 的 worker 启动失败。RawEngine 不走此 gate。多 rank 还要分清[指定 rank 和无指定 rank 的共同容量](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/docs/fern/pages/developer-guide/knowledge-base/concepts/fault-tolerance/admission-control-architecture.md#L84-L99)，不能拿前端 503 直接做等价计数。

**换成 SGLang 引擎。** 按 [v1.0.1 的准入上限](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/managers/scheduler.py#L5165-L5184)和[主线实现](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/managers/scheduler.py#L5732-L5751)，在 attention-DP=4、每 rank 启动上限 8、无 PP 时，在已获授权的测试实例上向 [`/set_internal_state`](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/entrypoints/http_server.py#L976-L983) 提交 `{"server_args":{"max_running_requests_cap":10}}`。各 rank 取 `min(8,max(1,10//4))=2`。先有 6 条在跑时看自然排空，调回 `null` 解除上限并查[批满标志清除](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/managers/scheduler_components/internal_state.py#L188-L199)。全局填 1 时每 rank 仍保留 1。[PP>1 拒绝设置该动态值](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/managers/scheduler_components/internal_state.py#L233-L254)。比对[启动容量](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/managers/scheduler_components/internal_state.py#L72-L82)和 [`/v1/loads`](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/entrypoints/v1_loads.py#L111-L140) 里[当前上限](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/managers/scheduler_components/load_inquirer.py#L332-L345)，再量等待与 TTFT。

</details>

### 其他系统怎样排除误因

429、离线步耗时和代理吞吐来自三个观测点。先选一处能反映具体决策的记录。

<details>
<summary>方舟接口、DeepInfer 离线重叠、M* 回传与网关选路</summary>

**火山方舟的 429 落在哪一层？** 按[错误码](https://docs.volcengine.com/docs/ark/error-codes?lang=zh)从已有脱敏回执分开统计 `RateLimitExceeded.EndpointTPMExceeded`、`ModelAccountTpmRateLimitExceeded` 和 `RequestBurstTooFast`。[前两者的限制范围不同](https://docs.volcengine.com/docs/ark/traffic-burst-handling-best-practices?lang=zh)。[模型限流会预扣输入与输出额度](https://docs.volcengine.com/docs/ark/modelark-faq?lang=zh)，仅看完成请求的 token 数会少算当时占用。按模型、接入点和时间窗对齐请求长度、拒绝及退避，最终按逻辑请求去重。公开接口没有逐步调度记录，不能从 429 推断某个引擎的 KV 耗尽或抢占。

**DeepSeek DeepInfer 的离线步间重叠。** 在符合其硬件要求且已有本地权重的独立环境，按[离线示例](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L75-L85)设 `DEEPINFER_MODEL_DIR`，保持 [EP、DP、CP](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/offline_inference.py#L8-L28)、输入、NextN 与采样不变，分别以 [`DEEPINFER_ZERO_OVERHEAD_SCHEDULING=0` 和 `1`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/engine/arg_utils.py#L48-L55) 运行 `python examples/offline_inference.py`。按[部署问答](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L326-L335)和 [worker](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/worker.py#L123-L162) 标出本轮 forward、上轮结算、长度修正同步和本轮 sampling。[关闭时本轮等待](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/worker.py#L188-L197)，开启后[取消在途 prefill 仍要排空写入](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/engine/llm_engine.py#L677-L684)。用相同输出看设备空洞。另一个 [benchmark](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/README.md#L83-L93) 按草稿全部接受折算 decode 吞吐，profile 片段还会拼接，不能据此复原生产准入、跨阶段时间线或实际交付 token/s。

**回传慢时先测提交开销。** 按 [M* #1788](https://github.com/mstar-project/mstar/pull/1788) 中的[三次与两次启动记录](industry.md#source-lab-follow-a-batch-not-just-the-token-budget)，逐次核对发起数、失败数和成功回复的输出 token。比较[异步读取器直接向线程池提交任务](https://github.com/mstar-project/mstar/blob/eac63ab1c4be2dab3caf4bd3be4c1c5c5f4df78d/mstar/communication/tensors.py#L397-L408)前后的 16 路与 64 路负载，保留 16 路无提升和 64 路失败 57/768→0/512 的差异。这项实验回传逐 token 张量，不能代替 P/D 的 KV 带宽测量。

**先确定能并行的工作。** 对照[完整任务的执行边界](industry.md#按完整任务比较延迟和吞吐)，按 [Grape](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap251.html) 固定 TaskFlow 和工具返回时刻，记每步可运行的微任务数。按 [CoreFlow](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap104.html) 另记分区排队、缓存位置与跨区搬运。用顺序工具链检查没有可展开分支时的代价。

**把策略名和实际打分分开记。** 对照[网关的选路条件](industry.md#nvidiaray-serve-与其他网关的准入时刻)，按 [AIBrix #4085](https://github.com/vllm-project/aibrix/pull/4085) 验证 `throughput` 是否[映射到负载均衡](https://github.com/vllm-project/aibrix/blob/2ceb82339f257549048425395b016c761b9454e8/pkg/plugins/gateway/algorithms/router.go#L770-L771)。突增请求量时固定[过去一天的每请求平均 token 数](https://github.com/vllm-project/aibrix/blob/2ceb82339f257549048425395b016c761b9454e8/pkg/plugins/gateway/algorithms/load_balance.go#L41-L46)，分别重放[双 Pod 单测](https://github.com/vllm-project/aibrix/blob/2ceb82339f257549048425395b016c761b9454e8/pkg/plugins/gateway/algorithms/load_balance_test.go#L95-L130)中的单策略和自动混合两种情况，检查是否对同一信号加权两次。选中较空闲的 Pod 无法证明集群吞吐提高。

</details>

## 组织资源 · 公开 MOD

[分块与捕图](#分块与捕图的实证) · [执行与拷贝](#批执行里的复制切片与图) · [RIDE SDK](#首字后再放行) · [程序窗口](#多轮程序的放行与代价) · [部署与路由](#副本路由与抢占) · [共享 P](#在线与离线竞争同一台-p) · [StateAxis](#stateaxis-的调度与状态生命周期)

**一次只改一个决定。** 先确认宿主、版本和配置，再查触发次数、真正改选的次数、执行代价和最终达标率。安装、触发、改选和服务改善须分别举证。

### 分块与捕图的实证

在 910B2 上，历史小模型把阈值从 0 改到 224，短请求首字更早，整批却慢 2.02%。移到 R10 的 35B 负载，C4 短请求首字 P50 反而增加 26.32%。复测先确认实际首块边界与竞争步。

<details>
<summary>Prefill Admission 与 Graph Coverage · 配置、执行协议和输出分叉</summary>

| 调度决定 | 公开项目 | 该观察什么 |
| --- | --- | --- |
| 谁能插入当前步 | [Prefill Admission](https://github.com/vLLM-HUST/vllm-hust-prefill-admission/blob/3ed43319727eb861c44b831c6a52ec260946a466/README.md#L37-L49) · [配置入口](https://github.com/vLLM-HUST/vllm-hust-prefill-admission/blob/3ed43319727eb861c44b831c6a52ec260946a466/src/traceloom_prefill_admission/__init__.py#L14-L35) | 910B2、Qwen3-0.6B FP16 TP1，宿主 `0fc695f` / `f4a08bd`，关前缀缓存，五对独立进程。2048-token 长提示后 50 ms 到三条 8-token 提示，各出 32。总预算 256、阈值 0→224，[短请求首字 126.75→40.34 ms，整批反慢 2.02%](https://github.com/vLLM-HUST/vllm-hust-prefill-admission/blob/3ed43319727eb861c44b831c6a52ec260946a466/evidence/result.json#L7-L21)。[R10 原生阈值移植](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/r10-unintegrated-mods-20261124/summary.json#L203-L238)换用 [Qwen3.5-35B-A3B BF16 TP2](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/r10-unintegrated-mods-20261124/summary.json#L4-L12)，预算 4096、阈值 0→3072，[C4 短请求首字 P50 增 26.32%](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/r10-unintegrated-mods-20261124/summary.json#L93-L119)。首块对齐仅有 CPU 回放，待查逐步设备记录。 |
| 多捕几档图 | [Graph Coverage](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/README.md#L37-L45) · [配置入口](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/src/traceloom_graph_coverage/__init__.py#L14-L38) | 同一历史小模型平台，四条 8/48/96/160-token 提示同时到达，各出 16。固定步预算 32，捕获档从 1/2/4 增加 8/16/32，[整批中位 978.66→420.66 ms](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/evidence/result.json#L80-L86)。此包与上一项都须在创建引擎前调用 `configure(..., enabled=True)`。换宿主要重测捕图开销和[输出一致性](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/r10-graph30-03290-trace-20261125/summary.json#L2-L40)。R10 [MMLU-Pro 单题跟踪](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/r10-graph30-03290-trace-20261125/summary.json#L101-L106)中两臂同为 30 个实际输入行，重放 40/30 行时第 17 个输出 token 分叉，当步投机接纳边界也不同，无法单独归因。 |

**先验配置。** 在两个项目各自的固定源码目录分别运行。只依赖 Python。本页已用 CPU 核对这些配置变换和拒绝条件。

```bash
# Prefill Admission
PYTHONPATH=src python3 -c 'import json; from traceloom_prefill_admission import configure; print(configure(json.load(open("examples/base.json")), enabled=True))'
# Graph Coverage
PYTHONPATH=src python3 -c 'import json; from traceloom_graph_coverage import configure; print(configure(json.load(open("examples/base.json")), enabled=True))'
```

- 返回的是新参数字典，须交给创建引擎的代码。安装后或省略 `enabled` 时原值不变。[第一份输入](https://github.com/vLLM-HUST/vllm-hust-prefill-admission/blob/3ed43319727eb861c44b831c6a52ec260946a466/examples/base.json)须保留 1 至 256 的二次幂捕获档、上下文至少 2080。只看阈值是否变成 224。[第二份输入](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/examples/base.json)由 32 或 128 的预算生成到该上限的二次幂列表。本例用 32。A 组手工设 `[1,2,4]`，B 组从未指定尺寸的原始字典生成，直接喂入 A 组列表会报冲突。两包分别试 `enforce_eager=True`、开启前缀缓存或预置 `[1,2,4]` 都应报 `ValueError`。
- [分块协议](https://github.com/vLLM-HUST/vllm-hust-prefill-admission/blob/3ed43319727eb861c44b831c6a52ec260946a466/evidence/protocol.json)和[捕图协议](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/evidence/protocol.json)均为历史观察补丁环境，TorchNPU 2.10.0.post4、异步调度、图执行。分块实验每进程预热 2 批、计时 6 批，捕图实验预热 1 批、计时 8 批。两臂合计各 60、80 批，按进程中位数配对，非 profiler 测量，对应输出 token 一致。改用本页 HTTP 探针时开始计时的位置已变，不能直接追认历史毫秒数。
- **移植为什么失败？** [R10 `2026.11.21.10`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/r10-unintegrated-mods-20261124/summary.json#L4-L12) 为双 910B2、FULL、MTP2。36 槽、开前缀缓存、预算 4096 任何一项都与第一包冲突。[移植用原生 CLI](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/r10-unintegrated-mods-20261124/summary.json#L203-L238)。长请求领先 100 ms，各出 48，C1、[C4 一长三短](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/r10-unintegrated-mods-20261124/summary.json#L93-L144)、[C8 两长六短](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/r10-unintegrated-mods-20261124/summary.json#L147-L198) 分组，各 5 批，每臂同卡一次服务。65/65 条输出 ID 一致，C4、C8 整批中位分别慢 11.31%、20.31%，C8 短请求首字 P50 只降 0.32%。先查真正有竞争的步是否早于首个块边界。
- **另一次分叉**来自 [R10 `2026.11.24.10`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/r10-graph30-03290-trace-20261125/summary.json#L2-L40)，BF16 TP2、MTP2、FULL 3072，题 03290 加 9 条背景请求，上限 8192。原生与加档时该步之前已计算位置分别为 1588 和 1589。复查上一步的接纳与提交记录后，才有条件讨论同一数值输入下的图差异。

</details>

### 批执行里的复制、切片与图

MuxPD 的 12 组对照中，最大输出间隔的 P99 全部下降，TTFT P99 却有 8 组升高。Exact-Chunk 的 Terminal 自然停机组更早结束，输出量也减少，输出吞吐下降 2.89%。分别核对首次出字、流间隔与交付总量。

<details>
<summary>qsl-reuse、MuxPD 和 Exact-Chunk · 历史宿主与逐请求复算</summary>

| 调度决定 | 公开项目 | 该观察什么 |
| --- | --- | --- |
| 能省几次复制 | [Runtime Micro-optimizations](https://github.com/vLLM-HUST/vllm-hust-runtime-micro-optimizations/blob/85ed61a28d32f3e5057a4324cf7160103590928f/README.md#L22-L47) · [qsl-reuse](https://github.com/vLLM-HUST/vllm-hust-runtime-micro-optimizations/blob/85ed61a28d32f3e5057a4324cf7160103590928f/src/vllm_hust_runtime_micro_optimizations/__init__.py#L98-L131) | 指定 Ascend 元数据构造器、PCP=DCP=PP=1、无投机、单请求单 token 且两端均为连续的两元素 int32 才能复用。每命中一次省 8 B，其他情况仍复制。核对 `reused` 和 `native_copies`。[Qwen3.5-35B-A3B BF16 TP2 三对组合实测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/ecosystem.json#L4011-L4017)吞吐几何汇总 +0.043%，无法单独归因。 |
| 按层切片能否减少停顿 | [MuxPD](https://github.com/vLLM-HUST/vllm-ascend-MuxPD-hust/blob/97bfb26237cfe725f96eaa6d8b43fb3954974ab2/scripts/serve-qwen35-muxwise.sh#L2-L18) · [wl38 启动配置](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/muxpd/ENVIRONMENT.md#L38-L48) · [逐请求复算](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/muxpd/recompute.py#L71-L148) | MuxPD 每片推进 4 层 prefill，独立解码用 FULL_DECODE_ONLY。V1 异步，按归档将最大捕获档从脚本的 8 调至 16。Ascend、Qwen3.5-35B-A3B BF16，[每臂一次，MuxPD 在先](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/muxpd/recompute.py#L25-L31)，[原生→MuxPD](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/muxpd/README.md#L38-L74) 的 TP2 2wiki 联合达标 10/229→128/229，TP4 docchat 却为 147/181→125/181。[从计划到达计 TTFT](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/muxpd/README.md#L83-L91)（短请求 ≤1 s，长请求 ≤3 s），另需 TPOT ≤100 ms、最大非空 SSE 间隔 ≤500 ms。TP2 2wiki 两臂[事件数异于 token 数](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/muxpd/README.md#L98-L107)的请求分别有 55、57 条。 |
| 满预算混合步怎样复用图 | [Exact-Chunk 公开记录](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/exact-chunk-20261220/README.md#L3-L25) · [宿主版本](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/exact-chunk-20261220/summary.json#L5-L10) · [复算](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/exact-chunk-20261220/recompute.py#L90-L112) | 在固定版上另加实验实现。双 910B2、Qwen3.5-35B-A3B BF16 TP2/EP、MTP4 + AIV、关前缀缓存。[MRv2 目标端](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/exact-chunk-20261220/README.md#L48-L52)只捕获并分派无额外补位的 4096-token 满预算 PIECEWISE 图，草稿仍走解码图。R19 Terminal 六组 C8，每条输出 96 token，墙钟较常规解码图减少 11.61%，较已捕图但关闭分派减少 21.22%（均不含启动）。每卡捕图内存 0.44→1.07 GiB、捕图时间 9→22 s。[R20 自然停机](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/exact-chunk-20261220/README.md#L29-L52)输出 30806→27623 token，墙钟短 7.67%，输出吞吐反降 2.89%。0.2.1rc1 待另测。 |

1. **复制。** 只在[匹配宿主](https://github.com/vLLM-HUST/vllm-hust-runtime-micro-optimizations/blob/85ed61a28d32f3e5057a4324cf7160103590928f/README.md#L22-L47)先跑 `python tools/check_host_contract.py /path/to/vllm-ascend-hust`。用 `VLLM_HUST_RUNTIME_MICRO_OPTIMIZATIONS=qsl-reuse` 单独启用，按 rank 留下 `VLLM_HUST_RUNTIME_MICRO_RECEIPT` 的安装和首次触发记录，再以多请求步核查原生复制。[历史三项组合](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/ecosystem.json#L4010-L4017)另有 empty-padding 和 residual-scale。双 910B2 三对独立进程交替，吞吐变化 +0.841%、−0.494%、−0.213%，210 条配对输出和推理哈希一致。公开摘要未给出足以外推的负载分布。不能据此给本次单项或新宿主定收益。同理，[Split-Batch](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/README.md#L1-L6) 的根规划器标为 `import_only`，不能作为已能启用的双流调度器。
2. **切片。** [wl38 最终参数](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/muxpd/ENVIRONMENT.md#L38-L51)两臂均开 EP、seed 0，禁前缀缓存，序列 16，上下文和步预算均为 16384，图档 1/2/4/8/16。[历史卡号不能恢复完整 SKU、驱动与固件](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/muxpd/ENVIRONMENT.md#L57-L65)。原生按 token 分块，候选允许整条 prefill，调度器和 worker 也变了。[2wiki](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/muxpd/README.md#L76-L90) 用 seed 38、120 s Poisson、1.6 req/s，45 条 LongBench 2wikimqa 加 184 条 OASST1。固定输出、忽略 EOS，不评问答。按非空文本事件计算 TPOT，即首末事件之差除以 `输出 token 数 − 1`，相邻事件另算最长间隔。失败进分母，服务速率算到最后一次成功事件。对照[六种流量](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/muxpd/README.md#L35-L55)中 `wl-docchat-r1.3` 的 TP4 退化。12 组的间隔 P99 都降，TTFT P99 却有 8 组升高。
3. **图。** [R19 计时](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/exact-chunk-20261220/README.md#L12-L25)用全部 48 条 Terminal 输入。两行共享一个实验臂，按六组总墙钟分别算节时。关闭分派仍付捕获开销。环境为 CANN 9.2.1、容量 16、上下文 20480。[R20 自然结束](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/exact-chunk-20261220/README.md#L27-L52)每臂一次启动，C8、输出上限 2048，每负载跑两轮。Terminal-Bench 2.1 每轮 48 条。SWE-bench Pro 每轮 64 条，输出 14470→16378，输出速率 131.67→155.46 token/s，截断 3→4。两种负载均未执行工具或判题。先按阶段统计实际命中的满步数，启动时间另报，别叠加节时率。

复现前核对版本。[R20 用 0.2.0，0.2.1rc1 待另测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/ecosystem.json#L5826-L5827)。

</details>

<details>
<summary>SGLang Prepared Dispatch · 安装检查、变长批与恢复</summary>

**换 SGLang 看同一类主机开销。** [Prepared Dispatch](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/README.md#L3-L45) 将图更新的固定 FIA 参数预备好，只把变化的 KV 长度交给已注册的 C++ 分派器。独立检出 SGLang 0.5.23 `297e54f`、Torch 2.10.0+cpu、TorchNPU 2.10.0.post6。安装 MOD 后只在专用源码副本执行 `traceloom-prepared-dispatch mount /path/to/sglang-mod --with-batch-copy`，设独立 `TRACELOOM_PREPARED_DISPATCH_BUILD` 目录，再分别执行同一 CLI 的 `build` 和 `check`。两个组均保留 batch-copy。只在候选进程设置 `TRACELOOM_PREPARED_DISPATCH_ENABLE=1`。

- [诊断](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/README.md#L47-L79)开 `TRACELOOM_PREPARED_DISPATCH_EVIDENCE=1` 和 `TRACELOOM_PREPARED_DISPATCH_METADATA_GUARD=1`。核对每个 worker 安装、图准备、首次执行三份记录。按[协议](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/evidence/protocol.json)另跑 B2 和 3→2→1 的变长活跃批，核 28 个 FIA 的实时 KV 长度。动态参数超出约定、源码不匹配或 ABI 错误均停止。`TRACELOOM_PREPARED_DISPATCH_KILL_SWITCH=1` 重启可退回复制基线，完整恢复须停机后 `unmount`。
- [历史核心实现](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/docs/EVIDENCE.md#L3-L35)在 910B2/CANN 9.1、Qwen3-0.6B BF16 TP1、图档 1/2/4/8、B5、128 入 64 出、温度 0、忽略 EOS、返回 logprob 下，用 AB/BA/BA/AB 共八个独立进程，各预热 2 批、正式 6 批，关闭诊断。240 条请求、15360 个输出 token 的 ID、top1 与 logprob 一致。吞吐比中位数 1.0935。打包后的适配器未在设备重新验收。

</details>

### 首字后再放行

**先跑五项 RIDE CPU 测试。** 在空目录检出 [RIDE `babba3b`](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/src/ride/sdk/streaming.py#L7-L62)。[RIDE #22](https://github.com/vLLM-HUST/ride/pull/22) 把首字的判定留给调用方。首个非空内容到来时调用 `mark()` 释放 prefill 额度，流租约仍保留到上游关闭。

```bash
git init -q ride
git -C ride fetch --depth=1 https://github.com/vLLM-HUST/ride.git babba3b4a2cc9c30eda9a55367a52940cd1dc023
git -C ride checkout --detach FETCH_HEAD
cd ride
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_streaming_admission.py' -v
```

五项均通过。先读 `test_queue_cancel_close_and_reuse`。只有一个 prefill 名额时，A 进场，B、C、D 等待。取消 B，A 调 `mark()` 后，C、D 按序进入。再把 `mark()` 提前到空角色块，观察 C 是否过早获准。

<details>
<summary>SDK 配置、取消与回滚 · 另查 24→16 限流的四组质量对照</summary>

- [`StreamAdmission`](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/src/ride/sdk/streaming.py#L26-L62) 在一个事件循环里管理一个副本。在 `async with policy.stream(key) as (_, mark)` 前开始计时。空角色块不调用 `mark()`。若当前有 `d` 条已出字的在途流，可用总槽为 `min(limit, d + min(maximum, initial + d // step))`。收缩时不撤销已有流，退出时先调槽数再归还租约，防止多放一个。
- [C24 示例](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/examples/c24_admission.py#L1-L54) 中 `c24(ramp=True, isolated=True, templates=[...])` 要预审本次全部模板。限专用单副本、qwen3.5-9b、流式、温度 0、无思考、忽略 EOS、固定输出 256。起始 6 个 prefill 名额，每多一条 decode 加 1，最多 11，总量 ≤24。未知或混合模板启动时保持 FIFO。启动后才出现不合格请求则抛错，停发、排空后换策略。别改写业务请求来满足测试条件。
- 用[取消和重入测试](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/tests/test_streaming_admission.py#L23-L93)看三处。取消队首后剩余请求仍应按序。重复或迟到的 `mark()` 应报错。断流后租约归零且 ID 可重用。对照时分别记 `peak_streams`、`peak_prefill`、放行前等待和首字后流时长。只有后端实际执行记录才能确认首字回调与引擎阶段的偏差。

**另一项实验把首批额度从 24 改到 16。** 和上面的 6→11 示例分别评估。[R11 四组对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-isolated-1226/joint.md#L1-L27)使用 [Qwen3.5-9B](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/r11-c24-screen-v1.json#L1-L22) mixed3072、双 910B2、BF16 TP2、MTP2、C24。MMLU-Pro 固定 200 题重复三轮，每题最多输出 8192。各组经过同一 FIFO 代理，计时含排队。取思考段外的末尾答案，截断和缺答均计错。[早期判分错误已更正](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-isolated-1226/README.md#L14-L25)。

| 组别 | 唯一变化或组合 | 答对 / 600 次作答 | 截断 | 总输出量 / 三轮总秒数 |
| --- | --- | ---: | ---: | ---: |
| A | 原版 `2026.11.26.11` | 459 | 70 | 1648.0 token/s |
| R | 首批限制为 16，见有效输出再放行 | 461 | 71 | 1581.0 token/s |
| G | 仅在宽度 3、6、12、24、40、48 用 GDN 并行分块并记录重放 | 455 | 79 | 1617.0 token/s |
| J | R 与 G 同时启用 | 453 | 82 | 1628.1 token/s |

在文首 `wl` 根目录运行[原文的 Python 校验段](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-isolated-1226/joint.md#L31-L56)，按 `full` 汇总，排除探针。这里已核过摘要、轮次和四组结果。顺序 ARGJ、JGRA、RAJG，每轮 A/R 同进程，G/J 同进程。六次 R/J 运行中只有第 17–24 个到达请求在限流层等了超过 10 ms。改动集中在第一波，三轮联动截断均增加，第四轮已停止，未做逐层归因。

</details>

### 多轮程序的放行与代价

R8 的同一控制器在重载下加快排空，SWE 流式 trace64 上输出吞吐却下降 22.91%。先锁定驻留位、执行位、缓存盐、输入轨迹和计时范围。

<details>
<summary>BetterScale、RTC、CONCUR · 核对生效窗口和未触发的缩窗</summary>

| 调度决定 | 公开项目 | 该观察什么 |
| --- | --- | --- |
| 执行与驻留席位 | [BetterScale](https://vllm-hust.sage.org.ai/engine.html) · [MOD 卡](https://vllm-hust.sage.org.ai/plugins.html#betterscale)、[Capacity Tuning](https://vllm-hust.sage.org.ai/plugins.html#capacity-tuning)、[Short Prefill Tail](https://vllm-hust.sage.org.ai/plugins.html#short-prefill-tail) | R11 双 910B2、Qwen3.5 BF16 TP2 默认 36 执行/54 常驻席位，BetterScale 调度席位，[Prefill Microflow](https://vllm-hust.sage.org.ai/plugins.html#prefill-microflow) 及 MTP2/FULL 图同时启用。R8 还优先合格的短 prefill 尾段；验收为组合结果，要做单项消融再归因。 |
| 多轮 Program 准入 | [Request Throttling Controller (RTC)](https://vllm-hust.sage.org.ai/plugins.html#request-throttling-controller) · [R8 重载复测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r8-20261122-repeat/README.md#L3-L29) | 双 910B2、Qwen3.5-35B-A3B BF16 TP2、MTP2/FULL，36 执行、80 驻留。112 个三轮程序同时到达。直连→外部限流，整批 333.43→223.95 s，224 次续轮中零命中 109→17 次。[109 个程序更快，3 个更慢](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r8-20261122-repeat/paired-diagnostics.json#L96-L99)。各组沿用自身输出，仅 165/336 对输入完全相同。非流式且[事件 ID 为空](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r8-20261122-repeat/controller-aggregate-trace.json#L2-L15)，只能恢复平均放行等待 19.41 s。[另一组流式配对](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/controller-r8-full-coverage-20261122/README.md#L10-L47)的 SWE trace64 输出吞吐下降 22.91%，重载则提高 37.31%。 |
| 并行程序窗口何时收缩 | [CONCUR](https://vllm-hust.sage.org.ai/plugins.html#concur-controller-mod) · [Tuned 配对](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/concur-14b-tuned-20261205/README.md#L3-L18) · [恢复入口](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/archive/concur-14b-tuned-20261205/README.md#L8-L23) | 双 Ascend、Qwen2.5-14B BF16 TP2、有效 KV 40 万 token，32 个程序各 12 轮、Act 5 s。随 KV 占用和前缀命中做 AIMD，0.5 s 采样、20 s 决策。原生→Tuned，续轮命中 16.90%→87.23%，整批 796.77→579.74 s。完整运行只见受控扩窗，未验证缩窗效果。复测须带归档中的定时驱动。 |

[非流式 R8](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r8-20261122-repeat/README.md#L3-L30) 直连先跑。每组独立冷启并预热 194 条后才计时，输入 5,992,408、输出 43,516 token。两臂每卡 KV 20 GiB、主机状态 4 GiB。[流式另一组](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r8-full-coverage-20261122/README.md#L8-L26)的两臂也将驻留数从标准的 54 提至 80，不能互补缺失的 TTFT、TPOT。[CONCUR](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/concur-14b-tuned-20261205/README.md#L12-L18) 用 seed 17、按程序隔离前缀，4096 起步，续轮带真实输出和 2048 个工具输入，每次输出 64。复验缩窗要另外施加足以触发减窗的压力，记录窗口变更前后各一段完整采样，保留未触发轮次。

</details>

#### R11 重载为什么先查预算

**吞吐和用户等待给出的答案不同。** [预选主对 P01](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/README.md#L9-L34)先直连后限流，P02 反序。两对共用持续运行的模型。下表统一按直连 → RTC 列出，从[逐请求记录](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227)复算。每臂 112 个程序同时到达，每个三轮，336 条请求，输出 43,516 token。吞吐分母从最早程序到达到最后完成，包含排空。

| 配对 | 输出 token/s | 请求 P99，发送到完成 | 程序 P99，程序到达至第三轮完成 |
|---|---|---|---|
| P01 | 109.69 → 125.98（+14.85%） | **295.14 → 320.01 s** | 390.92 → 341.13 s |
| P02 | 115.69 → 132.07（+14.15%） | 320.39 → 303.53 s | 374.66 → 328.21 s |

**定位 P01 的尾部。** 每臂按请求总延迟排序，在第 332 与 333 条之间插值。直连的两条都来自第二轮，加权后首字前 247.793 s、首字后 47.347 s。限流的两条都来自首轮，分别为 313.387 和 6.621 s。变慢的是这一组的首字前段。两组尾部成员已换，不能解释成同一条请求多排了 65.594 s。

**无法从这些记录拆出网关排队。** 四臂的 `control_admission_seconds` 都为空。发送到首字包含传输、入口等待、引擎排队、计算与回传。要分离各段，复测需留下逐次放行与引擎事件。窗口内各 336 次放行、完成和成功响应只核总数。

<details>
<summary>复算四臂 · 只对进入请求 P99 的两行分解首字前后</summary>

在文首 `wl` 根目录，先跑 `python3 reports/controller-r11-20261227/recompute.py`，再用 Python 运行下段。每行依次打印配对、运行臂、输出 token/s、两条尾部请求的轮次（从 0 数），再打印参与插值的首字前段、首字后段、请求 P99 和程序 P99，时间单位为秒。

```python
from pathlib import Path
import json, statistics
for pair in ("p01", "p02"):
    root = Path("reports/controller-r11-20261227/myc-r11-" + pair)
    for arm in ("direct", "controller"):
        rows = json.loads((root / (arm + "-requests.json")).read_bytes())
        def e2e(r): return r["finished_seconds"] - r["sent_seconds"]
        def first(r): return r["first_token_seconds"] - r["sent_seconds"]
        def q99(xs): return statistics.quantiles(xs, n=100, method="inclusive")[98]
        assert len(rows) == 336 and all(r["status"] == "ok" for r in rows)
        assert all(r["control_admission_seconds"] is None for r in rows)
        output = sum(r["engine_completion_tokens"] for r in rows)
        duration = max(r["finished_seconds"] for r in rows) - min(
            r["program_arrival_seconds"] for r in rows)
        assert output == 43516
        lo, hi = sorted(rows, key=e2e)[331:333]  # 335 × .99 = 331.65
        a = .35 * first(lo) + .65 * first(hi)
        b = q99(map(e2e, rows))
        task = [r["finished_seconds"] - r["program_arrival_seconds"]
                for r in rows if r["round_idx"] == 2]
        assert len(task) == 112
        print(pair, arm, round(output / duration, 2), lo["round_idx"], hi["round_idx"],
              *(round(x, 3) for x in (a, b-a, b, q99(task))))
```

采用 `streaming` 分支的线性插值。例见 [P01 汇总](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/myc-r11-p01/pair.json)。`result.direct.request_latency_seconds.p99` 记录 295.8613 s，而 `streaming.direct.end_to_end_p99_ms` 是 295140.02 ms。本文按同一插值方法重新计算请求和程序两类分位数。

</details>

<details>
<summary>追一条三轮程序 · 同一轮输入一致，命中与 TTFT 也会反向变化</summary>

按 `session_id + round_idx` 关联[直连](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/myc-r11-p01/direct-requests.json)与 [RTC](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/myc-r11-p01/controller-requests.json)。P01 中仅 157/336 对提示哈希相同，三轮全同的程序只有 10/112。选其中一条 `xml-00000-of-00008-00008-copy1`，按时间戳复核。

| 轮次 | 上轮完成到本轮就绪，直连 → RTC | 输入 token | 实际命中 token | 发送到首字 |
|---|---|---|---|---|
| 首轮 | 无上轮 | 16,604 | 0 → 0 | 67.729 → 20.615 s |
| 第二轮 | 2.599 → 2.599 s | 16,667 | 0 → 16,621 | 69.248 → 21.544 s |
| 第三轮 | 0.486 → 0.487 s | 16,841 | 2,942 → 0 | 162.016 → 105.652 s |

用 `request_ready_seconds − 上轮 finished_seconds` 量回放的轮间间隔，它可能含客户端开销。第三轮两臂从就绪到发送都约 4 ms。RTC 零命中仍更早收到首字。逐轮到达时刻与其他并发工作已变，这条记录能推翻“零命中必然更慢”，不能单独证明限流减少了哪一层排队。

</details>

<details>
<summary>预算、首轮身份与反馈消融 · 保留 QA、SWE 和 Terminal 的反向结果</summary>

按[启动与计时记录](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/README.md#L79-L102)核对 RIDE `eedf835`、RTC `0.1.6rc10`、R11 `2026.11.26.11`。双 910B2、Qwen3.5-35B-A3B BF16 TP2、steady-mixed-1536、MTP2、FULL、上下文 65536，36 个执行位、54 个驻留位。每卡 20 GiB KV、4 GiB 主机状态，707 块每块 2048，含一个保留块。

1. **查负载身份。** SWE-smith 56 份模板各用两份，112 个程序同时到达。seed 17、程序独立缓存盐，每程序三轮共 336 条 completions 流。检查首轮输入哈希和零命中，续轮接各自实际输出与工具等待。每臂输入 5,992,408、输出 43,516 token。正式批无超时、无重试。客户端从发出计时，首 token 到结束除以剩余输出数得到 TPOT，分位数在 `(n−1)p` 处线性插值。
2. **查完成量和平均值。** P01 物理预算 1,447,936，整批 396.71→345.42 s。零命中续轮 177→143（共 224），平均 TTFT 90.59→73.60 s。反序的零命中续轮 179→130，平均 TTFT 88.54→69.81 s。
3. **查能否拆出反馈贡献。** [G01/G02 与 B01](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/README.md#L36-L55)共用另一模型作业。两次 guided 共用控制历史，直连→限流为 111.78→227.96、104.97→215.69 token/s。两轮均未触发页数否决。普通 RTC 只将 `scheduler_budget_tokens` 设为 884,736，物理容量不变，就有 109.65→225.01 token/s。轮次协议也不同。应先固定协议，逐档改预算，比较同一时刻的在驻程序数、已占页、零命中续轮、排空和终轮释放，再决定是否值得引入反馈。
4. **查不同负载会不会反转。** [QA01](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/README.md#L57-L77) 保留 EOS，MMLU-Pro 150→147/200，SWE 64 条和 Terminal 48 条回放首轮吞吐一升一降，[反序复测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/README.md#L104-L108)方向都反转。两种回放各 32 个任务，均未判题。不要用长上下文重载的增益预测它们。

</details>

#### 同名的 4K 或 16K 可以合算吗

不能合算。名义 16K 既有 16,407 token，也有 16,457–19,049 token。先对齐实际长度、缓存与计时协议。

<details>
<summary>两份 C8 对照和独立直连补测 · 首字、生成、退出超时</summary>

下面均为 R11 双卡 35B、预热 60 s、提交 300 s 后排空、每请求输出 256。保持每条到达流独立。

| 公开记录 | 实际输入与观测 | 排查方向 |
| --- | --- | --- |
| [12 月 27 日 C8 直连→普通 RTC](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/README.md#L117-L131) | 4115-token 档吞吐 +1.67%，TTFT P99 1279.15→1683.46 ms。16407-token 档首字 P99 降低，端到端 P99 仍从 14.48 升到 16.17 s。 | 先直连后限流，需补反序。首字和最后一段生成分开查。 |
| [同日另一个 C8 上下文矩阵](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/controller-r11-20261227/README.md#L133-L137) | 名义 16K 实为 16457–19049，吞吐 −7.52%。平均 TPOT 39.22→42.32 ms，255 个间隔约多 0.79 s。 | 事件 ID 为空。180 次接收、放行与完成仅支持估算平均放行约 2.9 ms，不能解释整个差额。需另看引擎与转发。 |
| [12 月 30 日独立直连补测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-35b-synthetic-c8-20261230/README.md#L3-L30) | CANN 9.1.0、闭环 C8、温度 0、seed 17、忽略 EOS、零前缀命中。实际 4115 和 16407，分别完成 457 和 204，386.50 和 171.33 token/s。 | 各一次，无 RTC，不评答案。首字取非空推理或正文增量，P95 取最近秩。正式阶段零失败，退出时仍有 worker 超时被终止。不能替换上面的配对基线。 |

</details>

### 从单轮压测到会话回放

想验证历史结论先做[文首的公开复算](#先在-cpu-上复算)。有对应制品时再跑 [单组 B0/B1 CLI](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/README.md#L17-L33)。对工具等待、子任务和前缀关系，先打印 [AgentX Bench](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/README.md#L1-L18) 计划。并发数是同时活跃的会话树数，一棵树可有多条子请求。

用 Python 3.11–3.13 在空目录检出 vLLM-HUST/agentx-bench [`795554d`](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/bench.py#L19-L47)。以下两套计划均已本地生成，未发请求。

```bash
git init -q agentx
git -C agentx fetch --depth=1 https://github.com/vLLM-HUST/agentx-bench.git 795554d052068ac9eb63f5a1d2cea468dbb48c50
git -C agentx checkout --detach FETCH_HEAD
cd agentx
python3 bench.py plan --target examples/target.json --profile smoke --concurrency 8
python3 bench.py plan --target examples/target.json --profile formal --concurrency 8
```

<details>
<summary>站点 B0/B1 与 AgentX 的数据准备、服务要求和导出检查</summary>

**单组 B0/B1。** 在完整检出安装 CLI，配置 `DEEPLINKENGINE_ROOT` 和站点文件。先执行示例的 `vllm-hust-benchmark experiment` 加 `--dry-run`。同一引擎、同一 TP 和副本数，比较省略与指定 `--controllers request-throttling`。示例 B1 为 R8、MMLU-Pro 200 题、输出 256，仅查通路。没有站点和对应制品时止于公开复算。

1. 按[版本清单](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/protocol.json)和[生成参数](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/bench.py#L50-L78)检查 harness `56a0cf7`、数据 `8fecd2f`、seed 20260923、393 个源会话的采样池、轨迹起点比例 25%–75%、原有 primer 后每通道再预热 10 条。保留 DAG 和前缀关系，首轮隔离缓存。空闲间隔按参数上限处理。smoke 计时 900 s、formal 3600 s，另加准备、预热、最长 30 s 排空和导出。
2. [准备数据和目标](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/README.md#L20-L78)用 `uv sync --locked`、`uv run --frozen python prepare.py`，将[模板](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/examples/target.json)复制到本地 `.cache/target.json`，替换成实际配置。使用无凭据且不含 `/v1` 的获准服务地址和本地 tokenizer。需支持流式 usage、忽略 EOS，窗口至少覆盖 256000 **再加**模板开销。四槽示例的 4096 窗口不合格，不截短、不筛会话。
3. 核对新计划后用 `uv run --frozen python bench.py run --target .cache/target.json --profile smoke --concurrency 8`。保留 [`run.json`、`harness.log`、`aiperf/`](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/README.md#L86-L112)。缺文件、多个结果、校验不通过或进程失败都保留失败记录。按闭环实际完成的请求组合分层，复验时固定 profile 和会话并发，只改一个机制。合成内容不评工具正确性，smoke 通过不能计作 formal。

</details>

### 副本、路由与抢占

扩容要同时过时延与预算门槛，路由要看实际选址，抢占要看是否真的改选了受害者。只看平均占用、调用次数或预测命中都不足以作判断。

<details>
<summary>RIDE 副本、工具期预热与 BidKV · 保留超预算和无抢占的对照</summary>

| 调度决定 | 公开项目 | 该观察什么 |
| --- | --- | --- |
| 何时开副本、何时预热 | [RIDE](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/README.md#L36-L50) · [Instance Controller](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/instance-controller-scaling-20261120/README.md#L3-L16) · [KV Controller](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/kv-controller-swe-smith-20261114/README.md#L3-L20) | RIDE 管进程和模型，策略独立安装。4×A6000、Qwen2.5-7B BF16，Azure Code 单峰从固定 2 副本改为 1–3 个，[全批 P95 下降 23.4%，窗口平均预约 2.085 个副本](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/instance-controller-scaling-20261120/README.md#L26-L40)，越过[预算上限 2](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/instance-controller-scaling-20261120/README.md#L70-L81)。另在双 A6000、Qwen2.5-0.5B 的 24 个 SWE-smith 程序中，工具等待期间按负载选择预热，73 次探测只见 15 次续轮增量命中。与简单后台重算比，两种运行顺序的整批耗时分别降 1.51%、2.07%。 |
| 选哪个副本 | [Prefix Router](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/README.md#L39-L57) · [Lifecycle 计分](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/src/vllm_hust_prefix_router/core/lifecycle.py#L659-L675) | 活跃 prompt 权重默认 4。解码序列和[路由器后端等候数](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/src/vllm_hust_prefix_router/service/app.py#L273-L284)权重默认均为 0。前者按[首个非空 SSE 至该 choice 结束](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/docs/lifecycle-load-signals.md#L20-L44)计，非流式不可见。后者与引擎 waiting 分列。[独立开关两项权重](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/docs/lifecycle-load-signals.md#L52-L90)重放相同到达流，现有测试只验证行为。默认宿主范围 `>=0.25.1,<0.30` 不含固定版。 |
| 压力下抢占谁 | [BidKV](https://vllm-hust.sage.org.ai/plugins.html#bidkv) · [公开配对](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/dataset_validation_qwen35_bidkv.json#L24-L65) | Qwen3.5-35B-A3B BF16、4×910B2 TP4，每卡 KV 限 512 MiB，EvoScientist 前 12 条、C12，反序两对输出吞吐几何平均 +13.83%。[调用 786/711 次，实际选择仅 10/7 次](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/dataset_validation_qwen35_bidkv.json#L78-L106)。[R10 TP2 原生对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/r10-parallel-components-20261124/summary.json#L278-L301)用 89 块、C8，KV 两次到 100%，24 条中无抢占，候选未启动。 |

**扩容是否及时？** [Instance Controller](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/instance-controller-scaling-20261120/README.md#L3-L20) 用 RIDE 0.3.6、控制器 0.1.12.dev3、Ray、vLLM `d2125ea68`，从两个就绪副本出发，先动态后固定。请求无超时、无并发上限。相同到达流逐条对齐 ID、偏移和输入输出长度，记预约、就绪、首次接单、排空时间。单峰 1180 s、6870 条，含窗口后排空的全批 P95 为 449.89→344.56 s。双峰 2000 s、10050 条，P95 398.55→399.78 s，[平均预约 2.060](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/instance-controller-scaling-20261120/README.md#L50-L59)。两次都没通过联合门槛。

**预热是否做了无用功？** [KV Controller](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/kv-controller-swe-smith-20261114/README.md#L3-L24) 两臂均完成 437 个前台调用。对齐预热副本与续轮落点，查复用时 KV 是否仍在，保留与预热重叠的其他前台请求的 P95。8 程序三对里一对整批退化。[另两对 24 程序](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/kv-controller-swe-smith-20261114/README.md#L26-L43) 改用 TokenCake 调度和 CPU KV，含后台重算的总 prefill token 减 20.41% 和 23.86%，整批反慢 8.36% 和 16.37%。两次最晚完成的同一程序累计请求时间都增加。调度、卸载与后台准备共同变化。

**抢占有多少次真正改选？** [BidKV 归档](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/dataset_validation_qwen35_bidkv.json#L67-L113)用 OpenAI chat、4 req/s、权重 5.0，各臂完成 12 条、输出 24148 token。按抢占入口调用、选定受害者、与原生选择不同、成功恢复四层计数。10 和 7 只证明发生选择，不能推出与基线不同的次数。对齐请求重算量与长请求 P99，先复核同一压力点再改策略。

</details>

<details>
<summary>Prefix Router · 启动条件、两个打分反例和 71 项 CPU 测试</summary>

**怎样让路由信号真的不同？** 在[适配宿主](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/README.md#L50-L68)上按[安装与服务入口](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/README.md#L106-L142)准备两个可比较的后端。一个 TP2 实例算一个后端。将[配置模板](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/examples/router.lifecycle.json#L1-L25)复制为 `router.local.json`，测试时仅监听回环地址，填实际 HTTP 与 KV 事件端点。所有参与方统一 tokenizer、哈希算法、块长与 `PYTHONHASHSEED`。运行 `PYTHONHASHSEED=0 vllm-hust-prefix-router serve --config router.local.json`。旧宿主无版本回放默认被拒绝，chat 模板覆盖时可落到默认后端，分别记原因。

1. 以 lifecycle 的 `active_request_weight=4` 为共同基线。[两个附加权重](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/docs/lifecycle-load-signals.md#L68-L90)先各为 0，再只把 `active_decode_sequence_weight` 或 `router_queue_weight` 之一设成 1。要复现更旧的打分，另开一组把首项都设为 0。
2. 固定共享前缀，先制造慢流式 choice，再单独制造连接池等待。分别看[每个后端的活动序列和 `queued_requests`](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/docs/lifecycle-load-signals.md#L9-L66)、实际选址与引擎队列。只有连接被占而无人等时，队列项仍为零。取消请求、重启发布者后再验索引是否恢复，不能拿健康检查当请求证据。[可靠性测试](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/docs/reliability-evidence.md#L1-L23)采用合成后端，未给出可归因的 NPU 收益。

**本地先看选择证据。** 在 vLLM-HUST/vllm-hust-prefix-router `6b7b661` 的干净检出执行。本页用 Python 3.12 和临时虚拟环境通过以下四个文件的 71 个 CPU 用例，HTTP 用例只连本地模拟后端。

```bash
uv venv --python 3.12
uv pip install -e '.[dev]'
.venv/bin/python -m pytest -q tests/test_lifecycle.py tests/test_lifecycle_load_signals.py \
  tests/test_request_fingerprint.py tests/test_queue_dispatch.py
```

- [成本用例](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/tests/test_lifecycle_load_signals.py#L134-L174)刻意设 `active_request_weight=0`。A 上 10 条序列共享 4 个块，B 无命中，比较 `4 + 10 × 解码权重` 和 8。只把解码权重从 0 改成 1，选址 A→B。另案 A 的连接池排了 3 条，只把队列权重从 0 改到 2，代价 4→10，同样改选 B。
- [配置解析](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/src/vllm_hust_prefix_router/service/config_loader.py#L161-L173)允许显式指定 `fingerprint.served_model_name`。设为 `base` 后，按[别名和盐用例](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/tests/test_request_fingerprint.py#L168-L202)将相同输入分别加 A、B 两个盐，应只命中各自后端的 2 个 token。[改模型别名或携带未支持的输入](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/src/vllm_hust_prefix_router/adapters/vllm_hust/request_fingerprint.py#L164-L183)应拒绝做此前缀估计。未设置该字段时没有这道名称匹配检查。
- [真实 HTTP 队列用例](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/tests/test_queue_dispatch.py#L135-L228)先占满连接池，第二条请求排队时更换后端代次，再释放首条。严格模式应记 `dispatch_attempted=false` 并返回 503，宽松模式放行但预测命中归零。只推进同代事件序号则保留 32 个预测命中。断连和排队超时要检查无多余转发、预约已清除。

</details>

### 在线与离线竞争同一台 P

给在线业务定联合门槛后，再数截止前完整交付的离线请求。两窗提前让行共完成 357 条，但只有 147 条连解码都在相邻在线 prefill 的间隔内完成。

<details>
<summary>共享预填充 · 层间让行、计时窗口与内部首 token 不一致</summary>

**离线请求真的都塞进了空隙吗？**　[共享预填充实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/offline-inference-controller-20261225/README.md#L15-L36)用三张 910B2 跑 Qwen2.5-14B BF16，三个服务各为 TP1，在线与离线共用一个 eager P，各有一个 D。P 在层边界让行，保存离线 KV、隐藏状态和恢复位置。[两段 60 s 合成流](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/offline-inference-controller-20261225/README.md#L38-L51)各有 100 条在线请求。相对纯在线，混部的 TTFT P99 和 TPOT P99 都须 ≤1.05 倍，且 TTFT ≤1 s 与 TPOT ≤100 ms 的联合达标率须 ≥99% 且不下降，在线零失败。

- [两窗对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/offline-inference-controller-20261225/README.md#L70-L90)中，提前让行完成 177、180 条离线请求，FIFO 完成 190、192 条。提前让行两窗均通过在线延迟门槛，200 条客户端输出均保持一致。FIFO 只通过一个窗口，13 条输出改变。400 ms 让行预算是事后选择的，缺少独立验证。四个窗口各有一次 P、D 内部首 token 不一致。
- [按 P 的调度事件](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/offline-inference-controller-20261225/README.md#L55-L68)，357 条中 252 条在同一空隙完成预填充，58 条在块间等待，47 条在块内暂停后恢复。按客户端时钟，只有 147 条连解码都落在相邻在线预填充调用的间隔内。[校验脚本](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/offline-inference-controller-20261225/verify.py#L31-L108)可复核 16 组配对的汇总关系，[公开材料](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/offline-inference-controller-20261225/README.md#L103-L106)未含逐请求日志。

复算时按[实际顺序](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/offline-inference-controller-20261225/README.md#L40-L51)对齐纯在线 1225、混部 1225、混部 1226、纯在线 1226。每条在线请求输出 12，TTFT 从计划到达算，TPOT 为首尾 token 间隔除以 11。每窗 100 个值排序取第 99 个。离线只算窗口内发出且截止前完整返回的请求，两窗提前让行各另有 4 条超时窗才返回。复测先冻结让行预算，另留新的种子，核对 P 和 D 内部首 token、D 返回的完整 ID 与文本，再看窗内完成量。

</details>

### StateAxis 的调度与状态生命周期

**IntelliStream · StateAxis**　从 [SAGE 的混批停顿问题](https://workbench.sage.org.ai/#/topics/slo-inference-execution?view=analysis&problem=mixed-iterations)出发，同时追踪正在解码的请求和新来的长提示。下列结果各自比较冻结宿主上的开关，移到固定版需重验。

<details>
<summary>六种策略的触发条件、性能与失败边界 · 另查冷启动分叉</summary>

| 改动 | 先查是否生效 | 再查哪一方付出代价 |
| --- | --- | --- |
| [Chunked Prefill](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/README.md#L48-L60) | [0.2.3 配置](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/RESEARCH_MANIFEST.json#L4-L25)只在有活跃解码时把长 prefill 限到 384，无竞争则跳过。与 Core 按队列总数判定有别。[0.2.2 冻结实验](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/evidence/agentx-qwen35-384-r3-20261010/RESULT.json#L3-L65)用双 910B2、Qwen3.5-35B-A3B BF16 TP2、eager，AgentX 32 条、1 req/s、每条固定输出 256。开启后每轮触发 6 次，推迟 822 个 token。 | 按轮次配对，输出吞吐分别增 3.28%、8.29%、12.80%，平均 TTFT 各降 1.84%、55.37%、26.67%。按吞吐分别取中位轮（开启第 2 轮、关闭第 3 轮），吞吐 +8.87%，平均 TTFT 却 **+24.41%**。[未按预定顺序交替，缺严格输出等价](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/evidence/agentx-qwen35-384-r3-20261010/RESULT.json#L87-L93)。另在 [MMLU-Pro 突发](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/evidence/mmlu-pro-qwen35-burst-20261016/RESULT.json#L6-L17)中，[40 条各出 64、上限 1280](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/evidence/mmlu-pro-qwen35-burst-20261016/RESULT.json#L62-L83)，触发 26 次，req/s 下降 4.46%。 |
| [Program-aware Scheduling](https://github.com/intellistream/stateaxis-program-aware-scheduling/blob/c5cf1cf0abfacd48c35f823c55f71782dd68333f/evidence/ISSUE12_PROGRAM_PERFORMANCE_CLOSURE_20260815.md#L8-L28) | Qwen2.5-14B BF16、NPU、批量 1。按程序已获服务量重排，高扇出混合负载三轮各介入 129 次，[总共改选 29 次，零回退](https://github.com/intellistream/stateaxis-program-aware-scheduling/blob/c5cf1cf0abfacd48c35f823c55f71782dd68333f/evidence/ISSUE12_PROGRAM_PERFORMANCE_CLOSURE_20260815.md#L39-L46)。 | [三对结果](https://github.com/intellistream/stateaxis-program-aware-scheduling/blob/c5cf1cf0abfacd48c35f823c55f71782dd68333f/evidence/ISSUE12_PROGRAM_PERFORMANCE_CLOSURE_20260815.md#L51-L78)中程序吞吐仅增 0.355%，普通请求 TTFT P99 降 12.38%，TPOT P99 却升 8.08%，超过 5% 上限。 |
| [Preemption & Recompute](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/evidence/ISSUE57_PREEMPTION_RECOMPUTE_CLOSURE_20260815.md#L40-L67) | Qwen2.5-14B BF16，批量 1、17 个状态槽。一个长请求输出 32 个 token，四个竞争请求各出 1 个。开启后三轮各抢占并恢复一次，重算 2178 个 token。 | [竞争请求 TTFT P95 降 45.27%](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/evidence/ISSUE57_PREEMPTION_RECOMPUTE_CLOSURE_20260815.md#L69-L84)，长请求端到端时长增 113.38%。整段墙钟只缩短 0.49%。 |
| [Session Lifecycle](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/evidence/ISSUE11_SESSION_PRESSURE_CLOSURE_20260815.md#L13-L39) | Qwen2.5-14B BF16，17 个状态槽全部占满且无请求可排入时，先淘汰未受保护的闲置状态。若可选状态全受保护，仍可淘汰一个。租用中的状态不可选。 | [两臂各跑三轮，各淘汰 6 次，均无回退](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/evidence/ISSUE11_SESSION_PRESSURE_CLOSURE_20260815.md#L50-L71)。候选的 TPOT P99 降 5.53%，首字尾延迟却上升。参见[同组重算量与过期请求的计时口径](../kv-cache-memory/platform.md#组织资源--公开-mod)。 |
| [ACLGraph Dispatcher](https://github.com/intellistream/stateaxis-aclgraph-dispatcher/blob/e091f6371640159c7b07369248473ca186f538ca/evidence/ISSUE67_ACLGRAPH_DISPATCHER_CLOSURE_20260816.md#L17-L22) | Qwen2.5-14B BF16、NPU、B32/C32，128 个独立冷请求各出 32。开启后三轮各重放 279 次，零回退、零重建。 | [三轮请求吞吐中位数下降 0.324%](https://github.com/intellistream/stateaxis-aclgraph-dispatcher/blob/e091f6371640159c7b07369248473ca186f538ca/evidence/ISSUE67_ACLGRAPH_DISPATCHER_CLOSURE_20260816.md#L58-L84)。另用 [One-step Scheduling 的 12 份轨迹](https://github.com/intellistream/stateaxis-one-step-scheduling/blob/31cabc3c1bb27cf55080ef0e6044864c08aeab7f/evidence/ISSUE4_ONE_STEP_SCHEDULING_CLOSURE_20260815.md#L6-L35)估主机调度的收益上限。即使抹去每次执行结束到下次入队的全部时间，最大收益也只有 2.98%，低于 5% 目标。 |
| [Length-aware Queue](https://github.com/intellistream/stateaxis-length-aware-queue/blob/f606aeaf13385c3627e299bf958fa1405109811a/README.md#L9-L35) | 仅无状态冷 prefill，128 / 512 两个长度分界，250 ms 老化，快照最多 64 条且 ≤1,048,576 token。整份计划和 trace 原子重排。有状态、decode、身份不清或时钟倒退回到原调度。 | [历史 Ascend `v0.23.0rc1` 镜像](https://github.com/intellistream/stateaxis-length-aware-queue/blob/f606aeaf13385c3627e299bf958fa1405109811a/evidence/qwen25-14b-varied-length-3plus3-20260812/RESULT.json#L4-L37)、Qwen2.5-14B、提示 14/225/897，每轮 51 条，三对全新进程，输出一致。开启后每轮 51 次决策、零回退。平均 4.542923→4.511304 req/s（−0.6960%），三对相对差的 95% t 区间为 [−2.0359%, +0.6478%]，未分辨出收益或退化。 |

[Dynamic Microbatch](https://github.com/intellistream/stateaxis-dynamic-microbatch/blob/9c2d727a47340f12131e045f732ae76501038cc2/EVIDENCE.md#L3-L25) 提供另一项复测条件。先在新进程比较冷启动输出，再做同进程热跑。历史 NPU 实验中热跑可逐 token 一致，多次冷启仍有分叉，不能据此报告等价加速。

</details>

#### 核验两个公开策略

先在独立目录检出各自版本。两个构造函数均已在 CPU 核过，故意改一个参数时都应拒绝。返回合法配置只能说明参数符合契约。

<details>
<summary>检出 StateAxis 的分块与长度队列 · 两个独立源码目录</summary>

```bash
git init -q chunk
git -C chunk fetch --depth=1 https://github.com/intellistream/stateaxis-chunked-prefill.git 272887a786f6b0abb9f52d9e6bb865a687c6abe5
git -C chunk checkout --detach FETCH_HEAD
git init -q queue
git -C queue fetch --depth=1 https://github.com/intellistream/stateaxis-length-aware-queue.git f606aeaf13385c3627e299bf958fa1405109811a
git -C queue checkout --detach FETCH_HEAD
```

```bash
# 在 chunk 目录运行
PYTHONPATH=src python3 -c 'from stateaxis_chunked_prefill import chunked_prefill; print(chunked_prefill())'
# 在 queue 目录运行
PYTHONPATH=src python3 -c 'from stateaxis_length_aware_queue import length_aware_queue; print(length_aware_queue())'
```

- [分块构造函数](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/src/stateaxis_chunked_prefill/__init__.py#L8-L37)中 `ChunkedPrefillConfig(chunk_tokens=256)` 应报错。在[兼容环境](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/pyproject.toml#L13-L21)安装后按[项目说明](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/README.md#L40-L60)用 `vllm-hust-ext extension inspect` 和 `check` 检查 `org.vllm-hust.stateaxis-chunked-prefill`。要有实验模式、清单摘要匹配和宿主实现。验证[原地续写、分页追加和效果计数](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/RESEARCH_MANIFEST.json#L4-L26)。固定一条超过 384 的提示，分别在无竞争和有活跃 decode 时送入，比较 `prefill_chunk_contention_bypasses`、`prefill_chunk_contention_activations`、`prefill_chunk_tokens_deferred` 与逐步记录。
- 上表历史 AgentX 的提示仅 73–555，旧 1024 档不会触发。该组还缺峰值 HBM 和端到端分位数。[另一轮突发](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/evidence/mmlu-pro-qwen35-burst-20261016/RESULT.json#L6-L19)为重建的 vLLM 0.25.1 宿主、双 910B2、Qwen3.5-35B-A3B BF16 TP2、FULL_AND_PIECEWISE、无限到达率。[8 条看似有利](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/README.md#L18-L25)的 1280 档在 [40 条正式配对](https://github.com/intellistream/stateaxis-chunked-prefill/blob/272887a786f6b0abb9f52d9e6bb865a687c6abe5/evidence/mmlu-pro-qwen35-burst-20261016/RESULT.json#L62-L83)中先开后关，推迟 7782 token，开启时平均 TTFT、TPOT 分别增 2.98%、2.21%。这些历史数值不能作为 0.2.3 的合法参数直接重跑。
- [长度队列](https://github.com/intellistream/stateaxis-length-aware-queue/blob/f606aeaf13385c3627e299bf958fa1405109811a/src/stateaxis_length_aware_queue/__init__.py#L10-L51)中 `LengthAwareQueueConfig(aging_ms=251)` 应报错。两项目测试依赖的扩展管理器版本分别为 `==0.2.0.dev0` 和 [`>=0.3,<0.4`](https://github.com/intellistream/stateaxis-length-aware-queue/blob/f606aeaf13385c3627e299bf958fa1405109811a/pyproject.toml#L13-L21)，分环境安装。在[所列 manager 配置](https://github.com/intellistream/stateaxis-length-aware-queue/blob/f606aeaf13385c3627e299bf958fa1405109811a/README.md#L15-L35)下针对 `org.vllm-hust.stateaxis-length-aware-queue` 执行 `extension check`、`extension plan`。实际执行时先用同批冷提示触发长度重排，再加入携状态的续轮查回退，延长队首等待查老化。分别计决策、实际改序、晋升与回退。停用后检查原调度重新取得决策权。[新版本的进程验收](https://github.com/intellistream/stateaxis-length-aware-queue/blob/f606aeaf13385c3627e299bf958fa1405109811a/README.md#L37-L50)没有追加新的设备性能结果。

</details>

用 385-token 提示先测独占，再与一条活跃 decode 竞争。只有后者应触发 384 上限，核对宿主实际获批行和 deferred 计数。长度队列先测无状态冷 prefill，再加带状态的续轮，核对是否回退。

### 仅作设计或适配参照

<details>
<summary>独立策略、已归档项目与生命周期观察器</summary>

| 调度决定 | 公开项目 | 该观察什么 |
| --- | --- | --- |
| 哪些策略可作对照 | [Scheduler Policy Lab](https://vllm-hust.sage.org.ai/plugins.html#scheduler-policy-lab)、[QoS Scheduler](https://github.com/vLLM-HUST/vllm-hust-qos-scheduler/tree/4359ad755922ca503c2540d85a2271aa2802f51e)、[Layered Prefill](https://github.com/vLLM-HUST/vllm-ascend-layered-prefill-hust/tree/48aacd3d474791485676418d21faf0c3c5ede9e2) | 前者仅有独立策略测试，vLLM 运行接入待完成。后两项已退出活跃目录，仅作历史设计参考。 |
| 质量、长度与生命周期策略 | [Quality-Bounded Inference](https://vllm-hust.sage.org.ai/plugins.html#quality-bounded-inference)、[DLA](https://vllm-hust.sage.org.ai/plugins.html#dla)、[CLM Lifecycle](https://vllm-hust.sage.org.ai/plugins.html#clm-lifecycle)、[Tricard CLM](https://vllm-hust.sage.org.ai/plugins.html#tricard-clm-lifecycle) | 质量策略目前只验证 host observer；DLA 原仓已归档；历史准入对照使用已知输出预算，延后/抢占未触发。CLM 报告结束、抢占和 KV 回收事件，Tricard 仅验证 Bundle 打包与启用意图；不把观测当作策略收益。 |
| 冷启动与模型适配 | [StateAxis Pipelined Weight Loading](https://vllm-hust.sage.org.ai/plugins.html#stateaxis-pipelined-weight-loading)、[Sealed Serving Warmup](https://vllm-hust.sage.org.ai/plugins.html#sealed-serving-warmup)、[Intern-S2 Adapter](https://vllm-hust.sage.org.ai/plugins.html#intern-s2) | 分阶段权重加载的历史 TP2 启动观测不等于当前制品稳态收益；预热封闭限制正式请求触发新编译；Intern-S2 是 R9 模型适配，须单独匹配权重与运行时。 |

公开目录的历史入口 · [QoS](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/ecosystem.json#L2310-L2321)、[Layered](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/ecosystem.json#L2108-L2118)。

**怎样确认事件已经传到外部？** [生命周期分析器](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/ecosystem.json#L2412-L2416)的公开说明只确认 CPU 上的 EventBus 回调和停用流程。另查 [CLM 0.1.1](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/ecosystem.json#L2677-L2687) 的有界异步报告队列。用同一个测试会话对齐结束、抢占、实际回收和成功投递次数，排空后核对缺失。发出抢占决定不代表 KV 已经释放。缺少宿主或对应制品时只能核对这些公开说明。

</details>

保存实验结果时同时留下 **版本与实际参数、到达流与配对顺序、改变决定的步、交付质量与最差一组**。只见注册成功时回到入口查第一次命中。见到命中却没有改变决定时查资源是否紧张。改变决定后服务仍变慢时查等待转移、重算、输出量和最后完成的程序。
