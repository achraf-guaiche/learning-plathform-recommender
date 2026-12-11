import { expect, type Page } from '@playwright/test'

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
