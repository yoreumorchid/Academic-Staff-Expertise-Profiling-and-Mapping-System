# Related systems and research methods

LIT-01 evidence, reviewed 2026-11-14. This is a focused comparison for the FYP,
not a systematic review or a product benchmark. Product descriptions establish
documented capabilities, not independently measured accuracy. Unknown means
the inspected source does not establish the feature; it does not mean absence.

## System comparison

| System and primary source | Users and sources | Expertise representation and review | Matching and benchmarking | Evaluation evidence and limit |
|---|---|---|---|---|
| [UMExpert official profile interface](https://umexpert.um.edu.my/simying-ong.html) | UM academics and people looking for researchers; public staff profiles expose affiliations, scholarly identifiers and academic records | Structured public profile and CV sections; the public page does not establish its extraction algorithm or an AI-tag validation workflow | Public profile consultation is observable; course/grant ranking and faculty coverage scoring are unknown from this page | Direct interface observation; no extraction accuracy or acceptance study established by the inspected page |
| [VIVO project description](https://vivoweb.org/about/) | Institutions and research communities; manually maintained data and integrations with institutional and external scholarly systems | Open-source software plus an ontology for recording, editing and connecting scholarly activity | Faceted expert discovery, scholarly network visualization and research-impact assessment are documented; the specific UC-14 ranking and UC-15 coverage formulas are unknown | Project capability description, not a faculty-tag accuracy experiment; deployment data quality depends on populated sources |
| [Symplectic Elements Discovery](https://www.symplectic.co.uk/use-cases/public-profiles/) | Institutions, researchers and public audiences; profiles reuse records already collected in Elements | Public researcher profiles are populated from the research information system; the inspected page does not specify a comparable normalization algorithm or tag-level review protocol | Expertise visibility is documented; course/grant recommendation and the proposed faculty topic-coverage evaluation are unknown from this source | Vendor description of a licensed module; no comparable human tag-accuracy result reported on the page |
| [Elsevier Pure in NSF TIP Investment Explorer](https://www.nsf.gov/tip/resources/pure) | Research-investment stakeholders; the deployed portal combines multiple sources about investments, researchers and organizations | Fingerprint Engine text-mines scholarly material into weighted terms | Investment exploration and analytic views are documented; this deployment is not evidence for the FYP's exact staff-to-course ranking formula | Primary account of a deployed Pure application; no controlled comparison with this FYP. Its configuration must not be generalized to every Pure installation |
| Expertise Insight, current repository | Academic staff and portfolio-authorized faculty administrators; ORCID, OpenAlex, staff supplements and uploaded course/grant documents | SciBERT candidate ranking followed by optional-provider LLM normalization; staff validate/remove/add labels | UC-14 ranks staff against specifications; UC-15 compares internal staff clusters with OpenAlex topics; UC-16 is descriptive; UC-17 uses Global-only priorities | Code and focused tests exist. Fresh predictions and timing exist; human accuracy/acceptance, ranking validity and full UAT remain pending |

These systems already address research visibility and expert discovery. The
FYP should not claim to invent researcher profiling, semantic expert finding,
human profile editing or research analytics. Likewise, an undocumented feature
in a public product page is not a defensible competitive advantage.

## Method comparison

| Primary research | Input and method | Evaluation unit | Relevance and boundary for this FYP |
|---|---|---|---|
| [Balog, Azzopardi and de Rijke, 2006](https://staff.fnwi.uva.nl/m.derijke/wp-content/papercite-data/pdf/balog-formal-2006.pdf), *Formal Models for Expert Finding in Enterprise Corpora* | Probabilistic expert retrieval connects topic queries, documents and candidate people, comparing candidate-based and document-based formulations | Ranked experts for topics in an enterprise corpus | A methodological foundation for separating document relevance from evidence about a person. The enterprise setting does not validate UM staff expertise or teaching suitability |
| [Beltagy, Lo and Cohan, 2019](https://aclanthology.org/D19-1371/), *SciBERT* | BERT-style pretraining on scientific text; evaluated on downstream scientific NLP tasks | Sequence tagging, sentence classification and dependency parsing | Supports selecting a scientific-text encoder as a candidate. It does not establish that this project's regex phrases, mean pooling, 64-token truncation or staff aggregation yield accurate expertise tags |
| [Reimers and Gurevych, 2019](https://aclanthology.org/D19-1410/), *Sentence-BERT* | Siamese/triplet training produces sentence representations that can be compared by cosine similarity | Sentence-level semantic tasks | Supports efficient semantic comparison. Its reported results are not measurements of the configured MiniLM model on local staff labels or of UC-14's combined score |
| [Cohan et al., 2020](https://aclanthology.org/2020.acl-main.207/), *SPECTER* | Scientific document representations incorporate citation-based relatedness; document input uses title and abstract | SciDocs scientific-document tasks, including recommendation | A relevant document-embedding alternative for EMBED-01. Paper similarity is not interchangeable with staff expertise, course suitability or faculty coverage; replacement requires local evaluation |
| [Singh et al., 2023](https://aclanthology.org/2023.emnlp-main.338/), *SciRepEval* | A 24-task benchmark spans classification, regression, ranking and search; task-specific representations motivate SPECTER2 | Multiple document-level task formats | Supports evaluating the actual downstream task instead of assuming one embedding performs equally across use cases. It does not require this FYP to implement every benchmark task |

The sources above support design choices and candidate baselines, not a claim
that SciBERT or the configured LLM is the best model. No cross-paper score table
is provided because the tasks, datasets, labels and units of analysis differ.

## Specific gap and bounded contribution

The local question is whether publicly available publication evidence can
produce staff expertise labels that FCSIT staff consider accurate and useful,
and whether those reviewed profiles support faculty-defined matching and topic
coverage decisions. Existing system descriptions and document benchmarks do
not answer that local empirical question. This is an inference about the scope
of the inspected evidence, not a claim that no previous work addresses it.

The demonstrable contribution is an integrated faculty prototype with traceable
source acquisition, staff correction, deterministic ranking/coverage and
separately evaluated LLM normalization. A research contribution must come from
the evaluation: for example, the measured benefit and errors of normalization
over extraction-only on independently labelled publications, together with
staff-level acceptance and a separate specification-to-staff ranking study.
These outcomes remain unmeasured until the relevant evaluation tasks finish.

## Comparisons to execute

| Question | Comparison | Evidence required | Roadmap |
|---|---|---|---|
| Does normalization help? | Same abstracts and frozen labels, extraction-only versus extraction plus LLM | Per-publication exact/semantic precision, recall and F1; unsupported-label errors; timing | NLP-01, NLP-03 |
| Is the provider justified? | Same inputs, prompts, output schema and conditions across successful provider calls | Quality, parse failures, latency and measured/explicitly estimated cost separately | NLP-02 |
| Are embeddings suitable? | Current encoder versus a relevant document/sentence alternative on the intended task | Local retrieval/ranking judgements; do not transfer published benchmark scores | EMBED-01 |
| Are profiles usable? | Frozen system predictions versus independent staff descriptions and subsequent review | Accuracy judgements, keep/edit/remove decisions, missing areas and actual response counts | UAT-01/02 |
| Does matching support decisions? | Current combined score versus a simple direct-similarity baseline on fixed specifications | Faculty relevance judgements, ranking metrics and error cases | MAP-01 |

## Report handoff

Use the two comparison tables in Related Work, the local question in Research
Gap/Objectives, and the final comparison plan in Evaluation Design. Cite the
primary sources directly. The FYP report source is unavailable; no report file
was edited. LIT-01's comparison deliverable is complete; implementation-quality
and novelty claims remain limited to what the later experiments establish.
