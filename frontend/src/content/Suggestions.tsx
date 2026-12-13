import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useId } from 'react'
import { request } from '../api/client'
import type { components } from '../api/schema'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { trackSuggestion } from '../tracking/tracker'
import { useSeen } from '../tracking/useSeen'
import { ContentCard } from './ContentCard'
import { SUGGESTIONS } from './suggestionCache'

type Recommendations = components['schemas']['Recommendations']
type Item = Recommendations['items'][number]

function Suggestion({
  item,
  list,
  position,
  from,
}: {
  item: Item
  list: string | null
  position: number
  from?: string
}) {
  // Without consent the list has no id, and nothing is recorded.
  const report = (type: 'impression' | 'click') => {
    if (list) trackSuggestion(type, item.content_id, list, position)
  }
  const card = useSeen<HTMLLIElement>(list !== null, () => report('impression'))
  return (
    <li ref={card}>
      <ContentCard
        content={item.content}
        from={from}
        reason={item.reason}
        suggestion={list ?? undefined}
        onOpen={() => report('click')}
      />
    </li>
  )
}

export function Suggestions({
  title,
  path,
  from,
  action,
  empty,
}: {
  title: string
  path: string
  from?: string
  action?: ReactNode
  /** Without it, an empty list shows nothing at all. */
  empty?: string
}) {
  const id = useId()
  const list = useQuery({
    queryKey: [SUGGESTIONS, path],
    queryFn: () => request<Recommendations>('GET', path),
    retry: false,
    // Each answer is a new list, recorded as such: not one for each look at another window.
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  })
  if (list.data?.items.length === 0 && !empty) return null
  return (
    <section aria-labelledby={id}>
      <div className="section-head">
        <h2 id={id}>{title}</h2>
        {action}
      </div>
      {list.isPending && (
        <p role="status" className="skeleton">
          Loading suggestions…
        </p>
      )}
      {list.isError && !list.data && (
        <Message kind="error">
          <p>Suggestions could not be loaded.</p>
          <Button variant="secondary" onClick={() => void list.refetch()}>
            Try again
          </Button>
        </Message>
      )}
      {list.data?.items.length === 0 && <p className="empty">{empty}</p>}
      {list.data && list.data.items.length > 0 && (
        <ul className="cards">
          {list.data.items.map((item, index) => (
            <Suggestion
              // A new list is seen again, even when it shows the same contents.
              key={`${list.data.recommendation_id}-${item.content_id}`}
              item={item}
              list={list.data.recommendation_id}
              position={index + 1}
              from={from}
            />
          ))}
        </ul>
      )}
    </section>
  )
}
