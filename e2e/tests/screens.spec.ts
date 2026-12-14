import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Browser } from '@playwright/test'
import { expectTitle, logIn, PASSWORDS, publishContent, register } from './helpers'

type Who = 'guest' | 'learner' | 'admin'

const SCREENS: [Who, string, string][] = [
  ['guest', '/login', 'Log in'],
  ['guest', '/register', 'Create an account'],
  ['guest', '/forgot-password', 'Reset your password'],
  ['guest', '/reset-password#token=x', 'Choose a new password'],
  ['learner', '/', 'Welcome'],
  ['learner', '/topics', 'Your topics'],
  ['learner', '/catalog', 'Catalog'],
  ['learner', '/catalog?q=nothing-matches-this', 'Catalog'],
  ['learner', '/contents/{item}', 'Screen check item'],
  ['learner', '/contents/{document}', 'Screen check document'],
  ['learner', '/your-data', 'Your data'],
  ['learner', '/consent', 'May we use your activity?'],
  ['learner', '/system', 'No access'],
  ['learner', '/nowhere', 'Page not found'],
  ['admin', '/system', 'System status'],
  ['admin', '/activity', 'Activity log'],
  ['admin', '/admin/users', 'Users'],
  ['admin', '/admin/contents', 'Contents'],
  ['admin', '/admin/contents/new', 'Add content'],
]

const sessions: Partial<Record<Who, string>> = {}

async function saveSession(browser: Browser, who: Who, start: (page: import('@playwright/test').Page) => Promise<void>) {
  const page = await browser.newPage()
  await start(page)
  sessions[who] = `/tmp/session-${who}.json`
  await page.context().storageState({ path: sessions[who] })
  await page.close()
}

test.beforeAll(async ({ browser }) => {
  const [item, document] = await publishContent(browser, [
    { title: 'Screen check item', type: 'video', tag_ids: ['history', 'design'] },
    { title: 'Screen check document', type: 'pdf', tag_ids: ['design'] },
  ])
  for (const screen of SCREENS) {
    screen[1] = screen[1].replace('{item}', item as string).replace('{document}', document as string)
  }
  await saveSession(browser, 'learner', async (page) => {
    // This setup runs again after each failure, and registrations are limited: one account for all.
    await logIn(page, 'e2e-screens@example.com', 'a long password')
    const answer = page.getByRole('button', { name: 'Log out' }).or(page.getByRole('alert'))
    await expect(answer.first()).toBeVisible()
    if (await page.getByRole('button', { name: 'Log out' }).isVisible()) return
    await register(page, 'e2e-screens@example.com', 'a long password')
    await page.getByLabel('History').check()
    await page.getByRole('button', { name: 'Save topics' }).click()
    await expectTitle(page, 'May we use your activity?')
    await page.getByRole('button', { name: 'No thanks' }).click()
    await expectTitle(page, 'Welcome')
  })
  await saveSession(browser, 'admin', async (page) => {
    await logIn(page, 'admin@example.com', PASSWORDS.admin)
    await expectTitle(page, 'Welcome')
  })
})

for (const colorScheme of ['light', 'dark'] as const) {
  for (const width of [375, 768, 1280]) {
    test(`${colorScheme} at ${width}px: no overflow, no accessibility problem`, async ({ browser }) => {
      const problems: string[] = []
      const left = [...SCREENS]
      const checkScreens = async () => {
        for (let screen = left.shift(); screen; screen = left.shift()) {
          const [who, path, title] = screen
          const context = await browser.newContext({
            viewport: { width, height: 800 },
            colorScheme,
            storageState: sessions[who],
          })
          // Asked once only: show the question again to this account.
          if (path === '/consent') {
            await context.route('**/auth/me', async (route) => {
              const response = await route.fetch()
              await route.fulfill({ response, json: { ...(await response.json()), consent: null } })
            })
          }
          const page = await context.newPage()
          await page.goto(path)
          await expectTitle(page, title)
          await page.waitForLoadState('networkidle')

          const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
          if (overflow > 0) problems.push(`${path}: ${overflow}px wider than the screen`)
          const { violations } = await new AxeBuilder({ page }).analyze()
          for (const v of violations) problems.push(`${who} ${path}: ${v.id} (${v.nodes.length})`)
          await context.close()
        }
      }
      // A few at a time: mostly waiting for pages.
      await Promise.all(Array.from({ length: 4 }, checkScreens))
      expect(problems).toEqual([])
    })
  }
}
