"""Review provenance, consent and denominator regressions (synthetic people only)."""
import json
from types import SimpleNamespace as S

import pytest

from evaluation.scripts.staff_review_v2 import merge_tags, package, read, save, summarize, VERSION


@pytest.mark.parametrize('provider_fails', [False, True])
def test_generation_uses_paper_evidence_and_records_failures(tmp_path, monkeypatch, provider_fails):
    import asyncio
    from app.core import config
    from app.services import harvest, llm, llm_normalize as nlp
    from evaluation.scripts.staff_review_v2 import generate
    settings = S(nlp_llm_concurrency=2)
    monkeypatch.setattr(config, 'get_settings', lambda: settings)
    monkeypatch.setattr(nlp, 'publication_processing_config', lambda settings: dict(model='gemini-3.8-flash', thinking='low', protocol='indexed'))
    monkeypatch.setattr(nlp, 'publication_request_options', lambda: {})

    class Client:
        async def ainvoke(self, prompt, **options):
            if provider_fails:
                raise RuntimeError('Synthetic provider failure')
            return S(content='synthetic raw output', usage_metadata={'input_tokens': 1})

    async def extract(self, papers):
        return [nlp.PublicationNLPInput(publication_id=p.id, abstract=p.abstract.abstract_text, phrases=['Exact']) for p in papers]

    async def normalize(papers, *, client, protocol, request_options):
        assert protocol == 'indexed'
        await client.ainvoke('synthetic prompt')
        return [nlp.PublicationNLPResult(publication_id=p.publication_id, tags=[nlp.EvidenceTag(canonical_label='Test', source_phrases=['Exact'], evidence_excerpt='Exact text')]) for p in papers]

    monkeypatch.setattr(llm, 'get_chat_llm', Client)
    monkeypatch.setattr(harvest.HarvestService, '_extract_publication_candidates', extract)
    monkeypatch.setattr(nlp, 'normalize_publication_batch', normalize)
    frozen = tmp_path / 'frozen.json'
    save(frozen, dict(participants=[dict(id='P01', name='Synthetic', department='Test')], inputs={'P01': dict(selected=[dict(doi='10.0000/test', abstract='Exact text', title='Test', year=2026)], source={'kind': 'synthetic'})}))
    out = tmp_path / 'run'
    asyncio.run(generate(frozen, out))
    result = read(out / 'P01' / 'result.json')
    assert result['status'] == ('failed' if provider_fails else 'succeeded')
    assert result['calls'][0]['prompt'] == 'synthetic prompt'
    if not provider_fails:
        assert result['tags'][0]['evidence'] == [dict(paper=1, excerpt='Exact text')]
    packets = tmp_path / 'packets'
    package(out, packets)
    assert (packets / 'P01' / 'Review.html').exists() is not provider_fails


def make_packets(tmp_path):
    run = tmp_path / 'run'
    (run / 'P01').mkdir(parents=True)
    save(run / 'frozen.json', dict(participants=[dict(id='P01', name='Test Reviewer', department='Test')]))
    save(run / 'run.json', dict(config={'model': 'test'}))
    tags = [dict(id=f'T{i:03}', label=f'Tag <{i}>', evidence=[dict(paper=1, excerpt='Exact text')]) for i in range(1, 15)]
    save(run / 'P01' / 'result.json', dict(status='succeeded', tags=tags, selected=[dict(year=2026, doi='10.0000/test', title='Test', abstract='Exact text')]))
    out = tmp_path / 'packets'
    package(run, out)
    return out


def reply(packets, consent='Yes', **answers):
    entry = read(packets / 'manifest.json')['participants']['P01']
    return dict(instrument=VERSION, participant_id='P01', packet_id=entry['packet_id'], answers=dict(consent=consent, **answers))


def test_evidence_aggregation_counts_distinct_papers_not_duplicate_excerpts():
    papers = [S(id='a'), S(id='b')]
    results = [S(publication_id='a', tags=[S(canonical_label=' Shared ', evidence_excerpt='One'), S(canonical_label='Shared', evidence_excerpt='Two')]),
               S(publication_id='b', tags=[S(canonical_label='shared', evidence_excerpt='Three'), S(canonical_label='Other', evidence_excerpt='Four')])]
    tags = merge_tags(results, papers)
    assert [t['label'] for t in tags] == ['Shared', 'Other']
    assert len(tags[0]['evidence']) == 3


def test_bounded_review_preserves_full_set_and_does_not_preselect_answers(tmp_path):
    packets = make_packets(tmp_path)
    entry = read(packets / 'manifest.json')['participants']['P01']
    assert len(entry['tags']) == 12 and entry['total_tags'] == 14
    page = (packets / 'P01' / 'Review.html').read_text(encoding='utf-8')
    assert 'Tag &lt;14&gt;' in page and 'Tag &lt;1&gt;' in page
    assert '<option value="">Choose</option>' in page and ' selected' not in page
    assert 'Publication evidence</summary>' in page
    assert 'target="_blank" rel="noopener noreferrer" href="https://doi.org/' in page
    assert 'fetch(' not in page
    with pytest.raises(FileExistsError):
        package(tmp_path / 'run', packets)


def test_summary_excludes_unsure_and_blanks_from_action_denominator(tmp_path):
    packets = make_packets(tmp_path)
    replies = tmp_path / 'replies'
    replies.mkdir()
    save(replies / 'P01.json', reply(packets, T001_action='Keep', T002_action='Edit', T002_reason='Too broad', T003_action='Unsure', rating_0='4', rating_1='N/A'))
    out = tmp_path / 'summary'
    summarize(packets, replies, out)
    report = read(out / 'summary.json')
    assert report['pooled_rates']['Keep'] == 0.5
    assert report['pooled_counts']['Unanswered'] == 9
    assert report['ratings'][0]['median'] == 4
    assert report['ratings'][1]['na'] == 1
    assert report['ratings'][2]['unanswered'] == 1
    assert report['reasons'] == {'Too broad': 1}


@pytest.mark.parametrize('consent', ['No', ''])
def test_no_permission_means_no_quality_statistics(tmp_path, consent):
    packets = make_packets(tmp_path)
    replies = tmp_path / 'replies'
    replies.mkdir()
    save(replies / 'P01.json', reply(packets, consent, T001_action='Keep', rating_0='5'))
    out = tmp_path / 'summary'
    summarize(packets, replies, out)
    report = read(out / 'summary.json')
    assert report['staff'] == [] and report['pooled_rates']['Keep'] is None
    assert report['ratings'][0]['valid_n'] == 0


def test_rejects_duplicate_or_wrong_packet_reply(tmp_path):
    packets = make_packets(tmp_path)
    replies = tmp_path / 'replies'
    replies.mkdir()
    answer = reply(packets)
    answer['packet_id'] = 'wrong'
    save(replies / 'P01.json', answer)
    with pytest.raises(ValueError, match='incompatible'):
        summarize(packets, replies, tmp_path / 'summary')
    answer = reply(packets)
    save(replies / 'P01.json', answer)
    save(replies / 'duplicate.json', answer)
    with pytest.raises(ValueError, match='Duplicate'):
        summarize(packets, replies, tmp_path / 'summary')
