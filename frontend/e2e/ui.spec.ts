import { expect, test, type Page } from '@playwright/test'

// The look-and-feel pass: conversation view, phone transitions, one discreet "simulation" label, and that the stage
// fits laptop and full-HD screens. Mock mode only. Every tap below is the TEST clicking like Mom would.

test.beforeEach(async ({ request }) => {
  await request.delete('/api/setup')
})

const clickEl = (page: Page, id: string) => page.getByTestId(`el-${id}`).click()

async function openStage(page: Page, query = 'hesitate=300') {
  await page.goto(`/?${query}`)
  await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'home')
  await expect(page.getByTestId('caption')).not.toBeEmpty()
}

test.describe('conversation view', () => {
  test.use({ viewport: { width: 1600, height: 900 } })

  test('the helper speaks on the left, Mom on the right, and the newest line is kept in view', async ({ page }) => {
    await openStage(page)
    // wrong taps make the helper talk more, so the list grows past its box
    await clickEl(page, 'app_chat')
    await clickEl(page, 'app_camera')
    await page.getByTestId('type-input').fill('beta ek minute ruko')
    await page.getByTestId('type-send').click()

    const mom = page.locator('.msg-mom .msg-bubble').first()
    const helper = page.locator('.msg-helper .msg-bubble').first()
    await expect(mom).toContainText('beta ek minute ruko')
    const [h, m] = await Promise.all([helper.boundingBox(), mom.boundingBox()])
    expect(m!.x).toBeGreaterThan(h!.x) // Mom's bubble sits to the right of the helper's
    expect(await page.locator('.msg-helper .msg-avatar').first().innerText()).toMatch(/^V$/) // the cloned child's avatar

    const list = page.locator('.convo-list')
    await expect.poll(() => list.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight), { timeout: 5000 }).toBeLessThan(6)
    await expect(page.getByTestId('heard')).toContainText('beta ek minute ruko') // the newest Mom bubble
    // only the latest helper bubble carries the caption hook, so there is exactly one
    await expect(page.getByTestId('caption')).toHaveCount(1)
  })
})

test.describe('phone transitions and touch feedback', () => {
  test.use({ viewport: { width: 1600, height: 900 } })

  test('the old screen is only a ghost behind the new one: it can never be tapped, found or measured', async ({ page }) => {
    await openStage(page)
    await clickEl(page, 'app_messages')
    await expect(page.getByTestId('phone-screen')).toHaveAttribute('data-screen-id', 'messages_list')
    // in the middle of the open animation both layers exist, but only the new one has touchable elements
    await expect(page.locator('.layer-current')).toHaveAttribute('data-dir', 'open')
    await expect(page.locator('.layer-leaving [data-el]')).toHaveCount(0)
    await expect(page.locator('.layer-leaving [data-testid^="el-"]')).toHaveCount(0)
    await expect(page.getByTestId('el-thread_college')).toHaveCount(1)
    await expect(page.getByTestId('el-app_messages')).toHaveCount(0)
    await expect(page.locator('.layer-leaving')).toHaveCount(0, { timeout: 3000 }) // gone once the transition is over
  })

  test('a touch shows a ripple, and the ripple never takes a touch itself', async ({ page }) => {
    await openStage(page)
    await clickEl(page, 'app_chat') // a wrong tap: the screen stays, so the ripple is easy to see
    await expect(page.locator('.ripple')).toHaveCount(1)
    expect(await page.locator('.ripple-layer').evaluate((el) => getComputedStyle(el).pointerEvents)).toBe('none')
    expect(await page.getByTestId('pointer-layer').evaluate((el) => getComputedStyle(el).pointerEvents)).toBe('none')
    await expect(page.locator('.ripple')).toHaveCount(0, { timeout: 3000 })
  })
})

test.describe('the simulation is always labelled, discreetly', () => {
  test.use({ viewport: { width: 1600, height: 900 } })

  test('the header says prototype, and the visible family phone carries one calm simulation caption', async ({ page }) => {
    await openStage(page)
    await expect(page.locator('.brand-tag')).toContainText(/prototype/i)
    await expect(page.locator('.brand-tag')).toContainText(/simulated/i)
    for (const id of ['app_chat', 'app_camera', 'app_clock']) await clickEl(page, id)
    await expect(page.getByTestId('fp-vinay')).toBeVisible()
    await expect(page.getByTestId('fp-sim-vinay')).toBeVisible()
    await expect(page.getByTestId('fp-sim-vinay')).toContainText(/simulation/i)
    // one label per phone: no second banner inside the phone itself
    await expect(page.getByTestId('fp-vinay').getByText(/simulation/i)).toHaveCount(0)
  })
})

for (const size of [{ width: 1366, height: 768 }, { width: 1920, height: 1080 }]) {
  test.describe(`the stage fits ${size.width}x${size.height}`, () => {
    test.use({ viewport: size })

    test('Mom, the conversation and the family column are fully on screen, side by side, with no page scroll', async ({ page }) => {
      await openStage(page)
      await expect(page.getByTestId('phone')).toBeVisible()
      for (const id of ['app_chat', 'app_camera', 'app_clock']) await clickEl(page, id)
      await expect(page.getByTestId('family-col')).toHaveAttribute('data-revealed', 'true')
      await expect(page.getByTestId('fp-vinay')).toBeVisible()
      await page.waitForTimeout(1500) // let the column finish gliding open

      const box = async (id: string) => (await page.getByTestId(id).boundingBox())!
      const [phone, convo, circle, family] = await Promise.all([box('phone'), box('helper'), box('order-strip'), box('fp-vinay')])
      for (const [name, b] of Object.entries({ phone, convo, circle, family })) {
        expect(b.x, `${name} left edge`).toBeGreaterThanOrEqual(0)
        expect(b.y, `${name} top edge`).toBeGreaterThanOrEqual(0)
        expect(b.x + b.width, `${name} right edge`).toBeLessThanOrEqual(size.width + 1)
        expect(b.y + b.height, `${name} bottom edge`).toBeLessThanOrEqual(size.height + 1)
      }
      expect(convo.x + convo.width).toBeLessThanOrEqual(phone.x + 1) // conversation | Mom's phone | family, not overlapping
      expect(phone.x + phone.width).toBeLessThanOrEqual(circle.x + 1)
      expect(circle.y + circle.height).toBeLessThanOrEqual(family.y + 1) // the circle sits above the phone
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      expect(overflow).toBeLessThanOrEqual(0)
      // the family phone is big enough to read (scale of its logical 330 px width)
      expect(family.width).toBeGreaterThan(230)
    })
  })
}
