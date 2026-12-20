"""File-only combined staff review: generate, package and summarize consented replies.

No application database access or email delivery. Legacy v0.1 tools stay intact.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
from statistics import median
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

VERSION = "staff-review-v0.2"
REASONS = ["Not my expertise", "Too broad", "Too specific", "Duplicate", "Past research", "Other"]
RATINGS = ["Represents my current expertise", "Covers my main research areas", "I would use this profile after corrections"]


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def merge_tags(results, papers):
    """Runtime canonical-label identity; evidence counts are distinct papers."""
    indices = {str(p.id): i for i, p in enumerate(papers, 1)}
    merged = {}
    for result in results:
        for tag in result.tags:
            label = tag.canonical_label.strip()
            row = merged.setdefault(label.lower(), {"label": label, "evidence": []})
            evidence = {"paper": indices[str(result.publication_id)], "excerpt": tag.evidence_excerpt}
            if evidence not in row["evidence"]:
                row["evidence"].append(evidence)
    ordered = sorted(merged.values(), key=lambda t: (-len({e['paper'] for e in t['evidence']}), t['label'].lower()))
    return [dict(t, id=f"T{i:03}") for i, t in enumerate(ordered, 1)]


async def generate(frozen: Path, out: Path):
    from app.core.config import get_settings
    from app.services.harvest import HarvestService
    from app.services import llm_normalize as nlp
    from app.services.llm import get_chat_llm
    from evaluation.scripts.collect_staff_review import NoDatabase
    import importlib.metadata
    from time import perf_counter

    source = read(frozen)
    settings = get_settings()
    config = nlp.publication_processing_config(settings)
    if config["model"] != "gemini-3.8-flash" or config["thinking"] != "low":
        raise ValueError("This approved run requires gemini-3.8-flash / low")
    out.mkdir(parents=True, exist_ok=False)
    save(out / "frozen.json", source)
    metadata = dict(instrument=VERSION, input_sha256=fingerprint(source), config=config,
                    concurrency=settings.nlp_llm_concurrency, started_at=datetime.now(timezone.utc).isoformat(),
                    versions={p: importlib.metadata.version(p) for p in ["torch", "transformers", "langchain-openai"]},
                    code_sha256={p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in
                        [__file__, "app/services/harvest.py", "app/services/llm_normalize.py", "app/services/nlp_pipeline.py"]})
    save(out / "run.json", metadata)
    client = get_chat_llm()
    service = HarvestService(NoDatabase())
    for person in source["participants"]:
        pid = person["id"]
        target = out / pid
        target.mkdir()
        selected = source["inputs"][pid]["selected"]
        result = dict(status="running", selected=selected, source=source["inputs"][pid]["source"], calls=[])
        started = perf_counter()
        try:
            print(pid, "extracting", len(selected), "abstracts", flush=True)
            papers = [SimpleNamespace(id=uuid5(NAMESPACE_URL, pid + ":" + p["doi"]),
                      abstract=SimpleNamespace(abstract_text=p["abstract"])) for p in selected]
            inputs = await service._extract_publication_candidates(papers)
            save(target / "candidates.json", [p.model_dump(mode="json") for p in inputs])

            class Recorder:
                async def ainvoke(self, prompt, **options):
                    call = dict(prompt=prompt, options=options)
                    result["calls"].append(call)
                    try:
                        response = await client.ainvoke(prompt, **options)
                        call.update(content=response.content, usage=getattr(response, "usage_metadata", None))
                        return response
                    except Exception as exc:
                        call["error_type"] = type(exc).__name__
                        raise

            batches = nlp.publication_batches(inputs)
            normalized = []
            for offset in range(0, len(batches), settings.nlp_llm_concurrency):
                wave = await asyncio.gather(*[nlp.normalize_publication_batch(
                    batch, client=Recorder(), protocol=config["protocol"], request_options=nlp.publication_request_options())
                    for batch in batches[offset:offset + settings.nlp_llm_concurrency]], return_exceptions=True)
                failures = [x for x in wave if isinstance(x, BaseException)]
                if failures:
                    raise failures[0]
                normalized.extend(item for group in wave for item in group)
            result["publications"] = [p.model_dump(mode="json") for p in normalized]
            result["tags"] = merge_tags(normalized, papers)
            result["status"] = "succeeded" if result["tags"] else "no_tags"
        except Exception as exc:
            result.update(status="failed", error_type=type(exc).__name__)
        finally:
            result["seconds"] = perf_counter() - started
            save(target / "result.json", result)
            print(pid, result["status"], len(result.get("tags", [])), "tags", flush=True)
    metadata["finished_at"] = datetime.now(timezone.utc).isoformat()
    save(out / "run.json", metadata)


def options(values):
    return '<option value="">Choose</option>' + ''.join(f'<option>{html.escape(str(v))}</option>' for v in values)


def invitation(person, tag_count):
    return f'''To: {person.get("email", "[Recipient email]")}
Subject: Invitation to Review Your Research Expertise Profile for My Final Year Project

Dear {person.get("salutation", person["name"])},

Assalamualaikum and good day!

My name is WANG YINGQI (Matric No. 23050522), and I am a Year 4 student at FSKTM, currently working on my FYP, an Academic Staff Expertise Profiling and Mapping System, under Dr. Asmiza's supervision.

I am writing to respectfully invite you to review a research expertise profile generated from your publication abstracts as part of my FYP.

I would be very grateful for your feedback on whether the extracted research areas reflect your expertise. Your review would help me evaluate my NLP pipeline's extraction quality and identify improvements. Participation is entirely voluntary.

Both parts are included in the same Review.html form: first, enter your own research areas. Then, review the generated expertise tags.

If you are willing to take part, please follow these steps:

1. Download the attached Review.html file and open it in a web browser. No installation or sign-in is required.

2. Indicate whether your feedback may be used anonymously in the FYP evaluation, then enter your main research areas as keywords.

3. Review the {tag_count} displayed tags. For each tag:
   - Choose Keep if it accurately describes your expertise.
   - Choose Edit if you would prefer different wording.
   - Choose Remove if it should not be included.
   - Choose Unsure if you cannot decide.

For Edit or Remove, please select a reason where possible. You may enter preferred wording or comments in the field provided.

4. To see the supporting evidence for a tag, click "> Publication evidence" beneath it. This expands the publication titles and excerpts; clicking a title opens the source publication in a new tab.

5. Complete the three overall rating questions and add any further feedback you wish to share. If you would like to review the remaining generated tags, expand the list at the bottom of the page and mention any inaccuracies in your email reply.

6. Click "Download my answers" before closing the page. This saves a file named {person["id"]}_answers.json.
Please attach that JSON file to your email reply to me (23050522@siswa.um.edu.my).

If you have difficulty using the HTML form, you are welcome to enter your answers in the attached Review.txt file and return it by email instead.

Thank you very, very much for considering this request and for your time. I would sincerely appreciate any feedback you are able to provide.

Kind regards,
WANG YINGQI
23050522
'''


def package(run: Path, out: Path, limit=12):
    from evaluation.scripts.build_staff_review_packets import document
    if limit < 1:
        raise ValueError("Review limit must be positive")
    frozen, meta = read(run / "frozen.json"), read(run / "run.json")
    out.mkdir(parents=True, exist_ok=False)
    manifest = dict(instrument=VERSION, run_sha256=fingerprint(meta), participants={})
    for person in frozen["participants"]:
        pid = person["id"]
        result = read(run / pid / "result.json")
        target = out / pid
        target.mkdir()
        if result["status"] != "succeeded":
            (target / "REVIEW_NOT_READY.txt").write_text(result["status"], encoding="utf-8")
            continue
        tags = result["tags"][:limit]
        packet_id = fingerprint(dict(instrument=VERSION, run=manifest["run_sha256"], pid=pid, tags=tags))
        manifest["participants"][pid] = dict(packet_id=packet_id, tags=tags, total_tags=len(result["tags"]))
        esc = html.escape
        body = f'<p><strong>{esc(person["name"])}</strong><br><em>{esc(person["department"])}</em></p><hr><form id="review">'
        body += '<label>May your feedback be used anonymously in this FYP evaluation? Please select Yes or No. <select name="consent">' + options(["Yes", "No"]) + '</select></label>'
        body += '<p>Your feedback will help evaluate how accurately the NLP pipeline extracts research expertise from publication abstracts and identify areas for improvement.</p>'
        body += '<label>Please write your main research areas as keywords.<textarea name="areas" rows="3"></textarea></label>'
        body += f'<h2>Review {len(tags)} tags</h2><p>Please select one action per tag. For Edit/Remove, please select a reason if possible.</p><p>Please click Publication evidence under each tag to review the publication excerpts from which this expertise area was extracted.</p>'
        body += f'<p>Showing the {len(tags)} tags supported by the most distinct papers out of {len(result["tags"])} generated tags. Ties use alphabetical order.</p>'
        txt = ['A Review of Your Research Expertise', f'{VERSION}\n{pid}\nPacket {packet_id}', person['name'], person['department'],
               'This is the plain-text alternative to Review.html. Please complete only one version. Please write your answers below and email this file to WANG YINGQI (23050522@siswa.um.edu.my).',
               'May your feedback be used anonymously in this FYP evaluation? Please write Yes or No:',
               'Your feedback will help evaluate how accurately the NLP pipeline extracts research expertise from publication abstracts and identify areas for improvement.',
               'Please write your main research areas as keywords:',
               f'Reviewed subset: {len(tags)} / {len(result["tags"])} tags, most distinct supporting papers first; alphabetical ties.',
               'Please write one action per tag: Keep / Edit / Remove / Unsure. For Edit/Remove, please give a reason if possible: ' + ', '.join(REASONS)]
        for tag in tags:
            tid = tag["id"]
            evidence = ''
            for e in tag["evidence"]:
                p = result["selected"][e["paper"] - 1]
                excerpt = esc(e["excerpt"]).replace('•', '<br>')
                evidence += f'<p><a target="_blank" rel="noopener noreferrer" href="https://doi.org/{esc(p["doi"], quote=True)}">{esc(p["title"])}</a> ({esc(str(p["year"]))})<br>“{excerpt}”</p>'
            body += f'<fieldset><legend>{tid}: {esc(tag["label"])}</legend><label>Please select an action <select name="{tid}_action">{options(["Keep", "Edit", "Remove", "Unsure"])}</select></label> <label>Please select a reason, if applicable <select name="{tid}_reason">{options(REASONS)}</select></label><p><label>Please write your preferred wording or a comment, if any <input name="{tid}_comment"></label></p><details><summary><span aria-hidden="true">&gt; </span>Publication evidence</summary>{evidence}</details></fieldset>'
            txt.extend([f'{tid} {tag["label"]}', 'Please write your action:', 'Please write a reason, if applicable:', 'Please write your preferred wording or a comment, if any:'])
        body += '<h2>Overall feedback</h2><p>Please select how much you agree with each statement, or N/A if not applicable.</p><p>1 Strongly disagree<br>2 Disagree<br>3 Neutral<br>4 Agree<br>5 Strongly agree</p>'
        txt.append('Please rate each statement from 1 to 5, or write N/A if not applicable.\n1 Strongly disagree\n2 Disagree\n3 Neutral\n4 Agree\n5 Strongly agree')
        for i, question in enumerate(RATINGS):
            body += f'<p><label>{esc(question)} <select name="rating_{i}">{options([1, 2, 3, 4, 5, "N/A"])}</select></label></p>'
            txt.append(question + ' (1–5 / N/A):')
        for name, label in [("missing", "Please write any main research areas that are missing. You may also include a representative paper."), ("attribution", "Please write any corrections to your details or any wrong or missing publications."), ("improvement", "Please write one improvement you would most like to see.")]:
            body += f'<p><label>{label}<textarea name="{name}" rows="2"></textarea></label></p>'
            txt.append(label + ':')
        body += '<label>Please enter the time you spent (minutes, optional) <input type="number" min="0" name="minutes"></label><p><button type="submit">Download my answers</button></p><p>Thank you for your time and feedback. Please download your answers before closing this page and kindly email the JSON file to WANG YINGQI (<a href="mailto:23050522@siswa.um.edu.my">23050522@siswa.um.edu.my</a>). Your answers are not sent automatically.</p><p role="status" id="status"></p></form>'
        txt.append('Please write the time you spent (minutes, optional):')
        body += '<details><summary><span aria-hidden="true">&gt; </span>If you would like to review the other generated tags, please expand this list and include any tags you feel are inaccurate in your email reply.</summary><ul>' + ''.join(f'<li>{esc(t["label"])}</li>' for t in result['tags']) + '</ul></details>'
        base = dict(instrument=VERSION, participant_id=pid, packet_id=packet_id)
        body += '<script>const base=' + json.dumps(base) + ';document.getElementById("review").addEventListener("submit",e=>{e.preventDefault();const data={...base,submitted_at:new Date().toISOString(),answers:Object.fromEntries(new FormData(e.target))};const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download=base.participant_id+"_answers.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);document.getElementById("status").textContent="Answers downloaded. Please return the file to the researcher.";});</script>'
        page = document('A Review of Your Research Expertise', body).replace('</style>', 'textarea,input{box-sizing:border-box;max-width:100%;font:inherit}textarea{display:block;width:100%}select,button{font:inherit;padding:8px}fieldset{margin:16px 0;border:1px solid #ccd3da}legend{font-weight:bold}input{padding:6px}button{cursor:pointer}label{display:inline-block;max-width:100%}hr{border:0;border-top:1px solid #ccd3da;margin:24px 0}summary{display:block;list-style:none;cursor:pointer}summary::-webkit-details-marker{display:none}summary:focus-visible{outline:2px solid #125b91;outline-offset:4px}ul{list-style:none;padding-left:0}</style>')
        (target / "Review.html").write_text(page, encoding="utf-8")
        (target / "Review.txt").write_text('\n\n'.join(txt), encoding="utf-8")
        (target / "invitation_draft.txt").write_text(invitation(person, len(tags)), encoding="utf-8")
    save(out / "manifest.json", manifest)
    (out / "START_HERE.txt").write_text('Send only each person’s own Review.html (Review.txt is a fallback), never this entire folder. No emails have been sent. Check recipient and supervisor addresses before sending. HTML runs locally; answers are downloaded, not uploaded or saved automatically. Store original replies privately. TXT replies must be transcribed into the matching JSON answer structure and checked against the original. Analyze only permission=Yes. Do not treat blanks as approval. Use the summary command. Pilot wording before wider distribution; version changes separately.\n', encoding="utf-8")


def summarize(packets: Path, replies: Path, out: Path):
    manifest = read(packets / "manifest.json")
    rows, seen, reasons, ratings = [], set(), Counter(), [[] for _ in RATINGS]
    recruitment = Counter(prepared_materials=len(manifest["participants"]))
    for path in sorted(replies.glob("*.json")):
        reply = read(path)
        pid = reply["participant_id"]
        expected = manifest["participants"][pid]
        if pid in seen or reply.get("instrument") != VERSION or reply.get("packet_id") != expected["packet_id"]:
            raise ValueError("Duplicate or incompatible reply: " + pid)
        seen.add(pid)
        a = reply["answers"]
        recruitment["returned"] += 1
        if a.get("consent") != "Yes":
            recruitment["declined" if a.get("consent") == "No" else "permission_missing"] += 1
            continue
        recruitment["consented"] += 1
        counts = Counter()
        for tag in expected["tags"]:
            action = a.get(tag["id"] + "_action", "")
            if action not in ["", "Keep", "Edit", "Remove", "Unsure"]:
                raise ValueError("Invalid action")
            counts[action or "Unanswered"] += 1
            reason = a.get(tag["id"] + "_reason", "")
            if reason and reason not in REASONS:
                raise ValueError("Invalid reason")
            if reason and action in ["Edit", "Remove"]:
                reasons[reason] += 1
        for i in range(len(RATINGS)):
            rating = a.get(f"rating_{i}", "")
            if rating not in ["", "N/A", "1", "2", "3", "4", "5"]:
                raise ValueError("Invalid rating")
            ratings[i].append(rating)
        denominator = sum(counts[k] for k in ["Keep", "Edit", "Remove"])
        rows.append(dict(id=pid, total=len(expected['tags']), counts=dict(counts), valid_actions=denominator,
                         rates={k: counts[k] / denominator if denominator else None for k in ["Keep", "Edit", "Remove"]}))
    pooled = Counter()
    for row in rows:
        pooled.update(row["counts"])
    valid = sum(pooled[k] for k in ["Keep", "Edit", "Remove"])
    report = dict(instrument=VERSION, recruitment=dict(recruitment), staff=rows, pooled_counts=dict(pooled),
                  pooled_valid_actions=valid, pooled_rates={k: pooled[k] / valid if valid else None for k in ["Keep", "Edit", "Remove"]},
                  reasons=dict(reasons), ratings=[])
    for label, values in zip(RATINGS, ratings):
        numeric = [int(v) for v in values if v in ["1", "2", "3", "4", "5"]]
        report['ratings'].append(dict(item=label, counts=dict(Counter(values)), valid_n=len(numeric),
                                      na=values.count('N/A'), unanswered=values.count(''), median=median(numeric) if numeric else None))
    out.mkdir(parents=True, exist_ok=False)
    save(out / "summary.json", report)
    lines = ['# Staff review results', '', 'Rates concern only the fixed reviewed subset, not all profile tags or algorithm accuracy.', '',
             f'Prepared: {len(manifest["participants"])}; returned: {len(seen)}; consented: {len(rows)}.', '',
             '| Staff | Keep | Edit | Remove | Unsure | Unanswered | Keep rate |', '|---|---:|---:|---:|---:|---:|---:|']
    for row in rows:
        rate = row['rates']['Keep']
        lines.append('| ' + row['id'] + ' | ' + ' | '.join(str(row['counts'].get(k, 0)) for k in ['Keep','Edit','Remove','Unsure','Unanswered']) + ' | ' + (f'{rate:.1%}' if rate is not None else 'N/A') + ' |')
    for item in report['ratings']:
        lines.extend(['', f'{item["item"]}: median {item["median"] if item["median"] is not None else "N/A"}; valid n={item["valid_n"]}; N/A={item["na"]}; unanswered={item["unanswered"]}.'])
    lines.extend(['', 'Reason counts: ' + json.dumps(dict(reasons)), '', 'Investigate source papers → candidates → paper labels → profile aggregation before attributing a cause. Qualitative replies stay private; redact examples manually before publication. No responses means unmeasured, not 0% acceptance.'])
    (out / 'summary.md').write_text('\n'.join(lines), encoding='utf-8')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--frozen", type=Path, required=True)
    gen.add_argument("--out", type=Path, required=True)
    gen.add_argument("--live", action="store_true")
    pack = sub.add_parser("package")
    pack.add_argument("--run", type=Path, required=True)
    pack.add_argument("--out", type=Path, required=True)
    pack.add_argument("--limit", type=int, default=12)
    summary = sub.add_parser("summarize")
    summary.add_argument("--packets", type=Path, required=True)
    summary.add_argument("--replies", type=Path, required=True)
    summary.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "generate":
        if not args.live:
            parser.error("Pass --live to authorize provider calls")
        asyncio.run(generate(args.frozen, args.out))
    elif args.command == "package":
        package(args.run, args.out, args.limit)
    else:
        summarize(args.packets, args.replies, args.out)
