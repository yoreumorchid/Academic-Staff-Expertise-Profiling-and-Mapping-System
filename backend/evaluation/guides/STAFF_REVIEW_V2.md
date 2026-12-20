# Combined staff expertise review — v0.2, 2026-12-14

## Purpose and sample

Measure profile acceptance and identify concrete NLP improvements. This replaces
the two-mail v0.1 instrument for new collection; preserve November materials.
Eight prepared candidates: two each from AI, Software Engineering, Computer
System & Technology, and Information System. P08's department and ORCID were
verified at https://umexpert.um.edu.my/cv/tehyw on 2026-12-14. All eight official
source snapshots and identifiers stay in ignored evaluation/private/.
Eight candidates do not imply eight invitations/responses or faculty representation.
An additional supervisor review prepared on 2026-12-16 is a separate supplemental
pilot, not a ninth member of the frozen eight-person sample. Keep its source run,
packet manifest and any feedback analysis separate. Its invitation may use an
informal tone. Report handoff: distinguish supervisor feedback from the main
staff-review sample in the evaluation-method and participant descriptions.
All eight department matches were checked against the saved current CV pages.
P07's CV still omits ORCID; retain the separately verified November ORCID source
register rather than claiming that identifier appears in the current CV.

P01–P07 reuse frozen November abstracts (P07 from its successful follow-up).
P08 uses separately dated OpenAlex works, DOI deduplicated, descending year,
up to 30 nonempty abstracts, first resolved author as in the application.
P05 has only 11 abstracts. Website research areas and application tags are not
model inputs. Model AND pipeline changed since November: this is not a controlled
DeepSeek/Gemini comparison. Document source coverage and anchoring limitations.

## One contact, one form

Send each person their own Review.html, with Review.txt as an alternative.
HTML runs locally and downloads JSON; no upload or automatic saving occurs.
Researcher verifies recipient/supervisor addresses and sends invitations personally.
Do not send the entire private package. Pilot wording with one person before wider
distribution, measure completion time and version any wording changes separately.
No completion-time promise is established yet.

1. Anonymous-use permission, explaining that feedback evaluates NLP expertise
   extraction quality and identifies improvements. The revised HTML omits the
   separate name/department confirmation question; corrections remain possible below.
2. Main research areas as keywords, placed first. Same-document predictions can influence
   answers: this is not guaranteed independent ground truth.
3. At most 12 tags: Keep / Edit / Remove / Unsure, all initially blank. Optional
   Edit/Remove reason: Not my expertise, Too broad, Too specific, Duplicate,
   Past research, Other. Optional preferred wording/comment. Exact per-paper
   excerpts and publication links are collapsed; reading evidence is optional.
4. Three 1–5 items (strongly disagree through strongly agree), also N/A:
   represents current expertise; covers main areas; willingness to use after
   corrections. These are project-specific, not a validated psychometric scale.
5. Missing expertise, publication/identity problems, one improvement, optional minutes.

Freeze the review subset before feedback: most distinct supporting papers first,
alphabetical ties, maximum 12. Keep all labels in raw output and the HTML reference
list. This favors frequently evidenced areas. Action rates describe the reviewed
subset only, not all generated tags. Do not remove implausible labels manually.

## Runtime alignment

File-only generation uses HarvestService._extract_publication_candidates,
publication_batches and normalize_publication_batch with current Gemini 3.8 Flash
low, indexed evidence, JSON settings and bounded concurrency. Canonical labels
merge by stripped lowercase identity, as in persistence. Paper links come from
validated per-paper evidence, not candidate overlap. Record frozen inputs/hashes,
settings, code hashes, package versions, prompts, responses, usage metadata,
candidates, per-paper outputs and failures privately. No application DB access,
accounts, sync submission or second application job mechanism.
Failed/no-tag profiles cannot produce sendable forms. No fallback to old predictions.
Timing excludes source collection, queueing, embeddings/persistence: not a sync test.
Legacy v0.1 scripts remain for replay and must not generate current UAT materials.

## Private response contract

No application endpoint or API schema changes. Downloaded JSON contains:

```json
{
  "instrument": "staff-review-v0.2",
  "participant_id": "P01",
  "packet_id": "sha256 of instrument/run/participant/reviewed tags",
  "submitted_at": "ISO timestamp",
  "answers": {
    "consent": "Yes", "areas": "staff text",
    "T001_action": "Keep", "T001_reason": "", "T001_comment": "",
    "rating_0": "4", "rating_1": "N/A", "rating_2": "",
    "missing": "", "attribution": "", "improvement": "", "minutes": ""
  }
}
```

HTML wording revision (2026-12-16): title is "A Review of Your Research Expertise",
with bold name, italic department and a horizontal rule. Evidence uses a `>`
expander and title (year); decorative separator dots, vertical bars and list
bullets are omitted. The full-tag list invites optional email corrections.
The return instructions name WANG YINGQI and 23050522@siswa.um.edu.my.
Invitation drafts include To/Subject and numbered local-file/download steps;
recipient addresses in the prepared private drafts come from saved official CVs.
The generator uses a supplied participant email, otherwise an explicit placeholder.
HTML and TXT prompts use polite, explicit writing/selection instructions. The
TXT fallback now matches the HTML questions, omits the identity confirmation,
includes the rating scale and optional time, and explains that only one version
is needed. Invitations identify Dr. Asmiza as the student's supervisor.
Earlier JSON replies containing identity remain accepted. Packet IDs and
the scored tag subset are unchanged. Report handoff: update the staff-review
instrument appendix and proposed section 3.3.4 wording; the report was not edited.

Blanks are unanswered. Only consent=Yes enters quality statistics; declines and
missing permission are separate counts. Reject duplicate participants, mismatched
instrument/packet hashes and invalid action/reason/rating categories. TXT replies
may be transcribed into this JSON, checked against retained originals. Resolve
identity corrections affecting attribution before analyzing that person's quality;
retain the exclusion decision and regenerate/version the packet when necessary.

## Analysis and improvements

Report staff-level counts first, then pooled counts/denominators. Keep/Edit/Remove
rates divide by Keep+Edit+Remove; Unsure and Unanswered remain separate. Empty
denominator = N/A. Keep rate is acceptance, not accuracy; do not pool v0.1's
separate accuracy axis with this instrument. Report each rating's distribution,
median, valid n, N/A and missing counts; no combined satisfaction score. No replies
means unmeasured. Additions do not establish recall/F1.

| Feedback | Investigate before changing pipeline |
|---|---|
| Not my expertise | Author/publication attribution, abstract support, then inference |
| Too broad / specific | Label granularity prompt and original abstract |
| Duplicate | Normalization and cross-paper canonical merging |
| Past research | Publication years and profile aggregation/display |
| Missing main area | Source coverage, selected cap, candidates, then LLM output |

Private issue log: participant/tag, feedback, evidence, confirmed cause or unresolved,
fix, verification and reviewer follow-up. Feedback is a diagnostic lead, not proof
of root cause. Preserve negative feedback. Use identical inputs for focused fixes;
distinguish developer verification from staff-confirmed improvement. Feedback used
for tuning is development data, not held-out evaluation.

Report artifacts: recruitment/sample table, staff action rates, rating distributions,
error-category counts, redacted before/after examples and improvement log. Free text
stays private until manually redacted. Live UI and management UAT remain separate;
publication precision/recall/F1 still require independent human annotations.

Existing report DOCX handoff: 3.3 Evaluation Methods / 3.3.1 Evaluation Design
Overview (sample, instrument, acceptance vs accuracy); 3.5 LLM Provider Evaluation
(current model vs history); 3.6.3 NLP and Expertise Profiling Implementation
(per-paper evidence). The existing 3.3 ends at 3.3.3 Expertise Mapping Validation;
add a proposed 3.3.4 Staff Expertise Profile Acceptance Review for this distinct
instrument. Add findings/limitations only after collection. DOCX unchanged.

## Commands (backend directory)

```powershell
.\.venv\Scripts\python.exe -m evaluation.scripts.staff_review_v2 generate --frozen evaluation/private/2026-12-14/frozen.json --out evaluation/private/2026-12-14/gemini_run_cpu1 --live
.\.venv\Scripts\python.exe -m evaluation.scripts.staff_review_v2 package --run evaluation/private/2026-12-14/gemini_run_cpu1 --out evaluation/private/2026-12-14/packets
.\.venv\Scripts\python.exe -m evaluation.scripts.staff_review_v2 summarize --packets evaluation/private/2026-12-14/packets --replies evaluation/private/2026-12-14/replies --out evaluation/private/2026-12-14/analysis
```

Use new output directories; originals cannot be overwritten. No application API,
frontend build or migration changes required.
