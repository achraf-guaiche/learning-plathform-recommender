import { type ReactNode, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { Button } from './Button'
import { Message } from './Message'

type Props = {
  children: ReactNode
  /** For screen readers, when several buttons have the same text. */
  label?: string
  question: string
  confirm: string
  action: () => Promise<void>
}

/** Asks before doing something that cannot be undone. */
export function ConfirmButton({ children, label, question, confirm, action }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [asking, setAsking] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  function ask(next: boolean) {
    setAsking(next)
    setError('')
    // The button just used disappears: keep the keyboard here.
    box.current?.focus()
  }

  async function run() {
    setPending(true)
    setError('')
    try {
      await action()
      setAsking(false)
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Something went wrong. Try again.')
    } finally {
      setPending(false)
    }
  }

  return (
    <div ref={box} tabIndex={-1} className="confirm">
      {asking ? (
        <>
          <p role="status">{question}</p>
          <div className="actions">
            <Button className="button--danger" onClick={() => void run()} disabled={pending}>
              {pending ? 'Deleting…' : confirm}
            </Button>
            <Button variant="quiet" onClick={() => ask(false)} disabled={pending}>
              Cancel
            </Button>
          </div>
        </>
      ) : (
        <Button variant="secondary" aria-label={label} onClick={() => ask(true)}>
          {children}
        </Button>
      )}
      {error && <Message kind="error">{error}</Message>}
    </div>
  )
}
