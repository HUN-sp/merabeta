import { expect, test, type Page } from '@playwright/test'
import path from 'node:path'

// Mock mode only (LIVE_APIS=false). Every "tap" below is the TEST clicking like Mom would; the app itself has no
// code path that taps for her, which the first test proves by comparing the taps the app sent with the taps clicked.

const SHOTS = path.join(process.cwd(), '..', 'docs', 'screenshots')

interface Sent {
  kind: 'json' | 'binary'
  data: Record<string, unknown>
  bytes?: Buffer
}

/** Records every frame the page sends over its WebSocket. */
function recordFrames(page: Page): Sent[] {
  const sent: Sent[] = []
  page.on('websocket', (ws) => {
    ws.on('framesent', (frame) => {
      const payload = frame.payload
      if (typeof payload === 'string') {
        try {
          sent.push({ kind: 'json', data: JSON.parse(payload) as Record<string, unknown> })
        } catch {
          /* ignore */
        }
      } else {
        sent.push({ kind: 'binary', data: {}, bytes: payload })
      }
    })
  })
  return sent
}

const tapsSent = (sent: Sent[]) => sent.filter((s) => s.data.type === 'tap').map((s) => s.data.element_id)

async function open(page: Page, query = 'hesitate=120') {
  await page.goto(`/?view=mom&${query}`)
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')
  await expect(page.getByTestId('pointer-ring')).toBeVisible()
}

const clickEl = (page: Page, id: string) => page.getByTestId(`el-${id}`).click()
const onScreen = (page: Page, id: string) => expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', id)
const ring = (page: Page) => page.getByTestId('pointer-ring')

async function shot(page: Page, name: string) {
  await page.waitForTimeout(900) // let ring and fades settle so the picture is representative
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) })
}

/** Walk Mom's real journey up to (not including) the tap on `stopBefore`. */
async function walk(page: Page, upTo: 'otp_screen' | 'approval_page') {
  await clickEl(page, 'app_messages')
  await onScreen(page, 'messages_list')
  await clickEl(page, 'thread_college')
  await onScreen(page, 'sms_thread')
  await clickEl(page, 'link_approval')
  await onScreen(page, 'approval_page')
  if (upTo === 'approval_page') return
  await clickEl(page, 'btn_approve')
  await onScreen(page, 'otp_screen')
}

test('backend is healthy in mock mode', async ({ request }) => {
  const res = await request.get('/api/health')
  expect(res.ok()).toBeTruthy()
  expect((await res.json()).live_apis).toBe(false)
})

test('full leave-approval journey completes using only simulated taps', async ({ page }) => {
  const sent = recordFrames(page)
  await open(page)
  await expect(page.getByTestId('caption')).not.toBeEmpty() // greeting, from the pack
  await expect(page.getByTestId('stage')).toHaveAttribute('data-pack', 'marwadi-hindi')
  await shot(page, '01-home-with-pointer')

  // Step 1: home -> Messages. The ring is on the Messages app, not on the green decoy.
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  await clickEl(page, 'app_messages')
  await onScreen(page, 'messages_list')
  await expect(ring(page)).toHaveAttribute('data-target', 'thread_college')
  await shot(page, '02-messages-list')

  // Step 2: the college SMS
  await clickEl(page, 'thread_college')
  await onScreen(page, 'sms_thread')
  await expect(ring(page)).toHaveAttribute('data-target', 'link_approval')
  await shot(page, '03-college-sms')

  // Step 3: the link
  await clickEl(page, 'link_approval')
  await onScreen(page, 'approval_page')
  await expect(ring(page)).toHaveAttribute('data-target', 'btn_approve')
  await shot(page, '04-approval-page')

  // Step 4: Approve
  await clickEl(page, 'btn_approve')
  await onScreen(page, 'otp_screen')
  // REVIEW P1 #7: the ring points at the empty code box first, and moves to Verify only once she has typed the code.
  await expect(ring(page)).toHaveAttribute('data-target', 'otp_field')
  const field = page.locator('[data-el="otp_field"] input')
  await expect(field).toHaveAttribute('type', 'password') // secret fields are dots
  await field.fill('482916') // Mom types the synthetic code herself
  await expect(ring(page)).toHaveAttribute('data-target', 'btn_verify')
  await shot(page, '05-otp-screen')

  // Step 5: Verify
  await clickEl(page, 'btn_verify')
  await onScreen(page, 'done')
  await expect(page.getByTestId('el-done_message')).toBeVisible()
  await expect(ring(page)).toHaveCount(0)
  await shot(page, '06-journey-complete')

  // The app sent exactly the taps the test clicked: nothing was tapped, clicked or submitted on Mom's behalf.
  expect(tapsSent(sent)).toEqual(['app_messages', 'thread_college', 'link_approval', 'btn_approve', 'btn_verify'])
  expect(sent.filter((s) => s.data.type === 'input').every((s) => s.data.element_id === 'otp_field')).toBe(true)
})

test('a wrong tap makes the ring bigger', async ({ page }) => {
  const sent = recordFrames(page)
  await open(page)
  await expect(ring(page)).toHaveAttribute('data-size', 'normal')
  // Layout width (not the on-screen box): the ring eases in and pulses with a transform, which changes the box but not the size.
  const ringWidth = () => ring(page).evaluate((el) => (el as HTMLElement).offsetWidth)
  const before = await ringWidth()

  await clickEl(page, 'app_chat') // the green decoy chat app
  await expect(ring(page)).toHaveAttribute('data-reason', 'wrong_tap')
  await expect(ring(page)).toHaveAttribute('data-size', 'large')
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  await expect.poll(ringWidth).toBeGreaterThan(before + 6)
  await onScreen(page, 'home') // wrong tap never navigates
  await shot(page, '07-wrong-tap-bigger-ring')

  await clickEl(page, 'app_camera') // a second wrong tap: bigger again
  await expect(ring(page)).toHaveAttribute('data-size', 'xlarge')
  await shot(page, '08-wrong-tap-biggest-ring')
  expect(tapsSent(sent)).toEqual(['app_chat', 'app_camera'])
})

test('asking the AI to tap is refused and nothing happens', async ({ page }) => {
  const sent = recordFrames(page)
  await open(page)
  const phoneBefore = await page.getByTestId('phone-screen').innerHTML()

  await page.getByTestId('type-input').fill('Beta tu hi daba de')
  await page.getByTestId('type-send').click()

  await expect(page.getByTestId('caption')).toHaveAttribute('data-line-id', 'refusal', { timeout: 15_000 })
  await expect(page.getByTestId('caption')).not.toBeEmpty()
  await expect(page.getByTestId('heard')).toContainText('daba de')
  await expect(ring(page)).toHaveAttribute('data-reason', 'refusal')
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  await onScreen(page, 'home')
  await shot(page, '09-refusal')

  // Nothing was tapped, nothing navigated, the phone screen itself is untouched (only the pointer layer differs).
  expect(tapsSent(sent)).toEqual([])
  expect(sent.filter((s) => s.data.type === 'input')).toEqual([])
  await expect(page.getByTestId('el-app_messages')).toBeVisible()
  await expect(page.getByTestId('freeze-overlay')).toHaveCount(0)
  const phoneAfter = await page.getByTestId('phone-screen').innerHTML()
  const strip = (html: string) => html.replace(/<div class="pointer-layer"[\s\S]*?<\/svg><\/div>/, '')
  expect(strip(phoneAfter)).toBe(strip(phoneBefore))
})

test('three struggles freeze the screen and block taps', async ({ page }) => {
  const sent = recordFrames(page)
  await open(page)
  await clickEl(page, 'app_chat')
  await clickEl(page, 'app_camera')
  await expect(page.getByTestId('freeze-overlay')).toHaveCount(0)
  await clickEl(page, 'app_clock') // third wrong tap: struggle_score = 3

  const overlay = page.getByTestId('freeze-overlay')
  await expect(overlay).toBeVisible()
  await expect(overlay).toHaveAttribute('data-reason', 'struggle')
  await expect(page.getByTestId('freeze-title')).not.toBeEmpty()
  await expect(page.getByTestId('freeze-body')).not.toBeEmpty()
  await expect(ring(page)).toHaveCount(0)
  await shot(page, '10-freeze-overlay')
  expect(tapsSent(sent)).toEqual(['app_chat', 'app_camera', 'app_clock'])

  // Real mouse clicks right where the correct button is: they land on the overlay and go nowhere.
  const target = (await page.getByTestId('el-app_messages').boundingBox())!
  const x = target.x + target.width / 2
  const y = target.y + target.height / 2
  await page.mouse.click(x, y)
  await page.mouse.click(x, y)
  await page.mouse.dblclick(x, y)
  await page.getByTestId('freeze-overlay').click({ position: { x: 40, y: 40 } })
  await page.waitForTimeout(600)

  expect(tapsSent(sent)).toEqual(['app_chat', 'app_camera', 'app_clock']) // nothing new left the browser
  await onScreen(page, 'home') // the step did not complete
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-frozen', 'true')
  expect(await page.locator('.screen-content').getAttribute('inert')).not.toBeNull()
})

test('idle on the OTP screen freezes it (hesitation reported by the app)', async ({ page }) => {
  test.setTimeout(90_000)
  const sent = recordFrames(page)
  await open(page, 'hesitate=3')
  await walk(page, 'otp_screen')
  await expect(page.getByTestId('freeze-overlay')).toBeVisible({ timeout: 45_000 })
  await expect(page.getByTestId('freeze-overlay')).toHaveAttribute('data-reason', 'high_risk')
  expect(sent.some((s) => s.data.type === 'hesitate')).toBe(true)
  await shot(page, '11-otp-hesitation-freeze')
})

test('a dropped connection shows a calm message, blocks taps, then reconnects', async ({ page }) => {
  const sent = recordFrames(page)
  let backendUp = true
  let current: { close: () => void } | null = null
  await page.routeWebSocket(/\/ws\/session/, (ws) => {
    if (backendUp) {
      ws.connectToServer()
      current = ws
    } else {
      ws.close() // backend "down": every reconnect attempt fails
    }
  })
  await open(page)
  backendUp = false
  current!.close()

  const overlay = page.getByTestId('connection-overlay')
  await expect(overlay).toBeVisible()
  await expect(page.getByTestId('connection-lost')).not.toBeEmpty() // text comes from the pack
  await page.getByTestId('phone-screen').click({ position: { x: 100, y: 300 }, force: true })
  await shot(page, '12-connection-lost')
  expect(tapsSent(sent)).toEqual([])
  await page.waitForTimeout(2500)
  backendUp = true // backend is back; the next retry succeeds
  await expect(overlay).toHaveCount(0, { timeout: 20_000 })
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')
})

for (const size of [
  { width: 1280, height: 820 },
  { width: 1024, height: 600 },
  { width: 800, height: 700 },
  { width: 390, height: 844 },
]) {
  test(`the ring stays on its target at ${size.width}x${size.height}`, async ({ page }) => {
    await page.setViewportSize(size)
    await open(page)
    for (const [stepId, nextScreen] of [['app_messages', 'messages_list'], ['thread_college', 'sms_thread'], ['link_approval', 'approval_page']] as const) {
      await expect(ring(page)).toHaveAttribute('data-target', stepId)
      await expect.poll(async () => {
        const r = (await ring(page).boundingBox())!
        const t = (await page.getByTestId(`el-${stepId}`).boundingBox())!
        return Math.max(Math.abs(r.x + r.width / 2 - (t.x + t.width / 2)), Math.abs(r.y + r.height / 2 - (t.y + t.height / 2)))
      }).toBeLessThan(4)
      await clickEl(page, stepId)
      await onScreen(page, nextScreen)
    }
    const scale = Number(await page.getByTestId('phone').getAttribute('data-scale'))
    expect(scale).toBeGreaterThan(0.4)
    if (size.width === 390) await shot(page, '13-narrow-window')
  })
}

test('the other language pack swaps in with no frontend change', async ({ page }) => {
  await page.goto('/?view=mom&pack=hindi&hesitate=120')
  await expect(page.getByTestId('stage')).toHaveAttribute('data-pack', 'hindi')
  await expect(page.getByTestId('caption')).not.toBeEmpty()
})

test('push-to-talk records 16 kHz mono WAV in the browser and sends it (fake microphone device)', async ({ page }) => {
  const sent = recordFrames(page)
  await open(page)
  const ptt = page.getByTestId('ptt')
  const box = (await ptt.boundingBox())!
  expect(box.height).toBeGreaterThan(60) // a big, full-width talk button (the composer's main control)
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await page.mouse.down()
  await expect(page.getByTestId('helper')).toHaveAttribute('data-status', 'listening')
  await shot(page, '14-listening')
  await page.waitForTimeout(1200)
  await page.mouse.up()

  await expect.poll(() => sent.filter((s) => s.kind === 'binary').length, { timeout: 10_000 }).toBe(1)
  const wav = sent.find((s) => s.kind === 'binary')!.bytes!
  expect(wav.toString('ascii', 0, 4)).toBe('RIFF')
  expect(wav.toString('ascii', 8, 12)).toBe('WAVE')
  expect(wav.readUInt16LE(22)).toBe(1) // mono
  expect(wav.readUInt32LE(24)).toBe(16000) // 16 kHz
  expect(wav.readUInt16LE(34)).toBe(16) // 16-bit
  expect(wav.length).toBeGreaterThan(44 + 16000) // about a second of audio
  await expect(page.getByTestId('heard')).not.toBeEmpty() // mock STT answered; transcript shown as her caption
})
