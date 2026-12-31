# Decoding Acceleration

[← Topics](README.md) · [← Home](../README.md)

**一次提议经过验证后，哪些 token 和 KV 真正留给下一轮？**

| 阅读层 | 解码加速 |
|---|---|
| [工业实现](decoding-acceleration/industry.md) | 沿上游源码找入口、选择条件与回退，再核对企业公开的实现。 |
| [组织与固定平台](decoding-acceleration/platform.md) | 固定采样参数，分开计提议、验证、提交行数和每轮耗时。 |
| [研究问题与论文](decoding-acceleration/papers/README.md) | 沿 6 个分册查同题对照、原始证据与外推边界。 |

[固定平台实验](decoding-acceleration/platform.md#固定平台实验) · [同题对照](decoding-acceleration/papers/README.md#同题对照) · [问题速查](decoding-acceleration/papers/README.md#问题速查) · [上游](decoding-acceleration/industry.md#open-source-ecosystem) · [企业实践](decoding-acceleration/industry.md#industry-practice--engineering-developments)

## 旧链接索引

原有书签可从这里转到对应原文。

**工业实现**

- <a name="overview--principles"></a>[Overview & principles](decoding-acceleration/industry.md#overview--principles)
- <a name="open-source-ecosystem"></a>[Open-source ecosystem](decoding-acceleration/industry.md#open-source-ecosystem)
- <a name="上游与跨平台资料"></a>[上游与跨平台资料](decoding-acceleration/industry.md#上游与跨平台资料)
- <a name="what-the-serving-code-actually-controls"></a>[What the serving code actually controls](decoding-acceleration/industry.md#what-the-serving-code-actually-controls)
- <a name="验证一整窗拒绝后究竟留下了什么"></a>[验证一整窗，拒绝后究竟留下了什么？](decoding-acceleration/industry.md#验证一整窗拒绝后究竟留下了什么)
- <a name="草稿-kv命中一块究竟承诺了什么"></a>[草稿 KV：命中一块，究竟承诺了什么？](decoding-acceleration/industry.md#草稿-kv命中一块究竟承诺了什么)
- <a name="industry-practice--engineering-developments"></a>[Industry practice & engineering developments](decoding-acceleration/industry.md#industry-practice--engineering-developments)

**组织与固定平台**

- <a name="固定平台实验"></a>[固定平台实验](decoding-acceleration/platform.md#固定平台实验)
- <a name="decode-图回放了究竟跑了几行"></a>[Decode 图回放了，究竟跑了几行？](decoding-acceleration/platform.md#decode-图回放了究竟跑了几行)
- <a name="组织资源--公开-mod"></a>[组织资源 · 公开 MOD](decoding-acceleration/platform.md#组织资源--公开-mod)

**研究问题与论文**

- <a name="research-directions-5"></a>[Research directions (5)](decoding-acceleration/papers/README.md#research-directions-5)
- <a name="find-the-paper-by-the-failing-part-of-the-round"></a>[Find the paper by the failing part of the round](decoding-acceleration/papers/README.md#find-the-paper-by-the-failing-part-of-the-round)
- <a name="read-the-comparison-before-quoting-the-speedup"></a>[Read the comparison before quoting the speedup](decoding-acceleration/papers/README.md#read-the-comparison-before-quoting-the-speedup)
- <a name="同题对照"></a>[同题对照](decoding-acceleration/papers/README.md#同题对照)
- <a name="问题速查"></a>[问题速查](decoding-acceleration/papers/README.md#问题速查)
- <a name="papers-104"></a><a name="papers-118"></a><a name="papers-141"></a><a name="papers-140"></a>[Papers (140)](decoding-acceleration/papers/README.md#papers-140)
- <a name="foundations"></a>[Foundations](decoding-acceleration/papers/README.md#foundations)

**Draft Models & Candidate Generation**

- <a name="draft-models--candidate-generation-28"></a><a name="draft-models--candidate-generation-34"></a>[Draft Models & Candidate Generation (34)](decoding-acceleration/papers/01-draft.md#draft-models--candidate-generation-34)
- <a name="training-for-prefix-survival-and-rollout-alignment"></a>[Training for prefix survival and rollout alignment](decoding-acceleration/papers/01-draft.md#training-for-prefix-survival-and-rollout-alignment)
- <a name="目标模型怎样向草稿传递监督与特征"></a>[目标模型怎样向草稿传递监督与特征？](decoding-acceleration/papers/01-draft.md#目标模型怎样向草稿传递监督与特征)
- <a name="如何改变草稿结构而控制部署成本"></a>[如何改变草稿结构而控制部署成本？](decoding-acceleration/papers/01-draft.md#如何改变草稿结构而控制部署成本)
- <a name="怎样把连续接受和拒绝路径写进训练目标"></a>[怎样把连续接受和拒绝路径写进训练目标？](decoding-acceleration/papers/01-draft.md#怎样把连续接受和拒绝路径写进训练目标)
- <a name="proposal-latency-serial-tails-and-first-token-conditioning"></a>[Proposal latency, serial tails and first-token conditioning](decoding-acceleration/papers/01-draft.md#proposal-latency-serial-tails-and-first-token-conditioning)
- <a name="并行块生成还需要多少串行头"></a>[并行块生成还需要多少串行头？](decoding-acceleration/papers/01-draft.md#并行块生成还需要多少串行头)
- <a name="如何低成本修正并行依赖或缩短串行尾部"></a>[如何低成本修正并行依赖或缩短串行尾部？](decoding-acceleration/papers/01-draft.md#如何低成本修正并行依赖或缩短串行尾部)
- <a name="draft-working-sets-and-proposal-units"></a>[Draft working sets and proposal units](decoding-acceleration/papers/01-draft.md#draft-working-sets-and-proposal-units)
- <a name="长上下文草稿该复用目标的哪些状态"></a>[长上下文草稿该复用目标的哪些状态？](decoding-acceleration/papers/01-draft.md#长上下文草稿该复用目标的哪些状态)
- <a name="提案应该读取哪些状态一次输出什么单位"></a>[提案应该读取哪些状态、一次输出什么单位？](decoding-acceleration/papers/01-draft.md#提案应该读取哪些状态一次输出什么单位)

**Training-Free & Self-Speculation**

- <a name="training-free--self-speculation-25"></a><a name="training-free--self-speculation-28"></a>[Training-Free & Self-Speculation (28)](decoding-acceleration/papers/02-self-speculation.md#training-free--self-speculation-28)
- <a name="long-context-history-access-and-draft-working-sets"></a>[Long-context history access and draft working sets](decoding-acceleration/papers/02-self-speculation.md#long-context-history-access-and-draft-working-sets)
- <a name="长历史草稿只保留什么工作集"></a>[长历史草稿只保留什么工作集？](decoding-acceleration/papers/02-self-speculation.md#长历史草稿只保留什么工作集)
- <a name="怎样从目标验证或检索结果更新草稿历史"></a>[怎样从目标验证或检索结果更新草稿历史？](decoding-acceleration/papers/02-self-speculation.md#怎样从目标验证或检索结果更新草稿历史)
- <a name="cheaper-self-draft-compute-and-shared-weights"></a>[Cheaper self-draft compute and shared weights](decoding-acceleration/papers/02-self-speculation.md#cheaper-self-draft-compute-and-shared-weights)
- <a name="能否少跑几层再用深层验证"></a>[能否少跑几层再用深层验证？](decoding-acceleration/papers/02-self-speculation.md#能否少跑几层再用深层验证)
- <a name="目标与草稿能否共享不同精度的权重"></a>[目标与草稿能否共享不同精度的权重？](decoding-acceleration/papers/02-self-speculation.md#目标与草稿能否共享不同精度的权重)
- <a name="如何在同模型内安排稀疏草拟和验证"></a>[如何在同模型内安排稀疏草拟和验证？](decoding-acceleration/papers/02-self-speculation.md#如何在同模型内安排稀疏草拟和验证)
- <a name="retrieval-and-draft-free-candidates"></a>[Retrieval and draft-free candidates](decoding-acceleration/papers/02-self-speculation.md#retrieval-and-draft-free-candidates)
- <a name="如何从后缀重复片段或已有计算得到候选"></a>[如何从后缀、重复片段或已有计算得到候选？](decoding-acceleration/papers/02-self-speculation.md#如何从后缀重复片段或已有计算得到候选)

**Tree & Parallel Verification**

- <a name="tree--parallel-verification-15"></a><a name="tree--parallel-verification-18"></a><a name="tree--parallel-verification-26"></a>[Tree & Parallel Verification (26)](decoding-acceleration/papers/03-verification.md#tree--parallel-verification-26)
- <a name="tree-shape-pruning-and-verification-cost"></a>[Tree shape, pruning and verification cost](decoding-acceleration/papers/03-verification.md#tree-shape-pruning-and-verification-cost)
- <a name="节点预算给树宽树深还是动态剪枝"></a>[节点预算给树宽、树深还是动态剪枝？](decoding-acceleration/papers/03-verification.md#节点预算给树宽树深还是动态剪枝)
- <a name="整块并行起草后怎样剪枝或补出树外路径"></a>[整块并行起草后，怎样剪枝或补出树外路径？](decoding-acceleration/papers/03-verification.md#整块并行起草后怎样剪枝或补出树外路径)
- <a name="sampling-law-tree-traversal-and-probability-reuse"></a>[Sampling law, tree traversal and probability reuse](decoding-acceleration/papers/03-verification.md#sampling-law-tree-traversal-and-probability-reuse)
- <a name="怎样验收多路径提案而保持目标采样律"></a><a name="验证器保住的是目标分布还是任务分数"></a>[验证器保住的是目标分布还是任务分数？](decoding-acceleration/papers/03-verification.md#验证器保住的是目标分布还是任务分数)
- <a name="parallel-paths-cross-round-overlap-and-branch-state"></a>[Parallel paths, cross-round overlap and branch state](decoding-acceleration/papers/03-verification.md#parallel-paths-cross-round-overlap-and-branch-state)
- <a name="跨轮并行时哪些分支状态可以提前准备"></a>[跨轮并行时哪些分支状态可以提前准备？](decoding-acceleration/papers/03-verification.md#跨轮并行时哪些分支状态可以提前准备)
- <a name="循环模型怎样让起草和深层验证交叠"></a>[循环模型怎样让起草和深层验证交叠？](decoding-acceleration/papers/03-verification.md#循环模型怎样让起草和深层验证交叠)

**Serving Control & State Management · 1/2**

- <a name="serving-control--state-management-22"></a><a name="serving-control--state-management-30"></a><a name="serving-control--state-management-35"></a><a name="serving-control--state-management-34"></a>[Serving Control & State Management (34)](decoding-acceleration/papers/04-serving-1.md#serving-control--state-management-34)
- <a name="load-aware-profitability-and-slos"></a>[Load-aware profitability and SLOs](decoding-acceleration/papers/04-serving-1.md#load-aware-profitability-and-slos)
- <a name="怎样按负载选择开关和验证槽数"></a>[怎样按负载选择开关和验证槽数？](decoding-acceleration/papers/04-serving-1.md#怎样按负载选择开关和验证槽数)
- <a name="如何校准不同负载下的投机收益"></a>[如何校准不同负载下的投机收益？](decoding-acceleration/papers/04-serving-1.md#如何校准不同负载下的投机收益)
- <a name="怎样根据历史收益改变提案和停止时机"></a>[怎样根据历史收益改变提案和停止时机？](decoding-acceleration/papers/04-serving-1.md#怎样根据历史收益改变提案和停止时机)
- <a name="architecture-aware-draft-and-verification-budgets"></a>[Architecture-aware draft and verification budgets](decoding-acceleration/papers/04-serving-1.md#architecture-aware-draft-and-verification-budgets)
- <a name="同批请求的起草与验证深度如何分配"></a>[同批请求的起草与验证深度如何分配？](decoding-acceleration/papers/04-serving-1.md#同批请求的起草与验证深度如何分配)
- <a name="硬件专家集合和视觉历史如何改变验证预算"></a><a name="硬件专家集合视觉历史与输出进度如何改变验证预算"></a>[硬件、专家集合、视觉历史与输出进度如何改变验证预算？](decoding-acceleration/papers/04-serving-1.md#硬件专家集合视觉历史与输出进度如何改变验证预算)
- <a name="accepting-tokens-and-reconstructing-state"></a>[Accepting tokens and reconstructing state](decoding-acceleration/papers/04-serving-1.md#accepting-tokens-and-reconstructing-state)
- <a name="提交后如何恢复树掩码及循环状态"></a>[提交后如何恢复树掩码及循环状态？](decoding-acceleration/papers/04-serving-1.md#提交后如何恢复树掩码及循环状态)

**Serving Control & State Management · 2/2**

- <a name="critical-path-overlap-and-system-optimization"></a>[Critical-path overlap and system optimization](decoding-acceleration/papers/04-serving-2.md#critical-path-overlap-and-system-optimization)
- <a name="如何让起草与验证不再全程串行"></a>[如何让起草与验证不再全程串行？](decoding-acceleration/papers/04-serving-2.md#如何让起草与验证不再全程串行)
- <a name="heterogeneous-and-distributed-placement"></a>[Heterogeneous and distributed placement](decoding-acceleration/papers/04-serving-2.md#heterogeneous-and-distributed-placement)
- <a name="草稿和验证放在不同设备有哪些额外成本"></a>[草稿和验证放在不同设备有哪些额外成本？](decoding-acceleration/papers/04-serving-2.md#草稿和验证放在不同设备有哪些额外成本)

**Diffusion & Non-AR Generation**

- <a name="diffusion--non-ar-generation-17"></a><a name="diffusion--non-ar-generation-18"></a>[Diffusion & Non-AR Generation (18)](decoding-acceleration/papers/05-diffusion.md#diffusion--non-ar-generation-18)
- <a name="position-commit-and-denoising-rounds"></a>[Position commit and denoising rounds](decoding-acceleration/papers/05-diffusion.md#position-commit-and-denoising-rounds)
- <a name="去噪一轮可以安全提交哪些位置"></a>[去噪一轮可以安全提交哪些位置？](decoding-acceleration/papers/05-diffusion.md#去噪一轮可以安全提交哪些位置)
- <a name="cache-validity-sparse-compute-and-peak-memory"></a>[Cache validity, sparse compute and peak memory](decoding-acceleration/papers/05-diffusion.md#cache-validity-sparse-compute-and-peak-memory)
- <a name="哪些位置头和层可以跨轮复用"></a>[哪些位置、头和层可以跨轮复用？](decoding-acceleration/papers/05-diffusion.md#哪些位置头和层可以跨轮复用)
- <a name="如何改变缓存布局和物化范围以控制峰值"></a><a name="减少重算就能降低峰值显存吗"></a>[减少重算就能降低峰值显存吗？](decoding-acceleration/papers/05-diffusion.md#减少重算就能降低峰值显存吗)
- <a name="alternative-generation-and-sampling-contracts"></a>[Alternative generation and sampling contracts](decoding-acceleration/papers/05-diffusion.md#alternative-generation-and-sampling-contracts)
- <a name="生成单位或采样过程改变后怎样定义正确性"></a>[生成单位或采样过程改变后怎样定义正确性？](decoding-acceleration/papers/05-diffusion.md#生成单位或采样过程改变后怎样定义正确性)
