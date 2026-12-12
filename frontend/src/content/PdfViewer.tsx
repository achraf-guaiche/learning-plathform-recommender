import { type FormEvent, useEffect, useRef, useState } from 'react'
import { ApiError, request } from '../api/client'
import type { components } from '../api/schema'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { usePageRead } from '../tracking/usePageRead'
import type { PdfDocument, Problem } from './pdf'

type ContentDetail = components['schemas']['ContentDetail']
type FileLink = components['schemas']['FileLink']

/** 1 fits the width of the page. */
const ZOOMS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3]
/** A link that fails again this soon is a real problem, not an expired link. */
const RETRY_AFTER_MS = 30_000

const PROBLEMS: Record<Problem, string> = {
  damaged: 'This document is damaged and cannot be shown.',
  protected: 'This document is protected by a password and cannot be shown.',
  missing: 'This document is no longer available.',
  unreachable: 'The document could not be loaded.',
}

export function PdfViewer({ content }: { content: ContentDetail }) {
  const viewer = useRef<HTMLElement>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const host = useRef<HTMLDivElement>(null)
  const [attempt, setAttempt] = useState(0)
  const [pdf, setPdf] = useState<PdfDocument | null>(null)
  const [problem, setProblem] = useState<Problem | null>(null)
  const [page, setPage] = useState(1)
  // What is typed in the page field, until it is confirmed.
  const [typed, setTyped] = useState('1')
  const [zoom, setZoom] = useState(1)
  const [width, setWidth] = useState(0)
  const [drawn, setDrawn] = useState(0)
  const [pageFailed, setPageFailed] = useState(false)
  const lastReopen = useRef(Number.NEGATIVE_INFINITY)

  // biome-ignore lint/correctness/useExhaustiveDependencies: a new attempt opens the file again
  useEffect(() => {
    let closed = false
    let close = () => {}
    setProblem(null)
    async function open() {
      let problemOf: (error: unknown) => Problem = () => 'unreachable'
      try {
        // Together: PDF.js is large, and the link takes a moment.
        const [tools, link] = await Promise.all([
          import('./pdf'),
          request<FileLink>('GET', `/contents/${content.id}/stream`),
        ])
        if (closed) return
        problemOf = tools.problemOf
        const task = tools.openPdf(link.url)
        close = () => void task.destroy()
        const opened = await task.promise
        if (closed) return
        if (opened.numPages < 1) return setProblem('damaged')
        setPageFailed(false)
        setPdf(opened)
      } catch (error) {
        if (closed) return
        const gone = error instanceof ApiError && error.status === 404
        setProblem(gone ? 'missing' : problemOf(error))
      }
    }
    void open()
    return () => {
      closed = true
      close()
      setPdf(null)
    }
  }, [content.id, attempt])

  useEffect(() => {
    const element = scroller.current
    if (!element) return
    const observer = new ResizeObserver(() => setWidth(element.clientWidth))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!pdf || !host.current || width === 0) return
    const target = host.current
    const controller = new AbortController()
    async function draw(document: PdfDocument) {
      try {
        const { drawPage } = await import('./pdf')
        if (controller.signal.aborted) return
        await drawPage(document, page, target, width * zoom, controller.signal)
        setDrawn(page)
        setPageFailed(false)
      } catch {
        if (controller.signal.aborted) return
        // Large files load in parts: the link may have expired since. Open it again, once.
        const now = Date.now()
        if (now - lastReopen.current > RETRY_AFTER_MS) {
          lastReopen.current = now
          setAttempt((n) => n + 1)
          return
        }
        target.replaceChildren()
        setPageFailed(true)
      }
    }
    void draw(pdf)
    return () => controller.abort()
  }, [pdf, page, zoom, width])

  usePageRead(content.id, pdf && drawn === page && !pageFailed ? page : null)

  const pages = pdf?.numPages ?? 0

  function goTo(number: number) {
    const next = Math.min(Math.max(number, 1), pages)
    setTyped(String(next))
    if (next === page) return
    setPage(next)
    // From the bottom of a page to the top of the next one.
    const element = viewer.current
    if (element && element.getBoundingClientRect().top < 0) element.scrollIntoView()
  }

  function goToTyped(event: FormEvent) {
    event.preventDefault()
    const number = Number.parseInt(typed, 10)
    goTo(Number.isNaN(number) ? page : number)
  }

  function retry() {
    lastReopen.current = Number.NEGATIVE_INFINITY
    setPageFailed(false)
    setAttempt((n) => n + 1)
  }

  const step = ZOOMS.indexOf(zoom)
  const changeZoom = (by: number) => setZoom(ZOOMS[step + by] ?? zoom)
  const failure = problem
    ? PROBLEMS[problem]
    : pageFailed
      ? `Page ${page} could not be shown.`
      : undefined

  return (
    <section ref={viewer} className="pdf" aria-label="Document">
      {!problem && (
        <div className="pdf__bar">
          <form className="pdf__group" onSubmit={goToTyped}>
            <Button variant="secondary" onClick={() => goTo(page - 1)} disabled={page <= 1}>
              Previous
            </Button>
            <label>
              Page{' '}
              <input
                className="pdf__page"
                inputMode="numeric"
                autoComplete="off"
                value={typed}
                disabled={!pdf}
                onChange={(event) => setTyped(event.target.value)}
                // Number keypads on phones often have no Enter key.
                onBlur={goToTyped}
              />
            </label>
            <span>of {pages || '…'}</span>
            <Button variant="secondary" onClick={() => goTo(page + 1)} disabled={page >= pages}>
              Next
            </Button>
          </form>
          <fieldset className="pdf__group">
            <legend className="visually-hidden">Zoom</legend>
            <Button
              variant="secondary"
              aria-label="Zoom out"
              onClick={() => changeZoom(-1)}
              disabled={step === 0}
            >
              −
            </Button>
            <output className="pdf__zoom">{zoom * 100}%</output>
            <Button
              variant="secondary"
              aria-label="Zoom in"
              onClick={() => changeZoom(1)}
              disabled={step === ZOOMS.length - 1}
            >
              +
            </Button>
          </fieldset>
        </div>
      )}
      <p role="status" className={drawn ? 'visually-hidden' : 'skeleton'} hidden={!!failure}>
        {drawn ? `Page ${drawn} of ${pages || '…'}` : 'Loading the document…'}
      </p>
      {failure && (
        <Message kind="error">
          <p>{failure}</p>
          <Button variant="secondary" onClick={retry}>
            Try again
          </Button>
        </Message>
      )}
      {/* Focusable, so that the arrow keys move a page wider than the screen. */}
      <section
        ref={scroller}
        className="pdf__scroller"
        // biome-ignore lint/a11y/noNoninteractiveTabindex: a scrollable area needs the keyboard
        tabIndex={0}
        aria-label={`Page ${page}`}
        aria-busy={!failure && drawn !== page}
        hidden={!!problem}
      >
        <div ref={host} lang={content.language} />
      </section>
    </section>
  )
}
