# 研究前沿 · 共享证据

[← 前沿问题](README.md) · [工业实现](../industry.md#共享文档中的独立判定) · [实验与复核](../platform.md#一份文档中的多个判断能否重排) · [上一册](diffusion.md) · [下一册](interactive.md)

**同一份文档上的多个判定还能保持独立吗？**

先查[调度器怎样重排共享输入](../../topics/runtime-scheduling/papers/01-batching-3.md#怎样通过重排共享输入或公共祖先)，再查[缓存改变后怎样验证决策保持一致](../../topics/benchmarking-analysis/papers/05-correctness.md#缓存改变后怎样验证决策保持一致)。复用前缀可以减少计算，题间是否独立还取决于可见位置和注意力掩码。

## Serving decisions over shared evidence

**What is the unit of admission?** One document can drive several routing checks. The caller needs all the answers before acting. [OpenAI’s Decisions API](https://openai.com/index/decisions-api/) accepts up to 400 questions with probability, choice or score outputs. Box reports about 5× faster route selection at equal accuracy against the Responses API on 30 insurance certificate cases. The vendor leaves the serving mechanism unspecified.

**Can the questions stay independent?** [IPPD (EMNLP 2026)](https://aclanthology.org/2026.emnlp-main.2592.pdf#page=5) shares context but isolates AR answers with masks and virtual positions. In [Table 6](https://aclanthology.org/2026.emnlp-main.2592.pdf#page=17), Qwen3-8B on one L40S answered 52.12 vs 25.17 questions/s on RACE but 6.95 vs 11.43 on LongHealth against prefix caching plus PagedAttention (synchronous eager vLLM V0).
