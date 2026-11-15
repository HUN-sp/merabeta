import { useLayoutEffect, useState, type CSSProperties, type RefObject } from 'react'
import type { Pointer } from '../protocol.ts'

// The pointer: a high-contrast pulsing ring plus a bobbing arrow on the target. Visual only (pointer-events: none),
// so it can never tap anything. It is placed from the target's layout position inside the phone screen. Layout offsets
// ignore CSS transforms, so the ring is right even while a screen is still zooming open, and at any window size.

interface Rect { left: number; top: number; width: number; height: number }

interface Box extends Rect {
  radius: number
  containerWidth: number
  containerHeight: number
  others: Rect[] // every other tappable element on the screen: the arrow should not hide their labels
}

const sameRect = (a: Rect, b: Rect) =>
  Math.abs(a.left - b.left) < 0.5 && Math.abs(a.top - b.top) < 0.5 && Math.abs(a.width - b.width) < 0.5 && Math.abs(a.height - b.height) < 0.5

const same = (a: Box | null, b: Box | null) =>
  a === b || (!!a && !!b && sameRect(a, b) && a.radius === b.radius && a.containerWidth === b.containerWidth &&
    a.containerHeight === b.containerHeight && a.others.length === b.others.length && a.others.every((o, i) => sameRect(o, b.others[i])))

const overlap = (a: Rect, b: Rect) =>
  Math.max(0, Math.min(a.left + a.width, b.left + b.width) - Math.max(a.left, b.left)) *
  Math.max(0, Math.min(a.top + a.height, b.top + b.height) - Math.max(a.top, b.top))

type Side = 'below' | 'above' | 'right' | 'left'
// The class names say which way the arrow POINTS (towards the ring).
const ARROW_CLASS: Record<Side, string> = { below: 'arrow-up', above: 'arrow-down', right: 'arrow-left', left: 'arrow-right' }
const ROTATE: Record<Side, string | undefined> = { below: undefined, above: 'rotate(180 24 35)', right: undefined, left: undefined }

/** Position of `el` inside `container` in the container's own (unscaled) pixels. */
function offsetWithin(el: HTMLElement, container: HTMLElement): { left: number; top: number } {
  let left = 0
  let top = 0
  let node: HTMLElement | null = el
  while (node && node !== container) {
    left += node.offsetLeft
    top += node.offsetTop
    const parent = node.offsetParent as HTMLElement | null
    if (parent && parent !== container) {
      left -= parent.scrollLeft
      top -= parent.scrollTop
    }
    node = parent
  }
  return { left, top }
}

export function PointerRing({ pointer, containerRef, screenId }: {
  pointer: Pointer | null
  containerRef: RefObject<HTMLDivElement | null>
  screenId: string
}) {
  const [box, setBox] = useState<Box | null>(null)
  const target = pointer?.target ?? null

  useLayoutEffect(() => {
    const container = containerRef.current
    if (!container || !target) {
      setBox(null)
      return
    }
    const element = container.querySelector<HTMLElement>(`[data-el="${CSS.escape(target)}"]`)
    if (!element) {
      setBox(null)
      return
    }
    const measure = () => {
      const { left, top } = offsetWithin(element, container)
      const radius = parseFloat(getComputedStyle(element).borderTopLeftRadius) || 0
      // What the arrow must not hide: the TEXT and icons of every other button/row (rows are often full-width, so their
      // whole box is unavoidable; the words on them are what Mom needs to read).
      // Measured on screen (the exact extent of each piece of text, via a Range), then converted back to the
      // container's own unscaled pixels, like everything else here. Re-measured after the screen transition settles.
      const others: Rect[] = []
      const frame = container.getBoundingClientRect()
      const k = container.offsetWidth ? frame.width / container.offsetWidth : 1
      const push = (r: DOMRect) => {
        if (r.width < 1 || r.height < 1) return
        others.push({ left: (r.left - frame.left) / k, top: (r.top - frame.top) / k, width: r.width / k, height: r.height / k })
      }
      container.querySelectorAll<HTMLElement>('[data-el]').forEach((o) => {
        if (o === element || o.contains(element) || element.contains(o)) return
        const walker = document.createTreeWalker(o, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT)
        let found = false
        for (let n: Node | null = walker.nextNode(); n; n = walker.nextNode()) {
          if (n.nodeType === Node.TEXT_NODE && (n.textContent ?? '').trim()) {
            const range = document.createRange()
            range.selectNodeContents(n)
            push(range.getBoundingClientRect())
            found = true
          } else if (n instanceof Element && (n.tagName.toLowerCase() === 'svg' || n.tagName === 'IMG')) {
            push(n.getBoundingClientRect())
            found = true
          }
        }
        if (!found) push(o.getBoundingClientRect())
      })
      const next: Box = {
        left, top, width: element.offsetWidth, height: element.offsetHeight, radius,
        containerWidth: container.offsetWidth, containerHeight: container.offsetHeight, others,
      }
      setBox((prev) => (same(prev, next) ? prev : next))
    }
    measure()
    const settle = [setTimeout(measure, 120), setTimeout(measure, 520)]
    const observer = new ResizeObserver(measure)
    observer.observe(container)
    observer.observe(element)
    window.addEventListener('resize', measure)
    return () => {
      settle.forEach(clearTimeout)
      observer.disconnect()
      window.removeEventListener('resize', measure)
    }
  }, [containerRef, target, screenId])

  if (!pointer || !box) return null

  const pad = pointer.size === 'xlarge' ? 28 : pointer.size === 'large' ? 18 : 9
  const arrowScale = pointer.size === 'xlarge' ? 1.5 : pointer.size === 'large' ? 1.25 : 1
  const arrowH = 70 * arrowScale
  const arrowW = 48 * arrowScale
  // Grow the ring around the target, but never past the edge of the phone screen (it would be cut off).
  const edge = 10
  const padL = Math.max(0, Math.min(pad, box.left - edge))
  const padR = Math.max(0, Math.min(pad, box.containerWidth - (box.left + box.width) - edge))
  const padT = Math.max(0, Math.min(pad, box.top - edge))
  const padB = Math.max(0, Math.min(pad, box.containerHeight - (box.top + box.height) - edge))
  const ringTop = box.top - padT
  const ringBottom = box.top + box.height + padB
  const ringLeft = box.left - padL
  const ringRight = box.left + box.width + padR
  const centre = Math.min(Math.max(box.left + box.width / 2, arrowW / 2 + 6), box.containerWidth - arrowW / 2 - 6)
  const middle = box.top + box.height / 2
  const radius = Math.min(Math.max(box.radius + Math.min(padL, padT), 18), 40)

  // Where the arrow goes: the side that hides the least of the OTHER buttons and labels (REVIEW P1 #7: it used to
  // cover "Resend OTP" and the next email in the list). Below/above are preferred on a tie, sides only when they help.
  const statusBar = 44
  const navBar = 48
  // Above/below: at the centre of the target first, then shifted along it (wide rows have empty space at one end).
  const along = [centre, box.left + box.width * 0.78, box.left + box.width * 0.22]
    .map((x) => Math.min(Math.max(x, arrowW / 2 + 6), box.containerWidth - arrowW / 2 - 6))
  const candidates: { side: Side; rect: Rect }[] = [
    ...along.map((x) => ({ side: 'below' as Side, rect: { left: x - arrowW / 2, top: ringBottom + 4, width: arrowW, height: arrowH } })),
    ...along.map((x) => ({ side: 'above' as Side, rect: { left: x - arrowW / 2, top: ringTop - arrowH - 4, width: arrowW, height: arrowH } })),
    { side: 'right', rect: { left: ringRight + 4, top: middle - arrowW / 2, width: arrowH, height: arrowW } },
    { side: 'left', rect: { left: ringLeft - arrowH - 4, top: middle - arrowW / 2, width: arrowH, height: arrowW } },
  ]
  const fits = (r: Rect) =>
    r.left >= 4 && r.left + r.width <= box.containerWidth - 4 && r.top >= statusBar && r.top + r.height <= box.containerHeight - navBar
  const scored = candidates
    .filter((c) => fits(c.rect))
    .map((c, i) => ({ ...c, cost: box.others.reduce((sum, o) => sum + overlap(c.rect, o), 0) + i * 40 }))
    .sort((a, b) => a.cost - b.cost)
  const pick = scored[0] ?? candidates[1]
  const side = pick.side

  return (
    <div className="pointer-layer" aria-hidden="true" data-testid="pointer-layer">
      <div
        key={pointer.key}
        className={`ring ring-${pointer.size} ring-reason-${pointer.reason}`}
        data-testid="pointer-ring"
        data-size={pointer.size}
        data-target={pointer.target}
        data-reason={pointer.reason}
        style={{ left: box.left - padL, top: ringTop, width: box.width + padL + padR, height: box.height + padT + padB, '--ring-r': `${radius}px` } as CSSProperties}
      />
      <svg
        className={`arrow ${ARROW_CLASS[side]}`}
        data-testid="pointer-arrow"
        data-side={side}
        width={pick.rect.width}
        height={pick.rect.height}
        viewBox={side === 'left' || side === 'right' ? '0 0 70 48' : '0 0 48 70'}
        style={{ left: pick.rect.left, top: pick.rect.top }}
      >
        {side === 'left' || side === 'right' ? (
          // Horizontal arrow: points left when it sits to the right of the ring, right when it sits to the left.
          <g transform={side === 'left' ? 'rotate(180 35 24)' : undefined}>
            <path d="M3 24L28 3v14h39v14H28v14z" fill="#FF1F4B" stroke="#fff" strokeWidth="5" strokeLinejoin="round" paintOrder="stroke" />
          </g>
        ) : (
          <g transform={ROTATE[side]}>
            <path d="M24 3L45 28H31v39H17V28H3z" fill="#FF1F4B" stroke="#fff" strokeWidth="5" strokeLinejoin="round" paintOrder="stroke" />
          </g>
        )}
      </svg>
    </div>
  )
}
