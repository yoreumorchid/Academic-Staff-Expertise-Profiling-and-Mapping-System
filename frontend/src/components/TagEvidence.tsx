import type { PublicationTag, TagPublication } from "../types";

export function PublicationTagChips({ tags }: { tags: PublicationTag[] }) {
  const chip = (item: PublicationTag) => {
    const label = `${item.tag.canonical_label}${item.is_current ? "" : " · Awaiting update"}${item.in_profile ? "" : " · Excluded from profile"}`;
    return item.in_profile ? (
      <a key={item.tag.id} href={`/staff/tags#tag-${item.tag.id}`}
        className="pill border-brand-green/40 text-text-secondary hover:underline">{label}</a>
    ) : <span key={item.tag.id} className="pill text-text-tertiary">{label}</span>;
  };
  return <div className="mt-3 flex flex-wrap items-center gap-2" aria-label="Publication expertise tags">
    {tags.slice(0, 4).map(chip)}
    {tags.length > 4 && <details className="text-small">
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
      {sources.map(paper => <li key={paper.id} className="rounded-lg border border-border-secondary p-3">
        <a href={`/staff/publications#publication-${paper.id}`} className="font-semibold text-text-primary hover:underline">
          {paper.title ?? paper.doi}{paper.publication_year ? ` (${paper.publication_year})` : ""}
        </a>
        {!paper.is_current && <span className="ml-2 text-caption text-status-amber">Awaiting AI update</span>}
        <div className="mt-2 flex flex-wrap gap-2" aria-label="Source phrases">
          {paper.source_phrases.map(phrase => <span key={phrase} className="pill text-text-secondary">{phrase}</span>)}
        </div>
        {paper.excerpts.map(excerpt => <blockquote key={excerpt}
          className="mt-2 border-l-2 border-brand-green/40 pl-3 text-text-secondary whitespace-pre-wrap">{excerpt}</blockquote>)}
      </li>)}
    </ul>
  </details>;
}
