import type { Contact, FamilyState, Freeze } from '../protocol.ts'

// The live connection between Mom's phone (left) and the family phone (right). It always shows, so the picture never
// rearranges: a dashed grey line while nothing is happening, amber pulses while a family phone rings, purple message
// dots while the handover packet travels to someone's WhatsApp (this can happen at the same moment the next person is
// being called), and a solid green line while someone is on the call with Mom.

type LinkState = 'idle' | 'calling' | 'connected'

export function PhoneLink({ contacts, family, freeze }: { contacts: Contact[]; family: FamilyState; freeze: Freeze | null }) {
  const nameOf = (id: string) => contacts.find((c) => c.id === id)?.name.split(' ')[0] ?? ''
  const withPhase = (...phases: string[]) =>
    contacts.filter((c) => phases.includes(family.phones[c.id]?.phase ?? 'idle')).map((c) => c.id)

  const onCall = withPhase('connected', 'guiding')
  const ringing = withPhase('ringing')
  // A packet "in flight": delivered to someone who missed the call while the escalation is still going on.
  const packets = family.active ? withPhase('chat') : []

  const state: LinkState = onCall.length ? 'connected' : ringing.length ? 'calling' : 'idle'
  const captions: string[] = []
  if (onCall.length) captions.push(`${nameOf(onCall[0])} is with Mom`)
  else if (ringing.length) captions.push(`Calling ${nameOf(ringing[0])}…`)
  for (const id of packets) captions.push(`Message sent to ${nameOf(id)}`)
  if (!captions.length) captions.push(freeze ? 'Mom’s screen is protected' : 'Not connected yet')

  return (
    <div className="phone-link" data-testid="phone-link" data-state={state} data-packet={packets.length > 0} aria-live="polite">
      <div className="link-track" aria-hidden="true">
        <i className="link-end" />
        <span className="link-line">
          <b className="link-dot d1" />
          <b className="link-dot d2" />
          <b className="link-dot d3" />
          <b className="link-msg m1" />
          <b className="link-msg m2" />
        </span>
        <i className="link-end" />
      </div>
      <ul className="link-captions">
        {captions.map((c) => <li key={c}>{c}</li>)}
      </ul>
    </div>
  )
}
