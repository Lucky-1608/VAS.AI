# Synthetic Local Inference Server Spec (Fixture)

- Hostname: inference-node-local (private VLAN only; never exposed publicly)
- GPU: 1x 24GB VRAM workstation card
- Recommended Quantized Model: Llama-3.1-8B-Instruct (Q4_K_M, ~4.9 GB VRAM)
- Context Window Limit Configured: 8192 tokens
- Max Concurrent Requests: 2
- Observed Median Throughput (Synthetic Fixture): 42 tokens/sec
- Policy Note: Cloud LLM calls are disabled unless explicit remote consent is enabled.
