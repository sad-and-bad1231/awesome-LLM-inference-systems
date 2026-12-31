# Benchmarking & Systems Analysis

[← Topics](README.md) · [← Home](../README.md)

**压测目标到达率相同，服务端为什么看到两种流量，达标率该用哪个分母？**

| 阅读层 | 评测与系统分析 |
|---|---|
| [工业实现](benchmarking-analysis/industry.md) | 沿上游源码找入口、选择条件与回退，再核对企业公开的实现。 |
| [组织与固定平台](benchmarking-analysis/platform.md) | 对齐计划、实际发送和服务端时间，重算逐请求的联合达标率。 |
| [研究问题与论文](benchmarking-analysis/papers/README.md) | 沿 8 个分册查同题对照、原始证据与外推边界。 |

[固定平台实验](benchmarking-analysis/platform.md#固定平台实验) · [同题对照](benchmarking-analysis/papers/README.md#同题对照) · [问题速查](benchmarking-analysis/papers/README.md#问题速查) · [上游](benchmarking-analysis/industry.md#open-source-ecosystem) · [企业实践](benchmarking-analysis/industry.md#industry-practice--engineering-developments)

## 旧链接索引

原有书签可从这里转到对应原文。

**工业实现**

- <a name="overview--principles"></a>[Overview & principles](benchmarking-analysis/industry.md#overview--principles)
- <a name="open-source-ecosystem"></a>[Open-source ecosystem](benchmarking-analysis/industry.md#open-source-ecosystem)
- <a name="上游与跨平台资料"></a>[上游与跨平台资料](benchmarking-analysis/industry.md#上游与跨平台资料)
- <a name="昇腾算子评测与整引擎验收"></a>[昇腾算子评测与整引擎验收](benchmarking-analysis/industry.md#昇腾算子评测与整引擎验收)
- <a name="从压测的到达过程读起"></a>[从压测的到达过程读起](benchmarking-analysis/industry.md#从压测的到达过程读起)
- <a name="trace-要保留哪一种因果关系"></a>[Trace 要保留哪一种因果关系？](benchmarking-analysis/industry.md#trace-要保留哪一种因果关系)
- <a name="把-clientengine-与设备日志对齐"></a>[把 client、engine 与设备日志对齐](benchmarking-analysis/industry.md#把-clientengine-与设备日志对齐)
- <a name="从真实负载挑对照先分观测单位再看相关性"></a>[从真实负载挑对照：先分观测单位，再看相关性](benchmarking-analysis/industry.md#从真实负载挑对照先分观测单位再看相关性)
- <a name="先分清变慢的三种原因再开-profiler"></a>[先分清变慢的三种原因，再开 profiler](benchmarking-analysis/industry.md#先分清变慢的三种原因再开-profiler)
- <a name="请求都达标了吗先还原联合分布再选择分母"></a>[请求都达标了吗？先还原联合分布，再选择分母](benchmarking-analysis/industry.md#请求都达标了吗先还原联合分布再选择分母)
- <a name="industry-practice--engineering-developments"></a>[Industry practice & engineering developments](benchmarking-analysis/industry.md#industry-practice--engineering-developments)

**组织与固定平台**

- <a name="固定平台实验"></a>[固定平台实验](benchmarking-analysis/platform.md#固定平台实验)
- <a name="组织资源--公开-mod"></a>[组织资源 · 公开 MOD](benchmarking-analysis/platform.md#组织资源--公开-mod)

**研究问题与论文**

- <a name="research-directions-6"></a>[Research directions (6)](benchmarking-analysis/papers/README.md#research-directions-6)
- <a name="同题对照"></a>[同题对照](benchmarking-analysis/papers/README.md#同题对照)
- <a name="问题速查"></a>[问题速查](benchmarking-analysis/papers/README.md#问题速查)
- <a name="papers-100"></a><a name="papers-105"></a><a name="papers-106"></a><a name="papers-116"></a><a name="papers-127"></a><a name="papers-133"></a><a name="papers-134"></a>[Papers (134)](benchmarking-analysis/papers/README.md#papers-134)
- <a name="foundations"></a>[Foundations](benchmarking-analysis/papers/README.md#foundations)

**Serving Benchmarks & Workloads · 1/2**

- <a name="serving-benchmarks--workloads-23"></a><a name="serving-benchmarks--workloads-27"></a><a name="serving-benchmarks--workloads-34"></a><a name="serving-benchmarks--workloads-33"></a>[Serving Benchmarks & Workloads (33)](benchmarking-analysis/papers/01-workload-1.md#serving-benchmarks--workloads-33)
- <a name="真实流量到达会话依赖与-cache-身份"></a>[真实流量到达、会话依赖与 cache 身份](benchmarking-analysis/papers/01-workload-1.md#真实流量到达会话依赖与-cache-身份)
- <a name="回放是否保留突发会话和缓存身份"></a>[回放是否保留突发、会话和缓存身份？](benchmarking-analysis/papers/01-workload-1.md#回放是否保留突发会话和缓存身份)
- <a name="回放能否保留调用依赖并选对部署配置"></a>[回放能否保留调用依赖并选对部署配置？](benchmarking-analysis/papers/01-workload-1.md#回放能否保留调用依赖并选对部署配置)
- <a name="哪些指标能预测实际-slo-或任务质量"></a>[哪些指标能预测实际 SLO 或任务质量](benchmarking-analysis/papers/01-workload-1.md#哪些指标能预测实际-slo-或任务质量)
- <a name="哪项延迟真正预示-slo-或任务失败"></a>[哪项延迟真正预示 SLO 或任务失败？](benchmarking-analysis/papers/01-workload-1.md#哪项延迟真正预示-slo-或任务失败)
- <a name="设备和端到端流程的容量成本"></a>[设备和端到端流程的容量成本](benchmarking-analysis/papers/01-workload-1.md#设备和端到端流程的容量成本)
- <a name="设备时间等待占用和任务成本怎样分摊"></a>[设备时间、等待占用和任务成本怎样分摊？](benchmarking-analysis/papers/01-workload-1.md#设备时间等待占用和任务成本怎样分摊)

**Serving Benchmarks & Workloads · 2/2**

- <a name="怎样验证-agent-的-serving-优化"></a>[怎样验证 agent 的 serving 优化](benchmarking-analysis/papers/01-workload-2.md#怎样验证-agent-的-serving-优化)
- <a name="系统优化-agent-的成绩能否在新流量上复现"></a>[系统优化 agent 的成绩能否在新流量上复现？](benchmarking-analysis/papers/01-workload-2.md#系统优化-agent-的成绩能否在新流量上复现)

**Performance & Efficiency Studies · 1/2**

- <a name="performance--efficiency-studies-28"></a><a name="performance--efficiency-studies-34"></a><a name="performance--efficiency-studies-36"></a><a name="performance--efficiency-studies-41"></a><a name="performance--efficiency-studies-42"></a>[Performance & Efficiency Studies (42)](benchmarking-analysis/papers/02-efficiency-1.md#performance--efficiency-studies-42)
- <a name="容量供给调度与并行通信"></a>[容量供给、调度与并行通信](benchmarking-analysis/papers/02-efficiency-1.md#容量供给调度与并行通信)
- <a name="供给调度和并行通信分别限制多少容量"></a>[供给、调度和并行通信分别限制多少容量？](benchmarking-analysis/papers/02-efficiency-1.md#供给调度和并行通信分别限制多少容量)
- <a name="压缩划分与层次化访存"></a>[压缩、划分与层次化访存](benchmarking-analysis/papers/02-efficiency-1.md#压缩划分与层次化访存)
- <a name="压缩分片和访存如何改变实际瓶颈"></a>[压缩、分片和访存如何改变实际瓶颈？](benchmarking-analysis/papers/02-efficiency-1.md#压缩分片和访存如何改变实际瓶颈)
- <a name="投机的吞吐预算与实际接受"></a>[投机的吞吐、预算与实际接受](benchmarking-analysis/papers/02-efficiency-1.md#投机的吞吐预算与实际接受)
- <a name="投机接受率何时无法预测速度"></a>[投机接受率何时无法预测速度？](benchmarking-analysis/papers/02-efficiency-1.md#投机接受率何时无法预测速度)

**Performance & Efficiency Studies · 2/2**

- <a name="能源归因及任务级成功率"></a>[能源归因及任务级成功率](benchmarking-analysis/papers/02-efficiency-2.md#能源归因及任务级成功率)
- <a name="如何界定采样窗口与设备能耗边界"></a>[如何界定采样窗口与设备能耗边界？](benchmarking-analysis/papers/02-efficiency-2.md#如何界定采样窗口与设备能耗边界)
- <a name="如何把能量分摊到有效输出和任务"></a>[如何把能量分摊到有效输出和任务？](benchmarking-analysis/papers/02-efficiency-2.md#如何把能量分摊到有效输出和任务)
- <a name="端侧与异构加速器的有效算力"></a>[端侧与异构加速器的有效算力](benchmarking-analysis/papers/02-efficiency-2.md#端侧与异构加速器的有效算力)
- <a name="端侧与异构设备的标称算力能兑现多少"></a>[端侧与异构设备的标称算力能兑现多少？](benchmarking-analysis/papers/02-efficiency-2.md#端侧与异构设备的标称算力能兑现多少)

**Profiling & Diagnosis**

- <a name="profiling--diagnosis-7"></a><a name="profiling--diagnosis-8"></a>[Profiling & Diagnosis (8)](benchmarking-analysis/papers/03-profiling.md#profiling--diagnosis-8)
- <a name="剥离启动冷暖软件栈及硬件变量"></a>[剥离启动冷暖、软件栈及硬件变量](benchmarking-analysis/papers/03-profiling.md#剥离启动冷暖软件栈及硬件变量)
- <a name="怎样隔离冷启动硬件与软件栈差异"></a>[怎样隔离冷启动、硬件与软件栈差异？](benchmarking-analysis/papers/03-profiling.md#怎样隔离冷启动硬件与软件栈差异)
- <a name="线上关联请求host-与设备-trace"></a>[线上关联请求、host 与设备 trace](benchmarking-analysis/papers/03-profiling.md#线上关联请求host-与设备-trace)
- <a name="如何低扰动关联请求主机和设备事件"></a>[如何低扰动关联请求、主机和设备事件？](benchmarking-analysis/papers/03-profiling.md#如何低扰动关联请求主机和设备事件)
- <a name="agent-工作流的端到端归因"></a>[Agent 工作流的端到端归因](benchmarking-analysis/papers/03-profiling.md#agent-工作流的端到端归因)
- <a name="怎样追踪跨工具调用的完整等待"></a>[怎样追踪跨工具调用的完整等待？](benchmarking-analysis/papers/03-profiling.md#怎样追踪跨工具调用的完整等待)

**Models & Simulators**

- <a name="models--simulators-17"></a><a name="models--simulators-18"></a><a name="models--simulators-21"></a><a name="models--simulators-22"></a>[Models & Simulators (22)](benchmarking-analysis/papers/04-modeling.md#models--simulators-22)
- <a name="如何把设备和算子映射为执行时间"></a>[如何把设备和算子映射为执行时间](benchmarking-analysis/papers/04-modeling.md#如何把设备和算子映射为执行时间)
- <a name="设备与算子模型怎样预测执行时间"></a>[设备与算子模型怎样预测执行时间？](benchmarking-analysis/papers/04-modeling.md#设备与算子模型怎样预测执行时间)
- <a name="重现-scheduler到达与分层缓存"></a>[重现 scheduler、到达与分层缓存](benchmarking-analysis/papers/04-modeling.md#重现-scheduler到达与分层缓存)
- <a name="模拟器能否重现排队缓存和动态吞吐"></a>[模拟器能否重现排队、缓存和动态吞吐？](benchmarking-analysis/papers/04-modeling.md#模拟器能否重现排队缓存和动态吞吐)
- <a name="选择硬件拓扑分离粒度和-offload-policy"></a>[选择硬件拓扑、分离粒度和 offload policy](benchmarking-analysis/papers/04-modeling.md#选择硬件拓扑分离粒度和-offload-policy)
- <a name="如何预测拓扑分离或卸载的收益边界"></a>[如何预测拓扑、分离或卸载的收益边界？](benchmarking-analysis/papers/04-modeling.md#如何预测拓扑分离或卸载的收益边界)
- <a name="用理论刻画容量输出不确定性与跨区排队"></a>[用理论刻画容量、输出不确定性与跨区排队](benchmarking-analysis/papers/04-modeling.md#用理论刻画容量输出不确定性与跨区排队)
- <a name="怎样给不确定负载下的容量和排队设界"></a>[怎样给不确定负载下的容量和排队设界？](benchmarking-analysis/papers/04-modeling.md#怎样给不确定负载下的容量和排队设界)

**Correctness & Reliability**

- <a name="correctness--reliability-16"></a><a name="correctness--reliability-18"></a>[Correctness & Reliability (18)](benchmarking-analysis/papers/05-correctness.md#correctness--reliability-18)
- <a name="缓存语义改变之后质量与决策还一致吗"></a>[缓存语义改变之后，质量与决策还一致吗](benchmarking-analysis/papers/05-correctness.md#缓存语义改变之后质量与决策还一致吗)
- <a name="缓存改变后怎样验证决策保持一致"></a>[缓存改变后怎样验证决策保持一致？](benchmarking-analysis/papers/05-correctness.md#缓存改变后怎样验证决策保持一致)
- <a name="从数值变化到输出漂移与确定性"></a>[从数值变化到输出漂移与确定性](benchmarking-analysis/papers/05-correctness.md#从数值变化到输出漂移与确定性)
- <a name="如何定位数值漂移并检验批不变性"></a>[如何定位数值漂移并检验批不变性？](benchmarking-analysis/papers/05-correctness.md#如何定位数值漂移并检验批不变性)
- <a name="防御性回归运行时合同和异常恢复"></a>[防御性回归、运行时合同和异常恢复](benchmarking-analysis/papers/05-correctness.md#防御性回归运行时合同和异常恢复)
- <a name="运行时异常与恢复怎样做回归验证"></a>[运行时异常与恢复怎样做回归验证？](benchmarking-analysis/papers/05-correctness.md#运行时异常与恢复怎样做回归验证)

**Kernel Benchmarks**

- <a name="kernel-benchmarks-10"></a><a name="kernel-benchmarks-11"></a>[Kernel Benchmarks (11)](benchmarking-analysis/papers/06-kernel.md#kernel-benchmarks-11)
- <a name="什么算一次真实的算子加速"></a>[什么算一次真实的算子加速](benchmarking-analysis/papers/06-kernel.md#什么算一次真实的算子加速)
- <a name="通过正确性后还有多少内核真正快于强基线"></a>[通过正确性后还有多少内核真正快于强基线？](benchmarking-analysis/papers/06-kernel.md#通过正确性后还有多少内核真正快于强基线)
- <a name="从新-isadsl-与端侧前提验证泛化"></a>[从新 ISA、DSL 与端侧前提验证泛化](benchmarking-analysis/papers/06-kernel.md#从新-isadsl-与端侧前提验证泛化)
- <a name="新-isadsl-和端侧后端如何检验泛化"></a>[新 ISA、DSL 和端侧后端如何检验泛化？](benchmarking-analysis/papers/06-kernel.md#新-isadsl-和端侧后端如何检验泛化)
- <a name="通信正确性与性能必须在同一拓扑验收"></a>[通信正确性与性能必须在同一拓扑验收](benchmarking-analysis/papers/06-kernel.md#通信正确性与性能必须在同一拓扑验收)
- <a name="通信怎样在同一拓扑同时验收正确性与性能"></a>[通信怎样在同一拓扑同时验收正确性与性能？](benchmarking-analysis/papers/06-kernel.md#通信怎样在同一拓扑同时验收正确性与性能)
