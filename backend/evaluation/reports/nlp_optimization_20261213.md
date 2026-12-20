# 当前结论：先用 Gemini 3.8 Flash low

**推荐 Gemini 3.8 Flash，Thinking low，并发 8；GPT-6 Luna off 是备选。**

| 模型 / Thinking | 严格标签分 | 辅助语义分 | 30 篇完整耗时 |
|---|---:|---:|---:|
| Gemini 3.8 Flash · low | 47.8 | 50.7 | 1 分 21 秒 |
| GPT-6 Luna · off | 47.2 | 56.8 | 1 分 10 秒 |
| Gemini 3.5 Flash-Lite · 默认 | 44.6 | 46.9 | 1 分 37 秒 |
| GPT-6.2 Sol · low | 44.2 | 56.9 | 1 分 23 秒 |
| Gemini 3.5 Flash-Lite · low | 43.5 | 44.5 | 1 分 00 秒 |

严格分看标签是否相同；辅助语义分看表达是否相近。Gemini 与 Luna 的严格分只差 0.6，不能证明实际更准；Luna 的语义分更高。暂按预先指定的严格指标选 Gemini。

测速是同一作者的 30 篇，含 ORCID 查找、实时抓取、NLP 与保存；评分另用 27 篇已有参考、每档三轮。分数为 F1 × 100，参考尚未独立人工复核，不能叫“人工准确率”。2026-12-13 已将本机及默认应用配置切换至 Gemini 3.8 Flash low；已运行的 API/worker 重启后生效。

[评估方法](../../../docs/LLM_EVALUATION.md) · [详细数据](history/nlp_optimization_details_20261213.md)
