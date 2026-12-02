import { expect, expectAccessible, go, settingsTab, signIn, test } from './fixtures'

// The whole first-day journey, in order (one shared demo database): the setup wizard, categories,
// a preview scan of the intake folder, applying proposals, deciding a held movie, history,
// settings, status. Runs at 360 px and 1280 px.

test.describe.configure({ mode: 'serial' })

test('the setup wizard: test Radarr, pick the intake folder and the libraries, finish', async ({ page }) => {
  await signIn(page, { skipWizard: false })
  await expect(page.getByRole('heading', { name: 'Set up Triage' })).toBeVisible()
  await expectAccessible(page)
  await page.getByRole('button', { name: "Let's go" }).click()

  await expect(page.getByRole('heading', { name: 'Radarr' })).toBeVisible()
  await page.getByRole('button', { name: 'Test' }).click()
  await expect(page.getByText('Radarr (demo)')).toBeVisible()
  await expectAccessible(page)
  await page.getByRole('button', { name: 'Save and continue' }).click()

  await expect(page.getByRole('heading', { name: 'Intake folder' })).toBeVisible()
  await expect(page.getByRole('checkbox', { name: '/movies/Nouveaux' })).toBeChecked()
  await page.getByRole('button', { name: 'Save and continue' }).click()

  await expect(page.getByRole('heading', { name: 'Categories' })).toBeVisible()
  await page.getByRole('button', { name: 'Use this preset' }).click()
  await page.getByLabel('Library for Animation').selectOption('/movies/Dessins animés')
  await page.getByLabel('Library for Movies').selectOption('/movies/Films')
  await expectAccessible(page)
  await page.getByRole('button', { name: 'Save and continue' }).click()

  for (const optional of ['TMDB', 'Local AI']) {
    await expect(page.getByRole('heading', { name: optional })).toBeVisible()
    await page.getByRole('button', { name: 'Skip', exact: true }).click()
  }

  // the Plex matching part: Plex, Sonarr, the folder paths, what to do when Plex is wrong
  await expect(page.getByRole('heading', { name: 'Plex', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Test' }).click()
  await expect(page.getByText('Plex (demo)')).toBeVisible()
  await expect(page.getByRole('checkbox', { name: /Films/ })).toBeChecked()
  await expectAccessible(page)
  await page.getByRole('button', { name: 'Save and continue' }).click()
  await expect(page.getByRole('heading', { name: 'Sonarr' })).toBeVisible()
  await page.getByRole('button', { name: 'Skip', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Folder paths' })).toBeVisible()
  await expect(page.getByText(/Plex item found/).first()).toBeVisible()
  await expectAccessible(page)
  await page.getByRole('button', { name: 'Skip', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Corrections' })).toBeVisible()
  await page.getByRole('radio', { name: /Fix on click/ }).check()
  await expectAccessible(page)
  await page.getByRole('button', { name: 'Save and continue' }).click()

  for (const optional of ['Overseerr / Jellyseerr', 'Email']) {
    await expect(page.getByRole('heading', { name: optional })).toBeVisible()
    await page.getByRole('button', { name: 'Skip', exact: true }).click()
  }

  await expect(page.getByRole('heading', { name: 'Ready' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Plex matching' })).toContainText('Corrections')
  await expectAccessible(page)
  await page.getByLabel(/Scan \/movies\/Nouveaux now/).uncheck()
  await page.getByLabel('Check the library in Plex now').uncheck()
  await page.getByRole('button', { name: 'Finish' }).click()
  await expect(page.getByRole('heading', { name: 'Latest decisions' })).toBeVisible()
  await expectAccessible(page)
})

test('categories from the preset, libraries picked', async ({ page }) => {
  await signIn(page)
  await go(page, 'Categories')
  const preset = page.getByRole('button', { name: 'Use this preset' })
  await expect(preset.or(page.getByText('/movies/Films'))).toBeVisible()
  if (await preset.isVisible()) {
    await preset.click()
    await expect(page.getByRole('heading', { name: 'Animation', exact: true })).toBeVisible()
    for (const [name, folder] of [
      ['Animation', '/movies/Dessins animés'],
      ['Movies', '/movies/Films'],
    ] as const) {
      const card = page.locator('section').filter({ has: page.getByRole('heading', { name, exact: true }) })
      await card.getByRole('button', { name: 'Edit' }).click()
      await page.getByRole('dialog').getByLabel('Library').selectOption(folder)
      await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
      await expect(page.getByRole('dialog')).toBeHidden()
    }
  }
  await expect(page.getByText('/movies/Films')).toBeVisible()
  await expectAccessible(page)
})

test('a check of a library shows its gaps, moves nothing, and keeps them out of the review', async ({
  page,
}) => {
  await signIn(page)
  await go(page, 'Check')
  await expect(page.getByRole('switch', { name: /Respect locks/ })).toBeChecked()
  await page.getByLabel('Folder to scan').selectOption('/movies/Films')
  await page.getByRole('button', { name: 'Start the scan' }).click()
  await expect(page.getByText(/^Finished/)).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('tab', { name: /^Gaps \(1\)/ })).toBeVisible()
  await expect(page.getByText('Spirited Away')).toBeVisible()
  // where it is, and where Triage would send it
  const gap = page.getByRole('listitem').filter({ hasText: 'Spirited Away' })
  await expect(gap.getByText('Movies').first()).toBeVisible()
  await expect(gap.getByText('Animation').first()).toBeVisible()
  // the slider starts on Triage's choice; back on its own library, the movie stays
  const slider = gap.getByRole('slider', { name: 'Library chosen' })
  await expect(slider).toHaveAttribute('aria-valuetext', 'Animation')
  await expect(gap.getByRole('button', { name: 'Send to Animation' })).toBeVisible()
  await slider.press('Home')
  if ((await slider.getAttribute('aria-valuetext')) === 'Animation') await slider.press('End')
  await expect(slider).toHaveAttribute('aria-valuetext', 'Stay in Movies')
  await expect(gap.getByRole('button', { name: 'Leave it there' })).toBeVisible()
  await expectAccessible(page)
  await page.getByRole('tab', { name: /^In place/ }).click()
  await expect(page.getByRole('tab', { name: /^In place/ })).toHaveAttribute('aria-selected', 'true')
  await go(page, 'Review')
  await expect(page.getByText('Spirited Away')).toHaveCount(0)
})

test('a finished check can be deleted, after a confirmation', async ({ page }) => {
  await signIn(page)
  await go(page, 'Check')
  await page.getByLabel('Folder to scan').selectOption('/movies/Films')
  await page.getByRole('button', { name: 'Start the scan' }).click()
  await expect(page.getByText(/^Finished/)).toBeVisible({ timeout: 20_000 })
  const scans = async () => (await (await page.request.get('/api/v1/scans')).json()).length
  const before = await scans()
  await page.getByRole('button', { name: 'Delete this check' }).click()
  const dialog = page.getByRole('dialog', { name: 'Delete the check of /movies/Films?' })
  await expect(dialog).toBeVisible()
  await expectAccessible(page)
  await dialog.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(page.getByText('Check deleted')).toBeVisible()
  await expect.poll(scans).toBe(before - 1)
})

test('decide all, and analyze with a choice of scope', async ({ page }) => {
  await signIn(page)
  await go(page, 'Review')
  await page.getByRole('button', { name: 'Decide all…' }).click()
  const dialog = page.getByRole('dialog')
  const roger = dialog.getByRole('group', { name: /Who Framed Roger Rabbit/ })
  await expect(roger.getByRole('radio', { name: 'Later' })).toBeChecked()
  await dialog.getByRole('button', { name: 'Best guess everywhere' }).click()
  await expect(roger.getByRole('radio', { name: 'Later' })).not.toBeChecked()
  await expectAccessible(page)
  await dialog.getByRole('button', { name: 'Cancel' }).click()

  await page.getByRole('button', { name: 'Analyze…' }).click()
  await page
    .getByRole('dialog')
    .getByLabel(/New only/)
    .check()
  await expect(page.getByRole('dialog').getByRole('button', { name: /^Analyze \d+ movies?$/ })).toBeVisible()
  await expectAccessible(page)
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click()
})

test('the review queue: apply the confident proposals, decide a held movie', async ({ page }) => {
  await signIn(page)
  await go(page, 'Review')
  await page.getByRole('tab', { name: /Proposals/ }).click()
  await page.getByRole('button', { name: 'Apply the confident proposals' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByText(/being moved/)).toBeVisible()

  await page.getByRole('tab', { name: /To decide/ }).click()
  const held = page.getByRole('listitem').filter({ hasText: 'Who Framed Roger Rabbit' }).first()
  await expect(held).toBeVisible()
  // the slider starts in the intake folder or on Triage's best guess; walk it to Animation
  const slider = held.getByRole('slider', { name: 'Library chosen' })
  await slider.press('Home')
  await expect(slider).toHaveAttribute('aria-valuetext', /Stay in/)
  await expect(held.getByRole('button', { name: 'Leave in intake' })).toBeVisible()
  for (let i = 0; i < 5 && (await slider.getAttribute('aria-valuetext')) !== 'Animation'; i++)
    await slider.press('ArrowRight')
  await held.getByRole('button', { name: 'Send to Animation' }).click()
  await expect(page.getByText('Done')).toBeVisible()
  await expectAccessible(page)
})

test('history shows the moves and a decision explains itself', async ({ page }) => {
  await signIn(page)
  await go(page, 'History')
  await page.getByText('Toy Story').first().click()
  await expect(page.getByRole('heading', { name: /Toy Story/ })).toBeVisible()
  await expect(page.getByText('Metadata (facts)')).toBeVisible()
  // the media sheet, the same block as on a Plex problem's page (#45)
  await expect(page.getByRole('heading', { name: 'Media sheet' })).toBeVisible()
  await expect(page.getByText('Local AI (interpretation)')).toBeVisible()
  await expectAccessible(page)
  await page.getByRole('button', { name: 'Analyze' }).click()
  await expect(page.getByText("Analyzed with today's rules")).toBeVisible()
})

test('a movie decided by hand is locked, and the lock can be removed', async ({ page }) => {
  await signIn(page)
  await go(page, 'History')
  const roger = page.getByRole('listitem').filter({ hasText: 'Who Framed Roger Rabbit' }).first()
  // locked once the move is done: the list is read again until then
  await expect(async () => {
    await page.reload()
    await expect(roger.getByRole('img', { name: /Locked in/ })).toBeVisible({ timeout: 2_000 })
  }).toPass({ timeout: 20_000 })
  await roger.click()
  await page.getByRole('button', { name: /Locked in/ }).click()
  await page.getByRole('button', { name: 'Unlock' }).click()
  await expect(page.getByText(/Lock removed/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Unlock' })).toHaveCount(0)
})

test('the dashboard chart: sorted, by category, analysed', async ({ page }) => {
  await signIn(page)
  await page.goto('/')
  const chart = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Last 30 days' }) })
  await chart.getByRole('button', { name: 'By category' }).click()
  await expect(chart.getByText(/movies? sorted into \d+ categor/)).toBeVisible()
  await chart.getByRole('button', { name: 'Analysed' }).click()
  await expect(chart.getByText(/analysed · \d+ % sure/)).toBeVisible()
  await expect(chart.getByRole('listitem').filter({ hasText: /^ ?In doubt$/ })).toBeVisible()
  await expectAccessible(page)
})

test('undo moves: the list first, then every movie goes back', async ({ page }) => {
  await signIn(page)
  await go(page, 'History')
  await page.getByRole('button', { name: 'Undo moves…' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Moves made').selectOption('all')
  await expect(dialog.getByText('Toy Story')).toBeVisible()
  await expectAccessible(page)
  await dialog.getByRole('button', { name: /^Undo \d+ moves?$/ }).click()
  await expect(page.getByText(/going back/)).toBeVisible()
})

test('the activity page shows the last analyses step by step', async ({ page }) => {
  await signIn(page)
  await page.goto('/activity')
  await expect(page.getByRole('heading', { name: 'Last jobs' })).toBeVisible()
  await expect(page.getByText('Classify a movie').first()).toBeVisible()
  await expect(page.getByText('Rules').first()).toBeVisible()
  await expectAccessible(page)
})

test('the activity page stops a check, the analyses, or everything; moves go through', async ({ page }) => {
  const started = new Date().toISOString()
  const stops: unknown[] = []
  await page.route('**/api/v1/activity', (route) =>
    route.fulfill({
      json: {
        running: {
          id: 7,
          kind: 'scan_movie',
          title: 'Heat',
          radarr_id: 10,
          started_at: started,
          finished_at: null,
          outcome: null,
          decision_id: null,
          error: null,
          retry: false,
          scan_id: 2,
          stoppable: true,
          steps: [{ name: 'ai', state: 'running', detail: null, ms: null }],
        },
        run: { started_at: started, finished_at: null, done: 3, failed: 0, pending: 6 },
        recent: [],
        queue: [
          { kind: 'scan', scan_id: 2, folder: '/movies/Films', count: 4, stoppable: true },
          { kind: 'classify', scan_id: null, folder: null, count: 1, stoppable: true },
          { kind: 'move', scan_id: null, folder: null, count: 1, stoppable: false },
        ],
      },
    }),
  )
  await page.route('**/api/v1/activity/stop', (route) => {
    stops.push(route.request().postDataJSON())
    return route.fulfill({ json: { stopped: 5 } })
  })
  await signIn(page)
  await page.goto('/activity')
  const waiting = page.getByRole('listitem').filter({ hasText: 'Check of /movies/Films' })
  await expect(waiting).toContainText('4 waiting')
  await expect(page.getByRole('listitem').filter({ hasText: 'Moves' })).toContainText('always goes through')
  await expect(page.getByRole('listitem').filter({ hasText: 'Moves' }).getByRole('button')).toHaveCount(0)
  await expectAccessible(page)

  await waiting.getByRole('button', { name: 'Stop' }).click()
  await expect(page.getByText('5 tasks stopped')).toBeVisible()
  await page.getByRole('button', { name: 'Stop all' }).click()
  expect(stops).toEqual([{ kind: 'scan', scan_id: 2 }, { kind: 'all' }])
})

test('the AI model is picked from the installed ones, once the address answers', async ({ page }) => {
  await page.route('**/api/v1/settings/test/ollama', (route) =>
    route.fulfill({
      json: { ok: true, detail: '2 models', latency_ms: 4, models: ['gpt-oss:20b', 'qwen3:8b'] },
    }),
  )
  await signIn(page)
  await go(page, 'Settings')
  await settingsTab(page, 'Movie sorting')
  const ai = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Local AI (Ollama)' }) })
  const model = ai.getByLabel('Model')
  await expect(model).toBeDisabled()
  await expect(model).toHaveValue('')
  await expect(model.locator('option').first()).toHaveText('Test the connection to list the models')

  await ai.getByLabel('Address').fill('http://ollama.lan:11434')
  await ai.getByRole('button', { name: 'Test' }).click()
  await expect(model).toBeEnabled()
  await model.selectOption('gpt-oss:20b')
  await expect(model).toHaveValue('gpt-oss:20b')
  await expectAccessible(page)

  // another address: its models are unknown until it is tested
  await ai.getByLabel('Address').fill('http://other:11434')
  await expect(model).toBeDisabled()
})

test('the AI thinks before its verdict only once the owner turns it on', async ({ page }) => {
  await signIn(page)
  await go(page, 'Settings')
  await settingsTab(page, 'Movie sorting')
  const ai = () =>
    page.locator('section').filter({ has: page.getByRole('heading', { name: 'Local AI (Ollama)' }) })
  const thinking = () => ai().getByRole('switch', { name: 'Think before answering' })
  const saveAndReload = async () => {
    await ai().getByRole('button', { name: 'Save' }).click()
    await expect(page.getByText('Saved')).toBeVisible()
    await page.reload()
  }
  await expect(thinking()).not.toBeChecked()
  await thinking().click()
  await saveAndReload()
  await expect(thinking()).toBeChecked()
  await expectAccessible(page)
  // back to the short verdict: the demo data is shared with the other project's run
  await thinking().click()
  await saveAndReload()
  await expect(thinking()).not.toBeChecked()
})

test('the AI instructions start from the default, can be rewritten and restored', async ({ page }) => {
  await signIn(page)
  await go(page, 'Settings')
  await settingsTab(page, 'Movie sorting')
  const ai = () =>
    page.locator('section').filter({ has: page.getByRole('heading', { name: 'Local AI (Ollama)' }) })
  const text = () => ai().getByLabel('AI instructions')
  const reset = () => ai().getByRole('button', { name: 'Restore the default instructions' })
  const saveAndReload = async () => {
    await ai().getByRole('button', { name: 'Save' }).click()
    await expect(page.getByText('Saved')).toBeVisible()
    await page.reload()
  }
  await expect(text()).toHaveValue(/You sort movies into a home media library/)
  await expect(reset()).toBeDisabled()
  await text().fill('Sort my movies, explain in {language}.')
  await saveAndReload()
  await expect(text()).toHaveValue('Sort my movies, explain in {language}.')
  await expectAccessible(page)
  // back to the default: the demo data is shared with the other project's run
  await reset().click()
  await expect(text()).toHaveValue(/You sort movies into a home media library/)
  await saveAndReload()
  await expect(reset()).toBeDisabled()
})

test('settings and status pages', async ({ page }) => {
  await signIn(page)
  await go(page, 'Settings')
  await expect(page.getByRole('heading', { name: 'Mode' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Sign out' }).last()).toBeVisible()
  await expectAccessible(page)
  await settingsTab(page, 'Connections')
  await page.getByRole('button', { name: 'Test' }).first().click()
  await expect(page.getByText('Radarr (demo)')).toBeVisible()
  await settingsTab(page, 'Movie sorting')
  await page.getByRole('button', { name: 'Refresh folders' }).click()
  await expect(page.getByText('Radarr folders refreshed: 3 folders')).toBeVisible()
  await expectAccessible(page)
  await go(page, 'Status')
  await expect(page.getByText('Radarr (demo)')).toBeVisible()
  await expectAccessible(page)
})
