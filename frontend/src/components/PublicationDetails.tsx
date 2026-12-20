import type { ReactNode } from "react";
import type { Publication } from "../types";

export function openAlexWorkUrl(id: string | null | undefined): string | undefined {
  const workId = id?.match(/^(?:https:\/\/openalex\.org\/(?:works\/)?)?(W\d+)$/i)?.[1];
  return workId ? `https://openalex.org/works/${workId.toUpperCase()}` : undefined;
}

/** Shared publication typography and field layout across staff views. */
export function PublicationDetails({ publication, href, children }: {
  publication: Pick<Publication, "title" | "doi" | "venue" | "publication_year">;
  href?: string;
  children?: ReactNode;
}) {
  const title = publication.title ?? publication.doi;
  return <div className="min-w-0">
    <div className="publication-title break-words text-text-primary">
      {href ? <a href={href} target="_blank" rel="noopener noreferrer" className="hover:underline">{title}</a> : title}
    </div>
    <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-2 text-small">
      <div className="inline-flex gap-2">
        <dt className="font-semibold text-text-secondary">Venue</dt>
        <dd className="text-text-secondary">{publication.venue ?? "Not available"}</dd>
      </div>
      <div className="inline-flex gap-2">
        <dt className="font-semibold text-text-secondary">Year</dt>
        <dd className="text-text-secondary">{publication.publication_year ?? "Not available"}</dd>
      </div>
      {children}
    </dl>
  </div>;
}
