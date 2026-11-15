import { useEffect, useRef, useState, type CSSProperties, type MouseEvent, type RefObject } from 'react'
import type { PhoneScreen } from '../protocol.ts'
import type { SessionApi } from '../useSession.ts'
import { NavIcons, StatusIcons } from './Icons.tsx'
import { ConnectionOverlay, FreezeOverlay, GateOverlay, MOM_TEXT_FAMILY } from './Overlays.tsx'
import { PointerRing } from './Pointer.tsx'
import { GhostProvider, ScreenView } from './Screens.tsx'
import { themeFor } from './theme.ts'
import { useClock } from '../clock.ts'

// Logical phone size in CSS px; the whole phone is scaled to fit the window, the layout inside never changes.
export const PHONE_W = 392
export const PHONE_H = 790
const MAX_SCALE = 1.18

type Dir = 'none' | 'open' | 'back' | 'push'

interface Track {
  id: string
  screen: PhoneScreen | null
  leaving: PhoneScreen | null
  seq: number
  dir: Dir
  ox: number
  oy: number
}

/** What Mom last touched, so the next screen can open from (or close towards) that spot. Purely visual. */
interface LastTouch {
  n: number
  kind: string
  id: string
  x: number
  y: number
}

function useFit(hostRef: RefObject<HTMLDivElement | null>, fill: boolean): number {
  const [scale, setScale] = useState(1)
  useEffect(() => {
    const host = hostRef.current
    if (!host) return
    const update = () => {
      if (fill) {
        // Demo stage: the host fills the space the layout gives it; fit the phone inside that box.
        setScale(Math.max(0.35, Math.min(MAX_SCALE, host.clientHeight / PHONE_H, host.clientWidth / PHONE_W)))
        return
      }
      const narrow = window.innerWidth < 900
      const availableH = narrow ? window.innerHeight * 0.9 : window.innerHeight - 24
      const availableW = host.clientWidth || window.innerWidth
      setScale(Math.max(0.45, Math.min(1, availableH / PHONE_H, availableW / PHONE_W)))
    }
    update()
    const observer = new ResizeObserver(update)
    observer.observe(host)
    window.addEventListener('resize', update)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', update)
    }
  }, [hostRef, fill])
  return scale
}

const noop = () => {}

/** "Vinay sent you a task": a heads-up card for a few seconds when the child starts a task (REVIEW P1 #5).
 *  Visual only (pointer-events: none), so touching it can never count as a tap of anything. */
function TaskNotice({ from, title, titleSpoken }: { from: string; title: string; titleSpoken: string }) {
  const [shown, setShown] = useState(true)
  useEffect(() => {
    const timer = setTimeout(() => setShown(false), 9000)
    return () => clearTimeout(timer)
  }, [])
  if (!shown) return null
  return (
    <div className="task-notice" data-testid="task-notice" aria-live="polite">
      <span className="task-notice-avatar" aria-hidden="true">{from.charAt(0).toUpperCase()}</span>
      <span className="task-notice-text">
        <b>{MOM_TEXT_FAMILY && titleSpoken ? `${from} · ${titleSpoken}` : `${from} sent you a task`}</b>
        <small>{MOM_TEXT_FAMILY && titleSpoken ? `${from} sent you a task: ${title}` : title}</small>
      </span>
    </div>
  )
}

export function Phone({ api, fill = false }: { api: SessionApi; fill?: boolean }) {
  const { state, t } = api
  const clock = useClock()
  const hostRef = useRef<HTMLDivElement>(null)
  const screenRef = useRef<HTMLDivElement>(null)
  const contentRef = useRef<HTMLDivElement>(null)
  const touchCount = useRef(0)
  const scale = useFit(hostRef, fill)
  const frozen = state.freeze !== null || state.gate !== null
  const offline = state.conn !== 'open' || !state.ready
  const cur = state.screen

  // Which layer is on show. When the screen id changes, the old screen is kept for a moment as a "ghost" behind the new one,
  // and the new one opens from the spot that was touched. (Adjusted while rendering so the new screen is in the DOM at once.)
  const [track, setTrack] = useState<Track>({ id: cur?.id ?? '', screen: cur, leaving: null, seq: 0, dir: 'none', ox: 0, oy: 0 })
  const [ripples, setRipples] = useState<{ id: number; x: number; y: number }[]>([])
  const [touch, setTouch] = useState<LastTouch | null>(null)
  if ((cur?.id ?? '') !== track.id) {
    const dir: Dir = !touch || !track.screen ? 'none' : touch.id === 'btn_back' ? 'back' : touch.kind === 'app_icon' || touch.kind === 'link' ? 'open' : 'push'
    setTrack({ id: cur?.id ?? '', screen: cur, leaving: dir === 'none' ? null : track.screen, seq: track.seq + 1, dir, ox: touch ? touch.x : 196, oy: touch ? touch.y : 380 })
    setTouch(null)
  }
  useEffect(() => {
    if (!track.leaving) return
    const timer = setTimeout(() => setTrack((s) => (s.seq === track.seq ? { ...s, leaving: null } : s)), 520)
    return () => clearTimeout(timer)
  }, [track.leaving, track.seq])

  // The ONE place a tap is born: a real click/touch on the phone screen, reported with the id of what was touched.
  const onScreenClick = (e: MouseEvent<HTMLDivElement>) => {
    if (frozen || offline) return
    const screenEl = screenRef.current
    const hit = (e.target as HTMLElement).closest<HTMLElement>('[data-el]')
    const id = hit && screenEl?.contains(hit) ? hit.dataset.el ?? null : null

    // Visual feedback only: a touch ripple where she touched, and a note of the spot so the next screen opens from there.
    const content = contentRef.current
    if (screenEl && content) {
      const s = screenEl.getBoundingClientRect()
      const c = content.getBoundingClientRect()
      const k = scale || 1
      const rippleId = ++touchCount.current
      setRipples((list) => [...list.slice(-3), { id: rippleId, x: (e.clientX - s.left) / k, y: (e.clientY - s.top) / k }])
      setTimeout(() => setRipples((list) => list.filter((r) => r.id !== rippleId)), 720)
      if (hit && id) {
        const r = hit.getBoundingClientRect()
        setTouch({ n: rippleId, id, kind: hit.dataset.kind ?? '', x: (r.left + r.width / 2 - c.left) / k, y: (r.top + r.height / 2 - c.top) / k })
        // an old touch must not steer a later, unrelated screen change
        setTimeout(() => setTouch((t) => (t?.n === rippleId ? null : t)), 2500)
      } else {
        setTouch(null)
      }
    }
    api.sendTap(id)
  }

  const layerStyle = { '--ox': `${track.ox}px`, '--oy': `${track.oy}px` } as CSSProperties

  return (
    <div className={`phone-host ${fill ? 'phone-host-fill' : ''}`} ref={hostRef} style={fill ? undefined : { height: PHONE_H * scale }}>
      <div className="phone-scale" style={{ width: PHONE_W * scale, height: PHONE_H * scale }}>
        <div className="phone" style={{ width: PHONE_W, height: PHONE_H, transform: `scale(${scale})` }} data-testid="phone" data-scale={scale.toFixed(3)}>
          <div className="phone-camera" aria-hidden="true" />
          <div
            className="screen"
            ref={screenRef}
            data-testid="phone-screen"
            data-screen-id={cur?.id ?? ''}
            data-theme={themeFor(cur?.id ?? '')}
            data-frozen={frozen}
            onClick={onScreenClick}
          >
            <div className="statusbar" aria-hidden="true">
              <span className="sb-time">{clock.time}</span>
              <StatusIcons />
            </div>
            <div className="screen-content" ref={contentRef} inert={frozen || offline}>
              {track.leaving && (
                <div className="layer layer-leaving" data-dir={track.dir} key={`ghost-${track.seq}`} aria-hidden="true" style={layerStyle}>
                  <GhostProvider value={true}>
                    <ScreenView screen={track.leaving} onInput={noop} />
                  </GhostProvider>
                </div>
              )}
              {cur && (
                <div className="layer layer-current" data-dir={track.dir} key={`screen-${track.seq}`} style={layerStyle}>
                  <ScreenView key={cur.id} screen={cur} onInput={api.sendInput} />
                </div>
              )}
            </div>
            <div className="navbar" aria-hidden="true">
              <NavIcons />
            </div>
            {state.guidedBy && !state.freeze && !state.completed && (
              <div className="guided-chip" data-testid="guided-chip" aria-live="polite">
                <span className="guided-dot" aria-hidden="true" />
                {MOM_TEXT_FAMILY && state.guidedBy.chipSpoken ? state.guidedBy.chipSpoken : state.guidedBy.chip || `${state.guidedBy.name} is guiding you`}
              </div>
            )}
            {state.startedBy && !state.completed && (
              <TaskNotice key={`${state.startedBy.id}-${state.workflowTitle}`} from={state.startedBy.name} title={state.workflowTitle} titleSpoken={state.workflowTitleSpoken} />
            )}
            <div className="ripple-layer" aria-hidden="true">
              {ripples.map((r) => <span key={r.id} className="ripple" style={{ left: r.x, top: r.y }} />)}
            </div>
            <PointerRing pointer={frozen || offline ? null : state.pointer} containerRef={screenRef} screenId={cur?.id ?? ''} />
            {frozen && state.freeze && <FreezeOverlay freeze={state.freeze} />}
            {state.gate && !state.freeze && <GateOverlay gate={state.gate} />}
            {offline && <ConnectionOverlay lost={state.ready ? t('ui.connection_lost') : ''} reconnecting={state.ready ? t('ui.reconnecting') : ''} />}
          </div>
        </div>
      </div>
    </div>
  )
}
