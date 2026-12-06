import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'

test('dashboard → live meeting → finish → transcript → export (demo adapter, fake microphone)', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Your AI Meeting Assistant' })).toBeVisible()
  await expect(page.getByText('No meetings yet')).toBeVisible()

  await page.getByRole('link', { name: 'Start New Meeting', exact: true }).click()
  await expect(page).toHaveURL(/\/meeting$/)

  // English -> Turkish
  await expect(page.getByLabel('Spoken language')).toHaveValue('en')
  await expect(page.getByLabel('Translate to')).toHaveValue('tr')

  // Privacy notice first: the microphone cannot be started before it is confirmed.
  await expect(page.getByRole('region', { name: 'Privacy notice' })).toContainText('Demo mode')
  await expect(page.getByRole('button', { name: 'Start recording' })).toBeDisabled()
  await page.getByRole('checkbox', { name: /I understand/ }).check()
  await page.getByLabel('Meeting title (optional)').fill('E2E demo meeting')
  await page.getByRole('button', { name: 'Start recording' }).click()
  await expect(page.getByRole('button', { name: 'Pause' })).toBeVisible()
  await expect(page.getByLabel('Spoken language')).toBeDisabled()

  // First 3 s chunk is uploaded and answered by the demo adapter.
  const original = page.getByRole('region', { name: 'Original · English' })
  const translation = page.getByRole('region', { name: 'Translation · Turkish' })
  await expect(original.getByText('#1')).toBeVisible({ timeout: 10_000 })
  await expect(translation.getByText(/hoş geldiniz/)).toBeVisible({ timeout: 10_000 })

  await page.getByRole('button', { name: 'Pause' }).click()
  await expect(page.getByRole('button', { name: 'Resume' })).toBeVisible()
  await page.getByRole('button', { name: 'Resume' }).click()
  await page.waitForTimeout(1500)

  await page.getByRole('button', { name: 'End meeting' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'End meeting' }).click()
  await expect(page.getByText('Meeting finished')).toBeVisible({ timeout: 15_000 })

  // The summary is generated automatically and labelled as demo output (no AI).
  const summary = page.getByRole('region', { name: 'Meeting summary' })
  await expect(summary.getByText(/DEMO SUMMARY \(no AI was used\)/)).toBeVisible({ timeout: 15_000 })
  await expect(summary.getByText('Demo · not AI')).toBeVisible()

  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Export .txt' }).click()
  const download = await downloadPromise
  const text = await readFile(await download.path(), 'utf8')
  expect(text.charCodeAt(0)).toBe(0xfeff)
  expect(text).toContain('DEMO MODE')
  expect(text).toContain('TR: Bugünkü toplantıya hoş geldiniz.')

  await page.getByRole('link', { name: 'Open transcript' }).click()
  await expect(page.getByRole('heading', { name: 'E2E demo meeting' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Original · English' }).getByText('#1')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Meeting summary' }).getByText(/DEMO SUMMARY/)).toBeVisible()

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(overflow).toBe(false)
})

test('leaving during recording asks for confirmation', async ({ page }) => {
  await page.goto('/meeting')
  await page.getByRole('checkbox', { name: /I understand/ }).check()
  await page.getByRole('button', { name: 'Start recording' }).click()
  await expect(page.getByRole('button', { name: 'Pause' })).toBeVisible()
  // In-app navigation through the sidebar / drawer link
  const viewport = page.viewportSize()
  if (viewport && viewport.width < 1024) await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('link', { name: 'Dashboard' }).last().click()
  await expect(page.getByRole('dialog', { name: 'Leave this meeting?' })).toBeVisible()
  await page.getByRole('button', { name: 'Stay' }).click()
  await expect(page).toHaveURL(/\/meeting$/)
})
