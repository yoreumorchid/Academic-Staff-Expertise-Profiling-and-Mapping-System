# Staff review paging follow-up, 2026-11-14

The original six-success/one-failure baseline remains unchanged in
[the original report](staff_review_pilot_20261114.md). A later, separate process
retrieved the failed candidate's full 233-work author record after replacing
cursor paging with supported basic paging (100 per page). The default 1,000-work
cap is unchanged. This follows [OpenAlex paging documentation](https://help.openalex.org/api/paging/).

| Follow-up observation | Value |
|---|---:|
| Retrieved works | 233 |
| Eligible available abstracts | 120 |
| Selected abstracts | 30 |
| Generated tags | 39 |
| Fetch | 7.69 s |
| Extraction | 19.30 s |
| LLM normalization | 178.40 s |
| Participant total | 205.44 s |

The follow-up uses the same configured model alias and temperature but records
its own service hashes and 180-second per-batch research timeout. It is not a
paired performance experiment: API pagination changed, the process restarted,
and provider latency is variable. Do not pool it into the original timing
baseline or claim a speed improvement. No source abstracts or tags came from
the application database.

The private version-2 package has seven complete staff profiles across four
FCSIT departments: 191 selected abstracts and 261 generated tags. P01-P06 packet
files are copied unchanged; only P07 is replaced by the successful follow-up.
The archive includes SHA-256 checksums and instructions to send Part A before
Part B. No participant judgements have been received or invented.

Artifacts (ignored): `evaluation/private/2026-11-14/followup_p07/run/`,
`packets_v2/`, and `FCSIT_staff_review_20261114_v2.zip`.

Verification: `python -m pytest tests/test_openalex_author_paging.py -q`:
8 passed. Cases include exact caps, multi-page traversal, empty results,
optional key forwarding and failure on a later page. Live retrieval establishes
the pilot fix; concurrent database submissions, worker restart recovery and
end-to-end queue timing remain SYNC-01 work.
