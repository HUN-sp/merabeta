import { useEffect, useState } from 'react'
import type { SessionApi } from '../useSession.ts'
import { Conversation } from './Conversation.tsx'
import { DemoPanel } from './DemoPanel.tsx'
import { FamilyCircle } from './FamilyCircle.tsx'
import { FamilyStage, type ChildConsole } from './FamilyPhone.tsx'
import { BrandMark } from './Icons.tsx'
import { Phone } from './Phone.tsx'
import { PhoneLink } from './PhoneLink.tsx'
import { RealPhoneCard } from './RealPhoneCard.tsx'
import { ScenarioPicker } from './ScenarioPicker.tsx'

// The demo stage: Mom's phone and the conversation side by side. When the family is being reached, a third column opens
// with the family circle (everyone, in calling order) and ONE simulated family phone: whoever is being called right now.

export function Stage({ api, panelOpen, observing = false, scenario = '', onScenario }: {
  api: SessionApi; panelOpen: boolean; observing?: boolean; scenario?: string; onScenario?: (id: string) => void
}) {
  const { state, t } = api
  const [panel, setPanel] = useState(panelOpen)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.altKey && e.key.toLowerCase() === 'd') setPanel((p) => !p)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // The family only appears once Mom is actually being helped by them (a call has started) and stays until a new story begins.
  // With child-started tasks (?start=child) the child's own phone is on show from the start: they send the task.
  const childMode = state.waiting || state.startedBy !== null
  const childId = state.startedBy?.id ?? state.contacts.find((c) => c.role === 'son')?.id ?? state.contacts[0]?.id ?? null
  const forwardedTo = state.contacts.find((c) => state.family.phones[c.id]?.forwarded)?.id ?? null
  // Both phones are ALWAYS on screen (the family phone sits on its lock screen until someone calls or sends), so the
  // layout never jumps around mid-demo.
  const revealed = true

  // Which family phone is on show: whoever the call has reached most recently (the last person who is no longer idle).
  // Clicking a person in the circle looks at that phone instead, until the call moves on to someone new.
  let autoFocus: string | null = (childMode ? childId : forwardedTo) ?? state.contacts[0]?.id ?? null
  for (const c of state.contacts) if ((state.family.phones[c.id]?.phase ?? 'idle') !== 'idle') autoFocus = c.id
  const [pin, setPin] = useState<{ id: string | null; auto: string | null }>({ id: null, auto: null })
  if (pin.auto !== autoFocus) setPin({ id: null, auto: autoFocus })
  const focusId = pin.id ?? autoFocus

  const step = state.waiting ? '' : state.completed ? 'Done' : state.stepTotal > 0 ? `Step ${Math.min(state.stepIndex + 1, state.stepTotal)} of ${state.stepTotal}` : ''
  const child: ChildConsole | null = childMode && childId ? {
    contactId: childId, waiting: state.waiting, tasks: state.tasks, sentTitle: state.workflowTitle,
    progress: state.completed ? 'Mom finished it herself' : step ? `Mom is on ${step.toLowerCase()}` : '',
    onSend: (workflowId) => api.sendStartTask(workflowId, childId),
    approval: state.approval && state.approval.contactId === childId ? state.approval : null,
    onAnswer: (ok) => api.sendGateAnswer(childId, ok),
    forwarded: state.family.phones[childId]?.forwarded ?? null,
  } : null

  return (
    <main className={`demo-stage ${panel ? 'panel-open' : ''}`} data-testid="stage" data-pack={state.packId} data-view="stage">
      <header className="stage-head">
        <div className="brand">
          <BrandMark size={32} />
          <b>MeraBeta</b>
          <span className="brand-tag">{observing ? 'Prototype · real phone, simulated family' : 'Prototype · simulated phone'}</span>
        </div>
        <div className="stage-task" aria-live="polite">
          {state.waiting ? <b>Waiting for a task from {state.contacts.find((c) => c.id === childId)?.name ?? 'the family'}</b> : state.workflowTitle && <b>{state.workflowTitle}</b>}
          {step && <span>{step}</span>}
        </div>
        <div className="stage-tools">
          {!observing && onScenario && <ScenarioPicker value={scenario} onChange={onScenario} />}
        </div>
      </header>

      <div className="stage-row" data-revealed={revealed}>
        <section className="mom-col">
          {observing ? <RealPhoneCard api={api} /> : <Phone api={api} fill />}
        </section>
        <PhoneLink contacts={state.contacts} family={state.family} freeze={state.freeze} />
        {!observing && (
          <section className="convo-col">
            <Conversation api={api} />
          </section>
        )}
        <aside className="family-col" data-testid="family-col" data-revealed={revealed} aria-hidden={!revealed}>
          <div className="family-inner">
            <FamilyCircle
              contacts={state.contacts}
              family={state.family}
              t={t}
              revealed={revealed}
              focusId={focusId}
              onFocus={(id) => setPin({ id, auto: autoFocus })}
            />
            <FamilyStage
              contacts={state.contacts}
              phones={state.family.phones}
              t={t}
              speakingId={state.familySpeaking}
              focusId={focusId}
              onResume={() => api.sendControl('resume')}
              onGuide={observing ? undefined : (id) => api.sendFamilyGuide(id)}
              onPoint={(id, elementId) => api.sendFamilyPoint(id, elementId)}
              child={child}
            />
          </div>
        </aside>
      </div>

      <button type="button" className="panel-hotspot" data-testid="panel-toggle" aria-label="Demo controls" onClick={() => setPanel((p) => !p)} />
      {panel && <DemoPanel api={api} onClose={() => setPanel(false)} />}
    </main>
  )
}
