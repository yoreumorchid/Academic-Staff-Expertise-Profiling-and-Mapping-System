# LLM 评估：结果与重跑方法

教师审核材料更新（2026-12-14）：已按当前 Gemini 配置重新生成 8 位候选的审核包，
每部门 2 位，AB 合并，固定每人审核最多 12 个标签。见
[v0.2 协议与反馈文件 contract](../backend/evaluation/guides/STAFF_REVIEW_V2.md) 及
[生成记录](../backend/evaluation/reports/staff_review_preparation_20261214.md)。
这是档案接受度与改进反馈准备；尚无教师回复，不替代下述模型对照或独立人工准确度评估。

更新：2026-12-13。当前按用户要求收缩到 30 篇完整同步；旧 100 篇实验单独保留。

**已选用：Gemini 3.8 Flash low，并发 8；备选 GPT-6 Luna off。2026-12-13 已将本机 `.env`、应用默认值和 Docker 配置切换至所选模型；已运行的 API/worker 需重启后读取新配置。**

切换验证：`python -m pytest tests/test_publication_llm_comparison.py -q`，54 passed；实际使用本机应用配置完成一次 Gemini indexed JSON 标签生成，返回 4 个通过现有证据校验的标签，未写入数据库。此检查确认配置与调用链可用。

| 模型 / Thinking | 严格标签分 | 辅助语义分 | 30 篇完整耗时 |
|---|---:|---:|---:|
| Gemini 3.8 Flash · low | 47.8 | 50.7 | 1 分 21 秒 |
| GPT-6 Luna · off | 47.2 | 56.8 | 1 分 10 秒 |
| Gemini 3.5 Flash-Lite · 默认 | 44.6 | 46.9 | 1 分 37 秒 |
| GPT-6.2 Sol · low | 44.2 | 56.9 | 1 分 23 秒 |
| Gemini 3.5 Flash-Lite · low | 43.5 | 44.5 | 1 分 00 秒 |

分数为逐篇宏平均 F1 × 100，不是“正确论文百分比”。严格分衡量规范化标签精确匹配；辅助语义分采用既有 MiniLM 余弦阈值 0.70，一对一匹配。阈值未独立标定，相近领域也可能被误配，不能代替人工判断。

Gemini 与 Luna 的严格分只差 0.6 分，不能据此宣布真实准确度有明显差距；辅助语义分的次序不同，Luna 与 Sol 更高。暂按事先固定的严格主指标优先选 Gemini，不为了选某模型临时更换主指标。费用可接受，因此不单凭价格选最便宜者。

## 实际做了什么

1. **固定标签参考。** 使用项目原有 `evaluation/datasets/gold_tags.jsonl` 的 27 篇摘要、141 个标签，20 篇计算机类、7 篇社会学科材料。先冻结原标签和文本哈希，再生成本轮回答。没有让当前模型新编标准答案，也没有看完输出再改标签。原标注者来源未核验，因此这是开发参考，不能叫独立人工金标准或未见测试集。
2. **同样条件跑模型。** 9 档配置各跑 3 轮；同一摘要、SciBERT 候选、提示词、编号协议、JSON 模式，并发 8，单独比较不重试。共 243 次请求、729 次论文输出尝试，不等于 729 篇独立论文。Sol 不发送 temperature；DeepSeek Thinking 忽略 temperature，各家 low 也不是相同推理预算。
3. **真正算标签分。** 计算逐篇宏平均及整体微平均 precision、recall、F1。重复标签去重；失败论文按空预测，计入漏标签，不丢弃失败轮次。主指标为严格 F1；辅助语义 F1 一对一匹配，禁止多个标签重复领分。保存逐篇参考、预测和计数。评分对象是每篇论文的 LLM 标签，不是汇总后的教师档案或课程匹配排名。
4. **另测 30 篇完整时间。** 同一作者，ORCID → OpenAlex 作者查找 → 实时抓取 → 固定相同 30 篇 → MiniLM/SciBERT → LLM → 数据保存。用户缩减范围后，停止后续 100 篇/high 扩展；本表五档各一轮，不宣称重复测量均值。
5. **核对成功与开销。** 真实 API/PostgreSQL SyncJob/Redis/Celery，在隔离数据库中运行。包含本地模型冷加载；worker 启动另列。再同步未变材料，核对 0 次 LLM 调用。完整流程保留实际 SDK 重试，区别于标签对照不重试。各案自有数据库和队列命名空间已清理。

Gemini 旧两档曾返回 HTTP 402 余额不足；充值后按同一 30 篇重新运行。402 是账号阻塞，不是模型质量差。DeepSeek Flash low/off 和 GPT-4o mini 的完整测试则有证据/论文编号校验失败，具体错误另列。DeepSeek Pro low/high 已超过 5 分钟，不再重复。

## 怎样继续迭代

只改一个变量：模型、Thinking、并发或提示词。先用固定 30 篇测时间，再用固定参考集评分；不要为了更快删掉证据校验。开发参考可用于候选选择，正式 FYP 准确度结论仍需独立人员审核标签粒度和原文依据，并另留未用于调参的材料。现有参考有漏标和标签粒度差异，例如 opinion-mining 摘要未含 Opinion Mining 参考标签，合理输出也可能被严格分扣分；本轮保留原样，不倒改答案。

- [直接可用的命令与配置](../backend/evaluation/NLP_PERFORMANCE_WORKFLOW.md)：`prepare-reference` 冻结旧参考，`run` 保存模型回答，`score-reference` 离线评分；人工 CSV 使用 `score`。
- [完整分数、失败及历史 100 篇记录](../backend/evaluation/reports/history/nlp_optimization_details_20261213.md)。匿名机器可读汇总在同目录上一级 `nlp_optimization_20261213.json` 的 `accuracy_speed_evaluation`。
- 原文和逐篇回答保存在 Git 忽略的 `backend/evaluation/private/accuracy_speed_20261213/`；公开报告只含匿名汇总。
- [人工标注协议](../backend/evaluation/guides/GOLD_PROTOCOL.md)。NLP-01/02 仍为部分完成。FYP 源文件未提供，需更新 Methodology、Model Selection、Evaluation 和 Threats to Validity，区分开发参考得分与独立人工准确度。

本测试替代登录认证，未包含浏览器操作；30 篇的一位作者测速不代表整个 faculty 的并发容量。
