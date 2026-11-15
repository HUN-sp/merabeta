import { expect, test, type Locator, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

// Session 4: the demo stage, family phones, setup screen and demo panel. Mock mode only (LIVE_APIS=false).
// Every tap below is the TEST clicking like Mom would. The family's simulated phones are driven only by the backend.

const SHOTS = path.join(process.cwd(), '..', 'docs', 'screenshots')
const OTP = '482916'
const CONTACTS = ['vinay', 'neha', 'rakesh', 'sunita', 'amit']

test.use({ viewport: { width: 1600, height: 900 } })
test.describe.configure({ mode: 'serial' })

// Each test starts from the shipped family setup (Vinay -> Neha Didi -> Rakesh Mama -> Sunita Bua -> Amit Chacha, marwadi-hindi).
test.beforeEach(async ({ request }) => {
  await request.delete('/api/setup')
})
test.afterAll(async ({ request }) => {
  await request.delete('/api/setup')
})

type Msg = Record<string, unknown> & { type: string }

/** Every JSON message the page receives over its WebSocket, in arrival order. */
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

function recordSentTaps(page: Page): unknown[] {
  const taps: unknown[] = []
  page.on('websocket', (ws) => {
    ws.on('framesent', (frame) => {
      if (typeof frame.payload !== 'string') return
      try {
        const m = JSON.parse(frame.payload) as Msg
        if (m.type === 'tap') taps.push(m.element_id)
      } catch {
        /* ignore */
      }
    })
  })
  return taps
}

async function shot(page: Page, name: string) {
  await page.waitForTimeout(700) // let fades and rings settle
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) })
}

async function openStage(page: Page, query = 'hesitate=300') {
  await page.goto(`/?${query}`)
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')
  await expect(page.getByTestId('fp-vinay')).toBeAttached() // present, but hidden until the family is being reached
}

const fp = (page: Page, id: string) => page.getByTestId(`fp-${id}`)
const phase = (page: Page, id: string) => fp(page, id)
/** The family circle chip of a contact (always visible once the family is revealed, whoever is in focus). */
const chip = (page: Page, id: string) => page.getByTestId(`order-${id}`)
const clickEl = (page: Page, id: string) => page.getByTestId(`el-${id}`).click()

/** Three wrong taps = struggle_score 3 = safe freeze + family escalation. */
async function struggleThreeTimes(page: Page) {
  await clickEl(page, 'app_chat')
  await clickEl(page, 'app_camera')
  await clickEl(page, 'app_clock')
  await expect(page.getByTestId('freeze-overlay')).toBeVisible()
}

async function texts(page: Page, ids: string[]): Promise<Record<string, string>> {
  const out: Record<string, string> = {}
  for (const id of ids) out[id] = ((await page.getByTestId(id).first().textContent()) ?? '').trim()
  return out
}

async function walkToOtp(page: Page) {
  await clickEl(page, 'app_messages')
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'messages_list')
  await clickEl(page, 'thread_college')
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'sms_thread')
  await clickEl(page, 'link_approval')
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'approval_page')
  await clickEl(page, 'btn_approve')
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'otp_screen')
}

// ------------------------------------------------------------------------------------------------------------------

test('the panel is hidden from the main view; the stage shows Mom and the conversation, and the family only when needed', async ({ page }) => {
  await openStage(page)
  await expect(page.getByTestId('demo-panel')).toHaveCount(0)
  // Both phones are on stage from the start (the layout never jumps): Mom's phone, the link between the phones (idle)
  // and the family phone on its lock screen.
  await expect(page.getByTestId('order-strip')).toBeVisible()
  await expect(page.getByTestId('family-col')).toHaveAttribute('data-revealed', 'true')
  await expect(page.getByTestId('family-col')).toBeVisible()
  await expect(page.getByTestId('fp-vinay')).toBeVisible()
  await expect(page.getByTestId('phone-link')).toHaveAttribute('data-state', 'idle')
  await expect(page.getByTestId('phone')).toBeVisible()
  await expect(page.getByTestId('helper')).toBeVisible() // the conversation view
  await expect(page.getByTestId('caption')).not.toBeEmpty() // the greeting is already a bubble in it

  // One simulated family phone exists for each contact (hidden), in priority order, ready to slide in.
  for (const [i, id] of CONTACTS.entries()) {
    await expect(phase(page, id)).toHaveAttribute('data-phase', 'idle')
    await expect(phase(page, id)).toHaveAttribute('data-priority', String(i + 1))
    await expect(page.getByTestId(`fp-sim-${id}`)).not.toBeEmpty() // labelled as a simulation (text from the pack)
  }
  await shot(page, '15-stage-idle')

  // Mom struggles and the family is called: the link lights up between the phones; nothing on the stage moves.
  const before = await page.getByTestId('phone').boundingBox()
  await struggleThreeTimes(page)
  await expect(page.getByTestId('phone-link')).not.toHaveAttribute('data-state', 'idle')
  await expect(page.getByTestId('order-strip')).toBeVisible()
  await expect(page.getByTestId('fp-vinay')).toBeVisible()
  await expect(page.getByTestId('fp-neha')).toBeHidden() // only whoever is being called is on show
  const [mom, convo, link, family] = await Promise.all([
    page.getByTestId('phone').boundingBox(),
    page.getByTestId('helper').boundingBox(),
    page.getByTestId('phone-link').boundingBox(),
    page.getByTestId('family-col').boundingBox(),
  ])
  expect(Math.abs(mom!.x - before!.x)).toBeLessThanOrEqual(1) // Mom's phone did not move
  // conversation | Mom's phone | link | family phone, left to right
  expect(convo!.x + convo!.width).toBeLessThanOrEqual(mom!.x + 1)
  expect(mom!.x + mom!.width).toBeLessThanOrEqual(link!.x + link!.width / 2)
  expect(link!.x + link!.width / 2).toBeLessThanOrEqual(family!.x + 1)
  // The circle lists all five, in order.
  await expect(page.getByTestId('order-strip').locator('li')).toHaveCount(5)
  await page.getByTestId('panel-toggle').click() // operator panel, then restart the story for the rest of this test
  await page.getByTestId('dp-reset').click()
  await expect(page.getByTestId('phone-link')).toHaveAttribute('data-state', 'idle') // a new story: the link goes quiet, the phones stay
  await page.getByTestId('panel-close').click()

  // Toggling: Ctrl+Alt+D opens it, and it shows the live struggle score and the event timeline.
  await page.keyboard.press('Control+Alt+D')
  await expect(page.getByTestId('demo-panel')).toBeVisible()
  await expect(page.getByTestId('dp-score')).toHaveAttribute('data-score', '0')
  await clickEl(page, 'app_chat') // one wrong tap
  await expect(page.getByTestId('dp-score')).toHaveAttribute('data-score', '1')
  await expect(page.getByTestId('dp-timeline').locator('li[data-type="tap_result"]')).toHaveCount(1)
  await shot(page, '25-demo-panel')
  await page.keyboard.press('Control+Alt+D')
  await expect(page.getByTestId('demo-panel')).toHaveCount(0)
})

test('the full story from a single reset, in the correct order: Vinay misses -> packet arrives -> only then Neha rings', async ({ page }) => {
  test.setTimeout(120_000)
  const received = recordReceived(page)
  const taps = recordSentTaps(page)
  await openStage(page, 'panel=1&hesitate=300')

  await clickEl(page, 'app_chat') // make some progress first, then prove the reset really starts over
  await page.getByTestId('dp-reset').click()
  await expect(page.getByTestId('dp-score')).toHaveAttribute('data-score', '0')
  for (const id of CONTACTS) await expect(phase(page, id)).toHaveAttribute('data-phase', 'idle')

  await struggleThreeTimes(page)
  await expect(page.getByTestId('dp-score')).toHaveAttribute('data-score', '3')

  // 1. Vinay's phone rings, with a visible 5 second countdown. Nobody else is called yet.
  await expect(phase(page, 'vinay')).toHaveAttribute('data-phase', 'ringing')
  await expect(phase(page, 'neha')).toHaveAttribute('data-phase', 'idle')
  await expect(page.getByTestId('fp-countdown-vinay')).toHaveText(/^[45]$/)
  await expect(page.getByTestId('order-vinay')).toHaveAttribute('data-status', 'ringing')
  await expect(phase(page, 'vinay')).toHaveAttribute('data-focus', 'true') // Vinay's phone is the one on show
  await expect(page.getByTestId('fp-vinay')).toBeVisible()
  await shot(page, '16-vinay-ringing')
  await expect(page.getByTestId('fp-countdown-vinay')).toHaveText(/^[12]$/, { timeout: 6_000 })

  // 2. He does not answer: missed call (the simulated reason comes from the pack). Neha still not called.
  await expect(phase(page, 'vinay')).toHaveAttribute('data-phase', 'missed', { timeout: 8_000 })
  await expect(phase(page, 'neha')).toHaveAttribute('data-phase', 'idle')
  await expect(page.getByTestId('fp-reason-vinay')).not.toBeEmpty()
  await shot(page, '17-vinay-missed-call')

  // 3. At the same time: the packet goes to Vinay's WhatsApp AND Neha's phone starts ringing (no waiting for a reply).
  await expect(phase(page, 'vinay')).toHaveAttribute('data-phase', 'chat', { timeout: 6_000 })
  await expect(phase(page, 'neha')).toHaveAttribute('data-phase', 'ringing', { timeout: 8_000 })
  await expect(page.getByTestId('phone-link')).toHaveAttribute('data-state', 'calling')
  await expect(page.getByTestId('phone-link')).toHaveAttribute('data-packet', 'true') // message dots + "calling Neha" together
  await expect(chip(page, 'rakesh')).toHaveAttribute('data-status', 'waiting')
  await expect(page.getByTestId('order-vinay')).toHaveAttribute('data-status', 'packet')
  await expect(phase(page, 'neha')).toHaveAttribute('data-focus', 'true') // the focus follows the phone that is ringing
  await expect(page.getByTestId('fp-neha')).toBeVisible()
  await shot(page, '19-neha-ringing')

  // Vinay's chat still holds the full packet: look at his phone by clicking him in the circle.
  await page.getByTestId('order-vinay').getByRole('button').click()
  const card = page.getByTestId('fp-vinay').getByTestId('packet-card')
  await expect(card).toBeVisible()
  await expect(card.getByTestId('packet-task')).not.toBeEmpty()
  await expect(card.getByTestId('packet-stuck')).not.toBeEmpty()
  await expect(card.getByTestId('packet-snapshot')).toBeVisible()
  await expect(card.getByTestId('packet-snapshot').locator('[data-target="true"]')).toHaveCount(1)
  await expect(card.getByTestId('packet-said').locator('li')).toHaveCount(1) // Mom has not said anything yet
  await shot(page, '18-packet-on-vinays-phone')
  await page.getByTestId('order-neha').getByRole('button').click() // back to the phone that is ringing
  await expect(page.getByTestId('fp-vinay')).toBeHidden()

  // 5. She answers: the briefing is spoken to her, and Mom's screen says the family is on the call.
  await expect(phase(page, 'neha')).toHaveAttribute('data-phase', 'connected', { timeout: 8_000 })
  await expect(page.getByTestId('fp-briefing-neha')).not.toBeEmpty()
  await expect(page.getByTestId('freeze-overlay')).toHaveAttribute('data-phase', 'connected')
  await expect(page.getByTestId('order-neha')).toHaveAttribute('data-status', 'connected')
  for (const id of ['rakesh', 'sunita', 'amit']) await expect(phase(page, id)).toHaveAttribute('data-phase', 'idle') // never needed
  await shot(page, '20-neha-connected')

  // The wire order proves it too (this is what the backend guarantees, independent of the screen).
  const sequence = received
    .filter((m) => ['call_started', 'call_no_answer', 'whatsapp_sent', 'call_connected'].includes(m.type))
    .map((m) => `${m.type}:${(m.contact as { id: string }).id}`)
  expect(sequence).toEqual(['call_started:vinay', 'call_no_answer:vinay', 'whatsapp_sent:vinay', 'call_started:neha', 'call_connected:neha'])
  // ... and the operator's event timeline lists the same order.
  const kinds = await page.getByTestId('dp-timeline').locator('li').evaluateAll((els) =>
    els.map((e) => `${e.getAttribute('data-type')} ${e.textContent ?? ''}`),
  )
  const at = (needle: string) => kinds.findIndex((k) => k.includes(needle))
  expect(at('call_no_answer')).toBeGreaterThan(at('call_started'))
  expect(at('whatsapp_sent')).toBeGreaterThan(at('call_no_answer'))
  expect(at('Neha Didi rings')).toBeGreaterThan(at('whatsapp_sent'))

  // The briefing speech was addressed to Neha only, never to Mom.
  const briefing = received.filter((m) => m.type === 'speak' && m.reason === 'briefing')
  expect(briefing.map((m) => m.audience)).toEqual(['neha'])

  // Neha finishes helping and releases Mom's screen herself.
  await page.getByTestId('fp-resume-neha').click()
  await expect(page.getByTestId('freeze-overlay')).toHaveCount(0)
  await expect(phase(page, 'neha')).toHaveAttribute('data-phase', 'ended')
  await expect(page.getByTestId('pointer-ring')).toBeVisible()

  // Nothing was ever tapped for Mom: only the test's four clicks went out.
  expect(taps).toEqual(['app_chat', 'app_chat', 'app_camera', 'app_clock'])
})

test('nobody answers: every contact gets the packet on chat, the screen stays frozen and calm', async ({ page }) => {
  test.setTimeout(240_000)
  const received = recordReceived(page)
  await openStage(page, 'panel=1&hesitate=300')

  // The operator decides nobody picks up (Vinay already doesn't).
  for (const id of ['neha', 'rakesh', 'sunita', 'amit']) {
    await page.getByTestId(`dp-noanswer-${id}`).click()
    await expect(page.getByTestId(`dp-noanswer-${id}`)).toHaveAttribute('aria-pressed', 'true')
  }
  await expect(page.getByTestId('dp-noanswer-vinay')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')

  await struggleThreeTimes(page)
  for (const id of CONTACTS) {
    await expect(phase(page, id)).toHaveAttribute('data-phase', 'chat', { timeout: 40_000 })
    await expect(fp(page, id).getByTestId('packet-card')).toHaveCount(1)
    await expect(chip(page, id)).toHaveAttribute('data-status', 'packet')
  }
  await expect(fp(page, 'amit').getByTestId('packet-card')).toBeVisible() // the last phone is the one on show
  await expect(page.getByTestId('freeze-overlay')).toHaveAttribute('data-phase', 'informed')
  await expect(page.getByTestId('freeze-overlay')).toBeVisible() // still frozen, still calm
  await expect(page.getByTestId('order-strip')).toHaveAttribute('data-outcome', 'nobody_answered')
  await shot(page, '21-nobody-answers')

  // Each contact: called, missed, packet sent, and only then the next one.
  const sequence = received
    .filter((m) => ['call_started', 'call_no_answer', 'whatsapp_sent', 'call_connected'].includes(m.type))
    .map((m) => `${m.type}:${(m.contact as { id: string }).id}`)
  expect(sequence).toEqual(
    CONTACTS.flatMap((id) => [`call_started:${id}`, `call_no_answer:${id}`, `whatsapp_sent:${id}`]),
  )
  expect(received.some((m) => m.type === 'call_connected')).toBe(false)

  // Clicking a person in the circle shows THEIR phone (a review aid): the packet is in everyone's chat.
  await chip(page, 'vinay').locator('button').click()
  await expect(fp(page, 'vinay')).toHaveAttribute('data-focus', 'true')
  await expect(fp(page, 'vinay').getByTestId('packet-card')).toBeVisible()
  await expect(fp(page, 'amit')).toBeHidden()
  await shot(page, '22b-vinay-chat-from-the-circle')

  // Mom's phone really is frozen: taps are swallowed.
  const taps = recordSentTaps(page)
  const target = (await page.getByTestId('el-app_messages').boundingBox())!
  await page.mouse.click(target.x + target.width / 2, target.y + target.height / 2)
  await page.waitForTimeout(300)
  expect(taps).toEqual([])

  // The operator can release her from the panel.
  await page.getByTestId('dp-resume').click()
  await expect(page.getByTestId('freeze-overlay')).toHaveCount(0)
})

test('changing the contact order in the setup screen changes who is called', async ({ page }) => {
  test.setTimeout(120_000)
  await page.goto('/?view=setup')
  await expect(page.getByTestId('setup-contacts')).toBeVisible()
  await expect(page.getByTestId('setup-name-0')).toHaveValue('Vinay')
  await expect(page.getByTestId('setup-name-1')).toHaveValue('Neha Didi')

  await page.getByTestId('setup-up-1').click() // Neha Didi first
  await expect(page.getByTestId('setup-name-0')).toHaveValue('Neha Didi')
  await page.getByTestId('setup-save').click()
  await expect(page.getByTestId('setup-saved')).toBeVisible()
  await shot(page, '22-setup-reordered')

  // It is saved by the backend, not just in this page.
  await page.reload()
  await expect(page.getByTestId('setup-name-0')).toHaveValue('Neha Didi')
  await expect(page.getByTestId('setup-name-1')).toHaveValue('Vinay')

  await page.getByTestId('setup-open-demo').click()
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')
  await expect(page.getByTestId('order-strip').locator('li').first()).toContainText('Neha Didi') // the full name, in the circle
  await expect(page.getByTestId('fp-neha')).toHaveAttribute('data-priority', '1')
  await struggleThreeTimes(page)

  // Neha is called FIRST and (in the simulation) picks up, so Vinay is never called and gets no packet.
  await expect(phase(page, 'neha')).toHaveAttribute('data-phase', 'ringing')
  await expect(phase(page, 'vinay')).toHaveAttribute('data-phase', 'idle')
  await expect(phase(page, 'neha')).toHaveAttribute('data-phase', 'connected', { timeout: 10_000 })
  await expect(phase(page, 'vinay')).toHaveAttribute('data-phase', 'idle')
  await expect(page.getByTestId('fp-briefing-neha')).not.toBeEmpty()
  await shot(page, '23-neha-called-first')
})

test('the setup screen rejects numbers outside +91-90000-xxxxx and saves nothing', async ({ page, request }) => {
  await page.goto('/?view=setup')
  await expect(page.getByTestId('setup-contacts')).toBeVisible()
  await expect(page.getByTestId('setup-add')).toBeDisabled() // five contacts is the maximum
  await page.getByTestId('setup-name-3').fill('Not Synthetic')
  await page.getByTestId('setup-number-3').fill('+91-11111-22222')
  await page.getByTestId('setup-save').click()
  const errors = page.getByTestId('setup-errors')
  await expect(errors).toBeVisible()
  await expect(errors).toContainText('synthetic')
  await expect(page.getByTestId('setup-saved')).toHaveCount(0)
  await shot(page, '24-setup-rejects-real-number')

  const saved = async () => (await (await request.get('/api/setup')).json()).contacts as unknown[]
  expect(await saved()).toHaveLength(5) // backend still has the old list
  expect(JSON.stringify(await saved())).not.toContain('Not Synthetic')

  // A valid synthetic number is accepted; removing and re-adding works too.
  await page.getByTestId('setup-number-3').fill('+91-90000-00044')
  await page.getByTestId('setup-save').click()
  await expect(page.getByTestId('setup-saved')).toBeVisible()
  expect(await saved()).toHaveLength(5)
  await page.getByTestId('setup-remove-4').click()
  await page.getByTestId('setup-save').click()
  await expect(page.getByTestId('setup-saved')).toBeVisible()
  expect(await saved()).toHaveLength(4)
  await expect(page.getByTestId('setup-add')).toBeEnabled()
  await page.getByTestId('setup-add').click()
  await page.getByTestId('setup-name-4').fill('Another Relative')
  await page.getByTestId('setup-number-4').fill('+91-90000-00045')
  await page.getByTestId('setup-save').click()
  await expect(page.getByTestId('setup-saved')).toBeVisible()
  expect(await saved()).toHaveLength(5)
})

test('relation words from setup change what is SPOKEN to Mom; the screen stays English', async ({ page }) => {
  const received = recordReceived(page)
  await page.goto('/?view=setup')
  await page.getByTestId('setup-word-mother').fill('Mummy')
  await page.getByTestId('setup-save').click()
  await expect(page.getByTestId('setup-saved')).toBeVisible()
  await page.goto('/?hesitate=300')
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')
  await struggleThreeTimes(page)
  await expect(page.getByTestId('freeze-overlay')).toContainText('Mom') // written: English
  await expect(phase(page, 'vinay')).toHaveAttribute('data-phase', 'ringing')
  await expect(page.getByTestId('fp-vinay')).toContainText('Mom is stuck')
  const spoken = received.filter((m) => m.type === 'speak' && m.audience === 'mom').map((m) => String(m.text))
  expect(spoken.some((t) => t.includes('Mummy'))).toBe(true) // spoken: the family's own word
})

test('switching to the hindi pack changes what is SPOKEN, with no code change; every written text stays English', async ({ page }) => {
  test.setTimeout(150_000)
  const received = recordReceived(page)
  await openStage(page, 'panel=1&hesitate=300')
  const devanagari = /[ऀ-ॿ]/

  async function runAndCollect(): Promise<{ written: Record<string, string>; spoken: string[]; briefing: string[] }> {
    received.length = 0
    await struggleThreeTimes(page)
    await expect(phase(page, 'vinay')).toHaveAttribute('data-phase', 'chat', { timeout: 20_000 })
    await expect(phase(page, 'neha')).toHaveAttribute('data-phase', 'connected', { timeout: 15_000 })
    const written = await texts(page, ['caption', 'freeze-title', 'freeze-body', 'fp-sim-vinay', 'fp-briefing-neha', 'packet-title'])
    written['order'] = (await page.getByTestId('order-strip').innerText()).trim()
    // (a phone that is not on show is hidden, so read textContent)
    written['vinay-card'] = ((await page.getByTestId('fp-vinay').textContent()) ?? '').trim()
    written['neha-call'] = ((await page.getByTestId('fp-neha').textContent()) ?? '').trim()
    const speak = received.filter((m) => m.type === 'speak')
    return {
      written,
      spoken: speak.filter((m) => m.audience === 'mom').map((m) => String(m.text)),
      briefing: speak.filter((m) => m.audience === 'neha').map((m) => String(m.text)),
    }
  }

  await expect(page.getByTestId('stage')).toHaveAttribute('data-pack', 'marwadi-hindi')
  const marwadi = await runAndCollect()
  await shot(page, '26-marwadi-pack')

  // Switch the pack from the demo panel: the story restarts in the other language.
  await page.getByTestId('dp-pack').selectOption('hindi')
  await expect(page.getByTestId('stage')).toHaveAttribute('data-pack', 'hindi')
  await expect(page.getByTestId('freeze-overlay')).toHaveCount(0)
  for (const id of CONTACTS) await expect(phase(page, id)).toHaveAttribute('data-phase', 'idle')
  const hindi = await runAndCollect()
  await shot(page, '27-hindi-pack')

  // Everything WRITTEN is English in both packs (nothing Devanagari except what Mom herself said, which is not in this list)...
  for (const run of [marwadi, hindi]) {
    for (const [key, text] of Object.entries(run.written)) {
      expect(text.length, `"${key}" should not be empty`).toBeGreaterThan(0)
      expect(devanagari.test(text), `"${key}" should be English: ${text}`).toBe(false)
    }
  }
  // ...while the VOICE (the text the audio says) is in the pack's language and differs between the two packs.
  for (const run of [marwadi, hindi]) {
    expect(run.spoken.length).toBeGreaterThan(0)
    expect(run.spoken.every((t) => devanagari.test(t))).toBe(true)
    expect(run.briefing.length).toBeGreaterThan(0)
  }
  expect(hindi.spoken.join(' | ')).not.toEqual(marwadi.spoken.join(' | '))
  expect(hindi.briefing.join(' | ')).not.toEqual(marwadi.briefing.join(' | '))
})

test('a synthetic OTP never appears on any family phone', async ({ page }) => {
  test.setTimeout(150_000)
  const received = recordReceived(page)
  await openStage(page, 'hesitate=4')

  await walkToOtp(page)
  await page.locator('[data-el="otp_field"] input').fill(OTP) // Mom types the synthetic code herself
  await expect(page.getByTestId('phone-screen')).toContainText(OTP) // Mom's own phone really shows it (the check below is not vacuous)
  await page.getByTestId('type-input').fill(`mera otp ${OTP} hai`) // ... and she says it out loud (typed here)
  await page.getByTestId('type-send').click()
  await expect(page.getByTestId('heard')).not.toContainText(OTP) // her own caption is redacted by the backend too

  // She then hesitates on the OTP screen: a high-risk step, so the screen freezes and the family is called.
  await expect(page.getByTestId('freeze-overlay')).toBeVisible({ timeout: 45_000 })
  await expect(page.getByTestId('freeze-overlay')).toHaveAttribute('data-reason', 'high_risk')
  await expect(phase(page, 'vinay')).toHaveAttribute('data-phase', 'chat', { timeout: 25_000 })
  await expect(phase(page, 'neha')).toHaveAttribute('data-phase', 'connected', { timeout: 15_000 })
  // Neha is on the call, so her phone is on show; look at Vinay's chat (his WhatsApp-style packet) through the circle.
  await page.getByTestId('order-vinay').locator('button').click()
  const card = page.getByTestId('fp-vinay').getByTestId('packet-card')
  await expect(card).toBeVisible()
  await shot(page, '28-otp-never-on-family-phones')

  // 1. Nothing visible on ANY family phone (or the order strip) contains the code, in full or as its halves.
  const family = page.locator('[data-testid^="fp-"][data-phase], [data-testid="order-strip"]')
  const count = await family.count()
  expect(count).toBe(CONTACTS.length + 1) // every family phone (shown or not) and the circle
  for (let i = 0; i < count; i++) {
    const el: Locator = family.nth(i)
    const html = await el.innerHTML()
    const text = await el.innerText()
    for (const bad of [OTP, '482 916', '482-916']) {
      expect(html).not.toContain(bad)
      expect(text).not.toContain(bad)
    }
  }
  await expect(card).toContainText('••••') // masked by the backend
  // 2. Nothing the backend sent for the family contained it either.
  const forFamily = received.filter(
    (m) => ['call_started', 'call_no_answer', 'call_connected', 'whatsapp_sent', 'escalation_started', 'escalation_finished', 'freeze', 'freeze_update'].includes(m.type)
      || (m.type === 'speak' && m.audience !== 'mom'),
  )
  expect(forFamily.length).toBeGreaterThan(4)
  for (const m of forFamily) expect(JSON.stringify(m), m.type).not.toContain(OTP)
  // 3. The transcript Mom's side received was masked as well.
  for (const m of received.filter((x) => x.type === 'transcript')) expect(JSON.stringify(m)).not.toContain(OTP)
  // Sanity: the only place the code travelled is Mom's own screen.
  expect(received.some((m) => m.type === 'screen_changed' && JSON.stringify(m).includes(OTP))).toBe(true)
})

test('the frontend source holds no spoken lines or dialect words (all text comes from the language pack)', async () => {
  const root = path.join(process.cwd(), 'src')
  const offenders: string[] = []
  const walk = (dir: string) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name)
      if (entry.isDirectory()) walk(full)
      else if (/\.(ts|tsx)$/.test(entry.name) && /[ऀ-ॿ]/.test(fs.readFileSync(full, 'utf-8'))) offenders.push(full)
    }
  }
  walk(root)
  expect(offenders).toEqual([])
})
