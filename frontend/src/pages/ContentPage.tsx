import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { ApiError, request } from '../api/client'
import type { components } from '../api/schema'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { Page } from '../components/Page'
import { ProgressLabel, TypeLabel } from '../content/ContentCard'
import { Feedback } from '../content/Feedback'
import { formatDate, LEVEL_LABELS, languageLabel } from '../content/format'
import { PdfViewer } from '../content/PdfViewer'
import { Suggestions } from '../content/Suggestions'
import { VideoPlayer } from '../content/VideoPlayer'
import { cameFrom, track } from '../tracking/tracker'

type ContentDetail = components['schemas']['ContentDetail']

export function ContentPage() {
  const { id } = useParams()
  const location = useLocation()
  // Back to the same search, when the learner came from the catalog.
  const state = location.state as { from?: string; suggestion?: string } | null
  const from = state?.from ?? ''
  const suggestion = state?.suggestion
  const back = (
    <Link to={`/catalog${from}`} className="back-link">
      ← Catalog
    </Link>
  )
  const content = useQuery({
    queryKey: ['content', id],
    queryFn: () => request<ContentDetail>('GET', `/contents/${id}`),
    retry: false,
  })

  const opened = content.data?.id
  const lastOpened = useRef('')
  useEffect(() => {
    // Once for each visit of the page, also in development, where effects run twice.
    if (!opened || lastOpened.current === opened) return
    lastOpened.current = opened
    cameFrom(opened, suggestion)
    track({ type: 'open', content_id: opened })
  }, [opened, suggestion])

  if (content.isError) {
    const missing = content.error instanceof ApiError && [404, 422].includes(content.error.status)
    return (
      <Page title={missing ? 'Content not found' : 'Content'}>
        {back}
        {missing ? (
          <p>This content does not exist or is no longer available.</p>
        ) : (
          <Message kind="error">
            <p>The content could not be loaded.</p>
            <Button variant="secondary" onClick={() => void content.refetch()}>
              Try again
            </Button>
          </Message>
        )}
      </Page>
    )
  }
  if (!content.data) {
    return (
      <Page title="Content">
        {back}
        <p role="status" className="skeleton">
          Loading…
        </p>
      </Page>
    )
  }

  const item = content.data
  return (
    <Page title={item.title}>
      {back}
      <div className="content-meta">
        <TypeLabel content={item} />
        {item.progress?.finished && <ProgressLabel content={item} />}
        <dl>
          <div>
            <dt>Level</dt>
            <dd>{LEVEL_LABELS[item.level]}</dd>
          </div>
          <div>
            <dt>Language</dt>
            <dd lang={item.language}>{languageLabel(item.language)}</dd>
          </div>
          <div>
            <dt>Category</dt>
            <dd>{item.category.label}</dd>
          </div>
          <div>
            <dt>Published</dt>
            <dd>
              <time dateTime={item.published_at}>{formatDate(item.published_at)}</time>
            </dd>
          </div>
        </dl>
      </div>

      {item.type === 'video' ? (
        <VideoPlayer key={item.id} content={item} />
      ) : (
        <PdfViewer key={item.id} content={item} />
      )}
      <Feedback key={`feedback-${item.id}`} content={item} />

      {item.description && (
        <section lang={item.language}>
          <h2>About</h2>
          <p>{item.description}</p>
        </section>
      )}
      {item.tags.length > 0 && (
        <section>
          <h2>Topics</h2>
          <ul className="tags">
            {item.tags.map((tag) => (
              <li key={tag.id}>
                <Link to={`/catalog?tag=${tag.id}`}>{tag.label}</Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {item.transcript && (
        <details className="transcript" lang={item.language}>
          <summary>Transcript</summary>
          {item.transcript.split(/\n{2,}/).map((paragraph) => (
            <p key={paragraph}>{paragraph}</p>
          ))}
        </details>
      )}
      <Suggestions
        title="Similar content"
        path={`/contents/${item.id}/similar?limit=4`}
        from={from}
      />
    </Page>
  )
}
