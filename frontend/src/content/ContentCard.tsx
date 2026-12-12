import { Link } from 'react-router'
import type { components } from '../api/schema'
import { formatDuration, LEVEL_LABELS, languageLabel, TYPE_LABELS } from './format'

type ContentSummary = components['schemas']['ContentSummary']

/** The type is written out: color and shape only support it. */
export function TypeLabel({ content }: { content: Pick<ContentSummary, 'type' | 'duration_s'> }) {
  return (
    <span className={`type type--${content.type}`}>
      <span aria-hidden="true" className="type__mark" />
      {TYPE_LABELS[content.type]}
      {content.type === 'video' && content.duration_s !== null && (
        <>
          {' · '}
          <time dateTime={`PT${content.duration_s}S`}>{formatDuration(content.duration_s)}</time>
        </>
      )}
    </span>
  )
}

export function ContentCard({ content, from }: { content: ContentSummary; from?: string }) {
  return (
    <article className="content-card">
      <TypeLabel content={content} />
      <h2 className="content-card__title">
        {/* The link covers the whole card (see .content-card__title a::after). */}
        <Link to={`/contents/${content.id}`} state={{ from }}>
          {content.title}
        </Link>
      </h2>
      <p className="content-card__meta">
        {LEVEL_LABELS[content.level]} · {languageLabel(content.language)} · {content.category.label}
      </p>
      {content.tags.length > 0 && (
        <ul className="tags tags--small" aria-label="Topics">
          {content.tags.map((tag) => (
            <li key={tag.id}>{tag.label}</li>
          ))}
        </ul>
      )}
    </article>
  )
}
