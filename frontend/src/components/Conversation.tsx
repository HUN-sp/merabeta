import { useEffect, useRef, useState, type CSSProperties, type FormEvent, type KeyboardEvent, type PointerEvent } from 'react'
import { Recorder } from '../audio/recorder.ts'
import type { SessionApi } from '../useSession.ts'
import { MicIcon, SendIcon, SpeakerIcon } from './Icons.tsx'

// The conversation view: what Mom said (right) and what the helper said back (left), like a messaging app, plus the
// composer (hold to talk / type). Everything written here is English; only the audio is in the family's language.
// The helper speaks in the cloned voice of the child, so its avatar is that child's.

const MIN_RECORDING_SECONDS = 0.4
// Gnani's REST speech-to-text takes clips up to 30 s, so a held button stops by itself a little before that.
// (?maxrec=N lets the tests use a short limit.)
const MAX_RECORDING_SECONDS = Number(new URLSearchParams(location.search).get('maxrec')) || 28

type Status = 'listening' | 'speaking' | 'thinking' | 'idle'

// A fixed, hand-picked bar pattern so every voice line looks like a voice note.
const WAVE = [5, 9, 14, 8, 17, 12, 20, 10, 15, 7, 18, 11, 6, 13, 9, 16, 8, 5]

function Wave({ playing }: { playing: boolean }) {
  return (
    <span className={`wave ${playing ? 'wave-on' : ''}`} aria-hidden="true">
      {WAVE.map((h, i) => <i key={i} style={{ '--h': `${h}px`, '--d': `${(i % 6) * 0.09}s` } as CSSProperties} />)}
    </span>
  )
}

export function Conversation({ api, dev = false }: { api: SessionApi; dev?: boolean }) {
  const { state, t } = api
  const recorderRef = useRef<Recorder | null>(null)
  const holdingRef = useRef(false)
  const micFailedRef = useRef(false)
  const capTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const typeRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const [draft, setDraft] = useState('')
  const [micProblem, setMicProblem] = useState(false)

  const status: Status = state.recording ? 'listening' : state.speaking ? 'speaking' : state.thinking ? 'thinking' : 'idle'
  const statusText = status === 'listening' ? t('ui.listening') : status === 'speaking' ? t('ui.speaking') : status === 'thinking' ? t('ui.thinking') : 'Ready'
  const offline = state.conn !== 'open' || !state.ready

  // The helper wears the face of the child whose voice is cloned: the first son/daughter, else the first contact.
  const child = state.contacts.find((c) => c.role === 'son' || c.role === 'daughter') ?? state.contacts[0]
  const helperName = child?.name ?? 'Helper'
  const initial = helperName.trim().charAt(0).toUpperCase() || 'H'

  const lastMom = [...state.conversation].reverse().find((m) => m.who === 'mom')?.key
  const captionKey = state.caption?.key

  // Keep the newest line in view, calmly.
  useEffect(() => {
    const list = listRef.current
    if (!list) return
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    list.scrollTo({ top: list.scrollHeight, behavior: reduce ? 'auto' : 'smooth' })
  }, [state.conversation.length, status])

  // ---- hold to talk -------------------------------------------------------------------------------------
  const startTalking = () => {
    if (holdingRef.current || offline) return
    holdingRef.current = true
    capTimerRef.current = setTimeout(() => void stopTalking(), MAX_RECORDING_SECONDS * 1000)
    api.userAction(true) // the helper stops talking so the microphone only hears Mom
    api.setRecording(true)
    const recorder = new Recorder()
    recorderRef.current = recorder
    recorder.start().catch(() => {
      // No microphone or permission refused: calmly point at the type-instead box.
      holdingRef.current = false
      if (capTimerRef.current) clearTimeout(capTimerRef.current)
      api.setRecording(false)
      setMicProblem(true)
      micFailedRef.current = true
      // The browser moves focus to the pressed button AFTER this handler runs, so ask again a moment later
      // (and once more when the finger lifts) or the type box would not keep focus.
      setTimeout(() => typeRef.current?.focus(), 60)
    })
  }

  const stopTalking = async () => {
    if (micFailedRef.current) {
      micFailedRef.current = false
      typeRef.current?.focus()
    }
    if (!holdingRef.current) return
    holdingRef.current = false
    if (capTimerRef.current) clearTimeout(capTimerRef.current)
    api.setRecording(false)
    const recorder = recorderRef.current
    recorderRef.current = null
    const result = await recorder?.stop()
    if (result && result.seconds >= MIN_RECORDING_SECONDS) {
      setMicProblem(false)
      api.sendAudio(result.wav)
    }
  }

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) {
      e.preventDefault()
      startTalking()
    }
  }
  const onKeyUp = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === ' ' || e.key === 'Enter') {
      e.preventDefault()
      void stopTalking()
    }
  }
  const onPointerDown = (e: PointerEvent<HTMLButtonElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId)
    startTalking()
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!draft.trim()) return
    api.sendUtterance(draft)
    setDraft('')
    setMicProblem(false)
  }

  const readable = !!state.screen && !state.freeze && !state.gate && !state.waiting &&
    state.screen.elements.some((e) => e.kind === 'text' || e.kind === 'banner' || e.kind === 'link')

  return (
    <section className="convo" data-testid="helper" data-status={status} data-conn={state.conn}>
      <div className="convo-steps" aria-hidden="true">
        {Array.from({ length: state.stepTotal }, (_, i) => (
          <i key={i} className={i < state.stepIndex || state.completed ? 'done' : i === state.stepIndex ? 'now' : ''} />
        ))}
      </div>

      <header className="convo-head">
        <span className="voice-avatar" data-speaking={status === 'speaking'} aria-hidden="true">
          <span className="voice-avatar-face">{initial}</span>
        </span>
        <span className="convo-who">
          <b>{helperName}&apos;s voice</b>
          <small>Patient helper · never taps for Mom</small>
        </span>
        <div className={`status status-${status}`} data-testid="status" aria-live="polite">
          {status === 'listening' && <MicIcon />}
          {status === 'speaking' && <SpeakerIcon />}
          {status === 'thinking' && <span className="think-dots" aria-hidden="true"><i /><i /><i /></span>}
          {status === 'idle' && <span className="status-dot" aria-hidden="true" />}
          <span>{statusText}</span>
        </div>
      </header>

      <div className="convo-list" ref={listRef} role="log" aria-live="polite">
        <div className="day-pill" aria-hidden="true">Today</div>
        {state.conversation.length === 0 && !state.thinking && (
          <p className="convo-empty">{helperName} is getting ready to help Mom…</p>
        )}
        {state.conversation.map((m) =>
          m.who === 'helper' ? (
            <div className="msg msg-helper" key={m.key} data-playing={state.speaking && captionKey === m.key}>
              <span className="msg-avatar" aria-hidden="true">{initial}</span>
              <div className="msg-bubble">
                <div
                  className="msg-text"
                  {...(captionKey === m.key
                    ? { 'data-testid': 'caption', 'data-line-id': m.lineId ?? '', 'data-reason': m.reason }
                    : {})}
                >
                  {m.text}
                </div>
                <div className="msg-meta">
                  <Wave playing={state.speaking && captionKey === m.key} />
                </div>
              </div>
            </div>
          ) : (
            <div className="msg msg-mom" key={m.key}>
              <div className="msg-bubble">
                <div className="msg-text" {...(lastMom === m.key ? { 'data-testid': 'heard' } : {})}>{m.text}</div>
                <div className="msg-meta"><span>Mom · {m.reason === 'typed' ? 'typed' : 'said'}</span></div>
              </div>
              <span className="msg-avatar" aria-hidden="true">M</span>
            </div>
          ),
        )}
        {status === 'thinking' && (
          <div className="msg msg-helper msg-typing" aria-hidden="true">
            <span className="msg-avatar">{initial}</span>
            <div className="msg-bubble"><span className="think-dots"><i /><i /><i /></span></div>
          </div>
        )}
        {status === 'listening' && (
          <div className="msg msg-mom msg-listening" aria-hidden="true">
            <div className="msg-bubble"><MicIcon /><Wave playing /><span>{t('ui.listening')}</span></div>
            <span className="msg-avatar">M</span>
          </div>
        )}
      </div>

      <footer className="dock-composer">
        {state.audioBlocked && (
          <button type="button" className="unmute" data-testid="unmute" aria-label={t('ui.speaking')} onClick={() => api.userAction(false)}>
            <SpeakerIcon />
          </button>
        )}
        <button
          type="button"
          className={`talk ${status === 'listening' ? 'talk-on' : ''}`}
          data-testid="ptt"
          disabled={offline}
          onPointerDown={onPointerDown}
          onPointerUp={() => void stopTalking()}
          onPointerCancel={() => void stopTalking()}
          onKeyDown={onKeyDown}
          onKeyUp={onKeyUp}
          onContextMenu={(e) => e.preventDefault()}
        >
          <span className="talk-mic"><MicIcon /></span>
          <span className="talk-label">{status === 'listening' ? t('ui.listening') : t('ui.hold_to_talk')}</span>
          <span className="talk-bars" aria-hidden="true"><i /><i /><i /><i /><i /></span>
        </button>

        {readable && (
          <button type="button" className="explain-btn" data-testid="explain" disabled={offline} onClick={() => api.sendExplain()}>
            <SpeakerIcon /> {t('ui.explain') || 'Read this message to me'}
          </button>
        )}

        <form className={`typebox ${micProblem ? 'attention' : ''}`} onSubmit={submit} data-testid="typebox">
          <input
            ref={typeRef}
            data-testid="type-input"
            value={draft}
            placeholder={t('ui.type_placeholder')}
            aria-label={t('ui.type_placeholder')}
            autoComplete="off"
            disabled={offline}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button type="submit" data-testid="type-send" aria-label={t('ui.send')} disabled={offline || !draft.trim()}>
            <SendIcon />
          </button>
        </form>

        {dev && (
          <div className="devbar" data-testid="devbar">
            <span data-testid="dev-score">score {state.struggle?.struggle_score ?? 0}</span>
            <span>step {state.stepIndex + 1}/{state.stepTotal}</span>
            <button type="button" onClick={() => api.sendControl('resume')}>resume</button>
            <button type="button" onClick={() => api.sendControl('restart')}>restart</button>
          </div>
        )}
      </footer>
    </section>
  )
}
