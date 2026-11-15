import { useEffect, useRef, useState, type CSSProperties } from 'react'
import type { Contact, FamilyPhoneState, Forwarded, GuideView, Packet } from '../protocol.ts'
import { avatarGradient, initialOf } from './avatars.ts'
import { HandsetIcon, Icon, SendIcon, StatusIcons } from './Icons.tsx'
import { useClock } from '../clock.ts'

// Simulated family phones. ORIGINAL design: no real app's logo, colours or layout.
// Privacy by construction: these components only receive FamilyPhoneState, which is built from call_*, whatsapp_sent
// and the contact's own briefing. They have no access to Mom's screen, her transcripts or anything she typed.
//
// All phones stay mounted (so each keeps its own call state and countdown); only the focused one is shown. When the
// focus moves on to the next person the old phone slides away and the next one slides in.

export const FP_W = 330
export const FP_H = 620

const EMPTY_PHONE = (contactId: string): FamilyPhoneState => ({
  contactId, phase: 'idle', ringSeconds: 0, ringStartedAt: 0, reasonLine: '', packet: null, briefing: null, sawMissedCall: false, view: null, forwarded: null, takenOver: null,
})

/** Whole seconds left of a ring, updated a few times a second. */
function useCountdown(startedAt: number, seconds: number, running: boolean): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => setNow(Date.now()), 150)
    return () => clearInterval(timer)
  }, [running, startedAt])
  if (!running) return seconds
  return Math.max(0, Math.ceil(seconds - (now - startedAt) / 1000))
}

/** mm:ss since this call connected. */
function useCallTimer(running: boolean): string {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => {
      clearInterval(timer)
      setSeconds(0)
    }
  }, [running])
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
}

function Avatar({ name, index, size }: { name: string; index: number; size: number }) {
  return (
    <span className="fp-avatar" style={{ width: size, height: size, fontSize: size * 0.42, background: avatarGradient(index) }} aria-hidden="true">
      {initialOf(name)}
    </span>
  )
}

/** The scannable Context Handover Packet: task, stuck button, redacted screen, Mom's last 3 sentences. */
export function PacketCard({ packet, t }: { packet: Packet; t: (key: string) => string }) {
  const reasonKey = packet.reason === 'high_risk' ? 'packet.reason.high_risk' : 'packet.reason.struggle'
  const snapshot = packet.screen_snapshot
  return (
    <article className="packet" data-testid="packet-card" data-packet-id={packet.packet_id} data-reason={packet.reason}>
      <header className="packet-head">
        <span className="packet-alert" aria-hidden="true"><Icon name="bell" size={18} stroke={2.2} /></span>
        <div>
          <strong data-testid="packet-title">{t('packet.title')}</strong>
          <span className="packet-chip">{t(reasonKey)}</span>
        </div>
      </header>

      <div className="packet-row">
        <span className="packet-label">{t('packet.workflow')}</span>
        <b data-testid="packet-task">{packet.workflow.name}</b>
      </div>

      <div className="packet-row packet-stuck">
        <span className="packet-label">{t('packet.stuck')}</span>
        <b data-testid="packet-stuck">{packet.stuck_on.display_name ?? packet.stuck_on.spoken_name}</b>
        <small>{packet.stuck_on.label}</small>
      </div>

      <div className="packet-snap" data-testid="packet-snapshot">
        <div className="packet-snap-title">{t('packet.screen')} · {snapshot.title}</div>
        <div className="snap-list">
          {snapshot.elements.map((el) => (
            <span key={el.id} className={`snap-el ${el.target ? 'snap-target' : ''}`} data-target={el.target}>
              {el.value ? `${el.label}: ${el.value}` : el.label}
            </span>
          ))}
        </div>
      </div>

      <div className="packet-said" data-testid="packet-said">
        <span className="packet-label">{t('packet.said')}</span>
        <ol>
          {packet.last_transcripts.length === 0 && <li className="packet-empty">—</li>}
          {packet.last_transcripts.map((line, i) => <li key={i}>{line}</li>)}
        </ol>
      </div>

      <footer className="packet-foot">{t('packet.footer')}</footer>
    </article>
  )
}

interface PhoneProps {
  contact: Contact
  index: number
  phone: FamilyPhoneState
  t: (key: string) => string
  speaking: boolean
  scale: number
  position: 'current' | 'before' | 'after'
  onResume: () => void
  onGuide?: () => void
  onPoint?: (elementId: string) => void
}

const SIGNAL_LABELS: Record<string, string> = { link: 'Has a link', code: 'Mentions a code / PIN', money: 'About money', urgent: 'Says to hurry' }

/** The message Mom asked about, as the helper forwarded it to the child (redacted). */
function ForwardedCard({ msg }: { msg: Forwarded }) {
  return (
    <div className="fp-forward" data-testid="forwarded-card">
      <span className="fp-forward-head"><Icon name="mail" size={16} /> Mom asked about this message</span>
      <b className="fp-forward-from">{msg.from}</b>
      <p className="fp-forward-text">{msg.text}</p>
      <div className="fp-forward-signals">
        {msg.signals.length === 0 && <span className="fp-signal fp-signal-ok">Nothing risky found</span>}
        {msg.signals.map((s) => <span key={s} className="fp-signal" data-testid={`signal-${s}`}>{SIGNAL_LABELS[s] ?? s}</span>)}
      </div>
    </div>
  )
}

/** On the child's own phone, before any call: pick a task to send to Mom, then watch her progress (REVIEW P1 #5). */
export interface ChildConsole {
  contactId: string
  waiting: boolean
  tasks: { id: string; title: string }[]
  sentTitle: string
  progress: string
  onSend: (workflowId: string) => void
  /** a risky step waiting for the child's answer (REVIEW P2) */
  approval: { workflow: string; button: string; step: number; total: number } | null
  onAnswer: (ok: boolean) => void
  forwarded: Forwarded | null
}

function ChildConsoleView({ console: c }: { console: ChildConsole }) {
  if (c.waiting) {
    return (
      <div className="fp-body fp-child" data-testid="child-console">
        <span className="fp-kicker"><Icon name="shield" size={16} stroke={2.2} /> MeraBeta</span>
        <b className="fp-child-title">Help Mom with…</b>
        <span className="fp-muted">Mom's phone will guide her in your voice. It never taps for her.</span>
        <div className="fp-task-list">
          {c.tasks.map((task) => (
            <button type="button" key={task.id} className="fp-task" data-testid={`child-task-${task.id}`} onClick={() => c.onSend(task.id)}>
              <span>{task.title}</span>
              <SendIcon />
            </button>
          ))}
        </div>
      </div>
    )
  }
  if (c.approval) {
    return (
      <div className="fp-body fp-child fp-gate" data-testid="child-approval">
        <span className="fp-kicker"><Icon name="shield" size={16} stroke={2.2} /> MeraBeta · check needed</span>
        <b className="fp-child-title">Mom is about to press {c.approval.button}</b>
        <span className="fp-child-progress">{c.approval.workflow} · step {c.approval.step} of {c.approval.total}</span>
        <span className="fp-muted">This is a risky screen (a code, PIN or money). Her screen is waiting for you. Did you send this task, and is it genuine?</span>
        <div className="fp-gate-actions">
          <button type="button" className="fp-gate-yes" data-testid="gate-yes" onClick={() => c.onAnswer(true)}>Yes, go ahead</button>
          <button type="button" className="fp-gate-no" data-testid="gate-no" onClick={() => c.onAnswer(false)}>No, stop her</button>
        </div>
      </div>
    )
  }
  return (
    <div className="fp-body fp-child" data-testid="child-console">
      <span className="fp-kicker"><Icon name="shield" size={16} stroke={2.2} /> MeraBeta</span>
      <span className="fp-child-sent" data-testid="child-sent"><Icon name="checks" size={18} stroke={2.6} /> Sent to Mom</span>
      <b className="fp-child-title">{c.sentTitle}</b>
      <span className="fp-child-progress" data-testid="child-progress">{c.progress}</span>
      {c.forwarded ? <ForwardedCard msg={c.forwarded} /> : (
        <span className="fp-muted">You will be called only if she gets stuck or reaches a risky screen.</span>
      )}
    </div>
  )
}

/** Guiding Mom's screen from the family phone: a redacted live list of what is on her screen. Tapping a row moves
 *  the red ring on HER phone to that button. Nothing is tapped for her (REVIEW P1 #9). */
function GuideViewPanel({ view, onPoint }: { view: GuideView; onPoint?: (elementId: string) => void }) {
  return (
    <div className="fp-body fp-guide" data-testid="guide-view">
      <span className="fp-kicker"><Icon name="shield" size={16} stroke={2.2} /> Guiding Mom's screen</span>
      {view.step && <span className="fp-guide-step">{view.step.name} · step {view.step.index + 1} of {view.step.total}</span>}
      <div className="fp-guide-screen">
        <div className="fp-guide-title">{view.snapshot.title}</div>
        <div className="fp-guide-list">
          {view.snapshot.elements.filter((el) => el.kind !== 'text' && el.kind !== 'banner').map((el) => (
            <button
              type="button"
              key={el.id}
              className={`fp-guide-el ${view.ringOn === el.id ? 'on' : ''} ${el.target ? 'next' : ''}`}
              data-testid={`guide-el-${el.id}`}
              data-ring={view.ringOn === el.id}
              onClick={() => onPoint?.(el.id)}
            >
              <span>{el.value ? `${el.label}: ${el.value}` : el.label}</span>
              {el.target && <small>next step</small>}
            </button>
          ))}
        </div>
      </div>
      <span className="fp-muted">Tap a button to show Mom where to press. Only the ring moves; she taps herself.</span>
    </div>
  )
}

function FamilyPhone({ contact, index, phone, t, speaking, scale, position, onResume, onGuide, onPoint, child }: PhoneProps & { child?: ChildConsole }) {
  const clock = useClock()
  const remaining = useCountdown(phone.ringStartedAt, phone.ringSeconds, phone.phase === 'ringing')
  const progress = phone.ringSeconds > 0 ? remaining / phone.ringSeconds : 0
  const callTime = useCallTimer(phone.phase === 'connected')

  return (
    <div className="fp-slot" data-position={position} aria-hidden={position !== 'current'}>
      <div className="fp-box" style={{ width: FP_W * scale, height: FP_H * scale }}>
        <div
          className={`fp phase-${phone.phase}`}
          style={{ width: FP_W, height: FP_H, transform: `scale(${scale})` }}
          data-testid={`fp-${contact.id}`}
          data-phase={phone.phase}
          data-priority={contact.priority}
          data-focus={position === 'current'}
        >
          <div className="fp-camera" aria-hidden="true" />
          <div className="fp-screen">
            <div className="fp-status" aria-hidden="true">
              <span>{clock.time}</span>
              <StatusIcons />
            </div>

            {phone.phase === 'idle' && child && <ChildConsoleView console={child} />}

            {phone.phase === 'idle' && !child && (
              <div className="fp-body fp-idle">
                <b className="fp-clock">{clock.time}</b>
                <span className="fp-date">{clock.date}</span>
                <div className="fp-owner">
                  <Avatar name={contact.name} index={index} size={60} />
                  <span className="fp-name">{contact.name}</span>
                  <span className="fp-number">{contact.number}</span>
                </div>
                {phone.forwarded ? <ForwardedCard msg={phone.forwarded} /> : (
                  <div className="fp-lock-card"><Icon name="bell" size={18} />{t('family.idle')}</div>
                )}
              </div>
            )}

            {phone.phase === 'ringing' && (
              <div className="fp-body fp-ringing">
                <span className="fp-kicker"><HandsetIcon /> Incoming call</span>
                <span className="fp-incoming">{t('family.incoming_call')}</span>
                <div className="fp-ringwrap">
                  <span className="ripple-ring" /><span className="ripple-ring r2" /><span className="ripple-ring r3" />
                  <svg className="fp-ringsvg" viewBox="0 0 100 100" aria-hidden="true">
                    <circle cx="50" cy="50" r="46" className="fp-ring-bg" />
                    <circle cx="50" cy="50" r="46" className="fp-ring-fg" strokeDasharray={`${progress * 289} 289`} />
                  </svg>
                  <Avatar name={contact.name} index={index} size={104} />
                </div>
                <span className="fp-name fp-name-big">{contact.name}</span>
                <span className="fp-number">{contact.number}</span>
                <span className="fp-ringing-label">{t('family.ringing')} <b data-testid={`fp-countdown-${contact.id}`}>{remaining}</b></span>
                <div className="fp-actions" aria-hidden="true">
                  <span className="fp-btn fp-decline"><span className="fp-btn-dot"><HandsetIcon down /></span><i>{t('family.decline')}</i></span>
                  <span className="fp-btn fp-answer"><span className="fp-btn-dot"><HandsetIcon /></span><i>{t('family.answer')}</i></span>
                </div>
              </div>
            )}

            {phone.phase === 'missed' && (
              <div className="fp-body fp-missed">
                <Avatar name={contact.name} index={index} size={84} />
                <span className="fp-name fp-name-big">{contact.name}</span>
                <b className="fp-missed-title"><HandsetIcon down /> {t('family.missed_call')}</b>
                <span className="fp-number">{contact.number} · 10:25</span>
                <span className="fp-muted">{t('family.no_answer')}</span>
                {phone.takenOver && <span className="fp-taken" data-testid={`fp-taken-${contact.id}`}>{phone.takenOver}</span>}
                {phone.reasonLine && (
                  <span className="fp-reason" data-testid={`fp-reason-${contact.id}`}><Icon name="calendar" size={16} />{t(phone.reasonLine)}</span>
                )}
                <div className="fp-actions fp-actions-quiet" aria-hidden="true">
                  <span className="fp-btn"><span className="fp-btn-dot"><HandsetIcon /></span><i>Call back</i></span>
                  <span className="fp-btn"><span className="fp-btn-dot"><Icon name="mail" size={22} /></span><i>Message</i></span>
                </div>
              </div>
            )}

            {phone.phase === 'chat' && phone.packet && (
              <div className="fp-body fp-chat">
                <div className="fp-chat-head">
                  <span className="fp-chat-back" aria-hidden="true"><Icon name="back" size={22} stroke={2.4} /></span>
                  <span className="fp-chat-logo" aria-hidden="true"><Icon name="shield" size={18} stroke={2.2} /></span>
                  <div className="fp-chat-title">
                    <b>MeraBeta</b>
                    <small>{t('family.chat_title')}</small>
                  </div>
                  <span className="fp-chat-more" aria-hidden="true"><Icon name="more" size={22} /></span>
                </div>
                <div className="fp-chat-area">
                  <div className="fp-pill">Today</div>
                  {phone.takenOver && (
                    <div className="fp-pill fp-pill-taken" data-testid={`fp-taken-${contact.id}`}>{phone.takenOver}</div>
                  )}
                  {phone.sawMissedCall && (
                    <div className="fp-pill fp-pill-missed"><HandsetIcon down /> {t('family.missed_call')} · 10:25</div>
                  )}
                  <div className="fp-bubble">
                    <PacketCard packet={phone.packet} t={t} />
                    <span className="fp-delivered" data-testid={`fp-delivered-${contact.id}`}>
                      <time>10:26</time><Icon name="checks" size={15} stroke={2.6} /> {t('family.packet_sent')}
                    </span>
                  </div>
                </div>
                <div className="fp-chat-composer" aria-hidden="true">
                  <span className="fp-chat-input">Message</span>
                  <span className="fp-chat-send"><SendIcon /></span>
                </div>
              </div>
            )}

            {phone.phase === 'connected' && (
              <div className="fp-body fp-connected">
                <span className="fp-kicker"><HandsetIcon /> Voice call</span>
                <div className={`fp-voicewrap ${speaking ? 'on' : ''}`}>
                  <span className="ripple-ring" /><span className="ripple-ring r2" />
                  <Avatar name={contact.name} index={index} size={phone.view ? 60 : 84} />
                </div>
                <span className="fp-name fp-name-big">{contact.name}</span>
                <span className="fp-connected-line">
                  <b data-testid={`fp-connected-${contact.id}`}>{t('family.connected')}</b>
                  <time>{callTime}</time>
                </span>
                <div className={`fp-wave ${speaking ? 'fp-wave-on' : ''}`} aria-hidden="true"><i /><i /><i /><i /><i /><i /><i /></div>
                <p className="fp-briefing" data-testid={`fp-briefing-${contact.id}`}>{phone.briefing}</p>
                {phone.view ? (
                  // Where Mom is stuck, right now (read-only; her screen is paused until you unlock it).
                  <div className="fp-mini" data-testid={`fp-mini-${contact.id}`}>
                    <span className="fp-mini-head">Mom's screen (paused) · {phone.view.snapshot.title}</span>
                    <div className="snap-list">
                      {phone.view.snapshot.elements.filter((el) => el.kind !== 'text' && el.kind !== 'banner').map((el) => (
                        <span key={el.id} className={`snap-el ${el.target ? 'snap-target' : ''}`} data-target={el.target}>{el.label}</span>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="fp-controls" aria-hidden="true">
                    <span className="fp-ctl"><Icon name="mute" size={22} /></span>
                    <span className="fp-ctl"><Icon name="keypad" size={22} stroke={3} /></span>
                    <span className="fp-ctl"><Icon name="video" size={22} /></span>
                  </div>
                )}
                {onGuide && (
                  <button type="button" className="fp-guide-btn" data-testid={`fp-guide-${contact.id}`} onClick={onGuide}>
                    Unlock and guide her screen
                  </button>
                )}
                <button type="button" className="fp-resume" data-testid={`fp-resume-${contact.id}`} onClick={onResume}>
                  {t('family.resume')}
                </button>
              </div>
            )}

            {phone.phase === 'guiding' && phone.view && <GuideViewPanel view={phone.view} onPoint={onPoint} />}

            {phone.phase === 'ended' && (
              <div className="fp-body fp-ended">
                <Avatar name={contact.name} index={index} size={84} />
                <span className="fp-name fp-name-big">{contact.name}</span>
                <span className="fp-muted">{t('family.call_ended')}</span>
                <span className="fp-ended-check" aria-hidden="true"><Icon name="check" size={26} stroke={3} /></span>
              </div>
            )}

            <div className="fp-nav" aria-hidden="true"><i /></div>
          </div>
        </div>
      </div>
      <div className="fp-sim" data-testid={`fp-sim-${contact.id}`}>
        <span className="fp-sim-dot" aria-hidden="true" />
        {t('family.sim_label')}
      </div>
    </div>
  )
}

/** One simulated phone is shown at a time (whoever is being called); the others wait out of sight, ready to slide in. */
export function FamilyStage({ contacts, phones, t, speakingId, focusId, onResume, onGuide, onPoint, child }: {
  contacts: Contact[]
  phones: Record<string, FamilyPhoneState>
  t: (key: string) => string
  speakingId: string | null
  focusId: string | null
  onResume: () => void
  onGuide?: (contactId: string) => void
  onPoint?: (contactId: string, elementId: string) => void
  child?: ChildConsole | null
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [scale, setScale] = useState(0.8)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    // Leave room for the simulation caption under the phone.
    const update = () => setScale(Math.max(0.4, Math.min(1.24, (el.clientHeight - 52) / FP_H, el.clientWidth / FP_W)))
    update()
    const observer = new ResizeObserver(update)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const focusIndex = Math.max(0, contacts.findIndex((c) => c.id === focusId))
  return (
    <div className="fp-stage" ref={ref} data-testid="fp-stage" style={{ '--fp-scale': scale } as CSSProperties}>
      {contacts.map((c, i) => (
        <FamilyPhone
          key={c.id}
          contact={c}
          index={i}
          phone={phones[c.id] ?? EMPTY_PHONE(c.id)}
          t={t}
          speaking={speakingId === c.id}
          scale={scale}
          position={i === focusIndex ? 'current' : i < focusIndex ? 'before' : 'after'}
          onResume={onResume}
          onGuide={onGuide ? () => onGuide(c.id) : undefined}
          onPoint={onPoint ? (elementId) => onPoint(c.id, elementId) : undefined}
          child={child && child.contactId === c.id ? child : undefined}
        />
      ))}
    </div>
  )
}
