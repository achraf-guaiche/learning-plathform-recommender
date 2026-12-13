import { useInfiniteQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { ApiError, request } from '../api/client'
import type { components } from '../api/schema'
import { deleteAccount, saveConsent, useAccount } from '../auth/account'
import { Button } from '../components/Button'
import { ConfirmButton } from '../components/ConfirmButton'
import { Field } from '../components/Field'
import { Message } from '../components/Message'
import { Page } from '../components/Page'
import { type Errors, FieldErrors, useForm } from '../components/useForm'
import { formatDate, formatDuration, TYPE_LABELS } from '../content/format'
import { forgetSuggestions } from '../content/suggestionCache'
import { forgetWaiting } from '../tracking/tracker'
import { ConsentText } from './ConsentPage'

type HistoryItem = components['schemas']['HistoryItem']
type HistoryPage = components['schemas']['HistoryPage']
type SearchesPage = components['schemas']['SearchesPage']

const PAGE_SIZE = 20

/** Everything stored about an item, in words. */
export function describeActivity(item: HistoryItem): string {
  const { progress, feedback, completion, pages_read: pages, events } = item
  const parts = [
    progress &&
      (progress.finished ? 'Finished' : `Stopped at ${formatDuration(progress.last_position_s)}`),
    // Rounded down: 100% means all of it.
    completion ? `Watched ${Math.max(1, Math.floor(completion * 100))}%` : '',
    pages > 0 && `Read ${pages} ${pages === 1 ? 'page' : 'pages'}`,
    feedback?.rating && `Rated ${feedback.rating} out of 5`,
    feedback?.favorite && 'Favorite',
    feedback?.like === true && 'Liked',
    feedback?.like === false && 'Disliked',
    feedback?.not_interested && 'Not interested',
    events > 0 && `${events} recorded ${events === 1 ? 'action' : 'actions'}`,
  ].filter(Boolean)
  return parts.length > 0 ? parts.join(' · ') : 'Feedback removed'
}

function Consent() {
  const client = useQueryClient()
  const { data: account } = useAccount()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const allowed = account?.consent === true

  async function change() {
    setPending(true)
    setError('')
    try {
      await saveConsent(client, !allowed)
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Something went wrong. Try again.')
    } finally {
      setPending(false)
    }
  }

  return (
    <section aria-labelledby="consent-title" className="panel">
      <h2 id="consent-title">Use of your activity</h2>
      <p role="status">
        <strong>{allowed ? 'Allowed' : 'Not allowed'}</strong>
      </p>
      <ConsentText />
      {allowed && <p>Stopping does not delete your history: you can do that below.</p>}
      <Button variant="secondary" onClick={() => void change()} disabled={pending}>
        {allowed ? 'Stop using my activity' : 'Allow'}
      </Button>
      {error && <Message kind="error">{error}</Message>}
    </section>
  )
}

function Searches() {
  const client = useQueryClient()
  const searches = useInfiniteQuery({
    queryKey: ['history', 'searches'],
    queryFn: ({ pageParam }) =>
      request<SearchesPage>('GET', `/me/history/searches?page=${pageParam}&page_size=${PAGE_SIZE}`),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page * last.page_size < last.total ? last.page + 1 : null),
    retry: false,
  })
  const items = searches.data?.pages.flatMap((page) => page.items) ?? []
  if (searches.isError) {
    return (
      <Message kind="error">
        <p>Your searches could not be loaded.</p>
        <Button variant="secondary" onClick={() => void searches.refetch()}>
          Try again
        </Button>
      </Message>
    )
  }
  if (items.length === 0) return null
  return (
    <section aria-labelledby="searches-title" className="history">
      <h2 id="searches-title">Your searches</h2>
      <ul className="searches">
        {items.map((item) => (
          <li key={item.id}>
            {item.text}{' '}
            <time className="field__hint" dateTime={item.occurred_at}>
              {formatDate(item.occurred_at)}
            </time>
          </li>
        ))}
      </ul>
      <div className="actions">
        {searches.hasNextPage && (
          <Button
            variant="secondary"
            onClick={() => void searches.fetchNextPage()}
            disabled={searches.isFetchingNextPage}
          >
            {searches.isFetchingNextPage ? 'Loading…' : 'Show older searches'}
          </Button>
        )}
        <ConfirmButton
          question="Delete all your searches for good?"
          confirm="Delete searches"
          action={async () => {
            forgetWaiting()
            await request('DELETE', '/me/history/searches')
            await client.invalidateQueries({ queryKey: ['history'] })
          }}
        >
          Delete all searches
        </ConfirmButton>
      </div>
    </section>
  )
}

function History() {
  const client = useQueryClient()
  const title = useRef<HTMLHeadingElement>(null)
  const history = useInfiniteQuery({
    queryKey: ['history', 'items'],
    queryFn: ({ pageParam }) =>
      request<HistoryPage>('GET', `/me/history?page=${pageParam}&page_size=${PAGE_SIZE}`),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page * last.page_size < last.total ? last.page + 1 : null),
    retry: false,
  })
  const items = history.data?.pages.flatMap((page) => page.items) ?? []
  const lists = history.data?.pages[0]?.suggestion_lists ?? 0

  async function forget(path: string) {
    // Not sent yet, so it would come back after the deletion.
    forgetWaiting()
    await request('DELETE', path)
    // Nothing deleted may stay in memory: cards, item pages, resume positions.
    client.removeQueries({ queryKey: ['content'] })
    client.removeQueries({ queryKey: ['catalog'] })
    forgetSuggestions(client)
    await client.invalidateQueries({ queryKey: ['history'] })
    title.current?.focus()
  }

  return (
    <section aria-labelledby="history-title" className="history">
      <h2 id="history-title" ref={title} tabIndex={-1}>
        Your history
      </h2>
      <p>
        What is saved about the items you opened, watched or gave feedback on. Other learners never
        see it.
      </p>
      <p className="field__hint">
        What you delete disappears from this page at once. Suggestions stop using it after the next
        nightly update, and older copies of their calculations are erased within 30 days.
      </p>
      {history.isError && (
        <Message kind="error">
          <p>Your history could not be loaded.</p>
          <Button variant="secondary" onClick={() => void history.refetch()}>
            Try again
          </Button>
        </Message>
      )}
      {history.isPending && (
        <p role="status" className="skeleton">
          Loading your history…
        </p>
      )}
      {history.data && items.length === 0 && lists === 0 && (
        <p className="empty">Nothing is saved.</p>
      )}
      {lists > 0 && (
        <p>
          {lists === 1 ? '1 list' : `${lists} lists`} of suggestions shown to you, and which ones
          you saw, are saved too. Deleting all history deletes them.
        </p>
      )}
      {items.length > 0 && (
        <ul className="history__list">
          {items.map((item) => (
            <li key={item.content_id}>
              <div>
                <p className="history__title">
                  {item.title === null ? (
                    'No longer available'
                  ) : (
                    <Link to={`/contents/${item.content_id}`}>{item.title}</Link>
                  )}
                </p>
                <p className="field__hint">
                  {TYPE_LABELS[item.type]} ·{' '}
                  <time dateTime={item.last_activity_at}>{formatDate(item.last_activity_at)}</time>
                </p>
                <p>{describeActivity(item)}</p>
              </div>
              <ConfirmButton
                label={`Delete ${item.title ?? 'this item'} from your history`}
                question="Delete everything saved about it?"
                confirm="Delete"
                action={() => forget(`/me/history/${item.content_id}`)}
              >
                Delete
              </ConfirmButton>
            </li>
          ))}
        </ul>
      )}
      <div className="actions">
        {history.hasNextPage && (
          <Button
            variant="secondary"
            onClick={() => void history.fetchNextPage()}
            disabled={history.isFetchingNextPage}
          >
            {history.isFetchingNextPage ? 'Loading…' : 'Show older items'}
          </Button>
        )}
        {(items.length > 0 || lists > 0) && (
          <ConfirmButton
            question="Delete all positions, feedback, searches and recorded actions? This cannot be undone."
            confirm="Delete everything"
            action={() => forget('/me/history')}
          >
            Delete all history
          </ConfirmButton>
        )}
      </div>
    </section>
  )
}

function DeleteAccount() {
  const [asking, setAsking] = useState(false)
  const { errors, formError, pending, formProps } = useForm({
    validate: ({ password }): Errors => (password ? {} : { password: 'Enter your password.' }),
    submit: async ({ password = '' }) => {
      try {
        await deleteAccount(password)
      } catch (caught) {
        if (caught instanceof ApiError && caught.status === 403) {
          throw new FieldErrors({ password: 'Wrong password.' })
        }
        throw caught
      }
    },
  })
  return (
    <section aria-labelledby="delete-title" className="panel panel--danger">
      <h2 id="delete-title">Delete your account</h2>
      <p>
        Your account, topics, history and feedback are deleted for good, and every device is logged
        out. This cannot be undone.
      </p>
      {asking ? (
        <form {...formProps}>
          {formError && <Message kind="error">{formError}</Message>}
          <Field
            label="Your password"
            name="password"
            type="password"
            autoComplete="current-password"
            autoFocus
            error={errors.password}
          />
          <div className="actions">
            <Button type="submit" className="button--danger" disabled={pending}>
              {pending ? 'Deleting…' : 'Delete my account for good'}
            </Button>
            <Button variant="quiet" onClick={() => setAsking(false)} disabled={pending}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <Button variant="secondary" onClick={() => setAsking(true)}>
          Delete my account
        </Button>
      )}
    </section>
  )
}

export function YourDataPage() {
  return (
    <Page title="Your data" intro="See what is saved about you, and decide what happens to it.">
      <Consent />
      <History />
      <Searches />
      <DeleteAccount />
    </Page>
  )
}
