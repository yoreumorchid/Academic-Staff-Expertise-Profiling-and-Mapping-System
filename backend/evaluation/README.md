# 评估：从这里看

现在的目标：为一个约 80–100 人的 faculty 选择**标签可靠、等待时间合理、费用可接受**的模型。
便宜模型只是对照；不会仅凭便宜或跑得快决定使用哪个供应商。

| 你想知道什么 | 只看这个 |
|---|---|
| 这轮测出了什么、建议选谁 | [最新结果：2026-12-13](reports/nlp_optimization_20261213.md) |
| 下次怎样继续优化、怎样重新跑 | [NLP 性能迭代流程](NLP_PERFORMANCE_WORKFLOW.md) |
| 以后怎样做独立人工标注 | [论文标签评估协议](guides/GOLD_PROTOCOL.md) |

## 当前真正要用的工具

在 `backend` 使用现有虚拟环境运行；完整命令见性能迭代流程。

| 工具 | 用途 |
|---|---|
| `scripts/compare_publication_llms.py` | 同一批摘要比较模型、Thinking、费用和并发；已支持冻结已有参考并计算标签得分 |
| `scripts/benchmark_sync_flow.py` | 从 ORCID 身份查找开始，跑现有 API/Celery/数据库的隔离完整同步 |
| `scripts/benchmark_sync_worker.py` | 上一项自动启动的计时 worker，通常不用手动运行 |

原始摘要、模型回答、草稿标注和运行日志在 `private/`，不会作为公开报告提交。
检查通过代表论文和证据能对应；**不能把它当作标签准确率**。
现在用同一作者的 30 篇测完整耗时，另外 27 篇已有参考标签的论文测 F1；两批材料分开报告。

## 暂时不用看的材料

- `reports/history/`：旧测量、功能验证和历史基线，不是最新结论。
- `archive/scripts/`：已由新工具替代的早期性能脚本，仅供重放旧实验。
- `datasets/`：已有开发材料与合成例子，保留来源；尚不能当作独立人工金标准。
- [系统实际的 NLP 流程](guides/PIPELINE_METHOD.md)、[相关工作](guides/RELATED_WORK.md)：写 FYP 方法章节时使用。
- [教师接受度评估 v0.2](guides/STAFF_REVIEW_V2.md)：8 位候选、每部门 2 位，AB 合并为简短表；Gemini 材料与旧版分开保存，教师反馈待收集。
- [旧同类课程覆盖实验](guides/PEER_BENCHMARK.md)：历史方法记录，不作为当前 NLP 选型依据。

其他 `eval_*`、标注准备和一致性脚本仍为对应研究步骤保留；不需要为了选一个 LLM 把它们全部跑一遍。
原 `LLM_OPTIMIZATION.md` 的使用步骤已合并进“性能迭代流程”，避免两个入口说法不一致。
