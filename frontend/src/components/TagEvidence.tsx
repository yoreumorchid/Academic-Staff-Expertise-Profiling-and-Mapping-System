import type { PublicationTag, TagPublication } from "../types";
import { openAlexWorkUrl, PublicationDetails } from "./PublicationDetails";

export function PublicationTagChips({ tags }: { tags: PublicationTag[] }) {
  const chip = (item: PublicationTag) => {
    const label = <><span className="capitalize">{item.tag.canonical_label}</span>
      {item.in_profile ? "" : " · Excluded from profile"}</>;
    return item.in_profile ? (
      <a key={item.tag.id} href={`/staff/tags#tag-${item.tag.id}`}
        className="inline-flex rounded-full border border-brand-green/40 px-2.5 py-0.5 text-sm text-text-secondary hover:underline">{label}</a>
    ) : <span key={item.tag.id} className="inline-flex rounded-full border border-border-primary px-2.5 py-0.5 text-sm text-text-secondary">{label}</span>;
  };
  return <div className="mt-4 flex flex-wrap items-center gap-2" aria-label="Publication expertise tags">
    <span className="mr-1 text-sm font-semibold text-text-secondary">Expertise tags</span>
    {tags.slice(0, 4).map(chip)}
    {tags.length > 4 && <details className="text-sm">
      <summary className="cursor-pointer text-text-secondary">{tags.length - 4} more tags</summary>
      <div className="mt-2 flex flex-wrap gap-2">{tags.slice(4).map(chip)}</div>
    </details>}
  </div>;
}

export function TagPublicationSources({ sources }: { sources: TagPublication[] }) {
  if (!sources.length) return null;
  return <details className="mt-2 text-small">
    <summary className="w-fit cursor-pointer font-semibold text-brand-green">
      Source publications ({sources.length})
    </summary>
    <ul className="mt-3 space-y-3">
      {sources.map(paper => {
        return <li key={paper.id} className="rounded-lg border border-border-secondary p-3">
          <PublicationDetails publication={paper} href={openAlexWorkUrl(paper.openalex_id)} />
          {paper.source_phrases.length > 0 && <div className="mt-3 flex flex-wrap items-center gap-2" aria-label="Source phrases">
            <span className="text-small font-semibold text-text-secondary">Supporting keywords (SciBERT):</span>
            {paper.source_phrases.map(phrase => <span key={phrase} className="pill text-text-secondary capitalize">{phrase}</span>)}
          </div>}
          {paper.excerpts.length > 0 && <div className="mt-3">
            <p className="text-small font-semibold text-text-secondary">Supporting abstract excerpts:</p>
            {paper.excerpts.map(excerpt => <blockquote key={excerpt}
              className="mt-2 border-l-2 border-brand-green/40 pl-3 text-text-secondary whitespace-pre-wrap">{excerpt}</blockquote>)}
          </div>}
        </li>;
      })}
    </ul>
  </details>;
}
