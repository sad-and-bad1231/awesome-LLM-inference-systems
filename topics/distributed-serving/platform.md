# 分布式与分离式服务 · 组织与固定平台

[← 专题入口](../distributed-serving.md) · [工业实现](industry.md) · [研究问题与论文](papers/README.md)

[引擎执行链](industry.md#open-source-ecosystem) · [问题速查](papers/README.md#问题速查) · [版本、设备与记录方法](../README.md#固定实验平台) · [控制逻辑](#在-cpu-上验证控制逻辑) · [组织 MOD](#组织资源--公开-mod)

**先把请求送到两个副本，再问要不要搬 KV。** 只有 CPU 就跑下面的双副本，再用[真实时钟](#多轮调度与空窗口)把同一批请求算三次。两张 910B2 从[共置与 1P1D 对照](#固定平台实验)开始。已有故障时按[请求去向](#从客户端追到实际副本) → [流尾](#在-cpu-上复现代理分片) → [等页](#从预留追到首次解码) → [慢 rank](#并行组与流水) → [链路](#把集合通信和点对点交接分开测)查。

本次只运行了 CPU 示例、测试和公开数据复算。设备结果均来自原项目，双卡步骤未在 GPU / NPU 上实跑。换栈前核[升级差异](#升级对照)和[跨平台边界](#跨平台复核)。

## 先让两个副本接单

在装有 Git 和 Python 3.10+ 的 Linux 上，跑 RIDE 的[控制器演练](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/examples/controller_walkthrough.py#L92-L141)。同一条消息发四次，记录目标地址和后端各自的序号，再只重启限流器。用[示例锁定的两份插件](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/examples/controller-requirements.txt)，保留独立环境。

```bash
git clone https://github.com/vLLM-HUST/ride.git
cd ride
git checkout --detach babba3b4a2cc9c30eda9a55367a52940cd1dc023
python3 -m venv .venv
source .venv/bin/activate
export NO_PROXY="127.0.0.1,localhost,${no_proxy:-${NO_PROXY:-}}"
export no_proxy="$NO_PROXY"
python -m pip install . -r examples/controller-requirements.txt
python examples/controller_walkthrough.py
```

本次观察到 `A:1 → B:1 → A:2 → B:2`，重启后 `A:3`，最后打印 `PASS`。路由器一直就绪。两个 HTTP 后端均为模拟服务，计数只能证明谁接单。换成真模型后，先给同一前缀固定去向，再切到另一端，对比命中、排队和首字。若要把长预填充与解码分开，继续量交接。

## 固定版本源码

### 固定平台实验

[固定实验平台](../README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

#### 在 A2 上启动一次交接

**相同设备预算下，阶段隔离能否覆盖交接等待？** [910B2 属 A2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L33)。从 [A2 单机 1P1D](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/features/pd_disaggregation_mooncake_single_node.md#L5-L8) 的 Qwen2.5-VL-7B-Instruct 起步，按[启动参数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/features/pd_disaggregation_mooncake_single_node.md#L169-L246)用 `MooncakeConnectorV1`，P、D 各 TP1、均关 APC，代理端口按[解析器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L703-L714)写全 `--prefiller-ports 13700 --decoder-ports 13701`。对照两个共置 TP1 副本，固定精度、到达序列和输出长度，按[单机实验](#a-single-host-experiment-that-separates-bandwidth-from-capacity)报联合达标请求/s、失败数和排空时间。另开双侧 APC，分开测空缓存的 D 和保留同会话前缀的 D。这里给的是 A2 部署入口，特定 910B2 的链路与收益待测。

下例精度固定为 BF16，保持输入和到达时刻一致。

| 顺序 | 卡 0 的 Bash 终端 | 卡 1 的 Bash 终端 | 同一客户端接到哪里 |
|---|---|---|---|
| 两个共置副本 | `start_pd_role 0 13700` | `start_pd_role 1 13701` | 按请求序号交替发给 13700、13701 |
| 停稳两端再拆 P/D | `start_pd_role 0 13700 kv_producer 30000` | `start_pd_role 1 13701 kv_consumer 30100` | 全发给代理 8080。P、D 各 TP1 |

<details>
<summary>① 核对版本和网卡，两个终端各定义一次启动函数</summary>

**先核版本。** 用 [Core `5df63a7`](https://github.com/vllm-project/vllm/tree/5df63a7203cdb9328d824a27b682e77c7b9928be) 和 [Ascend `24487f4`](https://github.com/vllm-project/vllm-ascend/tree/24487f4f48ee99cf45d86d1c504e645549b8c1ef)，按[该版矩阵](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)和[Core 的 Python 要求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/pyproject.toml#L23-L35)取交集，固定服务选 Python 3.11 或 3.12。配套 CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7、Triton Ascend 3.6.0.post2、Mooncake 0.3.14.rc1。[单机教程的编译段](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/features/pd_disaggregation_mooncake_single_node.md#L96-L142)还写着 `v0.3.9`。复现固定组合时按矩阵装配，保存实际加载路径、镜像摘要、驱动、拓扑和 `pip freeze`。先做[端口、网卡与 TLS 检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/features/pd_disaggregation_mooncake_single_node.md#L11-L57)，确认两卡空闲、模型可用、`/etc/hccn.conf` 可读。以下在隔离测试机上运行，只把 HTTP 暴露在本机。

**先排除包名和 ABI 错配。** [固定镜像的下载目录和 wheel 名不同](#可复核的版本差异)。两端分别查实际环境，只装与该路径匹配的一套制品。使用同一导入名的两个包同时在场时，先用干净环境排除覆盖。

```bash
python -m pip show mooncake-transfer-engine mooncake-transfer-engine-npu
python -c 'import sys,platform,mooncake.engine as m; print(sys.executable, platform.machine(), platform.libc_ver(), m.__file__)'
getconf GNU_LIBC_VERSION
python -m pip debug --verbose
```

将制品校验值和 CPython、ABI、架构、manylinux 标签逐项对到兼容列表。以缓存池指南举例，0.3.11.post1 在 [GitHub Release](https://github.com/kvcache-ai/Mooncake/releases/tag/v0.3.11.post1) 的 NPU aarch64 wheel 标 `manylinux_2_38`，[PyPI 同版本 NPU 制品](https://pypi.org/project/mooncake-transfer-engine-npu/0.3.11.post1/#files) 标 `manylinux_2_35`。glibc 2.35 不满足前者。这个例子只解释标签，P/D 组合仍按上面的配套版本核对。

在固定 Ascend 检出根目录，两个终端设 `MODEL` 为同一份可信本地权重目录，`NODE_IP` 和 `NIC` 为本机后端可达 IPv4 和接口名。[V1 侧带地址](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1766-L1774)取自 [get_ip](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/utils/network_utils.py#L52-L63)，显式设 `VLLM_HOST_IP`。代理和客户端需把 127.0.0.1 加入 `NO_PROXY` / `no_proxy`。再各执行表中的一条命令。

```bash
start_pd_role() {
  local card=$1 port=$2 role=${3:-} kvport=${4:-} config
  local extra=()
  export ASCEND_RT_VISIBLE_DEVICES="$card" HCCL_IF_IP="${NODE_IP:?}" VLLM_HOST_IP="$NODE_IP"
  export GLOO_SOCKET_IFNAME="${NIC:?}" TP_SOCKET_IFNAME="$NIC"
  if [[ -n "$role" ]]; then
    config=$(printf '{"kv_connector":"MooncakeConnectorV1","kv_role":"%s","kv_port":%d,"kv_load_failure_policy":"fail","kv_connector_extra_config":{"prefill":{"dp_size":1,"tp_size":1},"decode":{"dp_size":1,"tp_size":1}}}' "$role" "${kvport:?}")
    extra=(--kv-transfer-config "$config")
  fi
  vllm serve "${MODEL:?}" --host 127.0.0.1 --port "$port" \
    --served-model-name qwen25vl --dtype bfloat16 --seed 1024 --generation-config vllm --tensor-parallel-size 1 \
    --max-model-len 40000 --max-num-batched-tokens 40000 \
    --gpu-memory-utilization 0.9 --no-enable-prefix-caching \
    --enable-prompt-tokens-details "${extra[@]}"
}
```

</details>

<details>
<summary>② 核后端，再用同一条文本检查两端直连和代理流</summary>

第三个终端确认两端 `/v1/models` 都返回 `qwen25vl`。共置轮只跑第一行，1P1D 轮再从同一检出启动代理。若初始化报显存不足，先在两臂同步调低上下文和批预算，记录可用 KV 块数，再重新预热。单独保留失败配置。端口按[解析器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L703-L714)写全 `--prefiller-ports 13700 --decoder-ports 13701`。

```bash
for port in 13700 13701; do curl -fsS "http://127.0.0.1:$port/v1/models"; done
python examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py \
  --host 127.0.0.1 --port 8080 --workers 1 \
  --prefiller-hosts 127.0.0.1 --prefiller-ports 13700 \
  --decoder-hosts 127.0.0.1 --decoder-ports 13701
```

另开终端定义下方函数，按当前轮次执行对应注释中的命令，重复时换 ID。代理有重试，逐次记录。按 [return_token_ids](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/protocol.py#L171-L180) 分开首片的 prompt ID 和逐片增量 ID，拼接后检查 16 个输出、完成原因、usage 与 `[DONE]`。若 ID 分歧，先按[同计算切分复查](#从预留追到首次解码)。

```bash
probe_stream() {
  curl -fsSN "http://127.0.0.1:${1:?}/v1/completions" \
    -H 'Content-Type: application/json' -H "X-Request-Id: demo-${2:?}" \
    -d '{"model":"qwen25vl","prompt":"List the first five primes.","temperature":0,"max_tokens":16,"ignore_eos":true,"return_token_ids":true,"stream":true,"stream_options":{"include_usage":true}}'
}
  # 共置时各跑一次，换到 1P1D 后只跑第三条
  # probe_stream 13700 a
  # probe_stream 13701 b
  # probe_stream 8080 pd
```

</details>

<details>
<summary>③ 双副本与 1P1D 各发八次，核去向和实际返回</summary>

在定义过 `probe_stream` 的 Bash 终端再定义以下函数。共置时跑 `probe_batch pair`，关闭两端并按表重启、开代理后跑 `probe_batch pd`。两轮都只有一个投放器，间隔约半秒，发完等全部请求结束。每次打印新目录，只存上述合成流。

```bash
probe_batch() {
  local arm=$1 dir i port pid failed=0
  local ids=()
  [[ $arm == pair || $arm == pd ]] || return 2
  dir=$(mktemp -d) || return 1
  echo "$arm $dir"
  for ((i=0; i<8; i++)); do
    port=$((13700+i%2))
    if [[ $arm == pd ]]; then port=8080; fi
    probe_stream "$port" "$arm-${dir##*/}-$i" > "$dir/$i.sse" &
    ids+=("$!")
    sleep 0.5
  done
  for pid in "${ids[@]}"; do wait "$pid" || failed=1; done
  return "$failed"
}
```

先按 `0.sse` 到 `7.sse` 逐条对齐输出 ID 和流尾，不能只看 curl 返回码。共置预期各收四条，拆分后 P、D 各收八条，客户端分母仍是八条。出现重试单列额外尝试。相同短输入只用来核对接线与输出，测性能要换混合长度并冻结精确的到达计划。

本次用 CPU 上两个回环 HTTP 假服务和固定版真实代理核对，端口换成动态分配。两轮分别记录 8 和 16 次后端调用。P 收到 `stream=false`、`max_tokens=1`，D 收到相同请求号、模拟 KV 参数、`stream=true` 和原预算 16。客户端每轮收齐八条模拟流。此处没运行模型或传输数据页。

</details>

<details>
<summary>④ 只对代理发 32 条诊断请求，核算压测成功与实际完成</summary>

只向已验证的代理压测。把 `MODEL` 指向原 tokenizer 和权重目录，按[随机长度参数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1886-L1907)、[发送节奏](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1697-L1714)与[逐请求保存选项](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1743-L1753)做小规模压测。示例只用于定位路径，32 条请求不足以稳定估计 P99。

```bash
vllm bench serve --backend openai --base-url http://127.0.0.1:8080 \
  --endpoint /v1/completions --model "${MODEL:?}" --served-model-name qwen25vl \
  --tokenizer "$MODEL" --dataset-name random --seed 42 \
  --random-input-len 1024 --random-output-len 64 --random-range-ratio 0 \
  --ignore-eos --temperature 0 --repetition-penalty 1 --num-prompts 32 --request-rate 2 --num-warmups 4 \
  --percentile-metrics ttft,itl,tpot,e2el --metric-percentiles 50,95,99 \
  --goodput ttft:350 tpot:40 --save-result --save-detailed
curl -fsS http://127.0.0.1:13701/metrics | grep -E '^vllm:(num_requests_|kv_cache_usage|external_prefix_cache_|prefix_cache_|num_preemptions)'
```

客户端 [`--seed` 控制负载](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2012-L2013)，[采样选项](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2177-L2205)需单独指定。两组同用 `--generation-config vllm`、温度 0、重复惩罚 1，记录实际转发给 P、D 的请求体。随机采样另列请求种子，不能按贪心配对。四条预热与正式请求分开编号。在压测进行中采样 P、D 的 `/metrics` 并记采样时间，排空后的单次抓取容易漏掉短暂状态。正式配对时用上表共置组，另按冻结清单和到达时刻分发到两端，合计仍为 2 req/s。两端各跑一份完整压测会把负载翻倍。用相同的前端计时边界，另报代理开销、实际发送滞后和各副本接单数。只对合成输入保存明细，对外分享前去掉请求内容与环境标识。

**读压测结果。** 本例的 [`--goodput`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1819-L1836) 是 TTFT ≤350 ms 且 TPOT ≤40 ms。固定版支持 TTFT、TPOT 和 E2EL 三种请求级门槛。[成功请求的 TPOT](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L605-L663) 用首 token 之后的总时长除以剩余 token 数，单输出在达标判定中按 0 计。若间隔分别为 10、10、90 ms，平均 36.7 ms 能过线，仍有一次 90 ms 停顿。打开[结果明细](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1278-L1299)，逐行核 `errors`、`output_lens`、`ttfts`、`itls` 和 `queue_times`。有合片或空片时只能报流事件间隔。要验逐 token 联合门槛，需另采逐 ID 时钟，可先用 [AMPD 的公开时钟](#多轮调度与空窗口)练习。固定的示例阈值只为解释两种口径。

在固定版 [Completions 客户端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L258-L288) 中，HTTP 200 的流即使没有 `[DONE]`，只要见过非空 `choices` 且正常读到 EOF，仍可能记为成功。计时止于最后一条有 choice 的消息。若 usage 缺失还可能[用文本重新分词](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L605-L624)。另验完整输出、结束原因、usage、流尾和重试，失败保留在投放分母内。

</details>

#### 给一次请求采集通信时间线

同一次尝试记下 `P 结束 → D 分配 → 各 rank 最后所需的页可读 → 解除等待 → 首次前向 → 客户端首两个输出`。按进程核物理卡，两个 TP1 都会报 rank 0。跨机未校时用各端时间差，别直接相减。

<details>
<summary>采一轮独立的 Level1 trace，区分 D 等数据与等调度</summary>

用单独一轮诊断，不在正式测速时开 profiler。按[固定版采集指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L34-L68)给 P 的启动参数追加 `--profiler-config '{"profiler":"torch","torch_profiler_dir":"./trace-P","torch_profiler_with_stack":false}'`，D 改用 `./trace-D`，每轮换空目录。[Ascend wrapper](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L44-L76)采集 Level1 的 CPU 和 NPU 活动，与 `msmonitor_use_daemon` 互斥。[worker 用 rank 后缀命名](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1360-L1388)，两个 TP1 服务各有 rank 0。

```bash
for port in 13700 13701; do curl -fsS -X POST "http://127.0.0.1:$port/start_profile"; done
  # 此时向 8080 重放上面的短请求，换唯一请求 ID，等流完整结束
for port in 13700 13701; do curl -fsS -X POST "http://127.0.0.1:$port/stop_profile"; done
```

[采集端点](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/profile/api_router.py#L35-L65)仅在启用 profiler 的后端注册。出现 404 先查端口和启动参数。示例代理不转发这两个端点。TP/PP/EP 多卡时，每个并行作业单独汇齐 rank 文件，按 [msprof-analyze](https://github.com/Ascend/msprof-analyze/blob/6607a546c64534ae2a8061dd5fa3dd5d9abff7f1/docs/en/user_guide/cluster_analyse_instruct.md#L117-L146) 运行 `msprof-analyze cluster -d ./trace-P -m all`，再解析 D。若两个服务各仅一张卡，优先看时间线和连接器事件，无跨卡 collective 矩阵是合理现象。首轮只发一个请求，按同一时钟对齐以下字段。并发时在调度器与 worker 入口补相同的关联号，不能假定 profiler 自动带上 HTTP ID。

| 事件 | 建议记录的值 |
| --- | --- |
| 代理收到、P 返回、选 D | 客户端计划与实际投放、请求号、尝试号、后端实例、原始 KV 参数是否齐全 |
| D 完成分配、首次提交、每个 rank 末次完成 | 逻辑组、块数、实际字节、端口队列等待、返回码、是否还需转换 |
| 转换完成、调度器解除等待、首个前向 | 缓存可读时刻、等待原因、可用槽位和真正提交的 step |
| 客户端首两个内容事件、流结束、P 还页 | 完成原因、ID 数、是否重算、源端剩余在途引用、是否超时释放 |

</details>

#### 从客户端追到实际副本

代理先向 P 要一个 token，等 P 返回再选 D。此例客户端读 D 的流，首字时延已经含交接。用 `请求号、尝试号、P/D 引擎号、DP rank、worker rank` 串起来。收到首个字节后代理减负载，P 真正还页要看 worker 回执。没有卡也能用下面的[两 P 两 D 模拟](#在-cpu-上复现代理分片)验证亲和作用在哪一侧。

<details>
<summary>请求头能控制哪一层路由？从亲和、DP 快照查到实际副本</summary>

**会话亲和在哪一侧生效？** 开 `--enable-prefill-affinity` 后，[`X-Session-Id` 可覆盖 user](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1079-L1086)，[键](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L231-L257)优先用模型和 user，否则取模型、开头指令与首条用户消息。仅 P [有键走 rendezvous hash，无键回负载堆](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L407-L426)。D 的负载增量按请求体字节计。

**用 SWE 回放时怎样控制副本？** [回放器](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/client.py#L84-L103)给 ID 列表带 `cache_salt` 和 `X-Correlation-ID`。后者不进入亲和键，[代理重建请求头](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L848-L859)也不透传 `X-data-parallel-rank`。用两个开 APC 的 P，给回放器另加 `X-Session-Id` 请求头，按会话固定该值和盐，切换亲和开关，分别记 P、D 实际去向。先冻结历史和到达时刻，再按[各自的输出 ID 续轮](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/runner.py#L121-L157)查分叉。

另测 [Core 内置 DP 分流](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core_client.py#L155-L167)时，[普通新请求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core_client.py#L1642-L1697)以 `max(客户端数 × 本客户端在途数, waiting + running)` 打分，KV 占用超过 50% 时再按 waiting 加罚，取最低分。两条路径都不能据此推断 D 命中。

**复算一次 DP 选择。** [评分与平局轮转](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core_client.py#L1642-L1697)可用两行快照手算。令在途数为零，副本 A 的 `(waiting, running, KV 占比)=(1,0,0.5)`，副本 B 为 `(0,2,0.2)`。分数 1、2，选 A。只把 A 占比改到 0.8，附加 `1×6×(0.8−0.5)=1.8`，改选 B。若仍选 A，查同请求流式续传、显式指定 rank、客户端是否启用内部分流和统计时间戳。本次在 CPU 上单独取出该方法，用模拟快照得到 A→B。采集[`X-Request-Id`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/engine/serving.py#L132-L142)、[引擎请求 ID 与子序号](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L141-L181)、attempt、P/D engine、DP rank 和 worker rank，避免把重试拼成一次交接。

</details>

<details>
<summary>首字节、首段文字与首个生成 ID 为何不同</summary>

**先看代理把谁的结果交给了客户端。** 示例向 [P 非流式请求一个 token](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L855-L871)，等 P 返回再[透传 `kv_transfer_params`、选 D](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L991-L1025)。客户端读 [D 的流](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1150-L1181)，TTFT 已含交接，首个 chunk 可能还没有内容。P、D 都开 `--enable-prompt-tokens-details`。仅当代理能将[一次读取](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1179-L1198)解析成单个 JSON，且包含 `usage` 时，才可能改写。非流式响应或 `choices` 为空的流式分片会[写回 P 的 `cached_tokens`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1199-L1205)（[缺失按 0](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L172-L190)）。CPU 模拟 P 命中 384、D 命中 512，单独一片的末次 usage 报 384，拆成两片或与 `[DONE]` 合片时原样透传 512。分端按请求、尝试与 rank 查命中。

**重试能否补齐尾部？** 给 `/v1/completions` 的代理顺次回放独立的首个 `choices`、仅含 `error` 的对象、`[DONE]`。第二片会触发[空列表取首项](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1199-L1208)，[记录异常并结束流](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1252-L1270)。遇 [`stop_reason=recomputed`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1220-L1242) 时，代理用已解析的流式 `choices` 分片数调整重试预算，一片可含多个 ID。若原 `prompt` 是 ID 列表，与已生成文本相加会在重新分配前报错。核对[客户端流完整性](../benchmarking-analysis/platform.md#固定平台实验)，单列失败和重算。

[五组基础用例与切点扫描](#在-cpu-上复现代理分片)直接调用固定源码的 [`handle_completions_impl`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1074-L1128)，用异步假对象替换实例分配、网络流和释放接口，消费 `StreamingResponse.body_iterator`。只改变读取边界或注入一个异常事件。真实网络分片概率待测。

**别把三次“首个事件”混在一起。** 代理在发送 HTTP 响应头前先读 D 一片，所以初始 D 端 HTTP 错误有机会保留原状态码。读到非空字节后触发的 [`release_prefill_kv`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1153-L1181)只是[扣减代理的调度负载](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L459-L482)。固定客户端的 [Completions 计时](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L242-L275)在非空 `choices` 时就开始，即使 `text` 为空。分开记首字节、首个非空文本和首个生成 ID。要判断 P 何时真的还页，继续查 worker 回执与分配器。

</details>

#### 从预留追到首次解码

**先看 D 真缺多少。** 对齐 `remote_request_id` 和 D 本地 ID，核 `num_external_tokens`、分配块、实际拉取字节与读取返回码。看到 `Finished transferring` 还要验布局转换和失败集合。确认最后一个所需 rank 已就绪，再查 D 何时进入 running、何时第一次执行。重算后成功的请求单列。

<details>
<summary>按单条请求查日志、端口、异步加载和三个阶段计数</summary>

**先排除接错端口和布局。** [固定 V1 worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2252-L2272)要求两端都给出 TP、DP，D 端 PP 只能为 1，[P 的 TP 小于 D 会报错](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2146-L2153)。满足大小关系也要查模型布局，例如 [Mamba 要求整除](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L4108-L4115)。[握手端口](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2213-L2231)从 `kv_port` 加上 `data_parallel_index × TP × PP × PCP` 和 `(pp_rank × PCP + pcp_rank) × TP + tp_rank`。算出每个 rank 的端口，另记 HTTP 端口和 Transfer Engine 实际 RPC 端口。HTTP 健康无法排除另两个通道的冲突。

**哪些 KV 真要搬？** [V1 P2P](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/__init__.py#L81-L101) 在 P 端要求 `do_remote_decode` 且[按长度上限结束](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2068-L2087)，筛后有块才推迟释放。D 收到 `do_remote_prefill`，用有效长度减本地已算 token，[正差才异步加载](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1963-L2002)。[压缩或含状态组](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1801-L1804)且 N > 1 时[有效长度取 N−1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1897-L1902)。D worker 按[远端主机与握手端口串行处理队列](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L665-L709)，[末批到齐、未决归零](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L711-L732)后，[成功时才做格式转换，失败也会通知远端清理](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L756-L787)。对照[乱序完成](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/distributed/kv_transfer/kv_p2p/test_mooncake_connector.py#L5405-L5420)与[拒绝后空接收](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/distributed/kv_transfer/kv_p2p/test_mooncake_connector.py#L2945-L2969)用例，分开记同端口排队、实际字节与拷贝耗时。

**判读**　[开启统计](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L436-L441)后，consumer 的 [`vllm:num_requests_kv_fetch_by_stage`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L569-L591) 按 engine、stage 报当前请求数。[入队](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2640-L2645)可先记 `waiting_to_start`，[无需异步加载](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1074-L1085)就清掉。[预留成功](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1320-L1340)记 `in_progress`，此时 `num_computed_tokens` 已可前移。处于 `WAITING_FOR_REMOTE_KVS` 的请求收到[达到预期报告数的完成信号](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/utils.py#L87-L130)才记 [`completed_waiting`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3221-L3235)，[进入 RUNNING](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1365-L1371)清掉。三个存量都不能直接读成耗时、带宽或成功数。

**单条请求怎么查日志？** 只在隔离的合成请求上给代理加 [`--log-level DEBUG`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L734-L740)，给 P、D 设 [`VLLM_LOGGING_LEVEL=DEBUG`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/envs.py#L848-L855)。下面按源码中的日志片段查找。原始日志可含地址、块号和请求参数，留在本机，正式测速关闭调试。

1. 搜代理的 [`Using %s %s`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1014-L1042)，确认 P 和 D 实例。只有 P 响应里有非空 KV 参数时才会把它赋给 D 请求。D 端搜 [`get_num_new_matched_tokens` 与 `update_state_after_alloc`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1956-L2002)。先看 `do_remote_prefill`，再看 `num_external_tokens`、远端块，以及引擎、主机、端口、`remote_request_id` 四项是否齐全。分配后标志会被清掉。若提示 `Got invalid KVTransferParams`，先查上游返回和代理，暂停带宽归因。
2. 用 `remote_request_id` 关联 [`KV cache transfer for request ... took`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1059-L1086)。这行的 `local_device_id` 实际填的是 `tp_rank`。两个 DP 副本都可能报 0，须另查进程到物理卡的映射。[`Finished transferring`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L743-L779) 之后还可能出现 `Failed to reformat`。分别数成功读取、未决清零、转换成功与失败，不能按该行条数发布完成量。
3. 换回 D 的本地请求号，在 [`_handle_blocked_waiting_request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3154-L3189) 查等待解除、需重放的尾部与状态变化。整段命中且无额外窗口重放时，`num_computed_tokens` 仍可退到 `num_tokens - 1` 以采样下一 token。最后在 [实际进入 running 的分支](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1320-L1351) 和对应 worker 的前向处记 step，判断是否错过调度机会。

</details>

<details>
<summary>错过一个调度步会多等多久？另测冷热、取消、失败与释放</summary>

**排队遮住了多少交接？** 在同一时钟上标记 P 完成、各 rank 最后所需页可读、D 首次执行和客户端首两个输出事件。另在相同队列、预算和页预留的调度回放中只消去[等待 KV 完成的条件](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3175-L3189)，取得 D 最早可执行时刻。例如可调度时刻为 30 和 48 ms，页在 40 ms 就绪。相对 30 ms 的对照，暴露的等页时间为 10 ms，错过调度机会又多等 8 ms。没有独立对照时只报时间线。

**边界示例**　运行中和暂停等待输入的会话合计占满槽时，[等待循环](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L918-L932)在查看完成信号前就停，下次[解阻](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3175-L3189)回 WAITING 或 PREEMPTED，仍要过[分配与预留](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1241-L1282)。另查[失败结果](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2791-L2825)，[请求级失败随完成一起汇报](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/utils.py#L168-L185)。[需要 HMA 或有多个逻辑缓存组](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2205-L2210)时按请求报错，否则[报无效块](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L638-L649)。`kv_load_failure_policy` [默认 fail](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/kv_transfer.py#L88-L91)，受影响请求[以错误结束](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2306-L2316)。显式选 `recompute` 时，[请求级失败](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3341-L3374)会把等待请求的已算长度置零，[重试仍可能命中本地前缀](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3132-L3157)。不要把重算完成计作传输成功。

| 想区分的情况 | 只改一个条件 | 对齐同一请求的证据 |
| --- | --- | --- |
| 热命中或根本没传 | 固定 P、D 和缓存盐，先用冷 D，再保留完整块重放。另做换盐对照 | [本地与 external 前缀计数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L661-L704)以 token 为单位，求窗口增量。逐组记录逻辑缺口、实际块序列和 `sum(length_list)`。全命中也可能有尾位前向或仅清理消息。 |
| 末次拉取与失败清理 | 在插件测试环境运行下述两例，再对同一故障分别设 `fail` 和 `recompute` | [读返回值](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1052-L1077)、失败集合、转换、P 回收、D 重算 token 数和客户端终态逐一核对。重算后接着验输出。 |
| P 迟迟不还页 | 只在受控模拟中延后完成通知，检查未决引用与超时日志 | [P 的延期释放](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L238-L259)用 [`VLLM_MOONCAKE_ABORT_REQUEST_TIMEOUT`，缺省 480 秒](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/envs.py#L1913-L1915)。[`ASCEND_TRANSFER_TIMEOUT`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/utils/utils.py#L87-L93)另读环境或由 RDMA 超时及重试次数推算。延长前者也会延长故障后的占页。 |

```bash
python -m pytest -q tests/ut/distributed/kv_transfer/kv_p2p/test_mooncake_connector.py \
  -k 'recv_completion_waits_for_all_submitted_pulls or request_finished_rejected_remote_prefill_enqueues_empty_recv'
```

上面两例验证状态机。设备验收再做固定输入、贪心且无投机的共置对照。先测整页边界前后一个位置，再测跨页与取消后复用。核对相同计算切分下的前若干输出 ID、首个分歧处的 logits 或 top-k，以及每个缓存组相同物理区间的内容。若整段执行与分段执行已有数值分歧，增加同卡同切分组定位，不能直接判作传输损坏。对外只保留汇总、匿名关联号和统计。

</details>

#### 并行组与流水

先去掉 connector，按卡到 rank 再到组的映射看每一层。比较相同预算的两个 TP1 和一个 TP2，多副本先查谁接单，MoE 逐步核专家分发方式，PP 分开等输入和等上次发送。

<details>
<summary>一个八卡算例和 TP、DP、EP、PP 四条最小对照</summary>

**八卡能建出哪些组？** 取常规多进程、非弹性 MoE、DP2/PP1/PCP2/TP2，按 [rank 排列](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2135-L2146)和 [DCP 约束](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/parallel.py#L590-L603)取 DCP4。rank 0 所在的 TP、PCP、DP 组依次是 (0,1)、(0,2)、(0,4)，[DCP 顺序](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2216-L2241)为 (0,2,1,3)，[EP 组](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2273-L2304)跨这八个 rank。沿 [A2 策略](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L297-L307)检查[实际分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L419-L453)。启用 EP、未配 LoRA 时，[MC2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L312-L330)要求 EP 至少 16、`num_experts // ep_world_size ≤ 24`，且 token 数已知时不超容量，所以上例仍选 ALLGATHER。配置 LoRA 且 EP 多卡则先选 ALLTOALL。有 DP 汇总时用[跨 DP 最大 token 数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L161-L181)，逐步核对日志里的 method、容量和实际通信组。

先去掉 connector，选能放下且模型支持对应并行方式的配置。[启动参数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1139-L1276)分别控制切分与副本数，[Ascend worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1439-L1457)以 HCCL 初始化后再建模型并行组。启动后逐进程记 `global rank → 物理卡 → TP/PP/PCP/DCP/DP/EP 组成员与组内序号`。按 `(engine, step, layer, 通信组, 操作序号)` 对齐 trace，不能只按第几个 AllReduce 配对。

| 路径 | 最小起点和对照 | 热点定位与否证 |
| --- | --- | --- |
| TP | 同一小模型先 `-tp 1`，再 `-tp 2`。固定解码步、有效 batch、dtype。再用两张卡比较一个 TP2 和两个 TP1 的总达标请求数 | [Core 单 rank 旁路与分发](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L724-L750) → [NPU 通信器选择](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L224-L225) → [继承的实现](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/device_communicators/base_device_communicator.py#L249-L252)。对齐各 rank 最后一个生产算子、collective 起止与下一消费者。先到者等待长，优先追晚到者的计算、图回退或 CPU 提交。融合路径另核算子。 |
| DP | `-tp 1 -dp 2`，对同一批请求检查内置分流和实际接单。先使两端空闲，再只给一端积压长请求 | 比较[每个引擎的 waiting、running](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L527-L555)、[KV 占比，1 代表 100%](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L619-L624)和首个 step。MoE 还要检查 DP 汇总与补齐量。不能由服务端口数推算引擎数。 |
| EP | 对能容纳权重的 MoE 固定 TP、DP、卡序和输入，仅切 `--enable-expert-parallel`。再固定 EP 开关，单独把步长扫过容量边界 | 记录实际 method、每个专家收到的 token、dispatch/combine 字节、最慢专家计算和 padding。先按同一批路由结果重放，区分热点专家与跨域通信。DCP 组顺序按上例另验，不能用 TP 编号代替。 |
| PP | 有对应模型与执行器支持时用 `-pp 2 -tp 2`。先并发 1，再混合长短请求，最后在相同负载下单独切微批策略 | [上次发送句柄的 wait → 非首级 irecv → 模型前向 → 非末级 isend](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L883-L924)。无前向时不收，V2 且启用 SP 时传入的 `all_gather_group` 为 `None`。按微批画相邻级时间线，区分等输入、等上次发送、层数不均和首尾排空。输出完整且尾延迟可接受才看吞吐。 |

</details>

#### 在 CPU 上复现代理分片

**把同一条 `usage` 事件切在不同字节，客户端可能读出不同的缓存命中数。** 模拟 P 报 384，D 报 512。固定代理读到完整事件时写回 384。改为两次读取，83 字节的事件有 82 种切法，78 种透传 512，只有 2 种正确写回并保留分隔。另 2 种切在第 5、6 字节后，JSON 与 `[DONE]` 粘连。这里穷举一个构造输入的切点，真实网络分片概率未知。

<details>
<summary>用 Python 验证两个在途请求的选址，再复跑错误对象、分片与 ID 列表重试</summary>

在单独的 Python 环境中运行，不装引擎。在 [Ascend 固定版](https://github.com/vllm-project/vllm-ascend/tree/24487f4f48ee99cf45d86d1c504e645549b8c1ef) 根目录核对 `git rev-parse HEAD` 为 `24487f4f…`。按[脚本说明](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L14-L21)用 `python3 -m pip install 'fastapi==0.123.10' 'httpx[socks]==0.29.0' uvicorn==0.58.0 regex`。本次用 Python 3.12.16。若环境配置了 SOCKS 代理，缺少 `socksio` 可能在创建 HTTP 客户端时就报错。另用 FastAPI 0.141.1、httpx 0.28.1 运行下方脚本，结果相同。

先在 [SharedProxyScheduler](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L397-L427) 注册两 P 两 D。让第一条请求尚未释放，第二条以同样的负载分值进入。无键时两次去不同 P。同键时同 P，D 仍分到两端。这里直接传分值 100。线上初次分配用[请求体长度](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1074-L1087)，[换算](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L251-L257)后 P 加的是估计 KV 压力，D 加的是原始字节数。

接着调用 `handle_completions_impl`，以异步假对象替换后端和调度接口，消费 `StreamingResponse.body_iterator`。每次断言[负载释放与请求结束](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1153-L1269)各一次，未重新分配。前三行对应独立、切在第 30 字节后、与 `[DONE]` 合并。打印 `384 / 512 / 512`。再查 82 个切点。最后两组固定版分别记录索引越界和列表拼接错误，仅返回首个内容事件，故依次打印 `False`、`True`。

```bash
PYTHONPATH=examples/disaggregated_prefill_v1 python3 -B - <<'PY'
import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import load_balance_proxy_server_example as p

for key in (None, "session-A"):
    s = p.SharedProxyScheduler([("a", 1), ("b", 1)], [("c", 1), ("d", 1)])
    # 第二次选址时，第一次请求还在途。
    hits = [(s.begin_request(100, key), s.pick_decoder(100)) for _ in range(2)]
    assert (hits[0][0] == hits[1][0]) == bool(key)
    assert hits[0][1] != hits[1][1]
    for src, dst in hits:
        s.release_prefill_kv(src["key"], 100)
        s.finish_request(src["key"], 100, dst["key"], 100, False)
    assert s.healthcheck()["request_num"] == 0

async def probe(parts, prompt="x"):
    async def stream(*args, **kwargs):
        for part in parts:
            yield part

    p.runtime = NS(schedule=AsyncMock(), get_client=AsyncMock())
    p.global_args = NS(enable_prefill_affinity=False, max_retries=1, retry_delay=0)
    p.assign_instances = AsyncMock(return_value=p.InstanceInfo(
        "demo", "P", 1, "D", 1, "localhost", 13701, 384))
    p.reassign_instances = AsyncMock()
    p.stream_service_response = stream
    req = NS(headers={}, body=AsyncMock(return_value=b"{}"),
             json=AsyncMock(return_value={"prompt": prompt, "stream": True}))
    response = await p.handle_completions_impl("/completions", req)
    data = b"".join([part async for part in response.body_iterator])
    assert [c.args[0] for c in p.runtime.schedule.await_args_list] == [
        "release_prefill_kv", "finish_request"]
    p.reassign_instances.assert_not_awaited()
    return data

def event(obj):
    return p.encode_response_chunk(obj, True)

first = event({"choices": [{"text": "a"}]})
usage = event({"choices": [], "usage": {"prompt_tokens_details": {"cached_tokens": 512}}})
done = b"data: [DONE]\n\n"

from collections import Counter

def cached(parts):
    raw = asyncio.run(probe([first, *parts]))
    if not raw.endswith(b"\n\n" + done):
        return "broken"
    return p.extract_cached_tokens(json.loads(raw.splitlines()[2][6:]))

for tail in ([usage, done], [usage[:30], usage[30:], done], [usage + done]):
    print(cached(tail))
cuts = [cached([usage[:i], usage[i:], done]) for i in range(1, len(usage))]
print(len(usage), Counter(cuts), [i for i, v in enumerate(cuts, 1) if v == "broken"])

err = event({"error": {"message": "demo"}})
print("error preserved", asyncio.run(probe([first, err, done])) == first + err + done)
retry = event({"choices": [{"stop_reason": "recomputed"}]})
print("ID prompt truncated", asyncio.run(probe([first, retry, done], [1, 2])) == first)
PY
```

再由单 worker 真实代理接回环假服务。让 D 以 HTTP/1.1 chunked 编码发送，事件之间留约 18 ms。依次测试独立 usage、切在 30、合并尾部、切在 5、只含 error 的中间事件。固定版依次见 384、512、512、尾部粘连、首片后截断。这组回放结束后 `/healthcheck` 显示 `request_num=0`，只能证明代理计数归零。不同的读取聚合会改变结果，稳定复现以脚本指定的切点为准。

</details>

再跑[升级版对照](#可复核的版本差异)。对真实请求，分端复核命中、最终 ID 和完整流尾，再算请求级达标。

## 组织资源 · 公开 MOD

**先按职责找入口。** 管副本看 RIDE 和 Sidecar，单看去向选 Prefix Router，量交接看 KV Transfer Observability，改计算路径再查 ADM 和流水微批。下面也保留外部系统和历史实验，部署前分开核实目录收录、宿主兼容和设备结果。

先用[副本路由](#副本路由与伸缩)检查策略是否实际改变去向。多轮服务先复算 [AMPD](#多轮调度与空窗口)，再用 [PPD](#整段交接与只传缺口) 控制搬运量。拆分变慢时，分别看[跨卡通信](#区分同机排队与跨机带宽)和[共置](#共置能否避开交接)。

<details>
<summary>按问题找项目、源码、负载边界和目录版本</summary>

按官网 `15d9414e` 的[筛选函数](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/assets/ecosystem-catalog.js#L4-L36)，将[公开登记表](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/data/ecosystem.json)按组件 ID 关联[分类表](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/data/mod-taxonomy.json#L8-L55)。只取未关闭公开展示的运行时、连接器、工具与控制面四类，再按项目去重。Prefix Router 和 ADM 有适用范围限制。Mooncake 与 PegaFlow 收录的是 vLLM 连接器，外部系统另列。Unified Communication 的[登记仍公开](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/data/ecosystem.json#L1033-L1042)，该版分类为 `retired`。[KV Transfer Observability](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/data/ecosystem.json#L1096-L1132) 只登记 CPU 冒烟证据，不能用它证明线上传输性能。

**新版目录为什么仍查不到 Unified Communication？** [官网 `c3bcc50`](https://github.com/vLLM-HUST/vllm-hust-website/blob/c3bcc50d2e6601b8b85c0f462e5ea12a494830ca/.github/benchmark-publication.toml#L1-L3) 锁定的 [`68b15c0` 分类表](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/website-publication/data/mod-taxonomy.json#L460-L469)将它列为受限运行时，宿主已集成、硬件验证待完成。项目名仍命中[发布过滤](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/68b15c0bb5cb4818578104b08920f444d9401b82/scripts/build_public_site.py#L23-L39)，因此[重放这版目录](../moe-sparse-execution/platform.md#组织资源--公开-mod)时仍不展示。下表“当前公开 MOD 目录”指旧快照的展示列表。判断能否部署，要另外核对目标宿主和设备验收。

| 分布式问题 | 公开项目 | 如何分开验证 |
| --- | --- | --- |
| 谁管理副本，续轮去哪 | [RIDE](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/README.md#L12-L38)、[控制器示例](https://github.com/vLLM-HUST/ride-controller-demo/blob/0c2cf38229c41295813fffb891bbe56ac106f5f5/README.md)、[开发模板](https://github.com/vLLM-HUST/ride-controller-template/blob/8efd2bb12e5c4a642c567cbad9d13f053233c850/README.md)、[Prefix Router](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/README.md#L50-L72) | RIDE 入门例验证模拟后端和重启。Router 把一个 TP2 服务当一个后端，默认宿主范围 `>=0.25.1,<0.30` 不含固定版，缺版本的事件回放默认拒绝。先对齐模板、块长与哈希，再看 [Lifecycle 评分](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/src/vllm_hust_prefix_router/core/lifecycle.py#L646-L675)和[显式权重](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/examples/router.lifecycle.json#L6-L22)。 |
| 哪些状态已可用 | [PD KV Transfer Opt](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md)、[KV Transfer Observability](https://vllm-hust.sage.org.ai/plugins.html#kv-transfer-observability-migration)、[IntelliStream StateAxis](https://github.com/intellistream/stateaxis-workflow-disaggregated-residency/blob/786dcfeebec2652b537d0f09544fc20e952d35e7/README.md) | 沿 [P/D 路径](industry.md#follow-a-request-through-pd-route-reserve-transfer-admit) 分开候选、目标端命中、传输完成和首次解码。StateAxis [关闭 peer transfer](https://github.com/intellistream/stateaxis-workflow-disaggregated-residency/blob/786dcfeebec2652b537d0f09544fc20e952d35e7/src/stateaxis_workflow_disaggregated_residency/__init__.py#L16-L30)，[两请求检查](https://github.com/intellistream/stateaxis-workflow-disaggregated-residency/blob/786dcfeebec2652b537d0f09544fc20e952d35e7/evidence/ecpa-contract-20261011/RESULT.json#L31-L43)有 1 次远端候选、1 次本地恢复、0 次远端分配。 |
| 谁提供数据通路 | [PegaFlow](https://vllm-hust.sage.org.ai/plugins.html#pegaflow-vllm-connectors)、[Mooncake](https://github.com/vLLM-HUST/mooncake-hust)、[官方 connector 集成](https://vllm-hust.sage.org.ai/plugins.html#mooncake-vllm-connectors) | [PegaFlow 两机 2P2D](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-pd-serving-scenario-20261027/README.md#L1-L19)用组件标定模拟 910B2 的 CPU 保存、RDMA 交接与 NPU 恢复。[本机轨迹回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-native-scheduler-20261109/README.md#L1-L16)对齐 36 次请求、687 步的调度决策与状态。另一次[两机四卡标定](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-four-card-calibration-20261029/README.md#L19-L52)改变部署，V 组 582 次执行的 [TTFT 平均绝对百分比误差](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-four-card-calibration-20261029/summary.json#L31-L39)仍达 34.1%。 |
| 哪个 rank 在等待 | [ADM](https://github.com/vLLM-HUST/ascend-distributed-metadata/blob/3b22853125d5d6a471209bdeb3ee80cae15caee9/README.md#L9-L39)、[Unified Communication](https://github.com/vLLM-HUST/vllm-hust-unified-comm/blob/b76ea8a25205edc7224f559eae384f3f079d2b39/README.md#L59-L76) | ADM 在 [CPU 组](https://github.com/vLLM-HUST/ascend-distributed-metadata/blob/3b22853125d5d6a471209bdeb3ee80cae15caee9/src/ascend_distributed_metadata/packed_sync.py#L165-L207)对 DP2/4 分别用 int32/int64 单字 all-reduce。任一 rank 一步超过 8191 token 或图模式无法编码就全组回原路径。[Qwen3-30B-A3B W8A8、DP4 三对会话](https://github.com/vLLM-HUST/ascend-distributed-metadata/blob/3b22853125d5d6a471209bdeb3ee80cae15caee9/qualifications/qwen3moe-dp4-int64-word-20260928.json#L257-L265)平均输出吞吐比旧 MOD 高 0.80%，缺原生对照及历史[回退计数](https://github.com/vLLM-HUST/ascend-distributed-metadata/blob/3b22853125d5d6a471209bdeb3ee80cae15caee9/docs/performance-evidence-review.md#L40-L70)。Unified Communication 已退出当前公开 MOD 目录，旧宿主证据覆盖 HCCL 和双卡 TP2 出字，未给加速比。 |
| 专家调度卡在哪里 | [IntelliStream EPLB Control Plane](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L12-L40) · [启用与测试](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L73-L95) | 在[子进程](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L146-L177)给每个专家[预建发送方和持有者索引](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/src/vllm_hust_eplb_control_plane/plugin.py#L119-L145)，加快生成迁移计划。两张 910B2、Qwen3.5-35B-A3B、TP2+EP 上验证了触发。world=2、40 层、逐层重排概率 10% 的 [CPU 微测](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/bench/microbench.py#L30-L58)中位数从 108 降到 2.0 ms。对照固定版 `dynamic_eplb` 的[唤醒与取计划](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/eplb/eplb_updator.py#L91-L143)，按 PID 核对 `runtime_effective`，另测主进程 `block_update_q.get()` 的阻塞与逐层搬权重时间。未测开启前后的服务吞吐。 |
| 流水是否填满 | [Pipeline Microbatch](https://github.com/vLLM-HUST/vllm-hust-pipeline-microbatch/blob/4fe263f159faf7687316a6a334ac064791754764/src/vllm_hust_pipeline_microbatch/policy.py#L206-L217)、[Prefill Microflow](https://vllm-hust.sage.org.ai/plugins.html#prefill-microflow) | PP 微批 `balanced` 先按请求数、再按总上下文分配。[四卡 910B2、Qwen3.8-27B、PP2/TP2 图模式](https://github.com/vLLM-HUST/vllm-hust-pipeline-microbatch/blob/4fe263f159faf7687316a6a334ac064791754764/docs/evidence/sage-mate-20260905-qwen38-pp2tp2-graph.md#L3-L55)下固定工作量、混合请求并发 8，开启后 P50 从 6.118 降至 5.428 s，P95 从 9.613 升至 17.320 s，输出从 132.07 降至 97.30 token/s。PP1 不适用，GDN/FA 分片另验。 |
| 控制面与宿主的边界 | [Instance Controller](https://vllm-hust.sage.org.ai/plugins.html#instance-controller)、[vLLM Local Control Host](https://vllm-hust.sage.org.ai/plugins.html#vllm-local-control-host)、[RIDE Remote Runtime Sidecar](https://vllm-hust.sage.org.ai/plugins.html#ride-runtime-bridge) | 本地宿主与远程 sidecar 提供控制接口。[SAGE 实例管理](https://workbench.sage.org.ai/#/topics/distributed-inference-control-plane?view=instances)按启动、就绪、首次接单和排空核对。[Ascend 四副本接流与缩容](https://workbench.sage.org.ai/#/group-mods?researchMod=instance-controller)仍需逐请求原始记录复核。 |

</details>

### 在 CPU 上验证控制逻辑

本次 CPU 复跑 RIDE 14、Prefix Router 50、流水微批 7、IntelliStream EPLB 73、ADM 22 和[工作负载回放](#副本路由与伸缩) 32 项，共 198 项通过。另两项 ADM 多进程 Gloo 测试在创建 TCP 设备时遇到 `Operation not permitted`，未进入集合通信。

<details>
<summary>测试路径、回退条件与部署核验。另查 StateAxis 和 PegaFlow 的证据范围</summary>

先按表中项目链接检出对应提交，每个项目单独运行。以下是本次在 Linux、Python 3.12.16、pytest 8.4.2 的复核，涉及张量的用例使用 PyTorch 2.10.0+cpu。安装各仓的测试依赖后，在各自根目录执行 `PYTHONPATH=src:. python3 -B -m pytest -q` 并追加表中路径。不要把旧版插件直接装进固定服务，先查宿主版本、补丁目标、ABI、默认开关和禁用后能否恢复。

| 入口与测试路径 | 实际测试的边界 | 本次结果 |
| --- | --- | --- |
| RIDE · `tests/test_admission.py tests/test_streaming_admission.py tests/test_kv_events.py` | [流式准入](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/src/ride/sdk/streaming.py#L7-L62)在首次非空内容时释放 Prefill 额度，流关闭才归还租约。[取消与缩容](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/tests/test_streaming_admission.py#L52-L93)检查等待者退出、重复回调和队列次序。[KV 事件](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/tests/test_kv_events.py)检验同块多持有者、版本缺口与快照重建。 | 14 项通过。模拟事件不证明服务端已完成交接。 |
| Prefix Router · `tests/test_event_recovery.py tests/test_lifecycle.py tests/test_lifecycle_load_signals.py tests/test_receipt_identity.py` | 安装 [dev 依赖](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/pyproject.toml#L23-L36)。[漏事件、旧消息、代际切换](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/tests/test_event_recovery.py#L58-L225)后先验索引可信度，再看[同负载下的前缀收益与负载反转](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/tests/test_lifecycle.py#L30-L113)。重试时核 reservation 是否转移，完成所有 choice 后才应清负载。 | 50 项通过。未验证与 v0.32 宿主互通。 |
| Pipeline Microbatch · `tests/test_policy.py tests/test_planner.py` | [轮转、撤销及逐 rank 标定](https://github.com/vLLM-HUST/vllm-hust-pipeline-microbatch/blob/4fe263f159faf7687316a6a334ac064791754764/tests/test_policy.py#L58-L123)。检查每个请求恰好归一批、取消后能回收、缺一个 stage 的代价表就拒绝 calibrated 模式。 | 7 项通过。旧[设备报告](https://github.com/vLLM-HUST/vllm-hust-pipeline-microbatch/blob/4fe263f159faf7687316a6a334ac064791754764/docs/evidence/sage-mate-20260905-qwen38-pp2tp2-graph.md#L3-L27)用 HUST Core `3e57b2f75c`、Ascend ABI `1cf88e9e6`、MOD `7115254`、异步调度、`FULL_DECODE_ONLY`。C4 功能计数不能抹掉上表 C8 的退化。 |
| IntelliStream EPLB · `tests/` | [同一映射的计划对照](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/tests/test_equivalence.py#L52-L85)核每层收发匹配、顺序与未变层。检查子进程中安装与禁用，设备阶段另开 [ENABLE 和 EVIDENCE](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L73-L95)，对齐采样热度、计划入队、主进程取出、权重生效。 | 73 项通过。上表 108→2.0 ms 为[项目 CPU 七次中位数](https://github.com/intellistream/vllm-hust-eplb-control-plane/blob/0cc25e75de26d56bec3bef27722eb4ad2147f361/README.md#L25-L40)，若计划原本就能按时交付，主进程可能没有收益。 |
| ADM · `tests/test_packed_sync.py tests/test_gloo_paths.py` | [DP2/4 的 Gloo 用例](https://github.com/vLLM-HUST/ascend-distributed-metadata/blob/3b22853125d5d6a471209bdeb3ee80cae15caee9/tests/test_gloo_paths.py#L39-L84)先跑可编码小步，再只让末 rank 报 8192。每个 rank 的 `word_dp2` 或 `word_dp4` 与 `native_sentinel_fallback` 应各加 1，第二步全组得到 8192。 | 单元测试 22 项通过。两项真实 Gloo 用例在初始化 TCP 设备时返回 `Operation not permitted`，指定本机回环也未进入 collective。不能据此确认多进程回退。 |

**实际部署怎么验 MOD 生效。** 单独保存无插件原生、安装但禁用、开启、再禁用四组的启动记录。比较各 worker PID 内同一窗口的计数差，先核无回退样本，再单列回退比例和失败分母。ADM 在 worker 中用 [`ADM_PACKED_SYNC_COUNT_PATHS=1` 与 `snapshot_path_counts`](https://github.com/vLLM-HUST/ascend-distributed-metadata/blob/3b22853125d5d6a471209bdeb3ee80cae15caee9/src/ascend_distributed_metadata/packed_sync.py#L34-L100)。[DP4 报告](https://github.com/vLLM-HUST/ascend-distributed-metadata/blob/3b22853125d5d6a471209bdeb3ee80cae15caee9/docs/performance-evidence-review.md#L16-L17)实际是 TP1、`FULL_DECODE_ONLY`，六次新会话各两轮，每轮 768/768。三对会话均值虽提高，其中两对候选首轮落后。缺少原生组时只能解释两版 MOD 的差别。

**远端候选能否变成远端分配？** IntelliStream 的 [StateAxis v0.2.0](https://github.com/intellistream/stateaxis-workflow-disaggregated-residency/blob/786dcfeebec2652b537d0f09544fc20e952d35e7/README.md#L10-L38) 在 Manager 默认关闭，启用后才绑定工作流、状态 ID 和代际。用示例配置先 `vllm-hust-ext extension check`，再 `extension plan`，比较同两条请求的 OFF/ON 身份、计数、输出和退出状态。本次单独在 CPU 上构造 [`workflow_disaggregated_residency()`](https://github.com/intellistream/stateaxis-workflow-disaggregated-residency/blob/786dcfeebec2652b537d0f09544fc20e952d35e7/src/stateaxis_workflow_disaggregated_residency/__init__.py#L32-L59)，用 `dataclasses.replace` 分别试开 `peer_transfer_enabled`、`remote_state_allocations`、`remote_prefetch`，均被拒绝。不能把候选计数写成迁移命中率。

**调度重放和时延预测分开验收。** [PegaFlow 本机轨迹](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-native-scheduler-20261109/README.md#L3-L19)用 Qwen2.5-7B-Instruct BF16、TP1、同步调度、`FULL_DECODE_ONLY`、128-token 页、每步预算 2048。36 次请求拆成单卡 24、P 端 4、D 端 8。把实测输出和连接器通知喂回调度器，逐步比较 token 选择、页号、状态、抢占和空步。它未经过跨机 RDMA。另看[四卡验证集](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-four-card-calibration-20261029/README.md#L19-L32)，V 组 582 次包含重复执行，部署改变后应重新检查部件时钟。不能把输入的真实通知时刻当成模型预测。

</details>

### 副本路由与伸缩

**先找一次决策翻转。** 取同一时刻的候选与分数，减去待检验的信号，再看旧赢家是否严格落后。SWE 回放 8 轮，每轮 32 次选址，28 次 Decode 信号非零。按 C 组公开汇总，扣掉该项后 64 次决策中没有严格翻转，有两次平局。伸缩也要看新增副本何时第一次接单，双峰回放中它没赶上任一波峰。

<details>
<summary>还原候选分数、真实共享块、KV Controller 与两组扩容预算</summary>

**有命中信号，选址就变了吗？** [四卡 910B2、两套 TP2 的旧版 eager 诊断](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/prefix-router-qwen35-tp2-20261024/README.md#L13-L32)中，Qwen3.5-35B-A3B 的 20 条“共享前缀”输入按首个 2,048-token 块分出 [18 种取值](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/prefix-router-qwen35-tp2-20261024/README.md#L69-L76)。另一组 [SWE C4 消融](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/prefix-router-load-signals-20261116/README.md#L80-L104)共 8×32 次决策，Router 排队信号始终为零。每轮有 28 次 Decode 信号非零，但从 C 组[记录的分数](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/prefix-router-load-signals-20261116/swe-c4-ablation.json)减掉该项，所选后端从未严格落后。平局和后续状态仍需重放验证。另看 [RIDE KV Controller](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/e0f197a285a0b30bbcf413ecd6ed302004ef0fdf/reports/kv-controller-routing-20261119/README.md#L1-L24) 从在途 prompt 负载扣除估计可复用量，两张 A6000 上 24、48 个程序各三对，整批用时[中位降幅](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/kv-controller-routing-v1.json)为 4.35%、14.71%，仅后者过 5% 门槛。这里没有跨副本搬 KV 的证据。

项目公布了汇总和源文件哈希，未发布当次逐请求候选日志，无法独立复算每次选择。

**扩出的副本赶上峰值了吗？** [RIDE + Ray 回放 Azure Code](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/f60e4b15eb8224fbbe26c93bca9faee1dba524d7/reports/instance-controller-scaling-20261120/README.md#L8-L59)，四张 RTX A6000 跑 Qwen2.5-7B-Instruct，对照固定两副本。单峰动态 1–3 副本，[第三个副本启动后 283 s 接单](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/f60e4b15eb8224fbbe26c93bca9faee1dba524d7/reports/instance-controller-scaling-20261120/README.md#L61-L83)，全量 P95 从 449.89 降到 344.56 s。双峰动态 1–4 副本，第三个副本在峰间首次接单，两峰内各只有两个副本接流，P95 从 398.55 到 399.78 s。每种负载仅一对，窗口内平均预约 2.085、2.060 个模型副本，都超过预算 2。平台始终保留四卡，不能据此算节省费用。

重放上面几组数据时，保留各自的采样和负载边界。

- [旧 Prefix Router 诊断](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/prefix-router-qwen35-tp2-20261024/README.md#L15-L26)用 BF16、vLLM 0.23.0+empty、Ascend 0.23.0.post1、每后端 4 槽、chunked prefill，闭环 C4，每种策略轮换三次。[SWE 消融](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/prefix-router-load-signals-20261116/README.md#L80-L94)是另一组，每后端 2 个连接，活跃请求、Decode、代理队列权重分别取 `0/0/0`、`4/0/0`、`4/1/0`、`4/0/1`。四张 Ascend 卡（未记录具体型号）、同款 BF16 模型、eager、两套 TP2。八条公开 SWE 轨迹中每窗启动四条。每臂两个 600 s 窗口，每窗 28 条请求在窗内完成、4 条排空。每窗 23/32 次预测有命中，同窗后端报 141,312/210,970 个查询 token 命中。前者以决策为分母，后者以 token 为分母。该版遇盐会回退，所以这批请求省略了盐，允许跨会话复用。
- [KV Controller 0.1.6](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/e0f197a285a0b30bbcf413ecd6ed302004ef0fdf/reports/kv-controller-routing-20261119/README.md#L3-L22)用 Qwen2.5-0.5B-Instruct，每副本 512 MiB 设备 KV、1 GiB 原生 CPU KV，按需回载，无投机预热。SWE-smith 两批轨迹，重复批次反转顺序，保留工具等待和路由耗时。24 个程序每臂分别 479、479、497 条，48 个程序分别 965、965、1021 条。
- [Instance Controller](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/f60e4b15eb8224fbbe26c93bca9faee1dba524d7/reports/instance-controller-scaling-20261120/README.md#L3-L24)用 BF16、RIDE 0.3.6，从两个已就绪副本开始，先动态后固定，不限制并发或业务超时。单峰每臂 6870 条，1180 s 内峰值 19 req/s 持续 180 s。双峰每臂 10,050 条，2000 s 内先 19 req/s 持续 90 s、后 27 req/s 持续 100 s。两者均未通过[平均预约 ≤2 且 P95 ≤固定组 105%](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/f60e4b15eb8224fbbe26c93bca9faee1dba524d7/reports/instance-controller-scaling-20261120/README.md#L61-L81)的联合门槛。

</details>

<details>
<summary>从 SWE 的八条样本到固定到达。核对盐、连接池、闭环分叉与缩容</summary>

**复用工作负载。** [SWE Prefix Reuse 快速入口](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/README.md#L14-L56)用 `pip install -e '.[prepare]'`，对样例 `data/open-swe-sample.json.gz` 运行 `swe-prefix-reuse prepare`，先锁 tokenizer、模板、接受会话集和实际上下文上限。`run` 指向 `/v1/completions`，`--chips` 填参与实验的总卡数。先一条会话确认 prompt ID 回显、增量 ID、盐、usage 与正常结束，再增加并发。工具用[闭环续轮](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/README.md#L83-L101)，响应变慢会改变下轮到达，漏 ID 时不以文本重新分词补齐。改测突发与伸缩可按[组内 Azure、Mooncake 轨迹说明](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/README.md#L769-L778)记录真实或缩放后的到达间隔。只有元数据时只验证队列和容量，不能声称重现原始前缀。

**按会话到达率测伸缩。** 同一工具另有 [`swe-session-arrivals`](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/docs/SESSION-ARRIVALS.md#L7-L42)。按顺序每隔 `1/rate` 秒投一条新会话，续轮等上轮完成并通过检查，再加计划中冻结的等待。TraceLab 的相邻首输出间隔在这里用作合成等待，不能解释成实测工具用时。直连原生 DP 时，开 `--data-parallel-size N` 后，闭环按通道序号、固定到达按会话序号对 N 取余。都要看后端实际 rank。经代理时先确认它是否保留这个请求头。

- 从[生成计划](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/docs/SESSION-ARRIVALS.md#L44-L82)起，用同一 prepared 文件、profile 和种子，`prepare --provider codex --rate 0.1 --duration 1800 --seed 20261002` 需要 180 条不同且通过上下文检查的轨迹。样例仅八条，不能循环填充。缺真实数据时先跑下列合成用例。
- 按[回放参数与计时定义](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/docs/SESSION-ARRIVALS.md#L84-L123)先只改变 `--connections`，记录计划投放、客户端发起、请求头发出、服务接单四个时刻，分别算从计划和实际发起到首字的时长。观察窗后排空的 token 不计入本协议吞吐，与下节的含排空口径分列。再固定连接池，改变副本数，比较排队、未完成会话与最差续轮。
- [本机回环用例](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/tests/test_arrival_runner.py#L28-L80)里，仅给一个 HTTP 连接，首轮按 100 会话/s 投 0.1 s，模拟每次回复延迟 20 ms，续轮要等 999 s。十个会话都发起了，连接等待最大值超过 100 ms，排空后十个会话全未完成，协议仍可有效。另有[闭环 DP 亲和](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/tests/test_runner.py#L27-L60)和逐字节解析。以下从 SWE 项目根目录运行。本次用 Python 3.12.16、aiohttp 3.14.5、pytest 8.4.2，32 项通过。

```bash
PYTHONPATH=src:. python3 -B -m pytest -q tests/test_arrival_plan.py tests/test_session_profile.py \
  tests/test_arrival_runner.py tests/test_client.py tests/test_runner.py
```

**缩容与异常退出分开演练。** 先用[本地控制器示例](https://github.com/vLLM-HUST/ride/blob/babba3b4a2cc9c30eda9a55367a52940cd1dc023/README.md#L7-L30)记录启动、模型就绪、首次接单、停止分流、最后请求结束、释放资源六个事件。计划缩容先封住新分配，再排空或迁移在途请求。意外退出先撤销失效路由和缓存归属，再决定重试或报错。对长流比较最后已提交 ID 与接管后的首个 ID，核对超时、重复输出、漏输出、残留引用和新副本达到目标负载的时间。成本用分配卡数的时间积分，另报实际接单卡时。

</details>

### 整段交接与只传缺口

RIDE PPD 的四张 910B2 每组 100 个会话、452 次请求。把对照从全传换成仅补缺口，Dynamic 的吞吐优势从 **3.29 倍缩到 1.012 倍**。352 次续轮决策全部留在 D，Static 与 Dynamic 逐条相同。再找两条路径都被选中的负载才能测动态判断的贡献。

<details>
<summary>四条路径的字节、TTFT、TPOT 和 46 份离线复算结果</summary>

**续轮留在 D，省了搬运还是赢在动态决策？** 对照[多轮迁移](papers/02-disaggregation-1.md#多轮请求该跟随原状态还是搬迁)和 [SAGE 多轮交接](https://workbench.sage.org.ai/#/topics/pd-disaggregation?view=analysis&problem=multiturn-handoff)。[RIDE PPD](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L7-L21) 在[四张 910B2](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L71-L78)跑 Qwen2.5-14B-Instruct BF16，2P2D、每实例 TP1，共享 1 Gbit/s 回环 TCP。[实验版本](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/raw/platform.json#L2-L9)为 HUST 开发构建与 RIDE 0.3.4。ShareGPT 100 个会话各走固定实例对，续轮接各自上轮生成。每组 452 次请求、124,713 个输出 token，吞吐计时从首条计划投放至最后完成，时延对 352 次续轮取均值。

| 路径 | 总载荷 GB | 输出 token/s | 续轮 TTFT ms | 续轮 TPOT ms |
| --- | ---: | ---: | ---: | ---: |
| 整段 PD | 63.208 | 240.91 | 45,589 | 29.12 |
| 只传缺失位置的 PD | 10.069 | 783.66 | 727 | 35.64 |
| Static PPD | 2.436 | 794.89 | 131 | 36.01 |
| Dynamic PPD | 2.436 | 793.39 | 128 | 35.96 |

两种 PD 的[逐请求计算与命中](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/tables/by_request.csv)相同。[只传缺失](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L35-L47)要求 D 的历史整块仍在，[不符即报错](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/ride_ppd/connector.py#L169-L188)，未验证驱逐后的补发。换这条基线，Dynamic 的相对吞吐从 3.29 倍降到约 1.012 倍（+1.24%），单次对照不足以证明稳定领先。TTFT 仍明显较低，TPOT 略高。[动态策略](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/ride_ppd/policy.py#L43-L94)关闭短输入捷径后，[352 次决策](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/tables/decisions.csv)全部选 D，与 Static 逐条相同。要验证动态选择，还缺两条路径都被选中的负载。可在[项目根目录](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/README.md#L5-L16)用 `python3.11 -B ride-ppd/reproduce.py --dest /tmp/ride-ppd-tables` 离线复算。另用[作者引擎回放](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/README.md#L32-L40)，把未测项分别默认指向 P 和 D，核对已测请求的选择是否改变。

[原始协议](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-28-ride-ppd/README.md#L7-L21)按每秒 1 个新会话泊松到达，温度 0.8、忽略 EOS、固定生成预算，首轮和续轮合计吞吐。只传缺口另作[传输范围对照](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-28-ride-ppd/README.md#L35-L47)，不并作第四种调度策略。一次 Static 复测未完成，单列在[版本记录](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ppd/SNAPSHOTS.md)。本次在下节 `db0089b6` 的公开归档用 Python 3.11.18 运行 `reproduce.py`，生成的 46 个文件均与已发布版本逐字节一致。归档另有 `input_checks.csv`、`upstream.csv`、`used_cells.csv`，这条命令不重建它们，不能据此声称独立生成了原始输入或跑过作者引擎。

</details>

### 多轮调度与空窗口

**10 秒没有首字样本，P 就空闲吗？** [RIDE AMPD 的公开复现](https://github.com/vLLM-HUST/pd-kv-transfer-opt/pull/8)只复现[同题中的 AMPD](papers/02-disaggregation-1.md#多轮请求该跟随原状态还是搬迁)的在线部分。`share03` 把空窗当 0，`carry01` 有历史时沿用旧值。两次四卡 910B2 回放各 100 个 ShareGPT 会话，100 个首轮加 352 次续轮，共 452 次请求。每组生成 124,713 个 token，逐请求去掉首个后得到 124,261 个相邻间隔。

**沿一个真实请求看。** [会话 23 第 3 轮](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/decisions.csv#L735)选中 P0 时 `selected_n=0`，已有 1 个待处理请求。[出队时](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/queues.csv#L737)队深已到 5，[入队到出队](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/analyze.py#L74-L103)等了 1,419 ms，所在预填充批次用时 37.5 ms，TTFT 为 1,848 ms。91 个历史位置中有 90 个已有 KV，D1→P0 搬 90 × 196,608 B，P0→D1 回 16 × 196,608 B，D 还需算一个位置。[另一轮](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/decisions.csv#L43)由 D0 本地算 17 个位置，两向零字节，TTFT 为 104 ms。归属、历史和到达都可能变化，不能把时差全归给网络。

**只换验收条件。** 以客户端实际发起 `begin` 算首字，门槛 350 ms。对首字合格的请求，再用 40 ms 分别限制平均间隔、全部间隔或至少 95% 的间隔。每组只有一条单输出，只验首字。请求/s 统一除以首条计划投放到整组排空的秒数。

| CPU 复算 | 首字过线 / 452 | 过线间隔 / 124,261 | 首字 + 均值 | 首字 + 全部（请求/s） | 首字 + 至少 95%（请求/s） |
|---|---:|---:|---:|---:|---:|
| share03，190.55 s | 351 | 106,597 | 234 | 11（0.0577） | 45（0.2362） |
| carry01，160.49 s | 443 | 104,165 | 285 | 9（0.0561） | 51（0.3178） |

首字和均值都改善，**严格联合达标却少两条**。按输出长度分组，每轮都有 68 条不超过 64 个 token，两轮各有 9 条严格达标。其余 384 条较长请求从 2 条降到 0 条。每组只跑一次，不能据此认定策略优劣。验收前先约定判据和长度分层，再配对复测。

<details>
<summary>复跑原脚本和逐请求计算，改一个条件重排结果</summary>

**CPU 复算。** 在干净的临时检出按[项目说明](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/README.md#L5-L18)运行，保留断言，`analyze.py` 会重写归档 CSV。本次使用 Python 3.12.16，7 项测试通过，核验 `raw.sha256` 的 145 项后重建 9 份 CSV，差异为零。

```bash
git clone --filter=blob:none --no-checkout https://github.com/vLLM-HUST/pd-kv-transfer-opt.git
cd pd-kv-transfer-opt
git sparse-checkout set ride-ampd ride-ppd results/2026-12-31-ride-ampd results/2026-12-28-ride-ppd
git checkout --detach db0089b6d961bf4285491101e7c3724a10d3da60
python3 -B ride-ampd/tests.py
python3 -B ride-ampd/analyze.py
git diff --exit-code -- results/2026-12-31-ride-ampd
```

在同一检出运行下段。[客户端单调时钟](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/evidence.py#L9-L30)按请求顺序存成连续的无符号 64 位时间戳，按各自输出长度切开，不能把两条请求的首尾连起来。[项目含排空分母](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/analyze.py#L108-L128)用于速率。三个联合条件为本页追加，原表分别统计首字和间隔。

```bash
PYTHONPATH=ride-ampd python3 -B - <<'PY'
from pathlib import Path
from evidence import read, clocks
for arm in ("share03", "carry01"):
    d = Path("results/2026-12-31-ride-ampd/raw/out") / arm
    rows, _, _ = read(d)
    t = clocks(d, rows)
    start = min(r["planned"] for r in rows if r["turn"] == 1)
    sec = (max(r["end"] for r in rows) - start) / 1e9
    assert len(rows) == len(t) == 452
    assert len({r["session"] for r in rows}) == sum(r["turn"] == 1 for r in rows) == 100
    assert all(r["ok"] and r["out"] == r["target"] for r in rows)
    assert sum(r["out"] for r in rows) == 124713
    first = ok = total = strict = relaxed = avg = long_strict = 0
    for r in rows:
        a = t[r["id"]]
        on_time = a[0] - r["begin"] <= 350_000_000
        n = len(a) - 1
        k = sum(y - x <= 40_000_000 for x, y in zip(a, a[1:]))
        first += on_time
        ok += k
        total += n
        strict += on_time and k == n
        relaxed += on_time and 100 * k >= 95 * n
        avg += on_time and a[-1] - a[0] <= 40_000_000 * n
        long_strict += on_time and len(a) > 64 and k == n
    print(arm, first, ok, total, avg, strict, relaxed, long_strict,
          round(sec, 3), round(strict / sec, 4), round(relaxed / sec, 4))
PY
```

</details>

<details>
<summary>追两向载荷、空窗积压、实际版本与负结果。核 43 次传输及同卡切分</summary>

这组未复刻部署搜索，交接方向与 PPD 不同，无法替 PPD 证明动态决策获益。

1. [按会话固定 D](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L48-L54)。先找近 10 秒平均 TTFT ≤315 ms 的 P。若都超限，再看归属 D 的平均 ITL 是否 ≤34 ms。还不满足才[比较排队和两向交接成本、重排前三条](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/policy.py#L35-L100)。这是控制器的反馈窗口，客户端验收阈值另算。
2. [按物理边界验字节](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L65-L71)。总输入长 N，前轮历史 H，已完成前向的历史 `h=max(H−1,0)`。远端路径先 D→P 取 `[0,h)`，再 P→D 回 `[h,N−1)`，D 处理最后一个输入位置。本地直接在 D 做预填。每位置 `48 层 × 8 头 × 128 维 × K/V 两份 × 2 B = 196,608 B`，页长 128。主组 D→P 13,035,307,008 B，P→D 1,645,608,960 B，只看后一方向会漏约 89%。[累计工作量](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L19-L25)核对 `29,160 新增 + 352 末位 = 8,370 P 实算 + 21,142 D 首步`。
3. **只换空窗口规则。** [两次实机回放](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L27-L42)沿用四卡 910B2、Qwen2.5-14B-Instruct BF16、2P2D、每实例 TP1，双向共享同机 Host TCP 1 Gbit/s，未用 NIXL/RDMA。[版本回执](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/raw/platform.json#L1-L12)为 vLLM `0.23.0+empty`、Ascend `0.23.0.post1`、RIDE `0.3.4`。[ShareGPT 100 会话](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L5-L17)采用相同增量输入、预算与首轮计划，泊松 1 会话/s、种子 42、温度 0.8、忽略 EOS，续轮接各自真实生成。每组完成 452/452，输出 124,713 token。每个条件只跑一次，续轮内容和到达可能分叉。

| [窗口约定](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/boundary.csv) | 远端请求 / 其中续轮 | 从计划首投到排空 | 输出 token/s | 请求平均 TTFT | 全部相邻 token 平均 ITL |
| --- | ---: | ---: | ---: | ---: | ---: |
| [share03，空窗取 0](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/share03-metrics.csv) | 107 / 79 | 190.55 s | 654.48 | 2079 ms | 37.85 ms |
| [carry01，有历史时沿用上次值](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/carry01-metrics.csv) | 22 / 4 | 160.49 s | 777.09 | 138 ms | 38.02 ms |

主组 82 次选中空窗 P，其中 48 次已有积压。另一组最后一次选远端约在第 11 秒，最后一次路由约在第 152 秒，旧值也可能因不再派单而长期不刷新。看 [`decisions.csv`](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/decisions.csv) 的 `rule、selected_n、pending、worker、owner`，按 ID 关联 `queues.csv` 和后端实际执行。主组 285 次代价比较全部留在 D。要测代价分支两种去向，另查 [`pressure03` 的 7 次去 P、3 次留 D](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L89-L93)。验证重排用 `order04`，自然回放只改变过一次队首。

**复现前先查失败。** [状态与数值检查](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L95-L116)里 11 对贪心输入有一对输出不同，29 个输入位置在同卡也能复现切分差异，改成同样的 28+1 后跨卡和单卡前五名及 8 个输出才一致。小测比对了 43 次传输与 23 次尾页恢复，正式回放只核计数和范围。`share01` 因收发争用缓冲中止，`share02` 在 D 端图更新与导出并发时出现拷贝错误，均未混入正式分母。看[运行次序](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/README.md#L20-L82)，先做数值检查、重标定，再跑压力和队列用例。超出图档、发生抢占或丢页应将该轮单列。

</details>

### 区分同机排队与跨机带宽

**提高网口上限后，省下的时间在哪？** 复算 C09 的[正式四轮](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-03-swe-c09/experiments/native.json)和[逐请求记录](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-03-swe-c09/experiments/native-requests.jsonl.gz)，两机各四张 910B2，Qwen3.5-35B-A3B BF16、2P2D、各 TP2/EP2。每机四个 TX 口，限速按低、高、高、低排列，排除资格轮。每档合计 16,128 个请求、32,256 个输出，按两次排空时间之和计速率。

| 每口上限 | P 单口实测 TX 均值范围 | 合计交接载荷 / 总时长 | 末 rank 排队 | 提交到结束 | 最后结束到 D ready | 输出 token/s |
|---|---|---|---:|---:|---:|---:|
| 12.5 Gbit/s | 12.08–12.20 Gbit/s | 47.94 Gbit/s | 842.8 ms | 68.2 ms | 24.7 ms | 111.804 |
| 25 Gbit/s | 15.20–15.92 Gbit/s | 61.78 Gbit/s | 89.2 ms | 31.1 ms | 25.6 ms | 144.139 |

降幅最大的是排队。每档八个端口均值来自两轮 × 四口。合计载荷按 `8 × Σdescriptor_bytes / Σdrained_s` 换算，包含空闲。各时段取逐请求均值，提交到结束含软件开销。D ready 还没到客户端首字，后者又等 55.8 / 60.8 ms。每条仅输出两个 token，两档分别判对 14,735 和 14,764 条关键词请求，不能外推长生成。

<details>
<summary>同机 TailGuard 与跨机 C09 对照。复核限速、排空、字节和排队</summary>

**交接慢在收包，还是上一笔没退队？** [TailGuard 回放](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-23-tailguard-stream-2p2d/README.md#L94-L104)用同机八张 910B2、Qwen3.5-35B-A3B BF16、2P2D、每实例 TP2/EP2、双侧 APC，10 个闭环客户端回放 200 条 SWE 请求，固定历史输出。两端改用锁页缓冲、独立流[逐视图非阻塞拷贝、整批同步](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/tailguard-tcp-pilot-1p2d/stream_2p2d/staging.py#L68-L84)，同端口仍串行。不限速时，[平均交接](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-23-tailguard-stream-2p2d/README.md#L60-L72)从 6,004 降到 407、405 ms，收包只从 76 变为 73、68 ms。[较晚收到响应头的分片](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-23-tailguard-stream-2p2d/README.md#L19-L44)，等前一笔就绪的时间从 4,193 降到 89、101 ms。[含排空吞吐](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-23-tailguard-stream-2p2d/README.md#L3-L11)从 64.62 到 153.57、170.66 token/s。共享 1 Gbit/s 时，12,291 个输出 token 对应 27,641,774,080 字节，理想上限 55.58 token/s，实测 53.85、53.76。混合限速的 L 轮剔除。只覆盖主机 TCP 回放，不能推算自然生成或跨机 RDMA。

**复算条件**　[TailGuard 校验脚本](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/tailguard-tcp-pilot-1p2d/stream_2p2d/README.md#L5-L12)会[逐字节比较](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/tailguard-tcp-pilot-1p2d/stream_2p2d/verify.py#L32-L39)重建表，请用[项目指定的 Python 3.11](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/tailguard-tcp-pilot-1p2d/stream_2p2d/README.md#L42-L44)。用 3.11.18 复算全表可通过。换成 3.12.16，`baseline/summary.json` 中[平均在途请求数](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/tailguard-tcp-pilot-1p2d/stream_2p2d/analyze.py#L165-L174)相差约 1.8×10⁻¹⁵，已足以触发断言，吞吐和交接时延未变。

**跨机只改端口限速呢？** [C09 原生交接](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-03-swe-c09/README.md#L24-L43)用同一模型和并行度，两机各四张 910B2，另有[部署版本与负载](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-03-swe-c09/experiments/deployment.json#L12-L30)。两端每口 TX 由 12.5 提至 25 Gbit/s，每档跑两次、顺序互换。按[总输出除以总排空时间](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-03-swe-c09/experiments/native.json)，吞吐从 111.804 到 144.139 token/s。每轮 8,064 条[工具回复关键词核验](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-03-swe-c09/README.md#L5-L11)仅输出 16,128 个 token，[实际交接页数](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-03-swe-c09/README.md#L12-L22) P95 为 1，不能据此预测长输出。

**离线检查这两组数字。** 如果按前文稀疏检出，先补齐上轮主机连接器的源码快照。[重建器](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/tailguard-tcp-pilot-1p2d/stream_2p2d/install.py#L1-L15)依赖它。本次复核了上述 3.11 与 3.12 的差异，C09 的 [`verify.py`](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-03-swe-c09/verify.py) 也通过。它核验冻结索引和既有记录。若需重建输入，还要[准备原始公开轨迹和 tokenizer](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-03-swe-c09/README.md#L45-L55)。

```bash
git sparse-checkout add tailguard-tcp-pilot-1p2d \
  results/2026-12-23-tailguard-tcp-2p2d/snapshot \
  results/2026-12-23-tailguard-stream-2p2d results/2026-12-03-swe-c09
python3.11 -B tailguard-tcp-pilot-1p2d/stream_2p2d/verify.py results/2026-12-23-tailguard-stream-2p2d
python3 -B results/2026-12-03-swe-c09/verify.py
```

- TailGuard 的[比较条件](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-23-tailguard-stream-2p2d/README.md#L94-L100)为两容器同机、每实例 16 槽、分块预算 4096、D 端 `FULL_DECODE_ONLY`、两侧各自 256 GiB 池。12 个会话先预热 12 条，P 额外延迟 9.92726 ms，四个发送进程共享限额。新版 L 的 400 个分片里 355 个不限速、45 个限速，不能和上轮有效的 L 混用。若只调整发送顺序，先用 `总输出 × 10⁹ / (8 × 载荷字节)` 核对共享 1 Gbit/s 下的理想上限。
- C09 的[固定计划](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-03-swe-c09/README.md#L5-L17)来自 32 个 SWE-bench Pro 任务，种子 216，96 个客户端各 84 条，首条在 2 秒内投放，此后闭环。自然 EOS，双侧 APC，每 rank 初始共享池 8 GiB，[软件栈](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-03-swe-c09/experiments/deployment.json#L12-L31)用 Mooncake NPU 0.3.11.post1。一次成功交接按两个 rank 合计 `64,389,120 B 状态 + 41,943,040 B × 实收 attention 页数`。每页 2048 token，不能按原 prompt 长度估流量。[原生四轮](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-03-swe-c09/README.md#L26-L43)两端各四口，另列资格轮和中断重跑。逐请求对齐分配、安装完成和首步，端口实际有效载荷与 TX 上限分列。整段改在本地续算时，作者还观察到两档吞吐提高而 TTFT P95 同时上升。

接上面的稀疏检出，分别汇总两档，保留四轮所有完成请求。`alloc_to_ready_ms` 从 958.9 降到 167.9，`TTFT_ms` 从 1,645.8 降到 1,266.8。各字段有包含关系，不能相加当作端到端时间。

```bash
python3 -B - <<'PY'
import gzip, json, statistics
from pathlib import Path
d = Path("results/2026-12-03-swe-c09/experiments")
arms = json.loads((d / "native.json").read_bytes())["arms"]
with gzip.open(d / "native-requests.jsonl.gz") as f:
    rows = list(map(json.loads, f))
for cap in (12.5, 25):
    ks = [k for k, a in arms.items() if k.startswith("round-") and a["Gbps_per_TX_port"] == cap]
    rr = [r["arms"][k] for r in rows for k in ks]
    assert len(ks) == 2 and len(rr) == 16128
    sec = sum(arms[k]["service"]["drained_s"] for k in ks)
    size = sum(r["descriptor_bytes"] for r in rr)
    print(cap, sec, size, size * 8 / sec / 1e9, sum(r["label_correct"] for r in rr))
    print("token/s", sum(r["completion_tokens"] for r in rr) / sec)
    for host, op in (("P", "TX"), ("D", "RX")):
        v = [p[op]["mean_Gbps"] for k in ks for p in arms[k]["ports"][host]["wire"].values()]
        print(host, op, min(v), max(v))
    for key in ("last_rank_queue_ms", "submit_to_end_ms", "last_end_to_ready_ms",
                "alloc_to_ready_ms", "ready_to_client_first_ms", "TTFT_ms"):
        print(key, statistics.mean(r[key] for r in rr))
PY
```

</details>

### 共置能否避开交接

MuxPD 让两阶段共享卡。两张 NPU、TP2+EP 的混合长短请求，按首字、TPOT 与最大非空文本事件间隔联合验收，原生到 MuxPD 从 10/229 改善到 128/229。另一次 TP4 docchat 却从 147/181 降到 125/181。先看达标分母，文本事件还可能合并多个 token。

<details>
<summary>对齐 wl38 的 229 个请求、TP4 反例与归档重建</summary>

另一条可检验的路径是让 P、D 共享卡。[MuxPD](https://github.com/vLLM-HUST/vllm-ascend-MuxPD-hust/blob/97bfb26237cfe725f96eaa6d8b43fb3954974ab2/docs/evidence-scope-20261114.md#L10-L25)把普通服务、Manager 接入、历史 guard 和可选 ROW 布局的资格分开。先看[wl38 默认模式](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ca7ded1a8ff5f604daa49d52316f67784316fb0b/reports/tech-outcomes-20261117/muxpd/ENVIRONMENT.md#L18-L47)对原生 chunked prefill 的配对。两张 NPU 跑 Qwen3.5-35B-A3B BF16 语言部分、TP2+EP、异步调度、关闭 APC、16 槽、上下文和批 token 上限均为 16,384，`FULL_DECODE_ONLY`。MuxPD 使用独立调度器和 worker，每次推进四层预填。历史日志缺少[当次卡型与驱动清单](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ca7ded1a8ff5f604daa49d52316f67784316fb0b/reports/tech-outcomes-20261117/muxpd/ENVIRONMENT.md#L57-L67)，相邻记录指向 910B2。

- [`wl-2wiki-r1.6`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ca7ded1a8ff5f604daa49d52316f67784316fb0b/reports/tech-outcomes-20261117/muxpd/ENVIRONMENT.md#L125-L139)按 1.6 req/s、120 s 泊松窗口、种子 38 投放 45 个长请求和 184 个短请求，关闭思考、强制输出预算。两臂各 229 条成功、29,880 个输出 token，先开 MOD 再测原生，各一轮。计时从计划开始到最后成功文本事件。TTFT 从计划到达起算，短请求 ≤1 s、长请求 ≤3 s，另需 TPOT ≤100 ms 且最大非空文本 SSE 间隔 ≤500 ms。
- [逐请求复算](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ca7ded1a8ff5f604daa49d52316f67784316fb0b/reports/tech-outcomes-20261117/muxpd/README.md#L76-L107)按原生→MuxPD 的次序，达标从 10/229 到 128/229，吞吐从 161.68 到 199.37 token/s，SSE 间隔中位数却从 27.11 到 53.12 ms。另一个 [TP4 docchat 反例](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ca7ded1a8ff5f604daa49d52316f67784316fb0b/reports/tech-outcomes-20261117/muxpd/README.md#L69-L74)达标从 147/181 降到 125/181。事件与 token 数可不同，不能用这份报告证明逐 token 等价或跨机少搬了 KV。
- 在 [benchmark 固定提交](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ca7ded1a8ff5f604daa49d52316f67784316fb0b/reports/tech-outcomes-20261117/muxpd/README.md#L128-L140)的 `reports/tech-outcomes-20261117/muxpd` 运行 `python3 -B recompute.py --check` 和 `python3 -B test_recompute.py`。本次 CPU 核对了 24 份记录和 9 项测试。复用[新补齐的 PegaFlow 等配对分母](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/README.md#L20-L24)时保留各自时窗，分别算批次墙钟、固定观察窗和含排空吞吐。

</details>



## 单机怎么区分容量和带宽

先确认首个 token 从哪侧发出。若 P 直接流给客户端，交接等待可能落在第一、第二个输出之间。固定其他条件，先只改 D 可用块数，看首次提交前的等待。再只调传输量或服务速率，看最后完成提前后 D 首步是否一起提前。

<details>
<summary>从单卡基线到四卡配对。读懂传输日志和联合达标吞吐</summary>

## A single-host experiment that separates bandwidth from capacity

设一个可证伪的问题：**拆 P/D 后的首个 token 间隔变长，是 KV 搬得慢，还是 D 在等页？** 先确认第一个客户端 token 在哪侧发出：若由 P 流出，交接延迟可能可见于第一个到第二个 token 的间隔，而不在 TTFT。不能把“D 首个 runnable step”和“客户端首个 token”当成同一时钟事件。

1. **固定比较单位。** 以单机 1–8 张 910B2 为例，先记录芯片拓扑、CANN、固定平台的两份 SHA、实际 connector/缓存布局及图模式。若所选模型以 TP2 放得下且该配对支持同机 P/D，四卡比较 **两套共置 TP2 副本** 与 **1P(TP2)+1D(TP2)**；还可测聚合 TP4，但不要将其与前两者混报。单卡只做阶段/重算成本基线；没有相应 connector 时保留共置结果，不把 CPU 拷贝当 P/D 实测。
2. **先拿证据再改配置。** 每个 request/attempt 对齐 P 结束、D 拿页、拷贝首提交/末完成、D 可运行、D 实际首步和客户端 token；逐 rank 保留 bytes、持有未用的页及 collective 时间线。可重叠的事件画在同一轴上，不相加；跨主机无校时则用单端间隔与握手，不直接相减。Ascend [集群分析说明](https://github.com/Ascend/msprof-analyze/blob/6607a546c64534ae2a8061dd5fa3dd5d9abff7f1/docs/en/user_guide/cluster_analyse_instruct.md#L23-L37)建议 Level1 或以上以取通信矩阵；缺失的 transit/wait 值不是实测零。
3. **做一对能推翻判断的反事实。** 固定到达、前缀、长度、路由和精度，在每请求待传字节近似不变时只改 D 的可用块预算，若延迟只落在“拿页前”，不应先改 transport；固定可用块和在途并发，只改传输 payload 或受控传输服务率，若末完成变早而首步不动，沿时间线找仍在阻塞首步的依赖。记录预算变化后的 admission/拒绝，不能只算幸存者。分别报 P99 TTFT、P99 ITL、单位时间同时满足 TTFT/ITL 门槛的请求数，以及总 offered load。单机能验证等待顺序和暴露代价，不能验证跨机 RoCE 拥塞、CXL 一致性或超节点规模。

**日志里的 transfer 是哪一段？** 固定版 Mooncake P2P 在[取得远端元数据后](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L824-L847)才开始计时，包含[拼装地址列表和 `batch_transfer_sync_read`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1022-L1077)，不含[所有拉取结束后按需重排](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L749-L779)。同字节、同并发下对比连续与碎片页，分别记录列表长度、组装和读取耗时，不能用日志总时长倒推链路带宽。[HCCL 单测](https://github.com/huawei-csl/pytorch-hccl-tests)用来对照模型侧同一 collective、rank 映射、dtype 与消息大小；单测正常仍可能有线上争用或慢 rank，不能替代 P/D 拉取。

**读论文时也做同一个检验。** [TraCT 2026，§5.1–5.3](https://arxiv.org/html/2612.13607v1#S5) 在两个 A6000 节点、1P1D、100 个 ShareGPT 会话下，TraCT/LMCache 原始吞吐是 **5.45/5.61 req/s**，但按 TTFT≤400 ms 且 ITL≤100 ms 计的 goodput 前者约为后者 **1.9×**。变好的是按时返回的请求数，不是 decode 算得更快；GPU prefix cache 关闭，NIXL 对照经主存 staging 而非 GPUDirect。这个实验是 [KV 专题](../kv-cache-memory.md) 所列 TraCT 系列的另一篇稿件，不把两次实验的峰值拼接。

</details>

### 把集合通信和点对点交接分开测

**同一对卡，要做两次测量。** HCCL 对齐模型的进程组、消息大小和 dtype。Mooncake 用相同布局做单向 READ，再对齐端口计数与 D 的实际可用时间。A2 机内 Direct 默认 HCCS，单机双卡 1P1D 各自 TP1，没有跨卡 TP 归约也能发生 KV 拉取。

<details>
<summary>HCCL 和 NCCL 怎么微测？核对单位和等待</summary>

**先对齐测量单位。** 同一层收集消息元素数、dtype、进程组、物理卡和通信流，按 `元素数 × 元素字节数` 换算有效载荷。对照只在相同卡序、进程布局、算法和大小下判读。先测空载，再在单独一轮叠加同类流量。一个 rank 先算完并在通信里等待其他 rank，可能让它在表里看起来最慢。

1. **HCCL / CANN。** 参照 [pytorch-hccl-tests 的安装与 torchrun 入口](https://github.com/huawei-csl/pytorch-hccl-tests/blob/7d8a4e9e1dcd36a2b6c67e8fd7a2482a37e91468/README.md#L18-L76)。该项目 Makefile 所列 NPU 软件与固定 pair 不同，单独建环境并记实装版本。可从 `PYTHONPATH=. torchrun --standalone --nproc_per_node 2 pytorch_hccl_tests/cli.py --benchmark allreduce --device npu --dtype float16 --max 1048576` 开始。按[实际 collective](https://github.com/huawei-csl/pytorch-hccl-tests/blob/7d8a4e9e1dcd36a2b6c67e8fd7a2482a37e91468/pytorch_hccl_tests/cli.py#L28-L48)切到 `allgather`、`reducescatter` 或 `alltoall`，按[模型精度](https://github.com/huawei-csl/pytorch-hccl-tests/blob/7d8a4e9e1dcd36a2b6c67e8fd7a2482a37e91468/pytorch_hccl_tests/commons.py#L20-L41)匹配数据类型。核对每档实际字节，单独排除预热。对照 msprof 逐 rank 的计算、通信、等待和并行重叠区间，先比较最后完成的依赖。
2. **NCCL。** [nccl-tests](https://github.com/NVIDIA/nccl-tests/blob/2aba2b06a8a90ef2d2c57daf5672c37889182b9c/README.md#L24-L56)编译后在隔离 GPU 环境做 `./build/all_reduce_perf -b 8 -e 128M -f 2 -g 2 -d half`，多进程模型另用 MPI 一进程一卡匹配。先看异常结果数，再看时间。[AllReduce 的 busbw](https://github.com/NVIDIA/nccl-tests/blob/2aba2b06a8a90ef2d2c57daf5672c37889182b9c/doc/PERFORMANCE.md#L33-L63)为 `algbw × 2(n−1)/n`，不等于网口流量。固定版 [CUDA 分发链](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/device_communicators/cuda_communicator.py#L362-L446)可提前走自定义实现，PyNCCL 不可用或返回空时可退回 PyTorch。用实际 kernel 和调用栈确认 NCCL 是否在路径上。

注意示例 HCCL AllReduce 的单位。该工具从 `--max` [按二次幂枚举](https://github.com/huawei-csl/pytorch-hccl-tests/blob/7d8a4e9e1dcd36a2b6c67e8fd7a2482a37e91468/pytorch_hccl_tests/osu/osu_util_mpi.py#L153-L162)，[按元素数分配张量](https://github.com/huawei-csl/pytorch-hccl-tests/blob/7d8a4e9e1dcd36a2b6c67e8fd7a2482a37e91468/pytorch_hccl_tests/osu/collectives/osu_allreduce.py#L34-L62)。终端虽标 `Size (B)`，打印的是 `size`，CSV 才换算字节。FP16 下 1,048,576 个元素就是 2 MiB。[耗时](https://github.com/huawei-csl/pytorch-hccl-tests/blob/7d8a4e9e1dcd36a2b6c67e8fd7a2482a37e91468/pytorch_hccl_tests/osu/osu_util_mpi.py#L21-L32)先除迭代数，再在 rank 0 汇总取组均值，最慢 rank 和尾延迟需另采。

</details>

<details>
<summary>Mooncake 单向读。核编译、RPC 地址、HCCS 或 RoCE 与失败状态</summary>

**Mooncake 点对点。** 固定版 [`global_te`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/utils/mooncake_transfer_engine.py#L18-L46)以 `P2PHANDSHAKE` 和 `ascend` 初始化，失败应先清理并重启相应测试进程。只有确认实际 transport、网卡和计数器后才归因 RDMA。可在独立环境用 Mooncake [`v0.3.14-rc1` 的 Ascend Direct 目标](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/mooncake-transfer-engine/example/CMakeLists.txt#L51-L58)做单向 READ，先核安装包与该源码的对应关系。

**`ascend` 究竟装入哪个实现？** 看该版的[传输层注册分支](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/mooncake-transfer-engine/src/multi_transport.cpp#L467-L481)，`USE_ASCEND_DIRECT`、`USE_ASCEND`、`USE_ASCEND_HETEROGENEOUS` 分别对应 Ascend Direct、HcclTransport 和异构 RDMA。核编译缓存、动态库和实际命中分支。微测的[引擎初始化](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/mooncake-transfer-engine/src/transfer_engine_impl.cpp#L206-L233)先查 `getenv("MC_FORCE_TCP")`。只要变量存在，即使值为 `0` 也会尝试只装 TCP，未编入 TCP 就报错。原生 Direct 对照在新终端确保该变量未设置。按[Direct 文档](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/docs/source/design/transfer-engine/ascend_direct_transport.md#L85-L95)，A2 机内默认 HCCS。仅在设备和网络允许时另置 `HCCL_INTRA_ROCE_ENABLE=1` 再启动两端，用同一负载核 RoCE 端口收发增量、重传与完成码。跨机另测，不能混成同一档。

以下为两机各用逻辑卡 0 的例子。`P_ADDR`、`D_ADDR` 填各自可达的 `IP:端口`。`P2PHANDSHAKE` 会[另找可用 RPC 端口并打印监听地址](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/mooncake-transfer-engine/src/transfer_engine_impl.cpp#L140-L185)。等 P 完成注册后，按[两端示例](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/docs/source/design/transfer-engine/ascend_direct_transport.md#L19-L43)把 P 日志里 `Transfer Engine RPC ... listening on` 的实际 `IP:端口` 填入 D 的 `P_RPC`，目标重启就重新读取。

```bash
  # P 所在机先启动，待目标内存注册完成
./transfer_engine_ascend_direct_perf --mode=target --metadata_server=P2PHANDSHAKE --device_logicid=0 \
  --local_server_name="${P_ADDR:?}" --block_size=4096 --batch_size=32 --block_iteration=1
  # D 所在机另开终端，指向同一目标
./transfer_engine_ascend_direct_perf --mode=initiator --metadata_server=P2PHANDSHAKE --operation=read --device_logicid=0 \
  --local_server_name="${D_ADDR:?}" --segment_id="${P_RPC:?}" \
  --block_size=4096 --batch_size=32 --block_iteration=1
```

**这个命令只能查状态与计时。** [两端共用的初始化](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L82-L105)都填 `0x12345678`，见[发起端](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L140-L158)和[目标端](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L301-L319)。原 CLI 未比对内容。另做正确性轮，改测试程序使源块按块号与偏移填不同模式，目的缓冲区预填另一哨兵。对 `read`，远端 target 是数据源，哨兵放在本地 initiator。对 `write` 反过来。每批所有传输成功并同步后，从接收端做 D2H，逐字节比较有效块，确认间隔块仍为哨兵。记录首个错位偏移。校验和拷回不计入带宽窗口。

**容易误收的负例。** [该工具](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L227-L271)按隔块地址发请求，计时包含建批、提交与轮询。`FAILED` 或 `TIMEOUT` 也能退出循环并打印 `Test completed` 和吞吐，连[预热](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14-rc1/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L192-L225)都要查状态。两端一起改成 4 块 × 32 KiB，总量仍为 128 KiB。换块数能检验分片开销，连续页需另做连续布局对照。每档重复，记录两端有效字节及端口增量。调高单向读带宽后若 D 首步没动，回到同端口等待、布局转换和调度时间线。

</details>

## 升级对照

截至北京时间 2027-01-01 清晨，固定实验、发布候选和主线分别留一份运行记录。用相同卡序、权重、tokenizer、精度和请求序列，在每个环境先重跑关闭 MOD 的原生共置与 1P1D。再一次只开一个选项。若升级同时改变 CANN、图模式和算子包，差值只能归于整个组合。

<details>
<summary>固定版、rc2、主线的矩阵与 A2/A5 方法选择。用 128 和 129 个 token 跨过容量边界</summary>

| 检查对象 | 实际差异 | 应重跑的边界 |
| --- | --- | --- |
| 910B2 与 950 | [固定设备映射](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L60)把 910B2 归 A2、Ascend 950 归 A5。[A5 策略](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L355-L366)走[另一选择函数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L351-L391)。未走 MegaMoE 且普通路径可用时，EP>1、步长未超容量可选 MC2。否则再按 EP 与每 token 专家数选 ALLGATHER 或 ALLTOALL。 | 不套用 A2 的 EP≥16 条件。分别记录目标与草稿层的量化类型、SP、method、容量与分发 mask。A5 不支持的草稿量化可能跳过融合，SP 下还可能跳过普通 MC2。 |
| 可试升的发布候选 | [vLLM 0.35.0 + Ascend 0.35.0rc2](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/community/versioning_policy.md#L20-L29)用 CANN `9.3.0_20261222201300`，PyTorch 2.13.0，torch_npu `2.13.0.post1+dev20261216`，Triton Ascend `3.6.0+dev20261215`，Mooncake 0.3.14.post1。rc1 的 CANN 构建号不同。[镜像用 Python 3.12，wheel 构建为 3.11/3.12](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/user_guide/release_notes.md#L3-L18)。 | 查[注册表](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/kv_transfer/__init__.py#L86-L116)中的 V1、V2、Pull、Push 具体类。V2 消费端打开 [`local_decode_benchmark`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/connector.py#L94-L105)会虚拟预填，不能用来测真实交接和正确性。 |
| 更新的 Core 与 Ascend 主线 | [Core v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0)是独立发布。[Ascend `51133d99` 的 CI 对照标签](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit)是它，而[主线核验提交](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit)为 `49130c54`。[PR 工作流](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/pr_test.yaml#L233-L245)按[目标分支选版](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/scripts/pr_ci_prepare.py#L356-L382)。主线端到端测试默认用核验提交，`main2main` 才加入对照标签。[发布矩阵](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/community/versioning_policy.md#L20-L29)列到 0.35.0rc2。 | 锁两仓具体提交，分别跑上文的短请求、页边界、冷热前缀、失败重算和取消测试。单独发布的 [Mooncake 0.3.15-pre2](https://github.com/kvcache-ai/Mooncake/releases/tag/v0.3.15-pre2)也需重新核对 NPU 构建和接口。 |

**先核实装的 Mooncake。** 固定版 `24487f4` 的 Dockerfile 把[下载目录](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/Dockerfile#L105-L108)设为 `v0.3.14.rc1`，但 x86_64 与 aarch64 的 [wheel 文件名及安装命令](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/Dockerfile#L119-L138)指向 `mooncake_transfer_engine-0.3.13`。分别在 P、D 的实际运行环境核对 `python -m pip show mooncake-transfer-engine`、制品摘要与加载路径，再比较传输协议和回退行为。目录名不能证明实装版本。

**先在 CPU 上查选路。** 从固定版 [`select_moe_comm_method` 与注册表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L312-L453)单独取出选择函数，模拟 MoE、PP1、启用 EP、无 LoRA、关闭融合，令 `get_mc2_tokens_capacity()` 返回 128，`world_size_across_dp` 和 `get_ep_group().world_size` 同为表中 EP。`get_num_experts()` 返回专家总数，`hf_text_config.num_experts_per_tok` 给每个 token 选的专家数。分别喂 128 和 129 个 token。本次 CPU 调用结果如下。128 仅为边界测试值。

| 设备策略 | EP | 专家总数 | 每 token 专家数 | 128 | 129 |
| --- | ---: | ---: | ---: | --- | --- |
| A2 | 8 | 128 | 4 | ALLGATHER | ALLGATHER |
| A5 | 8 | 128 | 4 | MC2 | ALLTOALL |
| A5 | 8 | 128 | 8 | MC2 | ALLGATHER |
| A2 | 16 | 384 | 4 | MC2 | ALLGATHER |
| A2 | 16 | 400 | 4 | ALLGATHER | ALLGATHER |

在五组的 128 条件下加入非空 LoRA 配置，都变为 ALLTOALL。再关闭 EP 都回到 ALLGATHER。真机以 `MoE comm method selected` 里的策略、方法、token 数和实际容量为准，再用 trace 验证具体算子和进程组。这里仅覆盖 Python 决策分支。

如果要缩小升级时的排查范围，可加[中间组合](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/community/versioning_policy.md#L26-L29) vLLM 0.34.0 + Ascend 0.34.0rc1。其 PyTorch、torch_npu、Triton Ascend 与固定版相同，CANN 已换成 `9.3.0_20261128161700`，Mooncake 为 0.3.14.post1。若故障在此已出现，先查连接器接口、缓存布局和 CANN 日志，仍需缩小改动范围才能归因。

</details>

### 可复核的版本差异

**用同一组流事件再跑两个快照。** [Ascend 0.35.0rc2](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L238-L247) 和[主线 51133d99](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L243-L252)会先组帧。用上面[同一脚本](#在-cpu-上复现代理分片)分别在两版根目录运行，前三行都是 384，82 个切点全部得到 384，孤立 error 也保留。回环复测的四种正常尾部均报 384，error 随流返回。两版传 ID 列表遇到 `recomputed` 仍只返回首片。复核 [rc2 解析](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1318-L1355)与[拼接](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1360-L1383)、主线[读取](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1462-L1471)与[错误分支](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1571-L1596)、[重试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1639-L1644)。

<details>
<summary>量化 AllReduce、专家迁移与容错。何时算命中</summary>

**量化 AllReduce 真走了吗？** 仅在上述 rc2 组合尝试。先用 BF16 模型 TP2，基线和实验均关闭 FlashComm1，再只给实验加 `--additional-config '{"enable_flashcomm1":false,"quantized_all_reduce_config":{"enable":true}}'`（有其他配置时合并同一 JSON）。若实际启用了 [FlashComm1 和 MoE 序列并行](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/ascend_config.py#L1077-L1088)，该版会关闭此选项。用 DEBUG 日志逐层统计命中和跳过原因，再在关闭调试日志的等价配置计时。

- [选项默认关闭](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/ascend_config.py#L466-L496)。开启后 A2 默认 INT8，TP2/4/8 的门槛按原 BF16 输入依次为 16/32/60 MiB。[`QAR-HIT` 和 `QAR-SKIP`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/device_communicators/int8_all_reduce.py#L188-L236)区分实际调用和保留原精度。TP2 可先对比 `[2047,4096]` 与 `[2048,4096]`，前者比阈值少一行。按真实张量形状验算，防止图填充把两组补成相同大小。
- 950 默认 MXFP8，门槛 32 MiB。[组大小 2/4/8、末维 64 对齐、行数整除组大小](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/device_communicators/mxfp8_all_reduce.py#L23-L104)。TP2 下比较 `[4096,4096]` 与 `[4097,4096]`，后者更大却可能报 `row_sharding`，退回原精度。[强制 A5 用 INT8 需显式给 min_numel](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/ascend_config.py#L514-L541)，单位为元素。检查实际 AllToAll、[本地归约与 AllGather](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/device_communicators/mxfp8_all_reduce.py#L147-L160)，配对报告数值误差、任务质量、通信暴露时间和端到端时延。

本次只在 CPU 上提取两段 `_skip_reason`，以 PyTorch meta 张量、有效 TP2 组和上述门槛做条件检查。四个形状依次返回 `below_threshold`、无跳过、无跳过、`row_sharding`。尚未调用量化算子或通信库。

**DP 同步、专家搬迁和容错分别验收。** rc2 的 [A2 选择器](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/ascend_forward_context.py#L362-L387)在普通 MC2 之前判断融合条件。[#28061](https://github.com/vllm-project/vllm-ascend/pull/28061)修复 A2/A3 MegaMoE 同步问题，核 [`should_skip_allreduce_across_dp_group`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/utils.py#L1716-L1734) 是否返回 False、有效行 mask、空文本比例和 decode 步长。对 [#28490](https://github.com/vllm-project/vllm-ascend/pull/28490) 比较持续入流与空闲两种情况，沿 [Gloo staging 后的事件](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/eplb/eplb_communicator.py#L350-L364)和[迁移时的等待点](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/eplb/eplb_communicator.py#L877-L891)查计划完成到真正换权的时间。

固定版 [NPU 管理器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/device_communicators/npu_communicator.py#L23-L38)不提供这条故障检测能力。rc2 [初始化时仍不开逐步轮询](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/device_communicators/npu_communicator.py#L30-L40)，[交接时仅 EP 保留 mask 并标记可恢复](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/device_communicators/npu_communicator.py#L208-L220)。先用模拟故障检查 [`update_mask`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/distributed/device_communicators/npu_communicator.py#L61-L111) 前后的失效 rank 集合、MC2 映射或 MegaMoE 缓冲，核对有效专家覆盖与下一步输出。缺少所需 CANN mask 接口会报错。能更新 mask 并不能证明进程丢失后请求自动续上。

</details>

<details>
<summary>再验滑窗重算、910B3 的 4P1D 和 CUDA 通信重叠</summary>

**三个主线回归起点。**

- [Core #59330](https://github.com/vllm-project/vllm/pull/59330) 已合入主线。运行 [`test_remote_prefill_retains_recomputed_token_window`](https://github.com/vllm-project/vllm/blob/6b1a2be6c28b269fa94ba27576a5c79717cbfa2a/tests/v1/kv_connector/unit/test_remote_prefill_lifecycle.py#L1498-L1538)。143 个输入、滑窗 128、块长 16，重算位置 142 还要位置 15，检查恢复时 `num_computed_tokens=142` 且最早一页非空。[切点还可能因 MTP、状态检查点、多模态边界前移](https://github.com/vllm-project/vllm/blob/6b1a2be6c28b269fa94ba27576a5c79717cbfa2a/docs/features/disagg_prefill.md#L99-L103)。用例涉及 Core NIXL 与 Mooncake，不能据此给固定 Ascend V1 判通过。
- [Ascend #29589](https://github.com/vllm-project/vllm-ascend/pull/29589) 的 4P1D 池化示例在 **910B3** 上验证 Qwen3.6-35B-A3B W8A8。看[四个 P 各自的 engine_id、HTTP、KV 与 lookup 端口](https://github.com/vllm-project/vllm-ascend/blob/0530047862da5d7824e506f55095105313112610/docs/source/tutorials/models/Qwen3.6-35B-A3B.md#L2023-L2053)，[一个 D 入口实际是 DP2、TP1](https://github.com/vllm-project/vllm-ascend/blob/0530047862da5d7824e506f55095105313112610/docs/source/tutorials/models/Qwen3.6-35B-A3B.md#L2253-L2298)。`MultiConnector` 外层保留 `engine_id`，内层重复会报错。[代理必须注册四个 P](https://github.com/vllm-project/vllm-ascend/blob/0530047862da5d7824e506f55095105313112610/docs/source/tutorials/models/Qwen3.6-35B-A3B.md#L2327-L2338)。先逐端验证，再区分 AscendStore 的池命中和 MooncakeConnectorV2 的跨实例传输。该文档不能充作 910B2 的实测。
- Core 主线 [#77301](https://github.com/vllm-project/vllm/pull/77301)（`051b29b9`）给 Nemotron Shortcut 做通信重叠。[单边 AllToAll 的 EP 路径](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/models/nemotron_shortcut/nvidia/moe/experts.py#L779-L817)要求 NVFP4 专家、SM100 或更新的 CUDA 设备、线性放置与 `flashinfer_nvlink_one_sided`，不支持同时开 PCP、SP 或 EPLB。按[启动日志与侧流分支](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/models/nemotron_shortcut/nvidia/moe/runner.py#L313-L347)核 dispatch 是否与 mixer 并行、[combine 何时被等待](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/models/nemotron_shortcut/nvidia/moe/runner.py#L487-L529)。作者记录过把整段分发放到侧流时捕获图出现非法访存，分发前需量化的分支会把路由和量化留在一起。先在合适的 CUDA 环境跑 [`pytest -q tests/models/nemotron_shortcut/moe/test_overlap.py -k full_graph_replays_the_overlap`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/models/nemotron_shortcut/moe/test_overlap.py#L244-L268)，换输入重放图，应与同步结果逐元素相同。该测试[模拟了通信组和单边交换](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/models/nemotron_shortcut/moe/test_overlap.py#L84-L134)，还需真机多 rank 对齐收发、等待和层结束时刻，才能报告真实重叠收益。

</details>

## 跨平台复核

换系统时先发一条，再查谁真正执行。SGLang 可以由 P 独立回答一个 token。Dynamo 的路由和故障迁移分开验。DeepInfer 的分阶段离线数据与火山 VKE 的部署模板，均不能补全生产请求的在线时间线。

<details>
<summary>四个公开入口、最小对照与结论边界</summary>

| 公开入口 | 可做的最小对照 | 说明不了什么 |
| --- | --- | --- |
| NVIDIA Dynamo v1.8.0 | 在匹配依赖、服务发现和独立进程组就绪的 GPU 测试环境，按 [`examples/backends/vllm/launch/disagg_router.sh`](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/examples/backends/vllm/launch/disagg_router.sh#L5-L67) 起 Qwen3-0.6B、4 GPU、2P2D、eager、块长 64。核 P 发布的 ZMQ KV 事件、前端选址和 NixlConnector 的完成回执。固定到达，只换前缀热度。 | 脚本退出会结束同组进程。测迁移另用[隔离测试矩阵](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/tests/fault_tolerance/README.md#L12-L63) `pytest tests/fault_tolerance/migration -m vllm -k decode -v`。它用轮询分流，分别看计划退出和突发故障、允许和禁止迁移，要求替代 worker 的完成证据或预期错误。不能把它当 KV 路由性能跑分。 |
| SGLang | [单机 P、D、router](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/docs/docs/advanced_features/pd_disaggregation.mdx#L257-L272)就绪后核 [`/server_info`](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/python/sglang/srt/entrypoints/server_utils.py#L219-L225)，按[独立回答条件](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/sgl-router/src/server/routes/chat/forward.rs#L584-L597)启用 `--pd-one-token-on-prefill-only`，只把输出上限从 1 改为 2。看 D 请求数与是否传 KV。 | 具备能力的 P 可以[独自答一 token](https://github.com/sgl-project/sglang/blob/bc691a162a208c8157c53f81b743e987d311cc98/docs/docs/advanced_features/pd_disaggregation.mdx#L131-L133)。未提供 bootstrap 且直接向 P 要更多输出会报 400。不能用单 token 探活证明整条交接畅通。 |
| DeepSeek DeepInfer | [按阶段离线扫描](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/README.md#L139-L172) DeepSeek-V4.1-Flash，128K、CP1，SM100 用 P EP4、D EP64，Ascend 950 用 P EP8、D EP64。先单独测 4096 个未缓存输入位置的 P，再对 D 扫请求数，每个阶段在同一扩展域内运行。 | [公开基准](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L87-L94)没有在线交接和排队时钟。[KV 管理与生产负载均衡没有完全开源](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L19-L21)，不能从两条曲线推算在线联合达标率。 |
| 火山引擎 VKE | [ServingKit 概述](https://docs.volcengine.com/docs/vke/servingkit-overview?lang=zh)和 [SGLang 部署 R1 的 PD 模板](https://docs.volcengine.com/docs/vke/quickly-deploy-deepseek-r1-full-version-with-sglang-pd-disaggregation?lang=zh)提供集群编排与观测入口。复核时记录工作负载副本、P/D 就绪和接流时间，用监控和应用 trace 关联同批长短请求。 | 模板未公开方舟生产路由的打分函数、故障策略与每次 KV 搬运。只据公开配置检查部署边界。 |

</details>
