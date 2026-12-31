# Emerging inference research frontiers

[← Home](../README.md) · [Technical Topics](../topics/README.md)

**执行单位、状态寿命或反馈时限变了，原有的服务指标还能解释用户体验吗？**

| 阅读层 | 研究前沿 |
|---|---|
| [工业实现](industry.md) | 追踪会话恢复、线上控制、扩散提交和多模态交接。 |
| [组织与固定平台](platform.md) | 先固定回放与验收条件，再区分公开结果、源码推断与待测假设。 |
| [研究问题与论文](papers/README.md) | 按执行约定查 Agent、引擎演化、扩散、共享证据与实时交互。 |

| 范式 | 工业实现 | 实验与复核 | 研究问题 |
|---|---|---|---|
| Agent 会话 | [Agent 会话能回到哪个副本](industry.md#agent-会话能回到哪个副本) | [重放工具返回与前缀恢复](platform.md#agent-回放与前缀恢复) | [分支恢复与程序调度](papers/agent.md) |
| 引擎演化 | [引擎演化的上线条件](industry.md#引擎演化的上线条件) | [区分复用补丁与跨任务迁移](platform.md#区分搜索继承与跨任务迁移) | [搜索继承与线上验收](papers/evolution.md) |
| 扩散推理 | [扩散模型的提议与提交](industry.md#扩散模型的提议与提交) | [按固定版复核 canvas 提交](platform.md#在固定版本追踪-canvas) | [去噪调度与生成正确性](papers/diffusion.md) |
| 共享证据 | [共享文档中的独立判定](industry.md#共享文档中的独立判定) | [对调题序并检查决策翻转](platform.md#一份文档中的多个判断能否重排) | [共享输入与独立判定](papers/shared-evidence.md) |
| 实时交互 | [实时交互的取消和交付](industry.md#实时交互的取消和交付) | [核对输入到播放的时限](platform.md#一边说话一边等工具结果) | [多模态交接与动作截止期](papers/interactive.md) |

Frontiers track new execution contracts and system-optimization lifecycles that cannot be adequately described by a single established topic. They are not another bibliography. Concrete papers and implementations retain their primary homes in the technical topics.

## The frontier test

A direction belongs here when it changes the unit of execution, workload contract or optimization lifecycle; has a traceable technical mechanism with evidence appropriate to its maturity; and exposes a falsifiable unresolved systems problem. Novelty alone is insufficient. Demote established mechanisms when their own technical topic can explain the research question.

## Update rule

Keep this page selective; retain source anchors, new systems contracts and decisive research questions. Track individual PRs and mechanism improvements in their technical topics. Historical evidence is available in [October scan](2026-10-frontier-scan.md), [review receipts](../reviews/README.md) and the [pre-reorganization frontier snapshot](https://github.com/sad-and-bad1231/awesome-LLM-inference-systems/blob/21dbb9c17bc402ccd84b791d2804020d9794e3ed/frontiers/README.md).

## 旧链接索引

原有书签可从这里转到对应原文。

**工业实现**

- <a name="where-can-a-returning-branch-actually-run"></a>[Where can a returning branch actually run?](industry.md#where-can-a-returning-branch-actually-run)
- <a name="which-changes-can-reach-live-requests"></a>[Which changes can reach live requests?](industry.md#which-changes-can-reach-live-requests)
- <a name="industry-practice-discrete-and-continuous-diffusion"></a>[Industry practice: discrete and continuous diffusion](industry.md#industry-practice-discrete-and-continuous-diffusion)
- <a name="industry-practice-multimodal-encoding-and-stage-handoffs"></a>[Industry practice: multimodal encoding and stage handoffs](industry.md#industry-practice-multimodal-encoding-and-stage-handoffs)

**Agent 会话**

- <a name="agent-native-inference-systems"></a>[Agent-native inference systems](papers/agent.md#agent-native-inference-systems)

**引擎演化**

- <a name="autonomous-inference-optimization--rsi"></a>[Autonomous inference optimization & RSI](papers/evolution.md#autonomous-inference-optimization--rsi)
- <a name="autonomous-inference-engine-evolution-separate-engine-evolution-from-rsi"></a>[Autonomous inference-engine evolution: separate engine evolution from RSI](papers/evolution.md#autonomous-inference-engine-evolution-separate-engine-evolution-from-rsi)
- <a name="what-carries-over-to-the-next-search"></a>[What carries over to the next search?](papers/evolution.md#what-carries-over-to-the-next-search)

**扩散推理**

- <a name="beyond-autoregressive-inference"></a>[Beyond autoregressive inference](papers/diffusion.md#beyond-autoregressive-inference)
- <a name="which-denoising-step-runs-next"></a>[Which denoising step runs next?](papers/diffusion.md#which-denoising-step-runs-next)

**共享证据**

- <a name="serving-decisions-over-shared-evidence"></a>[Serving decisions over shared evidence](papers/shared-evidence.md#serving-decisions-over-shared-evidence)

**实时交互**

- <a name="real-time-multimodal--interactive-inference"></a>[Real-time multimodal & interactive inference](papers/interactive.md#real-time-multimodal--interactive-inference)

**研究问题与论文**

- <a name="watching-not-yet-promoting"></a>[Watching, not yet promoting](papers/README.md#watching-not-yet-promoting)
