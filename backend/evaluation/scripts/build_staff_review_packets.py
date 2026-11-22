"""Build individual English TXT and printable HTML forms from frozen pilot JSON.

No model calls, database access, websites, or response pre-filling.
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path


def document(title: str, body: str) -> str:
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>
body{{font:16px/1.5 Arial,sans-serif;color:#17212b;max-width:1000px;margin:40px auto;padding:0 24px}}
h1{{font-size:28px;color:#000}}h2{{font-size:21px;margin-top:28px;color:#000}}
table{{width:100%;border-collapse:collapse;margin:18px 0}}td,th{{border:1px solid #ccd3da;padding:10px;text-align:left;vertical-align:top}}
th{{background:#eaf0f5}}a{{color:#125b91;overflow-wrap:anywhere}}p{{margin:12px 0}}
pre{{white-space:pre-wrap;font:inherit}}.paper{{break-inside:avoid}}.answer{{min-height:45px;border-bottom:1px solid #ccd3da}}
@media print{{body{{margin:0;font-size:10pt;padding:0}}thead{{display:table-header-group}}tr{{break-inside:avoid}}h2{{break-after:avoid}}.evidence{{break-before:page}}}}
@page{{size:A4;margin:17mm}}
</style><body><h1>{html.escape(title)}</h1>{body}</body></html>'''


def build(run: Path, out: Path) -> None:
    people = json.loads((run / "participants.json").read_text(encoding="utf-8"))
    meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=False)
    index = []
    for person in people:
        pid = person["id"]
        result = json.loads((run / pid / "result.json").read_text(encoding="utf-8"))
        target = out / pid
        target.mkdir()
        identity = f'{person["name"]}\nDepartment of {person["department"]}\nFaculty of Computer Science and Information Technology, Universiti Malaya\nORCID: https://orcid.org/{person["orcid"]}\nReview ID: {pid} | Instrument: v0.1\n'
        part_a = f'''Expertise profile confirmation

{identity}
Please complete this form before viewing the generated tags. Reply in this file
or paste your answers into your email reply.

1. Are the name, faculty, department and ORCID above yours and current?
Yes / Correction:

2. In your own words, list your current research expertise areas.
For each area, you may add one representative publication or project.

Area 1:
Area 2:
Area 3:
Additional areas:

3. Which areas are core expertise, and which are past or secondary interests?
Answer:

4. May I use your feedback anonymously in the Expertise Insight FYP evaluation?
Yes / No:

Date:
'''
        (target / "A_independent_expertise.txt").write_text(part_a, encoding="utf-8")
        (target / "A_independent_expertise.html").write_text(document("Expertise profile confirmation", '<pre>'+html.escape(part_a.split('\n',1)[1])+'</pre>'), encoding="utf-8")
        if result["status"] != "succeeded":
            (target / "REVIEW_NOT_READY.txt").write_text("Generation status: "+result["status"]+". Resolve the recorded failures before sending a generated-tag review.\n", encoding="utf-8")
            index.append(f'{pid}: {person["name"]} — part A only; generation {result["status"]}.')
            continue
        tags = sorted(result["tags"], key=lambda x: x["canonical_label"].casefold())
        papers = result["selected"]
        introduction = f'{identity}\nGenerated from {len(papers)} publication abstracts retrieved on {result["retrieved_at_utc"][:10]}.\nModel: {meta["llm_model"]}; extraction: SciBERT.\n\nFor each tag, choose accuracy and the action you would take on your profile.\nAccuracy: Correct / Partly correct / Incorrect / Unsure.\nAction: Keep / Edit / Remove / Unsure.\nIf editing, give your preferred wording; explain rejected or partly correct tags.\n'
        text_rows, html_rows = [], []
        for i, tag in enumerate(tags, 1):
            phrases = {x.casefold() for x in tag["source_phrases"]}
            evidence = []
            for rec in result["papers"]:
                if phrases.intersection(x[0].casefold() for x in rec.get("keywords", [])):
                    evidence.append(rec["paper_index"])
            label = tag["canonical_label"]
            refs = ', '.join(f'P{x:02}' for x in evidence) or 'No exact candidate-phrase link; review the supplied publication set'
            text_rows.append(f'T{i:02}  {label}\nRelated papers: {refs}\nAccuracy:\nAction:\nPreferred wording / reason:\n')
            linked = ', '.join(f'<a href="#paper{x}">P{x:02}</a>' for x in evidence) or 'No exact phrase link'
            html_rows.append(f'<tr><td>T{i:02}</td><td><strong>{html.escape(label)}</strong><br>{linked}</td><td>Accuracy:<br><br>Action:</td><td>&nbsp;<br><br></td></tr>')
        questions = '''Overall feedback

Use 1 = strongly disagree, 2 = disagree, 3 = neutral, 4 = agree,
5 = strongly agree, or N/A.

1. These generated tags accurately represent my current research expertise:
2. The set covers my main research areas:
3. The tag wording is clear:
4. These tags would help others find me for relevant collaboration:
5. I would use this profile after making my corrections:

Missing expertise areas:
Publications that are not yours, or important papers missing from this set:
One improvement you would most like to see:
Time spent reviewing (minutes):
Date:
'''
        evidence_note = 'These paper links were matched automatically. Please check whether they support the tag and your own expertise.'
        appendix, html_appendix = [], []
        for i, paper in enumerate(papers, 1):
            url = 'https://doi.org/'+paper['doi']
            appendix.append(f'P{i:02} | {paper["year"]} | {paper["title"]}\n{url}\n{paper["abstract"]}\n')
            html_appendix.append(f'<section class="paper" id="paper{i}"><h2>P{i:02} {html.escape(str(paper["title"]))}</h2><p>{paper["year"]} · <a href="{html.escape(url,quote=True)}">{html.escape(url)}</a></p><p>{html.escape(paper["abstract"])}</p></section>')
        part_b = 'Expertise tag review\n\n'+introduction+'\n'+ '\n'.join(text_rows)+'\n'+questions+'\nPublication evidence\n\n'+evidence_note+'\n\n'+'\n'.join(appendix)
        (target / "B_generated_tag_review.txt").write_text(part_b, encoding="utf-8")
        body = '<pre>'+html.escape(introduction)+'</pre><table><thead><tr><th>ID</th><th>Generated tag and paper links</th><th>Accuracy and action</th><th>Preferred wording or reason</th></tr></thead><tbody>'+''.join(html_rows)+'</tbody></table><pre>'+html.escape(questions)+'</pre><section class="evidence"><h1>Publication evidence</h1><p>'+html.escape(evidence_note)+'</p>'+''.join(html_appendix)+'</section>'
        (target / "B_generated_tag_review.html").write_text(document("Expertise tag review", body), encoding="utf-8")
        invite = f'''Subject: Request to review your research expertise profile for my FYP

Dear {person["name"]},

I am evaluating Expertise Insight, my FYP on academic expertise profiles.
Could you help me check whether the generated expertise tags reflect your work
and whether you would find the profile useful?

Please first return the attached A_independent_expertise.txt with your own
description of your expertise. I will then send the generated-tag review and
the publication evidence for you to accept, edit or reject the tags.

Thank you for your time.
[Your name]
'''
        (target / "invitation_draft.txt").write_text(invite, encoding="utf-8")
        index.append(f'{pid}: {person["name"]} | {len(tags)} tags | {len(papers)} abstracts | {person["source"]}')
    (out / "START_HERE.txt").write_text('''Staff review package | 2026-11-14

Send each participant only their own folder's files.
First send A_independent_expertise.txt. After receiving it, send
B_generated_tag_review.txt plus its printable HTML version. The TXT files are
editable in any text editor and can also be answered directly by email. The HTML
files are reading/printing copies; they do not collect or save responses.
Do not send this complete package or the raw research run to participants.

Check the recipient and supervisor email addresses before sending. Invitations
have not been sent. Retain originals; store replies separately with dates and
instrument version. Keep names, ORCIDs and responses out of Git.

The prediction set is frozen and uncorrected. Raw runs and stage timings are in
the adjacent run directory. The research protocol is
backend/evaluation/STAFF_REVIEW_PROTOCOL.md in the repository.

'''+ '\n'.join(index)+'\n', encoding="utf-8")
    print(f"Built {len(people)} individual folders in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.run, args.out)
