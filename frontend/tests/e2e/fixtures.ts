import AxeBuilder from '@axe-core/playwright'
import { test as base, expect, type Page } from '@playwright/test'

export const USER = { username: 'owner', password: 'correct horse battery' }

/** Opens Triage signed in (creating the owner account on the very first run). English interface.
 * Lands on the setup wizard while it has never been finished; `skipWizard` leaves it for the dashboard. */
export async function signIn(page: Page, { skipWizard = true } = {}) {
  await page.addInitScript(() => localStorage.setItem('triage.locale', 'en'))
  await page.goto('/')
  const setup = page.getByRole('heading', { name: 'Welcome to Triage' })
  const login = page.getByRole('heading', { name: 'Sign in' })
  const dashboard = page.getByRole('heading', { name: 'Dashboard' })
  const wizard = page.getByRole('heading', { name: 'Set up Triage' })
  await expect(setup.or(login).or(dashboard)).toBeVisible()
  if (await setup.isVisible()) {
    await page.getByLabel('Username').fill(USER.username)
    await page.getByLabel('Password', { exact: true }).fill(USER.password)
    await page.getByLabel('Confirm the password').fill(USER.password)
    await page.getByRole('button', { name: 'Create my account' }).click()
  } else if (await login.isVisible()) {
    await page.getByLabel('Username').fill(USER.username)
    await page.getByLabel('Password').fill(USER.password)
    await page.getByRole('button', { name: 'Sign in' }).click()
  }
  await expect(dashboard.or(wizard)).toBeVisible()
  if (skipWizard && (await wizard.isVisible())) {
    await page.getByRole('button', { name: 'Skip the setup' }).click()
    await expect(dashboard).toBeVisible()
  }
}

/** No serious or critical accessibility violation on the current page. */
export async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
  const serious = results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([])
}

/** The space a page belongs to on a phone (its bottom-bar tab), and the "More" page. */
const SPACE: Record<string, { tab: string; pages?: string }> = {
  Review: { tab: 'Sorting', pages: 'Movie sorting: pages' },
  Check: { tab: 'Sorting', pages: 'Movie sorting: pages' },
  History: { tab: 'Activity', pages: 'Activity: pages' },
  Categories: { tab: 'Sorting', pages: 'Movie sorting: pages' },
  Plex: { tab: 'Matching' },
  Naming: { tab: 'Matching', pages: 'Matching: pages' },
  Settings: { tab: 'More' },
  Status: { tab: 'More' },
}
/** The sidebar's name of a page, where it differs. */
const SIDEBAR: Record<string, string> = { Plex: 'Matches' }

export async function go(page: Page, label: string) {
  // The grouped sidebar on desktop; on a phone, the bottom bar's space, then the page's tab
  // (or the "More" page).
  const main = page.getByRole('navigation', { name: 'Main navigation' })
  const space = SPACE[label]
  if (await page.locator('aside').isVisible()) {
    // History lives behind Activity's tabs on every width
    const viaTab = space?.tab === 'Activity'
    await main
      .getByRole('link', { name: viaTab ? 'Activity' : (SIDEBAR[label] ?? label) })
      .first()
      .click()
    if (viaTab && space.pages) {
      await page.getByRole('navigation', { name: space.pages }).getByRole('link', { name: label }).click()
    }
    return
  }
  await main.getByRole('link', { name: space?.tab ?? label }).click()
  if (space?.tab === 'More') {
    await page.getByRole('main').getByRole('link', { name: label }).click()
  } else if (space?.pages) {
    await page.getByRole('navigation', { name: space.pages }).getByRole('link', { name: label }).click()
  }
}

/** One tab of the settings. */
export async function settingsTab(page: Page, label: string) {
  await page.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: label }).click()
}

export const test = base
export { expect }
