import { cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { track } from './tracker'
import { usePageRead } from './usePageRead'

vi.mock('./tracker', () => ({ track: vi.fn() }))

let visibility: DocumentVisibilityState

function show(state: DocumentVisibilityState) {
  visibility = state
  document.dispatchEvent(new Event('visibilitychange'))
}
const read = () => vi.mocked(track).mock.calls.map(([event]) => 'value' in event && event.value)
const open = (page: number | null) =>
  renderHook(({ page }) => usePageRead('d', page), { initialProps: { page } })

beforeEach(() => {
  vi.useFakeTimers()
  vi.mocked(track).mockClear()
  visibility = 'visible'
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility)
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

test('a page counts after 5 seconds, once, and not before', () => {
  const { rerender } = open(1)
  vi.advanceTimersByTime(4999)
  expect(read()).toEqual([])
  vi.advanceTimersByTime(1)
  expect(read()).toEqual([1])
  show('hidden')
  show('visible')
  vi.advanceTimersByTime(20_000)
  expect(read()).toEqual([1])
  rerender({ page: 2 })
  vi.advanceTimersByTime(3000) // passed over
  rerender({ page: 3 })
  vi.advanceTimersByTime(5000)
  expect(read()).toEqual([1, 3])
})

test('time in a hidden tab does not count', () => {
  open(1)
  vi.advanceTimersByTime(3000)
  show('hidden')
  vi.advanceTimersByTime(60_000)
  show('visible')
  vi.advanceTimersByTime(1999)
  expect(read()).toEqual([])
  vi.advanceTimersByTime(1)
  expect(read()).toEqual([1])
})

test('a page opened in a hidden tab waits to be seen', () => {
  visibility = 'hidden'
  open(1)
  vi.advanceTimersByTime(60_000)
  show('visible')
  vi.advanceTimersByTime(4999)
  expect(read()).toEqual([])
  vi.advanceTimersByTime(1)
  expect(read()).toEqual([1])
})

test('nothing counts while no page is shown, or after leaving', () => {
  open(null)
  const { unmount } = open(1)
  unmount()
  vi.advanceTimersByTime(60_000)
  expect(read()).toEqual([])
})
