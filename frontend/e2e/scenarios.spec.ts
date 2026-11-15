import { expect, test, type Page } from '@playwright/test'
import path from 'node:path'

// Every scenario is finished by REAL clicks made by the test (standing in for Mom). Mock mode only.
const SHOTS = path.join(process.cwd(), '..', 'docs', 'screenshots')

interface Journey {
  workflow: string
  /** [screen shown, element Mom touches, optional text typed first] */
  steps: [string, string, string?][]
  done: string
}

const JOURNEYS: Journey[] = [
  {
    workflow: 'send_message_to_son',
    steps: [['home', 'app_chat'], ['chat_list', 'chat_vinay'], ['chat_thread', 'msg_field'], ['chat_thread', 'btn_send', 'khana kha liya']],
    done: 'Message sent',
  },
  {
    workflow: 'read_email',
    steps: [['home', 'app_mail'], ['inbox', 'email_insurance'], ['email_view', 'btn_forward']],
    done: 'Email sent',
  },
  {
    workflow: 'share_photo',
    steps: [['home', 'app_gallery'], ['gallery', 'photo_flowers'], ['photo_view', 'btn_share'], ['share_sheet', 'share_vinay']],
    done: 'Photo sent',
  },
  {
    workflow: 'pay_bill',
    steps: [['home', 'app_bank'], ['bank_home', 'btn_pay_bills'], ['bill_details', 'btn_pay_now'], ['pin_screen', 'btn_confirm', '1234']],
    done: 'Bill paid',
  },
]

async function shot(page: Page, name: string) {
  await page.waitForTimeout(700)
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) })
}

for (const j of JOURNEYS) {
  test(`scenario ${j.workflow}: finished only by real taps, ring on every step`, async ({ page }) => {
    const taps: unknown[] = []
    page.on('websocket', (ws) =>
      ws.on('framesent', (f) => {
        if (typeof f.payload !== 'string') return
        try {
          const m = JSON.parse(f.payload) as { type: string; element_id?: string }
          if (m.type === 'tap') taps.push(m.element_id)
        } catch { /* ignore */ }
      }))
    await page.goto(`/?view=mom&workflow=${j.workflow}&hesitate=120`)
    const screen = page.getByTestId('phone-screen')
    for (const [i, [screenId, target, typed]] of j.steps.entries()) {
      await expect(screen).toHaveAttribute('data-screen-id', screenId)
      await expect(page.getByTestId('pointer-ring')).toBeVisible()
      if (i === 1 || i === j.steps.length - 1) await shot(page, `scn-${j.workflow}-${i + 1}`)
      if (typed) await page.getByTestId(`el-${target === 'btn_send' ? 'msg_field' : 'pin_field'}`).locator('input').fill(typed)
      await page.getByTestId(`el-${target}`).click()
    }
    await expect(screen).toHaveAttribute('data-screen-id', 'done')
    await expect(page.getByText(j.done).first()).toBeVisible()
    expect(taps).toEqual(j.steps.map((s) => s[1]))   // exactly the clicks the test made, nothing more
  })
}

test('home screen looks like a phone and a decoy icon is a wrong tap, not progress', async ({ page }) => {
  await page.goto('/?view=mom&workflow=pay_bill&hesitate=120')
  const screen = page.getByTestId('phone-screen')
  await expect(screen).toHaveAttribute('data-theme', 'home')
  for (const id of ['app_phone', 'app_chat', 'app_messages', 'app_camera', 'app_mail', 'app_gallery', 'app_bank', 'app_clock']) {
    await expect(page.getByTestId(`el-${id}`)).toBeVisible()
  }
  await shot(page, 'scn-home')
  await page.getByTestId('el-app_mail').click()           // the wrong icon for paying a bill
  await expect(screen).toHaveAttribute('data-screen-id', 'home')
  await page.getByTestId('el-app_bank').click()
  await expect(screen).toHaveAttribute('data-screen-id', 'bank_home')
})

test('paying a bill: hesitating on the money screen freezes it and calls the family', async ({ page }) => {
  await page.goto('/?workflow=pay_bill&hesitate=3')
  const screen = page.getByTestId('phone-screen')
  await page.getByTestId('el-app_bank').click()
  await page.getByTestId('el-btn_pay_bills').click()
  await expect(screen).toHaveAttribute('data-screen-id', 'bill_details')
  await expect(page.getByTestId('freeze-overlay')).toBeVisible({ timeout: 15_000 })   // idle on a risky screen
  await shot(page, 'scn-pay_bill-freeze')
  await expect(page.getByTestId('fp-vinay')).toBeVisible()
})

test('the stage can switch the task from the picker', async ({ page }) => {
  await page.goto('/?hesitate=120')
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')
  await expect(page.getByTestId('scenario-select').locator('option')).toHaveCount(5)
  await page.getByTestId('scenario-select').selectOption('read_email')
  await expect(page).toHaveURL(/workflow=read_email/)
  await expect(page.getByTestId('pointer-ring')).toBeVisible()
  await page.getByTestId('el-app_mail').click()
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'inbox')
  await shot(page, 'scn-stage-picker')
})
