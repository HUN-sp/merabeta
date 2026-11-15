import { useEffect, useRef, useState } from 'react'
import { NOISE_OPTIONS, noiseMixer, useNoise, type NoiseKind } from '../audio/noise.ts'
import type { SessionApi } from '../useSession.ts'

// Operator-only control panel. Hidden from the main view (toggle: the faint dot in the corner, Ctrl+Alt+D, or ?panel=1).
// English labels on purpose: this is for the person running the demo, not for Mom or the family.

interface PackInfo {
  pack_id: string
  display_name: string
}

interface Usage {
  used: number
  limit: number | null
  warning: boolean
  reached: boolean
  live_apis: boolean
  offline_demo: boolean
}

export function DemoPanel({ api, onClose }: { api: SessionApi; onClose: () => void }) {
  const { state } = api
  const [packs, setPacks] = useState<PackInfo[]>([])
  const listRef = useRef<HTMLOListElement>(null)
  const noise = useNoise()
  const [usage, setUsage] = useState<Usage | null>(null)

  useEffect(() => {
    // Mode and live-call counter: refreshed every few seconds while the panel is open.
    const load = () =>
      fetch('/api/usage')
        .then((r) => r.json())
        .then((u: Usage) => setUsage(u))
        .catch(() => setUsage(null))
    void load()
    const timer = setInterval(load, 5000)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    fetch('/api/languages')
      .then((r) => r.json())
      .then((list: PackInfo[]) => setPacks(list))
      .catch(() => setPacks([]))
  }, [])

  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTop = list.scrollHeight
  }, [state.timeline.length])

  const s = state.struggle
  const frozen = state.freeze !== null

  return (
    <aside className="demo-panel" data-testid="demo-panel" aria-label="Demo controls">
      <header>
        <b>Demo controls</b>
        <button type="button" onClick={onClose} aria-label="Close demo controls" data-testid="panel-close">×</button>
      </header>

      <section>
        <div className="dp-buttons">
          <button type="button" data-testid="dp-reset" onClick={() => api.sendControl('reset_demo')}>Reset demo</button>
          <button type="button" data-testid="dp-resume" disabled={!frozen} onClick={() => api.sendControl('resume')}>Resume Mom</button>
        </div>
        <a className="dp-link" href="?view=setup" data-testid="dp-setup-link">Family setup</a>
        <a className="dp-link" href="?view=mom">Mom only view</a>
        <a className="dp-link" href="?view=record" data-testid="dp-record-link">Record voice files</a>
      </section>

      <section>
        <h4>Struggle score (live)</h4>
        <div className="dp-score" data-testid="dp-score" data-score={s?.struggle_score ?? 0}>
          <b>{s?.struggle_score ?? 0}</b>
          <span>
            taps {s?.wrong_tap_count ?? 0} + asks {s?.repeat_query_count ?? 0} + distress {s?.distress_detected ? 1 : 0}
          </span>
        </div>
        <div className="dp-muted">step {state.stepIndex + 1}/{state.stepTotal} · {frozen ? `frozen (${state.freeze?.phase})` : 'running'} · pack {state.packId}</div>
      </section>

      <section>
        <h4>Who answers the call</h4>
        {state.contacts.map((c) => (
          <div className="dp-row" key={c.id}>
            <span>{c.priority}. {c.name}</span>
            <span className="dp-seg" role="group" aria-label={`${c.name} answers`}>
              <button type="button" data-testid={`dp-answer-${c.id}`} aria-pressed={c.answers !== false}
                onClick={() => api.sendConfigure({ answers: { [c.id]: true } })}>Answers</button>
              <button type="button" data-testid={`dp-noanswer-${c.id}`} aria-pressed={c.answers === false}
                onClick={() => api.sendConfigure({ answers: { [c.id]: false } })}>No answer</button>
            </span>
          </div>
        ))}
        <div className="dp-muted">Changing this restarts the story.</div>
      </section>

      <section data-testid="dp-mode-section">
        <h4>Mode and live calls</h4>
        <div
          className="dp-muted"
          data-testid="dp-usage"
          data-mode={usage ? (usage.offline_demo ? 'offline' : usage.live_apis ? 'live' : 'mock') : 'unknown'}
          data-warning={usage?.warning ? 'true' : 'false'}
        >
          {usage === null
            ? 'status unavailable'
            : `${usage.offline_demo ? 'OFFLINE demo (no network)' : usage.live_apis ? 'LIVE APIs' : 'mock mode (no Gnani/Groq calls)'}`
              + ` · live calls ${usage.used}${usage.limit !== null ? ` / ${usage.limit}` : ' (no limit set)'}`
              + (usage.reached ? ' · LIMIT REACHED' : usage.warning ? ' · close to the limit' : '')}
        </div>
      </section>

      <section data-testid="dp-noise-section">
        <h4>Household noise test</h4>
        <select
          data-testid="dp-noise"
          value={noise.kind}
          onChange={(e) => void noiseMixer.setKind(e.target.value as NoiseKind)}
          aria-label="Household noise"
        >
          {NOISE_OPTIONS.map((o) => <option key={o.kind} value={o.kind}>{o.label}</option>)}
        </select>
        <label className="dp-level">
          Level {Math.round(noise.level * 100)}%
          <input
            type="range" min={0} max={100} step={5} value={Math.round(noise.level * 100)}
            data-testid="dp-noise-level" aria-label="Noise level"
            onChange={(e) => noiseMixer.setLevel(Number(e.target.value) / 100)}
          />
        </label>
        <div
          className="dp-muted"
          data-testid="dp-noise-state"
          data-kind={noise.kind}
          data-playing={noise.playing ? 'true' : 'false'}
          data-loading={noise.loading ? 'true' : 'false'}
          data-error={noise.error ? 'true' : 'false'}
          data-output-rms={noise.outputRms.toFixed(4)}
        >
          {noise.error
            ? 'Noise unavailable (could not load it from the backend).'
            : noise.kind === 'off'
              ? 'Off. Recordings are sent as they are.'
              : noise.loading
                ? 'Loading...'
                : 'Playing out loud, and mixed into every recording before speech-to-text.'}
        </div>
      </section>

      <section>
        <h4>Language pack</h4>
        <select
          data-testid="dp-pack"
          value={state.packId}
          onChange={(e) => api.sendConfigure({ pack_id: e.target.value, relation_words: {} })}
        >
          {packs.map((p) => <option key={p.pack_id} value={p.pack_id}>{p.display_name}</option>)}
        </select>
        <div className="dp-muted">Uses the pack's own relation words. Restarts the story.</div>
      </section>

      <section className="dp-timeline">
        <h4>Event timeline</h4>
        <ol ref={listRef} data-testid="dp-timeline">
          {state.timeline.map((e) => (
            <li key={e.seq} data-type={e.type}>
              <span className="tl-seq">{e.seq}</span>
              <b>{e.type}</b>
              <span className="tl-cause">{e.cause}</span>
              {e.detail && <span className="tl-detail">{e.detail}</span>}
            </li>
          ))}
        </ol>
      </section>
    </aside>
  )
}
