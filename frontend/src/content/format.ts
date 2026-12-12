export const STATUS_LABELS = { draft: 'Draft', published: 'Published', hidden: 'Hidden' } as const
export const TYPE_LABELS = { video: 'Video', pdf: 'PDF' } as const
export const LEVEL_LABELS = {
  beginner: 'Beginner',
  intermediate: 'Intermediate',
  advanced: 'Advanced',
} as const
export const LANGUAGES = [
  { value: 'en', label: 'English' },
  { value: 'fr', label: 'French' },
  { value: 'ar', label: 'Arabic' },
  { value: 'es', label: 'Spanish' },
  { value: 'de', label: 'German' },
]

export function languageLabel(code: string): string {
  return LANGUAGES.find((language) => language.value === code)?.label ?? code.toUpperCase()
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${Number((bytes / (1024 * 1024)).toFixed(1))} MB`
}

/** 754 → "12:34"; 3754 → "1:02:34". */
export function formatDuration(seconds: number | null): string {
  if (seconds === null) return ''
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = String(seconds % 60).padStart(2, '0')
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`
}

/** "12:34" → 754, "1:02:34" → 3754, "" → null; undefined when the text is not a duration. */
export function parseDuration(text: string): number | null | undefined {
  const value = text.trim()
  if (value === '') return null
  if (!/^\d{1,2}(:\d{1,2}){0,2}$/.test(value)) return undefined
  const parts = value.split(':').map(Number)
  if (parts.slice(1).some((part) => part >= 60)) return undefined
  return parts.reduce((total, part) => total * 60 + part, 0)
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
}
