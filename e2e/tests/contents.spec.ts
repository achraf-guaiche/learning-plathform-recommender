import AxeBuilder from '@axe-core/playwright'
import { type Browser, expect, type Page, test } from '@playwright/test'
import { expectTitle, logIn, PASSWORDS, register, uniqueEmail } from './helpers'

// Real file headers: an MP4 starts with an "ftyp" box.
const MP4 = Buffer.concat([
  Buffer.from('000000186674797069736f6d0000020069736f6d69736f32', 'hex'),
  Buffer.from('000000086d646174', 'hex'),
  Buffer.alloc(200_000, 7),
])
const PROGRAM = Buffer.concat([Buffer.from('4d5a90000300000004000000ffff0000', 'hex'), Buffer.alloc(512)])

async function learnerSees(browser: Browser, title: string): Promise<number> {
  const page = await browser.newPage()
  await register(page, uniqueEmail('catalog'), 'a long password')
  const response = await page.request.get(`/api/v1/contents?q=${encodeURIComponent(title)}`)
  const { total } = await response.json()
  await page.close()
  return total
}

async function chooseFile(page: Page, name: string, buffer: Buffer) {
  const chooser = page.waitForEvent('filechooser')
  await page.getByText(/Choose a file|Replace the file/).click()
  await (await chooser).setFiles({ name, mimeType: 'video/mp4', buffer })
}

test('an admin adds, publishes, hides and deletes a video', async ({ page, browser }) => {
  const title = `E2E video ${Date.now()}`
  await logIn(page, 'admin@example.com', PASSWORDS.admin)
  await expectTitle(page, 'Welcome')
  await page.getByRole('navigation').getByRole('link', { name: 'Contents' }).click()
  await expectTitle(page, 'Contents')
  await page.getByRole('link', { name: 'Add content' }).click()
  await expectTitle(page, 'Add content')

  await page.getByLabel('Title').fill(title)
  await page.getByLabel('Category').selectOption({ label: 'Computer science' })
  await page.getByLabel('Duration').fill('3:20')
  await page.getByLabel('Programming').check()
  await page.getByRole('button', { name: 'Save draft' }).click()
  await expectTitle(page, title)
  await expect(page.getByText('Draft saved. Now add its file.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Publish' })).toBeDisabled()

  // A program renamed .mp4 is refused by the server, whatever its name.
  await chooseFile(page, 'video.mp4', PROGRAM)
  await expect(page.getByRole('alert')).toContainText('This file is not an MP4 video.')

  await chooseFile(page, 'lesson.mp4', MP4)
  await expect(page.getByText('File uploaded.')).toBeVisible()
  await expect(page.getByText(/Video file attached, 19\d KB\./)).toBeVisible()

  const { violations } = await new AxeBuilder({ page }).analyze()
  expect(violations.map((v) => v.id)).toEqual([])

  await page.getByRole('button', { name: 'Publish' }).click()
  await expect(page.getByRole('heading', { name: 'Status: Published' })).toBeVisible()
  expect(await learnerSees(browser, title)).toBe(1)

  await page.getByRole('button', { name: 'Hide from learners' }).click()
  await expect(page.getByRole('heading', { name: 'Status: Hidden' })).toBeVisible()
  expect(await learnerSees(browser, title)).toBe(0)

  await page.getByRole('button', { name: 'Delete this content' }).click()
  await page.getByRole('button', { name: 'Delete for good' }).click()
  await expectTitle(page, 'Contents')
  await expect(page.getByRole('link', { name: title })).toHaveCount(0)

  await page.getByRole('navigation').getByRole('link', { name: 'Activity log' }).click()
  const rows = page.getByRole('row')
  await expect(rows.filter({ hasText: 'Content deleted' }).first()).toBeVisible()
  await expect(rows.filter({ hasText: 'Content hidden' }).first()).toBeVisible()
  await expect(rows.filter({ hasText: 'Content published' }).first()).toBeVisible()
})
