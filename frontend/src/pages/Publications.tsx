import { FieldError } from "./Auth";
/**
 * UC-9 — Review harvested publications and save pasted abstract text.
 */
import { FormEvent, useEffect, useState } from "react";
import { api, extractApiError, extractFieldErrors } from "../api/client";
import { submitSync } from "../api/sync";
import type { Publication } from "../types";
import { Banner } from "./Profile";
import { PublicationTagChips } from "../components/TagEvidence";
import { openAlexWorkUrl, PublicationDetails } from "../components/PublicationDetails";
import { Select } from "../components/Select";

export function PublicationsPage() {
  const [abstractFilter, setAbstractFilter] = useState<"all" | "missing" | "available">("all");
  const [pubs, setPubs] = useState<Publication[]>([]);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [textBusy, setTextBusy] = useState(false);
  const [nlpBusy, setNlpBusy] = useState(false);

  async function load() {
    try {
      const { data } = await api.get<Publication[]>("/profile/publications");
      setPubs([...data].sort((a, b) => Number(b.abstract_missing) - Number(a.abstract_missing)));
    } catch (err) {
      setError(extractApiError(err, "Could not load publications."));
    }
  }

  useEffect(() => {
    void load();
    const refresh = () => { void load(); };
    window.addEventListener("expertise-sync-completed", refresh);
    return () => window.removeEventListener("expertise-sync-completed", refresh);
  }, []);

  useEffect(() => {
    const id = window.location.hash.slice(1);
    if (id.startsWith("publication-")) document.getElementById(id)?.scrollIntoView({ block: "center" });
  }, [pubs]);

  function openDrawer(id: string) {
    setOpenId(id);
    setFieldErrors({});
    setText(pubs.find(p => p.id === id)?.abstract_text ?? "");
    setError(null);
    setInfo(null);
  }

  async function submitText(event: FormEvent) {
    event.preventDefault();
    if (!openId) return;
    if (text.trim().length < 200) {
      setFieldErrors({abstract_text: "Enter at least 200 characters of abstract text."});
      return;
    }
    setFieldErrors({});
    setTextBusy(true);
    setError(null);
    try {
      await api.post(`/profile/publications/${openId}/abstract`, { abstract_text: text });
      setInfo("Abstract saved.");
      setOpenId(null);
      await load();
    } catch (err) {
      await load();
      const fields = extractFieldErrors(err);
      setFieldErrors(Object.keys(fields).length ? fields : {abstract_text: extractApiError(err, "Supplementation failed.")});
    } finally {
      setTextBusy(false);
    }
  }

  async function generateExpertiseTags() {
    setNlpBusy(true);
    setError(null);
    setInfo(null);
    try {
      await submitSync(undefined, true);
    } catch (err) {
      setError(extractApiError(err, "Expertise tag generation could not be queued."));
    } finally {
      setNlpBusy(false);
    }
  }

  const pendingCount = pubs.filter(p => !p.abstract_missing && !p.nlp_processed && p.abstract_text?.trim()).length;
  const visiblePubs = pubs.filter(publication => abstractFilter === "all" || (abstractFilter === "missing" ? publication.abstract_missing : !publication.abstract_missing));

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-heading-1 font-announce text-text-primary">
          Publications &amp; Abstracts
        </h1>
      </header>

      {error && <Banner kind="error">{error}</Banner>}
      {info && <Banner kind="success">{info}</Banner>}

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3 text-small">
          <label htmlFor="abstract-status" className="font-semibold">Abstract Status</label>
          <Select id="abstract-status" label="Abstract Status" value={abstractFilter} onChange={setAbstractFilter}
            options={[{ value: "all", label: "All Publications" }, { value: "missing", label: "Missing Abstract" }, { value: "available", label: "Abstract Available" }]} />
        </div>
        <div className="flex items-center gap-4">
          <span role="status" className="text-small text-text-secondary">{visiblePubs.length} of {pubs.length} publications</span>
          <button type="button" className="btn-primary" onClick={() => void generateExpertiseTags()}
            disabled={nlpBusy || textBusy || pendingCount === 0}>
            {nlpBusy ? "Queuing…" : `Generate Expertise Tags (${pendingCount})`}
          </button>
        </div>
      </div>
      <section className="card overflow-hidden p-0">
        {visiblePubs.length === 0 ? (
          <p className="px-6 py-8 text-center text-body text-text-tertiary">
            {pubs.length ? "No publications match this filter." : "No publications yet."}
          </p>
        ) : (
          <ul className="divide-y divide-border-secondary">
            {visiblePubs.map((p) => (
              <li key={p.id} id={`publication-${p.id}`} className="scroll-mt-6 p-5 sm:p-6">
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0 flex-1">
                    <PublicationDetails publication={p} href={openAlexWorkUrl(p.openalex_id)}>
                      <div className="inline-flex items-center gap-2">
                        <dt className="font-semibold text-text-secondary">Abstract</dt>
                        <dd
                          className={`font-signature ${
                            p.abstract_missing
                              ? "text-status-amber"
                              : "text-status-green"
                          }`}
                        >
                          {p.abstract_missing ? "Missing" : "Available"}
                        </dd>
                      </div>
                    </PublicationDetails>
                  </div>
                  <button
                    type="button"
                    className="btn-primary shrink-0 self-start sm:self-center"
                    disabled={textBusy || nlpBusy}
                    onClick={() => openDrawer(p.id)}
                  >
                    {p.abstract_missing ? "Supplement" : "Edit"}
                  </button>
                </div>
                {p.tags.length > 0 && <PublicationTagChips tags={p.tags} />}
                {p.nlp_processed && p.tags.length === 0 && <p className="mt-2 text-small text-text-tertiary">No expertise tags found.</p>}
              </li>
            ))}
          </ul>
        )}
      </section>

      {openId && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="supplement-title"
          onClick={(e) => {
            if (e.target === e.currentTarget) setOpenId(null);
          }}
        >
          <section className="card w-full max-w-2xl space-y-4 shadow-floating">
            <header className="flex items-start justify-between gap-4">
              <div>
                <h2
                  id="supplement-title"
                  className="text-heading-3 font-announce text-text-primary"
                >
                  {pubs.find(p => p.id === openId)?.abstract_missing ? "Supplement" : "Edit"}
                </h2>
              </div>
              <button
                type="button"
                className="btn-ghost"
                onClick={() => setOpenId(null)}
                aria-label="Close"
              >
                Close
              </button>
            </header>

            <form onSubmit={submitText} className="space-y-3">
              <label
                className="mb-2 block text-small font-signature text-text-secondary"
                htmlFor="abstract"
              >
                Paste abstract text (≥ 200 characters)
              </label>
              <textarea
                id="abstract"
                className="input min-h-[200px]"
                value={text}
                onChange={(e) => setText(e.target.value)}
              /><FieldError id="abstract-error" message={fieldErrors.abstract_text} />
              <div className="flex justify-end">
                <button type="submit" className="btn-primary" disabled={textBusy}>
                  {textBusy ? "Saving\u2026" : "Save abstract"}
                </button>
              </div>
            </form>

          </section>
        </div>
      )}
    </div>
  );
}
