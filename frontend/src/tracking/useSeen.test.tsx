import { cleanup, render } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { SEEN_AFTER_MS, useSeen } from './useSeen'

let show: (ratio: number) => void
let visibility: DocumentVisibilityState
const onSeen = vi.fn()

function Card() {
  return <p ref={useSeen<HTMLParagraphElement>(true, onSeen)} />
}

function tab(state: DocumentVisibilityState) {
  visibility = state
  document.dispatchEvent(new Event('visibilitychange'))
}

beforeEach(() => {
  vi.useFakeTimers()
  onSeen.mockClear()
  visibility = 'visible'
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility)
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: (entries: { intersectionRatio: number }[]) => void) {
        show = (intersectionRatio) => callback([{ intersectionRatio }])
      }
      observe() {}
      disconnect() {}
    },
  )
  render(<Card />)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

test.each([
  [0.4, 0],
  [0.5, 1],
])('with a share of %f on screen, seen %i times', (share, times) => {
  show(share)
  vi.advanceTimersByTime(3 * SEEN_AFTER_MS)
  expect(onSeen).toHaveBeenCalledTimes(times)
})

test('less than a second is not enough', () => {
  show(1)
  vi.advanceTimersByTime(SEEN_AFTER_MS - 1)
  show(0)
  vi.advanceTimersByTime(3 * SEEN_AFTER_MS)
  expect(onSeen).not.toHaveBeenCalled()
})

test('nothing is seen in a hidden tab, until it is shown again', () => {
  tab('hidden')
  show(1)
  vi.advanceTimersByTime(3 * SEEN_AFTER_MS)
  expect(onSeen).not.toHaveBeenCalled()
  tab('visible')
  vi.advanceTimersByTime(SEEN_AFTER_MS)
  expect(onSeen).toHaveBeenCalledTimes(1)
})
