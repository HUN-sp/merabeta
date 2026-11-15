import type { SessionApi } from '../useSession.ts'

// Shown on the laptop stage instead of the simulated phone when a REAL Android phone owns the session.
// Mom's screen is in her hand; this card only says how she is doing. It has no buttons that act for her.
export function RealPhoneCard({ api }: { api: SessionApi }) {
  const { state } = api
  const waiting = state.conn !== 'open' || !state.ready
  const score = state.struggle?.struggle_score ?? 0
  const dots = Array.from({ length: state.stepTotal }, (_, i) => (i < state.stepIndex || state.completed ? 'done' : i === state.stepIndex ? 'now' : ''))
  return (
    <section className="real-card" data-testid="real-phone-card" data-waiting={waiting} data-frozen={state.freeze !== null}>
      <div className="real-card-phone" aria-hidden="true">
        <span className="real-card-dot" data-state={waiting ? 'wait' : state.freeze ? 'freeze' : 'ok'} />
      </div>
      <h2>{waiting ? 'Waiting for the real phone…' : 'Real phone connected'}</h2>
      {waiting ? (
        <p>Start the helper on the phone (MeraBeta Helper app). This page connects by itself.</p>
      ) : (
        <>
          <p className="real-card-task">{state.workflowTitle}</p>
          <div className="steps" aria-label="progress">{dots.map((d, i) => <i key={i} className={d} />)}</div>
          <p>{state.completed ? 'All steps done' : `Step ${state.stepIndex + 1} of ${state.stepTotal}`}</p>
          <p className="real-card-meta" data-testid="real-card-score">Struggle score {score}</p>
          {state.freeze && <p className="real-card-freeze">Screen frozen: {state.freeze.reason === 'high_risk' ? 'risky screen' : 'stuck'}. The family is being called.</p>}
          {state.transcript && <p className="real-card-meta">She said: {state.transcript}</p>}
        </>
      )}
      <p className="real-card-note">Prototype. Calls and WhatsApp on the side phones are simulated.</p>
    </section>
  )
}
