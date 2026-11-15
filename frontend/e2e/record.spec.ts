import { expect, test, type APIRequestContext } from '@playwright/test'
import path from 'node:path'

// The Record page: records from the (fake) microphone, saves real .wav files through the backend.
// The e2e backend saves into data/e2e, never into your real reference_voice.wav or inputs/.

const SHOTS = path.join(process.cwd(), '..', 'docs', 'screenshots')
test.use({ viewport: { width: 1280, height: 1000 } })
test.describe.configure({ mode: 'serial' })

async function cleanup(request: APIRequestContext) {
  await request.delete('/api/recordings/reference')
  const overview = (await (await request.get('/api/recordings')).json()) as { clips: { id: string }[] }
  for (const c of overview.clips) await request.delete(`/api/recordings/clips/${c.id}`)
}
test.beforeEach(async ({ request }) => cleanup(request))
test.afterAll(async ({ request }) => cleanup(request))

test('records the reference voice and saves it as a real WAV file', async ({ page, request }) => {
  await page.goto('/?view=record')
  await expect(page.getByTestId('record-page')).toBeVisible()
  await page.getByTestId('ref-start').click()
  await expect(page.getByTestId('ref-capture')).toHaveAttribute('data-phase', 'recording')
  await page.waitForTimeout(1500)
  await expect(page.getByTestId('ref-timer')).toContainText('0:01')
  await page.screenshot({ path: path.join(SHOTS, '32-record-recording.png') })

  // Too short: the page records it, the backend explains why it cannot be the reference voice, nothing is saved.
  await page.getByTestId('ref-stop').click()
  await expect(page.getByTestId('ref-preview')).toBeVisible()
  await page.getByTestId('ref-save').click()
  await expect(page.getByTestId('ref-error')).toContainText('at least 5')
  expect((await (await request.get('/api/recordings')).json()).reference.exists).toBe(false)

  // Record again, long enough.
  await page.getByTestId('ref-again').click()
  await page.getByTestId('ref-start').click()
  await page.waitForTimeout(5800)
  await page.getByTestId('ref-stop').click()
  await expect(page.getByTestId('ref-length')).toContainText('mono WAV')
  await expect(page.getByTestId('ref-download')).toHaveAttribute('download', 'reference_voice.wav')
  await page.getByTestId('ref-save').click()
  await expect(page.getByTestId('ref-saved')).toBeVisible()
  await expect(page.getByTestId('rec-reference-status')).toContainText('reference_voice.wav')
  await page.screenshot({ path: path.join(SHOTS, '33-record-saved.png') })

  const wav = Buffer.from(await (await request.get('/api/recordings/reference.wav')).body())
  expect(wav.toString('ascii', 0, 4)).toBe('RIFF')
  expect(wav.toString('ascii', 8, 12)).toBe('WAVE')
  expect(wav.readUInt16LE(22)).toBe(1) // mono
  const rate = wav.readUInt32LE(24)
  expect(rate).toBeGreaterThanOrEqual(16000)
  expect(rate).toBeLessThanOrEqual(44100)
  expect((wav.length - 44) / 2 / rate).toBeGreaterThan(5)
})

test('test sentences: the words must be typed first, then it is saved with the index file', async ({ page, request }) => {
  await page.goto('/?view=record')
  await page.getByTestId('clip-start').click()
  await page.waitForTimeout(2200)
  await page.getByTestId('clip-stop').click()
  await expect(page.getByTestId('clip-save')).toBeDisabled() // nothing typed yet
  await page.getByTestId('clip-intent').selectOption('DELEGATE_ACTION_TO_AI')
  await expect(page.getByTestId('clip-suggestions')).toBeVisible() // ideas come from the language pack
  await page.getByTestId('clip-suggestions').getByRole('button').first().click()
  await expect(page.getByTestId('clip-said')).not.toHaveValue('')
  await expect(page.getByTestId('clip-save')).toBeEnabled()
  await page.getByTestId('clip-save').click()
  await expect(page.getByTestId('clip-saved')).toBeVisible()
  await expect(page.getByTestId('clip-daba1')).toBeVisible()
  await expect(page.getByTestId('clip-counts')).toContainText('1 of')
  await page.screenshot({ path: path.join(SHOTS, '34-record-sentences.png') })

  const overview = await (await request.get('/api/recordings')).json()
  expect(overview.clips).toHaveLength(1)
  expect(overview.clips[0]).toMatchObject({ file: 'daba1.wav', intent: 'DELEGATE_ACTION_TO_AI' })
  const wav = Buffer.from(await (await request.get('/api/recordings/clips/daba1.wav')).body())
  expect(wav.toString('ascii', 0, 4)).toBe('RIFF')

  await page.getByTestId('clip-delete-daba1').click()
  await expect(page.getByTestId('clip-daba1')).toHaveCount(0)
})

test('a blocked microphone gives clear instructions instead of failing silently', async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('Permission denied', 'NotAllowedError'))
  })
  await page.goto('/?view=record')
  await page.getByTestId('ref-start').click()
  await expect(page.getByTestId('ref-error')).toContainText('microphone is blocked')
  await expect(page.getByTestId('ref-capture')).toHaveAttribute('data-phase', 'idle')
})

test('the demo panel links to the record page', async ({ page }) => {
  await page.goto('/?panel=1')
  await page.getByTestId('dp-record-link').click()
  await expect(page.getByTestId('record-page')).toBeVisible()
})
