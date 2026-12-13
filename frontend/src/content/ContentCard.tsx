import { Link } from 'react-router'
import type { components } from '../api/schema'
import { formatDuration, LEVEL_LABELS, languageLabel, TYPE_LABELS } from './format'
import { Icon } from './Icon'
import { resumePosition } from './progress'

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

/** In words, for the learner only: "Finished", or where they stopped. */
export function ProgressLabel({
  content,
}: {
  content: Pick<ContentSummary, 'progress' | 'duration_s'>
}) {
  const position = resumePosition(content.progress)
  if (content.progress?.finished) return <p className="progress progress--finished">Finished</p>
  if (position === 0) return null
  return (
    <p className="progress">
      Stopped at {formatDuration(position)}
      {content.duration_s !== null && ` of ${formatDuration(content.duration_s)}`}
    </p>
  )
}

export function ContentCard({
  content,
  from,
  reason,
  suggestion,
  onOpen,
}: {
  content: ContentSummary
  from?: string
  /** Why it is suggested. */
  reason?: string
  /** The list it was suggested in. */
  suggestion?: string
  onOpen?: () => void
}) {
  return (
    <article className="content-card">
      <TypeLabel content={content} />
      <h2 className="content-card__title">
        {/* The link covers the whole card (see .content-card__title a::after). */}
        <Link to={`/contents/${content.id}`} state={{ from, suggestion }} onClick={onOpen}>
          {content.title}
        </Link>
      </h2>
      <p className="content-card__meta">
        {LEVEL_LABELS[content.level]} · {languageLabel(content.language)} · {content.category.label}
      </p>
      {reason && <p className="content-card__reason">{reason}</p>}
      {content.feedback?.favorite && (
        <p className="favorite">
          <Icon name="heart" />
          Favorite
        </p>
      )}
      <ProgressLabel content={content} />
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
