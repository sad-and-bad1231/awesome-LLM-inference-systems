# CoreWeave

[← Organizations](README.md)

CoreWeave exposes three different layers: an open weight loader, a managed object-storage cache, and a managed inference service. They shorten different parts of a request’s path.

| Boundary | Direct source | Useful inference, and its limit |
|---|---|---|
| Artifact → resident weights | [Tensorizer](https://github.com/coreweave/tensorizer/blob/27ecd6d44e7cad112070ce8ab2660a48213a63f0/README.md) · [deserializer](https://github.com/coreweave/tensorizer/blob/27ecd6d44e7cad112070ce8ab2660a48213a63f0/tensorizer/serialization.py#L1899-L1950) · [vLLM integration](https://docs.vllm.ai/en/latest/models/extensions/tensorizer/) | Serialize model tensors in advance, then load from a file or a compatible HTTP/S3 endpoint. Parallel readers need a reopenable source and byte-range support on HTTP: auto-selection can drop to one reader, while explicitly requesting unsupported parallel reads raises an error. This loads weights, not attention KV. |
| Object store → local node cache | [CoreWeave’s LOTA design](https://www.coreweave.com/blog/new-in-coreweave-ai-object-storage-cross-region-writes-and-archive-storage) | The CKS proxy caches objects on node-local NVMe. A warm object read is not a restored KV prefix: the serving engine must still establish model/prefix identity, layout and readiness. |
| Weights + runtime → endpoint | [Dedicated Inference](https://www.coreweave.com/products/dedicated-inference) · [validated Red Hat stack on CKS](https://www.redhat.com/en/blog/red-hat-ai-inference-brings-llm-d-any-managed-kubernetes-starting-coreweave-and-microsoft-azure) | Dedicated Inference lets customers choose GPUs, vLLM/SGLang and replica bounds while CoreWeave operates the serving infrastructure. Running inference on CKS instead leaves the serving stack to the customer. The portfolio does not disclose a universal routing policy or cache-hit rate. |

**Measurement boundary.** The [Tensorizer benchmark protocol](https://github.com/coreweave/tensorizer/blob/27ecd6d44e7cad112070ce8ab2660a48213a63f0/examples/benchmark/README.md#pvc) compares deserializers on the same NVMe-backed volume, not one remote object store against another. Its [timer](https://github.com/coreweave/tensorizer/blob/27ecd6d44e7cad112070ce8ab2660a48213a63f0/examples/benchmark/deserialize_benchmark.py#L81-L116) stops after populating the model; the optional generation check runs later. Separate storage bytes/s, time until weights are resident, replica-ready time and first streamed token before reporting a cold-start improvement.

CoreWeave is also a [founding contributor to llm-d](https://www.coreweave.com/blog/the-next-chapter-for-ai-infrastructure-why-llm-ds-move-to-cncf-matters). [Community release notes](https://github.com/llm-d/llm-d/releases/tag/v1.1.0) describe shared functionality, not the private implementation or measured performance of Dedicated Inference.
