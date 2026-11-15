import type { Contact, FamilyState } from '../protocol.ts'
import { avatarGradient, initialOf } from './avatars.ts'
import { HandsetIcon, Icon } from './Icons.tsx'

// The family circle: everyone who may be called, in the order they are called (1, 2, 3 ...), each with a live ring that
// shows where they are (waiting, ringing, missed, message delivered, on the call, finished). Clicking a person only
// chooses which simulated phone is shown below; it never acts for Mom. Every word comes from the language pack or the
// contact's own name.

type CircleStatus = 'waiting' | 'ringing' | 'missed' | 'packet' | 'connected' | 'ended'

function statusOf(family: FamilyState, id: string): CircleStatus {
  const phone = family.phones[id]
  if (!phone) return 'waiting'
  switch (phone.phase) {
    case 'ringing': return 'ringing'
    case 'missed': return 'missed'
    case 'chat': return 'packet'
    case 'connected': return 'connected'
    case 'ended': return 'ended'
    default: return 'waiting'
  }
}

export function FamilyCircle({ contacts, family, t, revealed, focusId, onFocus }: {
  contacts: Contact[]
  family: FamilyState
  t: (key: string) => string
  revealed: boolean
  focusId: string | null
  onFocus: (id: string) => void
}) {
  const label = (status: CircleStatus): string => {
    switch (status) {
      case 'ringing': return t('family.ringing')
      case 'missed': return t('family.no_answer')
      case 'packet': return `${t('family.no_answer')} · ${t('family.packet_sent')}`
      case 'connected': return t('family.connected')
      case 'ended': return t('family.call_ended')
      default: return ''
    }
  }
  return (
    <nav className="circle" data-testid="order-strip" data-revealed={revealed} data-active={family.active} data-outcome={family.outcome ?? ''} aria-label="Family circle">
      <div className="circle-title">
        <b>Family circle</b>
        <span>called in this order</span>
      </div>
      <ol className="circle-list">
        {contacts.map((c, i) => {
          const status = statusOf(family, c.id)
          const next = contacts[i + 1]
          const nextStatus = next ? statusOf(family, next.id) : 'waiting'
          return (
            <li key={c.id} className={`circle-item order-${status}`} data-testid={`order-${c.id}`} data-status={status} data-focus={focusId === c.id}>
              <button type="button" className="chip" onClick={() => onFocus(c.id)} title={`${c.name} · ${c.number}`}>
                <span className="chip-ring">
                  <span className="chip-avatar" style={{ background: avatarGradient(i) }} aria-hidden="true">{initialOf(c.name)}</span>
                  <span className="chip-order" aria-hidden="true">{i + 1}</span>
                  {status !== 'waiting' && (
                    <span className="chip-state" aria-hidden="true">
                      {status === 'ringing' && <HandsetIcon />}
                      {status === 'missed' && <HandsetIcon down />}
                      {status === 'packet' && <Icon name="checks" size={13} stroke={2.6} />}
                      {status === 'connected' && <HandsetIcon />}
                      {status === 'ended' && <Icon name="check" size={13} stroke={3} />}
                    </span>
                  )}
                </span>
                <span className="chip-name">
                  <span>{c.name.split(' ')[0]}</span>
                  {c.name.includes(' ') && <span className="chip-name-rest"> {c.name.slice(c.name.indexOf(' ') + 1)}</span>}
                </span>
                <span className="sr-only">{label(status)}</span>
              </button>
              {next && (
                <span className={`chip-arrow ${nextStatus !== 'waiting' ? 'lit' : ''}`} aria-hidden="true">
                  <Icon name="chevron" size={18} stroke={2.4} />
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
