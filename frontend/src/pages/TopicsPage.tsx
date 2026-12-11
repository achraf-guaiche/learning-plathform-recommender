import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { ApiError, request } from '../api/client'
import type { components } from '../api/schema'
import { saveInterests, useAccount } from '../auth/account'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { Page } from '../components/Page'

type Topic = components['schemas']['Topic']

export function useTopics() {
  return useQuery({
    queryKey: ['topics'],
    queryFn: () => request<Topic[]>('GET', '/topics'),
    staleTime: Infinity,
    retry: false,
  })
}

export function TopicsPage() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const { data: account } = useAccount()
  const topics = useTopics()
  // Fixed when the page opens: saving must not change the texts before leaving.
  const [firstTime] = useState(!account?.onboarded)
  const [selected, setSelected] = useState(() => new Set(account?.interests))
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)

  function toggle(id: string) {
    const next = new Set(selected)
    if (!next.delete(id)) next.add(id)
    setSelected(next)
    setError('')
  }

  async function save(interests: string[]) {
    setPending(true)
    setError('')
    try {
      await saveInterests(client, interests)
      await navigate('/')
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Something went wrong. Try again.')
      setPending(false)
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (firstTime && selected.size === 0) setError('Choose at least one topic, or skip for now.')
    else void save([...selected])
  }

  return (
    <Page
      title={firstTime ? 'What would you like to learn?' : 'Your topics'}
      intro="Your first suggestions will come from these topics."
    >
      {topics.isError && (
        <Message kind="error">
          <p>The topics could not be loaded.</p>
          <Button variant="secondary" onClick={() => void topics.refetch()}>
            Try again
          </Button>
        </Message>
      )}
      {topics.isPending && (
        <p role="status" className="skeleton">
          Loading topics…
        </p>
      )}
      {topics.data && (
        <form onSubmit={onSubmit}>
          <fieldset className="chips">
            <legend className="visually-hidden">Topics</legend>
            {topics.data.map((topic) => (
              <label key={topic.id} className="chip">
                <input
                  type="checkbox"
                  checked={selected.has(topic.id)}
                  onChange={() => toggle(topic.id)}
                />
                {topic.label}
              </label>
            ))}
          </fieldset>
          {error && <Message kind="error">{error}</Message>}
          <div className="actions">
            <Button type="submit" disabled={pending}>
              {pending ? 'Saving…' : 'Save topics'}
            </Button>
            {firstTime && (
              <Button variant="quiet" onClick={() => void save([])} disabled={pending}>
                Skip for now
              </Button>
            )}
          </div>
        </form>
      )}
    </Page>
  )
}
