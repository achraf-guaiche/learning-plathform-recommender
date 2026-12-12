import { track } from './tracker'

const EVERY_MS = 10_000
/** The server refuses more than 60 seconds at once. */
const MAX_LENGTH_S = 30

const round = (seconds: number) => Math.round(seconds * 10) / 10

/** Turns the player's clock into the intervals really watched: jumps are never included. */
export class WatchedInterval {
  private from: number | null = null
  private to = 0
  private since = 0
  private duration = 0

  constructor(private contentId: string) {}

  /** The player moved forward by itself, in a video of this length. */
  advance(position: number, duration: number) {
    // Not known in the first moments, which still count.
    if (Number.isFinite(duration)) this.duration = duration
    if (this.from === null || position < this.to) {
      this.close()
      this.from = position
      this.since = Date.now()
    }
    this.to = position
    if (Date.now() - this.since >= EVERY_MS || this.to - this.from >= MAX_LENGTH_S) {
      this.cut()
    }
  }

  /** Hand over what was watched so far, and go on from there. */
  cut() {
    if (this.from === null) return
    this.close()
    this.from = this.to
    this.since = Date.now()
  }

  /** The player stopped or jumped. */
  close() {
    if (this.from !== null) {
      const value = [round(this.from), round(this.to)]
      // Without a length there is no share to measure.
      if (this.duration > 0 && (value[1] as number) > (value[0] as number)) {
        track({ type: 'heartbeat', content_id: this.contentId, value, duration_s: this.duration })
      }
    }
    this.from = null
  }
}
