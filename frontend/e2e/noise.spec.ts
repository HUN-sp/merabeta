import { expect, test, type Page } from '@playwright/test'
import path from 'node:path'

// Session 5: household noise toggle (audible + mixed into the microphone audio before speech-to-text),
// hardening in the browser (mic refused, long holds, reconnect without losing the story) and an
// "no outside network request" check. Mock mode only (LIVE_APIS=false).

const SHOTS = path.join(process.cwd(), '..', 'docs', 'screenshots')
test.use({ viewport: { width: 1600, height: 900 } })

type Msg = Record<string, unknown> & { type: string }

function recordBinaryFrames(page: Page): Buffer[] {
  const wavs: Buffer[] = []
  page.on('websocket', (ws) => {
    ws.on('framesent', (frame) => {
      if (typeof frame.payload !== 'string') wavs.push(frame.payload)
    })
  })
  return wavs
}

function recordReceived(page: Page): Msg[] {
  const got: Msg[] = []
  page.on('websocket', (ws) => {
    ws.on('framereceived', (frame) => {
      if (typeof frame.payload !== 'string') return
      try {
        got.push(JSON.parse(frame.payload) as Msg)
      } catch {
        /* ignore */
      }
    })
  })
  return got
}

/** RMS of every 20 ms frame of a 16-bit mono WAV, quietest first. */
function frameLevels(wav: Buffer): number[] {
  const samples = (wav.length - 44) / 2
  const frame = 320
  const levels: number[] = []
  for (let start = 0; start + frame <= samples; start += frame) {
    let sum = 0
    for (let i = 0; i < frame; i++) {
      const v = wav.readInt16LE(44 + (start + i) * 2) / 32768
      sum += v * v
    }
    levels.push(Math.sqrt(sum / frame))
  }
  return levels.sort((a, b) => a - b)
}
const quantile = (sorted: number[], q: number) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))]

async function openStage(page: Page, query = 'panel=1&hesitate=120') {
  await page.goto(`/?${query}`)
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')
}

async function hold(page: Page, ms: number) {
  const box = (await page.getByTestId('ptt').boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await page.mouse.down()
  await expect(page.getByTestId('helper')).toHaveAttribute('data-status', 'listening')
  await page.waitForTimeout(ms)
  await page.mouse.up()
}

const noiseState = (page: Page) => page.getByTestId('dp-noise-state')
const outputRms = async (page: Page) => Number(await noiseState(page).getAttribute('data-output-rms'))

test('the noise toggle plays each household noise out loud, with a level control', async ({ page }) => {
  await openStage(page)
  await expect(noiseState(page)).toHaveAttribute('data-kind', 'off')
  await expect(noiseState(page)).toHaveAttribute('data-playing', 'false')
  for (const kind of ['ceiling_fan', 'pressure_cooker', 'tv_voices']) {
    await page.getByTestId('dp-noise').selectOption(kind)
    await expect(noiseState(page)).toHaveAttribute('data-playing', 'true', { timeout: 10_000 })
    await expect(noiseState(page)).toHaveAttribute('data-kind', kind)
    // "audible": the audio graph really outputs sound (measured at the output node, not just a flag)
    await expect.poll(() => outputRms(page), { timeout: 5000 }).toBeGreaterThan(0.005)
  }
  await page.getByTestId('dp-noise').selectOption('ceiling_fan')
  await expect.poll(() => outputRms(page)).toBeGreaterThan(0.005)
  const half = await outputRms(page)
  await page.getByTestId('dp-noise-level').fill('100')
  await expect.poll(() => outputRms(page), { timeout: 5000 }).toBeGreaterThan(half * 1.5) // louder
  await page.getByTestId('dp-noise-level').fill('0')
  await expect.poll(() => outputRms(page), { timeout: 5000 }).toBeLessThan(0.002) // silent
  await page.getByTestId('dp-noise-level').fill('60')
  await page.screenshot({ path: path.join(SHOTS, '29-noise-toggle-on.png') })
  await page.getByTestId('dp-noise').selectOption('off')
  await expect(noiseState(page)).toHaveAttribute('data-playing', 'false')
  await expect.poll(() => outputRms(page)).toBeLessThan(0.002)
})

test('with noise on, the recording that goes to speech-to-text contains the noise (and off means untouched)', async ({ page }) => {
  const wavs = recordBinaryFrames(page)
  await openStage(page)

  await hold(page, 2400) // noise off: the fake microphone beeps with silence in between
  await expect.poll(() => wavs.length, { timeout: 10_000 }).toBe(1)
  const clean = frameLevels(wavs[0])
  expect(quantile(clean, 0.1)).toBeLessThan(0.005) // quiet gaps are really quiet

  for (const kind of ['ceiling_fan', 'pressure_cooker', 'tv_voices']) {
    const before = wavs.length
    await page.getByTestId('dp-noise').selectOption(kind)
    await expect(noiseState(page)).toHaveAttribute('data-playing', 'true', { timeout: 10_000 })
    await page.getByTestId('dp-noise-level').fill('100')
    await expect(page.getByTestId('helper')).toHaveAttribute('data-status', /idle|speaking|thinking/)
    await hold(page, 2400)
    await expect.poll(() => wavs.length, { timeout: 10_000 }).toBe(before + 1)
    const noisy = frameLevels(wavs[before])
    // The quiet gaps now carry the noise (noise RMS 0.1 x gain 1.5 = about 0.15); a real WAV of the same length.
    expect(quantile(noisy, 0.5)).toBeGreaterThan(0.04)
    expect(quantile(noisy, 0.5)).toBeGreaterThan(quantile(clean, 0.5) * 3)
    expect(wavs[before].readUInt32LE(24)).toBe(16000)
    expect(wavs[before].toString('ascii', 0, 4)).toBe('RIFF')
  }

  const before = wavs.length
  await page.getByTestId('dp-noise').selectOption('off')
  await hold(page, 2400)
  await expect.poll(() => wavs.length, { timeout: 10_000 }).toBe(before + 1)
  expect(quantile(frameLevels(wavs[before]), 0.1)).toBeLessThan(0.005) // switching it off really switches it off
})

test('the noise level slider changes how loud the noise is inside the recording', async ({ page }) => {
  const wavs = recordBinaryFrames(page)
  await openStage(page)
  await page.getByTestId('dp-noise').selectOption('ceiling_fan')
  await expect(noiseState(page)).toHaveAttribute('data-playing', 'true', { timeout: 10_000 })
  const medians: number[] = []
  for (const level of ['20', '100']) {
    await page.getByTestId('dp-noise-level').fill(level)
    const before = wavs.length
    await hold(page, 2000)
    await expect.poll(() => wavs.length, { timeout: 10_000 }).toBe(before + 1)
    medians.push(quantile(frameLevels(wavs[before]), 0.5))
  }
  expect(medians[1]).toBeGreaterThan(medians[0] * 2.5) // 100% is 5x the gain of 20%
})

test('the panel shows the mode and the live-call counter', async ({ page }) => {
  await openStage(page)
  const usage = page.getByTestId('dp-usage')
  await expect(usage).toHaveAttribute('data-mode', 'mock')
  await expect(usage).toContainText('mock mode')
  await expect(usage).toContainText('live calls 0')
})

// ---------------------------------------------------------------------------------------------- hardening
test('microphone permission refused: calm hint towards the type box, nothing sent, typing still works', async ({ page }) => {
  const wavs = recordBinaryFrames(page)
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('Permission denied', 'NotAllowedError'))
  })
  await openStage(page, 'view=mom&hesitate=120')
  const box = (await page.getByTestId('ptt').boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await page.mouse.down() // she presses and holds; the browser refuses the microphone
  await page.waitForTimeout(400)
  await page.mouse.up()
  await expect(page.getByTestId('typebox')).toHaveClass(/attention/)
  await expect(page.getByTestId('type-input')).toBeFocused()
  expect(wavs).toHaveLength(0)
  await page.screenshot({ path: path.join(SHOTS, '30-mic-refused-type-instead.png') })
  await page.getByTestId('type-input').fill('tu hi daba de')
  await page.getByTestId('type-send').click()
  await expect(page.getByTestId('caption')).toHaveAttribute('data-line-id', 'refusal', { timeout: 10_000 })
})

test('holding the talk button too long stops by itself and sends at most the limit', async ({ page }) => {
  const wavs = recordBinaryFrames(page)
  await openStage(page, 'view=mom&hesitate=120&maxrec=2')
  const box = (await page.getByTestId('ptt').boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await page.mouse.down()
  await expect.poll(() => wavs.length, { timeout: 6000 }).toBe(1) // sent while the button is STILL held
  await page.mouse.up()
  await page.waitForTimeout(500)
  expect(wavs).toHaveLength(1) // releasing afterwards does not send a second clip
  const seconds = (wavs[0].length - 44) / 2 / 16000
  expect(seconds).toBeGreaterThan(1.5)
  expect(seconds).toBeLessThan(2.8)
})

test('a dropped connection comes back to the SAME story, not step 1', async ({ page }) => {
  await page.addInitScript(() => {
    const Native = window.WebSocket
    const sockets: WebSocket[] = []
    ;(window as unknown as { __sockets: WebSocket[] }).__sockets = sockets
    const Wrapped = function (url: string | URL, protocols?: string | string[]) {
      const ws = protocols ? new Native(url, protocols) : new Native(url)
      sockets.push(ws)
      return ws
    } as unknown as typeof WebSocket
    Wrapped.prototype = Native.prototype
    Object.assign(Wrapped, { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 })
    window.WebSocket = Wrapped
  })
  const received = recordReceived(page)
  await openStage(page, 'view=mom&hesitate=120')
  await page.getByTestId('el-app_messages').click()
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'messages_list')
  await page.getByTestId('el-thread_college').click()
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'sms_thread')
  await page.waitForTimeout(500)

  // the network drops under the page
  await page.evaluate(() => {
    const list = (window as unknown as { __sockets: WebSocket[] }).__sockets
    list[list.length - 1].close()
  })
  await expect.poll(
    () => received.filter((m) => m.type === 'session_ready' && m.resumed === true).length, { timeout: 20_000 },
  ).toBe(1)
  await expect(page.getByTestId('connection-overlay')).toHaveCount(0)
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'sms_thread') // still on step 3
  await expect(page.getByTestId('pointer-ring')).toHaveAttribute('data-target', 'link_approval')
  expect(received.filter((m) => m.type === 'session_ready' && m.resumed === false)).toHaveLength(1) // only the very first
  await page.screenshot({ path: path.join(SHOTS, '31-reconnected-same-story.png') })

  // and the story simply carries on
  await page.getByTestId('el-link_approval').click()
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'approval_page')
})

// ---------------------------------------------------------------------------------------------- offline
test('the whole story needs nothing from outside this machine (every external request is blocked)', async ({ page }) => {
  const blocked: string[] = []
  await page.route('**/*', (route) => {
    const host = new URL(route.request().url()).hostname
    if (host === '127.0.0.1' || host === 'localhost') return route.continue()
    blocked.push(route.request().url())
    return route.abort()
  })
  await page.goto('/?view=mom&hesitate=120')
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')
  await page.getByTestId('type-input').fill('tu hi daba de')
  await page.getByTestId('type-send').click()
  await expect(page.getByTestId('caption')).toHaveAttribute('data-line-id', 'refusal', { timeout: 10_000 })
  for (const [id, screen] of [
    ['app_messages', 'messages_list'], ['thread_college', 'sms_thread'], ['link_approval', 'approval_page'],
    ['btn_approve', 'otp_screen'],
  ] as const) {
    await page.getByTestId(`el-${id}`).click()
    await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', screen)
  }
  await page.locator('[data-el="otp_field"] input').fill('482916')
  await page.getByTestId('el-btn_verify').click()
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'done')
  expect(blocked).toEqual([])
})
