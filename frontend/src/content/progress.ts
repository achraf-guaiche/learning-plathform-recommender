import type { components } from '../api/schema'

type Progress = components['schemas']['ProgressOut']

/** Stopping in the first seconds is not worth an offer to resume. */
const MIN_RESUME_S = 5

/** Where to resume, or 0 to start from the beginning. */
export function resumePosition(progress: Progress | null | undefined): number {
  if (!progress || progress.finished || progress.last_position_s < MIN_RESUME_S) return 0
  return progress.last_position_s
}
