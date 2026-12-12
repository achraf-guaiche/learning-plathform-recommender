import { expect, test } from '@playwright/test'
import { logIn, makePdf, PASSWORDS, publishContent } from './helpers'

const PAGES = ['First page', 'Second page', 'Third page']
// Every way out a script could try: none may work.
const SCRIPT = "app.alert('script'); this.getURL('http://localhost:8080/script'); this.print()"
let readable = ''
let damaged = ''

test.beforeAll(async ({ browser }) => {
  ;[readable, damaged] = (await publishContent(browser, [
    { title: 'Readable document', type: 'pdf', file: makePdf(PAGES, SCRIPT.replace(/[()]/g, '\\$&')) },
    { title: 'Damaged document', type: 'pdf', file: Buffer.from(`%PDF-1.7\n${'x'.repeat(5000)}`) },
  ])) as [string, string]
})

test.beforeEach(async ({ page }) => {
  // An existing account: registrations are limited to 10 an hour for each address.
  await logIn(page, 'developer@example.com', PASSWORDS.developer)
  await expect(page.getByRole('button', { name: 'Log out' })).toBeVisible()
})

test('every page can be read with the keyboard, and no script runs', async ({ page }) => {
  const problems: string[] = []
  page.on('dialog', (dialog) => {
    problems.push(`dialog: ${dialog.message()}`)
    void dialog.dismiss()
  })
  page.on('popup', () => problems.push('popup'))
  page.on('request', (request) => {
    if (/\/script$|quickjs|sandbox/.test(request.url())) problems.push(request.url())
  })
  page.on('pageerror', (error) => problems.push(String(error)))

  await page.goto(`/contents/${readable}`)
  const document = page.getByRole('region', { name: 'Document' })
  await expect(document.getByText('First page', { exact: true })).toBeAttached()
  // Really drawn: some pixels are dark.
  const dark = await document.locator('canvas').evaluate((canvas: HTMLCanvasElement) => {
    const data = canvas.getContext('2d')?.getImageData(0, 0, canvas.width, canvas.height / 4).data
    return data?.filter((value, i) => i % 4 === 0 && value < 100).length ?? 0
  })
  expect(dark).toBeGreaterThan(100)

  await page.getByRole('button', { name: 'Next' }).focus()
  await page.keyboard.press('Enter')
  await expect(document.getByText('Second page', { exact: true })).toBeAttached()
  await page.getByRole('textbox', { name: 'Page' }).focus()
  await page.keyboard.press('Control+A')
  await page.keyboard.type('3')
  await page.keyboard.press('Enter')
  await expect(document.getByText('Third page', { exact: true })).toBeAttached()
  await expect(page.getByRole('button', { name: 'Next' })).toBeDisabled()

  const before = (await document.locator('canvas').boundingBox())?.width ?? 0
  await page.getByRole('button', { name: 'Zoom in' }).focus()
  await page.keyboard.press('Enter')
  await expect
    .poll(async () => (await document.locator('canvas').boundingBox())?.width ?? 0)
    .toBeCloseTo(before * 1.25, 0)

  // The text can be selected, where it is drawn.
  await document.getByText('Third page', { exact: true }).click({ clickCount: 3 })
  expect(await page.evaluate(() => String(getSelection()))).toContain('Third page')
  expect(problems).toEqual([])
})

test('a damaged document says so', async ({ page }) => {
  await page.goto(`/contents/${damaged}`)
  await expect(page.getByText('This document is damaged and cannot be shown.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Next' })).toHaveCount(0)
})
