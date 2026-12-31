# Kuaishou / Kwai

**先确定索引的单位。** 读 [Keye 定制 SGLang 的解码路径](https://github.com/Kling-Keye-Official/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/layers/attention/keye_sa_backend.py#L730-L750)时，可把逻辑位置 `0, 1, 2` 的物理槽改成 `7, 2, 5`。普通路径选择位置 `0, 2` 时应交付槽 `7, 5`，确定性路径应直接拿到物理槽。恒等页表发现不了重复映射。此处是模型方的分支，与 Vanchin 的缓存接口分开核对。

[← Organizations](README.md) · [稀疏槽位](china-engineering.md#模型与推测解码) · [专题对照](../topics/kernels-compilers/industry.md)

## Verified public signals

| Official source | Inference concern | Evidence boundary |
|---|---|---|
| [Keye-VL 2.0](https://github.com/Kling-Keye/Keye/blob/f1ee10f4643196c88f93d81c73c2cc48257cc44e/README.md#L49-L69) (2026 model source) | 30B-class / 3B-active visual-language MoE with DSA-style sparse attention and a published 256K long-video context target. | Keye publishes the architecture and checkpoint. StreamLake also hosts third-party models and does not specify a common serving backend. |
| [StreamLake Vanchin model deployment](https://www.streamlake.com/document/WANQING/mf6l61u2aijzj4m3ly8) (service docs) | Dedicated online model deployments, resource isolation, elastic scaling and endpoint management. | An **API/product contract**, not source for the internal scheduler, model placement or GPU kernels. |
| [Vanchin explicit context cache](https://streamlake.com/document/WANQING/mkxypaeruepm2t9mp78) | `create` returns an ID with a default 600 s lifetime. `prefix` reads it. `append` replaces the prefix under that ID, so use separate IDs for independent branches. | The example reports 195 input tokens and 194 cached. It does not specify a last-token recomputation rule. The provider recommends over 1,000 tokens at creation and over 64 per append. The short illustration falls below the creation recommendation. |
| [Vanchin release notes](https://www.streamlake.com/document/WANQING/mdptalisb06i7ai3zdd) (2026) | Publishes cache-hit counters and prompt/completion token observability in inference endpoints. | Monitoring capability is not an independent throughput result or unique cache algorithm. |

<a name="research-reading-angle"></a>

**Kling 4.0** is a separate hosted video generation line. The [Oct 15 launch](https://ir.kuaishou.com/news-releases/news-release-details/kling-ai-officially-launches-next-generation-kling-40-raising) reports up to 30 seconds of output in one generation. Output clip length measures neither wall-clock latency nor first-frame delivery.

## Does top-2,048 remove the dense attention work?

**Reference model.** [Kling-Keye's configuration](https://huggingface.co/Kling-Keye/Keye-VL-2.0-30B-A3B/blob/06db2dff655f0ce90bc631b0a419387706c9fb43/config.json#L7-L57) maps AutoModel to a [mask builder](https://huggingface.co/Kling-Keye/Keye-VL-2.0-30B-A3B/blob/06db2dff655f0ce90bc631b0a419387706c9fb43/modeling_keye_topk_mask_30ba3b.py#L134-L174) allocating `[batch, 1, query length, KV length]`. It rejects invalid indices before scatter. The [attention code](https://huggingface.co/Kling-Keye/Keye-VL-2.0-30B-A3B/blob/06db2dff655f0ce90bc631b0a419387706c9fb43/modeling_keye_topk_mask_30ba3b.py#L468-L485) still computes the full QK matrix. Reducing top-k changes visibility while the score matrix retains its width.

**Custom SGLang branch.** The [H800 TP2 example](https://huggingface.co/Kling-Keye/Keye-VL-2.0-30B-A3B/blob/06db2dff655f0ce90bc631b0a419387706c9fb43/README.md#L72-L119) names a dedicated fork. Its [server arguments](https://github.com/Kling-Keye-Official/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/server_args.py#L2309-L2337) fill unset backends with `keye_sa` under the Hopper/CUDA gate and force 64-token pages. Explicit overrides can therefore leave the page size at 64 without selecting the sparse kernels. Outside that gate the default backend remains available.

[Prefill](https://github.com/Kling-Keye-Official/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/layers/attention/keye_sa_backend.py#L666-L701) deduplicates blocks and passes a query mask. [Decode](https://github.com/Kling-Keye-Official/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/layers/attention/keye_sa_backend.py#L713-L760) views the cache in single-token slots. The deterministic path uses `topk_indices` directly, while the other path remaps them through the page table. Compare physical slots after translation. [HiCache](https://github.com/Kling-Keye-Official/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/server_args.py#L3226-L3234) forces direct I/O when this decode backend is active. The fork does not identify Vanchin's internal implementation.
