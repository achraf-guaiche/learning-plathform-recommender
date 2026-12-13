import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router'
import { ApiError } from '../api/client'
import { saveConsent, useAccount } from '../auth/account'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { Page } from '../components/Page'

/** What is recorded and why: the same words when asking and on the "Your data" page. */
export function ConsentText() {
  return (
    <>
      <p>
        If you allow it, we record what you search, open, watch and read, and which suggestions you
        see and open. We use it with your ratings and favorites to suggest content that suits you.
        The team may look at it to improve suggestions, without your name or email.
      </p>
      <p>
        If you don't, everything else works the same, and suggestions come from your topics only.
        Your position in videos and your ratings are still saved, for you alone.
      </p>
    </>
  )
}

export function ConsentPage() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const { data: account } = useAccount()
  // Fixed when the page opens: saving must not redirect before leaving.
  const [answered] = useState(account?.consent !== null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  if (answered) return <Navigate to="/your-data" replace />

  async function answer(allow: boolean) {
    setPending(true)
    setError('')
    try {
      await saveConsent(client, allow)
      await navigate('/')
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Something went wrong. Try again.')
      setPending(false)
    }
  }

  return (
    <Page title="May we use your activity?">
      <div className="prose">
        <ConsentText />
        <p>You can change your mind at any time in “Your data”.</p>
      </div>
      {error && <Message kind="error">{error}</Message>}
      {/* Same look on purpose: neither answer is pushed. */}
      <div className="actions">
        <Button variant="secondary" onClick={() => void answer(true)} disabled={pending}>
          Allow
        </Button>
        <Button variant="secondary" onClick={() => void answer(false)} disabled={pending}>
          No thanks
        </Button>
      </div>
    </Page>
  )
}
