import { useEffect } from 'react'
import { track } from './tracker'

/** A page passed over on the way to another one was not read. */
export const READ_AFTER_MS = 5000

/** Records a page once it was visible for 5 seconds. `page` is null while nothing is shown. */
export function usePageRead(contentId: string, page: number | null) {
  useEffect(() => {
    if (page === null) return
    let left = READ_AFTER_MS
    let since: number | null = null
    let timer: ReturnType<typeof setTimeout> | undefined

    function go() {
      since = Date.now()
      timer = setTimeout(() => {
        stop()
        track({ type: 'pdf_view', content_id: contentId, value: page as number })
      }, left)
    }
    // Time in a hidden tab does not count; the rest adds up.
    function onVisibility() {
      clearTimeout(timer)
      if (document.visibilityState === 'visible') go()
      else if (since !== null) {
        left -= Date.now() - since
        since = null
      }
    }
    function stop() {
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', onVisibility)
    }

    document.addEventListener('visibilitychange', onVisibility)
    if (document.visibilityState === 'visible') go()
    return stop
  }, [contentId, page])
}
