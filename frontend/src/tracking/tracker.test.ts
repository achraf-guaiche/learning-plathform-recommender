import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { beforeLeaving, flush, flushNow, SEND_EVERY_MS, startTracking, track } from './tracker'
import { WatchedInterval } from './WatchedInterval'

type Batch = { sent_at: string; events: { id: string; type: string; value?: unknown }[] }

let batches: Batch[]
let keepalive: unknown[]
let status: number
let stop = () => {}

beforeEach(() => {
  vi.useFakeTimers()
  batches = []
  keepalive = []
  status = 200
  vi.stubGlobal('fetch', async (_: string, init: RequestInit) => {
    batches.push(JSON.parse(init.body as string))
    keepalive.push(init.keepalive)
    if (status === 0) throw new TypeError('offline')
    return new Response('{}', { status })
  })
  stop = startTracking('ada')
})

afterEach(() => {
  stop()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const search = (value: string) => track({ type: 'search', value })
const values = (batch?: Batch) => batch?.events.map((event) => event.value)

test('events are sent in groups, each with its own id', async () => {
  search('one')
  search('two')
  expect(batches).toEqual([])
  await vi.advanceTimersByTimeAsync(SEND_EVERY_MS)
  expect(batches).toHaveLength(1)
  expect(values(batches[0])).toEqual(['one', 'two'])
  expect(new Set(batches[0]?.events.map((event) => event.id)).size).toBe(2)
  await vi.advanceTimersByTimeAsync(3 * SEND_EVERY_MS)
  expect(batches).toHaveLength(1) // nothing new, nothing sent
})

test.each([0, 429, 503])('after a failure (%i) the same events are sent again', async (failure) => {
  status = failure
  search('one')
  await vi.advanceTimersByTimeAsync(SEND_EVERY_MS)
  search('two')
  status = 200
  await vi.advanceTimersByTimeAsync(SEND_EVERY_MS)
  expect(values(batches[1])).toEqual(['one', 'two'])
  expect(batches[1]?.events[0]?.id).toBe(batches[0]?.events[0]?.id)
  await vi.advanceTimersByTimeAsync(SEND_EVERY_MS)
  expect(batches).toHaveLength(2)
})

test.each([403, 422])('a refusal (%i) is not repeated', async (refusal) => {
  status = refusal
  search('one')
  await vi.advanceTimersByTimeAsync(3 * SEND_EVERY_MS)
  expect(batches).toHaveLength(1)
})

test('many events go in several batches, and a long failure keeps the latest', async () => {
  for (let i = 0; i < 600; i++) search(String(i))
  await flush()
  expect(batches.map((batch) => batch.events.length)).toEqual(Array(10).fill(50))
  expect(values(batches[0])?.[0]).toBe('100')
})

test('closing the page sends everything, with what is going on', async () => {
  const remove = beforeLeaving(() => search('last'))
  search('one')
  window.dispatchEvent(new Event('pagehide'))
  expect(values(batches[0])).toEqual(['one', 'last'])
  expect(keepalive).toEqual([true])
  remove()
})

test('nothing is recorded or sent once tracking stops', async () => {
  search('before')
  stop()
  search('after')
  await vi.advanceTimersByTimeAsync(3 * SEND_EVERY_MS)
  await flushNow()
  expect(batches).toEqual([])
  expect(sessionStorage.length).toBe(0)
})

test('only what was really watched counts', async () => {
  const watched = new WatchedInterval('v')
  const play = (from: number, to: number) => {
    for (let t = from; t <= to; t += 0.5) {
      watched.advance(t, 60)
      vi.setSystemTime(Date.now() + 500)
    }
  }
  play(0, 12) // longer than one heartbeat
  watched.close() // jump
  play(50, 52)
  watched.cut() // the tab is hidden, the sound goes on
  play(52.5, 53)
  watched.close()
  watched.close()
  await flush()
  expect(values(batches[0])).toEqual([
    [0, 10],
    [10, 12],
    [50, 52],
    [52, 53],
  ])
})

test('a video of unknown length is not measured', async () => {
  const watched = new WatchedInterval('v')
  for (const t of [0, 1, 2]) watched.advance(t, Number.NaN)
  watched.close()
  await flush()
  expect(batches).toEqual([])
})

test('the moment before the length is known counts', async () => {
  const watched = new WatchedInterval('v')
  watched.advance(0, Number.NaN)
  watched.advance(0.7, 60)
  watched.close()
  await flush()
  expect(values(batches[0])).toEqual([[0, 0.7]])
})
