# 中国推理工程团队与项目

[企业档案](README.md) · [海外推理工程对照](global-engineering.md) · [社区上游](../communities/README.md) · [推理工程社区地图](../communities/engineering-map.md) · [全球实验室与开源团队](../communities/research-labs.md) · [固定实验平台](../topics/README.md#固定实验平台)

**[追踪一次调度](#从固定平台读到生产系统)** · **[远端命中后读不到数据](#路由与状态交接)** · **[草稿增加了多少工作](#模型与推测解码)** · **[同名算子走哪个后端](#设备适配与算子)** · **[线上报告能说明什么](#线上报告与接口)** · **[只用 CPU 做检查](#只用-cpu-做检查)**

2027-01-01（北京时间）查阅 [AI Infra Atlas](https://infra.tokendancehub.com/) 的工业界团队列表与研究方向图谱。从东亚工业界列表筛出中国团队 53 张卡片，合并为 47 家机构。交叉查推理服务、编译、通信和存储，保留 38 家有执行分支、可核验报告或具体接口的机构，另从既有档案补查小红书。Atlas 只用于发现线索。

下列月日取自 **2026 年**的仓库快照、发布或披露。仓库快照按 UTC 标记，只反映公开项目的更新，不代表相应功能在当天首发或已上线。已有企业回链原档案，工程入口直达一手材料。性能数字来自作者报告。

## 从固定平台读到生产系统

1. **先查安装版本。** [核心与插件配套表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26) 固定 vLLM 0.32.0、vLLM-Ascend 0.32.0rc1、CANN 9.2.1。[设备映射](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L58) 将 910B2 归到 A2，950 归到 A5。[华为昇腾](Huawei.md) 12-31 的 [CANN 9.3.0 镜像清单](https://github.com/Ascend/cann-container-image/blob/3e4b3f51aff2339bae028bf3b49fb7914d44fdf5/supported_tags.md#L21-L32) 仍分 910b 与 950。核对镜像标签、驱动和实际加载的算子包，再套用新能力。
2. **跟一次调度。** 以 [EngineCore.step](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L657-L684) 为例，调度后异步提交执行，取回结果前准备语法掩码。返回 `None` 才单独采样，处理取消请求后更新调度器。昇腾 [Worker 选择运行器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L595-L610)并[传入调度结果](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L908-L912)。在 [V1 运行器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L2441-L2456)里，调度 token 数为零但存在 KV 传输组时，仍会调用 `kv_connector_no_forward`。查空批次时也要看连接器进度。
3. **追到算子分支。** 固定插件的 [attention 有 sinks 的分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L950-L970) 调用 `npu_fused_infer_attention_score_v2`。另查 12-31 的 [Ascend op-plugin 包装层](https://github.com/Ascend/op-plugin/blob/d36df435a428268ef68260acda73171edf3b6927/op_plugin/ops/opapi/FusedInferAttentionScoreV2KernelNpuOpApi.cpp#L458-L470)，非 950 调用 aclnn V4，950 调用 V5。Python 后缀不能确定设备执行了哪个二进制，继续查[本机 CANN 路径](../topics/attention-fusion-map.md#ascend-from-torchnpu-name-to-the-installed-cann-binary)。
4. **查下一批由谁调度。** [DeepSeek](DeepSeek.md) 的 [DeepInfer 部署问答](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L157-L169) 披露，Prefill 按本步剩余时间拉取下一批，Decode 负载均衡器看各副本的序列数和 KV 总长度再派发。SWA 放在本机主存，分页块另存 3FS。排查首 token 延迟要把取批、跨机读回和计算分开。[12-16 离线引擎快照](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L33-L44) 面向 NVIDIA SM100 和配 AArch64 主机的昇腾 950。昇腾侧[要求 CANN 9.3](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L54-L62)。该仓未交付完整的视觉编码、预填充、解码分离服务与线上缓存、均衡系统。
5. **再查可见实现。** 在同一提交的 [Ascend 采样核](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/tilelang_ops/asc/fused_sample.py#L626-L637) 中，若整行候选被屏蔽，采样时写 EOS，执行拒绝采样时还会将验证结果置为假。[归一化检查](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/tilelang_ops/asc/fused_sample.py#L274-L280) 仍会拦截非有限的和。构造全屏蔽行和 NaN 行时，应分别检查终止与报错。另读[统计测试](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/tests/models/test_sampler.py#L218-L252)，它同时打印所有 token 及草稿步骤后下一 token 的检验结果，最终断言检查前者。

## 路由与状态交接

**本地与远端命中不能直接相加。** [固定版向连接器询问命中](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L959-L991)时向下对齐本地长度。以块长 16、本地命中 19 为例，假设各组一致且不需要窗口重放。连接器从 16 开始再报 3 个 token 时，保留本地尾部即可。若改报 8 个，[舍弃本地尾部并接入远端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1007-L1047)，总命中为 16 + 8 = 24。返回 `None` 则本轮跳过该请求，不能记成零命中。

再查[固定版调度器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3341-L3374)如何定位读失败。多个 KV 组可以重用同一个块号，连接器只报一组扁平的坏块编号会触发异常。对按请求上报的 `failed_recving`，[默认策略](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/kv_transfer.py#L88-L91) 是失败退出，改为 `recompute` 才会清零等待接收请求的进度。下表比较各项目如何处理同类问题，接口各自独立。完整时序见 [KV 读回实验](../topics/kv-cache-memory/platform.md#固定平台实验)。

| 团队与工程入口 | 决策和失败路径 | 复查时看什么 |
|---|---|---|
| [华为](Huawei.md) · [MindIE Motor 配置](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/docs/zh/user_guide/configuration/config_reference.md#L757-L758) · 12-31 | Prefill 可选 `kv_cache_affinity`。正阈值下，[最佳加权命中率](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/motor/coordinator/scheduler/policy/kv_cache_affinity.py#L839-L868) 必须严格超过阈值，否则回到负载均衡。 | Decode 虽接受同名配置，仍按负载选实例。分别记录两端实际选中的策略。 |
| [百度飞桨](Baidu.md) · [FastDeploy 分离部署](https://github.com/PaddlePaddle/FastDeploy/blob/d923caf15e1eb0da8e2efd75b0152e65cefeeddd/docs/zh/features/disaggregated.md#L117-L126) · 09-24 | Prefill 已预留本地块，Decode 分配失败时[默认](https://github.com/PaddlePaddle/FastDeploy/blob/d923caf15e1eb0da8e2efd75b0152e65cefeeddd/fastdeploy/envs.py#L176-L178)休眠 50 ms 再重试。设 `PREFILL_CONTINUOUS_REQUEST_DECODE_RESOURCES=0` 后，[失败请求返回错误并回收预留资源](https://github.com/PaddlePaddle/FastDeploy/blob/d923caf15e1eb0da8e2efd75b0152e65cefeeddd/fastdeploy/engine/common_engine.py#L972-L1045)。 | 看 `ASK_DECODE_RESOURCE_START/END` 的间隔。Prefill 利用率低时，先查 Decode 有没有空位。 |
| [阿里云](Qwen-Alibaba.md#tair-kvcache--open-source-global-cache-management-and-simulation) · [Tair KVCache](https://github.com/alibaba/tair-kvcache/blob/457e2906d4dd2de6a59652551369b5820c076031/README.md#L10-L17) · 12-31 | 服务端 [#640](https://github.com/alibaba/tair-kvcache/pull/640) 已合入 main。[两条队列](https://github.com/alibaba/tair-kvcache/blob/457e2906d4dd2de6a59652551369b5820c076031/docs/design/service_request_dispatch.md#L1-L32) 可共享工作线程。分池时位置、长度和元数据查询走快速池，队满不跨池。 | 对照[两池指标](https://github.com/alibaba/tair-kvcache/blob/457e2906d4dd2de6a59652551369b5820c076031/docs/design/service_request_dispatch.md#L82-L93)。在 `release/kvcm_v10` 上，[服务端回移 #617](https://github.com/alibaba/tair-kvcache/pull/617) 已关闭未合入，[客户端 #620](https://github.com/alibaba/tair-kvcache/pull/620) 已合入。[客户端的 Match 超时](https://github.com/alibaba/tair-kvcache/blob/73110622f799643de62f7663191e39cf44527f06/kv_cache_manager/client/src/internal/config/meta_channel_config.h#L62-L74) 设为 0 会沿用普通超时。 |
| [腾讯云 TACO](Tencent.md) 与社区 · [FlexKV](https://github.com/taco-project/FlexKV/blob/4cb1ba656aad8031e16dc7d1c8d9dede7104cb4e/README.md#L3-L8) · 12-30 | 对端节点信息消失时，[读操作返回失败](https://github.com/taco-project/FlexKV/blob/4cb1ba656aad8031e16dc7d1c8d9dede7104cb4e/flexkv/transfer/workers/peer.py#L324-L338)，防止发布未填满的目标块。 | [CPU 与 SSD 两种来源的回归用例](https://github.com/taco-project/FlexKV/blob/4cb1ba656aad8031e16dc7d1c8d9dede7104cb4e/tests/test_peer_source_node_gone.py#L93-L108) 从两个节点读四块。删除其中一个来源，检查整次操作的完成状态。 |
| [月之暗面](Moonshot-Kimi.md) 与社区 · [Mooncake](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/README.md#L30-L31) · 12-31 | Store Rust 客户端[轮询传输完成](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/mooncake-store-rs/crates/mooncake-store-client/src/transport.rs#L1988-L2024)从 10 µs 起倍增，封顶 2 ms。每次休眠还受请求剩余时间和无进展超时约束。 | 分开记录总耗时和距上次传输进展的时间。该节奏仅见于这里的 Rust 路径，Kimi 在线客户端的具体配置未披露。 |
| [小红书](Xiaohongshu.md) · [RAI Studio](https://github.com/redai-studio) / [Nebula](https://github.com/redai-studio/Nebula/blob/80d3b61ea7abb48252cc81b60bbd2953f1a86dce/README.md#L22-L28) · 12-15 | SGLang 适配层[超过数据截止时间](https://github.com/redai-studio/Nebula/blob/80d3b61ea7abb48252cc81b60bbd2953f1a86dce/python/nebula/integrations/sglang/transfer/scatter_xfer.py#L1344-L1372)可对缺失片段转本地重算，隔离仍可能收到写入的槽位。 | [模拟时钟测试](https://github.com/redai-studio/Nebula/blob/80d3b61ea7abb48252cc81b60bbd2953f1a86dce/tests/integrations/sglang/test_scatter_data_deadline.py#L12-L56) 将两道截止时间设为 300、600 秒。模拟时刻 300 仍等，301 回退，601 中止。回退时立即复用旧槽会有迟到写入风险。 |
| [京东](JDCloud.md) · [xLLM](https://github.com/xLLM-AI/xllm/blob/c8e562edcb4e9c7173771ccc7520589cd52226e4/xllm/core/kv_cache/layout/vmm_kv_layout.cpp#L190-L204) · 12-31 | 混合模型用虚拟内存时，循环状态与历史 K/V 竞争物理页。[容量测试](https://github.com/xLLM-AI/xllm/blob/c8e562edcb4e9c7173771ccc7520589cd52226e4/tests/core/distributed_runtime/kv_capacity_planner_test.cpp#L303-L332) 给 16 页，卷积和 SSM 状态各占一页，余下 7 对 K/V 页共 112 块。 | 这个例子关闭了 P/D 分离，测试也覆盖不兼容配置。查服务调度请进入主仓，旧 [xLLM-service 已归档](https://github.com/xLLM-AI/xllm-service/blob/0ea1b732c2180827d5768f59c600fb4b3a722a38/README.md#L15-L19)。 |
| 清程极智与清华团队 · [赤兔 Chitu](https://www.tsinghua.edu.cn/info/1182/117576.htm) · 12-31 | [缓存分类](https://github.com/thu-pacman/chitu/blob/9702d88ce922c9157c858e61841335e20ec35b8e/chitu/kv_cache/manager_names.py#L37-L51) 排除只在本地管理的视觉塔输出页。Prefill 仍随[完成消息](https://github.com/thu-pacman/chitu/blob/9702d88ce922c9157c858e61841335e20ec35b8e/chitu/distributed/pd_disaggregation/kv_transfer/prefill.py#L654-L665)发送多模态位置偏移。 | [Decode 端](https://github.com/thu-pacman/chitu/blob/9702d88ce922c9157c858e61841335e20ec35b8e/chitu/distributed/pd_disaggregation/kv_transfer/decode.py#L284-L305)先核对字节数，再恢复 `mm_rope_delta`。对齐传输量后仍应核对下一步的位置。 |
| [MiniMax](MiniMax.md) · [MFlashKV](https://github.com/MiniMax-AI/MFlashKV/blob/2f06a7af613936d6bca4c1caaaa4749320497598/README.md#L14-L23) · 12-30 | [950 AIV 接口](https://github.com/MiniMax-AI/MFlashKV/blob/2f06a7af613936d6bca4c1caaaa4749320497598/include/mflashkv/ascend.hpp#L28-L48) 需要本机 CPU 的 URMA 端点和对称 HBM。同一有序流上先提交再收尾，每条链路一个 AIV 工作单元。 | [逐请求状态](https://github.com/MiniMax-AI/MFlashKV/blob/2f06a7af613936d6bca4c1caaaa4749320497598/API_IOLINK.md#L20-L36) 要同时满足 `Success` 和流依赖完成才能读数据。某一轮失败后，后续未提交项可能仍是 `NotCompleted`。 |

## 模型与推测解码

[腾讯混元 AI Infra 的 AngelSpec](https://github.com/Tencent/AngelSpec/blob/d79101e0d45c467ff818fea69384e038b101bbe9/README.md#L19-L26) 在 12-24 公布 Hy4.1 Flash 配套的 DFly2.1 训练代码。要判断一轮推测的收益，还得找到推理时谁提出、谁验证、谁提交。按相同请求和并发，分开记录草稿数、接受数、最终输出数和耗时，保留只跑目标模型的对照。参见[解码实验](../topics/decoding-acceleration/platform.md#固定平台实验)。

| 先看模型方 | 再看引擎实际多做了什么 |
|---|---|
| [面壁智能等联合开发](https://github.com/OpenBMB/MiniCPM/blob/29148046773a8a083a690323479c9636fbdffc4e/README.md#L1875-L1881) · MiniCPM5-15B-A2.5B · 12-14 | [vLLM 配方](https://github.com/OpenBMB/MiniCPM/blob/29148046773a8a083a690323479c9636fbdffc4e/docs/deployment/minicpm5-15b-a2.5b/vllm.md#L1-L10) 要求 0.35.0 起。用匹配的 DSpark 草稿，先看[服务计数器增量](https://github.com/OpenBMB/MiniCPM/blob/29148046773a8a083a690323479c9636fbdffc4e/docs/deployment/minicpm5-15b-a2.5b/vllm.md#L31-L50)，再比较[草稿上限 2、4、7](https://github.com/OpenBMB/MiniCPM/blob/29148046773a8a083a690323479c9636fbdffc4e/docs/deployment/minicpm5-15b-a2.5b/dspark.md#L7-L16)。短回复或高并发时额外验证可能更贵。 |
| 百川智能 · [Baichuan-M3-235B](https://github.com/baichuan-inc/Baichuan-M3-235B/blob/ad50b76c555c24ad171bbe16f6a14b37254a76e0/README.md#L120-L155) · 02-09 | 常规服务示例支持 vLLM，Gated EAGLE3 示例另用 SGLang ≥0.5.5.post3 和定制的[草稿注意力](https://huggingface.co/baichuan-inc/Baichuan-M3-235B/blob/03a1fd5e4d5045b175cd850c576b1f92b335261e/draft/llama_eagle3.py#L95-L113)。开启门控后，Q 与 gate 分开，注意力输出再乘 sigmoid 门值。检查草稿层实现后再比较接受率。 |
| [小米](Xiaomi.md) · [MiMo-V2.6-Pro-MOPD](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Pro-MOPD/blob/e94b6b4e3b4fb80f7093c87a4c4e26b093dfc66a/README.md#L118-L130) · 11-27 | [目标模型滑窗](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Pro-MOPD/blob/e94b6b4e3b4fb80f7093c87a4c4e26b093dfc66a/config.json#L368-L369) 128，五层草稿滑窗 1,024。K、V 的头维度分别为 192、128。[vLLM 12-31 主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/models/mimo_v2.py#L318-L354)对不支持异宽的后端改选 DiffKV。[用例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/models/test_mimo_v2_attention_backend.py#L106-L125)把 V 宽从默认 128 改为 64，才能查出漏传参数。 |
| [阶跃星辰](StepFun.md) · [Step 5 Preview](https://github.com/stepfun-ai/Step-5-Preview/blob/d2da53fbabb701723fdf20371bff959ddbebfd20/README.md#L87-L104) · 11-09 | 模型仓列 GPU 用例。社区的 [Ascend 配方](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/tutorials/models/Step-5-Preview.md#L12-L40) 要求 vLLM-Ascend 0.34.0 起，仅验证 950DT，MTP 每轮推测 3 个 token。[稀疏注意力入口](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/models/step5/sparse_attention.py#L923-L948) 在查询长度大于 1 时转验证路径，完整验证每请求贡献 4 行。另看 [FA3 图填充测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_step5_fa3.py#L97-L125)，填充到 16 个 token 时，调度元数据仍按 1、2 或 4 个真实请求构造。 |
| [阿里通义](Qwen-Alibaba.md) · [Qwen4](https://github.com/QwenLM/Qwen4/blob/a2d8b7b6ebc9500b13725877f2cefacae5e72e25/README.md#L17-L40) · 12-04 | 线性与稀疏注意力混合，架构预览版 3.8-Flash-Next 明列 GDN 和 QSA。vLLM-Ascend [12-31 合入的检查点功能](https://github.com/vllm-project/vllm-ascend/pull/25596) 默认关闭。对使用 eager 模式、不接缓存池且满足其余条件的 [Mooncake 生产端](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/gdn_checkpoint.py#L16-L71)，缺少融合 FLA 时，A2/A3 可退至 Triton，A5 保留调度器分段。[配置与限制](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/configuration/additional_config.md#L611-L625) 还区分末端状态与本地 MTP 临时页。 |
| [智谱](Zhipu-GLM.md) · [GLM-5.4](https://github.com/zai-org/GLM-5/blob/a53c22b66ea6eec7d76c8039b2db7c49236821ed/README.md#L18-L28) · 12-24 | 对照循环结构，查社区 AscendStore 的[依赖传递](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/layerwise/pool_worker.py#L2008-L2035)和[跨层用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/distributed/ascend_store/test_cross_layer_reads.py#L427-L454)。用例在第 52 层提交第 54 层预取，但仍要等待第 26、52 层的保存。[另一用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/models/test_glm54_cache_config.py#L420-L440)核对地址，草稿第 4 层和同号目标窗口不能共用存储。 |
| [快手](Kuaishou.md) · [Keye-VL 2.0](https://github.com/Kling-Keye/Keye/blob/f1ee10f4643196c88f93d81c73c2cc48257cc44e/README.md#L92-L114) · 06-10 | SGLang 定制分支的[自动选择](https://github.com/Kwai-Keye/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/server_args.py#L2309-L2337)由 `is_hopper_with_cuda_12_3()` 控制，其他设备保留默认选择。服务页大小为 64 时，[稀疏解码](https://github.com/Kwai-Keye/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/layers/attention/keye_sa_backend.py#L730-L750)仍可把 KV 视作一页一个 token，页表项指向物理槽。 |
| [商汤日日新](https://github.com/SenseTime/.github/blob/2b6f567c082abfccfb639aa18f9ce15958971f25/profile/README.md#L13-L18) · SenseNova-U1 · 12-25 仓库快照 | [部署指南](https://github.com/OpenSenseNova/SenseNova-U1/blob/2589066f422677f24aa4d2aac7f16a26918afe6a/docs/deployment.md#L34-L52)可同卡或分卡。按[系统说明](https://github.com/OpenSenseNova/SenseNova-U1/blob/2589066f422677f24aa4d2aac7f16a26918afe6a/docs/inference_infra.md#L1-L21)，LightLLM 负责理解和文本流，LightX2V 负责图像生成，二者通过页锁定共享内存和传输核交接。分测文本首字、交接等待和出图时间，不能只报一项。 |

## 设备适配与算子

按 [vLLM 0.32.0 的平台发现逻辑](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/platforms/__init__.py#L250-L293)，同时激活两个树外平台插件会报错，只有一个时优先选它。下面列的是不同软件栈。先核对各自的核心版本，再找决定实际分支的条件。社区插件说明设备如何接入，厂商托管集群的版本仍需另证。

### 插件改了什么

| 平台与公开版本 | 入口和反例 |
|---|---|
| [摩尔线程](MooreThreads.md) · vllm-musa · 12-31 | [开发分支锁定的核心](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/third_party/PINS#L6-L16)与固定平台同提交。[MUSA 平台声明](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/vllm_musa/platform.py#L870-L884)让 TP 集合通信走自定义算子，避免 MTP 在 TP>1 全图编译时追入 ctypes。这个声明和自定义 AllReduce 开关是两件事。 |
| 沐曦 · vLLM-MetaX · 12-29 | [注册函数](https://github.com/MetaX-MACA/vLLM-metax/blob/ffe8594777b22548dd2f279ec904d0b6a29c7d1c/vllm_metax/__init__.py#L38-L44)在加载平台类前处理排序。`VLLM_METAX_AUTO_DEVICE_ORDER` [默认关闭](https://github.com/MetaX-MACA/vLLM-metax/blob/ffe8594777b22548dd2f279ec904d0b6a29c7d1c/vllm_metax/_maca_device_order.py#L416-L454)。开启却找不到 `mx-cmi` 时保留原顺序，已初始化 GPU 运行时或两组可见设备冲突则[终止启动](https://github.com/MetaX-MACA/vLLM-metax/blob/ffe8594777b22548dd2f279ec904d0b6a29c7d1c/vllm_metax/_maca_device_order.py#L484-L491)。 |
| 海光 · [HCU Adapter](https://github.com/HYGON-AI/adapter-das/blob/2b3cc22cd97af3943ff890906b4667ea636f247b/README.md#L3-L16) · 12-31 | 对 vLLM 0.36 系列，[Adapter 与算子插件](https://github.com/HYGON-AI/vllm-plugin-das/blob/20698b69522f8e76d4ca2331235f0e9683df8918/README.md#L10-L32)分别负责平台接入和可选实现。构建入口是 `adapter_extension`，根目录的 0.28.1 旧路径[主动退出](https://github.com/HYGON-AI/vllm-plugin-das/blob/20698b69522f8e76d4ca2331235f0e9683df8918/setup.py#L4-L11)。通过版本检查后仍需验证原生库 ABI。 |
| 昆仑芯 XPU · [百度仓中的社区插件](https://github.com/baidu/vLLM-Kunlun/blob/4d5718e60e4bb60e4fb59085110aaa0c19ced31a/README.md#L34-L42) · 12-15 | [DMTP 图捕获](https://github.com/baidu/vLLM-Kunlun/blob/4d5718e60e4bb60e4fb59085110aaa0c19ced31a/vllm_kunlun/v1/worker/gpu/spec_decode/dflash2/cudagraph.py#L98-L156) 开启块窗口时额外要求 `prefill_attention` 接受 `mask`。签名缺失会报错。[CPU 模拟测试](https://github.com/baidu/vLLM-Kunlun/blob/4d5718e60e4bb60e4fb59085110aaa0c19ced31a/tests/ut/test_dmtp_long_context_graph.py#L77-L119) 对照 eager 可拆开查询的情况。 |
| [寒武纪](Cambricon.md) · [vLLM-MLU](https://github.com/Cambricon/vllm-mlu/blob/dc984838c63aef3de46bbadedd82d9848a19c5d2/README.md#L7-L19) · 05-11 | 在这一版的[注意力选择函数](https://github.com/Cambricon/vllm-mlu/blob/dc984838c63aef3de46bbadedd82d9848a19c5d2/vllm_mlu/platforms/mlu.py#L77-L95)里，`use_mla` 决定选 FlashMLA 还是 MLUFlashAttention。`use_sparse` 并未在这里另选后端。[MLA 页大小](https://github.com/Cambricon/vllm-mlu/blob/dc984838c63aef3de46bbadedd82d9848a19c5d2/vllm_mlu/v1/kv_cache_interface.py#L69-L117)仍要加上索引缓存，int8/uint8 还要按 token、KV 头计入 FP32 缩放因子。 |
| 燧原 S60 · [vLLM-GCU，核心 0.11.0](https://github.com/EnflameTechnology/vllm-gcu/blob/76250756d39b23a40f7300f073cd9a83338bddd8/ReadMe.md#L3-L18) · 07-07 | [稀疏 MLA](https://github.com/EnflameTechnology/vllm-gcu/blob/76250756d39b23a40f7300f073cd9a83338bddd8/vllm_gcu/gcu.py#L91-L106) 依融合开关分两路。同一函数的非稀疏 MLA 分支却会拒绝显式 `FLASHMLA`。先区分模型路径再看后端名字。 |
| 壁仞 BR200 · [vLLM-SUPA](https://github.com/BIRENSUPA/vllm-supa/blob/ceac85c4630128ceba9a6624f23dee24cff030c5/README.md#L1-L13) · 09-24 | [核心 0.27.1](https://github.com/BIRENSUPA/vllm-supa/blob/ceac85c4630128ceba9a6624f23dee24cff030c5/upstream_version.txt#L1-L2) 的[配置修订](https://github.com/BIRENSUPA/vllm-supa/blob/ceac85c4630128ceba9a6624f23dee24cff030c5/vllm_supa/platform.py#L85-L124)在未指定后端时先设块长 128，DeepSeek V4 的 MLA 路径又可改成 256。估算页数须用修订后的值。 |
| 天数智芯 · vllm-iluvatar · 12-29 | `ivcore30` 上，[热点专家分块](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/fused_moe/experts/ilu_ixmm_fp4fp8.py#L307-L325)要求显式开启、成对 GEMV、三列布局和算子签名支持。[维护者记录](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/docs/guides/5-how-to-use-dp-ep.md#L489-L502) 在 `ixformer@70d6cfc8` 多热点拆出至少 8 槽时，解码耗时可能增加 3.2%–11.9%。默认关闭，复查应保留偏斜输入。 |

### 算子与异构执行

| 团队与入口 | 读代码时保留的对照 |
|---|---|
| [字节 Seed](ByteDance.md) · [Triton-distributed](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/README.md#L31-L44) · 11-23 | FlashComm 的 SM90/SM100 与 Ascend 的 `triton-v3.4` 分支分开查。主线 Triton 3.7 构建不含昇腾。[分块与整批容量公式](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/FlashComm/tests/ep/chunked_ep_reference.py#L101-L107)提醒比较 `chunk_size × capacity_chunks` 与最大 token 数，分块不保证少分配。 |
| [百度飞桨](Baidu.md) · [HALOps](https://github.com/PaddlePaddle/HALOps/blob/5d4a29b01e64c9d90caab289d295d8ac8e50bfce/README_CN.md#L24-L30) · 12-31 | SM100 上，[NF12](https://github.com/PaddlePaddle/HALOps/blob/5d4a29b01e64c9d90caab289d295d8ac8e50bfce/README_CN.md#L111-L122) 要求图捕获前打包 BF16 权重，更新后重打包。[调用方显式传入打包权重](https://github.com/PaddlePaddle/HALOps/blob/5d4a29b01e64c9d90caab289d295d8ac8e50bfce/halops/gemm/nf12_gemm.py#L27-L55)。比较占用读 `bits_per_weight`，计入填充与离群值，原生 BF16 对照另留权重。 |
| [蚂蚁](Ant-Group.md) · [InclusionAI](https://github.com/inclusionAI) / cuLA · 12-31 | [SM80 预填充报告](https://github.com/inclusionAI/cuLA/blob/822bea730a303967b9f21e77a1ea98ebcf5478fe/BENCHMARK_KDA_SM80.md#L3-L20) 使用 BF16、B=1、H=64、D=128、无初始状态。对 FLA 0.5.0，长度 512 和 16,384 的加速比分别为 4.08 和 1.45。[卡内上下文并行原型更慢](https://github.com/inclusionAI/cuLA/blob/822bea730a303967b9f21e77a1ea98ebcf5478fe/BENCHMARK_KDA_SM80.md#L56-L60)，该版[强制开启会报错](https://github.com/inclusionAI/cuLA/blob/822bea730a303967b9f21e77a1ea98ebcf5478fe/cula/kda/flashkda.py#L142-L155)。 |
| [潞晨科技](https://github.com/hpcaitech) · [Colossal-AI](https://github.com/hpcaitech/ColossalAI/blob/d0bc42cec4f2f4905ddb86fef1750f8706df8009/README.md#L458-L468) · 12-30 | [Flash Decoding](https://github.com/hpcaitech/ColossalAI/blob/d0bc42cec4f2f4905ddb86fef1750f8706df8009/colossalai/kernel/triton/flash_decoding.py#L82-L108) 用独立 V 步长寻址，屏蔽未写满的尾块。[测试](https://github.com/hpcaitech/ColossalAI/blob/d0bc42cec4f2f4905ddb86fef1750f8706df8009/tests/test_infer/test_kernels/triton/test_decoding_attn.py#L267-L297)在空槽填 NaN，先查污染。注意 [ALiBi 分支容差](https://github.com/hpcaitech/ColossalAI/blob/d0bc42cec4f2f4905ddb86fef1750f8706df8009/tests/test_infer/test_kernels/triton/test_decoding_attn.py#L330-L337) 为 `rtol=100`，通过该检查仍需更严格的数值对照。 |
| [趋境科技与社区](https://github.com/kvcache-ai/ktransformers/blob/3b0ae721551a8077283c2904bf922e59309f99d9/README.md#L179-L185) · KTransformers v0.7.3 · 12-22 | [Qwen4-35B-A3B 配方](https://github.com/kvcache-ai/ktransformers/blob/ae67a6b0d5b55a13d557dcd6ee5a8af20e8b7876/doc/en/Qwen4-35B-A3B.md#L1-L17)用匹配的 CUDA 构建与 SGLang 分支。CPU 执行路由专家，GPU 经 UVA 读取主机上的逐层嵌入。分别记专家计算与主机访存。 |
| 爱芯元智 · [ax-llm](https://github.com/AXERA-TECH/ax-llm/blob/d49a85e7854d18c8e0f0b0a6493036a2189b382b/README.md#L47-L49) · 12-28 | 对 Gemma 4，维护者报告 AX650 片上正常，AXCL PCIe 路径会出现乱码、复读。沿[跨层共享 KV](https://github.com/AXERA-TECH/ax-llm/blob/d49a85e7854d18c8e0f0b0a6493036a2189b382b/src/runner/LLM_decode.cpp#L1054-L1085)核对来源层、槽位和可见历史。模型文件相同仍需逐后端校验输出。 |
| 算能 · [LLM-TPU 的 Qwen3.5 示例](https://github.com/sophgo/LLM-TPU/blob/e65e44a3373b93c8d1275aca0ddb8269ba81dd84/models/Qwen3_5/cpp_demo/README.md#L30-L48) · 12-25 | [选核逻辑](https://github.com/sophgo/LLM-TPU/blob/e65e44a3373b93c8d1275aca0ddb8269ba81dd84/models/Qwen3_5/core_dispatch.hpp#L19-L34)允许 CV84X6 用非零 `core_mask`，需配套运行库。BM1684X、BM1688 保留自动分配，传入非零掩码会失败。 |

## 线上报告与接口

### 跨机房中继解码的收益与代价

无问芯穹的 [PDD 系统说明](https://github.com/infinigence/pdd/blob/b85b834a2816991f15ed6f6b98a70f5a78df03ec/README.md#L25-L32) 与 [07-30 工程报告](https://www.infinigence-ai.com/ruanyingxietong/220.html) 给出两条路线。高命中请求可直接交给远端主解码实例。低命中时，本地中继先解码，远端接收原提示的 KV，再根据中继已生成的 token ID 重算增量 KV。追赶式交接多占用中继，一次性交接则可能造成短时输出波动。

[原报告 §4，表 4、5](https://github.com/infinigence/pdd/blob/b85b834a2816991f15ed6f6b98a70f5a78df03ec/tech_report/PDD-tech-report-release-v1.pdf) 使用 DeepSeek-V4-pro 和真实智能体轨迹，平均上下文 64K、前缀命中率 90%，本地 344 张 H100、远端 256 张 H200，跨机房 2 × 10 Gbps。对照同样启用解码端缓存、没有中继的跨机房 PD，P90 首 token 延迟从 18.3 s 降到 9.8 s。单看 100 个 token 的交接，网络传 KV 与本地重算的均值分别为 185.4、305.2 ms，最大值为 512.6、321.4 ms，网络方案另有 24.5 ms 主机与设备间复制。**重算本身平均更慢。中继让用户更早看到首字，交接耗时也更稳定。** [公开仓库](https://github.com/infinigence/pdd/blob/b85b834a2816991f15ed6f6b98a70f5a78df03ec/README.md#L38-L58) 提供报告和图，未见完整服务实现。复查还需按命中率分桶看交接前后的逐 token 间隔。

### 相似指标，计时范围不同

下面按公开材料能支持的判断来读。报告不提供完整的复现环境，接口字段也无法还原调度器。

| 公开材料 | 可以验证的边界 |
|---|---|
| [美团 LongCat](Meituan.md) · 07-03 [FluentLLM 的 NPU 样例](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/55d719f3223f697cbeb4a5f31b7071e1892980d0/npu_test/ReadMe.md#L1-L26) | LongCat 2.0 的 Atlas A2 Pod 样例把 192 卡分作 64 卡 Prefill、128 卡 Decode。[原分支说明](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/a9db4a83d2522e1bd1392cd54054a1965d5461f4/README.md#L27-L31)写的是 H800/H20。比较资源分配时固定模型和 P/D 两侧规模，不能用同一仓库名合并两组环境。 |
| 趋境科技 · 09-15 [Mooncake 生产实践](https://kvcache.ai/blog/mooncake-in-approaching-ai/) | 组内只给 Prefill 开 HiCache，每组独立部署 Store。读超时用已取回部分并重算余下内容，持续故障时断开 Store，保留本地缓存。分别查单次超时与整组降级，具体熔断阈值未披露。 |
| 浪潮信息 · 09-14 [Mooncake 共享全闪对照](https://www.ieisystem.com/blog/23418.html) | 160K 上下文、两机 16 卡、TP4/DP2、每节点 8 QPS。8–32 个活跃用户时三条路径平均 TTFT 均在 4.64–5.18 s。48 人时本地 SSD、共享全闪、充足内存的 P99 TTFT 分别为 53.76、6.57、6.63 s。命中率也分别为 92.81%、98.44%、98.45%，应另控命中率再比较介质。报告未指明 MoE 型号。 |
| 浪潮信息 · 03-03 [元脑 KOS MantaKV](https://www.ieisystem.com/about/news/21486.html) 和新华三 · 09-07 [CMS 分层存储](https://www.h3c.com/cn/d_202609/2910937_30008_0.htm) | 前者合并 Prefill 卸载与交接写入，Decode 仍需从 CXL 共享池加载增量，报告对照限定在 100% 复用。后者按稀疏读与块存取区分 CXL Load/Store 和 NVMe-oF KV Put/Get。两类操作粒度不同，缺少同一请求负载下的端到端对照。 |
| [字节跳动](ByteDance.md) · 火山引擎 [ServingKit](https://docs.volcengine.com/docs/vke/servingkit-overview?lang=zh) / [EIC](https://docs.volcengine.com/docs/elastic-instant-cache/benefits?lang=zh) / [方舟上下文缓存](https://docs.volcengine.com/docs/ark/context-cache?lang=zh) | 12-27 的 ServingKit 文档说明可部署 P/D 分离。EIC 文档描述按命名空间管理多级缓存。方舟 Responses API 则可重复长前缀、只改末尾问题，检查 `usage.input_tokens_details.cached_tokens`。Batch Chat 的 `cached_tokens` 固定为 0，无法据此算命中率。这些字段也无法识别后端是否使用 EIC。 |
| PPIO · 11-05 [Prompt Cache](https://resource.ppio.com/docs/model/llm-prompt-cache) | 文档描述相同提示直接返回缓存结果，但示例中 `prompt_tokens` 为 3,295，`prompt_tokens_details.cached_tokens` 仅 448。分别重复完整提示、只改后缀、改首段，保留用量与首字时间。单凭非零缓存计数无法判断复用了完整输出还是部分输入。 |
| [科大讯飞](iFLYTEK.md) · [星火 Chat 协议](https://www.xfyun.cn/doc/spark/MaaS-Chat.html) | 流式请求开启 `stream_options.include_usage` 后，收到 `finish_reason` 仍要继续读取用量帧。`completion_tokens` 已含思考 token。比较首个思考片段和首个可见答案时，保留两个时间戳，避免重复累计输出。 |
| 硅基流动 · 11-07 [弹性调度披露](https://www.siliconflow.cn/news/dzrl9qom37luz971sw5ctxzh) · Juicedata · 08-19 [Nydus 与 JuiceFS 对照](https://juicefs.com/zh-cn/blog/solutions/nydus-juicefs-ai-inference-container-image-acceleration) | 前者讨论预测流量、加快加载与资源调配，未给出可复现的模型和集群配置。后者只测推理镜像的 Cold Pull + Run，OCI 为 116 s，按需加载为 16 s，分布式缓存预热后约 1.4 s。两份报告独立，还要单独测从容器启动到权重就绪、首个请求完成的时间。 |

## 只用 CPU 做检查

以下四项已在 CPU 上复查（Python 3.12、G++ 14.2）。在各自链接所指提交的仓库根目录运行。它们只检查统计函数、分组、源码声明和主机端布局，不涉及模型加载、设备执行或线上性能。

**采样检查留下几个有效 token？** 只截取 DeepInfer [随机化概率积分变换与 KS 检验](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/tests/models/test_sampler.py#L51-L94)的三个函数，使用 NumPy 2.3.5 和两步合成轨迹。第一步所选 token 的概率始终是 0.25，依次改动其累计概率。

```sh
{
  echo 'import numpy as np'
  sed -n '51,94p' tests/models/test_sampler.py
  cat <<'PY'
for a in (0.25, 0.20, np.nan):
    result = pit_ks([a, 1.0], np.log([0.25, 0.75]).tolist(), seed=42)
    print(None if result is None else result[2])
PY
} | python3 -B -
```

依次得到 `2`、`None`、`None`。累计概率比所选概率小 0.05，超过容差 0.01，或输入含 NaN 时，函数排除整条轨迹。检查采样分布时应同时报告有效轨迹数。这里没有运行上游模型测试。

**同样每机 6 个 rank，分组都合法吗？** 沐曦的[本机分组函数](https://github.com/MetaX-MACA/vLLM-metax/blob/ffe8594777b22548dd2f279ec904d0b6a29c7d1c/vllm_metax/_maca_device_order.py#L203-L227)按 TP 最快变化的顺序切分连续 rank。在装有 `regex` 的 Python 环境运行下面的代码，固定 PCP=DP=1，两台主机共 12 个 rank。

```python
from runpy import run_path
m = run_path("vllm_metax/_maca_device_order.py")
local = m["_local_dimensions"]
for tp, pp in [(4, 3), (3, 4)]:
    try:
        print(tp, pp, local(tp, 1, pp, 1, 2))
    except m["DeviceOrderError"] as err:
        print(tp, pp, str(err))
```

TP=4、PP=3 时，第一个节点分到一整组再加半组，触发 `DeviceOrderError`。TP=3、PP=4 时，每个节点恰好两组，返回 `(3, 1, 2, 1, 1)`。这只解释排序工具接受的分组形状。

**平台是否声明使用自定义集合通信算子？** 在摩尔线程 vllm-musa 中运行 `python3 -B tests/test_musa_platform_collectives_source.py -v`。[上游测试](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/tests/test_musa_platform_collectives_source.py#L11-L48)解析 Python 语法树，检查平台类用类方法直接返回 `True`。1 项通过。实际图捕获仍需相应设备与运行库。

**每批预留多少状态空间？** 在 MiniMax MFlashKV 中按[批接口声明](https://github.com/MiniMax-AI/MFlashKV/blob/2f06a7af613936d6bca4c1caaaa4749320497598/include/mflashkv/batch.hpp#L15-L43)验证 128 个槽。以下断言通过。状态数组需 8,192 B，描述符需 3,072 B，均不含每项 4 KiB 的数据页。

```sh
g++ -std=c++17 -Iinclude -fsyntax-only -x c++ - <<'CPP'
#include "mflashkv/batch.hpp"
using namespace mflashkv;
static_assert(IoStatus{}.code == IoCode::NotCompleted);
static_assert(kBlockBytes == 4096);
static_assert(sizeof(IoStatus) * 128 == 8192);
static_assert(sizeof(IoRequest) * 128 == 3072);
CPP
```
