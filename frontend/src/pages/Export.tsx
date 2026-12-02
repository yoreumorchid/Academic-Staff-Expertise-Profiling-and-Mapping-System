/**
 * UC-18 — Compose and download a one-page portfolio snapshot.
 *
 * The user chooses any subset of expertise tags, publications and
 * background records; alternatively the `use_defaults` toggle delegates
 * the selection to the backend (top-confidence tags + most-recent items).
 */
import { useEffect, useMemo, useState } from "react";
import { api, extractApiError } from "../api/client";
import { useAuthStore } from "../store/auth";
import { formatBackgroundPeriod } from "../utils/background";
import type {
  AcademicBackground,
  ExportSnapshotRequest,
  Publication,
  StaffProfileDetail,
} from "../types";
import { Banner, EmptyState } from "./Profile";

export function ExportSnapshotPage() {
  const { user } = useAuthStore();
  const [profile, setProfile] = useState<StaffProfileDetail | null>(null);
  const [background, setBackground] = useState<AcademicBackground[]>([]);
  const [selectedTags, setSelectedTags] = useState<Set<string>>(new Set());
  const [selectedPubs, setSelectedPubs] = useState<Set<string>>(new Set());
  const [selectedBg, setSelectedBg] = useState<Set<string>>(new Set());
  const [format, setFormat] = useState<"pdf" | "docx">("pdf");
  const [useDefaults, setUseDefaults] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!user) return;
    (async () => {
      try {
        const [pRes, bRes] = await Promise.all([
          api.get<StaffProfileDetail>(`/profile/staff/${user.id}`),
          api.get<AcademicBackground[]>("/profile/background"),
        ]);
        setProfile(pRes.data);
        setBackground(bRes.data);
      } catch (err) {
        setError(extractApiError(err, "Could not load profile."));
      }
    })();
  }, [user]);

  function toggle(set: Set<string>, id: string, setter: (s: Set<string>) => void) {
    const next = new Set(set);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setter(next);
  }

  const isEmptySelection = useMemo(
    () =>
      !useDefaults &&
      selectedTags.size === 0 &&
      selectedPubs.size === 0 &&
      selectedBg.size === 0,
    [useDefaults, selectedTags, selectedPubs, selectedBg],
  );

  async function generate() {
    if (isEmptySelection) {
      setError(
        "Select at least one data point or enable 'use defaults'.",
      );
      return;
    }
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const payload: ExportSnapshotRequest = {
        include_tag_ids: Array.from(selectedTags),
        include_publication_ids: Array.from(selectedPubs),
        include_background_ids: Array.from(selectedBg),
        format,
        use_defaults: useDefaults,
      };
      const response = await api.post("/export/snapshot", payload, {
        responseType: "blob",
      });
      const blob = new Blob([response.data], {
        type:
          format === "pdf"
            ? "application/pdf"
            : "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `expertise-snapshot.${format}`;
      link.click();
      URL.revokeObjectURL(url);
      setInfo("Snapshot generated and downloaded.");
    } catch (err) {
      setError(extractApiError(err, "Export failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-heading-1 font-announce text-text-primary">
          Export Portfolio Snapshot
        </h1>
      </header>

      {error && <Banner kind="error">{error}</Banner>}
      {info && <Banner kind="success">{info}</Banner>}

      <section className="card flex flex-wrap items-center justify-between gap-4">
        <label className="inline-flex items-center gap-3 text-small font-semibold text-text-secondary">
          <input
            type="checkbox"
            checked={useDefaults}
            onChange={(e) => setUseDefaults(e.target.checked)}
          />
          Use Top Tags And Recent Publications
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-3"><span className="label !mb-0">Format</span>
          <select
            aria-label="Format" className="input !w-32 h-12"
            value={format}
            onChange={(e) => setFormat(e.target.value as "pdf" | "docx")}
          >
            <option value="pdf">PDF</option>
            <option value="docx">DOCX</option>
          </select></label>
          <button
            type="button"
            className="btn-primary h-12"
            onClick={generate}
            disabled={busy || isEmptySelection}
          >
            {busy ? "Generating…" : "Generate & Download"}
          </button>
        </div>
      </section>

      <section className="card">
        <h2 className="text-heading-3 font-announce text-text-primary">
          Expertise Tags
        </h2>
        <p className="mb-3 mt-1 text-small text-text-tertiary">
          Select the expertise areas to include in the snapshot.
        </p>
        {!profile || profile.expertise.length === 0 ? (
          <EmptyState text="No tags available to include." />
        ) : (
          <ul className="divide-y divide-border-secondary border-y border-border-secondary">
            {profile.expertise.map((t) => {
              const active = selectedTags.has(t.tag.id);
              return (
                <li key={t.id}>
                  <label className="flex min-h-12 cursor-pointer items-center gap-3 px-2 py-3 transition-colors hover:bg-bg-surface">
                    <input
                      type="checkbox"
                      className="h-5 w-5 shrink-0 accent-brand-green"
                      checked={active}
                      onChange={() =>
                        toggle(selectedTags, t.tag.id, setSelectedTags)
                      }
                    />
                    <span className="text-body font-signature text-text-primary">
                      {t.tag.canonical_label}
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className="card">
        <h2 className="text-heading-3 font-announce text-text-primary">
          Publications
        </h2>
        <p className="mb-3 mt-1 text-small text-text-tertiary">
          Select the publications to include in the snapshot.
        </p>
        {!profile || profile.publications.length === 0 ? (
          <EmptyState text="No publications available to include." />
        ) : (
          <ul className="divide-y divide-border-secondary border-y border-border-secondary">
            {profile.publications.map((p: Publication) => {
              const active = selectedPubs.has(p.id);
              return (
                <li key={p.id}>
                  <label className="flex min-h-14 cursor-pointer items-start gap-3 px-2 py-3 transition-colors hover:bg-bg-surface">
                    <input
                      type="checkbox"
                      className="mt-0.5 h-5 w-5 shrink-0 accent-brand-green"
                      checked={active}
                      onChange={() =>
                        toggle(selectedPubs, p.id, setSelectedPubs)
                      }
                    />
                    <div className="min-w-0">
                      <div className="text-body font-signature leading-relaxed text-text-primary">
                        {p.title ?? p.doi}
                      </div>
                      <dl className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-small text-text-tertiary">
                        <div className="inline-flex gap-1.5">
                          <dt>Venue</dt>
                          <dd className="text-text-secondary">
                            {p.venue ?? "Not available"}
                          </dd>
                        </div>
                        {p.publication_year && (
                          <div className="inline-flex gap-1.5">
                            <dt>Year</dt>
                            <dd className="text-text-secondary">
                              {p.publication_year}
                            </dd>
                          </div>
                        )}
                      </dl>
                    </div>
                  </label>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className="card">
        <h2 className="mb-3 text-heading-3 font-announce text-text-primary">
          Academic Background
        </h2>
        {background.length === 0 ? (
          <EmptyState text="No background records available." />
        ) : (
          <ul className="divide-y divide-border-secondary">
            {background.map((b) => {
              const active = selectedBg.has(b.id);
              return (
                <li key={b.id} className="flex items-center gap-3 py-2">
                  <input
                    type="checkbox"
                    checked={active}
                    onChange={() => toggle(selectedBg, b.id, setSelectedBg)}
                  />
                  <div>
                    <div className="text-body text-text-primary">{b.title}</div>
                    <div className="text-caption text-text-tertiary">
                      {[b.category, b.organization, formatBackgroundPeriod(b)].filter(Boolean).join(" · ")}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
