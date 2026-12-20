/**
 * UC-7 + UC-12 — Consolidated profile page used by ALL signed-in users.
 *
 * For dual-role accounts the page is intentionally identical in both
 * Staff View and Admin View: the profile reflects the person, not the
 * portal. It always includes:
 *   * Personal information (read-only).
 *   * Academic features (sync, tags, publications, sync jobs) — these
 *     sections render only when the user is an academic staff member or
 *     a dual-role admin who has harvested data.
 */
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { PublicationDetails } from "../components/PublicationDetails";
import { api, extractApiError } from "../api/client";
import { submitSync } from "../api/sync";
import { useAuthStore } from "../store/auth";
import { ROLE_LABELS, PORTFOLIO_LABELS } from "../navigation/identity";
import type {
  Publication,
  StaffProfileDetail,
  SyncJob,
  UserExpertiseTag,
} from "../types";

const SYNC_TRIGGER_LABELS: Record<SyncJob["trigger"], string> = {
  first_login: "First sign-in",
  manual: "Requested by user",
  quarterly: "Scheduled update",
};


export function ProfileOverviewPage() {
  const { user, activeSyncJobId } = useAuthStore();
  const [profile, setProfile] = useState<StaffProfileDetail | null>(null);
  const [jobs, setJobs] = useState<SyncJob[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState<string | null>(null);

  // A user is considered "academic" if they hold the academic-staff role
  // or are flagged as dual-role (FA who also publishes). Pure FAs see
  // personal information here and use the separate Account Settings page
  // for sign-in security.
  const isAcademic =
    user?.role === "academic_staff" || user?.is_dual_role === true;

  // Active sync state is persisted globally by job id, so navigation and
  // refreshes do not interrupt the worker.


  async function loadAll() {
    if (!user) return;
    try {
      const requests: Promise<unknown>[] = [
        api.get<StaffProfileDetail>(`/profile/staff/${user.id}`).then((r) => {
          setProfile(r.data);
        }),
      ];
      if (isAcademic) {
        requests.push(
          api.get<SyncJob[]>(`/sync/jobs`, { params: { user_id: user.id } }).then((r) => setJobs(r.data)),
        );
      }
      await Promise.all(requests);
    } catch (err) {
      setError(extractApiError(err, "Could not load profile."));
    }
  }

  useEffect(() => {
    void loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  useEffect(() => {
    const reload = (event: Event) => {
      const job = (event as CustomEvent<SyncJob>).detail;
      if (job?.status === "no_new_data") {
        setInfo("Publications and expertise are up to date.");
      } else if (job?.status === "succeeded") {
        setInfo(
          `Sync completed: ${job.publications_added} publication(s) and ${job.tags_added} expertise tag(s) added.`,
        );
      }
      void loadAll();
    };
    window.addEventListener("expertise-sync-completed", reload);
    return () => window.removeEventListener("expertise-sync-completed", reload);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  async function triggerSync() {
    if (activeSyncJobId) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const submission = await submitSync();
      setInfo(
        submission.alreadyActive
          ? "Publication and expertise sync is already in progress."
          : "Publication and expertise sync started.",
      );
    } catch (err) {
      setError(extractApiError(err, "Could not start publication sync."));
    } finally {
      setBusy(false);
    }
  }

  const validatedCount = useMemo(
    () => profile?.expertise.filter((e) => e.validated).length ?? 0,
    [profile],
  );
  const lastSuccessfulJob = [...jobs]
    .filter((job) => (job.status === "succeeded" || job.status === "no_new_data") && job.finished_at)
    .sort((a, b) => Date.parse(b.finished_at!) - Date.parse(a.finished_at!))[0];

  if (!user) return null;

  return (
    <div className="space-y-6">
      <header className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-heading-1 font-announce text-text-primary">
            My Profile
          </h1>
        </div>
        {isAcademic && (
          <div className="space-y-2 text-right">
          <button
            type="button"
            className="btn-primary"
            onClick={triggerSync}
            disabled={busy || Boolean(activeSyncJobId) || !user.orcid_id}
          >
            {activeSyncJobId
              ? "Sync in progress…"
              : busy
                ? "Starting synchronization…"
                : "Sync Publications & Expertise"}
          </button>
          {!user.orcid_id && <p className="text-caption text-text-tertiary">ORCID required</p>}
          </div>
        )}
      </header>



      {error && <Banner kind="error">{error}</Banner>}
      {info && <Banner kind="info">{info}</Banner>}

      {/* -------------------------------------------------------------- */}
      {/* Personal information — shown to everyone.                       */}
      {/* -------------------------------------------------------------- */}
      <section className="card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-heading-3 font-announce text-text-primary">
          Personal Information
        </h2>      {isAcademic && <div className="space-y-1 text-right">
          {lastSuccessfulJob?.finished_at && (
            <p className="text-caption text-text-tertiary">
              Last successful sync: <time dateTime={lastSuccessfulJob.finished_at}>{new Date(lastSuccessfulJob.finished_at).toLocaleString()}</time>
              {lastSuccessfulJob.status === "no_new_data" && <span className="mt-1 block">No new publications</span>}
            </p>
          )}
          {jobs[0]?.status === "failed" && <p className="text-caption text-text-secondary">Latest attempt failed</p>}
      </div>}        </div>
        <dl className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <InfoField label="Full name" value={user.full_name} />
          <InfoField label="Email" value={user.email} />
          <InfoField
            label="Phone number"
            value={user.phone_number ?? "Not provided"}
          />
          <InfoField label="Department" value={user.department ?? "—"} />
          <InfoField label="Role" value={user.is_dual_role ? "Academic Staff / Faculty Administrator" : ROLE_LABELS[user.role]} />
          <InfoField
            label="Portfolio"
            value={
              user.portfolios.length === 0
                ? "—"
                : user.portfolios
                    .map( 
                      (p) =>
                        PORTFOLIO_LABELS[p.portfolio_type] ?? p.portfolio_type,
                    )
                    .join(", ")
            }
          />
          <InfoField
            label="ORCID"
            value={user.orcid_id ?? "—"}
          />
        </dl>
      </section>

      {/* -------------------------------------------------------------- */}
      {/* Academic surfaces — UC-7 + UC-12. Only relevant for academic    */}
      {/* staff and dual-role administrators.                             */}
      {/* -------------------------------------------------------------- */}
      {isAcademic && (
        <>
          <section className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <Stat label="Total Expertise Tags" value={profile?.expertise.length ?? 0} />
            <Stat label="Confirmed Tags" value={validatedCount} />
            <Stat label="Publications" value={profile?.publications.length ?? 0} />
          </section>

          <section className="card">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-heading-3 font-announce text-text-primary">
                Expertise Tags
              </h2>
              <Link
                to="/staff/tags"
                className="text-small font-signature text-brand-green hover:text-brand-green-hover"
              >
                Refine tags &gt;
              </Link>
            </div>
            {profile && profile.expertise.length > 0 ? (
              <>
                <ul className="grid grid-cols-1 gap-x-8 md:grid-cols-2">
                  {profile.expertise.slice(0, 8).map((t) => (
                    <TagSummaryRow key={t.id} tag={t} />
                  ))}
                </ul>
                {profile.expertise.length > 8 && (
                  <p className="mt-4 text-small text-text-tertiary">
                    Showing 8 of {profile.expertise.length} expertise areas.
                  </p>
                )}
              </>
            ) : (
              <EmptyState text="Sync publications to generate expertise tags." />
            )}
          </section>

          <section className="card">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-heading-3 font-announce text-text-primary">
                Recent Publications
              </h2>
              <Link
                to="/staff/publications"
                className="text-small font-signature text-brand-green hover:text-brand-green-hover"
              >
                Manage abstracts &gt;
              </Link>
            </div>
            {profile && profile.publications.length > 0 ? (
              <ul className="divide-y divide-border-secondary">
                {profile.publications.slice(0, 5).map((p) => (
                  <PublicationRow key={p.id} publication={p} />
                ))}
              </ul>
            ) : (
              <EmptyState text="Sync publications to get started." />
            )}
          </section>

          <section className="card">
            <h2 className="mb-4 text-heading-3 font-announce text-text-primary">
              Recent Publication &amp; Expertise Syncs
            </h2>
            {jobs.length === 0 ? (
              <EmptyState text="No sync history yet." />
            ) : (
              <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-border-secondary text-small">
                <thead className="text-caption capitalize tracking-wide text-text-quaternary">
                  <tr>
                    <th scope="col" className="px-4 py-3 text-left font-bold">Started By</th>
                    <th scope="col" className="px-4 py-3 text-left font-bold">Status</th>
                    <th scope="col" className="px-4 py-3 text-right font-bold">Publications</th>
                    <th scope="col" className="px-4 py-3 text-right font-bold">Tags</th>
                    <th scope="col" className="px-4 py-3 text-left font-bold">Finished Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-secondary">
                  {jobs.slice(0, 10).map((j) => (
                    <tr key={j.id}>
                      <td className="px-4 py-3 text-text-secondary">
                        {SYNC_TRIGGER_LABELS[j.trigger]}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        <span className={`inline-flex rounded-full px-3 py-1 text-caption font-semibold ${j.status === "failed" ? "bg-red-100 text-red-800" : j.status === "succeeded" ? "bg-green-100 text-green-800" : j.status === "no_new_data" ? "bg-slate-100 text-slate-700" : j.status === "running" ? "bg-blue-100 text-blue-800" : "bg-amber-100 text-amber-800"}`}>{{ queued: "Queued", running: "Updating", succeeded: "New Data Added", no_new_data: "No New Data", failed: "Failed" }[j.status]}</span>
                      </td>
                      <td className="px-4 py-3 text-right text-text-secondary">
                        {j.publications_added}
                      </td>
                      <td className="px-4 py-3 text-right text-text-secondary">
                        {j.tags_added}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-text-tertiary">
                        {j.finished_at
                          ? new Date(j.finished_at).toLocaleString()
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            )}
          </section>
        </>
      )}

    </div>
  );
}

// ---------------------------------------------------------------------------
// Shared subcomponents (reused across staff pages).
// ---------------------------------------------------------------------------

function InfoField({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-caption capitalize tracking-wide text-text-quaternary">
        {label}
      </dt>
      <dd className="mt-1 text-body text-text-primary">{value}</dd>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Shared subcomponents (reused across staff pages).
// ---------------------------------------------------------------------------

export function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="card">
      <div className="text-caption capitalize tracking-wide text-text-quaternary">
        {label}
      </div>
      <div className="mt-2 text-heading-1 font-announce text-text-primary">
        {value}
      </div>
    </div>
  );
}

export function EmptyState({ text }: { text: string }) {
  return <p className="whitespace-pre-line text-small text-text-tertiary">{text.replace(/([.!?])\s+(?=[A-Z])/g, "$1\n")}</p>;
}

export function Banner({
  kind,
  children,
}: {
  kind: "error" | "info" | "success";
  children: React.ReactNode;
}) {
  const tone =
    kind === "error"
      ? "border-border-primary text-text-secondary"
      : kind === "success"
      ? "border-status-green/40 text-status-emerald"
      : "border-brand-green/40 text-brand-green";
  return (
    <div
      role={kind === "error" ? "alert" : "status"}
      className={`rounded-comfy border bg-bg-surface p-3 text-caption ${tone}`}
    >
      {children}
    </div>
  );
}

function TagSummaryRow({ tag }: { tag: UserExpertiseTag }) {
  return (
    <li className="border-b border-border-secondary py-3">
      <div className="text-body font-signature text-text-primary">
        {tag.tag.canonical_label}
      </div>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-small">
        {tag.tag.domain?.trim() && <span className="text-text-secondary">
          <span className="font-semibold">Domain:</span> {tag.tag.domain}
        </span>}
        {tag.validated && (
          <span className="font-signature text-status-green">Confirmed</span>
        )}
      </div>
    </li>
  );
}

function PublicationRow({ publication }: { publication: Publication }) {
  return (
    <li className="py-4">
      <div className="flex items-start justify-between gap-4">
        <PublicationDetails publication={publication} />
        {publication.abstract_missing && (
          <span className="shrink-0 text-small font-signature text-status-amber">
            Abstract missing
          </span>
        )}
      </div>
    </li>
  );
}
