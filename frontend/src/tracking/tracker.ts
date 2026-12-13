/**
 * Records what the learner does, only with their consent, and sends it in groups.
 *
 * Events wait in memory, never on the device: they can contain search text. Each one has an id
 * made here, so sending it again after a doubtful failure does not count it twice.
 */
import { ApiError, request } from '../api/client'
import type { components } from '../api/schema'

type Schemas = components['schemas']
type Sent = Schemas['EventBatch']['events'][number]
type Added = 'id' | 'session_id' | 'occurred_at' | 'recommendation_id'
export type TrackedEvent =
  | Omit<Schemas['OpenEvent'], Added>
  | Omit<Schemas['PlayerEvent'], Added>
  | Omit<Schemas['HeartbeatEvent'], Added>
  | Omit<Schemas['PdfViewEvent'], Added>
  | Omit<Schemas['FeedbackEvent'], Added>
  | Omit<Schemas['SearchEvent'], Added>
  | Omit<Schemas['SuggestionEvent'], Exclude<Added, 'recommendation_id'>>

export const SEND_EVERY_MS = 10_000
const MAX_BATCH = 50
/** During a long failure the oldest events are dropped first. */
const MAX_WAITING = 500
const VISIT_KEY = 'visit'

let account: string | null = null
let waiting: Sent[] = []
let sending = false
const sources = new Set<() => void>()
/** The list that led to a content, for everything done there afterwards. */
const followed = new Map<string, string>()
/** Suggestions already reported: each counts once for each list. */
const reported = new Set<string>()

function visit(): string {
  let id = sessionStorage.getItem(VISIT_KEY)
  if (!id) {
    id = crypto.randomUUID()
    sessionStorage.setItem(VISIT_KEY, id)
  }
  return id
}

/** Forget what was not sent yet, such as when the history is deleted. */
export function forgetWaiting() {
  waiting = []
  followed.clear()
}

/** Call at each visit of a content: without a list, what led there before no longer counts. */
export function cameFrom(contentId: string, recommendationId?: string) {
  if (recommendationId) followed.set(contentId, recommendationId)
  else followed.delete(contentId)
}

export function trackSuggestion(
  type: 'impression' | 'click',
  contentId: string,
  recommendationId: string,
  position: number,
) {
  const key = `${type} ${recommendationId} ${contentId}`
  if (!account || reported.has(key)) return
  reported.add(key)
  track({ type, content_id: contentId, recommendation_id: recommendationId, value: position })
}

export function track(event: TrackedEvent) {
  if (!account) return
  const recommendationId = event.content_id && followed.get(event.content_id)
  waiting.push({
    ...(recommendationId && { recommendation_id: recommendationId }),
    ...event,
    id: crypto.randomUUID(),
    session_id: visit(),
    occurred_at: new Date().toISOString(),
  } as Sent)
  waiting = waiting.slice(-MAX_WAITING)
}

/** `add` is called before the last sending, to track what is still going on. */
export function beforeLeaving(add: () => void) {
  sources.add(add)
  return () => {
    sources.delete(add)
  }
}

async function sendBatch(batch: Sent[], keepalive: boolean) {
  const owner = account
  const ids = new Set(batch.map((event) => event.id))
  try {
    await request(
      'POST',
      '/events/batch',
      { sent_at: new Date().toISOString(), events: batch },
      { keepalive },
    )
  } catch (error) {
    // Kept for the next time: no connection, server in trouble, or too many at once.
    // Any other refusal would be repeated for ever.
    const status = error instanceof ApiError ? error.status : 0
    if (status === 0 || status === 429 || status >= 500) return false
    if (owner === account && (status === 401 || status === 403)) forgetWaiting()
  }
  waiting = waiting.filter((event) => !ids.has(event.id))
  return true
}

export async function flush() {
  if (sending) return
  sending = true
  try {
    while (account && waiting.length > 0) {
      if (!(await sendBatch(waiting.slice(0, MAX_BATCH), false))) break
    }
  } finally {
    sending = false
  }
}

/** The page may not come back: send everything now, even what is already on its way. */
export function flushNow() {
  for (const add of sources) add()
  // Browsers limit what a closed page can send to 64 kB: the latest events fit.
  const last = waiting.slice(-2 * MAX_BATCH)
  const batches = [last.slice(0, MAX_BATCH), last.slice(MAX_BATCH)].filter((b) => b.length > 0)
  return Promise.all(batches.map((batch) => sendBatch(batch, true)))
}

/** Starts for an account that allows it. Returns how to stop. */
export function startTracking(accountId: string) {
  account = accountId
  const timer = setInterval(() => void flush(), SEND_EVERY_MS)
  const onHide = () => {
    if (document.visibilityState === 'hidden') void flushNow()
  }
  const onLeave = () => void flushNow()
  document.addEventListener('visibilitychange', onHide)
  window.addEventListener('pagehide', onLeave)
  return () => {
    clearInterval(timer)
    document.removeEventListener('visibilitychange', onHide)
    window.removeEventListener('pagehide', onLeave)
    // Nothing may be sent for the next account, or after a refusal.
    account = null
    forgetWaiting()
    reported.clear()
    sessionStorage.removeItem(VISIT_KEY)
  }
}
