const PATHS = {
  star: 'M12 2.5l2.9 6.2 6.8.8-5 4.6 1.3 6.7L12 17.5l-6 3.3 1.3-6.7-5-4.6 6.8-.8z',
  heart:
    'M12 20.5C5 15.6 2.5 12 2.5 8.6A4.9 4.9 0 0 1 12 6.8a4.9 4.9 0 0 1 9.5 1.8c0 3.4-2.5 7-9.5 11.9z',
  check: 'M4.5 12.5l5 5 10-11',
}

/** Decorative: always next to a text that says the same. */
export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg className={`icon icon--${name}`} viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}
