import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, request } from '../api/client'
import type { components } from '../api/schema'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { beforeLeaving, track } from '../tracking/tracker'
import { WatchedInterval } from '../tracking/WatchedInterval'
import { formatDuration } from './format'
import { resumePosition } from './progress'
import { suggestionsChanged } from './suggestionCache'

type ContentDetail = components['schemas']['ContentDetail']
type FileLink = components['schemas']['FileLink']
type Progress = components['schemas']['ProgressOut']

const SAVE_EVERY_MS = 10_000
/** A link that fails again this soon is a real problem, not an expired link. */
const RETRY_AFTER_MS = 30_000
export function VideoPlayer({ content }: { content: ContentDetail }) {
  const client = useQueryClient()
  const video = useRef<HTMLVideoElement>(null)
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  const [unsaved, setUnsaved] = useState(false)
  // Read once: saving while watching must not change the offer.
  const [resumeAt] = useState(() => resumePosition(content.progress))
  const [offer, setOffer] = useState(resumeAt > 0)
  // Where to continue once the file is ready, at first or after a new link.
  const next = useRef({ position: resumeAt, play: false })
  const lastRetry = useRef(Number.NEGATIVE_INFINITY)
  const lastSave = useRef(0)
  // Only what was really played is saved: opening the page changes nothing.
  const started = useRef(false)
  // The last known position, kept here because the element is gone when the page is left.
  const unsavedPosition = useRef<{ position_s: number; duration_s: number } | null>(null)
  // A new link makes the browser go through 0 before returning to the position.
  const reloading = useRef(false)
  const [watched] = useState(() => new WatchedInterval(content.id))

  const loadLink = useCallback(async () => {
    setError('')
    try {
      const link = await request<FileLink>('GET', `/contents/${content.id}/stream`)
      setUrl(link.url)
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.status === 404
          ? 'This video is no longer available.'
          : 'The video could not be loaded.',
      )
    }
  }, [content.id])

  useEffect(() => {
    void loadLink()
  }, [loadLink])

  const save = useCallback(
    async (leaving = false) => {
      const body = unsavedPosition.current
      if (!body) return
      unsavedPosition.current = null
      lastSave.current = Date.now()
      try {
        const progress = await request<Progress>('PUT', `/contents/${content.id}/progress`, body, {
          keepalive: leaving,
        })
        setUnsaved(false)
        client.setQueryData<ContentDetail>(
          ['content', content.id],
          (old) => old && { ...old, progress },
        )
        void client.invalidateQueries({ queryKey: ['catalog'] })
        void client.invalidateQueries({ queryKey: ['history'] })
        // Finished videos are not suggested any more.
        if (progress.finished) suggestionsChanged(client)
      } catch {
        // Watching goes on; the next save tries again, unless there is a newer position by then.
        unsavedPosition.current ??= body
        setUnsaved(true)
      }
    },
    [client, content.id],
  )

  useEffect(() => {
    const onHide = () => {
      if (document.visibilityState === 'hidden') void save(true)
    }
    const onLeave = () => void save(true)
    document.addEventListener('visibilitychange', onHide)
    window.addEventListener('pagehide', onLeave)
    return () => {
      document.removeEventListener('visibilitychange', onHide)
      window.removeEventListener('pagehide', onLeave)
      void save(true)
    }
  }, [save])

  useEffect(() => {
    const stop = beforeLeaving(() => watched.cut())
    return () => {
      stop()
      watched.close()
    }
  }, [watched])

  /** The position, when it comes from the learner and not from a reload. */
  function positionToTrack() {
    return started.current && !reloading.current ? video.current?.currentTime : undefined
  }

  function trackPlayer(type: 'play' | 'pause' | 'seek') {
    const value = positionToTrack()
    if (value === undefined) return
    if (type !== 'play') watched.close()
    track({ type, content_id: content.id, value: Math.round(value * 10) / 10 })
    // From this exact moment, not from the next tick of the player.
    if (video.current && !video.current.paused) watched.advance(value, video.current.duration)
  }

  function onTimeUpdate() {
    onTimeChange()
    const element = video.current
    const position = positionToTrack()
    if (!element || position === undefined || element.paused || element.seeking) return
    watched.advance(position, element.duration)
  }

  function onPause() {
    const position = positionToTrack()
    // The last moment before stopping, unless the learner is jumping.
    const element = video.current
    if (element && position !== undefined && !element.seeking) {
      watched.advance(position, element.duration)
    }
    trackPlayer('pause')
    onStop()
  }

  function onLoadedMetadata() {
    const element = video.current
    if (!element) return
    const { position, play } = next.current
    if (position > 0) element.currentTime = position
    reloading.current = false
    if (play) void element.play().catch(() => {})
  }

  function onTimeChange() {
    const element = video.current
    if (!element || !started.current || reloading.current) return
    if (!Number.isFinite(element.duration)) return
    unsavedPosition.current = {
      position_s: Math.min(element.currentTime, element.duration),
      duration_s: element.duration,
    }
    if (Date.now() - lastSave.current >= SAVE_EVERY_MS) void save()
  }

  function onStop() {
    onTimeChange()
    void save()
  }

  function onError() {
    const element = video.current
    if (!element) return
    // Links last a few minutes: after a long pause, ask for a new one and continue there.
    next.current = {
      position: element.currentTime || next.current.position,
      play: !element.paused,
    }
    watched.close()
    reloading.current = true
    // Removed first: two links made in the same second are equal, and would not reload.
    setUrl('')
    const now = Date.now()
    if (now - lastRetry.current < RETRY_AFTER_MS) {
      setError('The video stopped loading.')
      return
    }
    lastRetry.current = now
    void loadLink()
  }

  function retry() {
    lastRetry.current = Number.NEGATIVE_INFINITY
    void loadLink()
  }

  function start(position: number) {
    const element = video.current
    if (!element) return
    next.current = { position, play: true }
    element.currentTime = position
    void element.play().catch(() => {})
    element.focus()
  }

  return (
    <section className="player" aria-label="Video">
      {offer && !error && (
        <div className="player__resume">
          <p>You stopped at {formatDuration(resumeAt)}.</p>
          <div className="actions">
            <Button onClick={() => start(resumeAt)} disabled={!url}>
              Resume at {formatDuration(resumeAt)}
            </Button>
            <Button variant="secondary" onClick={() => start(0)} disabled={!url}>
              Start over
            </Button>
          </div>
        </div>
      )}
      {error ? (
        <Message kind="error">
          <p>{error}</p>
          <Button variant="secondary" onClick={retry}>
            Try again
          </Button>
        </Message>
      ) : (
        // biome-ignore lint/a11y/useMediaCaption: contents have no timed captions; the transcript is on the page
        <video
          ref={video}
          className="player__video"
          src={url || undefined}
          controls
          playsInline
          preload="metadata"
          aria-label={content.title}
          onLoadedMetadata={onLoadedMetadata}
          onPlay={() => {
            setOffer(false)
            started.current = true
            trackPlayer('play')
            lastSave.current = Date.now()
          }}
          onTimeUpdate={onTimeUpdate}
          onSeeking={() => watched.close()}
          onSeeked={() => {
            onTimeChange()
            trackPlayer('seek')
          }}
          onPause={onPause}
          onEnded={onStop}
          onError={onError}
        />
      )}
      {unsaved && (
        <p role="status" className="field__hint">
          Your position could not be saved. Trying again while you watch.
        </p>
      )}
    </section>
  )
}
