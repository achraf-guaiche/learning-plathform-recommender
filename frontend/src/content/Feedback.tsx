import { useMutation, useMutationState, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { ApiError, request } from '../api/client'
import type { components } from '../api/schema'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { track } from '../tracking/tracker'
import { Icon } from './Icon'
import { suggestionsChanged } from './suggestionCache'

type ContentDetail = components['schemas']['ContentDetail']
type Opinion = components['schemas']['FeedbackOut']

const NONE: Opinion = { favorite: false, like: null, rating: null, not_interested: false }
const RATINGS = [1, 2, 3, 4, 5]

/** Ratings are not events in the specification: they are read from the feedback itself. */
function trackChanges(contentId: string, old: Opinion, now: Opinion) {
  const changes = [
    ['favorite', old.favorite, now.favorite],
    ['like', old.like === true, now.like === true],
    ['dislike', old.like === false, now.like === false],
    ['not_interested', old.not_interested, now.not_interested],
  ] as const
  for (const [type, before, value] of changes) {
    if (before !== value) track({ type, content_id: contentId, value })
  }
}

export function Feedback({ content }: { content: ContentDetail }) {
  const client = useQueryClient()
  const firstStar = useRef<HTMLInputElement>(null)
  const [error, setError] = useState('')
  const mutationKey = ['feedback', content.id]
  const save = useMutation({
    mutationKey,
    // One after the other, so that the last choice is also the last one saved.
    scope: { id: mutationKey.join() },
    // Fail at once without a connection, rather than look saved.
    networkMode: 'always',
    mutationFn: (changes: Partial<Opinion>) =>
      request<Opinion>('PUT', `/contents/${content.id}/feedback`, changes),
    onSuccess: async (feedback) => {
      const old = client.getQueryData<ContentDetail>(['content', content.id])?.feedback
      trackChanges(content.id, old ?? NONE, feedback)
      // An answer asked for earlier would bring the old choices back.
      await client.cancelQueries({ queryKey: ['content', content.id] })
      client.setQueryData<ContentDetail>(
        ['content', content.id],
        (old) => old && { ...old, feedback },
      )
      void client.invalidateQueries({ queryKey: ['catalog'] })
      void client.invalidateQueries({ queryKey: ['history'] })
      suggestionsChanged(client)
    },
    onError: (caught) =>
      setError(
        caught instanceof ApiError && caught.status === 404
          ? 'This content is no longer available.'
          : 'Your choice could not be saved. Try again.',
      ),
  })
  // Choices show at once, on top of what is saved. One that fails disappears by itself.
  const pending = useMutationState({
    filters: { mutationKey, status: 'pending' },
    select: (mutation) => mutation.state.variables as Partial<Opinion>,
  })
  const opinion: Opinion = Object.assign({}, NONE, content.feedback, ...pending)

  function choose(changes: Partial<Opinion>) {
    setError('')
    save.mutate(changes)
  }

  const choices: [string, boolean, Partial<Opinion>][] = [
    ['Favorite', opinion.favorite, { favorite: !opinion.favorite }],
    ['Like', opinion.like === true, { like: opinion.like === true ? null : true }],
    ['Dislike', opinion.like === false, { like: opinion.like === false ? null : false }],
    ['Not interested', opinion.not_interested, { not_interested: !opinion.not_interested }],
  ]

  return (
    <section className="feedback">
      <h2>Your feedback</h2>
      <div className="feedback__rating">
        <fieldset className="stars">
          <legend className="visually-hidden">Your rating</legend>
          {RATINGS.map((value) => (
            <label key={value} className="star" data-filled={value <= (opinion.rating ?? 0)}>
              <input
                ref={value === 1 ? firstStar : undefined}
                type="radio"
                name="rating"
                className="visually-hidden"
                checked={opinion.rating === value}
                onChange={() => choose({ rating: value })}
              />
              <Icon name="star" />
              <span className="visually-hidden">{value} out of 5</span>
            </label>
          ))}
        </fieldset>
        {opinion.rating === null ? (
          <span className="field__hint">Not rated</span>
        ) : (
          <>
            <span>{opinion.rating} out of 5</span>
            <Button
              variant="quiet"
              onClick={() => {
                choose({ rating: null })
                // This button disappears: keep the keyboard in the same place.
                firstStar.current?.focus()
              }}
            >
              Remove rating
            </Button>
          </>
        )}
      </div>
      <div className="actions">
        {choices.map(([label, chosen, changes]) => (
          <Button
            key={label}
            variant="secondary"
            className="toggle"
            aria-pressed={chosen}
            onClick={() => choose(changes)}
          >
            {chosen && <Icon name="check" />}
            {label}
          </Button>
        ))}
      </div>
      {error && (
        <Message kind="error">
          <p>{error}</p>
        </Message>
      )}
    </section>
  )
}
