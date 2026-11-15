import { useCallback, useEffect, useRef, useState } from 'react'
import { Recorder } from '../audio/recorder.ts'

// "Record your voice files": records from the microphone and saves proper .wav files for you.
//   reference voice  -> reference_voice.wav in the project folder (the voice that gets cloned)
//   test sentences   -> inputs/benchmark/*.wav plus clips.json (what the noise benchmark uses)
// The files are saved by the backend on THIS computer only. English labels (operator screen).

interface Intent { value: string; label: string }
interface Clip { id: string; file: string; reference: string; intent: string; needs_conversion: boolean; seconds: number | null }
interface Overview {
  reference: { exists: boolean; seconds?: number | null; sample_rate?: number; has_previous?: boolean; unreadable?: boolean }
  clips: Clip[]
  counts: Record<string, number>
  recommended_clips: number
  limits: { reference_seconds: [number, number]; clip_seconds: [number, number] }
  intents: Intent[]
  embedding_exists: boolean
}
type Suggestions = Record<string, string[] | string>

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}.${Math.floor((s % 1) * 10)}`

interface CaptureProps {
  id: string
  minSeconds: number
  maxSeconds: number
  saveUrl: string
  fileName: string
  saveLabel: string
  /** a reason the recording cannot be saved yet (for example, the sentence has not been typed) */
  blocker?: string
  onSaved: (overview: Overview) => void
}

type Phase = 'idle' | 'recording' | 'review' | 'saving' | 'saved'

function Capture({ id, minSeconds, maxSeconds, saveUrl, fileName, saveLabel, blocker, onSaved }: CaptureProps) {
  const recorderRef = useRef<Recorder | null>(null)
  const startedAt = useRef(0)
  const [phase, setPhase] = useState<Phase>('idle')
  const [elapsed, setElapsed] = useState(0)
  const [level, setLevel] = useState(0)
  const [take, setTake] = useState<{ wav: ArrayBuffer; seconds: number; rate: number; url: string } | null>(null)
  const [error, setError] = useState('')

  const clearTake = useCallback(() => {
    setTake((t) => {
      if (t) URL.revokeObjectURL(t.url)
      return null
    })
  }, [])

  useEffect(() => () => void recorderRef.current?.cancel(), [])

  useEffect(() => {
    if (phase !== 'recording') return
    const timer = setInterval(() => {
      setElapsed((performance.now() - startedAt.current) / 1000)
      setLevel(Math.min(1, (recorderRef.current?.level ?? 0) * 5))
    }, 80)
    return () => clearInterval(timer)
  }, [phase])

  const stop = useCallback(async () => {
    const recorder = recorderRef.current
    recorderRef.current = null
    const result = await recorder?.stop()
    if (!result) {
      setPhase('idle')
      setError('Nothing was recorded. Check that the right microphone is selected, then try again.')
      return
    }
    const url = URL.createObjectURL(new Blob([result.wav], { type: 'audio/wav' }))
    setTake({ ...result, url })
    setPhase('review')
  }, [])

  useEffect(() => {
    if (phase === 'recording' && elapsed >= maxSeconds) void stop()
  }, [phase, elapsed, maxSeconds, stop])

  const start = async () => {
    setError('')
    clearTake()
    const recorder = new Recorder()
    recorderRef.current = recorder
    try {
      await recorder.start({ raw: true })
    } catch {
      recorderRef.current = null
      setError('The microphone is blocked or missing. In Chrome, click the lock icon next to the address, allow "Microphone", then try again.')
      return
    }
    startedAt.current = performance.now()
    setElapsed(0)
    setPhase('recording')
  }

  const save = async () => {
    if (!take) return
    setPhase('saving')
    setError('')
    try {
      const response = await fetch(saveUrl, { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: take.wav })
      const body = (await response.json().catch(() => ({}))) as { detail?: string; overview?: Overview }
      if (!response.ok) {
        setError(typeof body.detail === 'string' ? body.detail : 'Saving failed. Please try again.')
        setPhase('review')
        return
      }
      clearTake()
      setPhase('saved')
      if (body.overview) onSaved(body.overview)
    } catch {
      setError('Could not reach the app to save the file. Is it still running?')
      setPhase('review')
    }
  }

  const tooShort = elapsed < minSeconds
  const seconds = take?.seconds ?? elapsed
  return (
    <div className="rec" data-testid={`${id}-capture`} data-phase={phase}>
      {(phase === 'idle' || phase === 'saved') && (
        <button type="button" className="rec-big" data-testid={`${id}-start`} onClick={() => void start()}>
          <span className="rec-dot" /> {phase === 'saved' ? 'Record another' : 'Start recording'}
        </button>
      )}

      {phase === 'recording' && (
        <>
          <div className="rec-live">
            <span className="rec-dot rec-dot-on" />
            <b data-testid={`${id}-timer`}>{fmt(elapsed)}</b>
            <div className="rec-meter" aria-hidden="true"><i data-testid={`${id}-level`} style={{ width: `${Math.round(level * 100)}%` }} /></div>
          </div>
          <div className="rec-bar" aria-hidden="true">
            <i style={{ width: `${Math.min(100, (elapsed / maxSeconds) * 100)}%` }} />
            <u style={{ left: `${(minSeconds / maxSeconds) * 100}%` }} />
          </div>
          <p className="rec-hint">
            {tooShort ? `Keep going: at least ${minSeconds} seconds (${Math.ceil(minSeconds - elapsed)} s to go).` : 'Good. Stop whenever you are done.'}
            {` It stops by itself at ${maxSeconds} seconds.`}
          </p>
          <button type="button" className="rec-big rec-stop" data-testid={`${id}-stop`} onClick={() => void stop()}>
            <span className="rec-square" /> Stop
          </button>
        </>
      )}

      {(phase === 'review' || phase === 'saving') && take && (
        <>
          <audio controls src={take.url} data-testid={`${id}-preview`} className="rec-audio" />
          <p className="rec-hint" data-testid={`${id}-length`}>
            {seconds.toFixed(1)} seconds · {Math.round(take.rate / 100) / 10} kHz mono WAV. Listen to it before you save.
          </p>
          <div className="rec-actions">
            <button type="button" className="primary" data-testid={`${id}-save`} disabled={phase === 'saving' || !!blocker}
              onClick={() => void save()}>{phase === 'saving' ? 'Saving…' : saveLabel}</button>
            <a className="rec-link" data-testid={`${id}-download`} href={take.url} download={fileName}>Download the .wav</a>
            <button type="button" data-testid={`${id}-again`} onClick={() => { clearTake(); setPhase('idle') }}>Record again</button>
          </div>
          {blocker && <p className="rec-hint rec-warn">{blocker}</p>}
        </>
      )}

      {phase === 'saved' && <p className="rec-ok" data-testid={`${id}-saved`}>Saved.</p>}
      {error && <p className="rec-error" role="alert" data-testid={`${id}-error`}>{error}</p>}
    </div>
  )
}

export function RecordScreen() {
  const [overview, setOverview] = useState<Overview | null>(null)
  const [suggestions, setSuggestions] = useState<Suggestions>({})
  const [intent, setIntent] = useState('HELP')
  const [said, setSaid] = useState('')
  const [loadError, setLoadError] = useState(false)

  const load = useCallback(() => {
    fetch('/api/recordings')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((o: Overview) => { setOverview(o); setLoadError(false) })
      .catch(() => setLoadError(true))
  }, [])

  useEffect(() => {
    load()
    fetch('/api/recordings/suggestions').then((r) => r.json()).then(setSuggestions).catch(() => undefined)
  }, [load])

  const removeClip = async (id: string) => {
    const response = await fetch(`/api/recordings/clips/${id}`, { method: 'DELETE' })
    if (response.ok) setOverview(((await response.json()) as { overview: Overview }).overview)
  }
  const removeReference = async () => {
    await fetch('/api/recordings/reference', { method: 'DELETE' })
    load()
  }

  const chips = Array.isArray(suggestions[intent]) ? (suggestions[intent] as string[]) : []
  const counts = overview?.counts ?? {}
  const total = overview?.clips.length ?? 0
  const labelOf = (value: string) => overview?.intents.find((i) => i.value === value)?.label ?? value

  return (
    <main className="setup rec-page" data-testid="record-page">
      <h1>Record your voice files</h1>
      <p className="setup-note">
        Speak into your microphone and this page saves proper <code>.wav</code> files for you, in the right folders. Nothing is uploaded
        anywhere: the files stay on this computer. Use a quiet room and speak normally.
      </p>
      {loadError && <p className="setup-errors" data-testid="rec-load-error">Could not reach the app. Is it still running?</p>}

      <section data-testid="rec-reference">
        <h2>1. Your reference voice <small>(the voice the helper will copy)</small></h2>
        <p className="setup-note">
          Read anything aloud for 10 to 20 seconds, for example a few sentences about your day, the way you would talk to your mother. Between
          5 and 30 seconds is allowed.
        </p>
        {overview?.reference.exists && (
          <p className="rec-ok" data-testid="rec-reference-status">
            Saved: <b>reference_voice.wav</b>{overview.reference.seconds ? ` (${overview.reference.seconds} s)` : ''}.
            {overview.reference.has_previous ? ' The previous take is kept as reference_voice.previous.wav.' : ''}
            {' '}<button type="button" className="rec-small" onClick={() => void removeReference()}>Delete</button>
            <audio controls className="rec-audio" src="/api/recordings/reference.wav" data-testid="rec-reference-player" />
            {overview.embedding_exists && (
              <span className="rec-hint rec-warn"> A cloned voice was already made from an earlier recording; it will be rebuilt from this one before the real voice is used.</span>
            )}
          </p>
        )}
        {overview && (
          <Capture
            id="ref" minSeconds={overview.limits.reference_seconds[0]} maxSeconds={overview.limits.reference_seconds[1]}
            saveUrl="/api/recordings/reference" fileName="reference_voice.wav" saveLabel="Save as reference_voice.wav"
            onSaved={setOverview}
          />
        )}
      </section>

      <section data-testid="rec-clips">
        <h2>2. Test sentences <small>(for the noise test)</small></h2>
        <p className="setup-note">
          Record short sentences (1 to 30 seconds, ideally 3 to 8), one sentence per recording, said the way your mother would say them.
          About {overview?.recommended_clips ?? 10} to 20 in total, a mix of all three kinds.
        </p>
        <div className="rec-form">
          <label>Kind of sentence
            <select data-testid="clip-intent" value={intent} onChange={(e) => setIntent(e.target.value)}>
              {(overview?.intents ?? []).map((i) => <option key={i.value} value={i.value}>{i.label}</option>)}
            </select>
          </label>
          {chips.length > 0 && (
            <div className="rec-chips" data-testid="clip-suggestions">
              <span>Ideas (click to use):</span>
              {chips.map((c) => <button type="button" key={c} onClick={() => setSaid(c)}>{c}</button>)}
            </div>
          )}
          <label>Exactly what you will say <small>(English letters are fine; I will convert them later)</small>
            <input data-testid="clip-said" value={said} onChange={(e) => setSaid(e.target.value)} maxLength={300}
              placeholder="Type the sentence first, then record it" autoComplete="off" />
          </label>
        </div>
        {overview && (
          <Capture
            id="clip" minSeconds={overview.limits.clip_seconds[0]} maxSeconds={overview.limits.clip_seconds[1]}
            saveUrl={`/api/recordings/clips?intent=${encodeURIComponent(intent)}&said=${encodeURIComponent(said)}`}
            fileName="test-sentence.wav" saveLabel="Save this sentence"
            blocker={said.trim() ? undefined : 'Type the exact words above first, so the test knows the right answer.'}
            onSaved={(o) => { setOverview(o); setSaid('') }}
          />
        )}

        <h3 data-testid="clip-counts">
          Saved: {total} of {overview?.recommended_clips ?? 10}+ recommended ·{' '}
          {(overview?.intents ?? []).map((i) => `${i.label}: ${counts[i.value] ?? 0}`).join(' · ')}
        </h3>
        <ul className="rec-list" data-testid="clip-list">
          {(overview?.clips ?? []).map((c) => (
            <li key={c.id} data-testid={`clip-${c.id}`}>
              <b>{c.file}</b>
              <span>{labelOf(c.intent)} · {c.seconds ?? '?'} s</span>
              <em>{c.reference}</em>
              <audio controls src={`/api/recordings/clips/${c.id}.wav`} />
              <button type="button" className="rec-small" data-testid={`clip-delete-${c.id}`} onClick={() => void removeClip(c.id)}>Delete</button>
            </li>
          ))}
        </ul>
      </section>

      <div className="setup-actions">
        <a href="/?panel=1">Back to the demo</a>
      </div>
    </main>
  )
}
