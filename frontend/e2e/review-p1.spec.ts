import { expect, test, type Page } from '@playwright/test'
import path from 'node:path'

// REVIEW.md P1: the child starts the task (#5), dock labels and the arrow (#7), the frozen screen names who is on the
// phone (#8). Mock mode only. Every tap below is the TEST clicking like Mom (or the child) would.

const SHOTS = path.join(process.cwd(), '..', 'docs', 'screenshots')
test.use({ viewport: { width: 1600, height: 900 } })
test.describe.configure({ mode: 'serial' })

test.beforeEach(async ({ request }) => {
  await request.delete('/api/setup')
})

const ring = (page: Page) => page.getByTestId('pointer-ring')
const screenIs = (page: Page, id: string) => expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', id)
const clickEl = (page: Page, id: string) => page.getByTestId(`el-${id}`).click()

test('the child sends the task from their phone; Mom gets a notice and the guide starts in the child\'s name', async ({ page }) => {
  const sent: Record<string, unknown>[] = []
  page.on('websocket', (ws) => ws.on('framesent', (f) => {
    if (typeof f.payload === 'string') sent.push(JSON.parse(f.payload))
  }))
  await page.goto('/?start=child&pack=hindi')

  // Before the child sends anything: Mom's home screen, no ring, no voice; the child's phone shows the task library.
  const consoleView = page.getByTestId('child-console')
  await expect(consoleView).toBeVisible()
  await expect(page.getByTestId('family-col')).toHaveAttribute('data-revealed', 'true')
  await screenIs(page, 'home')
  await expect(ring(page)).toHaveCount(0)
  await expect(page.getByTestId('child-task-pay_bill')).toBeVisible()
  await page.screenshot({ path: path.join(SHOTS, 'p1-01-child-picks-a-task.png') })

  // Mom's taps do nothing while there is no task (the backend ignores them; nothing is guided yet).
  await clickEl(page, 'app_messages')
  await screenIs(page, 'home')

  await page.getByTestId('child-task-parent_leave_approval').click()
  await expect(page.getByTestId('task-notice')).toContainText('Vinay sent you a task')
  await expect(page.getByTestId('task-notice')).toContainText('College leave approval')
  await expect(page.getByTestId('child-sent')).toBeVisible()
  await expect(page.getByTestId('child-progress')).toContainText('step 1 of 5')
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  await expect(page.locator('.bubble, [data-testid="caption"]').filter({ hasText: 'Vinay' }).first()).toBeVisible()
  await page.waitForTimeout(900) // let the ring finish easing in before the picture
  await page.screenshot({ path: path.join(SHOTS, 'p1-02-mom-gets-the-task.png') })

  // The start_task message is the only new thing the page sent; it chose the task, it did not tap anything.
  const start = sent.find((m) => m.type === 'start_task')
  expect(start).toEqual({ type: 'start_task', workflow_id: 'parent_leave_approval', contact_id: 'vinay' })

  // Mom does step 1 herself; the child's phone follows her progress.
  await clickEl(page, 'app_messages')
  await screenIs(page, 'messages_list')
  await expect(page.getByTestId('child-progress')).toContainText('step 2 of 5')
})

test('the dock icons are labelled, so the Messages app is not just a second envelope', async ({ page }) => {
  await page.goto('/?pack=hindi')
  await expect(page.getByTestId('el-app_messages')).toContainText('Messages')
  await expect(page.getByTestId('el-app_phone')).toContainText('Phone')
})

test('the arrow does not cover the neighbouring email in the inbox', async ({ page }) => {
  await page.goto('/?pack=hindi&workflow=read_email')
  await clickEl(page, 'app_mail')
  await screenIs(page, 'inbox')
  await expect(ring(page)).toHaveAttribute('data-target', 'email_insurance')
  const arrow = page.getByTestId('pointer-arrow')
  await expect(arrow).toBeVisible()
  await page.waitForTimeout(700) // let the screen transition and the arrow settle
  const a = await arrow.boundingBox()
  // The words and icons on the other rows (the rows themselves are full-width, so only their content can be kept clear).
  const others = await page.locator('[data-testid="phone-screen"] [data-el]').evaluateAll((els) =>
    els.filter((e) => e.getAttribute('data-el') !== 'email_insurance').flatMap((e) => {
      const out: { x: number; y: number; w: number; h: number; id: string }[] = []
      const walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT)
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        if (!(n.textContent ?? '').trim()) continue
        const range = document.createRange()
        range.selectNodeContents(n)
        const r = range.getBoundingClientRect()
        out.push({ x: r.x, y: r.y, w: r.width, h: r.height, id: `${e.getAttribute('data-el')}: ${(n.textContent ?? '').trim()}` })
      }
      return out
    }))
  const hit = others.filter((o) => a && o.w > 0 && a.x < o.x + o.w && a.x + a.width > o.x && a.y < o.y + o.h && a.y + a.height > o.y)
  expect(hit.map((o) => o.id)).toEqual([])
  await page.screenshot({ path: path.join(SHOTS, 'p1-03-arrow-clear-of-labels.png') })
})

test('when a family member answers, Mom\'s frozen screen says who is on the phone', async ({ page }) => {
  test.setTimeout(60_000)
  await page.goto('/?pack=hindi')
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  for (const id of ['app_chat', 'app_clock']) await clickEl(page, id)
  await page.getByTestId('phone-screen').click({ position: { x: 200, y: 330 } }) // empty space: a third wrong tap
  await expect(page.getByTestId('freeze-overlay')).toBeVisible()
  // Vinay misses the call (5 s), then Neha Didi answers.
  await expect(page.getByTestId('freeze-overlay')).toHaveAttribute('data-phase', 'connected', { timeout: 30_000 })
  await expect(page.getByTestId('freeze-name')).toHaveText('Neha Didi')
  await expect(page.getByTestId('freeze-body')).toContainText('Neha Didi is on the phone')
  await expect(page.getByTestId('freeze-caller')).toBeVisible()
  await page.screenshot({ path: path.join(SHOTS, 'p1-04-freeze-shows-who-is-on-the-phone.png') })
})

test('the family member on the call guides Mom\'s screen: tapping on their phone moves only the ring', async ({ page }) => {
  test.setTimeout(60_000)
  const sent: Record<string, unknown>[] = []
  page.on('websocket', (ws) => ws.on('framesent', (f) => {
    if (typeof f.payload === 'string') sent.push(JSON.parse(f.payload))
  }))
  await page.goto('/?pack=hindi')
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  for (const id of ['app_chat', 'app_clock']) await clickEl(page, id)
  await page.getByTestId('phone-screen').click({ position: { x: 200, y: 330 } })
  await expect(page.getByTestId('freeze-overlay')).toHaveAttribute('data-phase', 'connected', { timeout: 30_000 })

  await page.getByTestId('fp-guide-neha').click()
  await expect(page.getByTestId('freeze-overlay')).toHaveCount(0)
  await expect(page.getByTestId('guided-chip')).toContainText('Neha Didi is guiding you')
  const view = page.getByTestId('guide-view')
  await expect(view).toBeVisible()
  await expect(view).toContainText('Home')

  // Neha taps "Messages" on HER phone: the ring on Mom's phone moves there. Nothing is tapped on Mom's phone.
  await page.getByTestId('guide-el-app_messages').click()
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  await expect(ring(page)).toHaveAttribute('data-reason', 'family')
  await expect(page.getByTestId('guide-el-app_messages')).toHaveAttribute('data-ring', 'true')
  await screenIs(page, 'home')
  const taps = sent.filter((m) => m.type === 'tap').map((m) => m.element_id)
  expect(taps).toHaveLength(3) // only Mom's three wrong taps; pointing sent no tap at all
  expect(taps).not.toContain('app_messages')
  await page.waitForTimeout(900) // let the ring finish easing in before the picture
  await page.screenshot({ path: path.join(SHOTS, 'p1-05-family-guides-the-ring.png') })

  // Mom taps it herself; Neha's view follows her to the next screen.
  await clickEl(page, 'app_messages')
  await screenIs(page, 'messages_list')
  await expect(page.getByTestId('guide-el-thread_college')).toBeVisible()
})

test('P2 approval gate: before the OTP, Mom waits while Vinay confirms on his phone', async ({ page }) => {
  await page.goto('/?start=child&pack=hindi')
  await page.getByTestId('child-task-parent_leave_approval').click()
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  for (const [id, next] of [['app_messages', 'messages_list'], ['thread_college', 'sms_thread'], ['link_approval', 'approval_page'], ['btn_approve', 'otp_screen']]) {
    await clickEl(page, id)
    await screenIs(page, next)
  }
  await expect(page.getByTestId('gate-overlay')).toBeVisible()
  await expect(page.getByTestId('gate-body')).toContainText('checking with Vinay')
  await expect(page.getByTestId('child-approval')).toContainText('Mom is about to press')
  await page.waitForTimeout(700)
  await page.screenshot({ path: path.join(SHOTS, 'p2-01-gate-waits-for-vinay.png') })

  await page.getByTestId('gate-yes').click()
  await expect(page.getByTestId('gate-overlay')).toHaveCount(0)
  await expect(ring(page)).toHaveAttribute('data-target', 'otp_field')
  await expect(page.getByTestId('child-sent')).toBeVisible()
})

test('P2 approval gate: Vinay says no, Mom is stopped calmly and nobody else is called', async ({ page }) => {
  await page.goto('/?start=child&pack=hindi')
  await page.getByTestId('child-task-pay_bill').click()
  await expect(ring(page)).toHaveAttribute('data-target', 'app_bank')
  await clickEl(page, 'app_bank')
  await screenIs(page, 'bank_home')
  await clickEl(page, 'btn_pay_bills')
  await screenIs(page, 'bill_details')
  await expect(page.getByTestId('gate-overlay')).toBeVisible()
  await page.getByTestId('gate-no').click()
  await expect(page.getByTestId('freeze-overlay')).toHaveAttribute('data-phase', 'declined')
  await expect(page.getByTestId('freeze-body')).toContainText('Vinay says not to go ahead')
  await page.waitForTimeout(1500)
  await expect(page.getByTestId('fp-neha')).toHaveAttribute('data-phase', 'idle')
  await page.screenshot({ path: path.join(SHOTS, 'p2-02-vinay-said-stop.png') })
})

test('P2 explain this message: the helper reads the email, flags money and hurry, and sends it to Vinay', async ({ page }) => {
  await page.goto('/?pack=hindi&workflow=read_email')
  await expect(page.getByTestId('explain')).toHaveCount(0) // home screen: nothing to read
  await clickEl(page, 'app_mail')
  await screenIs(page, 'inbox')
  await clickEl(page, 'email_insurance')
  await screenIs(page, 'email_view')
  await page.getByTestId('explain').click()
  const card = page.getByTestId('forwarded-card')
  await expect(card).toBeVisible()
  await expect(card).toContainText('Premium due reminder')
  await expect(card).not.toContainText('884210') // policy number masked
  await expect(page.getByTestId('signal-money')).toBeVisible()
  await expect(page.getByTestId('signal-urgent')).toBeVisible()
  await expect(page.locator('.msg-bubble').filter({ hasText: 'Always ask me before paying' }).first()).toBeVisible()
  await screenIs(page, 'email_view') // nothing on her phone changed
  await page.waitForTimeout(700)
  await page.screenshot({ path: path.join(SHOTS, 'p2-03-explain-this-message.png') })
})

test('P2 ?mom_text=family: Mom\'s frozen screen is in Hindi, with the English small underneath', async ({ page }) => {
  await page.goto('/?pack=hindi&mom_text=family')
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  for (const id of ['app_chat', 'app_clock']) await clickEl(page, id)
  await page.getByTestId('phone-screen').click({ position: { x: 200, y: 330 } })
  const title = page.getByTestId('freeze-title')
  await expect(title).toBeVisible()
  await expect(title).toHaveText(/[ऀ-ॿ]/)
  await expect(title.locator('.overlay-en')).toHaveText(/Mom/)
  await page.waitForTimeout(600)
  await page.screenshot({ path: path.join(SHOTS, 'p2-04-mom-screen-in-hindi.png') })
})

test('once Neha connects: she sees where Mom is stuck, Vinay is told Neha took over, the briefing has no blank', async ({ page }) => {
  test.setTimeout(60_000)
  await page.goto('/?pack=hindi')
  await expect(ring(page)).toHaveAttribute('data-target', 'app_messages')
  for (const id of ['app_chat', 'app_clock']) await clickEl(page, id)
  await page.getByTestId('phone-screen').click({ position: { x: 200, y: 330 } })
  await expect(page.getByTestId('freeze-overlay')).toHaveAttribute('data-phase', 'connected', { timeout: 30_000 })

  // Neha's phone: the briefing without a dangling "She just said:", and Mom's paused screen.
  await expect(page.getByTestId('fp-briefing-neha')).not.toContainText('just said')
  const mini = page.getByTestId('fp-mini-neha')
  await expect(mini).toContainText('Mom\'s screen (paused)')
  await expect(mini).toContainText('Messages')

  // Vinay's phone: told that Neha has the call.
  await page.getByTestId('order-vinay').click()
  await expect(page.getByTestId('fp-taken-vinay').first()).toContainText('Neha Didi has taken the call')
  await page.waitForTimeout(700)
  await page.screenshot({ path: path.join(SHOTS, 'p2-05-vinay-told-neha-took-over.png') })
  await page.getByTestId('order-neha').click()
  await page.waitForTimeout(700)
  await page.screenshot({ path: path.join(SHOTS, 'p2-06-neha-sees-where-mom-is-stuck.png') })
})
