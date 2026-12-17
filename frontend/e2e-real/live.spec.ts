import { expect, test, type Page } from '@playwright/test'
import { existsSync } from 'node:fs'
import { join } from 'node:path'

/*
 * Real end-to-end scenarios. Each tag needs the backend started in a given
 * configuration (docs/LIVE_MEETING_MVP.md). Nothing here is mocked except
 * test 4, which injects one 429 answer in the browser to check the UI's
 * handling (the real 429 is checked against the backend separately).
 */

const stateDir = process.env.E2E_STATE_DIR ?? 'test-results'
const statePath = (name: string) => join(stateDir, `${name}.json`)

async function startMeeting(page: Page, title: string, target?: string) {
  await page.goto('/meeting')
  if (target) await page.getByLabel('Translate to').selectOption(target)
  const notice = page.getByRole('region', { name: 'Privacy notice' })
  await expect(notice).toBeVisible()
  await notice.getByRole('checkbox').check()
  await page.getByLabel('Meeting title (optional)').fill(title)
  await page.getByRole('button', { name: 'Start recording' }).click()
  await expect(page.getByRole('button', { name: 'Pause' })).toBeVisible({ timeout: 20_000 })
}

async function endMeeting(page: Page) {
  await page.getByRole('button', { name: 'End meeting' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'End meeting' }).click()
  await expect(page.getByText('Meeting finished')).toBeVisible({ timeout: 90_000 })
}

const original = (page: Page) => page.getByRole('region', { name: 'Original · English' })
const translation = (page: Page) => page.getByRole('region', { name: 'Translation · Turkish' })
const summary = (page: Page) => page.getByRole('region', { name: 'Meeting summary' })

async function noFakeText(page: Page) {
  await expect(page.getByText(/MOCK|DEMO SUMMARY|\[MOCK/)).toHaveCount(0)
}

// ------------------------------------------------------------ config: local
test('@local 1 success: speech -> text -> translation -> end -> AI summary', async ({ page }) => {
  await startMeeting(page, 'E2E real meeting')
  await expect(page.getByRole('region', { name: 'Privacy notice' })).toHaveCount(0)
  await expect(original(page).locator('p[lang="en"]').first()).toBeVisible({ timeout: 60_000 })
  await expect(translation(page).locator('p[lang="tr"]').first()).toBeVisible({ timeout: 60_000 })
  await page.waitForTimeout(22_000) // about 30 s of speech in total: enough words for a summary
  await endMeeting(page)
  const en = (await original(page).locator('p[lang="en"]').allInnerTexts()).join(' ')
  const tr = (await translation(page).locator('p[lang="tr"]').allInnerTexts()).join(' ')
  expect(en.trim().length).toBeGreaterThan(10)
  expect(tr.trim().length).toBeGreaterThan(10)
  expect(tr).not.toBe(en)
  await expect(summary(page).getByText('AI-generated')).toBeVisible({ timeout: 180_000 })
  await expect(summary(page).getByText(/offline model on the server/)).toBeVisible()
  await noFakeText(page)
  console.log(`EN: ${en}\nTR: ${tr}\nSUMMARY: ${await summary(page).innerText()}`)
  await page.context().storageState({ path: statePath('after-success') })
})

test('@local 4 rate limit answer: message, retry, then text', async ({ page }) => {
  let injected = false
  await page.route('**/api/sessions/*/segments', async (route) => {
    if (!injected) {
      injected = true
      return route.fulfill({
        status: 429,
        headers: { 'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*', 'Retry-After': '5' },
        body: JSON.stringify({ error_code: 'RATE_LIMIT_EXCEEDED', message: 'Too many requests. Please retry later.' }),
      })
    }
    return route.continue()
  })
  await startMeeting(page, 'E2E rate limit')
  const row = original(page).getByText('Too many requests to the server, please wait a moment and retry.')
  await expect(row).toBeVisible({ timeout: 30_000 })
  await original(page).getByRole('button', { name: 'Retry' }).first().click()
  await expect(row).toHaveCount(0, { timeout: 60_000 })
  await expect(original(page).locator('article').first().locator('p[lang="en"]')).toBeVisible({ timeout: 60_000 })
  await endMeeting(page)
})

test('@local 9 refresh during recording: meeting kept, can be finished and summarised', async ({ page }) => {
  await startMeeting(page, 'E2E refresh')
  // Enough parts for a summary (a very short meeting is refused as too short).
  await expect(original(page).locator('p[lang="en"]').nth(3)).toBeVisible({ timeout: 90_000 })
  page.on('dialog', (d) => void d.accept())
  await page.reload()
  await expect(page.getByRole('button', { name: 'Start recording' })).toBeVisible()
  await page.goto('/history')
  await page.getByRole('link', { name: 'E2E refresh' }).click()
  await expect(page.getByText(/This meeting was not finished/)).toBeVisible()
  await expect(original(page).locator('p[lang="en"]').first()).toBeVisible()
  await page.getByRole('button', { name: 'Finish meeting' }).click()
  await summary(page).getByRole('button', { name: 'Generate summary' }).click()
  await expect(summary(page).getByText('AI-generated')).toBeVisible({ timeout: 180_000 })
  console.log(`REFRESH SUMMARY: ${await summary(page).innerText()}`)
})

// ------------------------------------------------- after a backend restart
test('@after-restart 2 restart: meeting, transcript and summary are still there', async ({ browser }) => {
  test.skip(!existsSync(statePath('after-success')), 'run @local first')
  const context = await browser.newContext({ storageState: statePath('after-success') })
  const page = await context.newPage()
  const posts: string[] = []
  page.on('request', (r) => r.method() === 'POST' && r.url().includes('/summary') && posts.push(r.url()))
  await page.goto('/history')
  await page.getByRole('link', { name: 'E2E real meeting' }).click()
  await expect(original(page).locator('p[lang="en"]').first()).toBeVisible({ timeout: 20_000 })
  await expect(translation(page).locator('p[lang="tr"]').first()).toBeVisible()
  await expect(summary(page).getByText('AI-generated')).toBeVisible()
  expect(posts).toEqual([]) // shown from the database, not generated again
  await context.close()
})

// --------------------------------------------------------- silent microphone
test('@silence 3 silence: quiet "no speech" parts, no invented text, honest summary failure', async ({ page }) => {
  await startMeeting(page, 'E2E silence')
  await expect(original(page).getByText('No speech detected').first()).toBeVisible({ timeout: 60_000 })
  await page.waitForTimeout(6_000)
  await endMeeting(page)
  await expect(original(page).locator('p[lang="en"]')).toHaveCount(0)
  await expect(summary(page).getByText(/no recognised speech to summarise/)).toBeVisible({ timeout: 60_000 })
  await expect(summary(page).getByRole('button', { name: /try again/i })).toHaveCount(0)
})

// ---------------------------------------------------- microphone denied
test('@nomic 6 microphone denied: clear message, no meeting created', async ({ page }) => {
  const created: string[] = []
  page.on('request', (r) => r.method() === 'POST' && r.url().endsWith('/api/sessions') && created.push(r.url()))
  await page.goto('/meeting')
  await page.getByRole('region', { name: 'Privacy notice' }).getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Start recording' }).click()
  await expect(page.getByText(/microphone access was blocked|permission/i).first()).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('button', { name: 'Start recording' })).toBeEnabled()
  expect(created).toEqual([])
})

// -------------------------------- config: ASR_PROVIDER=groq, no key, no fallback
test('@asr-nokey 5 missing key: clear configuration error, no fake text', async ({ page }) => {
  await page.goto('/meeting')
  await expect(page.getByRole('region', { name: 'Privacy notice' }).getByText(/uses Groq, a cloud service/)).toBeVisible()
  await startMeeting(page, 'E2E missing key')
  await expect(original(page).getByText('Speech recognition is not configured on the server.').first()).toBeVisible({ timeout: 60_000 })
  await expect(original(page).getByRole('button', { name: 'Retry' })).toHaveCount(0)
  await endMeeting(page)
  await expect(original(page).locator('p[lang="en"]')).toHaveCount(0)
  await noFakeText(page)
})

// ------------- config: ASR local, MT_PROVIDER=groq + SUMMARY_PROVIDER=groq, no key
test('@mt-nokey 7+8 translation and summary failures keep the speech and can be retried', async ({ page }) => {
  await startMeeting(page, 'E2E provider failures')
  // Enough speech for a summary attempt (shorter meetings are refused as too short).
  await expect(original(page).locator('p[lang="en"]').nth(4)).toBeVisible({ timeout: 90_000 })
  await expect(translation(page).getByText('Translation failed for this part.').first()).toBeVisible()
  await expect(translation(page).getByRole('button', { name: 'Retry' }).first()).toBeVisible()
  await expect(translation(page).locator('p[lang="tr"]')).toHaveCount(0)
  await endMeeting(page)
  await expect(summary(page).getByText('(SUMMARY_AUTH_FAILED)')).toBeVisible({ timeout: 60_000 })
  await expect(summary(page).getByText(/not configured on the server/)).toBeVisible()
  await expect(summary(page).getByRole('button', { name: /try again/i })).toBeVisible()
  await noFakeText(page)
  await page.context().storageState({ path: statePath('after-failures') })
})

// ------------------- config: local again (after the failures run): retry works
test('@retry-local 8b the failed summary is retried after the provider is fixed', async ({ browser }) => {
  test.skip(!existsSync(statePath('after-failures')), 'run @mt-nokey first')
  const context = await browser.newContext({ storageState: statePath('after-failures') })
  const page = await context.newPage()
  await page.goto('/history')
  await page.getByRole('link', { name: 'E2E provider failures' }).click()
  await expect(original(page).locator('p[lang="en"]').first()).toBeVisible({ timeout: 20_000 })
  await expect(translation(page).getByText('Translation failed for this part.').first()).toBeVisible()
  await expect(summary(page).getByText('(SUMMARY_AUTH_FAILED)')).toBeVisible()
  await summary(page).getByRole('button', { name: /try again/i }).click()
  await expect(summary(page).getByText('AI-generated')).toBeVisible({ timeout: 180_000 })
  await context.close()
})

// ------------------------------------------------------------ config: groq (key set)
async function speakAndEnd(page: Page, title: string, target?: string) {
  await startMeeting(page, title, target)
  await expect(original(page).locator('p[lang="en"]').first()).toBeVisible({ timeout: 60_000 })
  await page.waitForTimeout(25_000)
  await endMeeting(page)
}

test('@groq 11 intelligence: linked details, evidence, questions, other language, PDF', async ({ page }) => {
  await speakAndEnd(page, 'E2E Groq intelligence')
  const s = summary(page)
  await expect(s.getByText('AI-generated')).toBeVisible({ timeout: 180_000 })
  await expect(s.getByText(/Groq \(cloud\)/)).toBeVisible()
  const actions = s.getByRole('region', { name: 'Action items' })
  await expect(actions).toBeVisible()
  console.log(`SUMMARY: ${await s.innerText()}`)
  // Evidence: the first time chip scrolls to and highlights its transcript part.
  const chip = actions.getByRole('button', { name: /Show transcript part \d+ at/ }).first()
  const seq = (await chip.getAttribute('aria-label'))!.match(/part (\d+)/)![1]
  await chip.click()
  await expect(page.locator(`#seg-${seq}`)).toHaveClass(/evidence-flash/)
  // Questions: an answer with cited parts, and an honest "not found".
  const ask = page.getByRole('region', { name: 'Ask about this meeting' })
  const box = ask.getByLabel('Your question about this meeting')
  await box.fill('When will the new version be released?')
  await box.press('Enter')
  await expect(ask.getByRole('list', { name: 'Cited transcript parts' }).first()).toBeVisible({ timeout: 90_000 })
  await box.fill('What is the budget of the project in dollars?')
  await box.press('Enter')
  await expect(ask.getByText('Not found in the transcript.')).toBeVisible({ timeout: 90_000 })
  console.log(`Q&A: ${await ask.innerText()}`)
  // The summary in Turkish, labelled as a machine translation.
  await s.getByRole('button', { name: 'Türkçe' }).click()
  await expect(s.getByText(/Machine-translated from English/)).toBeVisible({ timeout: 120_000 })
  console.log(`SUMMARY TR: ${await s.innerText()}`)
  // The PDF report in Turkish, with the transcript.
  await s.getByLabel('with transcript').check()
  const [download] = await Promise.all([page.waitForEvent('download', { timeout: 120_000 }), s.getByRole('button', { name: 'PDF report' }).click()])
  const path = join(stateDir, 'report-tr.pdf')
  await download.saveAs(path)
  const { readFileSync } = await import('node:fs')
  expect(readFileSync(path).subarray(0, 5).toString()).toBe('%PDF-')
  expect(download.suggestedFilename()).toMatch(/-tr\.pdf$/)
  await noFakeText(page)
})

test('@groq 12 Persian: right-to-left translation, Persian summary and PDF', async ({ page }) => {
  await speakAndEnd(page, 'E2E Persian meeting', 'fa')
  const fa = page.getByRole('region', { name: 'Translation · Persian (Farsi)' })
  const first = fa.locator('p[lang="fa"]').first()
  await expect(first).toHaveAttribute('dir', 'rtl')
  expect(await first.innerText()).toMatch(/[؀-ۿ]/)
  const s = summary(page)
  await expect(s.getByText('AI-generated')).toBeVisible({ timeout: 180_000 })
  await s.getByRole('button', { name: 'فارسی' }).click()
  await expect(s.getByText(/Machine-translated from English/)).toBeVisible({ timeout: 120_000 })
  await expect(s.locator('[lang="fa"][dir="rtl"]')).toBeVisible()
  console.log(`FA: ${await fa.innerText()}\nSUMMARY FA: ${await s.innerText()}`)
  const [download] = await Promise.all([page.waitForEvent('download', { timeout: 120_000 }), s.getByRole('button', { name: 'PDF report' }).click()])
  const path = join(stateDir, 'report-fa.pdf')
  await download.saveAs(path)
  const { readFileSync } = await import('node:fs')
  expect(readFileSync(path).subarray(0, 5).toString()).toBe('%PDF-')
})
