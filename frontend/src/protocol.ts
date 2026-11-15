// Message shapes from docs/API_CONTRACT.md. The UI only renders these and reports what Mom really did.

export type ElementKind = 'app_icon' | 'list_item' | 'text' | 'link' | 'button' | 'input' | 'banner'

export interface PhoneElement {
  id: string
  kind: ElementKind
  label: string
  decoy?: boolean
  secret?: boolean
}

export interface PhoneScreen {
  id: string
  title: string
  elements: PhoneElement[]
}

export type PointerSize = 'normal' | 'large' | 'xlarge'

export interface Contact {
  id: string
  name: string
  role: string
  number: string
  priority: number
  /** simulation setting (will this simulated phone pick up?), shown only in the demo control panel */
  answers?: boolean
}

/** The Context Handover Packet exactly as the backend redacted it (docs/API_CONTRACT.md). */
export interface Packet {
  packet_id: string
  reason: 'struggle' | 'high_risk' | string
  workflow: { id: string; name: string }
  step: { id: string; index: number; total: number; high_risk: boolean }
  stuck_on: { element_id: string; label: string; spoken_name: string; display_name?: string }
  screen_snapshot: {
    screen_id: string
    title: string
    elements: { id: string; kind: string; label: string; target: boolean; filled?: boolean; value?: string }[]
  }
  last_transcripts: string[]
  text: string
}

export interface SessionReady {
  type: 'session_ready'
  session_id: string
  pack_id: string
  workflow: { id: string; title: string; steps: { id: string; high_risk: boolean }[] }
  live_apis: boolean
  strings: Record<string, string>
}

export interface Speak {
  type: 'speak'
  speech_id: string
  audio_url: string
  line_id: string | null
  text: string
  reason: string
  audience: string
}

export interface ServerMessage {
  type: string
  seq?: number
  [key: string]: unknown
}

// Messages Mom's phone sends. There is deliberately no message here that clicks, submits or fills for Mom:
// `tap` is only ever built from a real touch/click event (see Phone.tsx).
export type ClientMessage =
  | { type: 'tap'; element_id: string | null }
  | { type: 'utterance'; text: string; source: 'typed' | 'voice' }
  | { type: 'input'; element_id: string; value: string }
  | { type: 'hesitate'; seconds: number }
  | { type: 'resume' }
  | { type: 'restart' }
  | { type: 'reset_demo' }
  | { type: 'start_task'; workflow_id: string; contact_id: string }
  | { type: 'family_guide'; contact_id: string }
  | { type: 'explain' }
  | { type: 'gate_answer'; contact_id: string; ok: boolean }
  | { type: 'family_point'; contact_id: string; element_id: string }
  | { type: 'configure'; pack_id?: string; relation_words?: Record<string, string>; contact_order?: string[]; answers?: Record<string, boolean> }
  | { type: 'ping' }

export interface Pointer {
  key: number
  target: string
  size: PointerSize
  level: number
  reason: string
}

export interface Freeze {
  title: string
  body: string
  /** the same words in the family's language (shown big on Mom's phone with ?mom_text=family) */
  titleSpoken?: string
  bodySpoken?: string
  reason: string
  phase: 'calling' | 'connected' | 'informed' | 'declined'
  /** who is on the phone with her (phase 'connected'); index = position in the family circle, for the avatar colour */
  contact?: { id: string; name: string; index: number } | null
}

export interface Caption {
  key: number
  text: string
  lineId: string | null
  reason: string
}

export type FamilyPhase = 'idle' | 'ringing' | 'missed' | 'chat' | 'connected' | 'guiding' | 'ended'

/** The guiding family member's live view of Mom's screen (already redacted by the backend, REVIEW P1 #9). */
export interface GuideView {
  snapshot: Packet['screen_snapshot']
  ringOn: string | null
  step: { index: number; total: number; name: string } | null
}

/** Everything ONE family phone may show. It is built only from call_*, whatsapp_sent and its own briefing
 * (see "Who may render what"): there is deliberately no field for Mom's screen, transcripts or typed values. */
export interface FamilyPhoneState {
  contactId: string
  phase: FamilyPhase
  ringSeconds: number
  ringStartedAt: number
  reasonLine: string
  packet: Packet | null
  briefing: string | null
  sawMissedCall: boolean
  view: GuideView | null
  /** a message Mom asked about, forwarded (redacted) by the helper for the child to check (REVIEW P2) */
  forwarded: Forwarded | null
  /** someone else took the call while this person missed it: shown in their chat */
  takenOver: string | null
}

export interface Forwarded {
  from: string
  text: string
  signals: string[]
}

export interface FamilyState {
  phones: Record<string, FamilyPhoneState>
  active: boolean
  outcome: 'connected' | 'nobody_answered' | null
}

export interface TimelineEntry {
  seq: number
  type: string
  cause: string
  detail: string
}
