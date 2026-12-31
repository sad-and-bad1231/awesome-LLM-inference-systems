# KV 与上下文 · Prefix & Session Reuse · 1/3

[← 专题入口](../../kv-cache-memory.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [下一册](01-prefix-2.md)

<a name="prefix--session-reuse-45"></a>

<a name="prefix--session-reuse-47"></a>

<a name="prefix--session-reuse-49"></a>

### Prefix & Session Reuse (48)

#### P1 Find the right prefix and preserve its identity

真正可复用的语义前缀、命中率和需求暴露；输入重排必须另查语义是否保持。

##### 怎样暴露共享前缀并保持请求身份？

**同题辨析** · RAG 文档改序后，即使前缀能精确复用，答案仍可能变化。ContextPilot 的 LoCoMo 对照中 k=100 时首字更快，评审分数却从 0.437 降至 0.420。对 KaleidoKV、SOLO 应先全重算检验改序，再同序比较复用时间。Prompt Cache 则预划模块位置。写回见 [HotPrefix](01-prefix-3.md#会话状态放在哪层以及怎样恢复)。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [KaleidoKV: Rearranging Evidence for Efficient KV Cache Reuse in Offline RAG Inference](https://arxiv.org/abs/2611.19253) | arXiv 2026 (preprint) | **[problem]** 离线 RAG 的请求常共享证据却不共享顺序，现有前缀缓存不能复用后面才出现的相同证据。<br>**[gap]** 只在固定分组内对齐顺序，漏掉跨组重合；先填满 batch 再排队也会重复计算仍未就绪的前缀。<br>**[approach]** 用全局前缀索引联合重排可交换证据，再按依赖允许前缀就绪的请求入场。<br>**[evidence]** [全文 Table 2](https://arxiv.org/html/2611.19253)：2×RTX A5000、Qwen2.5-14B、Qwen3-8B、Llama-3/3.1-8B（BF16）和 4 个离线 QA 数据集，计入规划后吞吐为最强 ContextPilot 对照的 1.24–1.75×。<br>**[takeaway]** 相同证据集合不保证相同输出：在三个公共数据集上，改序后任务得分相对 SGLang 变化 −0.9 到 +0.4 点；先验证业务允许的顺序，再谈额外前缀命中。 |
| 2024 | [Prompt Cache: Modular Attention Reuse for Low-Latency Inference](https://proceedings.mlsys.org/paper_files/paper/2024/hash/a66caa1703fe34705a4368c3014c1966-Abstract-Conference.html) | MLSys 2024 | **[problem]** 长提示包含重复的文档、系统指令或多轮固定模板，每次重算这些模块会拖慢首 token。<br>**[gap]** 只做同前缀复用不能覆盖摆在不同模块之后的相同文本。<br>**[approach]** PML schema 给模块固定位置区间，单独预计算其 KV，组装时允许不连续 position ID；模块内 token 不看其他独立模块，这改变了 dense causal attention 的依赖。<br>**[evidence]** [作者全文 Fig. 3](https://arxiv.org/html/2311.04934)：Llama-7B、LongBench 的 RTX4090/A40/A100 对照中，模块在 CPU 内存时 TTFT 相对重算加速 1.5–3×，在 GPU 内存时 5–10×。<br>**[takeaway]** 这是带 schema 和预存模块的复用，内存层级明显影响收益，任务分数相近也不保证任意拼接与重算等价。 |
| 2026 | [ContextPilot: Fast Long-Context Inference via Context Reuse](https://proceedings.mlsys.org/paper_files/paper/2026/hash/b0131b6ee02a00b03fc3320176fec8f5-Abstract-Conference.html) | MLSys 2026 | **[problem]** 多轮 RAG 输入含相同证据但排列不同，精确前缀在证据顺序分叉后失效。<br>**[gap]** 用同段落的独立 KV 拼起来会丢跨段依赖，而直接重算未利用已有前缀。<br>**[approach]** 按证据重叠聚类请求并对齐编码顺序，另加顺序标注保留任务所需的原始次序信息。<br>**[evidence]** [MLSys 正文 Table 2](https://proceedings.mlsys.org/paper_files/paper/2026/file/b0131b6ee02a00b03fc3320176fec8f5-Paper-Conference.pdf)：H100、Qwen3-4B/32B 和 Llama-3.3-70B、top-k=15 的多会话 MultihopRAG，prefill 吞吐相对 LMCache、RadixCache、CacheBlend 最高分别 3.08×、2.05×、2.13×，同时报告 F1。<br>**[takeaway]** 对齐后的字面前缀可以精确复用，改序却可能改变答案：独立的 LoCoMo/Mem0、k=100 对照中，TTFT 从 0.101 降至 0.055 s，judge 分数也从 0.437 降至 0.420。 |
| 2026 | [Prefix-Cache-Aware Data Reordering for LLM-Augmented Database Analytics](https://proceedings.mlr.press/v306/li26gn.html) | ICML 2026 | **[problem]** 对逐行 LLM 语义算子的离线表，原始行列顺序让重复字段散落在不同前缀，浪费 prefill。<br>**[gap]** 只看单列去重数或仅重排行，无法同时捕获多列相关性与相邻行前缀。<br>**[approach]** SOLO 用等价于前缀 radix 路径共享的目标择列，再按该列序给行做字典序排序，只用于语义可交换的字段。<br>**[evidence]** §5 和附录 H 表 23，4×RTX A6000 测试台、vLLM 0.10.0，Qwen2.5-7B-Instruct 对 Walmart–Amazon 的 2,000 对记录做实体匹配，SOLO 相对原始字段顺序 prefill TPS 1.20×，TTFT 降 16.6%，重排 0.06 ms/请求。<br>**[takeaway]** 数据库允许重新排列字段，不代表模型预测逐条不变；附录 I 的单独配对试验中，SOLO 换列或行列同换的绝对准确率变化最多 0.6%，但答对／答错翻转的记录最高占 3.0%。 [全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/li26gn/li26gn.pdf) |
