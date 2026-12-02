import { expect, expectAccessible, go, settingsTab, signIn, test } from './fixtures'

// The Plex tab (US1) against the demo's Plex: Heat is matched to another film, The Office (US) to
// the UK series. The list shows them first, and a line opens the check's page. Runs at 360 px and
// 1280 px, in English and in French.

test.describe.configure({ mode: 'serial' })

test('the Plex tab lists a wrong match and opens its page', async ({ page }) => {
  await signIn(page)
  await go(page, 'Plex')
  await expect(page.getByRole('heading', { name: 'To settle', level: 1 })).toBeVisible()
  // a line like the sorting queue's: the way from Plex's title to Radarr's, the decision under it
  const heatLink = page.getByRole('link', { name: /Heat · 1995/ })
  const heat = page.getByRole('listitem').filter({ has: heatLink })
  await expect(heat).toBeVisible({ timeout: 20_000 })
  await expect(heat).toContainText('Plex: Heat (1986)') // the chips name the apps, titles for screen readers
  await expect(heat).toContainText('83 %') // how sure, on the side Plex is wrong too
  await expect(heat.getByRole('slider', { name: 'What to fix' })).toHaveAttribute(
    'aria-valuetext',
    'Radarr · Heat (1995)',
  )
  await expect(heat.getByRole('button', { name: 'Fix Plex' })).toBeVisible()
  const office = page
    .getByRole('listitem')
    .filter({ has: page.getByRole('link', { name: /The Office \(US\) · 2005/ }) })
  await expect(office.getByRole('button', { name: 'Fix Plex' })).toBeVisible({ timeout: 20_000 })
  // correct matches are counted, never listed
  await expect(page.getByRole('link', { name: /Toy Story/ })).toHaveCount(0)
  await expect(page.getByText(/correctly matched/)).toBeVisible()
  await expectAccessible(page)

  await heatLink.click()
  await expect(page).toHaveURL(/\/plex\/checks\/\d+$/)
  await expect(page.getByRole('heading', { name: 'Heat (1995)', level: 1 })).toBeVisible()
  await expect(page.getByText('Plex picked the wrong title')).toBeVisible()
  // why, like a movie's scores: each piece of evidence a chip on the side it speaks against
  await expect(page.getByText(/Radarr's length \(2 h 50\)/)).toBeVisible()
  // under the decision, the media sheet of the title the line points at (#45)
  await expect(page.getByRole('heading', { name: 'Media sheet' })).toBeVisible()
  // what Seerr says: the household asked for Radarr's title, and Seerr has no Plex link for it
  await expect(page.getByText('Requested in Seerr', { exact: false }).first()).toBeVisible()
  await expect(page.getByText(/Available, no Plex link/)).toBeVisible()
  // the whole chain: the Seerr request, Radarr's title, Plex's
  const request = page.getByRole('region', { name: 'Seerr request' })
  await expect(request).toBeVisible()
  await expect(request).toContainText('Radarr has it')
  await expect(request).toContainText(/Requested by/)
  await expect(page.getByRole('region', { name: 'Radarr' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Plex', exact: true })).toBeVisible()
  await page.getByText('What was compared').click()
  await expect(page.getByRole('table')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Plex', exact: true })).toHaveAttribute('href', /plex\.demo/)
  await expect(page.getByRole('button', { name: 'Check again' })).toBeVisible()
  await expectAccessible(page)
  await page.getByRole('link', { name: 'To settle' }).first().click()
  await expect(page).toHaveURL(/\/plex$/)

  // the filters: series only
  await page.getByRole('button', { name: 'Series', exact: true }).click()
  await expect(page.getByRole('link', { name: /The Office \(US\) · 2005/ })).toBeVisible()
  await expect(page.getByRole('link', { name: /Heat · 1995/ })).toHaveCount(0)
})

test('the dashboard counts the Plex problems, one tap from the tab', async ({ page }) => {
  await signIn(page)
  const card = page.getByRole('link', { name: /Plex problems to settle/ })
  await expect(card.first()).toBeVisible()
  // the matching part: how the library stands, what is left by kind, the corrections
  const matching = page
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: 'Matching', level: 2 }) })
  await expect(matching.getByText('Correctly matched')).toBeVisible()
  await expect(matching.getByRole('link', { name: /Wrong match/ })).toHaveAttribute(
    'href',
    /outcome=wrong_match/,
  )
  await expect(matching.getByRole('heading', { name: 'Latest corrections' })).toBeVisible()
  await expectAccessible(page)
})

test('the Plex tab in French', async ({ page }) => {
  await signIn(page)
  await page.addInitScript(() => localStorage.setItem('triage.locale', 'fr'))
  await page.goto('/plex')
  await expect(page.getByRole('heading', { name: 'À régler', level: 1 })).toBeVisible()
  const heatLink = page.getByRole('link', { name: /Heat · 1995/ })
  const heat = page.getByRole('listitem').filter({ has: heatLink })
  await expect(heat.getByRole('button', { name: 'Corriger Plex' })).toBeVisible()
  await expectAccessible(page)
  await heatLink.click()
  await expect(page.getByText("C'est Plex qui s'est trompé")).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Pourquoi' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Plex', exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Plex', exact: true })).toBeVisible()
  await expect(page.getByRole('slider', { name: "Ce qu'il faut corriger" })).toBeVisible()
  await expectAccessible(page)
})

test('the navigation groups the sorting, the Plex and the activity pages', async ({ page }) => {
  await signIn(page)
  await go(page, 'Matching check')
  await expect(page.getByRole('heading', { name: 'Check the library', level: 1 })).toBeVisible()
  await expectAccessible(page)
  await go(page, 'Check')
  await expect(page.getByRole('heading', { name: 'Check', exact: true })).toBeVisible()
  await go(page, 'History')
  await expect(
    page.getByRole('navigation', { name: 'Activity: pages' }).getByRole('link', { name: 'Now' }),
  ).toBeVisible()
  await expectAccessible(page)
  await go(page, 'Status')
  await expect(page.getByRole('heading', { name: 'Status' })).toBeVisible()
})

test('the Plex settings: connection, libraries, mappings with their preview', async ({ page }) => {
  await signIn(page)
  // the address of before the settings tabs leads to the Plex tab
  await page.goto('/settings#plex-match-check')
  await expect(page).toHaveURL(/\/settings\/plex$/)
  await expect(page.getByRole('heading', { name: 'Match check' })).toBeVisible()
  const mappings = page
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: 'Path mappings' }) })
  await expect(mappings.getByText(/Plex item found/).first()).toBeVisible()
  await expectAccessible(page)

  await settingsTab(page, 'Connections')
  const plex = page
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: 'Plex', exact: true }) })
  await plex.getByRole('button', { name: 'Test' }).click()
  await expect(plex.getByText('Plex (demo)')).toBeVisible()
  await expect(plex.getByRole('checkbox', { name: /Films/ })).toBeVisible()
  await expectAccessible(page)
})

test('a wrong match is fixed in one tap, shows in the history, and is undone', async ({ page }) => {
  await signIn(page)
  await go(page, 'Plex')
  await page.getByRole('link', { name: /Heat · 1995/ }).click()
  await expect(page).toHaveURL(/\/plex\/checks\/\d+$/)
  // the choice line: in the middle the wrong side (Plex's title), toward the right the title it
  // should take, then Search…; Do nothing on the left. The thumb starts on the right title.
  const line = page.getByRole('slider', { name: 'What to fix', exact: true })
  await expect(line).toHaveAttribute('aria-valuetext', 'Heat (1995)')
  await expectAccessible(page)
  await line.press('ArrowLeft') // the wrong side itself: nothing to confirm
  await expect(line).toHaveAttribute('aria-valuetext', 'Plex · Heat (1986)')
  // the evidence can be wrong: the owner says Radarr is the wrong one, the line turns around
  await page.getByRole('button', { name: 'No, Radarr is the wrong one' }).click()
  await expect(line).toHaveAttribute('aria-valuetext', 'Plex · Heat (1986)')
  await expect(page.getByRole('button', { name: 'Fix Radarr' })).toBeVisible()
  await line.press('ArrowLeft')
  await expect(line).toHaveAttribute('aria-valuetext', 'Radarr · Heat (1995)')
  await page.getByRole('button', { name: 'No, Plex is the wrong one' }).click()
  await expect(line).toHaveAttribute('aria-valuetext', 'Heat (1995)')
  await line.press('ArrowLeft')
  await expect(line).toHaveAttribute('aria-valuetext', 'Plex · Heat (1986)')
  await line.press('ArrowLeft')
  await expect(line).toHaveAttribute('aria-valuetext', 'Do nothing')
  await expect(page.getByRole('button', { name: 'Leave as is' })).toBeVisible()
  // neither app right: search another title on TMDB (#46)
  await line.press('End')
  await expect(line).toHaveAttribute('aria-valuetext', 'Search…')
  await page.getByRole('button', { name: 'Search…' }).click()
  await expect(page.getByRole('dialog', { name: 'Define the right title' })).toBeVisible()
  await expectAccessible(page)
  await page.getByRole('button', { name: 'Close' }).click()
  await line.press('Home')
  await line.press('ArrowRight')
  await line.press('ArrowRight')
  await expect(line).toHaveAttribute('aria-valuetext', 'Heat (1995)')
  await page.getByRole('button', { name: 'Fix Plex' }).click()
  const done = page.getByRole('listitem').filter({ hasText: 'Heat (1986) → Heat (1995)' })
  await expect(done).toContainText('Corrected', { timeout: 20_000 })
  await expect(done).toContainText('corrected by you')

  await go(page, 'History')
  await page.getByLabel('Type').selectOption('matching')
  await expect(page).toHaveURL(/type=matching/)
  const row = page.getByRole('listitem').filter({ hasText: 'Plex: Heat (1986) → Heat (1995)' })
  await expect(row).toBeVisible()
  await expectAccessible(page)
  await row.getByRole('button', { name: 'Undo' }).click()
  await expect(row).toContainText('Undone', { timeout: 20_000 })
})

test('the library check lists the gaps and suggests the folder naming', async ({ page }) => {
  await signIn(page)
  await go(page, 'Matching check')
  await expect(page.getByText(/Radarr names the movie folders/)).toBeVisible()
  await page.getByLabel('Folder').selectOption('/movies/Films')
  await page.getByRole('button', { name: 'Start the check' }).click()
  const card = page.getByRole('list', { name: 'Checks of the library' }).getByRole('listitem').first()
  await expect(card).toContainText('Done', { timeout: 20_000 })
  await expectAccessible(page)
})
