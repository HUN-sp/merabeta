import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { PlaybackQueue } from './audio/playbackQueue.ts'
import type {
  Caption, ClientMessage, Contact, FamilyPhoneState, FamilyState, Freeze, GuideView, Packet, PhoneScreen, Pointer, PointerSize,
  ServerMessage, TimelineEntry,
} from './protocol.ts'

export type Connection = 'connecting' | 'open' | 'lost'

export interface Struggle {
  step_id: string
  struggle_score: number
  wrong_tap_count: number
  repeat_query_count: number
  distress_detected: boolean
}

/** One bubble of the conversation view: Mom's own words, or a line the helper spoke (shown when its voice starts). */
export interface ConvoItem {
  key: number
  who: 'helper' | 'mom'
  text: string
  lineId: string | null
  reason: string
}

export interface SessionState {
  conn: Connection
  ready: boolean
  /** Every UI string, from the active language pack. Kept across reconnects so the "connection lost" text can show. */
  strings: Record<string, string>
  packId: string
  workflowTitle: string
  screen: PhoneScreen | null
  stepIndex: number
  stepTotal: number
  targetId: string | null
  pointer: Pointer | null
  freeze: Freeze | null
  caption: Caption | null
  /** everything said so far, in order: Mom's transcripts and the helper's lines */
  conversation: ConvoItem[]
  transcript: string | null
  struggle: Struggle | null
  completed: boolean
  thinking: boolean
  recording: boolean
  speaking: boolean
  audioBlocked: boolean
  /** bumps on every user action; the hesitation timer restarts from it */
  activity: number
  seq: number
  /** trusted contacts in priority order (from session_ready) */
  contacts: Contact[]
  /** what the family phones may show; built only from allowed messages */
  family: FamilyState
  /** contact id whose briefing audio is playing right now */
  familySpeaking: string | null
  /** every message, summarised (no Mom screen content) for the demo control panel */
  timeline: TimelineEntry[]
  /** child-started tasks (?start=child): waiting for the child to send one, who sent it, and the task library */
  waiting: boolean
  startedBy: { id: string; name: string } | null
  /** the family member guiding Mom's screen from their phone (only the ring moves) */
  guidedBy: { id: string; name: string; chip: string; chipSpoken: string } | null
  /** the task title in the family's language */
  workflowTitleSpoken: string
  /** Mom's screen waits while the child confirms a risky step (REVIEW P2) */
  gate: { title: string; body: string; name: string; titleSpoken: string; bodySpoken: string } | null
  /** on the child's phone: the risky step waiting for their answer */
  approval: { contactId: string; workflow: string; button: string; step: number; total: number } | null
  tasks: { id: string; title: string }[]
}

const EMPTY_FAMILY: FamilyState = { phones: {}, active: false, outcome: null }
const MAX_TIMELINE = 400
const MAX_CONVERSATION = 200

const INITIAL: SessionState = {
  conn: 'connecting', ready: false, strings: {}, packId: '', workflowTitle: '', screen: null, stepIndex: 0,
  stepTotal: 0, targetId: null, pointer: null, freeze: null, caption: null, conversation: [], transcript: null, struggle: null,
  completed: false, thinking: false, recording: false, speaking: false, audioBlocked: false, activity: 0, seq: 0,
  contacts: [], family: EMPTY_FAMILY, familySpeaking: null, timeline: [], waiting: false, startedBy: null, tasks: [], guidedBy: null, gate: null, approval: null, workflowTitleSpoken: '',
}

type Action =
  | { kind: 'server'; msg: ServerMessage }
  | { kind: 'conn'; conn: Connection }
  | { kind: 'caption'; text: string; lineId: string | null; reason: string }
  | { kind: 'speaking'; value: boolean }
  | { kind: 'blocked'; value: boolean }
  | { kind: 'recording'; value: boolean }
  | { kind: 'thinking'; value: boolean }
  | { kind: 'activity' }
  | { kind: 'familySpeaking'; contactId: string | null }

let counter = 0
const nextKey = () => ++counter

function str(v: unknown, fallback = ''): string {
  return typeof v === 'string' ? v : fallback
}
function num(v: unknown, fallback = 0): number {
  return typeof v === 'number' ? v : fallback
}

const EMPTY_PHONE = (contactId: string): FamilyPhoneState => ({
  contactId, phase: 'idle', ringSeconds: 0, ringStartedAt: 0, reasonLine: '', packet: null, briefing: null, sawMissedCall: false, view: null, forwarded: null, takenOver: null,
})

function contactOf(msg: ServerMessage): Contact | null {
  const c = msg.contact as Contact | null | undefined
  return c && typeof c.id === 'string' ? c : null
}

function withPhone(state: SessionState, contactId: string, patch: Partial<FamilyPhoneState>): SessionState {
  const before = state.family.phones[contactId] ?? EMPTY_PHONE(contactId)
  return { ...state, family: { ...state.family, phones: { ...state.family.phones, [contactId]: { ...before, ...patch } } } }
}

/** One short line per message for the operator's timeline. Never includes Mom's screen text. */
function summarise(msg: ServerMessage): string {
  const contact = contactOf(msg)
  switch (msg.type) {
    case 'session_ready': return str(msg.pack_id)
    case 'screen_changed': return str((msg.screen as { id?: string } | undefined)?.id)
    case 'step_started': return `${str(msg.step_id)} (${num(msg.index) + 1}/${num(msg.total)})`
    case 'step_completed': return str(msg.step_id)
    case 'tap_result': return `${str(msg.element_id, 'empty space')}: ${str(msg.reason, msg.correct ? 'correct' : '')}`
    case 'intent_detected': return `${str(msg.intent)} via ${str(msg.source)}`
    case 'struggle_update': return `score ${num(msg.struggle_score)} (taps ${num(msg.wrong_tap_count)}, asks ${num(msg.repeat_query_count)}, distress ${msg.distress_detected ? 1 : 0})`
    case 'pointer_pulse': return `${str(msg.reason)} ${str(msg.size)}`
    case 'speak': return `${str(msg.reason)} -> ${str(msg.audience)}${msg.line_id ? ` [${str(msg.line_id)}]` : ''}`
    case 'transcript': return str(msg.text)
    case 'freeze': return str(msg.reason)
    case 'freeze_update': return `${str(msg.phase)}${msg.contact_id ? ` ${str(msg.contact_id)}` : ''}`
    case 'call_started': return `${contact?.name ?? ''} rings (${num(msg.ring_seconds)}s)`
    case 'call_no_answer': return `${contact?.name ?? ''} did not answer`
    case 'whatsapp_sent': return `packet to ${contact?.name ?? ''}`
    case 'call_connected': return `${contact?.name ?? ''} connected`
    case 'escalation_finished': return str(msg.outcome)
    case 'error': return str(msg.code)
    default: return ''
  }
}

function reduceServer(state: SessionState, msg: ServerMessage): SessionState {
  switch (msg.type) {
    case 'session_ready': {
      const workflow = msg.workflow as { title?: string; steps?: unknown[] } | undefined
      const contacts = (msg.contacts as Contact[] | undefined) ?? []
      return {
        ...INITIAL, conn: 'open', ready: true, activity: state.activity + 1,
        contacts, family: { ...EMPTY_FAMILY, phones: Object.fromEntries(contacts.map((c) => [c.id, EMPTY_PHONE(c.id)])) },
        strings: (msg.strings as Record<string, string>) ?? state.strings,
        packId: str(msg.pack_id), workflowTitle: str(workflow?.title), stepTotal: workflow?.steps?.length ?? 0,
        workflowTitleSpoken: str((workflow as { title_spoken?: unknown } | undefined)?.title_spoken),
        speaking: state.speaking, audioBlocked: state.audioBlocked,
        // a reconnect to the same story keeps what was already said; a new story starts a fresh conversation
        conversation: msg.resumed === true ? state.conversation : [],
        waiting: msg.waiting === true,
        startedBy: (() => {
          const s = msg.started_by as { id?: unknown; name?: unknown } | null | undefined
          return s && typeof s.id === 'string' ? { id: s.id, name: str(s.name) } : null
        })(),
        tasks: Array.isArray(msg.tasks) ? (msg.tasks as { id: string; title: string }[]) : [],
      }
    }
    case 'screen_changed':
      return { ...state, screen: msg.screen as PhoneScreen }
    case 'step_started':
      return {
        ...state, stepIndex: num(msg.index), stepTotal: num(msg.total, state.stepTotal),
        targetId: str(msg.target_element_id) || null, pointer: null, transcript: null, activity: state.activity + 1,
      }
    case 'pointer_pulse':
      return {
        ...state,
        pointer: {
          key: nextKey(), target: str(msg.target_element_id), size: (str(msg.size, 'normal') as PointerSize),
          level: num(msg.level), reason: str(msg.reason),
        },
      }
    case 'workflow_completed':
      return { ...state, completed: true, pointer: null }
    case 'transcript': {
      const text = str(msg.text)
      if (!text) return { ...state, transcript: text }
      const item: ConvoItem = { key: nextKey(), who: 'mom', text, lineId: null, reason: str(msg.source) }
      return { ...state, transcript: text, conversation: [...state.conversation, item].slice(-MAX_CONVERSATION) }
    }
    case 'struggle_update':
      return { ...state, struggle: msg as unknown as Struggle }
    case 'freeze':
      return {
        ...state, thinking: false,
        freeze: { title: str(msg.title), body: str(msg.body), reason: str(msg.reason), phase: str(msg.phase, 'calling') as Freeze['phase'],
          titleSpoken: str(msg.title_spoken), bodySpoken: str(msg.body_spoken) },
      }
    case 'freeze_update':
      return state.freeze
        ? {
            ...state,
            freeze: {
              ...state.freeze,
              phase: str(msg.phase, 'calling') as Freeze['phase'],
              // newer backends say who is on the phone and send the matching English text (REVIEW P1 #8)
              title: str(msg.title, state.freeze.title),
              body: str(msg.body, state.freeze.body),
              titleSpoken: str(msg.title_spoken, state.freeze.titleSpoken ?? ''),
              bodySpoken: str(msg.body_spoken, state.freeze.bodySpoken ?? ''),
              contact: (() => {
                const c = msg.contact as { id?: unknown; name?: unknown } | null | undefined
                if (!c || typeof c.id !== 'string') return null
                const index = state.contacts.findIndex((k) => k.id === c.id)
                return { id: c.id, name: str(c.name), index: Math.max(0, index) }
              })(),
            },
          }
        : state
    case 'unfreeze': {
      const phones = Object.fromEntries(
        Object.entries(state.family.phones).map(([id, p]) => [id, p.phase === 'connected' ? { ...p, phase: 'ended' as const, view: null } : p]),
      )
      const g = msg.guided_by as { id?: unknown; name?: unknown; chip?: unknown; chip_spoken?: unknown } | undefined
      const guidedBy = g && typeof g.id === 'string'
        ? { id: g.id, name: str(g.name), chip: str(g.chip), chipSpoken: str(g.chip_spoken) } : null
      return { ...state, freeze: null, guidedBy, activity: state.activity + 1, family: { ...state.family, phones, active: false } }
    }
    case 'message_forwarded': {
      const c = msg.contact as { id?: unknown } | undefined
      const m = msg.message as { from?: unknown; text?: unknown; signals?: unknown } | undefined
      if (!c || typeof c.id !== 'string' || !m) return state
      return withPhone(state, c.id, {
        forwarded: { from: str(m.from), text: str(m.text), signals: Array.isArray(m.signals) ? (m.signals as string[]) : [] },
      })
    }
    case 'gate': {
      const phase = str(msg.phase)
      const c = msg.contact as { name?: unknown } | undefined
      if (phase === 'waiting') {
        return { ...state, thinking: false, gate: { title: str(msg.title), body: str(msg.body), name: str(c?.name),
          titleSpoken: str(msg.title_spoken), bodySpoken: str(msg.body_spoken) } }
      }
      return { ...state, gate: null, approval: null, activity: state.activity + 1 }
    }
    case 'approval_requested': {
      const w = msg.workflow as { name?: unknown } | undefined
      const st = msg.step as { button?: unknown; index?: unknown; total?: unknown } | undefined
      return {
        ...state,
        approval: { contactId: str(msg.contact_id), workflow: str(w?.name), button: str(st?.button), step: num(st?.index) + 1, total: num(st?.total) },
      }
    }
    case 'call_taken_over': {
      // Everyone who did NOT answer is told who did, so nobody calls Mom back and collides with the helper.
      const c = msg.contact as { id?: unknown } | undefined
      const text = str(msg.text)
      if (!c || typeof c.id !== 'string' || !text) return state
      const phones = Object.fromEntries(Object.entries(state.family.phones).map(([id, p]) => [
        id, id !== c.id && (p.phase === 'missed' || p.phase === 'chat') ? { ...p, takenOver: text } : p,
      ]))
      return { ...state, family: { ...state.family, phones } }
    }
    case 'family_view': {
      // Only that person's phone gets this (redacted by the backend, like the packet).
      const id = str(msg.contact_id)
      if (!id) return state
      if (msg.paused === true && msg.active === true) {
        // Just connected, Mom's screen still frozen: a read-only look at where she is stuck. Only for a phone that is
        // on the call: a replayed event for a phone that was reset must not leave a stale picture behind.
        if (state.family.phones[id]?.phase !== 'connected') return state
        return withPhone(state, id, { view: { snapshot: msg.snapshot as GuideView['snapshot'], ringOn: typeof msg.ring_on === 'string' ? msg.ring_on : null, step: msg.step as GuideView['step'] } })
      }
      if (msg.active !== true) return { ...withPhone(state, id, { phase: 'ended', view: null }), guidedBy: null }
      const step = msg.step as GuideView['step']
      return withPhone(state, id, {
        phase: 'guiding',
        view: { snapshot: msg.snapshot as GuideView['snapshot'], ringOn: typeof msg.ring_on === 'string' ? msg.ring_on : null, step },
      })
    }
    // ---- family phones: only these messages, and each phone only its own contact ------------------------------
    case 'escalation_started': {
      // A new escalation starts from a clean slate: yesterday's "Neha took the call" must not show on Vinay's phone now.
      const phones = Object.fromEntries(Object.entries(state.family.phones).map(([id, p]) => [id, { ...p, takenOver: null, view: null }]))
      return { ...state, family: { ...state.family, phones, active: true, outcome: null } }
    }
    case 'call_started': {
      const c = contactOf(msg)
      return c ? withPhone(state, c.id, { phase: 'ringing', ringSeconds: num(msg.ring_seconds), ringStartedAt: Date.now() }) : state
    }
    case 'call_no_answer': {
      const c = contactOf(msg)
      return c ? withPhone(state, c.id, { phase: 'missed', reasonLine: str(msg.reason_line), sawMissedCall: true }) : state
    }
    case 'whatsapp_sent': {
      const c = contactOf(msg)
      return c ? withPhone(state, c.id, { phase: 'chat', packet: msg.packet as Packet }) : state
    }
    case 'call_connected': {
      const c = contactOf(msg)
      return c ? withPhone(state, c.id, { phase: 'connected', briefing: str(msg.briefing_caption) || str(msg.briefing_text) }) : state
    }
    case 'escalation_finished':
      return { ...state, family: { ...state.family, outcome: str(msg.outcome) as FamilyState['outcome'] } }
    case 'speak': {
      // The briefing (audience = a contact id) belongs to that one family phone. Mom's lines play in the queue.
      const audience = str(msg.audience)
      return audience && audience !== 'mom' ? withPhone(state, audience, { briefing: str(msg.caption) || str(msg.text) }) : state
    }
    case 'error':
      return { ...state, thinking: false }
    default:
      return state
  }
}

function reducer(state: SessionState, action: Action): SessionState {
  switch (action.kind) {
    case 'server': {
      const next = reduceServer(state, action.msg)
      const entry: TimelineEntry = {
        seq: num(action.msg.seq), type: action.msg.type, cause: str(action.msg.caused_by), detail: summarise(action.msg),
      }
      // A new story (session_ready) starts a fresh timeline.
      const base = action.msg.type === 'session_ready' ? [] : state.timeline
      return { ...next, timeline: [...base, entry].slice(-MAX_TIMELINE), seq: Math.max(state.seq, num(action.msg.seq)) }
    }
    case 'familySpeaking':
      return { ...state, familySpeaking: action.contactId }
    case 'conn':
      return action.conn === 'open' ? { ...state, conn: 'open' } : { ...state, conn: action.conn, speaking: false }
    case 'caption': {
      // The line's voice starts now: it becomes the caption and a new bubble in the conversation.
      const key = nextKey()
      const item: ConvoItem = { key, who: 'helper', text: action.text, lineId: action.lineId, reason: action.reason }
      return {
        ...state, thinking: false,
        caption: { key, text: action.text, lineId: action.lineId, reason: action.reason },
        conversation: [...state.conversation, item].slice(-MAX_CONVERSATION),
      }
    }
    case 'speaking':
      return { ...state, speaking: action.value }
    case 'blocked':
      return { ...state, audioBlocked: action.value }
    case 'recording':
      return { ...state, recording: action.value }
    case 'thinking':
      return { ...state, thinking: action.value }
    case 'activity':
      return { ...state, activity: state.activity + 1 }
  }
}

export interface SessionOptions {
  pack?: string
  workflow?: string
  /** Watch a session owned by a real Android phone (read-only: no taps, no hesitation, no Mom audio). */
  observe?: boolean
  /** idle seconds (after the helper stops talking) before `hesitate` is sent; the contract suggests 15 */
  hesitateSeconds?: number
  /** wait on the home screen until the child sends a task from their phone (REVIEW P1 #5) */
  childStart?: boolean
}

export interface SessionApi {
  state: SessionState
  t: (key: string) => string
  /** Report a real tap. Dropped while frozen or disconnected. */
  sendTap: (elementId: string | null) => void
  sendUtterance: (text: string) => void
  sendInput: (elementId: string, value: string) => void
  sendAudio: (wav: ArrayBuffer) => void
  sendControl: (type: 'resume' | 'restart' | 'reset_demo') => void
  /** Demo control: change language pack / who answers / contact order, then the story restarts. */
  sendConfigure: (options: {
    pack_id?: string
    relation_words?: Record<string, string>
    contact_order?: string[]
    answers?: Record<string, boolean>
  }) => void
  /** The child sends Mom a task from their (simulated) phone. */
  sendStartTask: (workflowId: string, contactId: string) => void
  /** The family member on the call starts guiding Mom's screen, then points at an element (only the ring moves). */
  sendFamilyGuide: (contactId: string) => void
  /** Mom asks the helper to read and explain the message on her screen. */
  sendExplain: () => void
  /** The child answers the gate before a risky step: go ahead (true) or stop her (false). */
  sendGateAnswer: (contactId: string, ok: boolean) => void
  sendFamilyPoint: (contactId: string, elementId: string) => void
  setRecording: (value: boolean) => void
  /** call when a user gesture happens (also stops the helper mid-sentence when `interrupt` is set) */
  userAction: (interrupt: boolean) => void
}

export function useSession(options: SessionOptions = {}): SessionApi {
  const { pack, workflow, observe = false, hesitateSeconds = 15, childStart = false } = options
  const [state, dispatch] = useReducer(reducer, INITIAL)
  const wsRef = useRef<WebSocket | null>(null)
  const queueRef = useRef<PlaybackQueue | null>(null)
  const familyQueueRef = useRef<PlaybackQueue | null>(null)
  const stateRef = useRef(state)
  const [thinkingTimer, setThinkingTimer] = useState(0)

  useEffect(() => {
    stateRef.current = state
  })

  // ---- audio queue (one per page) ------------------------------------------------------------------------
  useEffect(() => {
    const queue = new PlaybackQueue({
      onStart: (item) => dispatch({ kind: 'caption', text: item.text, lineId: item.lineId, reason: item.reason }),
      onBusy: (busy) => dispatch({ kind: 'speaking', value: busy }),
      onBlocked: (blocked) => dispatch({ kind: 'blocked', value: blocked }),
    })
    queueRef.current = queue
    // The family briefing plays on its own queue so it never cuts into (or waits for) Mom's lines.
    const familyQueue = new PlaybackQueue({
      onStart: (item) => dispatch({ kind: 'familySpeaking', contactId: item.tag ?? null }),
      onBusy: (busy) => {
        if (!busy) dispatch({ kind: 'familySpeaking', contactId: null })
      },
      onBlocked: () => {},
    })
    familyQueueRef.current = familyQueue
    return () => {
      queue.dispose()
      familyQueue.dispose()
      queueRef.current = null
      familyQueueRef.current = null
    }
  }, [])

  // ---- the one WebSocket, with calm reconnects -----------------------------------------------------------
  useEffect(() => {
    const life = { disposed: false }
    let attempt = 0
    // The backend keeps a dropped session for a while. Sending its id on reconnect continues the SAME story
    // (same step, same freeze, same family phones) instead of starting again at step 1.
    let sessionId: string | null = null
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined
    let pingTimer: ReturnType<typeof setInterval> | undefined
    let lastHeard = Date.now()

    const connect = () => {
      const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
      const query = new URLSearchParams()
      if (observe) {
        query.set('observe', 'latest') // the newest session a real phone started; retried until one exists
      } else {
        if (pack) query.set('pack', pack)
        if (workflow) query.set('workflow', workflow)
        if (childStart) query.set('start', 'child')
        if (sessionId) query.set('session', sessionId)
      }
      const ws = new WebSocket(`${scheme}://${location.host}/ws/session?${query.toString()}`)
      wsRef.current = ws
      ws.onopen = () => {
        attempt = 0
        lastHeard = Date.now()
      }
      ws.onmessage = (ev) => {
        lastHeard = Date.now()
        let msg: ServerMessage
        try {
          msg = JSON.parse(String(ev.data)) as ServerMessage
        } catch {
          return
        }
        if (msg.type === 'speak') {
          const id = str(msg.speech_id) || String(nextKey())
          const item = {
            id, url: str(msg.audio_url), text: str(msg.caption) || str(msg.text),
            lineId: typeof msg.line_id === 'string' ? msg.line_id : null, reason: str(msg.reason),
          }
          if (msg.audience === 'mom') {
            queueRef.current?.enqueue(item) // Mom's own lines play on Mom's phone
          } else {
            familyQueueRef.current?.enqueue({ ...item, tag: str(msg.audience) }) // a briefing: that family phone only
          }
          dispatch({ kind: 'server', msg })
          return
        }
        if (msg.type === 'session_ready' && typeof msg.session_id === 'string') sessionId = msg.session_id
        if (msg.type === 'session_ready' || msg.type === 'freeze') queueRef.current?.clear()
        if (msg.type === 'session_ready' || msg.type === 'unfreeze') familyQueueRef.current?.clear()
        dispatch({ kind: 'server', msg })
      }
      ws.onclose = () => {
        if (life.disposed) return
        queueRef.current?.clear()
        dispatch({ kind: 'conn', conn: 'lost' })
        attempt += 1
        reconnectTimer = setTimeout(connect, Math.min(5000, 1000 * attempt))
      }
      ws.onerror = () => ws.close()
    }

    connect()
    pingTimer = setInterval(() => {
      const ws = wsRef.current
      if (!ws || ws.readyState !== WebSocket.OPEN) return
      if (Date.now() - lastHeard > 35_000) {
        ws.close()
        return
      }
      ws.send(JSON.stringify({ type: 'ping' }))
    }, 10_000)

    return () => {
      life.disposed = true
      clearTimeout(reconnectTimer)
      clearInterval(pingTimer)
      const ws = wsRef.current
      if (ws) {
        ws.onclose = null
        ws.onerror = null
        ws.close()
      }
      wsRef.current = null
    }
  }, [pack, workflow, observe, childStart])

  // ---- sending (everything here reports a real user action; nothing acts for Mom) ----------------------------
  const sendRaw = useCallback((msg: ClientMessage): boolean => {
    const ws = wsRef.current
    if (!ws || ws.readyState !== WebSocket.OPEN) return false
    ws.send(JSON.stringify(msg))
    return true
  }, [])

  const userAction = useCallback((interrupt: boolean) => {
    queueRef.current?.unlock()
    if (interrupt) queueRef.current?.clear()
    dispatch({ kind: 'activity' })
  }, [])

  const sendTap = useCallback((elementId: string | null) => {
    const s = stateRef.current
    if (s.freeze || s.gate || s.conn !== 'open' || !s.ready) return // the freeze/gate overlay must never let a tap through
    userAction(true)
    sendRaw({ type: 'tap', element_id: elementId })
  }, [sendRaw, userAction])

  const markThinking = useCallback(() => {
    dispatch({ kind: 'thinking', value: true })
    setThinkingTimer((n) => n + 1)
  }, [])

  const sendUtterance = useCallback((text: string) => {
    const clean = text.trim()
    if (!clean) return
    userAction(true)
    if (sendRaw({ type: 'utterance', text: clean, source: 'typed' })) markThinking()
  }, [sendRaw, userAction, markThinking])

  const sendInput = useCallback((elementId: string, value: string) => {
    userAction(false)
    sendRaw({ type: 'input', element_id: elementId, value })
  }, [sendRaw, userAction])

  const sendAudio = useCallback((wav: ArrayBuffer) => {
    const ws = wsRef.current
    if (!ws || ws.readyState !== WebSocket.OPEN) return
    ws.send(wav)
    markThinking()
  }, [markThinking])

  const sendControl = useCallback((type: 'resume' | 'restart' | 'reset_demo') => {
    userAction(true)
    sendRaw({ type })
  }, [sendRaw, userAction])

  const sendConfigure = useCallback<SessionApi['sendConfigure']>((options) => {
    userAction(true)
    sendRaw({ type: 'configure', ...options })
  }, [sendRaw, userAction])

  const sendStartTask = useCallback((workflowId: string, contactId: string) => {
    userAction(true)
    sendRaw({ type: 'start_task', workflow_id: workflowId, contact_id: contactId })
  }, [sendRaw, userAction])

  const sendGateAnswer = useCallback((contactId: string, ok: boolean) => {
    sendRaw({ type: 'gate_answer', contact_id: contactId, ok })
  }, [sendRaw])

  const sendExplain = useCallback(() => {
    userAction(true)
    markThinking()
    sendRaw({ type: 'explain' })
  }, [sendRaw, userAction, markThinking])

  const sendFamilyGuide = useCallback((contactId: string) => {
    sendRaw({ type: 'family_guide', contact_id: contactId })
  }, [sendRaw])

  const sendFamilyPoint = useCallback((contactId: string, elementId: string) => {
    sendRaw({ type: 'family_point', contact_id: contactId, element_id: elementId })
  }, [sendRaw])

  const setRecording = useCallback((value: boolean) => {
    dispatch({ kind: 'recording', value })
  }, [])

  // "thinking" can never get stuck: it ends on its own if the server stays silent (e.g. frozen screen).
  useEffect(() => {
    if (!state.thinking) return
    const timer = setTimeout(() => dispatch({ kind: 'thinking', value: false }), 6000)
    return () => clearTimeout(timer)
  }, [state.thinking, thinkingTimer])

  // ---- hesitation: Mom has been idle after the helper finished talking ---------------------------------------
  useEffect(() => {
    const idle = !observe && state.conn === 'open' && state.ready && !state.waiting && !state.freeze && !state.completed &&
      !state.speaking && !state.thinking && !state.recording
    if (!idle) return
    const timer = setTimeout(() => {
      sendRaw({ type: 'hesitate', seconds: hesitateSeconds })
      dispatch({ kind: 'activity' })
    }, hesitateSeconds * 1000)
    return () => clearTimeout(timer)
  }, [state.conn, state.ready, state.waiting, state.freeze, state.completed, state.speaking, state.thinking, state.recording,
    state.activity, hesitateSeconds, sendRaw, observe])

  const t = useCallback((key: string) => state.strings[key] ?? '', [state.strings])

  return { state, t, sendTap, sendUtterance, sendInput, sendAudio, sendControl, sendConfigure, sendStartTask, sendFamilyGuide, sendFamilyPoint, sendGateAnswer, sendExplain, setRecording, userAction }
}
