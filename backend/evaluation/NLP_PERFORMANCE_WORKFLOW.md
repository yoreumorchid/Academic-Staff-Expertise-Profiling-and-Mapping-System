# NLP 性能迭代：每次只改一件事

当前目标：先比较一位用户处理 30 篇论文的速度和标签得分，再考虑部署后的实际问题。
模型选择、单次请求并发、完整同步耗时是三项不同的测量。
faculty 规模约 80–100 人；先在费用可接受范围内选质量和可靠性，再比较速度。
当前重点为 Gemini 3.8 Flash low、GPT-6 Luna off、GPT-6.2 Sol low；
DeepSeek Pro 的已有 100 篇结果超过 5 分钟，不再追加。旧型号只作为对照，不代表供应商全部能力。

## 每轮要做的六件事

1. **存一份固定材料。** 相同的摘要、候选词、顺序、分批和提示词。来源变动时另存新版本；不要悄悄替换缺失论文。
2. **先测六篇。** 检查余额、参数支持、输出能否校验。接口 400/401/429 不当成标签质量差。
3. **测 30 篇完整同步。** 比模型时固定并发；比并发时固定模型。保留失败；这轮完整同步每档一轮，不假称三轮均值。
4. **看三项。** 标签得分、完整耗时、是否成功。费用另存，不把请求校验通过率叫作标签准确率。
5. **把候选模型跑进完整同步。** API → PostgreSQL SyncJob → Redis/Celery → ORCID 身份查找/OpenAlex 抓取 → MiniLM/SciBERT → LLM → 保存结果。另测未变化论文不再调用 LLM。
6. **比较标签得分，再做独立人工验证。** 现有开发参考可先计算 precision/recall/F1，用于选候选；必须注明参考来源和局限。不能把格式校验通过当准确率，也不能把自己新写的答案当独立标准。正式研究结论仍需独立、未用于调参的人工测试集。

## 先优化什么

- **模型加载时等待联网：** 准备齐 SciBERT 与 MiniLM，持久化 Hugging Face 缓存，再启用 `NLP_MODELS_LOCAL_ONLY=true`。实现会先解析实际本地快照目录，避免有缓存仍去查网络。缺文件时报错，不伪装处理成功。
- **冷启动：** 下载只需准备一次，但每个新 worker 仍要把文件读进内存。测量时分列 worker 启动、首个任务和后续任务；长期运行 worker 可摊薄这部分开销。
- **Thinking 产生很多输出：** 分别比较 off/low/high。高强度不等于准确度已被证明更高；低强度也可能漏领域。
- **等待 LLM 的方式：** 有界并发让多个网络请求重叠。当前实验上限 12、应用默认 2；单用户可先试 8。100 篇 LLM 单独测试的收益不等于完整同步同比提速。
- **SciBERT 在本机计算：** 旧 100 篇候选提取曾用约 141 秒，含首次加载。换云端 LLM 不会消除这段时间。先确认热态占比，再独立试跨论文批量计算；去掉提取器会改变标签流程，必须重新评价质量。
- **重复向量计算：** 摘要和标签向量批量生成；已完成且处理版本没变的论文跳过。不要为了测速重置真实用户标签。
- **错误造成整批失败：** JSON 模式保证 JSON 语法，不保证论文 ID、候选编号和证据编号正确。必须保留校验；可下一轮独立测试严格 schema/合法编号约束，或只对失败批次做一次有界修复，并计入额外时间和费用。
- **外部抓取：** ORCID/OpenAlex 网络、分页、返回缺摘要都影响总时长。固定输入的 LLM 实验不包括这些开销。
- **同步分段：** 现有单次最多处理 30 篇；100 篇需要继续处理剩余论文。本基准按 30/30/30/10 提交现有任务，不把一次 100 篇 LLM 压测误称为一次系统 Sync。
- **多人和 worker：** 单个任务并发乘以同时运行任务数才接近供应商总请求量。Windows `solo` 只适合本机验证；UAT 部署沿用现有 Celery，在 Linux/Docker 上测实际容量。

## 可重复运行的命令

以下在 `backend` 运行，使用已有 `.venv`。真实回答、摘要和来源身份只保存在 Git 忽略的 `evaluation/private/`。
只有 `--live` 会付费调用；模型比较客户端不自动重试，每次都设置请求预算。
准备齐本地编码模型后，可在这次 PowerShell 会话中设置以下两行，避免准备候选时等待联网：

```powershell
$env:NLP_MODELS_LOCAL_ONLY="true"
$env:HF_HUB_OFFLINE="1"
```

```powershell
# 当前只测 30 篇。填写 ORCID，保存该作者的固定论文集合。
.\.venv\Scripts\python.exe -m evaluation.scripts.benchmark_sync_flow prepare --orcid <ORCID> --limit 30 --out evaluation/private/my_iteration/live30.json

# 完整同步预览；同一命令加 --live 才创建并运行隔离测试环境。
.\.venv\Scripts\python.exe -m evaluation.scripts.benchmark_sync_flow run --snapshot evaluation/private/my_iteration/live30.json --out evaluation/private/my_iteration/full_flow --profiles openai_luna_off_json,gemini_flash38_low_json --concurrency 8
```

`openai_json` 读取 `.env.eval` 的 `OPENAI_MODEL`，缺省已改为 `gpt-6.2-sol`（供应商默认 Thinking）；
重放旧 4o mini 对照时必须显式指定旧型号，不再默默回退到它。
`openai_luna_off_json`、`openai_luna_low_json`、`openai_luna_high_json` 固定测试 `gpt-6-luna`。
更强模型使用 `openai_sol_low_json`/`openai_sol_high_json`、
`gemini_flash38_low_json`/`gemini_flash38_high_json`、
`deepseek_pro_low_json`/`deepseek_pro_high_json`；替换 `--profiles` 时同步调整请求预算。
Luna 的 off 对应 API `reasoning_effort=none`。low/high 不发送不受支持的自定义 temperature；
输出配置明确记录该差异，不能声称所有采样参数完全相同。

每个新实验使用新输出路径。相同 LLM 实验输出可恢复已保存轮次；更改配置时不能接写旧文件。
完整同步使用自建临时数据库、独立 Redis 命名空间与合成账号，结束后清理自有资源；
只支持本地 PostgreSQL，绝不恢复覆盖现有数据库。其登录认证被测试替身替代，不能据此宣称登录安全已验证。
完整同步客户端保留应用实际的 SDK 重试行为，结果记录该设置，区别于不重试的 LLM 单独比较。

## 现在就能重跑的标签对照

速度与标签对照分开：完整后台固定同一作者的 30 篇，标签对照固定已有参考的 27 篇。
原先按 100 篇不超过 300 秒筛选，之后用户明确缩减至 30 篇，不再追加 100 篇实验。
标签对照每档三轮；失败按空预测计入，不能只挑成功样本。
现有 `datasets/gold_tags.jsonl` 共 27 篇、141 个参考标签，标注者来源未核验，属于开发参考。
这轮没有根据模型回答新编或改写这些标签；三个轮次不是 81 篇独立论文。

```powershell
# 新实验目录；冻结原有标签、摘要哈希，再提取所有模型共用的候选。不会调用云端 LLM。
.\.venv\Scripts\python.exe -m evaluation.scripts.compare_publication_llms prepare-reference --dataset evaluation/datasets/gold_tags.jsonl --out evaluation/private/my_accuracy

# 示例比较三档：9 批 × 3 档 × 3 轮 = 81 次请求。加 --live 才付费执行。
.\.venv\Scripts\python.exe -m evaluation.scripts.compare_publication_llms run --inputs evaluation/private/my_accuracy/frozen/inputs.json --out evaluation/private/my_accuracy/predictions.json --profiles openai_luna_off_json,openai_sol_low_json,gemini_flash38_low_json --workflow indexed --repetitions 3 --concurrency 8 --max-requests 81

# 复用已保存回答评分，不再调用云端模型。
.\.venv\Scripts\python.exe -m evaluation.scripts.compare_publication_llms score-reference --inputs evaluation/private/my_accuracy/frozen/inputs.json --reference evaluation/private/my_accuracy/reference.json --results evaluation/private/my_accuracy/predictions.json --out evaluation/private/my_accuracy/scores.json --semantic-threshold 0.7
```

主指标是逐篇宏平均的规范化精确匹配 F1，兼顾多贴和漏贴；辅助指标是 MiniLM 余弦阈值 0.70 的一对一语义 F1。
相同预测或参考标签不能重复得分。阈值是既有开发设置，没有独立标定，不能把相近领域自动当作正确同义词。
严格匹配也会错罚合理的不同表达，所以两项并列保留，不根据谁获胜临时改指标。
输出同时保存宏/微 precision、recall、F1、失败论文数、模型/输入/参考哈希和逐篇明细。
这些分数针对逐篇 LLM 标签；教师档案汇总和课程匹配需要各自的评价单位，不能沿用此分数。
HTTP 402 余额错误单列为账号阻塞，不能当成模型准确度差；充值后用新输出目录补测。

本轮冻结参考、全部回答和逐篇分数位于 `evaluation/private/accuracy_speed_20261213/`。
公开匿名汇总见 `reports/nlp_optimization_20261213.json` 的 `accuracy_speed_evaluation`，结论见同名 Markdown。

## 独立人工参考准备好之后

固定材料目录提供没有模型答案的 `human_reference.html` 和 CSV。
每篇填写 `annotated=yes`、`annotator_id`、`gold_tags`、原文依据与争议备注。
只有确认没有可支持标签才填 `[]`；未标注留白不能当负例。
AI 标注初稿不是独立 gold。具体定义见 [论文标签评估协议](guides/GOLD_PROTOCOL.md)。
然后运行 `compare_publication_llms score --inputs <inputs.json> --results <comparison.json> --annotations <human_reference.csv> --out <accuracy.json>`，
路径均置于 `evaluation/private/`。失败论文按空预测计入，保留精确匹配与语义误差分析的区别。

## UAT 部署准备

1. 在目标服务器/容器环境提前下载同一版本的 SciBERT、MiniLM，也可复制完整缓存（快照和权重文件都要齐）。
2. 复用 `deploy/compose.yaml` 的 `huggingface-cache` 持久卷；API 与 worker 使用相同模型配置和缓存挂载。
3. 开启 `NLP_MODELS_LOCAL_ONLY=true` 并重启对应进程。先运行小样本，确认缺文件能清楚失败、缓存齐全时不出网加载模型。
4. 保留 Gemini/DeepSeek/OpenAI、ORCID/OpenAlex 的网络访问。本地加载开关只作用于本地编码模型，不会让远程 API 离线可用。

模型候选确认后，在实际应用的本机环境配置 API 与 worker，而不是只改 `.env.eval`。
当前推荐 Gemini 3.8 Flash low，配置如下；key 使用该供应商自己的 key，仍只保存在本机：

```dotenv
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.8-flash
LLM_API_BASE=https://generativelanguage.googleapis.com/v1beta/openai/
NLP_LLM_THINKING=low
NLP_LLM_JSON_OUTPUT=true
NLP_EVIDENCE_PROTOCOL=indexed
NLP_LLM_CONCURRENCY=8
NLP_MODELS_LOCAL_ONLY=true
```

同时设置对应 `LLM_API_KEY`，重启 API/worker 后生效。2026-12-13 已按用户要求将实际应用 `.env` 切换至上述 Gemini 配置，使用本机已有的 Gemini key；应用和 Docker 默认值也已同步。共享 LLM 客户端的其他解释调用同样使用 Gemini low；原生 JSON 输出和 indexed 证据协议只用于论文标签生成。
启用上述新协议后，切换模型/Thinking/规则会产生新的处理版本，已完成论文会按单次上限等待重新处理；
不需要重置真实用户标签。只调整并发或本地加载方式不会触发这种重新处理。
现有“每次最多 30 篇”仍保留；100 篇基准通过现有接口连续提交四段，
不能据此宣称浏览器中一次点击已经自动完成 100 篇。登录和页面交互不在这个后端基准内。

具体测量与限制见 [2026-12-03 报告](reports/history/nlp_optimization_20261203.md) 和后续日期报告。
FYP 源报告若未提供，后续需同步修改 Methodology（模型、参数与数据版本）、
Implementation（任务分段、离线加载、校验失败行为）、Evaluation 和 Threats to Validity。
