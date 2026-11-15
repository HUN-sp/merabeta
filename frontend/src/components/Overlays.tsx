import type { Freeze } from '../protocol.ts'
import { FreezeIcon } from './Icons.tsx'
import { avatarGradient, initialOf } from './avatars.ts'

// ?mom_text=family: Mom's own screen shows her family's language big, with the English small underneath (REVIEW P2).
// Default: English only, as everywhere else (the video audience reads English).
export const MOM_TEXT_FAMILY = new URLSearchParams(location.search).get('mom_text') === 'family'

/** Big text in Mom's language (when switched on and available), English small underneath. */
export function Bilingual({ en, spoken, as: Tag, testId }: { en: string; spoken?: string; as: 'h2' | 'p'; testId: string }) {
  if (!MOM_TEXT_FAMILY || !spoken) return <Tag data-testid={testId}>{en}</Tag>
  return (
    <Tag data-testid={testId} lang="hi">{spoken}<small className="overlay-en" lang="en">{en}</small></Tag>
  )
}

// Both overlays sit on top of the phone screen and swallow every touch, so nothing underneath can be tapped.
const swallow = (e: { stopPropagation: () => void; preventDefault: () => void }) => {
  e.stopPropagation()
  e.preventDefault()
}

/** The calm protective screen. Shown while the family is being called. */
export function FreezeOverlay({ freeze }: { freeze: Freeze }) {
  return (
    <div
      className={`overlay freeze-overlay phase-${freeze.phase}`}
      data-testid="freeze-overlay"
      data-phase={freeze.phase}
      data-reason={freeze.reason}
      role="alert"
      onClick={swallow}
      onPointerDown={swallow}
      onTouchStart={swallow}
      onMouseDown={swallow}
    >
      {freeze.phase === 'connected' && freeze.contact ? (
        // Who is on the phone with her right now: a face (initial) and a name, not "calling..." any more.
        <div className="breathing freeze-caller" data-testid="freeze-caller">
          <span className="halo" /><span className="halo halo-2" />
          <span className="freeze-avatar" style={{ background: avatarGradient(freeze.contact.index) }}>{initialOf(freeze.contact.name)}</span>
        </div>
      ) : (
        <div className="breathing"><span className="halo" /><span className="halo halo-2" /><FreezeIcon phase={freeze.phase} /></div>
      )}
      {freeze.phase === 'connected' && freeze.contact && <b className="freeze-name" data-testid="freeze-name">{freeze.contact.name}</b>}
      <Bilingual as="h2" testId="freeze-title" en={freeze.title} spoken={freeze.titleSpoken} />
      <Bilingual as="p" testId="freeze-body" en={freeze.body} spoken={freeze.bodySpoken} />
      <div className="freeze-phase" aria-hidden="true">
        <i className="on" />
        <i className={freeze.phase !== 'calling' ? 'on' : ''} />
        <i className={freeze.phase === 'connected' ? 'on' : ''} />
      </div>
    </div>
  )
}

/** Before a risky step of a task the child sent: Mom waits calmly while the child confirms it is genuine. */
export function GateOverlay({ gate }: { gate: { title: string; body: string; name: string; titleSpoken: string; bodySpoken: string } }) {
  return (
    <div
      className="overlay freeze-overlay gate-overlay"
      data-testid="gate-overlay"
      role="alert"
      onClick={swallow}
      onPointerDown={swallow}
      onTouchStart={swallow}
      onMouseDown={swallow}
    >
      <div className="breathing freeze-caller">
        <span className="halo" /><span className="halo halo-2" />
        <span className="freeze-avatar" style={{ background: avatarGradient(0) }}>{initialOf(gate.name)}</span>
      </div>
      <Bilingual as="h2" testId="gate-title" en={gate.title} spoken={gate.titleSpoken} />
      <Bilingual as="p" testId="gate-body" en={gate.body} spoken={gate.bodySpoken} />
      <div className="spinner gate-spinner" aria-hidden="true" />
    </div>
  )
}

/** Shown when the connection drops (or before the first connection). Text comes from the pack once we have it. */
export function ConnectionOverlay({ lost, reconnecting }: { lost: string; reconnecting: string }) {
  return (
    <div
      className="overlay connection-overlay"
      data-testid="connection-overlay"
      role="status"
      onClick={swallow}
      onPointerDown={swallow}
      onTouchStart={swallow}
      onMouseDown={swallow}
    >
      <div className="spinner" aria-hidden="true" />
      {lost && <h2 data-testid="connection-lost">{lost}</h2>}
      {reconnecting && <p>{reconnecting}</p>}
    </div>
  )
}
