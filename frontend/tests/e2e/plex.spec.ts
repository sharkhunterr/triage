import { expect, expectAccessible, go, signIn, test } from './fixtures'

// The Plex tab (US1) against the demo's Plex: Heat is matched to another film, The Office (US) to
// the UK series. The list shows them first, and a line opens the check's sheet. Runs at 360 px and
// 1280 px, in English and in French.

test.describe.configure({ mode: 'serial' })

test('the Plex tab lists a wrong match and opens its sheet', async ({ page }) => {
  await signIn(page)
  await go(page, 'Plex')
  await expect(page.getByRole('heading', { name: 'Plex matches', level: 1 })).toBeVisible()
  const heat = page.getByRole('button', { name: /Heat \(1995\)/ })
  await expect(heat).toBeVisible({ timeout: 20_000 })
  await expect(heat).toContainText('Wrong match')
  await expect(heat).toContainText('Plex: Heat (1986)')
  await expect(page.getByRole('button', { name: /The Office \(US\) \(2005\)/ })).toContainText('Wrong match')
  // correct matches are counted, never listed
  await expect(page.getByRole('button', { name: /Toy Story/ })).toHaveCount(0)
  await expect(page.getByText(/correctly matched/)).toBeVisible()
  await expectAccessible(page)

  await heat.click()
  const sheet = page.getByRole('dialog')
  await expect(sheet.getByRole('heading', { name: 'Heat (1995)' })).toBeVisible()
  await expect(sheet.getByText('Expected (Radarr)')).toBeVisible()
  await expect(sheet.getByText('Plex shows', { exact: true })).toBeVisible()
  await expect(sheet.getByText(/another title than the one downloaded/)).toBeVisible()
  await expect(sheet.getByRole('link', { name: 'Open in Plex' })).toHaveAttribute('href', /plex\.demo/)
  await expect(sheet.getByRole('button', { name: 'Check again' })).toBeVisible()
  await expectAccessible(page)
  await sheet.getByRole('button', { name: 'Close' }).click()
  await expect(sheet).toBeHidden()

  // the filters: series only
  await page.getByRole('button', { name: 'Series', exact: true }).click()
  await expect(page.getByRole('button', { name: /The Office \(US\)/ })).toBeVisible()
  await expect(page.getByRole('button', { name: /Heat \(1995\)/ })).toHaveCount(0)
})

test('the dashboard counts the Plex problems, one tap from the tab', async ({ page }) => {
  await signIn(page)
  const card = page.getByRole('link', { name: /Plex problems to settle/ })
  await expect(card.first()).toBeVisible()
  await expectAccessible(page)
})

test('the Plex tab in French', async ({ page }) => {
  await signIn(page)
  await page.addInitScript(() => localStorage.setItem('triage.locale', 'fr'))
  await page.goto('/plex')
  await expect(page.getByRole('heading', { name: 'Correspondances Plex', level: 1 })).toBeVisible()
  const heat = page.getByRole('button', { name: /Heat \(1995\)/ })
  await expect(heat).toContainText('Mauvaise correspondance')
  await expectAccessible(page)
  await heat.click()
  const sheet = page.getByRole('dialog')
  await expect(sheet.getByText('Plex présente', { exact: true })).toBeVisible()
  await expect(sheet.getByRole('link', { name: 'Ouvrir dans Plex' })).toBeVisible()
  await expectAccessible(page)
})

test('the Plex settings: connection, libraries, mappings with their preview', async ({ page }) => {
  await signIn(page)
  await page.goto('/settings#plex-match-check')
  await expect(page.getByRole('heading', { name: 'Plex match check' })).toBeVisible()
  const plex = page
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: 'Plex', exact: true }) })
  await plex.getByRole('button', { name: 'Test' }).click()
  await expect(plex.getByText('Plex (demo)')).toBeVisible()
  await expect(plex.getByRole('checkbox', { name: /Films/ })).toBeVisible()
  const mappings = page
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: 'Path mappings' }) })
  await expect(mappings.getByText(/Plex item found/).first()).toBeVisible()
  await expectAccessible(page)
})
