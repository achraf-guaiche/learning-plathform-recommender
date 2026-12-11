import type { ReactNode } from 'react'

const LABELS = { error: 'Error', success: 'Done' }

/** The label means that color is never the only sign. */
export function Message({ kind, children }: { kind: keyof typeof LABELS; children: ReactNode }) {
  return (
    <div className={`message message--${kind}`} role={kind === 'error' ? 'alert' : 'status'}>
      <strong>{LABELS[kind]}</strong>
      <div>{children}</div>
    </div>
  )
}
