import { useEffect, useRef } from 'react'

/** Passing over something while scrolling is not seeing it. */
export const SEEN_AFTER_MS = 1000
const SHARE = 0.5

/** Calls `onSeen` once at least half of the element stayed on screen for a second. */
export function useSeen<T extends Element>(active: boolean, onSeen: () => void) {
  const element = useRef<T>(null)
  const latest = useRef(onSeen)
  useEffect(() => {
    latest.current = onSeen
  })
  useEffect(() => {
    if (!active || !element.current) return
    let inView = false
    let timer: ReturnType<typeof setTimeout> | undefined

    function update() {
      clearTimeout(timer)
      if (inView && document.visibilityState === 'visible') {
        timer = setTimeout(() => {
          stop()
          latest.current()
        }, SEEN_AFTER_MS)
      }
    }
    const observer = new IntersectionObserver(
      (entries) => {
        // Rounded: half of a card can be measured as 0.4999.
        inView = (entries.at(-1)?.intersectionRatio ?? 0) >= SHARE - 0.01
        update()
      },
      { threshold: SHARE },
    )
    function stop() {
      clearTimeout(timer)
      observer.disconnect()
      document.removeEventListener('visibilitychange', update)
    }

    observer.observe(element.current)
    document.addEventListener('visibilitychange', update)
    return stop
  }, [active])
  return element
}
