import { readFileSync } from 'node:fs'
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

/** Chooses no topic and refuses tracking. */
export async function skipOnboarding(page: Page) {
  await page.getByRole('button', { name: 'Skip for now' }).click()
  await expectTitle(page, 'May we use your activity?')
  await page.getByRole('button', { name: 'No thanks' }).click()
  await expectTitle(page, 'Welcome')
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

/** A small valid PDF, one line of text per page. `script` runs on opening, in viewers that allow it. */
export function makePdf(pages: string[], script = ''): Buffer {
  const kids = pages.map((_, i) => `${4 + i * 2} 0 R`).join(' ')
  const action = script && ` /OpenAction << /S /JavaScript /JS (${script}) >>`
  const objects = [
    `<< /Type /Catalog /Pages 2 0 R${action} >>`,
    `<< /Type /Pages /Kids [${kids}] /Count ${pages.length} >>`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ...pages.flatMap((text, i) => {
      const drawing = `BT /F1 24 Tf 60 760 Td (${text}) Tj ET`
      return [
        `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents ${5 + i * 2} 0 R /Resources << /Font << /F1 3 0 R >> >> >>`,
        `<< /Length ${drawing.length} >>\nstream\n${drawing}\nendstream`,
      ]
    }),
  ]
  let file = '%PDF-1.7\n'
  const offsets = objects.map((object, i) => {
    const offset = file.length
    file += `${i + 1} 0 obj\n${object}\nendobj\n`
    return `${String(offset).padStart(10, '0')} 00000 n \n`
  })
  const size = objects.length + 1
  const table = `xref\n0 ${size}\n0000000000 65535 f \n${offsets.join('')}`
  return Buffer.from(
    `${file}${table}trailer\n<< /Size ${size} /Root 1 0 R >>\nstartxref\n${file.length}\n%%EOF\n`,
  )
}

// A real 20-second clip and a real document, so that they can be shown.
export const FILES = {
  video: readFileSync('fixtures/clip.mp4'),
  pdf: makePdf(['Page one', 'Page two', 'Page three']),
}

type NewContent = {
  title: string
  type: 'video' | 'pdf'
  level?: string
  language?: string
  category_id?: string
  tag_ids?: string[]
  /** In place of the usual file of this type. */
  file?: Buffer
}

/** Publishes content through the admin API, in a page of its own. Returns its id. */
export async function publishContent(browser: Browser, contents: NewContent[]): Promise<string[]> {
  const page = await browser.newPage()
  await logIn(page, 'admin@example.com', PASSWORDS.admin)
  await expectTitle(page, 'Welcome')
  const { csrf_token: csrf } = await (await page.request.get('/api/v1/auth/me')).json()
  const headers = { 'X-CSRF-Token': csrf }
  const ids = []
  for (const { file, ...content } of contents) {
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
      data: file ?? FILES[content.type],
    })
    expect(uploaded.status()).toBe(200)
    expect((await page.request.post(`${path}/publish`, { headers })).status()).toBe(200)
    ids.push(id)
  }
  await page.close()
  return ids
}
