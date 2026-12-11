import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'
import { setSessionEndHandler } from './api/client'
import { type Account, setAccount } from './auth/account'

const LEARNER: Account = {
  id: '589ac6a7-603d-4f73-b905-cc52167c5c64',
  email: 'ada@example.com',
  role: 'learner',
  interests: [],
  onboarded: true,
  csrf_token: 'csrf-1',
}
const TOPICS = [
  { id: 'design', label: 'Design' },
  { id: 'history', label: 'History' },
]

type Call = { method: string; path: string; body: unknown; csrf: string | null }
type Answer = { status?: number; body?: unknown; headers?: Record<string, string> }

let calls: Call[]
let answers: Record<string, Answer>

beforeEach(() => {
  calls = []
  answers = { 'GET /auth/me': { status: 401 }, 'GET /topics': { body: TOPICS } }
  window.scrollTo = vi.fn()
  vi.stubGlobal('fetch', (url: string, init: RequestInit) => {
    const call = {
      method: init.method ?? 'GET',
      path: url.replace('/api/v1', ''),
      body: init.body ? JSON.parse(init.body as string) : undefined,
      csrf: new Headers(init.headers).get('x-csrf-token'),
    }
    calls.push(call)
    const answer = answers[`${call.method} ${call.path}`]
    if (!answer) return Promise.reject(new TypeError('offline'))
    const { status = 200, body = {}, headers } = answer
    return Promise.resolve(
      new Response(status === 204 ? null : JSON.stringify(body), { status, headers }),
    )
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  window.location.hash = ''
})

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

const heading = (name: string) => screen.findByRole('heading', { level: 1, name })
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
  ['learner', ['Home', 'Your topics']],
  ['developer', ['Home', 'System status']],
  ['admin', ['Home', 'System status', 'Contents', 'Activity log']],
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
