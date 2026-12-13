import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'
import { setSessionEndHandler } from './api/client'
import { type Account, setAccount } from './auth/account'
import { SEEN_AFTER_MS } from './tracking/useSeen'

const LEARNER: Account = {
  id: '589ac6a7-603d-4f73-b905-cc52167c5c64',
  email: 'ada@example.com',
  role: 'learner',
  interests: [],
  onboarded: true,
  consent: false,
  csrf_token: 'csrf-1',
}
const TOPICS = [
  { id: 'design', label: 'Design' },
  { id: 'history', label: 'History' },
]

type Call = { method: string; path: string; body: unknown; csrf: string | null }
type Answer = {
  status?: number
  body?: unknown
  headers?: Record<string, string>
  /** Answers only once this is resolved. */
  wait?: Promise<void>
}

let calls: Call[]
let answers: Record<string, Answer>

beforeEach(() => {
  calls = []
  answers = { 'GET /auth/me': { status: 401 }, 'GET /topics': { body: TOPICS } }
  window.scrollTo = vi.fn()
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    const call = {
      method: init.method ?? 'GET',
      path: url.replace('/api/v1', ''),
      body: init.body ? JSON.parse(init.body as string) : undefined,
      csrf: new Headers(init.headers).get('x-csrf-token'),
    }
    calls.push(call)
    const nothing = /^\/recommendations$|\/similar\?limit=4$/.test(call.path) && suggestions([])
    const answer = answers[`${call.method} ${call.path}`] ?? (nothing || undefined)
    if (!answer) throw new TypeError('offline')
    const { status = 200, body = {}, headers, wait } = answer
    await wait
    return new Response(status === 204 ? null : JSON.stringify(body), { status, headers })
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  window.location.hash = ''
})

function suggestions(items: unknown[], recommendation_id: string | null = null): Answer {
  return { body: { recommendation_id, algorithm: 'random', config_version: 1, items } }
}

function open(path: string, account?: Account) {
  if (account) answers['GET /auth/me'] = { body: account }
  const client = new QueryClient()
  setSessionEndHandler(() => setAccount(client, null))
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return userEvent.setup()
}

const heading = (name: string, level = 1) => screen.findByRole('heading', { level, name })
const field = (name: string) => screen.getByLabelText<HTMLInputElement>(name)
const sent = (method: string, path: string) =>
  calls.filter((call) => call.method === method && call.path === path)

// Access

test('a visitor is sent to the login page, then back after logging in', async () => {
  const user = open('/activity')
  await heading('Log in')
  answers['POST /auth/login'] = { body: { ...LEARNER, role: 'admin' } }
  answers['GET /admin/audit-log'] = { body: { items: [], next_before: null } }
  await user.type(field('Email'), 'ada@example.com')
  await user.type(field('Password'), 'secret{Enter}')
  await heading('Activity log')
  expect(await screen.findByText('Nothing recorded yet.')).toBeTruthy()
})

test.each([
  ['learner', ['Home', 'Catalog', 'Your topics', 'Your data']],
  ['developer', ['Home', 'Catalog', 'System status', 'Your data']],
  ['admin', ['Home', 'Catalog', 'System status', 'Contents', 'Users', 'Activity log', 'Your data']],
] as const)('%s sees only their navigation', async (role, expected) => {
  open('/', { ...LEARNER, role })
  await heading('Welcome')
  const links = screen.getByRole('navigation').querySelectorAll('a')
  expect([...links].map((link) => link.textContent)).toEqual(expected)
})

test('a learner cannot open an admin page', async () => {
  open('/activity', LEARNER)
  await heading('No access')
  expect(sent('GET', '/admin/audit-log')).toEqual([])
})

test('a session that ends leads back to the login page', async () => {
  const user = open('/topics', LEARNER)
  await heading('Your topics')
  answers['PUT /auth/me/interests'] = { status: 401 }
  await user.click(await screen.findByRole('button', { name: 'Save topics' }))
  await heading('Log in')
})

test('an unreachable server can be tried again', async () => {
  delete answers['GET /auth/me']
  const user = open('/')
  const retry = await screen.findByRole('button', { name: 'Try again' })
  answers['GET /auth/me'] = { body: LEARNER }
  await user.click(retry)
  await heading('Welcome')
})

test('an unknown address says so', async () => {
  open('/nothing', LEARNER)
  await heading('Page not found')
})

// Forms

test('errors appear next to their field, and what was typed is kept', async () => {
  const user = open('/register')
  await heading('Create an account')
  await user.type(field('Email'), 'ada')
  await user.type(field('Password'), 'short{Enter}')

  for (const name of ['Email', 'Password']) {
    const input = field(name)
    expect(input.getAttribute('aria-invalid')).toBe('true')
    const ids = input.getAttribute('aria-describedby')?.split(' ') ?? []
    expect(ids.some((id) => document.getElementById(id)?.className === 'field__error')).toBe(true)
  }
  expect(document.activeElement).toBe(field('Email'))
  expect([field('Email').value, field('Password').value]).toEqual(['ada', 'short'])
  expect(sent('POST', '/auth/register')).toEqual([])
})

test('an email already used is reported on its field', async () => {
  answers['POST /auth/register'] = { status: 409 }
  const user = open('/register')
  await heading('Create an account')
  await user.type(field('Email'), ' ada@example.com ')
  await user.type(field('Password'), 'a long password{Enter}')
  expect(await screen.findByText(/already uses this email/)).toBeTruthy()
  expect(sent('POST', '/auth/register')[0]?.body).toEqual({
    email: 'ada@example.com',
    password: 'a long password',
  })
})

test('a field refused only by the server is reported on that field', async () => {
  answers['POST /auth/register'] = {
    status: 422,
    body: { error: { message: 'x', fields: [{ field: 'body.email', message: 'technical' }] } },
  }
  const user = open('/register')
  await heading('Create an account')
  await user.type(field('Email'), 'ada@localhost.test')
  await user.type(field('Password'), 'a long password{Enter}')
  expect(await screen.findByText(/Enter a valid email/)).toBeTruthy()
  expect(screen.queryByText('technical')).toBeNull()
})

test.each([
  [{ status: 401, body: { error: { message: 'Wrong email or password' } } }, /Wrong email/],
  [{ status: 429, headers: { 'retry-after': '840' } }, /Try again in 14 minutes/],
  [{ status: 500 }, /Something went wrong/],
])('a failed login explains itself', async (answer, message) => {
  answers['POST /auth/login'] = answer
  const user = open('/login')
  await heading('Log in')
  await user.type(field('Email'), 'ada@example.com')
  await user.type(field('Password'), 'wrong{Enter}')
  expect((await screen.findByRole('alert')).textContent).toMatch(message)
  expect(field('Email').value).toBe('ada@example.com')
})

test('a password can be shown', async () => {
  const user = open('/login')
  await heading('Log in')
  await user.click(screen.getByRole('button', { name: 'Show password' }))
  expect(field('Password').type).toBe('text')
})

// Password reset

test('a reset link leads to the login page, and its token leaves the address bar', async () => {
  window.location.hash = '#token=secret-token'
  answers['POST /auth/password-reset/confirm'] = { status: 204 }
  const user = open('/reset-password')
  await heading('Choose a new password')
  expect(window.location.href).not.toContain('secret-token')
  await user.type(field('New password'), 'a long password{Enter}')
  await heading('Log in')
  expect(screen.getByText(/password has been changed/)).toBeTruthy()
  expect(sent('POST', '/auth/password-reset/confirm')[0]?.body).toEqual({
    token: 'secret-token',
    password: 'a long password',
  })
})

test('an expired reset link offers a new one', async () => {
  window.location.hash = '#token=old'
  answers['POST /auth/password-reset/confirm'] = { status: 400 }
  const user = open('/reset-password')
  await heading('Choose a new password')
  await user.type(field('New password'), 'a long password{Enter}')
  expect(await screen.findByRole('link', { name: 'Ask for a new link' })).toBeTruthy()
})

test('asking for a reset never says whether the account exists', async () => {
  answers['POST /auth/password-reset/request'] = { status: 202 }
  const user = open('/forgot-password')
  await heading('Reset your password')
  await user.type(field('Email'), 'ada@example.com{Enter}')
  expect((await screen.findByRole('status')).textContent).toContain('If an account uses')
})

// Topics

test('a new learner chooses topics before anything else', async () => {
  const user = open('/', { ...LEARNER, onboarded: false })
  await heading('What would you like to learn?')
  expect(screen.queryByRole('navigation')).toBeNull()

  await user.click(await screen.findByRole('button', { name: 'Save topics' }))
  expect(screen.getByRole('alert').textContent).toContain('Choose at least one')

  answers['PUT /auth/me/interests'] = { body: { ...LEARNER, interests: ['design'] } }
  await user.click(screen.getByLabelText('Design'))
  await user.click(screen.getByRole('button', { name: 'Save topics' }))
  await heading('Welcome')
  expect(await screen.findByText('Design')).toBeTruthy()
  expect(sent('PUT', '/auth/me/interests')).toMatchObject([
    { body: { interests: ['design'] }, csrf: 'csrf-1' },
  ])
})

test('a new learner can skip the topics', async () => {
  const user = open('/', { ...LEARNER, onboarded: false })
  answers['PUT /auth/me/interests'] = { body: LEARNER }
  await user.click(await screen.findByRole('button', { name: 'Skip for now' }))
  await heading('Welcome')
  expect(sent('PUT', '/auth/me/interests')[0]?.body).toEqual({ interests: [] })
})

// Activity log

test('the activity log loads older entries', async () => {
  const entry = (id: number) => ({
    id,
    occurred_at: '2026-12-11T17:00:00Z',
    actor_id: null,
    action: 'user.role_changed',
    target_type: 'user',
    target_id: `target-${id}`,
    details: { from: 'learner', to: 'admin' },
  })
  answers['GET /admin/audit-log'] = { body: { items: [entry(2)], next_before: 2 } }
  answers['GET /admin/audit-log?before=2'] = { body: { items: [entry(1)], next_before: null } }
  const user = open('/activity', { ...LEARNER, role: 'admin' })
  await user.click(await screen.findByRole('button', { name: 'Show older entries' }))
  await waitFor(() => expect(screen.getAllByText('learner → admin')).toHaveLength(2))
  expect(screen.queryByRole('button', { name: 'Show older entries' })).toBeNull()
})

// Admin contents

const CONTENT = {
  id: '0b9d1f8e-2f61-4c39-9a37-8d1b7f1f3a10',
  type: 'video',
  title: 'Introduction to Python',
  description: '',
  transcript: null,
  level: 'beginner',
  language: 'en',
  category: { id: 'computer-science', label: 'Computer science' },
  tags: [{ id: 'design', label: 'Design' }],
  duration_s: 754,
  status: 'draft',
  has_file: false,
  file_size_bytes: null,
  published_at: null,
  created_at: '2026-12-11T10:00:00Z',
  updated_at: '2026-12-11T10:00:00Z',
}
const ADMIN: Account = { ...LEARNER, role: 'admin' }
const EDIT = `/admin/contents/${CONTENT.id}`

function adminAnswers() {
  answers['GET /categories'] = {
    body: [
      { id: 'business', label: 'Business' },
      { id: 'computer-science', label: 'Computer science' },
    ],
  }
  answers[`GET ${EDIT}`] = { body: CONTENT }
}

test('an admin saves a draft, then is asked for its file', async () => {
  adminAnswers()
  const user = open('/admin/contents/new', ADMIN)
  await heading('Add content')
  await user.type(await screen.findByLabelText('Title'), 'Introduction to Python')
  await user.selectOptions(field('Category'), 'computer-science')
  await user.type(field('Duration'), '12:34')
  await user.click(screen.getByLabelText('Design'))
  answers['POST /admin/contents'] = { status: 201, body: CONTENT }
  await user.click(screen.getByRole('button', { name: 'Save draft' }))

  await heading('Introduction to Python')
  expect(await screen.findByText('Draft saved. Now add its file.')).toBeTruthy()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Publish' }).disabled).toBe(true)
  expect(sent('POST', '/admin/contents')).toMatchObject([
    {
      csrf: 'csrf-1',
      body: {
        type: 'video',
        title: 'Introduction to Python',
        category_id: 'computer-science',
        tag_ids: ['design'],
        duration_s: 754,
        transcript: null,
      },
    },
  ])
})

test('missing and wrong values are explained next to their field', async () => {
  adminAnswers()
  const user = open('/admin/contents/new', ADMIN)
  await user.type(await screen.findByLabelText('Title'), 'Anything')
  await user.type(field('Duration'), '12 minutes')
  await user.click(screen.getByRole('button', { name: 'Save draft' }))
  expect(await screen.findByText(/Use minutes and seconds/)).toBeTruthy()
  expect(screen.getByText('Choose a category.')).toBeTruthy()
  expect(field('Duration').getAttribute('aria-invalid')).toBe('true')
  expect(sent('POST', '/admin/contents')).toEqual([])
})

test('publishing and hiding', async () => {
  adminAnswers()
  answers[`GET ${EDIT}`] = { body: { ...CONTENT, has_file: true, file_size_bytes: 2_500_000 } }
  const user = open(EDIT, ADMIN)
  expect(await screen.findByText('Video file attached, 2.4 MB.')).toBeTruthy()
  const published = {
    ...CONTENT,
    has_file: true,
    status: 'published',
    published_at: CONTENT.created_at,
  }
  answers[`POST ${EDIT}/publish`] = { body: published }
  await user.click(screen.getByRole('button', { name: 'Publish' }))
  expect(await screen.findByRole('button', { name: 'Hide from learners' })).toBeTruthy()
  expect(screen.getByRole('heading', { level: 2, name: 'Status: Published' })).toBeTruthy()
})

test('deleting asks for confirmation first', async () => {
  adminAnswers()
  answers['GET /admin/contents?page=1&page_size=20'] = {
    body: { items: [], total: 0, page: 1, page_size: 20 },
  }
  const user = open(EDIT, ADMIN)
  await user.click(await screen.findByRole('button', { name: 'Delete this content' }))
  expect(sent('DELETE', EDIT)).toEqual([])
  await user.click(screen.getByRole('button', { name: 'Keep it' }))
  await user.click(screen.getByRole('button', { name: 'Delete this content' }))
  answers[`DELETE ${EDIT}`] = { status: 204 }
  await user.click(screen.getByRole('button', { name: 'Delete for good' }))
  await heading('Contents')
  expect(sent('DELETE', EDIT)).toHaveLength(1)
  expect(await screen.findByText('No content yet. Add the first one.')).toBeTruthy()
})

test('a missing content says so', async () => {
  adminAnswers()
  answers[`GET ${EDIT}`] = { status: 404, body: { error: { message: 'Not found' } } }
  open(EDIT, ADMIN)
  expect(await screen.findByText(/This content does not exist/)).toBeTruthy()
})

test.each(['learner', 'developer'] as const)('a %s cannot open the contents page', async (role) => {
  open('/admin/contents', { ...LEARNER, role })
  await heading('No access')
  expect(calls.some((call) => call.path.startsWith('/admin/'))).toBe(false)
})

// Catalog

const ITEM = {
  id: '7a1c2e3f-1111-4222-8333-944445555666',
  type: 'video',
  title: 'Introduction aux statistiques',
  description: 'Mean and median.',
  level: 'beginner',
  language: 'fr',
  category: { id: 'mathematics', label: 'Mathematics' },
  tags: [{ id: 'design', label: 'Design' }],
  duration_s: 754,
  published_at: '2026-12-11T10:00:00Z',
}
const page = (items: unknown[], total = items.length) => ({
  body: { items, total, page: 1, page_size: 12 },
})

function catalogAnswers() {
  answers['GET /categories'] = { body: [{ id: 'mathematics', label: 'Mathematics' }] }
  answers['GET /contents?page=1&page_size=12'] = page([ITEM], 30)
}

test('the catalog shows cards and keeps filters in the address', async () => {
  catalogAnswers()
  const user = open('/catalog', LEARNER)
  await heading('Catalog')
  expect(await screen.findByRole('link', { name: 'Introduction aux statistiques' })).toBeTruthy()
  expect(screen.getByText('30 results')).toBeTruthy()
  expect(screen.getByText('12:34')).toBeTruthy()
  expect(screen.getByText('Beginner · French · Mathematics')).toBeTruthy()

  answers['GET /contents?level=advanced&page=1&page_size=12'] = page([], 0)
  await user.click(screen.getByText('Filters'))
  await user.click(screen.getByLabelText('Advanced'))
  expect(
    await screen.findByText('Nothing matches this search. Try fewer filters or another word.'),
  ).toBeTruthy()
  expect(screen.getByText('(1 chosen)')).toBeTruthy()

  answers['GET /contents?level=advanced&q=stat&page=1&page_size=12'] = page([ITEM])
  await user.type(screen.getByLabelText('Search by title'), 'stat{Enter}')
  expect(await screen.findByText('1 result for “stat”')).toBeTruthy()

  await user.click(screen.getByRole('button', { name: 'Clear search and filters' }))
  expect(await screen.findByText('30 results')).toBeTruthy()
  expect(screen.getByLabelText<HTMLInputElement>('Advanced').checked).toBe(false)
})

test('a catalog address opens with its filters already applied', async () => {
  catalogAnswers()
  answers['GET /contents?tag=design&type=pdf&page=2&page_size=12'] = {
    body: { items: [ITEM], total: 13, page: 2, page_size: 12 },
  }
  const user = open('/catalog?tag=design&type=pdf&page=2', LEARNER)
  expect(await screen.findByText('Page 2 of 2')).toBeTruthy()
  expect(screen.getByLabelText<HTMLInputElement>('Design').checked).toBe(true)
  expect(screen.getByLabelText<HTMLInputElement>('PDF').checked).toBe(true)
  answers['GET /contents?tag=design&type=pdf&page=1&page_size=12'] = page([ITEM], 13)
  await user.click(screen.getByRole('button', { name: 'Previous' }))
  expect(await screen.findByText('Page 1 of 2')).toBeTruthy()
})

test('an invalid catalog address can be cleared', async () => {
  catalogAnswers()
  answers['GET /contents?level=expert&page=1&page_size=12'] = { status: 422, body: {} }
  const user = open('/catalog?level=expert', LEARNER)
  expect(
    await screen.findByText('This search address contains values that do not exist.'),
  ).toBeTruthy()
  await user.click(
    screen.getAllByRole('button', { name: 'Clear search and filters' })[0] as HTMLElement,
  )
  expect(await screen.findByText('30 results')).toBeTruthy()
})

test('a card opens the item, and the back link returns to the same search', async () => {
  catalogAnswers()
  answers['GET /contents?q=stat&page=1&page_size=12'] = page([ITEM])
  answers[`GET /contents/${ITEM.id}`] = {
    body: { ...ITEM, transcript: 'First part.\n\nSecond part.' },
  }
  const user = open('/catalog?q=stat', LEARNER)
  await user.click(await screen.findByRole('link', { name: 'Introduction aux statistiques' }))
  await heading('Introduction aux statistiques')
  expect(screen.getByRole('region', { name: 'Video' })).toBeTruthy()
  expect(screen.getByText('Second part.')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Design' }).getAttribute('href')).toBe(
    '/catalog?tag=design',
  )
  await user.click(screen.getByRole('link', { name: '← Catalog' }))
  expect(await screen.findByText('1 result for “stat”')).toBeTruthy()
})

test('an unknown item says it is not available', async () => {
  answers[`GET /contents/${ITEM.id}`] = { status: 404, body: { error: { message: 'Not found' } } }
  open(`/contents/${ITEM.id}`, LEARNER)
  await heading('Content not found')
  expect(screen.getByRole('link', { name: '← Catalog' }).getAttribute('href')).toBe('/catalog')
})

test('home shows the newest content', async () => {
  answers['GET /contents?page_size=4'] = page([ITEM])
  open('/', LEARNER)
  expect(await screen.findByRole('heading', { name: 'New in the catalog' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Browse the whole catalog' })).toBeTruthy()
})

// Video player

const VIDEO = `/contents/${ITEM.id}`
const stopped = (last_position_s: number, finished = false) => ({
  last_position_s,
  finished,
  updated_at: '2026-12-11T10:00:00Z',
})

/** jsdom has no media playback: the test plays the browser's part. */
async function openVideo(progress: unknown, account = LEARNER) {
  const play = vi.fn(() => Promise.resolve())
  window.HTMLMediaElement.prototype.play = play
  answers[`GET ${VIDEO}`] = { body: { ...ITEM, transcript: null, progress } }
  answers[`GET ${VIDEO}/stream`] = { body: { url: '/file?1', expires_at: '' } }
  answers[`PUT ${VIDEO}/progress`] = { body: stopped(14) }
  const user = open(VIDEO, account)
  const video = await screen.findByLabelText<HTMLVideoElement>(ITEM.title)
  await waitFor(() => expect(video.getAttribute('src')).toBe('/file?1'))
  let paused = true
  Object.defineProperty(video, 'duration', { value: 36 })
  Object.defineProperty(video, 'paused', { get: () => paused })
  const watchTo = (seconds: number) => {
    paused = false
    fireEvent.play(video)
    video.currentTime = seconds
    fireEvent.timeUpdate(video)
  }
  const pause = () => {
    paused = true
    fireEvent.pause(video)
  }
  return { user, video, play, watchTo, pause }
}

test('a video resumes where the learner stopped', async () => {
  const { user, video, play } = await openVideo(stopped(14))
  fireEvent.loadedMetadata(video)
  expect(video.currentTime).toBe(14) // also for someone who uses the player's own button
  await user.click(screen.getByRole('button', { name: 'Resume at 0:14' }))
  expect(video.currentTime).toBe(14)
  expect(play).toHaveBeenCalledTimes(1)
  fireEvent.play(video)
  expect(screen.queryByText('You stopped at 0:14.')).toBeNull()
})

test('a video can start over', async () => {
  const { user, video } = await openVideo(stopped(14))
  fireEvent.loadedMetadata(video)
  await user.click(screen.getByRole('button', { name: 'Start over' }))
  expect(video.currentTime).toBe(0)
})

test.each([
  ['never opened', null],
  ['barely started', stopped(3)],
  ['finished', stopped(35, true)],
])('no offer to resume a video %s', async (_, progress) => {
  const { video } = await openVideo(progress)
  fireEvent.loadedMetadata(video)
  expect(video.currentTime).toBe(0)
  expect(screen.queryByRole('button', { name: /Resume/ })).toBeNull()
})

test('the position is saved on pause and on leaving, not on opening', async () => {
  const { user, video, watchTo, pause } = await openVideo(null)
  fireEvent.loadedMetadata(video)
  fireEvent.timeUpdate(video)
  pause()
  expect(sent('PUT', `${VIDEO}/progress`)).toEqual([])

  watchTo(14)
  expect(sent('PUT', `${VIDEO}/progress`)).toEqual([]) // every 10 seconds, not at each update
  pause()
  expect(sent('PUT', `${VIDEO}/progress`)).toMatchObject([
    { body: { position_s: 14, duration_s: 36 }, csrf: 'csrf-1' },
  ])
  watchTo(20)
  await user.click(screen.getByRole('link', { name: '← Catalog' }))
  expect(sent('PUT', `${VIDEO}/progress`)[1]).toMatchObject({ body: { position_s: 20 } })
})

test('a position that could not be saved is sent again', async () => {
  const { watchTo, pause, video } = await openVideo(null)
  answers[`PUT ${VIDEO}/progress`] = { status: 503 }
  watchTo(14)
  pause()
  expect(await screen.findByText(/Your position could not be saved/)).toBeTruthy()
  answers[`PUT ${VIDEO}/progress`] = { body: stopped(14) }
  fireEvent.pause(video)
  await waitFor(() => expect(screen.queryByText(/could not be saved/)).toBeNull())
})

test('an expired link is replaced and the video continues', async () => {
  const { user, video, play, watchTo } = await openVideo(null)
  fireEvent.loadedMetadata(video)
  watchTo(14)
  answers[`GET ${VIDEO}/stream`] = { body: { url: '/file?2', expires_at: '' } }
  fireEvent.error(video)
  video.currentTime = 0 // what browsers do when a new file loads
  fireEvent.timeUpdate(video)
  await waitFor(() => expect(video.getAttribute('src')).toBe('/file?2'))
  fireEvent.loadedMetadata(video)
  expect(video.currentTime).toBe(14)
  expect(play).toHaveBeenCalledTimes(1)
  expect(sent('PUT', `${VIDEO}/progress`)).toEqual([])

  // Failing again at once is a real problem: the learner decides.
  fireEvent.error(video)
  expect(await screen.findByText('The video stopped loading.')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByLabelText(ITEM.title)).toBeTruthy()
})

test('cards say how far the learner got', async () => {
  catalogAnswers()
  answers['GET /contents?page=1&page_size=12'] = page([
    { ...ITEM, progress: stopped(14) },
    { ...ITEM, id: 'b', progress: stopped(0, true) },
    { ...ITEM, id: 'c', progress: null },
  ])
  open('/catalog', LEARNER)
  expect(await screen.findByText('Stopped at 0:14 of 12:34')).toBeTruthy()
  expect(screen.getAllByText('Finished')).toHaveLength(1)
})

// PDF viewer

const pdfTools = vi.hoisted(() => ({ openPdf: vi.fn(), drawPage: vi.fn(), problemOf: vi.fn() }))
// jsdom cannot draw: PDF.js itself is covered by the browser tests.
vi.mock('./content/pdf', () => pdfTools)

async function openDocument(opened: () => Promise<unknown>) {
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(private changed: () => void) {}
      observe(element: Element) {
        Object.defineProperty(element, 'clientWidth', { value: 600, configurable: true })
        this.changed()
      }
      disconnect() {}
    },
  )
  pdfTools.openPdf.mockReset().mockImplementation(() => ({ promise: opened(), destroy: vi.fn() }))
  pdfTools.drawPage.mockReset().mockResolvedValue(undefined)
  answers[`GET ${VIDEO}`] = { body: { ...ITEM, type: 'pdf', transcript: null, progress: null } }
  answers[`GET ${VIDEO}/stream`] = { body: { url: '/file?1', expires_at: '' } }
  return open(VIDEO, LEARNER)
}

/** Page and width of the latest drawing. */
const lastDrawing = () => {
  const call = pdfTools.drawPage.mock.lastCall
  return [call?.[1], call?.[3]]
}

test('a document opens, and every page can be reached', async () => {
  const user = await openDocument(async () => ({ numPages: 12 }))
  expect(await screen.findByText('Page 1 of 12')).toBeTruthy()
  expect(pdfTools.openPdf).toHaveBeenCalledWith('/file?1')
  expect(lastDrawing()).toEqual([1, 600])
  const previous = screen.getByRole<HTMLButtonElement>('button', { name: 'Previous' })
  const next = screen.getByRole<HTMLButtonElement>('button', { name: 'Next' })
  expect(previous.disabled).toBe(true)

  await user.click(next)
  expect(await screen.findByText('Page 2 of 12')).toBeTruthy()

  const field = screen.getByRole<HTMLInputElement>('textbox', { name: 'Page' })
  for (const [typed, page] of [
    ['7', 7],
    ['99', 12],
    ['0', 1],
    ['abc', 1],
  ] as const) {
    await user.clear(field)
    await user.type(field, `${typed}{Enter}`)
    expect(await screen.findByText(`Page ${page} of 12`)).toBeTruthy()
    expect(field.value).toBe(String(page))
  }
  await user.clear(field)
  await user.type(field, '12')
  await user.tab() // leaving the field is enough
  expect(await screen.findByText('Page 12 of 12')).toBeTruthy()
  expect(next.disabled).toBe(true)
})

test('a document can be enlarged', async () => {
  const user = await openDocument(async () => ({ numPages: 2 }))
  await screen.findByText('Page 1 of 2')
  await user.click(screen.getByRole('button', { name: 'Zoom in' }))
  expect(screen.getByText('125%')).toBeTruthy()
  await waitFor(() => expect(lastDrawing()).toEqual([1, 750]))
})

test.each([
  ['damaged', /is damaged/],
  ['protected', /protected by a password/],
  ['missing', /no longer available/],
])('a %s document says so and can be tried again', async (problem, message) => {
  pdfTools.problemOf.mockReturnValue(problem)
  const user = await openDocument(() => Promise.reject(new Error(problem)))
  expect(await screen.findByText(message)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Next' })).toBeNull()
  pdfTools.openPdf.mockReturnValue({
    promise: Promise.resolve({ numPages: 1 }),
    destroy: vi.fn(),
  })
  await user.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('Page 1 of 1')).toBeTruthy()
})

test('an expired link is replaced on the same page, once', async () => {
  const user = await openDocument(async () => ({ numPages: 12 }))
  await screen.findByText('Page 1 of 12')
  answers[`GET ${VIDEO}/stream`] = { body: { url: '/file?2', expires_at: '' } }
  pdfTools.drawPage.mockRejectedValueOnce(new Error('403'))
  await user.click(screen.getByRole('button', { name: 'Next' }))
  expect(await screen.findByText('Page 2 of 12')).toBeTruthy()
  expect(pdfTools.openPdf).toHaveBeenLastCalledWith('/file?2')

  // Failing again at once: this page is damaged, but the others can still be read.
  const opened = pdfTools.openPdf.mock.calls.length
  pdfTools.drawPage.mockRejectedValueOnce(new Error('damaged page'))
  await user.click(screen.getByRole('button', { name: 'Next' }))
  expect(await screen.findByText('Page 3 could not be shown.')).toBeTruthy()
  expect(pdfTools.openPdf.mock.calls.length).toBe(opened)
  await user.click(screen.getByRole('button', { name: 'Next' }))
  expect(await screen.findByText('Page 4 of 12')).toBeTruthy()
  expect(screen.queryByText('Page 3 could not be shown.')).toBeNull()
})

// Feedback

const NO_OPINION = { favorite: false, like: null, rating: null, not_interested: false }

async function openFeedback(feedback: object | null = null) {
  answers[`GET ${VIDEO}`] = { body: { ...ITEM, transcript: null, progress: null, feedback } }
  answers[`GET ${VIDEO}/stream`] = { status: 503 }
  const user = open(VIDEO, LEARNER)
  await heading('Your feedback', 2)
  const answer = (changes: object) => {
    answers[`PUT ${VIDEO}/feedback`] = { body: { ...NO_OPINION, ...changes } }
  }
  return { user, answer }
}
const pressed = () =>
  screen
    .getAllByRole('button', { pressed: true })
    .map((button) => button.textContent)
    .join()
const sentFeedback = () => sent('PUT', `${VIDEO}/feedback`).map((call) => call.body)

test('a learner rates an item and removes the rating', async () => {
  const { user, answer } = await openFeedback()
  expect(screen.getByText('Not rated')).toBeTruthy()
  answer({ rating: 4 })
  await user.click(screen.getByRole('radio', { name: '4 out of 5' }))
  const remove = await screen.findByRole('button', { name: 'Remove rating' })
  expect(screen.getByRole<HTMLInputElement>('radio', { name: '4 out of 5' }).checked).toBe(true)

  answer({})
  await user.click(remove)
  expect(await screen.findByText('Not rated')).toBeTruthy()
  expect(document.activeElement).toBe(screen.getByRole('radio', { name: '1 out of 5' }))
  expect(sentFeedback()).toEqual([{ rating: 4 }, { rating: null }])
})

test('like and dislike replace each other, and a second click removes the choice', async () => {
  const { user, answer } = await openFeedback({ ...NO_OPINION, like: true, favorite: true })
  expect(pressed()).toBe('Favorite,Like')
  answer({ favorite: true, like: false })
  await user.click(screen.getByRole('button', { name: 'Dislike' }))
  await waitFor(() => expect(pressed()).toBe('Favorite,Dislike'))
  answer({ favorite: true })
  await user.click(screen.getByRole('button', { name: 'Dislike' }))
  await waitFor(() => expect(pressed()).toBe('Favorite'))
  answer({ favorite: true, not_interested: true })
  await user.click(screen.getByRole('button', { name: 'Not interested' }))
  await waitFor(() => expect(pressed()).toBe('Favorite,Not interested'))
  expect(sentFeedback()).toEqual([{ like: false }, { like: null }, { not_interested: true }])
})

test('a choice shows at once, and is undone with a message when it cannot be saved', async () => {
  const { user, answer } = await openFeedback({ ...NO_OPINION, rating: 2 })
  let resolve = () => {}
  const promise = new Promise<void>((done) => {
    resolve = done
  })
  answers[`PUT ${VIDEO}/feedback`] = { status: 503, wait: promise }
  await user.click(screen.getByRole('button', { name: 'Favorite' }))
  await waitFor(() => expect(pressed()).toBe('Favorite'))
  // Waits for the first one, and shows at once too.
  await user.click(screen.getByRole('radio', { name: '5 out of 5' }))
  expect(await screen.findByText('5 out of 5', { selector: ':not(.visually-hidden)' })).toBeTruthy()
  expect(sentFeedback()).toEqual([{ favorite: true }])

  answer({ rating: 5 })
  resolve()
  expect(await screen.findByText('Your choice could not be saved. Try again.')).toBeTruthy()
  await waitFor(() => expect(sentFeedback()).toEqual([{ favorite: true }, { rating: 5 }]))
  expect(screen.queryAllByRole('button', { pressed: true })).toEqual([])
  expect(screen.getByRole<HTMLInputElement>('radio', { name: '5 out of 5' }).checked).toBe(true)
})

test('cards mark favorites in words', async () => {
  catalogAnswers()
  answers['GET /contents?page=1&page_size=12'] = page([
    { ...ITEM, feedback: { ...NO_OPINION, favorite: true } },
    { ...ITEM, id: 'b', feedback: { ...NO_OPINION, rating: 5 } },
    { ...ITEM, id: 'c', feedback: null },
  ])
  open('/catalog', LEARNER)
  expect(await screen.findAllByText('Favorite')).toHaveLength(1)
})

// Consent, history and account deletion

test('a learner is asked once about their activity, and a no is an answer', async () => {
  const user = open('/catalog', { ...LEARNER, consent: null })
  await heading('May we use your activity?')
  expect(screen.queryByRole('navigation')).toBeNull()
  answers['PUT /auth/me/consent'] = { body: LEARNER }
  await user.click(screen.getByRole('button', { name: 'No thanks' }))
  await heading('Welcome')
  expect(sent('PUT', '/auth/me/consent')).toMatchObject([
    { body: { allow: false }, csrf: 'csrf-1' },
  ])
})

test('topics come before the question, and staff are not asked', async () => {
  const user = open('/', { ...LEARNER, onboarded: false, consent: null })
  answers['PUT /auth/me/interests'] = { body: { ...LEARNER, consent: null } }
  await user.click(await screen.findByRole('button', { name: 'Skip for now' }))
  await heading('May we use your activity?')
  cleanup()
  open('/', { ...LEARNER, role: 'developer', consent: null })
  await heading('Welcome')
})

const HISTORY = '/me/history?page=1&page_size=20'
const SEARCHES = '/me/history/searches?page=1&page_size=20'
const past = (content_id: string, title: string | null, rest: object) => ({
  content_id,
  title,
  type: 'video',
  last_activity_at: '2026-12-11T10:00:00Z',
  progress: null,
  feedback: null,
  completion: null,
  pages_read: 0,
  events: 0,
  ...rest,
})

function historyAnswer(items: unknown[], total = items.length) {
  answers[`GET ${HISTORY}`] = { body: { items, total, page: 1, page_size: 20 } }
  answers[`GET ${SEARCHES}`] = { body: { items: [], total: 0, page: 1, page_size: 20 } }
}

test('consent can be changed on the data page', async () => {
  historyAnswer([])
  const user = open('/your-data', LEARNER)
  expect(await screen.findByText('Not allowed')).toBeTruthy()
  expect(await screen.findByText('Nothing is saved.')).toBeTruthy()
  answers['PUT /auth/me/consent'] = { body: { ...LEARNER, consent: true } }
  await user.click(screen.getByRole('button', { name: 'Allow' }))
  expect(await screen.findByText('Allowed')).toBeTruthy()
  answers['PUT /auth/me/consent'] = { body: LEARNER }
  await user.click(screen.getByRole('button', { name: 'Stop using my activity' }))
  expect(await screen.findByText('Not allowed')).toBeTruthy()
  const choices = sent('PUT', '/auth/me/consent').map((call) => call.body)
  expect(choices).toEqual([{ allow: true }, { allow: false }])
})

test('the history is described in words, and deleted after confirmation', async () => {
  const first = past('a', 'Sleep and memory', {
    progress: stopped(14),
    feedback: { ...NO_OPINION, rating: 4, like: false },
  })
  const second = past('b', null, { feedback: NO_OPINION })
  historyAnswer([first, second])
  const user = open('/your-data', LEARNER)
  expect(await screen.findByText('Stopped at 0:14 · Rated 4 out of 5 · Disliked')).toBeTruthy()
  expect(screen.getByText('No longer available')).toBeTruthy()
  expect(screen.getByText('Feedback removed')).toBeTruthy()

  const name = 'Delete Sleep and memory from your history'
  await user.click(screen.getByRole('button', { name }))
  await user.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(sent('DELETE', '/me/history/a')).toEqual([])
  answers['DELETE /me/history/a'] = { status: 204 }
  await user.click(screen.getByRole('button', { name }))
  historyAnswer([second])
  await user.click(screen.getByRole('button', { name: 'Delete' }))
  await waitFor(() => expect(screen.queryByText('Sleep and memory')).toBeNull())
  expect(document.activeElement?.textContent).toBe('Your history')

  await user.click(screen.getByRole('button', { name: 'Delete all history' }))
  await user.click(screen.getByRole('button', { name: 'Delete everything' }))
  expect((await screen.findByRole('alert')).textContent).toContain('cannot be reached')
  answers['DELETE /me/history'] = { status: 204 }
  historyAnswer([])
  await user.click(screen.getByRole('button', { name: 'Delete everything' }))
  expect(await screen.findByText('Nothing is saved.')).toBeTruthy()
})

test('deleting the account needs the password', async () => {
  historyAnswer([])
  const user = open('/your-data', LEARNER)
  await user.click(await screen.findByRole('button', { name: 'Delete my account' }))
  const confirm = screen.getByRole('button', { name: 'Delete my account for good' })
  await user.click(confirm)
  expect(screen.getByText('Enter your password.')).toBeTruthy()
  expect(sent('DELETE', '/auth/me')).toEqual([])
  answers['DELETE /auth/me'] = { status: 403 }
  await user.type(field('Your password'), 'wrong')
  await user.click(confirm)
  expect(await screen.findByText('Wrong password.')).toBeTruthy()
  expect(sent('DELETE', '/auth/me')[0]?.body).toEqual({ password: 'wrong' })
})

// Events

const eventsSent = () =>
  sent('POST', '/events/batch').flatMap(
    (call) => (call.body as { events: { type: string; value?: unknown }[] }).events,
  )
const leave = () => fireEvent(window, new Event('pagehide'))

test('with consent, what the learner does is recorded', async () => {
  const { watchTo, pause, video, user } = await openVideo(null, { ...LEARNER, consent: true })
  fireEvent.loadedMetadata(video)
  watchTo(3)
  fireEvent.seeking(video)
  video.currentTime = 20
  fireEvent.seeked(video)
  watchTo(22)
  pause()
  answers[`PUT ${VIDEO}/feedback`] = { body: { ...NO_OPINION, like: false } }
  await user.click(screen.getByRole('button', { name: 'Dislike' }))
  await waitFor(() => expect(pressed()).toBe('Dislike'))
  answers['POST /events/batch'] = { body: {} }
  leave()
  expect(eventsSent().map(({ type, value }) => [type, value])).toEqual([
    ['open', undefined],
    ['play', 0],
    ['heartbeat', [0, 3]],
    ['seek', 20],
    ['play', 20],
    ['heartbeat', [20, 22]],
    ['pause', 22],
    ['dislike', true],
  ])
})

test.each([false, null])('without consent (%s) nothing is recorded', async (consent) => {
  const role = consent === null ? 'developer' : 'learner'
  const { watchTo, pause } = await openVideo(null, { ...LEARNER, role, consent })
  watchTo(3)
  pause()
  leave()
  expect(eventsSent()).toEqual([])
})

test('searches are recorded when submitted, and shown with the data', async () => {
  catalogAnswers()
  answers['GET /contents?q=python&page=1&page_size=12'] = page([ITEM])
  const user = open('/catalog', { ...LEARNER, consent: true })
  await user.type(await screen.findByLabelText('Search by title'), ' python {Enter}')
  await screen.findByText(/1 result/)
  answers['POST /events/batch'] = { body: {} }
  leave()
  expect(eventsSent()).toMatchObject([{ type: 'search', value: 'python' }])
  cleanup()

  historyAnswer([past('a', 'Sleep', { events: 3, completion: 0.999, pages_read: 2 })])
  const body = { items: [{ id: 's', text: 'python', occurred_at: '2026-12-11T10:00:00Z' }] }
  answers[`GET ${SEARCHES}`] = { body: { ...body, total: 1, page: 1, page_size: 20 } }
  open('/your-data', LEARNER)
  expect(await screen.findByText('Watched 99% · Read 2 pages · 3 recorded actions')).toBeTruthy()
  expect(await screen.findByText(/python/)).toBeTruthy()
})

// Suggestions

const LIST = '7f0c1a52-0000-4000-8000-000000000001'
const OTHER_ID = '7f0c1a52-0000-4000-8000-00000000000b'
const suggested = (content: { id: string; title: string }, reason = 'Popular with learners') => ({
  content_id: content.id,
  score: 1,
  reason,
  content,
})
const TWO = [suggested(ITEM), suggested({ ...ITEM, id: OTHER_ID, title: 'Second' }, 'Often opened')]

/** What jsdom lacks: says which cards are on screen. */
function screenWatcher() {
  const watched = new Map<Element, (ratio: number) => void>()
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      elements: Element[] = []
      constructor(private callback: (entries: { intersectionRatio: number }[]) => void) {}
      observe(element: Element) {
        this.elements.push(element)
        watched.set(element, (intersectionRatio) => this.callback([{ intersectionRatio }]))
      }
      disconnect() {
        for (const element of this.elements) watched.delete(element)
      }
    },
  )
  return (title: string, ratio: number) => {
    const card = screen.getByRole('link', { name: title }).closest('li') as Element
    watched.get(card)?.(ratio)
  }
}
const pass = (ms: number) => new Promise((done) => setTimeout(done, ms))
const reported = () =>
  sent('POST', '/events/batch').flatMap(
    (call) =>
      (call.body as { events: { type: string; content_id: string; recommendation_id?: string }[] })
        .events,
  )

test('home suggests content, each with its reason', async () => {
  answers['GET /recommendations'] = suggestions(TWO)
  open('/', LEARNER)
  await heading('Recommended for you', 2)
  const card = (await screen.findByRole('link', { name: 'Second' })).closest('article')
  expect(card?.textContent).toContain('Often opened')
})

test('staff see the catalog, not personal suggestions', async () => {
  open('/', { ...LEARNER, role: 'admin' })
  await heading('Welcome')
  expect(screen.queryByText('Recommended for you')).toBeNull()
  expect(sent('GET', '/recommendations')).toEqual([])
})

test('suggestions that fail do not block the page, and can be tried again', async () => {
  answers['GET /contents?page_size=4'] = page([ITEM])
  answers['GET /recommendations'] = { status: 500 }
  const user = open('/', LEARNER)
  expect((await screen.findByRole('alert')).textContent).toContain('could not be loaded')
  await heading('New in the catalog', 2)
  expect(await screen.findByRole('link', { name: ITEM.title })).toBeTruthy()
  answers['GET /recommendations'] = suggestions([])
  await user.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText(/Nothing to suggest for now/)).toBeTruthy()
})

test('an item shows similar content, or nothing when there is none', async () => {
  answers[`GET ${VIDEO}/similar?limit=4`] = suggestions([TWO[1]])
  await openVideo(null)
  await heading('Similar content', 2)
  expect(await screen.findByRole('link', { name: 'Second' })).toBeTruthy()
  cleanup()
  delete answers[`GET ${VIDEO}/similar?limit=4`]
  await openVideo(null)
  await waitFor(() => expect(screen.queryByText('Loading suggestions…')).toBeNull())
  expect(screen.queryByText('Similar content')).toBeNull()
})

test('a card seen for a second and then opened is linked to what follows', async () => {
  const show = screenWatcher()
  answers['GET /recommendations'] = suggestions(TWO, LIST)
  answers[`GET ${VIDEO}`] = { body: { ...ITEM, transcript: null, progress: null } }
  answers[`PUT ${VIDEO}/feedback`] = { body: { ...NO_OPINION, like: true } }
  answers['POST /events/batch'] = { body: {} }
  const user = open('/', { ...LEARNER, consent: true })
  await screen.findByRole('link', { name: 'Second' })
  show(ITEM.title, 0.3) // not enough of it
  show('Second', 0.8)
  await pass(SEEN_AFTER_MS / 2)
  show('Second', 0) // scrolled past
  show(ITEM.title, 0.5)
  await pass(SEEN_AFTER_MS + 100)

  await user.click(screen.getByRole('link', { name: ITEM.title }))
  await user.click(await screen.findByRole('button', { name: 'Like' }))
  await waitFor(() => expect(pressed()).toBe('Like'))
  leave()
  const linked = { content_id: ITEM.id, recommendation_id: LIST }
  expect(reported()).toMatchObject([
    { type: 'impression', value: 1, ...linked },
    { type: 'click', value: 1, ...linked },
    { type: 'open', ...linked },
    { type: 'like', ...linked },
  ])
  expect(reported()).toHaveLength(4)
})

test('the same list reports a card once, and a direct visit is not linked', async () => {
  const show = screenWatcher()
  answers['GET /recommendations'] = suggestions([TWO[0]], LIST)
  answers[`GET ${VIDEO}`] = { body: { ...ITEM, transcript: null, progress: null } }
  answers['GET /contents?page_size=4'] = page([])
  catalogAnswers()
  answers['GET /contents?page=1&page_size=12'] = page([ITEM])
  answers['POST /events/batch'] = { body: {} }
  const user = open('/', { ...LEARNER, consent: true })
  for (let visit = 0; visit < 2; visit++) {
    const link = await screen.findByRole('link', { name: ITEM.title })
    show(ITEM.title, 1)
    await pass(SEEN_AFTER_MS + 100)
    await user.click(link)
    await heading(ITEM.title)
    await user.click(screen.getByRole('link', { name: 'Home' }))
  }
  await heading('Welcome')
  await user.click(screen.getByRole('link', { name: 'Catalog' }))
  await user.click(await screen.findByRole('link', { name: ITEM.title }))
  await heading(ITEM.title)
  leave()
  expect(sent('GET', '/recommendations')).toHaveLength(1)
  expect(reported().map((event) => [event.type, event.recommendation_id])).toEqual([
    ['impression', LIST],
    ['click', LIST],
    ['open', LIST],
    ['open', LIST],
    ['open', undefined],
  ])
})

test('without consent no suggestion is watched or linked', async () => {
  const observer = vi.fn()
  vi.stubGlobal('IntersectionObserver', observer)
  answers['GET /recommendations'] = suggestions(TWO)
  answers[`GET ${VIDEO}`] = { body: { ...ITEM, transcript: null, progress: null } }
  const user = open('/', LEARNER)
  await user.click(await screen.findByRole('link', { name: ITEM.title }))
  await heading(ITEM.title)
  leave()
  expect(observer).not.toHaveBeenCalled()
  expect(reported()).toEqual([])
})

test('an opinion refreshes the suggestions at the next visit only', async () => {
  answers['GET /recommendations'] = suggestions(TWO)
  answers[`GET ${VIDEO}`] = { body: { ...ITEM, transcript: null, progress: null } }
  answers[`GET ${VIDEO}/similar?limit=4`] = suggestions([TWO[1]])
  answers[`PUT ${VIDEO}/feedback`] = { body: { ...NO_OPINION, not_interested: true } }
  const user = open('/', LEARNER)
  await user.click(await screen.findByRole('link', { name: ITEM.title }))
  await screen.findByRole('link', { name: 'Second' })
  await user.click(screen.getByRole('button', { name: 'Not interested' }))
  await waitFor(() => expect(pressed()).toBe('Not interested'))
  expect(sent('GET', `${VIDEO}/similar?limit=4`)).toHaveLength(1)
  answers['GET /recommendations'] = suggestions([TWO[1]])
  await user.click(screen.getByRole('link', { name: 'Home' }))
  await waitFor(() => expect(sent('GET', '/recommendations')).toHaveLength(2))
  await waitFor(() => expect(screen.queryByRole('link', { name: ITEM.title })).toBeNull())
})

test('lists shown are part of the saved data, even when nothing was opened', async () => {
  historyAnswer([])
  Object.assign(answers[`GET ${HISTORY}`]?.body as object, { suggestion_lists: 3 })
  open('/your-data', LEARNER)
  expect(await screen.findByText(/3 lists of suggestions shown to you/)).toBeTruthy()
  expect(screen.queryByText('Nothing is saved.')).toBeNull()
  expect(screen.getByRole('button', { name: 'Delete all history' })).toBeTruthy()
})

// Users

const BOB = {
  id: '11111111-aaaa',
  email: 'bob@example.com',
  role: 'learner',
  created_at: '2026-12-01T10:00:00Z',
}
const userPage = (items: unknown[], total = items.length) => ({
  body: { items, total, page: 1, page_size: 20 },
})
const SEARCH_USERS = 'POST /admin/users/search'
const CHANGE_BOB = `PUT /admin/users/${BOB.id}/role`

test('an admin changes a role after confirming, and not their own', async () => {
  answers[SEARCH_USERS] = userPage([
    { ...BOB, id: ADMIN.id, email: ADMIN.email, role: 'admin' },
    BOB,
  ])
  answers[CHANGE_BOB] = { status: 409, body: { error: { message: 'Not now.' } } }
  const user = open('/admin/users', ADMIN)
  const role = await screen.findByLabelText<HTMLSelectElement>('Role of bob@example.com')
  expect(screen.queryByLabelText(`Role of ${ADMIN.email}`)).toBeNull()
  expect(screen.getByText(/Only another admin can change/)).toBeTruthy()

  await user.selectOptions(role, 'Admin')
  expect(screen.getByText(/to change your role\./)).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Cancel' }))
  expect([role.value, document.activeElement]).toEqual(['learner', role])
  expect(sent('PUT', `/admin/users/${BOB.id}/role`)).toEqual([])

  await user.selectOptions(role, 'Developer')
  await user.click(screen.getByRole('button', { name: 'Make developer' }))
  expect(await screen.findByText('Not now.')).toBeTruthy()

  answers[CHANGE_BOB] = { body: { ...BOB, role: 'developer' } }
  await user.click(screen.getByRole('button', { name: 'Make developer' }))
  expect(await screen.findByText(/Role changed/)).toBeTruthy()
  expect([role.value, document.activeElement]).toEqual(['developer', role])
  expect(sent('PUT', `/admin/users/${BOB.id}/role`).at(-1)?.body).toEqual({ role: 'developer' })
  expect(screen.queryByText('Not now.')).toBeNull()
})

test('users are searched without the email in any address', async () => {
  answers[SEARCH_USERS] = userPage([BOB], 21)
  const user = open('/admin/users', ADMIN)
  await user.click(await screen.findByRole('button', { name: 'Next' }))
  await screen.findByText(/Page 2 of 2/)
  answers[SEARCH_USERS] = userPage([])
  await user.type(field('Email'), ' bob@ {Enter}')
  expect(await screen.findByText('No account matches these filters.')).toBeTruthy()
  await user.selectOptions(field('Role'), 'Admin')
  await waitFor(() =>
    expect(sent('POST', '/admin/users/search').map((call) => call.body)).toEqual([
      { text: '', role: null, page: 1, page_size: 20 },
      { text: '', role: null, page: 2, page_size: 20 },
      { text: 'bob@', role: null, page: 1, page_size: 20 },
      { text: 'bob@', role: 'admin', page: 1, page_size: 20 },
    ]),
  )
})

test('the list of users can be asked again', async () => {
  answers[SEARCH_USERS] = { status: 500 }
  const user = open('/admin/users', ADMIN)
  const again = await screen.findByRole('button', { name: 'Try again' })
  answers[SEARCH_USERS] = userPage([BOB])
  await user.click(again)
  expect(await screen.findByText('bob@example.com')).toBeTruthy()
})
