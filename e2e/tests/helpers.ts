import { type Browser, expect, type Page } from '@playwright/test'

export const PASSWORDS = {
  learner: process.env.SEED_LEARNER_PASSWORD ?? '',
  admin: process.env.SEED_ADMIN_PASSWORD ?? '',
  developer: process.env.SEED_DEVELOPER_PASSWORD ?? '',
}

const MAIL = 'http://mailpit:8025/api/v1'

export function uniqueEmail(name: string) {
  return `e2e-${name}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`
}

export async function expectTitle(page: Page, title: string) {
  await expect(page.getByRole('heading', { level: 1, name: title, exact: true })).toBeVisible()
}

export async function fillLogin(page: Page, email: string, password: string) {
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
}

export async function logIn(page: Page, email: string, password: string) {
  await page.goto('/login')
  await fillLogin(page, email, password)
  await page.getByRole('button', { name: 'Log in' }).click()
}

export async function register(page: Page, email: string, password: string) {
  await page.goto('/register')
  await fillLogin(page, email, password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expectTitle(page, 'What would you like to learn?')
}

/** The link in the latest email sent to this address. */
export async function linkSentTo(email: string): Promise<string> {
  let link = ''
  await expect(async () => {
    const query = encodeURIComponent(`to:"${email}"`)
    const found = await (await fetch(`${MAIL}/search?query=${query}`)).json()
    const id = found.messages?.[0]?.ID
    expect(id).toBeTruthy()
    const message = await (await fetch(`${MAIL}/message/${id}`)).json()
    link = message.Text.match(/http\S+/)[0]
  }).toPass({ timeout: 20_000 })
  // The email uses the public address; the tests reach the same page here.
  return link.replace(/^http:\/\/[^/]+/, '')
}

// Real file headers: an MP4 starts with an "ftyp" box, a PDF with "%PDF-".
export const FILES = {
  video: Buffer.concat([
    Buffer.from('000000186674797069736f6d0000020069736f6d69736f32000000086d646174', 'hex'),
    Buffer.alloc(4096, 7),
  ]),
  pdf: Buffer.from('%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<<>>\n%%EOF\n'),
}

type NewContent = {
  title: string
  type: 'video' | 'pdf'
  level?: string
  language?: string
  category_id?: string
  tag_ids?: string[]
}

/** Publishes content through the admin API, in a page of its own. Returns its id. */
export async function publishContent(browser: Browser, contents: NewContent[]): Promise<string[]> {
  const page = await browser.newPage()
  await logIn(page, 'admin@example.com', PASSWORDS.admin)
  await expectTitle(page, 'Welcome')
  const { csrf_token: csrf } = await (await page.request.get('/api/v1/auth/me')).json()
  const headers = { 'X-CSRF-Token': csrf }
  const ids = []
  for (const content of contents) {
    const created = await page.request.post('/api/v1/admin/contents', {
      headers,
      data: {
        level: 'beginner',
        language: 'en',
        category_id: 'computer-science',
        tag_ids: [],
        description: 'Created by the browser tests.',
        ...content,
      },
    })
    expect(created.status()).toBe(201)
    const { id } = await created.json()
    const path = `/api/v1/admin/contents/${id}`
    const uploaded = await page.request.put(`${path}/file`, {
      headers: { ...headers, 'Content-Type': 'application/octet-stream' },
      data: FILES[content.type],
    })
    expect(uploaded.status()).toBe(200)
    expect((await page.request.post(`${path}/publish`, { headers })).status()).toBe(200)
    ids.push(id)
  }
  await page.close()
  return ids
}
